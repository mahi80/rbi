# ── Core ──────────────────────────────────────────────────
variable "region" {
  description = "AWS region"
  default     = "us-east-1"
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

# ── Networking ────────────────────────────────────────────
variable "vpc_cidr" {
  description = "VPC CIDR block"
  default     = "10.0.0.0/16"
}

# ── Database ──────────────────────────────────────────────
variable "db_instance_class" {
  description = "RDS instance class"
  default     = "db.t3.micro"
}

variable "db_password" {
  description = "PostgreSQL master password"
  sensitive   = true
}

variable "db_username" {
  description = "PostgreSQL master username"
  default     = "acpadmin"
}

variable "db_allocated_storage" {
  description = "RDS storage in GB"
  default     = 20
}

# ── Cache ─────────────────────────────────────────────────
variable "redis_node_type" {
  description = "ElastiCache node type"
  default     = "cache.t3.micro"
}

# ── Compute ───────────────────────────────────────────────
variable "instance_type" {
  description = "EC2 instance type for all ACP services"
  default     = "t3.small"
}

variable "key_pair_name" {
  description = "EC2 key pair name for SSH access (optional — SSM recommended)"
  default     = ""
}

# ── DNS & SSL (optional) ─────────────────────────────────
variable "domain_name" {
  description = "Domain for ACP services (e.g., acpgovernance.com)"
  default     = ""
}

variable "create_ssl_cert" {
  description = "Create ACM SSL certificate for the domain"
  default     = false
}

# ── Repository ───────────────────────────────────────────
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

variable "sdk_install_mode" {
  description = "How agents install ACP SDK: 'pip' (from PyPI/wheel), 'source' (from git clone), 'none' (pre-installed in AMI)"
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

variable "db_name_dashboard" {
  description = "Database name for ACP Dashboard"
  default     = "acp_dashboard"
}

variable "db_name_licenses" {
  description = "Database name for ACP License Server"
  default     = "acp_licenses"
}

variable "license_server_url" {
  description = "Internal URL for ACP License Server (used by dashboard)"
  default     = ""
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
