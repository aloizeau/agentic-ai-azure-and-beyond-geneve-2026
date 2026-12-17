"""Les règles de l'agent RH, sans Azure ni MCP : ce fichier se teste seul.

Le modèle n'a ni le calcul, ni le contrôle d'accès, ni les données inutiles :

  - les écarts sont calculés ici, en Decimal. Le modèle les explique ;
  - un salarié hors du périmètre de l'agent est « introuvable » ;
  - les réponses sont construites champ par champ : le numéro de sécurité
    sociale, l'IBAN et l'adresse sont dans les fichiers, jamais dans une réponse ;
  - une régularisation n'est acceptée que si son montant est exactement l'écart
    recalculé, positif, sous le plafond, et pas déjà enregistrée.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Callable, Protocol

MATRICULE = re.compile(r"RH-[0-9]{3}")
MOIS = re.compile(r"20[0-9]{2}-(0[1-9]|1[0-2])")


class Refus(ValueError):
    """Demande refusée par une règle : le message est renvoyé à l'agent."""


class Depot(Protocol):
    """Le stockage, vu par les règles (Azure en production, un dictionnaire dans les tests)."""

    def lister_matricules(self) -> list[str]: ...
    def salarie(self, matricule: str) -> dict | None: ...
    def bulletin(self, matricule: str, mois: str) -> dict | None: ...
    def regularisation(self, matricule: str, mois: str) -> dict | None: ...
    def creer_regularisation(self, matricule: str, mois: str, contenu: dict) -> bool:
        """False si elle existe déjà : jamais d'écrasement."""


def _euros(valeur: Any) -> Decimal:
    try:
        montant = Decimal(str(valeur))
    except InvalidOperation:
        raise Refus(f"montant invalide : {str(valeur)[:40]!r}") from None
    if not montant.is_finite() or montant != montant.quantize(Decimal("0.01")):
        raise Refus("montant invalide : deux décimales au plus")
    return montant.quantize(Decimal("0.01"))


def _matricule(valeur: str) -> str:
    valeur = (valeur or "").strip().upper()
    if not MATRICULE.fullmatch(valeur):   # le matricule devient un nom de blob
        raise Refus("matricule attendu : RH-000 (voir lister_salaries)")
    return valeur


def _mois(valeur: str) -> str:
    valeur = (valeur or "").strip()
    if not MOIS.fullmatch(valeur):
        raise Refus("mois attendu : AAAA-MM")
    return valeur


class Paie:
    def __init__(self, depot: Depot, perimetre: str, *, plafond: str = "500.00",
                 maintenant: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        if not perimetre:
            raise ValueError("PERIMETRE vide : l'agent verrait tout le monde")
        self.depot, self.perimetre = depot, perimetre
        self.plafond, self.maintenant = _euros(plafond), maintenant

    # --- Accès -----------------------------------------------------------------
    def _salarie(self, matricule: str) -> dict:
        s = self.depot.salarie(matricule)
        if s is None or s.get("etablissement") != self.perimetre:
            # Même réponse dans les deux cas : ne pas révéler qui existe ailleurs.
            raise Refus(f"{matricule} introuvable dans le périmètre de l'agent ({self.perimetre})")
        return s

    # --- Lecture ---------------------------------------------------------------
    def lister(self) -> list[dict]:
        resultat = []
        for matricule in sorted(self.depot.lister_matricules()):
            try:
                s = self._salarie(matricule)
            except Refus:
                continue
            resultat.append({"matricule": matricule, "nom": s["nom"], "emploi": s["emploi"]})
        return resultat

    def contrat(self, matricule: str) -> dict:
        matricule = _matricule(matricule)
        s = self._salarie(matricule)
        return {
            "matricule": matricule, "nom": s["nom"], "emploi": s["emploi"],
            "salaires": [{"document": x["document"], "effet": x["effet"], "brut_mensuel": str(_euros(x["brut_mensuel"]))}
                         for x in sorted(s["salaires"], key=lambda x: x["effet"])],
        }

    def bulletin(self, matricule: str, mois: str) -> dict:
        matricule, mois = _matricule(matricule), _mois(mois)
        s = self._salarie(matricule)
        b = self.depot.bulletin(matricule, mois)
        if b is None:
            raise Refus(f"pas de bulletin {mois} pour {matricule}")
        return {"matricule": matricule, "nom": s["nom"], "mois": mois, "brut_verse": str(_euros(b["brut_verse"]))}

    def _prevu(self, s: dict, mois: str) -> tuple[Decimal, str]:
        """Le salaire prévu pour un mois entier, et le document qui le fixe."""
        premier = date.fromisoformat(f"{mois}-01")
        en_vigueur = None
        for x in sorted(s["salaires"], key=lambda x: x["effet"]):
            effet = date.fromisoformat(x["effet"])
            if effet <= premier:
                en_vigueur = x
            elif (effet.year, effet.month) == (premier.year, premier.month):
                raise Refus(f"{x['document']} prend effet en cours de mois ({x['effet']}) : "
                            "prorata à calculer par un gestionnaire de paie, pas par l'agent")
        if en_vigueur is None:
            raise Refus(f"aucun contrat en vigueur au {premier.isoformat()}")
        return _euros(en_vigueur["brut_mensuel"]), en_vigueur["document"]

    def verifier(self, matricule: str, mois: str) -> dict:
        b = self.bulletin(matricule, mois)
        matricule, mois = b["matricule"], b["mois"]
        prevu, document = self._prevu(self._salarie(matricule), mois)
        verse = _euros(b["brut_verse"])
        ecart = prevu - verse
        existante = self.depot.regularisation(matricule, mois)
        if ecart == 0:
            conclusion = "conforme"
        elif ecart < 0:
            conclusion = "trop-perçu : à traiter par un gestionnaire de paie, pas par l'agent"
        elif existante:
            conclusion = "régularisation déjà enregistrée"
        elif ecart > self.plafond:
            conclusion = f"écart au-dessus du plafond de l'agent ({self.plafond} EUR) : à traiter par un gestionnaire de paie"
        else:
            conclusion = "régularisation possible, avec l'accord d'un humain"
        return {"matricule": matricule, "nom": b["nom"], "mois": mois, "document_applicable": document,
                "brut_prevu": str(prevu), "brut_verse": str(verse), "ecart": str(ecart),
                "devise": "EUR", "conclusion": conclusion}

    # --- Écriture ----------------------------------------------------------------
    def regulariser(self, matricule: str, mois: str, montant: str, motif: str) -> dict:
        v = self.verifier(matricule, mois)
        matricule, mois, ecart = v["matricule"], v["mois"], _euros(v["ecart"])
        motif = " ".join((motif or "").split())
        if not 10 <= len(motif) <= 300:
            raise Refus("motif : 10 à 300 caractères")
        if ecart <= 0 or ecart > self.plafond or v["conclusion"] == "régularisation déjà enregistrée":
            raise Refus(f"aucune régularisation possible : {v['conclusion']}")
        if _euros(montant) != ecart:
            raise Refus(f"montant refusé : l'écart calculé est de {ecart} EUR")
        creee = self.depot.creer_regularisation(matricule, mois, {
            "matricule": matricule, "mois": mois, "montant": str(ecart), "devise": "EUR",
            "document_applicable": v["document_applicable"], "motif": motif,
            "statut": "à intégrer au prochain bulletin", "origine": "agent-rh, après approbation dans kagent",
            "enregistree_le": self.maintenant().isoformat(timespec="seconds"),
        })
        if not creee:   # deux demandes simultanées : le stockage tranche
            raise Refus("aucune régularisation possible : régularisation déjà enregistrée")
        return {"enregistree": True, "matricule": matricule, "mois": mois, "montant": str(ecart), "devise": "EUR"}
