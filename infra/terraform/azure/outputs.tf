# ── Resource Group ────────────────────────────────────────
output "resource_group_name" {
  description = "Azure resource group name"
  value       = azurerm_resource_group.main.name
}

# ── Networking ────────────────────────────────────────────
output "vnet_id" {
  description = "Virtual Network ID"
  value       = azurerm_virtual_network.main.id
}

# ── Database ──────────────────────────────────────────────
output "postgresql_fqdn" {
  description = "PostgreSQL Flexible Server FQDN"
  value       = azurerm_postgresql_flexible_server.main.fqdn
}

output "dashboard_database_url" {
  description = "Connection string for ACP Dashboard"
  sensitive   = true
  value       = "postgresql://${var.db_username}:${var.db_password}@${azurerm_postgresql_flexible_server.main.fqdn}/acp_dashboard"
}

output "license_database_url" {
  description = "Connection string for ACP License Server"
  sensitive   = true
  value       = "postgresql://${var.db_username}:${var.db_password}@${azurerm_postgresql_flexible_server.main.fqdn}/acp_licenses"
}

# ── Cache ─────────────────────────────────────────────────
output "redis_hostname" {
  description = "Azure Cache for Redis hostname"
  value       = azurerm_redis_cache.main.hostname
}

# ── Storage ───────────────────────────────────────────────
output "storage_account_name" {
  description = "Storage account name for audit logs"
  value       = azurerm_storage_account.audit.name
}

# ── Compute ───────────────────────────────────────────────
output "dashboard_public_ip" {
  description = "Dashboard VM public IP (dev access)"
  value       = azurerm_public_ip.dashboard.ip_address
}

output "license_server_public_ip" {
  description = "License Server VM public IP (dev access)"
  value       = azurerm_public_ip.license_server.ip_address
}

output "gateway_public_ip" {
  description = "Gateway VM public IP (dev access)"
  value       = azurerm_public_ip.gateway.ip_address
}

# ── URLs ──────────────────────────────────────────────────
output "dashboard_url" {
  description = "Dashboard URL (via Application Gateway)"
  value       = "http://${azurerm_public_ip.appgw.ip_address}"
}
