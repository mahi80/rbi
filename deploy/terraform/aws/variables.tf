variable "client_name" {
  description = "Client/project name"
  type        = string
}

variable "region" {
  description = "AWS region"
  type        = string
  default     = "ap-south-1"
}

variable "db_password" {
  description = "RDS master password"
  type        = string
  sensitive   = true
}

variable "acp_api_key" {
  description = "API key for agent authentication"
  type        = string
  default     = "sk-client-acp-2026"
}

variable "acp_license_key" {
  description = "ACP license key"
  type        = string
  default     = ""
}

variable "acp_max_agents" {
  description = "Maximum agents allowed"
  type        = number
  default     = 100
}

variable "db_ha_enabled" {
  description = "Enable High Availability (Multi-AZ standby + extended backups + deletion protection)"
  type        = bool
  default     = false
}

variable "redis_url" {
  description = "Redis connection URL (ElastiCache or self-hosted)"
  type        = string
  default     = "redis://localhost:6379/0"
}

variable "acp_image" {
  description = "Docker image for ACP dashboard"
  type        = string
  default     = "acpgovernance/acp:latest"
}

variable "domain" {
  description = "Custom domain for ALB (requires Route53 hosted zone)"
  type        = string
  default     = ""
}

variable "tags" {
  description = "Tags for all resources"
  type        = map(string)
  default = {
    Project   = "acp-governance"
    ManagedBy = "terraform"
  }
}
