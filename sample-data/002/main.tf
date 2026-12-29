terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
  }
}

provider "azurerm" {
  features {}
}

data "azurerm_client_config" "current" {}

locals {
  location = "westeurope"
  tags = {
    project     = "orders"
    environment = "dev"
    owner       = "platform-team"
  }
}

resource "azurerm_resource_group" "app" {
  name     = "rg-orders-dev"
  location = local.location
  tags     = local.tags
}
