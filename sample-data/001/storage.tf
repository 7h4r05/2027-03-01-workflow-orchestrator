resource "azurerm_storage_account" "invoices" {
  name                            = "stordersinvoicesdev"
  resource_group_name             = azurerm_resource_group.app.name
  location                        = azurerm_resource_group.app.location
  account_tier                    = "Standard"
  account_replication_type        = "GRS"
  min_tls_version                 = "TLS1_0"
  https_traffic_only_enabled      = false
  allow_nested_items_to_be_public = true
  public_network_access_enabled   = true
  shared_access_key_enabled       = true
  tags                            = local.tags
}

resource "azurerm_storage_container" "invoices" {
  name                  = "invoices"
  storage_account_id    = azurerm_storage_account.invoices.id
  container_access_type = "blob"
}

resource "azurerm_storage_account" "logs" {
  name                            = "storderslogsdev"
  resource_group_name             = azurerm_resource_group.app.name
  location                        = azurerm_resource_group.app.location
  account_tier                    = "Premium"
  account_kind                    = "BlockBlobStorage"
  account_replication_type        = "ZRS"
  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  allow_nested_items_to_be_public = false
  public_network_access_enabled   = true
  tags                            = local.tags

  network_rules {
    default_action             = "Allow"
    virtual_network_subnet_ids = [azurerm_subnet.data.id]
  }
}

resource "azurerm_storage_container" "logs" {
  name                  = "app-logs"
  storage_account_id    = azurerm_storage_account.logs.id
  container_access_type = "private"
}
