"""Le serveur MCP réel, un client MCP réel, un Azure Storage émulé (Azurite).

    npx azurite --inMemoryPersistence --skipApiVersionCheck &
    AZURITE=1 pytest test_bout_en_bout.py

Seule l'authentification diffère : Azurite prend sa clé de développement publique,
le pod prend son identité managée (preuve.py le vérifie dans le cluster).
"""
import asyncio
import json
import logging
import os
import threading
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("AZURITE"), reason="AZURITE non défini")
DONNEES = Path(__file__).resolve().parents[1] / "donnees"


@pytest.fixture
def serveur(caplog):
    import uvicorn
    from azure.storage.blob import BlobServiceClient
    from paie import Paie
    from server import DepotAzure, creer_serveur

    caplog.set_level(logging.INFO, logger="rh-mcp")
    service = BlobServiceClient.from_connection_string("UseDevelopmentStorage=true")
    suffixe = str(time.time_ns())
    dossiers, regul = service.create_container(f"dossiers-{suffixe}"), service.create_container(f"regul-{suffixe}")
    for p in DONNEES.rglob("*.json"):
        dossiers.upload_blob(p.relative_to(DONNEES).as_posix(), p.read_bytes())
    mcp = creer_serveur(Paie(DepotAzure(service, dossiers.container_name, regul.container_name), "Paris"))
    u = uvicorn.Server(uvicorn.Config(mcp.streamable_http_app(), host="127.0.0.1", port=18080, log_level="warning"))
    t = threading.Thread(target=u.run, daemon=True)
    t.start()
    while not u.started:
        time.sleep(0.05)
    yield regul
    u.should_exit = True
    t.join(5)


def test_la_demo(serveur, caplog):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    async def jouer():
        async with streamablehttp_client("http://127.0.0.1:18080/mcp") as (r, w, _), ClientSession(r, w) as s:
            await s.initialize()

            async def outil(nom, **args):
                res = await s.call_tool(nom, args)
                assert not res.isError, res
                return json.loads(res.content[0].text)

            assert len((await s.list_tools()).tools) == 5
            v = await outil("verifier_paie", matricule="RH-001", mois="2026-11")
            assert v["ecart"] == "150.00"
            assert "refuse" in await outil("verifier_paie", matricule="RH-006", mois="2026-11")
            demande = dict(matricule="RH-001", mois="2026-11", motif="Avenant du 12 octobre 2026 non appliqué")
            assert "refuse" in await outil("enregistrer_regularisation", montant="1500.00", **demande)
            assert (await outil("enregistrer_regularisation", montant="150.00", **demande))["enregistree"]
            assert "refuse" in await outil("enregistrer_regularisation", montant="150.00", **demande)

    asyncio.run(jouer())
    blobs = list(serveur.list_blobs())
    assert [b.name for b in blobs] == ["2026-11/RH-001.json"]
    ecrit = json.loads(serveur.download_blob(blobs[0].name).readall())
    assert ecrit["montant"] == "150.00" and ecrit["document_applicable"] == "Avenant du 12 octobre 2026"
    journal = "\n".join(r.getMessage() for r in caplog.records if r.name == "rh-mcp")
    assert "issue=refus" in journal and "issue=ok" in journal
    assert not any(x in journal for x in ("3200", "3050", "150.00", "Avenant"))


def test_le_stockage_refuse_l_ecrasement(serveur):
    from azure.storage.blob import BlobServiceClient
    from server import DepotAzure
    service = BlobServiceClient.from_connection_string("UseDevelopmentStorage=true")
    d = DepotAzure(service, serveur.container_name, serveur.container_name)
    assert d.creer_regularisation("RH-002", "2026-11", {"n": 1}) is True
    assert d.creer_regularisation("RH-002", "2026-11", {"n": 2}) is False
    assert d.regularisation("RH-002", "2026-11") == {"n": 1}
