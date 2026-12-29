variable "developers_group_object_id" {
  type        = string
  description = "Object ID of the Entra ID group with developers."
}

variable "ci_principal_id" {
  type        = string
  description = "Object ID of the CI/CD service principal."
}

resource "azurerm_role_assignment" "developers_reader" {
  scope                = azurerm_resource_group.app.id
  role_definition_name = "Reader"
  principal_id         = var.developers_group_object_id
}

resource "azurerm_role_assignment" "ci_contributor" {
  scope                = azurerm_resource_group.app.id
  role_definition_name = "Contributor"
  principal_id         = var.ci_principal_id
}

resource "azurerm_key_vault" "main" {
  name                          = "kv-orders-dev"
  location                      = azurerm_resource_group.app.location
  resource_group_name           = azurerm_resource_group.app.name
  tenant_id                     = data.azurerm_client_config.current.tenant_id
  sku_name                      = "standard"
  soft_delete_retention_days    = 90
  purge_protection_enabled      = true
  rbac_authorization_enabled    = true
  public_network_access_enabled = true
  tags                          = local.tags

  network_acls {
    default_action             = "Deny"
    bypass                     = "AzureServices"
    virtual_network_subnet_ids = [azurerm_subnet.data.id, azurerm_subnet.web_integration.id]
  }
}

resource "azurerm_role_assignment" "web_kv_secrets" {
  scope                = azurerm_key_vault.main.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_linux_web_app.web.identity[0].principal_id
}

resource "azurerm_role_assignment" "api_kv_secrets" {
  scope                = azurerm_key_vault.main.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_linux_virtual_machine.api.identity[0].principal_id
}

resource "azurerm_role_assignment" "web_invoices_blob" {
  scope                = azurerm_storage_account.invoices.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_linux_web_app.web.identity[0].principal_id
}

resource "azurerm_role_assignment" "api_logs_blob" {
  scope                = azurerm_storage_account.logs.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_linux_virtual_machine.api.identity[0].principal_id
}
