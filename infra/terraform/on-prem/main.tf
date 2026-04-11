# ACP On-Premises — K3s/K8s + local PostgreSQL + local Redis

terraform {
  required_version = ">= 1.5"
  required_providers {
    kubernetes = { source = "hashicorp/kubernetes", version = "~> 2.0" }
    helm       = { source = "hashicorp/helm", version = "~> 2.0" }
  }
}

module "kubernetes" {
  source = "../modules/kubernetes"
}

resource "helm_release" "postgresql" {
  name       = "postgresql"
  repository = "https://charts.bitnami.com/bitnami"
  chart      = "postgresql"
  namespace  = module.kubernetes.namespace
  version    = "15.0.0"

  set { name = "auth.postgresPassword"; value = var.db_password }
  set { name = "auth.database"; value = "acp" }
  set { name = "primary.persistence.size"; value = "10Gi" }
}

resource "helm_release" "redis" {
  name       = "redis"
  repository = "https://charts.bitnami.com/bitnami"
  chart      = "redis"
  namespace  = module.kubernetes.namespace
  version    = "19.0.0"

  set { name = "auth.enabled"; value = "false" }
  set { name = "master.persistence.size"; value = "2Gi" }
}

resource "helm_release" "acp_gateway" {
  name      = "acp-gateway"
  chart     = "../../helm/acp-gateway"
  namespace = module.kubernetes.namespace

  values = [file("../../helm/values/values-onprem.yaml")]
}

resource "helm_release" "acp_dashboard" {
  name      = "acp-dashboard"
  chart     = "../../helm/acp-dashboard"
  namespace = module.kubernetes.namespace

  values = [file("../../helm/values/values-onprem.yaml")]
}

variable "db_password" {
  description = "PostgreSQL password (required — no default for security)"
  sensitive   = true
}
