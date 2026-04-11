# ACP on GCP — GKE + Cloud SQL + Memorystore + Cloud Storage

terraform {
  required_version = ">= 1.5"
  required_providers {
    google = { source = "hashicorp/google", version = "~> 5.0" }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

variable "project_id" {}
variable "region" { default = "us-central1" }
variable "db_password" { sensitive = true }

module "database" {
  source        = "../modules/database"
  provider_type = "gcp"
  db_password   = var.db_password
}

module "cache" {
  source        = "../modules/cache"
  provider_type = "gcp"
}

module "storage" {
  source        = "../modules/storage"
  provider_type = "gcp"
}
