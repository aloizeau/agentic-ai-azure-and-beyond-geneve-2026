"""Serveur MCP « rh » : contrats, bulletins et régularisations, données FICTIVES.

Les fichiers sont dans un compte de stockage dont les clés sont désactivées. Le
pod les lit avec son identité managée (Workload Identity) : le webhook AKS lui
projette un jeton Kubernetes, échangé contre un jeton Entra ID. Aucun secret
dans l'image, les manifestes ou l'environnement.

  dossiers-rh/salaries/RH-001.json              lecture  (Blob Data Reader)
  dossiers-rh/bulletins/2026-11/RH-001.json     lecture
  regularisations/2026-11/RH-001.json           écriture (Blob Data Contributor)
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any, Callable

from azure.core.exceptions import AzureError, ResourceExistsError, ResourceNotFoundError
from azure.identity import WorkloadIdentityCredential
from azure.storage.blob import BlobServiceClient, ContentSettings
from mcp.server.fastmcp import FastMCP

from paie import Paie, Refus

MAX_OCTETS = 64 * 1024   # un dossier fictif fait moins de 2 Kio

log = logging.getLogger("rh-mcp")


class DepotAzure:
    def __init__(self, service: BlobServiceClient, dossiers: str, regularisations: str) -> None:
        self.dossiers = service.get_container_client(dossiers)
        self.regularisations = service.get_container_client(regularisations)

    @staticmethod
    def _lire(conteneur, nom: str) -> dict | None:
        try:
            return json.loads(conteneur.download_blob(nom, offset=0, length=MAX_OCTETS).readall())
        except ResourceNotFoundError:
            return None

    def lister_matricules(self) -> list[str]:
        return [b.name.removeprefix("salaries/").removesuffix(".json")
                for b in self.dossiers.list_blobs(name_starts_with="salaries/") if b.name.endswith(".json")]

    def salarie(self, matricule: str) -> dict | None:
        return self._lire(self.dossiers, f"salaries/{matricule}.json")

    def bulletin(self, matricule: str, mois: str) -> dict | None:
        return self._lire(self.dossiers, f"bulletins/{mois}/{matricule}.json")

    def regularisation(self, matricule: str, mois: str) -> dict | None:
        return self._lire(self.regularisations, f"{mois}/{matricule}.json")

    def creer_regularisation(self, matricule: str, mois: str, contenu: dict) -> bool:
        try:
            self.regularisations.upload_blob(
                f"{mois}/{matricule}.json", json.dumps(contenu, ensure_ascii=False, indent=2).encode(),
                overwrite=False, content_settings=ContentSettings(content_type="application/json"))
            return True
        except ResourceExistsError:
            return False


def service_azure() -> BlobServiceClient:
    """WorkloadIdentityCredential, et pas DefaultAzureCredential : si le webhook n'a
    pas projeté l'identité, le pod échoue au démarrage au lieu d'en chercher une autre
    (celle du nœud, par exemple)."""
    return BlobServiceClient(f"https://{os.environ['STORAGE_ACCOUNT']}.blob.core.windows.net",
                             credential=WorkloadIdentityCredential())


def creer_serveur(paie: Paie) -> FastMCP:
    mcp = FastMCP("rh", host="0.0.0.0", port=8080, stateless_http=True)

    def appel(outil: str, sujet: str, f: Callable[[], Any]) -> Any:
        # Journal : qui est concerné et l'issue. Jamais un salaire ni un motif.
        try:
            resultat = f()
            log.info("outil=%s sujet=%s issue=ok", outil, sujet)
            return resultat
        except Refus as e:
            log.info("outil=%s sujet=%s issue=refus", outil, sujet)
            return {"refuse": str(e)}
        except AzureError as e:
            log.error("outil=%s sujet=%s issue=stockage erreur=%s", outil, sujet, type(e).__name__)
            return {"erreur": "stockage RH injoignable ou accès refusé : préviens l'équipe plateforme"}

    def sujet(matricule: str, mois: str = "") -> str:
        return repr(f"{matricule} {mois}".strip()[:20])   # repr : pas de saut de ligne dans le journal

    @mcp.tool()
    def lister_salaries() -> list[dict] | dict:
        """Salariés que l'agent a le droit de consulter : matricule, nom, emploi."""
        return appel("lister_salaries", "-", paie.lister)

    @mcp.tool()
    def lire_contrat(matricule: str) -> dict:
        """Salaires prévus par le contrat et les avenants, avec leur date d'effet. matricule : RH-001."""
        return appel("lire_contrat", sujet(matricule), lambda: paie.contrat(matricule))

    @mcp.tool()
    def lire_bulletin(matricule: str, mois: str) -> dict:
        """Salaire brut versé un mois donné. mois : AAAA-MM."""
        return appel("lire_bulletin", sujet(matricule, mois), lambda: paie.bulletin(matricule, mois))

    @mcp.tool()
    def verifier_paie(matricule: str, mois: str) -> dict:
        """Compare le bulletin au contrat ou à l'avenant en vigueur : prévu, versé, écart, conclusion."""
        return appel("verifier_paie", sujet(matricule, mois), lambda: paie.verifier(matricule, mois))

    @mcp.tool()
    def enregistrer_regularisation(matricule: str, mois: str, montant: str, motif: str) -> dict:
        """Enregistre une régularisation de salaire. ÉCRITURE, soumise à l'accord d'un humain.

        montant : exactement l'écart renvoyé par verifier_paie, par exemple 150.00.
        motif : une phrase qui cite le document applicable.
        """
        return appel("enregistrer_regularisation", sujet(matricule, mois),
                     lambda: paie.regulariser(matricule, mois, montant, motif))

    return mcp


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("azure").setLevel(logging.WARNING)   # ses URL contiennent les matricules
    depot = DepotAzure(service_azure(), os.environ.get("CONTENEUR_DOSSIERS", "dossiers-rh"),
                       os.environ.get("CONTENEUR_REGULARISATIONS", "regularisations"))
    paie = Paie(depot, os.environ["PERIMETRE"], plafond=os.environ.get("PLAFOND_EUR", "500.00"))
    creer_serveur(paie).run(transport="streamable-http")


if __name__ == "__main__":
    main()
