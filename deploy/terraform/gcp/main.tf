# ACP Governance Platform — GCP Terraform Module
#
# Provisions:
#   - VPC + subnet + firewall
#   - Service Account (minimal permissions)
#   - Cloud SQL PostgreSQL 16 (private IP)
#   - Memorystore Redis 7 (private IP, AUTH + TLS)
#   - Compute Engine VM (Ubuntu 22.04, Docker)
#   - Cloud Load Balancer + Google-managed SSL
#   - Secrets in Secret Manager
#
# Usage:
#   cp terraform.tfvars.example terraform.tfvars
#   terraform init
#   terraform apply

terraform {
  required_version = ">= 1.5"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.5"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
  zone    = var.zone
}

# ── Random passwords ──────────────────────────────────

resource "random_password" "db_password" {
  length  = 32
  special = false
}

resource "random_password" "dashboard_secret" {
  length  = 64
  special = false
}

resource "random_password" "api_key" {
  length  = 64
  special = false
}

# ── APIs ──────────────────────────────────────────────

resource "google_project_service" "apis" {
  for_each = toset([
    "compute.googleapis.com",
    "sqladmin.googleapis.com",
    "redis.googleapis.com",
    "servicenetworking.googleapis.com",
    "certificatemanager.googleapis.com",
    "secretmanager.googleapis.com",
  ])
  service            = each.key
  disable_on_destroy = false
}

# ── Service Account ───────────────────────────────────

resource "google_service_account" "acp_vm" {
  account_id   = "acp-vm-sa"
  display_name = "ACP Dashboard VM Service Account"
  depends_on   = [google_project_service.apis]
}

resource "google_project_iam_member" "acp_vm_roles" {
  for_each = toset([
    "roles/secretmanager.secretAccessor",
    "roles/logging.logWriter",
    "roles/monitoring.metricWriter",
    "roles/cloudsql.client",
  ])
  project = var.project_id
  role    = each.key
  member  = "serviceAccount:${google_service_account.acp_vm.email}"
}

# ── VPC + Subnet + Firewall ───────────────────────────

resource "google_compute_network" "acp" {
  name                    = "acp-vpc"
  auto_create_subnetworks = false
  depends_on              = [google_project_service.apis]
}

resource "google_compute_subnetwork" "acp" {
  name          = "acp-subnet"
  ip_cidr_range = "10.0.1.0/24"
  region        = var.region
  network       = google_compute_network.acp.id
}

# Private service access for Cloud SQL + Memorystore
resource "google_compute_global_address" "private_ip" {
  name          = "google-managed-services-${google_compute_network.acp.name}"
  purpose       = "VPC_PEERING"
  address_type  = "INTERNAL"
  prefix_length = 16
  network       = google_compute_network.acp.id
}

resource "google_service_networking_connection" "private_vpc" {
  network                 = google_compute_network.acp.id
  service                 = "servicenetworking.googleapis.com"
  reserved_peering_ranges = [google_compute_global_address.private_ip.name]
}

resource "google_compute_firewall" "lb_health" {
  name      = "acp-allow-lb-health"
  network   = google_compute_network.acp.name
  direction = "INGRESS"
  allow {
    protocol = "tcp"
    ports    = ["3000"]
  }
  source_ranges = ["130.211.0.0/22", "35.191.0.0/16"]
  target_tags   = ["acp-app"]
}

resource "google_compute_firewall" "iap_ssh" {
  name      = "acp-allow-iap-ssh"
  network   = google_compute_network.acp.name
  direction = "INGRESS"
  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
  source_ranges = ["35.235.240.0/20"]
  target_tags   = ["acp-app"]
}

# ── Secret Manager ────────────────────────────────────

resource "google_secret_manager_secret" "db_password" {
  secret_id = "acp-db-password"
  replication { auto {} }
  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_version" "db_password" {
  secret      = google_secret_manager_secret.db_password.id
  secret_data = random_password.db_password.result
}

resource "google_secret_manager_secret" "dashboard_secret" {
  secret_id = "acp-dashboard-secret-key"
  replication { auto {} }
}

resource "google_secret_manager_secret_version" "dashboard_secret" {
  secret      = google_secret_manager_secret.dashboard_secret.id
  secret_data = random_password.dashboard_secret.result
}

resource "google_secret_manager_secret" "api_key" {
  secret_id = "acp-api-key"
  replication { auto {} }
}

resource "google_secret_manager_secret_version" "api_key" {
  secret      = google_secret_manager_secret.api_key.id
  secret_data = random_password.api_key.result
}

# ── Cloud SQL PostgreSQL 16 ───────────────────────────

resource "google_sql_database_instance" "acp" {
  name             = "acp-postgres"
  database_version = "POSTGRES_16"
  region           = var.region

  settings {
    tier              = var.db_tier
    availability_type = var.db_ha ? "REGIONAL" : "ZONAL"
    disk_size         = 32
    disk_type         = "PD_SSD"
    disk_autoresize   = true

    backup_configuration {
      enabled                        = true
      start_time                     = "03:00"
      point_in_time_recovery_enabled = true
    }

    ip_configuration {
      ipv4_enabled    = false
      private_network = google_compute_network.acp.id
      ssl_mode        = "ENCRYPTED_ONLY"
    }
  }

  depends_on = [google_service_networking_connection.private_vpc]
  deletion_protection = var.db_deletion_protection
}

resource "google_sql_database" "acp" {
  name     = "acp"
  instance = google_sql_database_instance.acp.name
}

resource "google_sql_user" "acp" {
  name     = "acpadmin"
  instance = google_sql_database_instance.acp.name
  password = random_password.db_password.result
}

# ── Memorystore Redis 7 ───────────────────────────────

resource "google_redis_instance" "acp" {
  name           = "acp-redis"
  memory_size_gb = 1
  region         = var.region
  redis_version  = "REDIS_7_0"

  connect_mode       = "PRIVATE_SERVICE_ACCESS"
  authorized_network = google_compute_network.acp.id

  auth_enabled            = true
  transit_encryption_mode = "SERVER_AUTHENTICATION"

  tier = var.redis_tier  # BASIC or STANDARD_HA

  depends_on = [google_service_networking_connection.private_vpc]
}

resource "google_secret_manager_secret" "redis_auth" {
  secret_id = "acp-redis-auth"
  replication { auto {} }
}

resource "google_secret_manager_secret_version" "redis_auth" {
  secret      = google_secret_manager_secret.redis_auth.id
  secret_data = google_redis_instance.acp.auth_string
}

# ── Compute Engine VM ─────────────────────────────────

resource "google_compute_instance" "acp" {
  name         = "acp-vm"
  machine_type = var.vm_type
  zone         = var.zone
  tags         = ["acp-app"]

  boot_disk {
    initialize_params {
      image = "ubuntu-os-cloud/ubuntu-2204-lts"
      size  = 30
      type  = "pd-standard"
    }
  }

  network_interface {
    network    = google_compute_network.acp.id
    subnetwork = google_compute_subnetwork.acp.id
    access_config {}  # ephemeral public IP for egress (Docker pull etc.)
  }

  service_account {
    email  = google_service_account.acp_vm.email
    scopes = ["cloud-platform"]
  }

  metadata = {
    enable-oslogin = "TRUE"
  }

  metadata_startup_script = templatefile("${path.module}/startup.sh.tpl", {
    domain        = var.domain
    db_host       = google_sql_database_instance.acp.private_ip_address
    redis_host    = google_redis_instance.acp.host
    admin_emails  = var.admin_emails
    max_agents    = var.max_agents
  })

  depends_on = [
    google_sql_user.acp,
    google_redis_instance.acp,
    google_secret_manager_secret_version.db_password,
  ]
}

# ── Cloud Load Balancer + SSL ─────────────────────────

resource "google_compute_global_address" "lb_ip" {
  name = "acp-lb-ip"
}

resource "google_compute_instance_group" "acp" {
  name = "acp-ig"
  zone = var.zone
  instances = [google_compute_instance.acp.self_link]
  named_port {
    name = "http"
    port = 3000
  }
}

resource "google_compute_health_check" "acp" {
  name = "acp-health"
  http_health_check {
    port         = 3000
    request_path = "/health"
  }
  check_interval_sec = 10
  timeout_sec        = 5
}

resource "google_compute_backend_service" "acp" {
  name          = "acp-backend"
  protocol      = "HTTP"
  port_name     = "http"
  health_checks = [google_compute_health_check.acp.id]

  backend {
    group = google_compute_instance_group.acp.id
  }
}

resource "google_compute_url_map" "acp" {
  name            = "acp-url-map"
  default_service = google_compute_backend_service.acp.id
}

resource "google_compute_managed_ssl_certificate" "acp" {
  name = "acp-ssl"
  managed { domains = [var.domain] }
}

resource "google_compute_target_https_proxy" "acp" {
  name             = "acp-https-proxy"
  url_map          = google_compute_url_map.acp.id
  ssl_certificates = [google_compute_managed_ssl_certificate.acp.id]
}

resource "google_compute_global_forwarding_rule" "acp" {
  name        = "acp-https"
  ip_address  = google_compute_global_address.lb_ip.address
  target      = google_compute_target_https_proxy.acp.id
  port_range  = "443"
}
