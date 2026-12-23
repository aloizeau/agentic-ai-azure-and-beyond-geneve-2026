output "client_id" { value = azurerm_user_assigned_identity.rh.client_id }
output "principal_id" { value = azurerm_user_assigned_identity.rh.principal_id }
output "identite" { value = azurerm_user_assigned_identity.rh.name }
output "resource_group_name" { value = local.p.teams_resource_group_name }
output "storage_account" { value = azurerm_storage_account.rh.name }
output "storage_account_id" { value = azurerm_storage_account.rh.id }
