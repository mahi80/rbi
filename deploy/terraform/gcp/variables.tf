variable "project_id" {
  type        = string
  description = "GCP project ID"
}

variable "region" {
  type        = string
  default     = "us-central1"
  description = "GCP region for all resources"
}

variable "zone" {
  type        = string
  default     = "us-central1-a"
  description = "GCP zone for the VM"
}

variable "domain" {
  type        = string
  description = "Public domain for dashboard (must be DNS-resolvable for managed SSL)"
}

variable "admin_emails" {
  type        = string
  description = "Comma-separated admin emails"
}

variable "vm_type" {
  type        = string
  default     = "e2-small"
  description = "Compute Engine machine type (e2-small=~$15/mo, e2-medium=~$30)"
}

variable "db_tier" {
  type        = string
  default     = "db-g1-small"
  description = "Cloud SQL tier (db-g1-small=~$45/mo shared, db-custom-2-4096=~$90/mo dedicated)"
}

variable "db_ha" {
  type        = bool
  default     = false
  description = "Enable regional HA for Cloud SQL (doubles cost)"
}

variable "db_deletion_protection" {
  type        = bool
  default     = true
  description = "Prevent accidental DB deletion"
}

variable "redis_tier" {
  type        = string
  default     = "BASIC"
  description = "BASIC (single node) or STANDARD_HA (replica)"
}

variable "max_agents" {
  type        = number
  default     = 20
  description = "ACP_MAX_AGENTS (20 for client delivery, higher for enterprise)"
}
