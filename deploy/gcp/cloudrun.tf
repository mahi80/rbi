# ACP Governance Platform — GCP Cloud Run + Cloud SQL deployment
#
# Provisions:
#   - Cloud SQL for PostgreSQL 16 (db-f1-micro, ~$10/mo)
#   - Secret Manager entries for sensitive env vars
#   - Cloud Run service pulling acpgovernance/acp from Docker Hub
#   - VPC Connector so Cloud Run can reach Cloud SQL via private IP
#
# Deploy:
#   terraform init
#   terraform apply \
#     -var "project_id=acp-dr" \
#     -var "region=asia-south1" \
#     -var "db_password=<strong>" \
#     -var "api_key=$(openssl rand -hex 24)" \
#     -var "session_key=$(openssl rand -hex 32)" \
#     -var "groq_api_key=<optional>"
#
# Cost (asia-south1, on-demand):
#   Cloud Run (scales to zero on idle):   ~$0-15/mo
#   Cloud SQL db-f1-micro (1 vCPU/0.6 GB): ~$10/mo
#   VPC Connector:                         ~$10/mo
#   Total at low traffic:                  ~$20-35/mo

terraform {
  required_version = ">= 1.5"
  required_providers {
    google = { source = "hashicorp/google", version = "~> 5.30" }
  }
}

variable "project_id" { type = string }
variable "region"     { type = string, default = "asia-south1" }
variable "name_prefix"{ type = string, default = "acp-dr" }
variable "image_tag"  { type = string, default = "v59.5.3-monolith" }
variable "db_password" { type = string, sensitive = true }
variable "api_key"     { type = string, sensitive = true }
variable "session_key" { type = string, sensitive = true }
variable "groq_api_key"{ type = string, sensitive = true, default = "" }

variable "enable_threat_impact_scan" { type = bool, default = true }
variable "enable_threat_auto_pause"  { type = bool, default = false }

provider "google" {
  project = var.project_id
  region  = var.region
}

# ── VPC + connector for Cloud Run → Cloud SQL ─────────────────────────
resource "google_compute_network" "acp" {
  name                    = "${var.name_prefix}-vpc"
  auto_create_subnetworks = false
}

resource "google_compute_subnetwork" "acp" {
  name          = "${var.name_prefix}-subnet"
  network       = google_compute_network.acp.id
  region        = var.region
  ip_cidr_range = "10.40.0.0/24"
}

resource "google_vpc_access_connector" "acp" {
  name          = "${var.name_prefix}-vpcc"
  region        = var.region
  network       = google_compute_network.acp.name
  ip_cidr_range = "10.40.10.0/28"
  min_instances = 2
  max_instances = 3
}

# ── Cloud SQL — PostgreSQL 16, db-f1-micro for cost minimum ───────────
resource "google_sql_database_instance" "acp" {
  name             = "${var.name_prefix}-pg"
  database_version = "POSTGRES_16"
  region           = var.region
  deletion_protection = false

  settings {
    tier              = "db-f1-micro"
    availability_type = "ZONAL"
    disk_size         = 20
    disk_type         = "PD_SSD"
    backup_configuration {
      enabled    = true
      start_time = "20:00"
      backup_retention_settings {
        retained_backups = 7
      }
    }
    ip_configuration {
      ipv4_enabled    = false
      private_network = google_compute_network.acp.id
    }
  }
}

resource "google_sql_database" "acp" {
  name     = "acp"
  instance = google_sql_database_instance.acp.name
}

resource "google_sql_user" "acp" {
  name     = "acpadmin"
  instance = google_sql_database_instance.acp.name
  password = var.db_password
}

# ── Secret Manager for sensitive env vars ─────────────────────────────
locals {
  secrets = {
    api-key     = var.api_key
    session-key = var.session_key
  }
  groq_secret = var.groq_api_key != "" ? { groq-key = var.groq_api_key } : {}
}

resource "google_secret_manager_secret" "acp" {
  for_each = merge(local.secrets, local.groq_secret)
  secret_id = "${var.name_prefix}-${each.key}"
  replication { auto {} }
}

resource "google_secret_manager_secret_version" "acp" {
  for_each = merge(local.secrets, local.groq_secret)
  secret      = google_secret_manager_secret.acp[each.key].id
  secret_data = each.value
}

# ── Cloud Run service ──────────────────────────────────────────────────
resource "google_cloud_run_v2_service" "acp" {
  name     = "${var.name_prefix}-app"
  location = var.region
  ingress  = "INGRESS_TRAFFIC_ALL"

  template {
    scaling {
      min_instance_count = 1   # set to 0 for scales-to-zero on cold-DR
      max_instance_count = 5
    }
    vpc_access {
      connector = google_vpc_access_connector.acp.id
      egress    = "PRIVATE_RANGES_ONLY"
    }
    containers {
      image = "docker.io/acpgovernance/acp:${var.image_tag}"
      ports { container_port = 3000 }
      resources {
        limits = { cpu = "1", memory = "2Gi" }
        cpu_idle = false   # keep CPU running for hourly cron ticks
      }
      # alembic shim runs from /usr/local/bin/ not /app — without PYTHONPATH
      # the container startup fails ModuleNotFoundError: 'db'.
      env { name = "PYTHONPATH", value = "/app/acp-sdk:/app/acp-evolve:/app" }
      env {
        name  = "ACP_DATABASE_URL"
        value = "postgresql://acpadmin:${var.db_password}@${google_sql_database_instance.acp.private_ip_address}:5432/acp?sslmode=require"
      }
      env {
        name = "ACP_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.acp["api-key"].secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "ACP_DASHBOARD_SECRET_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.acp["session-key"].secret_id
            version = "latest"
          }
        }
      }
      dynamic "env" {
        for_each = var.groq_api_key != "" ? [1] : []
        content {
          name = "GROQ_API_KEY"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.acp["groq-key"].secret_id
              version = "latest"
            }
          }
        }
      }
      env { name = "AI_ASSISTANT_MODEL",            value = "llama-3.3-70b-versatile" }
      env { name = "ACP_THREAT_IMPACT_SCAN",        value = var.enable_threat_impact_scan ? "1" : "0" }
      env { name = "ACP_THREAT_AUTO_PAUSE",         value = var.enable_threat_auto_pause ? "1" : "0" }
      env { name = "ACP_ENABLE_HEARTBEAT_BUFFER",   value = "false" }
      env { name = "AUTH_ENABLED",                  value = "false" }

      startup_probe {
        http_get { path = "/api/health", port = 3000 }
        initial_delay_seconds = 30
        period_seconds        = 10
        failure_threshold     = 6
      }
      liveness_probe {
        http_get { path = "/api/health", port = 3000 }
        period_seconds    = 30
        failure_threshold = 3
      }
    }
  }

  traffic {
    type    = "TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST"
    percent = 100
  }
}

# Allow public access to Cloud Run service
resource "google_cloud_run_v2_service_iam_member" "public" {
  name     = google_cloud_run_v2_service.acp.name
  location = google_cloud_run_v2_service.acp.location
  role     = "roles/run.invoker"
  member   = "allUsers"
}

output "app_url" {
  value = google_cloud_run_v2_service.acp.uri
}

output "pg_private_ip" {
  value = google_sql_database_instance.acp.private_ip_address
  sensitive = true
}
