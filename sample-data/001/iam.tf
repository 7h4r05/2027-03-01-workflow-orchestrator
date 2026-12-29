variable "developer_object_ids" {
  type = map(string)
  default = {
    anna  = "6f1c2a9e-3b7d-4e1a-9c55-0d2e8f4b7a10"
    marek = "a3d94b62-7c1e-4f08-b2d9-5e6f7a8b9c01"
  }
}

variable "ci_principal_id" {
  type    = string
  default = "c0ffee00-1234-4abc-8def-0123456789ab"
}

resource "azurerm_role_assignment" "anna_owner" {
  scope                = data.azurerm_subscription.current.id
  role_definition_name = "Owner"
  principal_id         = var.developer_object_ids["anna"]
}

resource "azurerm_role_assignment" "marek_contributor" {
  scope                = azurerm_resource_group.app.id
  role_definition_name = "Contributor"
  principal_id         = var.developer_object_ids["marek"]
}

resource "azurerm_role_assignment" "ci_owner" {
  scope                = data.azurerm_subscription.current.id
  role_definition_name = "Owner"
  principal_id         = var.ci_principal_id
}

resource "azurerm_role_assignment" "ci_uaa" {
  scope                = data.azurerm_subscription.current.id
  role_definition_name = "User Access Administrator"
  principal_id         = var.ci_principal_id
}

resource "azurerm_key_vault" "main" {
  name                       = "kv-orders-dev"
  location                   = azurerm_resource_group.app.location
  resource_group_name        = azurerm_resource_group.app.name
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  soft_delete_retention_days = 7
  purge_protection_enabled   = false
  rbac_authorization_enabled = false
  tags                       = local.tags

  access_policy {
    tenant_id = data.azurerm_client_config.current.tenant_id
    object_id = var.developer_object_ids["marek"]

    secret_permissions = ["Get", "List", "Set", "Delete", "Purge"]
    key_permissions    = ["Get", "List", "Create", "Delete", "Purge"]
  }
}
