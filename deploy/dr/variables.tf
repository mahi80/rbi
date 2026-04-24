variable "subscription_id" {
  description = "DR Azure subscription ID (personal MS account)."
  type        = string
  default     = "4fe20df0-cc99-44c1-83a8-ad9c1afc2eba"
}

variable "tenant_id" {
  description = "Tenant of the DR subscription."
  type        = string
  default     = "msb80live.onmicrosoft.com"
}

variable "resource_group" {
  description = "Resource group that holds all DR infra. Must already exist."
  type        = string
  default     = "AEGIS"
}

variable "location" {
  description = "Azure region for DR resources."
  type        = string
  default     = "westindia"
}

variable "vm_name" {
  description = "DR VM name."
  type        = string
  default     = "vm-dr-mirofish"
}

variable "vm_size" {
  description = "DR VM size. B2s matches primary (test-mode); upgrade to B4ms during active DR."
  type        = string
  default     = "Standard_B2s"
}

variable "admin_username" {
  description = "DR VM SSH admin username."
  type        = string
  default     = "azureuser"
}

variable "admin_ssh_public_key" {
  description = "SSH public key for DR VM login. Leave empty to skip SSH setup (use Serial Console)."
  type        = string
  default     = ""
}

variable "docker_image_tag" {
  description = "ACP dashboard image tag to pull on the DR VM."
  type        = string
  default     = "acpgovernance/acp:scope-d-v49"
}

variable "domain_dashboard" {
  description = "Primary dashboard domain served by this platform."
  type        = string
  default     = "dashboard.acpgovernance.com"
}

variable "domain_loan" {
  description = "Loan app domain. Optional demo only — not wired to a Cloudflare LB pool in DR."
  type        = string
  default     = "loan.acpgovernance.com"
}

variable "domain_license" {
  description = "License-server domain. Served by the same acp-google container on port 4000 (monolithic with the dashboard)."
  type        = string
  default     = "license.acpgovernance.com"
}

variable "tags" {
  description = "Tags applied to every resource for cost/ownership tracking."
  type        = map(string)
  default = {
    project     = "acp-governance"
    environment = "dr"
    owner       = "mahendra"
    managed_by  = "terraform"
  }
}

# ── Azure Managed PostgreSQL (Flexible Server) — matches primary arch ─
#
# Cheapest Azure-managed Postgres option: Burstable B1ms with 32GB storage.
# Stopped by default (costs only storage ~$4/mo). Started on DR activation.

variable "pg_sku_name" {
  description = "PostgreSQL Flexible Server SKU. B1ms = 1vCPU/2GB, ~$12/mo running."
  type        = string
  default     = "B_Standard_B1ms"
}

variable "pg_storage_mb" {
  description = "Storage size in MB. 32GB is the Flexible Server minimum."
  type        = number
  default     = 32768
}

variable "pg_version" {
  description = "Postgres major version. Must match primary (16)."
  type        = string
  default     = "16"
}

variable "pg_admin_username" {
  description = "Postgres admin username. Keep same as primary for clean dump restores."
  type        = string
  default     = "acpadmin"
}

variable "pg_zone" {
  description = "Availability zone. westindia has limited zones — leave null for Azure to pick."
  type        = string
  default     = null
}
