# -----------------------------------------------------------------------------
# Démo E — l'identité et le stockage de l'agent RH.
#
#   pod rh-mcp ── ServiceAccount <équipe>/rh-mcp
#        │ jeton Kubernetes projeté, échangé contre un jeton Entra ID
#        ▼
#   id-<équipe>-rh ──┬─ lit     le conteneur dossiers-rh      (Reader)
#                    └─ écrit   le conteneur regularisations  (Contributor)
#
# Aucune clé : celles du compte de stockage sont désactivées. Les rôles portent
# sur UN conteneur, pas sur le compte. L'identité est distincte de celle du
# serveur « docs » de l'équipe (id-<équipe>-mcp) : un autre pod du namespace,
# avec un autre ServiceAccount, n'obtient pas de jeton pour elle.
#
# Lancé par une personne Owner (prepare.ps1), pas par le pipeline Agent Ready.
# -----------------------------------------------------------------------------

provider "azurerm" {
  subscription_id     = var.plateforme.subscription_id
  storage_use_azuread = true # les clés du compte sont désactivées
  features {}
}

data "azurerm_client_config" "current" {}

locals {
  p               = var.plateforme
  service_account = "rh-mcp" # deploy/serviceaccount.yaml
  storage_account = "strh${substr(sha256("${local.p.subscription_id}/${var.equipe}/rh"), 0, 12)}"
  tags            = { equipe = var.equipe, "cree-par" = "demo-e-agent-rh", donnees = "fictives" }

  role_ids = {
    storage_blob_data_contributor = "ba92f5b4-2d11-453d-a403-e96b0029c9fe"
    storage_blob_data_reader      = "2a2b9908-6ea1-4ae2-8e65-a410df84e7d1"
  }
  role_def = { for k, v in local.role_ids : k => "/subscriptions/${local.p.subscription_id}/providers/Microsoft.Authorization/roleDefinitions/${v}" }
}

# --- L'identité du pod ---------------------------------------------------------
resource "azurerm_user_assigned_identity" "rh" {
  name                = "id-${var.equipe}-rh"
  location            = local.p.location
  resource_group_name = local.p.teams_resource_group_name
  tags                = local.tags
}

# Un seul sujet : ce ServiceAccount, dans ce namespace, sur ce cluster.
resource "azurerm_federated_identity_credential" "rh" {
  name                      = "aks-rh-mcp"
  user_assigned_identity_id = azurerm_user_assigned_identity.rh.id
  issuer                    = local.p.aks_oidc_issuer_url
  subject                   = "system:serviceaccount:${var.equipe}:${local.service_account}"
  audience                  = ["api://AzureADTokenExchange"]
}

# --- Les données fictives --------------------------------------------------------
resource "azurerm_storage_account" "rh" {
  name                            = local.storage_account
  resource_group_name             = local.p.teams_resource_group_name
  location                        = local.p.location
  account_kind                    = "StorageV2"
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  shared_access_key_enabled       = false
  default_to_oauth_authentication = true
  allow_nested_items_to_be_public = false
  https_traffic_only_enabled      = true
  min_tls_version                 = "TLS1_2"
  tags                            = local.tags

  # Contributor peut aussi écraser et supprimer : une régularisation effacée
  # reste récupérable pendant sept jours.
  blob_properties {
    versioning_enabled = true
    delete_retention_policy {
      days = 7
    }
  }
}

resource "azurerm_storage_container" "dossiers" {
  name                  = "dossiers-rh"
  storage_account_id    = azurerm_storage_account.rh.id
  container_access_type = "private"
}

resource "azurerm_storage_container" "regularisations" {
  name                  = "regularisations"
  storage_account_id    = azurerm_storage_account.rh.id
  container_access_type = "private"
}

# --- Les droits du pod : un conteneur en lecture, un autre en écriture -----------
resource "azurerm_role_assignment" "rh_lit_dossiers" {
  scope              = azurerm_storage_container.dossiers.id
  role_definition_id = local.role_def.storage_blob_data_reader
  principal_id       = azurerm_user_assigned_identity.rh.principal_id
  principal_type     = "ServicePrincipal"
}

resource "azurerm_role_assignment" "rh_ecrit_regularisations" {
  scope              = azurerm_storage_container.regularisations.id
  role_definition_id = local.role_def.storage_blob_data_contributor
  principal_id       = azurerm_user_assigned_identity.rh.principal_id
  principal_type     = "ServicePrincipal"
}

# --- Les droits du présentateur : déposer les données, remettre à zéro -----------
# Owner ne donne aucun accès aux données des blobs.
resource "azurerm_role_assignment" "presentateur" {
  for_each = {
    dossiers        = azurerm_storage_container.dossiers.id
    regularisations = azurerm_storage_container.regularisations.id
  }
  scope              = each.value
  role_definition_id = local.role_def.storage_blob_data_contributor
  principal_id       = data.azurerm_client_config.current.object_id
  principal_type     = var.presentateur_type
}
