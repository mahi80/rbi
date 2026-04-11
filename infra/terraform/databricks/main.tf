# =============================================================================
# ACP Platform - Databricks Governance Integration
# =============================================================================

terraform {
  required_providers {
    databricks = {
      source  = "databricks/databricks"
      version = "~> 1.50"
    }
  }
}

provider "databricks" {
  host  = var.databricks_host
  token = var.databricks_token
}

# =============================================================================
# 1. Unity Catalog - Per-BU Catalogs, Schemas, and Grants
# =============================================================================

resource "databricks_catalog" "bu_catalog" {
  for_each = var.enable_unity_catalog ? toset(var.business_units) : toset([])

  name    = "acp_${each.key}"
  comment = "ACP governance catalog for ${each.key} business unit"

  properties = {
    "acp.managed"       = "true"
    "acp.business_unit" = each.key
  }
}

resource "databricks_schema" "agent_tools" {
  for_each = var.enable_unity_catalog ? toset(var.business_units) : toset([])

  catalog_name = databricks_catalog.bu_catalog[each.key].name
  name         = "agent_tools"
  comment      = "Schema for ACP agent tool definitions and metadata for ${each.key}"
}

resource "databricks_schema" "inference_logs" {
  for_each = var.enable_unity_catalog ? toset(var.business_units) : toset([])

  catalog_name = databricks_catalog.bu_catalog[each.key].name
  name         = "inference_logs"
  comment      = "Schema for ACP agent inference logs and audit trails for ${each.key}"
}

resource "databricks_grants" "bu_catalog_grants" {
  for_each = var.enable_unity_catalog ? toset(var.business_units) : toset([])

  catalog = databricks_catalog.bu_catalog[each.key].name

  grant {
    principal  = "${each.key}_data_engineers"
    privileges = ["USE_CATALOG", "USE_SCHEMA", "SELECT"]
  }

  grant {
    principal  = "${each.key}_data_scientists"
    privileges = ["USE_CATALOG", "USE_SCHEMA", "SELECT"]
  }

  grant {
    principal  = "acp_platform_admins"
    privileges = ["USE_CATALOG", "USE_SCHEMA", "SELECT", "CREATE_SCHEMA", "CREATE_TABLE"]
  }
}

# =============================================================================
# 2. Secret Scope and Secrets
# =============================================================================

resource "databricks_secret_scope" "acp_governance" {
  name = "acp-governance"
}

resource "databricks_secret" "acp_license_key" {
  scope        = databricks_secret_scope.acp_governance.name
  key          = "acp-license-key"
  string_value = var.acp_license_key
}

resource "databricks_secret" "acp_database_url" {
  scope        = databricks_secret_scope.acp_governance.name
  key          = "acp-database-url"
  string_value = var.acp_database_url
}

resource "databricks_secret" "acp_gateway_url" {
  scope        = databricks_secret_scope.acp_governance.name
  key          = "acp-gateway-url"
  string_value = var.acp_gateway_url
}

# =============================================================================
# 3. Cluster Policy - ACP Governed Clusters
# =============================================================================

resource "databricks_cluster_policy" "acp_governed" {
  name = "acp-governed-cluster"

  definition = jsonencode({
    "cluster_type" : {
      "type" : "fixed",
      "value" : "all-purpose"
    },
    "autotermination_minutes" : {
      "type" : "maxValue",
      "value" : var.cluster_auto_termination_minutes
    },
    "init_scripts.0.workspace.destination" : {
      "type" : "fixed",
      "value" : "/Workspace/acp/init_scripts/install_acp.sh"
    },
    "custom_tags.acp_managed" : {
      "type" : "fixed",
      "value" : "true"
    },
    "custom_tags.acp_governance_version" : {
      "type" : "fixed",
      "value" : var.acp_sdk_version
    }
  })
}

# =============================================================================
# 4. Init Script - ACP SDK Installation
# =============================================================================

resource "databricks_workspace_file" "acp_init_script" {
  path = "/Workspace/acp/init_scripts/install_acp.sh"

  content_base64 = base64encode(<<-SCRIPT
#!/bin/bash
set -euo pipefail

echo "=== ACP Governance Init Script ==="
echo "Installing ACP SDK version ${var.acp_sdk_version}..."

pip install --quiet --upgrade \
  acp-sdk==${var.acp_sdk_version} \
  mlflow[databricks]

echo "ACP SDK ${var.acp_sdk_version} installed successfully."
SCRIPT
  )
}

# =============================================================================
# 5. Governed Cluster (Dev/Shared)
# =============================================================================

resource "databricks_cluster" "acp_governed_cluster" {
  cluster_name            = "acp-governed-dev"
  spark_version           = "14.3.x-scala2.12"
  node_type_id            = var.cluster_node_type
  policy_id               = databricks_cluster_policy.acp_governed.id
  autotermination_minutes = var.cluster_auto_termination_minutes

  autoscale {
    min_workers = var.cluster_autoscale_min
    max_workers = var.cluster_autoscale_max
  }

  init_scripts {
    workspace {
      destination = databricks_workspace_file.acp_init_script.path
    }
  }

  spark_env_vars = {
    ACP_GATEWAY_URL = var.acp_gateway_url
    ACP_SDK_VERSION = var.acp_sdk_version
  }

  custom_tags = {
    "acp_managed"    = "true"
    "acp_env"        = "dev"
    "acp_managed_by" = "terraform"
  }
}

# =============================================================================
# 6. MLflow Experiments - One per BU
# =============================================================================

resource "databricks_mlflow_experiment" "bu_experiment" {
  for_each = toset(var.business_units)

  name        = "${var.mlflow_experiment_prefix}/${each.key}"
  description = "ACP agent governance experiments for ${each.key} business unit"
}

# =============================================================================
# 7. Job Templates - One per BU
# =============================================================================

resource "databricks_job" "bu_agent_job" {
  for_each = toset(var.business_units)

  name = "acp-${each.key}-agent"

  task {
    task_key = "run_acp_agent"

    existing_cluster_id = databricks_cluster.acp_governed_cluster.id

    notebook_task {
      notebook_path = "/Workspace/acp/notebooks/${each.key}/agent_runner"
    }

    library {
      pypi {
        package = "acp-sdk==${var.acp_sdk_version}"
      }
    }
  }

  tags = {
    "acp.business_unit" = each.key
    "acp.governed"      = "true"
    "acp.managed_by"    = "terraform"
  }

  queue {
    enabled = true
  }
}
