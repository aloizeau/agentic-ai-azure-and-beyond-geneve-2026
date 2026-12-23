"""Les règles de l'agent RH, sur les données fictives du dépôt. Ni Azure, ni modèle."""
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from paie import Paie, Refus

DONNEES = Path(__file__).resolve().parents[1] / "donnees"
MOTIF = "Avenant du 12 octobre 2026 non appliqué en novembre"


class DepotFichiers:
    def __init__(self):
        self.ecrits = {}

    def _lire(self, p):
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None

    def lister_matricules(self):
        return [p.stem for p in (DONNEES / "salaries").glob("*.json")]

    def salarie(self, m):
        return self._lire(DONNEES / "salaries" / f"{m}.json")

    def bulletin(self, m, mois):
        return self._lire(DONNEES / "bulletins" / mois / f"{m}.json")

    def regularisation(self, m, mois):
        return self.ecrits.get((m, mois))

    def creer_regularisation(self, m, mois, contenu):
        if (m, mois) in self.ecrits:
            return False
        self.ecrits[(m, mois)] = contenu
        return True


@pytest.fixture
def depot():
    return DepotFichiers()


@pytest.fixture
def paie(depot):
    return Paie(depot, "Paris", maintenant=lambda: datetime(2027, 2, 2, 19, 0, tzinfo=timezone.utc))


def test_le_scenario_de_la_demo(paie, depot):
    v = paie.verifier("RH-001", "2026-11")
    assert (v["brut_prevu"], v["brut_verse"], v["ecart"]) == ("3200.00", "3050.00", "150.00")
    assert v["document_applicable"] == "Avenant du 12 octobre 2026"
    assert v["conclusion"].startswith("régularisation possible")
    assert depot.ecrits == {}                                 # vérifier n'écrit rien
    assert paie.regulariser("RH-001", "2026-11", "150.00", MOTIF)["enregistree"]
    assert depot.ecrits[("RH-001", "2026-11")]["montant"] == "150.00"


@pytest.mark.parametrize("matricule,ecart,debut", [
    ("RH-002", "0.00", "conforme"),                           # rien à signaler
    ("RH-003", "0.00", "conforme"),                           # avenant signé en novembre, effet en décembre
    ("RH-005", "-100.00", "trop-perçu"),                      # jamais de retenue par l'agent
])
def test_les_autres_salaries(paie, matricule, ecart, debut):
    v = paie.verifier(matricule, "2026-11")
    assert v["ecart"] == ecart and v["conclusion"].startswith(debut)
    with pytest.raises(Refus):
        paie.regulariser(matricule, "2026-11", "10.00", MOTIF)


def test_effet_en_cours_de_mois_pas_de_prorata_invente(paie):
    with pytest.raises(Refus, match="prorata"):
        paie.verifier("RH-004", "2026-11")


def test_hors_perimetre_et_inconnu_donnent_la_meme_reponse(paie):
    assert "Jeanne" not in json.dumps(paie.lister(), ensure_ascii=False)
    messages = []
    for m in ("RH-006", "RH-999"):
        for f in (lambda: paie.contrat(m), lambda: paie.bulletin(m, "2026-11"), lambda: paie.verifier(m, "2026-11")):
            with pytest.raises(Refus) as e:
                f()
            messages.append(str(e.value).replace(m, "X"))
    assert len(set(messages)) == 1                            # on ne révèle pas qui existe à Lyon


def test_aucune_donnee_inutile_au_modele(paie):
    reponses = [paie.lister(), paie.regulariser("RH-001", "2026-11", "150.00", MOTIF)]
    for s in paie.lister():
        reponses += [paie.contrat(s["matricule"]), paie.bulletin(s["matricule"], "2026-11")]
    texte = json.dumps(reponses, ensure_ascii=False)
    for p in DONNEES.rglob("*.json"):
        d = json.loads(p.read_text(encoding="utf-8"))
        for champ in ("numero_securite_sociale", "iban", "adresse"):
            assert champ not in texte and (champ not in d or d[champ] not in texte)


@pytest.mark.parametrize("montant", ["149.99", "1500.00", "-150.00", "NaN", "Infinity", "150.001", "cent cinquante", ""])
def test_le_montant_est_celui_de_l_ecart(paie, depot, montant):
    with pytest.raises(Refus):
        paie.regulariser("RH-001", "2026-11", montant, MOTIF)
    assert depot.ecrits == {}


def test_une_seule_regularisation(paie):
    paie.regulariser("RH-001", "2026-11", "150.00", MOTIF)
    assert paie.verifier("RH-001", "2026-11")["conclusion"] == "régularisation déjà enregistrée"
    with pytest.raises(Refus, match="déjà"):
        paie.regulariser("RH-001", "2026-11", "150.00", MOTIF)


def test_demandes_simultanees(paie, depot):
    depot.regularisation = lambda m, mois: None               # l'autre demande n'est pas encore visible
    paie.regulariser("RH-001", "2026-11", "150.00", MOTIF)
    with pytest.raises(Refus, match="déjà"):
        paie.regulariser("RH-001", "2026-11", "150.00", MOTIF)


def test_plafond(depot):
    with pytest.raises(Refus, match="plafond"):
        Paie(depot, "Paris", plafond="100.00").regulariser("RH-001", "2026-11", "150.00", MOTIF)


@pytest.mark.parametrize("matricule,mois", [("../RH-001", "2026-11"), ("RH-001/../RH-006", "2026-11"), ("RH-001\n", "2026-13"),
                                            ("RH-001", "../2026-11"), ("RH-001", "2026-11/x"), ("", ""), ("RH-٠٠١", "2026-11")])
def test_les_arguments_ne_deviennent_pas_des_chemins(paie, matricule, mois):
    with pytest.raises(Refus):
        paie.verifier(matricule, mois)


def test_motif_obligatoire(paie):
    with pytest.raises(Refus, match="motif"):
        paie.regulariser("RH-001", "2026-11", "150.00", "ok")


def test_perimetre_obligatoire(depot):
    with pytest.raises(ValueError):
        Paie(depot, "")


def test_donnees_manifestement_fictives():
    for p in DONNEES.rglob("*.json"):
        d = json.loads(p.read_text(encoding="utf-8"))
        assert d["fictif"] is True, p
        assert d["iban"].startswith("FR00 0000"), p           # clé 00 : IBAN impossible
        assert d.get("numero_securite_sociale", "0").startswith("0"), p   # un vrai numéro commence par 1 ou 2
