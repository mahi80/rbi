# =============================================================================
# ACP Platform - Databricks Governance Integration Variables
# =============================================================================

# -----------------------------------------------------------------------------
# Databricks Connection
# -----------------------------------------------------------------------------

variable "databricks_host" {
  description = "Databricks workspace URL"
  type        = string
}

variable "databricks_token" {
  description = "Databricks personal access token for authentication"
  type        = string
  sensitive   = true
}

# -----------------------------------------------------------------------------
# Cloud Provider
# -----------------------------------------------------------------------------

variable "cloud_provider" {
  description = "Cloud provider where Databricks is deployed"
  type        = string
  default     = "azure"

  validation {
    condition     = contains(["aws", "azure"], var.cloud_provider)
    error_message = "cloud_provider must be either 'aws' or 'azure'."
  }
}

# -----------------------------------------------------------------------------
# Unity Catalog
# -----------------------------------------------------------------------------

variable "catalog_name" {
  description = "Base catalog name for ACP governance data"
  type        = string
  default     = "acp_governance"
}

variable "enable_unity_catalog" {
  description = "Enable Unity Catalog resources (catalogs, schemas, grants)"
  type        = bool
  default     = true
}

# -----------------------------------------------------------------------------
# Business Units
# -----------------------------------------------------------------------------

variable "business_units" {
  description = "List of ABG business units to provision ACP resources for"
  type        = list(string)
  default     = ["treasury", "manufacturing", "abcl"]
}

# -----------------------------------------------------------------------------
# Cluster Configuration
# -----------------------------------------------------------------------------

variable "cluster_node_type" {
  description = "Instance type for cluster worker nodes (Standard_DS3_v2 for Azure, i3.xlarge for AWS)"
  type        = string
  default     = "Standard_DS3_v2"
}

variable "cluster_autoscale_min" {
  description = "Minimum number of worker nodes for autoscaling"
  type        = number
  default     = 1
}

variable "cluster_autoscale_max" {
  description = "Maximum number of worker nodes for autoscaling"
  type        = number
  default     = 4
}

variable "cluster_auto_termination_minutes" {
  description = "Minutes of inactivity before cluster auto-terminates"
  type        = number
  default     = 30
}

# -----------------------------------------------------------------------------
# ACP SDK & Platform
# -----------------------------------------------------------------------------

variable "acp_sdk_version" {
  description = "Version of the ACP SDK to install on clusters"
  type        = string
  default     = "1.0.0"
}

variable "acp_license_key" {
  description = "ACP platform license key"
  type        = string
  sensitive   = true
}

variable "acp_gateway_url" {
  description = "URL of the ACP MCP gateway endpoint"
  type        = string
}

variable "acp_database_url" {
  description = "Connection string for the ACP governance database"
  type        = string
  sensitive   = true
}

# -----------------------------------------------------------------------------
# MLflow
# -----------------------------------------------------------------------------

variable "mlflow_experiment_prefix" {
  description = "Workspace path prefix for ACP agent MLflow experiments"
  type        = string
  default     = "/acp-agents"
}
