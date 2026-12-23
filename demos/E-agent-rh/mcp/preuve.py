"""Ce que l'identité du pod peut faire, et ce qu'Azure lui refuse.

    kubectl -n equipe-rh exec deploy/rh-mcp -- python preuve.py
"""
from __future__ import annotations

import os
import sys

from azure.core.exceptions import HttpResponseError

from server import service_azure


def main() -> int:
    print(f"identité (client id)  : {os.environ.get('AZURE_CLIENT_ID', 'absente')}")
    print(f"jeton projeté         : {os.environ.get('AZURE_FEDERATED_TOKEN_FILE', 'absent')}")
    service = service_azure()
    dossiers = service.get_container_client(os.environ.get("CONTENEUR_DOSSIERS", "dossiers-rh"))
    regularisations = service.get_container_client(os.environ.get("CONTENEUR_REGULARISATIONS", "regularisations"))

    def doit_etre_refuse(quoi: str, f) -> bool:
        try:
            f()
        except HttpResponseError as e:
            print(f"{quoi:<22}: {'refusé par Azure' if e.status_code == 403 else 'erreur'} ({e.status_code} {e.error_code})")
            return e.status_code == 403
        print(f"{quoi:<22}: ACCEPTÉ, les rôles sont trop larges")
        return False

    lus = sum(1 for _ in dossiers.list_blobs())
    print(f"lire les dossiers     : ok ({lus} fichiers)")
    print(f"lire les régul.       : ok ({sum(1 for _ in regularisations.list_blobs())} fichiers)")
    refus = [
        doit_etre_refuse("modifier un dossier", lambda: dossiers.upload_blob("preuve-a-refuser.txt", b"x", overwrite=True)),
        doit_etre_refuse("lister les conteneurs", lambda: list(service.list_containers())),
    ]
    return 0 if lus and all(refus) else 1


if __name__ == "__main__":
    sys.exit(main())
