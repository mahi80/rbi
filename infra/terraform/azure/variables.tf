# ── Core ──────────────────────────────────────────────────
variable "location" {
  description = "Azure region"
  default     = "uksouth"
}

variable "environment" {
  description = "Deployment environment"
  default     = "production"
  validation {
    condition     = contains(["dev", "staging", "production"], var.environment)
    error_message = "Must be dev, staging, or production."
  }
}

variable "project_name" {
  description = "Project name prefix for all resources"
  default     = "acp"
}

variable "resource_group_name" {
  description = "Azure resource group name"
  default     = "rg-acp"
}

# ── Networking ────────────────────────────────────────────
variable "vnet_address_space" {
  description = "VNet address space"
  type        = list(string)
  default     = ["10.0.0.0/16"]
}

# ── Database ──────────────────────────────────────────────
variable "db_password" {
  description = "PostgreSQL administrator password"
  sensitive   = true
}

variable "db_username" {
  description = "PostgreSQL administrator username"
  default     = "acpadmin"
}

variable "db_sku_name" {
  description = "PostgreSQL Flexible Server SKU"
  default     = "B_Standard_B1ms"
}

variable "db_storage_mb" {
  description = "PostgreSQL storage in MB"
  default     = 32768
}

variable "db_version" {
  description = "PostgreSQL major version"
  default     = "16"
}

# ── Cache ─────────────────────────────────────────────────
variable "redis_sku" {
  description = "Azure Cache for Redis SKU (Basic, Standard, Premium)"
  default     = "Basic"
}

variable "redis_capacity" {
  description = "Redis cache capacity (0 = 250 MB for Basic/Standard)"
  default     = 0
}

# ── Compute ───────────────────────────────────────────────
variable "vm_size" {
  description = "Azure VM size for all ACP services"
  default     = "Standard_B2s"
}

variable "admin_username" {
  description = "Linux VM admin username"
  default     = "azureuser"
}

variable "admin_ssh_public_key" {
  description = "SSH public key for VM access"
  type        = string
}

# ── DNS (optional) ───────────────────────────────────────
variable "domain_name" {
  description = "Domain for ACP services (e.g., acpgovernance.com)"
  default     = ""
}

variable "create_dns_zone" {
  description = "Create Azure DNS zone for the domain"
  default     = false
}

# ── Repository & Deployment ──────────────────────────────
variable "git_repo_url" {
  description = "Git repository URL for ACP platform source code"
  default     = "https://github.com/mahi80/ACP_governance_framework-.git"
}

variable "deploy_mode" {
  description = "Deployment mode: 'git' clones from repo, 'binary' expects pre-installed packages at /opt/acp"
  default     = "git"
  validation {
    condition     = contains(["git", "binary"], var.deploy_mode)
    error_message = "Must be git or binary."
  }
}

variable "db_name_dashboard" {
  description = "Database name for ACP Dashboard"
  default     = "acp_dashboard"
}

variable "db_name_licenses" {
  description = "Database name for ACP License Server"
  default     = "acp_licenses"
}

variable "sdk_install_mode" {
  description = "How agents install ACP SDK: 'pip' (from PyPI/wheel), 'source' (from git clone), 'none' (pre-installed in VM image)"
  default     = "source"
  validation {
    condition     = contains(["pip", "source", "none"], var.sdk_install_mode)
    error_message = "Must be pip, source, or none."
  }
}

variable "sdk_pip_package" {
  description = "SDK pip package spec when sdk_install_mode=pip (e.g. 'acp-sdk==0.1.0' or URL to .whl)"
  default     = "acp-sdk"
}

variable "ssh_allowed_cidrs" {
  description = "CIDR blocks allowed for SSH access (restrict in production)"
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

# ── Application Secrets ──────────────────────────────────
variable "acp_license_secret" {
  description = "ACP license server signing secret"
  sensitive   = true
  default     = ""
}

variable "acp_admin_key" {
  description = "ACP admin dashboard API key"
  sensitive   = true
  default     = ""
}

variable "dashboard_secret_key" {
  description = "Dashboard session secret"
  sensitive   = true
  default     = ""
}

variable "google_client_id" {
  description = "Google OAuth client ID (optional)"
  default     = ""
}

variable "google_client_secret" {
  description = "Google OAuth client secret (optional)"
  sensitive   = true
  default     = ""
}
