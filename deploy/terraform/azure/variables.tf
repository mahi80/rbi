variable "client_name" {
  description = "Client/project name (used in resource naming)"
  type        = string
}

variable "location" {
  description = "Azure region"
  type        = string
  default     = "centralindia"
}

variable "database_type" {
  description = "Database type: 'flexible' for PostgreSQL Flexible Server, 'cosmosdb' for Cosmos DB for PostgreSQL"
  type        = string
  default     = "flexible"
  validation {
    condition     = contains(["flexible", "cosmosdb"], var.database_type)
    error_message = "database_type must be 'flexible' or 'cosmosdb'"
  }
}

variable "db_admin_password" {
  description = "Database administrator password"
  type        = string
  sensitive   = true
}

variable "acp_api_key" {
  description = "API key for agent authentication"
  type        = string
  default     = "sk-client-acp-2026"
}

variable "acp_license_key" {
  description = "ACP license key (from admin.acpgovernance.com)"
  type        = string
  default     = ""
}

variable "acp_max_agents" {
  description = "Maximum number of agents allowed"
  type        = number
  default     = 100
}

variable "db_ha_enabled" {
  description = "Enable High Availability (Zone-Redundant standby + geo-redundant backup). Upgrades SKU to GP_Standard_D2s_v3."
  type        = bool
  default     = false
}

variable "redis_url" {
  description = "Redis connection URL (Azure Cache for Redis or self-hosted)"
  type        = string
  default     = "redis://localhost:6379/0"
}

variable "acp_image" {
  description = "Docker image for ACP dashboard"
  type        = string
  default     = "acpgovernance/acp:latest"
}

variable "custom_domain" {
  description = "Custom domain for HTTPS (e.g., dashboard.client.com). Leave empty to use default."
  type        = string
  default     = ""
}

variable "tags" {
  description = "Tags for all resources"
  type        = map(string)
  default = {
    project   = "acp-governance"
    managedBy = "terraform"
  }
}
