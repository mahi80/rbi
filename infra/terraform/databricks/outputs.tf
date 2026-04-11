# =============================================================================
# ACP Platform - Databricks Governance Integration Outputs
# =============================================================================

# -----------------------------------------------------------------------------
# Unity Catalog
# -----------------------------------------------------------------------------

output "catalog_names" {
  description = "Map of business unit to Unity Catalog name"
  value = {
    for bu in var.business_units : bu => databricks_catalog.bu_catalog[bu].name
    if var.enable_unity_catalog
  }
}

# -----------------------------------------------------------------------------
# Secret Scope
# -----------------------------------------------------------------------------

output "secret_scope_name" {
  description = "Name of the Databricks secret scope for ACP governance"
  value       = databricks_secret_scope.acp_governance.name
}

# -----------------------------------------------------------------------------
# Cluster Policy
# -----------------------------------------------------------------------------

output "cluster_policy_id" {
  description = "ID of the ACP governed cluster policy"
  value       = databricks_cluster_policy.acp_governed.id
}

# -----------------------------------------------------------------------------
# Cluster
# -----------------------------------------------------------------------------

output "cluster_id" {
  description = "ID of the ACP governed dev cluster"
  value       = databricks_cluster.acp_governed_cluster.id
}

output "cluster_url" {
  description = "URL to the ACP governed dev cluster in Databricks workspace"
  value       = "${var.databricks_host}/#setting/clusters/${databricks_cluster.acp_governed_cluster.id}/configuration"
}

# -----------------------------------------------------------------------------
# Init Script
# -----------------------------------------------------------------------------

output "init_script_path" {
  description = "Workspace path of the ACP init script"
  value       = databricks_workspace_file.acp_init_script.path
}

# -----------------------------------------------------------------------------
# MLflow Experiments
# -----------------------------------------------------------------------------

output "mlflow_experiment_ids" {
  description = "Map of business unit to MLflow experiment ID"
  value = {
    for bu in var.business_units : bu => databricks_mlflow_experiment.bu_experiment[bu].id
  }
}

# -----------------------------------------------------------------------------
# Jobs
# -----------------------------------------------------------------------------

output "job_ids" {
  description = "Map of business unit to Databricks job ID"
  value = {
    for bu in var.business_units : bu => databricks_job.bu_agent_job[bu].id
  }
}
