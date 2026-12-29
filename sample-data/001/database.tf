resource "azurerm_mssql_server" "main" {
  name                          = "sql-orders-dev"
  resource_group_name           = azurerm_resource_group.app.name
  location                      = azurerm_resource_group.app.location
  version                       = "12.0"
  administrator_login           = "sqladmin"
  administrator_login_password  = "Orders2026!"
  minimum_tls_version           = "1.2"
  public_network_access_enabled = true
  tags                          = local.tags
}

resource "azurerm_mssql_firewall_rule" "all" {
  name             = "allow-all"
  server_id        = azurerm_mssql_server.main.id
  start_ip_address = "0.0.0.0"
  end_ip_address   = "255.255.255.255"
}

resource "azurerm_mssql_database" "orders" {
  name        = "sqldb-orders"
  server_id   = azurerm_mssql_server.main.id
  sku_name    = "P2"
  max_size_gb = 250
  tags        = local.tags
}
