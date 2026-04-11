output "resource_group" {
  value = azurerm_resource_group.rg.name
}

output "dashboard_url" {
  value = "https://${azurerm_container_app.dashboard.ingress[0].fqdn}"
}

output "database_host" {
  value = local.db_host
}

output "database_type" {
  value = var.database_type
}

output "key_vault_name" {
  value = azurerm_key_vault.kv.name
}

output "log_analytics_workspace" {
  value = azurerm_log_analytics_workspace.logs.name
}

output "redis_hostname" {
  value = azurerm_redis_cache.redis.hostname
}

output "redis_ssl_port" {
  value = azurerm_redis_cache.redis.ssl_port
}
