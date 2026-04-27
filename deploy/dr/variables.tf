variable "subscription_id" {
  description = "DR Azure subscription ID. REQUIRED — set via TF_VAR_subscription_id env or -var-file. Hardcoded defaults removed after v58.4 sweep so this can be public-cloned without leaking the personal-account id."
  type        = string
  # No default — terraform will refuse to plan/apply until the caller supplies one.
}

variable "tenant_id" {
  description = "Azure tenant of the DR subscription. REQUIRED — set via TF_VAR_tenant_id env or -var-file. See subscription_id rationale."
  type        = string
  # No default — terraform will refuse to plan/apply until the caller supplies one.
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

variable "admin_ssh_cidr" {
  description = "Source CIDR allowed to SSH into the DR VM (Audit fix #5). Leave empty (default) to deny all inbound SSH at the NSG and rely on Azure Serial Console for break-glass. Set to e.g. \"203.0.113.4/32\" for a single operator IP, or your corporate egress /24. The previous default of \"Internet\" (0.0.0.0/0) is a regulator-instant-fail because the DR VM has Key Vault Get/List perms."
  type        = string
  default     = ""
}

variable "docker_image_tag" {
  description = "ACP dashboard image tag to pull on the DR VM. Bumped 2026-04-27 to v59.5.4-monolith — the canonical first-boot-correct image (per CLAUDE.md). Stay in sync with deploy/*/docker-compose.yml ACP_IMAGE_TAG defaults."
  type        = string
  default     = "acpgovernance/acp:v59.5.4-monolith"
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
