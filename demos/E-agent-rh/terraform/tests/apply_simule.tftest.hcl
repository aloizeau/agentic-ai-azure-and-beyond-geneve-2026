# terraform init -backend=false && terraform test   (aucun appel à Azure : provider simulé)
mock_provider "azurerm" {
  mock_resource "azurerm_storage_container" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg/providers/Microsoft.Storage/storageAccounts/strh/blobServices/default/containers/c" }
  }
  mock_resource "azurerm_storage_account" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg/providers/Microsoft.Storage/storageAccounts/strh0123456789ab" }
  }
  mock_resource "azurerm_user_assigned_identity" {
    defaults = {
      id           = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg/providers/Microsoft.ManagedIdentity/userAssignedIdentities/id-equipe-rh-rh"
      principal_id = "11111111-1111-1111-1111-111111111111"
      client_id    = "22222222-2222-2222-2222-222222222222"
    }
  }
  mock_data "azurerm_client_config" {
    defaults = { object_id = "33333333-3333-3333-3333-333333333333" }
  }
}
run "apply_simule" {
  command = apply
  variables {
    plateforme = { subscription_id = "00000000-0000-0000-0000-000000000000", tenant_id = "t", location = "swedencentral", teams_resource_group_name = "rg-x-equipes", aks_oidc_issuer_url = "https://swedencentral.oic.prod-aks.azure.com/t/i/" }
  }
  assert {
    condition     = azurerm_federated_identity_credential.rh.subject == "system:serviceaccount:equipe-rh:rh-mcp"
    error_message = "sujet"
  }
  assert {
    condition     = can(regex("^[a-z0-9]{3,24}$", azurerm_storage_account.rh.name)) && azurerm_storage_account.rh.shared_access_key_enabled == false
    error_message = "stockage"
  }
}
