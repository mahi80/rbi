terraform {
  required_version = ">= 1.5.0"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 3.80"
    }
  }
}

provider "azurerm" {
  features {
    key_vault { purge_soft_delete_on_destroy = true }
  }
}

locals {
  prefix = "acp-${var.client_name}"
  db_name = "acp"
  db_license_name = "acp_licenses"
}

# ── Resource Group ──────────────────────────────────────

resource "azurerm_resource_group" "rg" {
  name     = "rg-${local.prefix}"
  location = var.location
  tags     = var.tags
}

# ── Log Analytics ───────────────────────────────────────

resource "azurerm_log_analytics_workspace" "logs" {
  name                = "law-${local.prefix}"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  tags                = var.tags
}

# ── Key Vault ───────────────────────────────────────────

data "azurerm_client_config" "current" {}

resource "azurerm_key_vault" "kv" {
  name                       = "kv-${replace(local.prefix, "-", "")}"
  location                   = azurerm_resource_group.rg.location
  resource_group_name        = azurerm_resource_group.rg.name
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  purge_protection_enabled   = false
  soft_delete_retention_days = 7
  tags                       = var.tags

  access_policy {
    tenant_id = data.azurerm_client_config.current.tenant_id
    object_id = data.azurerm_client_config.current.object_id
    secret_permissions = ["Get", "Set", "List", "Delete"]
  }
}

resource "azurerm_key_vault_secret" "db_password" {
  name         = "db-admin-password"
  value        = var.db_admin_password
  key_vault_id = azurerm_key_vault.kv.id
}

resource "azurerm_key_vault_secret" "api_key" {
  name         = "acp-api-key"
  value        = var.acp_api_key
  key_vault_id = azurerm_key_vault.kv.id
}

# ── PostgreSQL Flexible Server ──────────────────────────

resource "azurerm_postgresql_flexible_server" "pg" {
  count               = var.database_type == "flexible" ? 1 : 0
  name                = "pg-${local.prefix}"
  resource_group_name = azurerm_resource_group.rg.name
  location            = azurerm_resource_group.rg.location
  version             = "16"
  administrator_login = "acpadmin"
  administrator_password = var.db_admin_password
  storage_mb          = 32768
  sku_name            = var.db_ha_enabled ? "GP_Standard_D2s_v3" : "B_Standard_B1ms"
  zone                = "1"
  tags                = var.tags

  dynamic "high_availability" {
    for_each = var.db_ha_enabled ? [1] : []
    content {
      mode                      = "ZoneRedundant"
      standby_availability_zone = "2"
    }
  }

  backup_retention_days        = var.db_ha_enabled ? 35 : 7
  geo_redundant_backup_enabled = var.db_ha_enabled
}

resource "azurerm_postgresql_flexible_server_firewall_rule" "allow_azure" {
  count             = var.database_type == "flexible" ? 1 : 0
  name              = "AllowAzureServices"
  server_id         = azurerm_postgresql_flexible_server.pg[0].id
  start_ip_address  = "0.0.0.0"
  end_ip_address    = "0.0.0.0"
}

resource "azurerm_postgresql_flexible_server_database" "acp" {
  count     = var.database_type == "flexible" ? 1 : 0
  name      = local.db_name
  server_id = azurerm_postgresql_flexible_server.pg[0].id
  charset   = "UTF8"
  collation = "en_US.utf8"
}

resource "azurerm_postgresql_flexible_server_database" "licenses" {
  count     = var.database_type == "flexible" ? 1 : 0
  name      = local.db_license_name
  server_id = azurerm_postgresql_flexible_server.pg[0].id
  charset   = "UTF8"
  collation = "en_US.utf8"
}

# ── Cosmos DB for PostgreSQL (Alternative) ──────────────

resource "azurerm_cosmosdb_postgresql_cluster" "cosmos" {
  count                            = var.database_type == "cosmosdb" ? 1 : 0
  name                             = "cosmos-${local.prefix}"
  resource_group_name              = azurerm_resource_group.rg.name
  location                         = azurerm_resource_group.rg.location
  administrator_login_password     = var.db_admin_password
  coordinator_storage_quota_in_mb  = 32768
  coordinator_vcore_count          = 2
  node_count                       = 0
  coordinator_server_edition       = "BurstableGeneralPurpose"
  sql_version                      = "16"
  tags                             = var.tags
}

resource "azurerm_cosmosdb_postgresql_firewall_rule" "allow_azure" {
  count            = var.database_type == "cosmosdb" ? 1 : 0
  name             = "AllowAzureServices"
  cluster_id       = azurerm_cosmosdb_postgresql_cluster.cosmos[0].id
  start_ip_address = "0.0.0.0"
  end_ip_address   = "0.0.0.0"
}

# ── Azure Cache for Redis ──────────────────────────────

resource "azurerm_redis_cache" "redis" {
  name                = "redis-${local.prefix}"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  capacity            = var.db_ha_enabled ? 1 : 0
  family              = var.db_ha_enabled ? "C" : "C"
  sku_name            = var.db_ha_enabled ? "Standard" : "Basic"
  enable_non_ssl_port = false
  minimum_tls_version = "1.2"
  tags                = var.tags
}

locals {
  redis_url = "rediss://:${azurerm_redis_cache.redis.primary_access_key}@${azurerm_redis_cache.redis.hostname}:${azurerm_redis_cache.redis.ssl_port}/0"
}

# ── Container App Environment ──────────────────────────

resource "azurerm_container_app_environment" "env" {
  name                       = "cae-${local.prefix}"
  location                   = azurerm_resource_group.rg.location
  resource_group_name        = azurerm_resource_group.rg.name
  log_analytics_workspace_id = azurerm_log_analytics_workspace.logs.id
  tags                       = var.tags
}

# ── Container App (ACP Dashboard) ──────────────────────

locals {
  db_host = var.database_type == "flexible" ? (
    length(azurerm_postgresql_flexible_server.pg) > 0 ? azurerm_postgresql_flexible_server.pg[0].fqdn : ""
  ) : (
    length(azurerm_cosmosdb_postgresql_cluster.cosmos) > 0 ? azurerm_cosmosdb_postgresql_cluster.cosmos[0].name : ""
  )
  db_url = "postgresql://acpadmin:${var.db_admin_password}@${local.db_host}:5432/${local.db_name}?sslmode=require"
}

resource "azurerm_container_app" "dashboard" {
  name                         = "ca-${local.prefix}"
  container_app_environment_id = azurerm_container_app_environment.env.id
  resource_group_name          = azurerm_resource_group.rg.name
  revision_mode                = "Single"
  tags                         = var.tags

  template {
    min_replicas = 1
    max_replicas = 3

    container {
      name   = "acp-dashboard"
      image  = var.acp_image
      cpu    = 0.5
      memory = "1Gi"

      env {
        name  = "ACP_DATABASE_URL"
        value = local.db_url
      }
      env {
        name  = "ACP_API_KEY"
        value = var.acp_api_key
      }
      env {
        name  = "ACP_LICENSE_KEY"
        value = var.acp_license_key
      }
      env {
        name  = "ACP_MAX_AGENTS"
        value = tostring(var.acp_max_agents)
      }
      env {
        name  = "ACP_AUTH_MODE"
        value = "none"
      }
      env {
        name  = "ACP_SECRET_KEY"
        value = "tf-${var.client_name}-${md5(var.db_admin_password)}"
      }
      env {
        name  = "ACP_REDIS_URL"
        value = local.redis_url
      }
      env {
        name  = "ACP_DASHBOARD_SECRET_KEY"
        value = "tf-${var.client_name}-${md5(var.db_admin_password)}-dash"
      }
    }
  }

  ingress {
    external_enabled = true
    target_port      = 3000
    transport        = "auto"

    traffic_weight {
      percentage      = 100
      latest_revision = true
    }
  }
}
