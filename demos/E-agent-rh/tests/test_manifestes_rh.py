"""Terraform, manifestes, scripts et serveur racontent la même histoire, sans cluster."""
import re
from pathlib import Path

import yaml

E = Path(__file__).resolve().parents[1]
REPO = E.parents[1]


def docs(nom):
    return [d for d in yaml.safe_load_all((E / "deploy" / nom).read_text(encoding="utf-8")) if d]


def texte(chemin):
    return (E / chemin).read_text(encoding="utf-8")


def test_marqueurs_tous_remplaces_par_prepare():
    marques = {m for p in (E / "deploy").glob("*.yaml") for m in re.findall(r"__[A-Z][A-Z_]+__", p.read_text(encoding="utf-8"))}
    assert marques == set(re.findall(r'"(__[A-Z][A-Z_]+__)"\s*=', texte("prepare.ps1")))


def test_kustomization_complete():
    k = docs("kustomization.yaml")[0]
    assert sorted(k["resources"]) == sorted(p.name for p in (E / "deploy").glob("*.yaml") if p.name != "kustomization.yaml")


def test_l_identite_du_pod_est_celle_de_la_federation():
    sa = docs("serviceaccount.yaml")[0]
    pod = docs("rh-mcp.yaml")[0]["spec"]["template"]
    nom = re.search(r'service_account\s*=\s*"([^"]+)"', texte("terraform/main.tf")).group(1)
    assert sa["metadata"]["name"] == pod["spec"]["serviceAccountName"] == nom
    assert sa["metadata"]["annotations"]["azure.workload.identity/client-id"] == "__CLIENT_ID__"
    assert pod["metadata"]["labels"]["azure.workload.identity/use"] == "true"   # sans lui, pas de jeton
    assert 'system:serviceaccount:${var.equipe}:${local.service_account}' in texte("terraform/main.tf")


def test_aucun_secret_de_stockage():
    tf = texte("terraform/main.tf")
    assert re.search(r"shared_access_key_enabled\s*=\s*false", tf)
    env = docs("rh-mcp.yaml")[0]["spec"]["template"]["spec"]["containers"][0]["env"]
    assert all("valueFrom" not in e for e in env)
    tout = "".join(p.read_text(encoding="utf-8") for d in ("deploy", "mcp", "terraform") for p in (E / d).glob("*.*"))
    assert not re.search(r"AccountKey|connection_string|from_connection_string|primary_access_key|sas_token", tout)


def test_le_pod_ne_peut_ecrire_que_les_regularisations():
    roles = re.findall(r'scope\s*=\s*azurerm_storage_container\.(\w+)\.id\s+role_definition_id = local\.role_def\.(\w+)\s+principal_id\s*=\s*azurerm_user_assigned_identity\.rh',
                       texte("terraform/main.tf"))
    assert sorted(roles) == [("dossiers", "storage_blob_data_reader"), ("regularisations", "storage_blob_data_contributor")]


def test_conteneurs_identiques_partout():
    tf = set(re.findall(r'resource "azurerm_storage_container" "\w+" \{\s+name\s+= "([^"]+)"', texte("terraform/main.tf")))
    env = {e["name"]: e["value"] for e in docs("rh-mcp.yaml")[0]["spec"]["template"]["spec"]["containers"][0]["env"]}
    assert tf == {env["CONTENEUR_DOSSIERS"], env["CONTENEUR_REGULARISATIONS"]}


def test_l_agent_connait_les_outils_du_serveur_et_l_ecriture_est_approuvee():
    outils = set(re.findall(r"@mcp\.tool\(\)\s+def (\w+)", texte("mcp/server.py")))
    t = docs("agent-rh.yaml")[0]["spec"]["declarative"]["tools"][0]["mcpServer"]
    assert set(t["toolNames"]) == outils
    assert t["requireApproval"] == ["enregistrer_regularisation"]


def test_les_salaires_ne_sont_pas_publies():
    service = next(d for d in docs("rh-mcp.yaml") if d["kind"] == "Service")
    assert "agentic.io/publier-mcp" not in service["metadata"]["labels"]        # /mcp-equipes (LibreChat)
    assert "agent-rh" not in (REPO / "gateway/deploy/autorisations-mcp.yaml").read_text(encoding="utf-8")  # /mcp
    np = docs("networkpolicy.yaml")[0]["spec"]
    sources = np["ingress"][0]["from"]
    assert len(np["ingress"]) == 1 and len(sources) == 2
    assert "agentgateway" not in str(np)


def test_le_modele_passe_par_la_passerelle():
    m = docs("modelconfig.yaml")[0]
    assert m["spec"]["openAI"]["baseUrl"].startswith("http://agentgateway-proxy.agentgateway-system.")
    assert docs("agent-rh.yaml")[0]["spec"]["declarative"]["modelConfig"] == m["metadata"]["name"]
