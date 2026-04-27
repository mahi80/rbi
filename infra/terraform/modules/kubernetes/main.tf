# ACP Kubernetes Module — Provider-agnostic K8s namespace and RBAC setup

variable "namespace" {
  description = "Kubernetes namespace for ACP"
  default     = "acp"
}

variable "business_units" {
  description = "List of business units for namespace isolation"
  type        = list(string)
  default     = ["treasury", "manufacturing", "abcl"]
}

resource "kubernetes_namespace" "acp" {
  metadata {
    name = var.namespace
    labels = {
      app     = "acp"
      managed = "terraform"
    }
  }
}

resource "kubernetes_namespace" "bu" {
  for_each = toset(var.business_units)
  metadata {
    name = "acp-${each.key}"
    labels = {
      app           = "acp"
      business_unit = each.key
    }
  }
}

resource "kubernetes_service_account" "gateway" {
  metadata {
    name      = "acp-gateway"
    namespace = kubernetes_namespace.acp.metadata[0].name
  }
}

resource "kubernetes_role" "gateway" {
  metadata {
    name      = "acp-gateway-role"
    namespace = kubernetes_namespace.acp.metadata[0].name
  }
  rule {
    api_groups = [""]
    resources  = ["configmaps", "secrets"]
    verbs      = ["get", "list"]
  }
}

resource "kubernetes_role_binding" "gateway" {
  metadata {
    name      = "acp-gateway-binding"
    namespace = kubernetes_namespace.acp.metadata[0].name
  }
  role_ref {
    api_group = "rbac.authorization.k8s.io"
    kind      = "Role"
    name      = kubernetes_role.gateway.metadata[0].name
  }
  subject {
    kind      = "ServiceAccount"
    name      = kubernetes_service_account.gateway.metadata[0].name
    namespace = kubernetes_namespace.acp.metadata[0].name
  }
}

output "namespace" {
  value = kubernetes_namespace.acp.metadata[0].name
}

output "bu_namespaces" {
  value = { for k, v in kubernetes_namespace.bu : k => v.metadata[0].name }
}
