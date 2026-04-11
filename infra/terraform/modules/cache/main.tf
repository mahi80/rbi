# ACP Cache Module — Redis for session state, loop counts, cost accumulators

variable "provider_type" {
  default = "local"
}

variable "node_type" {
  default = "cache.t3.micro" # AWS
}

variable "resource_group_name" {
  description = "Azure resource group name (required for azure provider)"
  default     = ""
}

variable "location" {
  description = "Azure region (required for azure provider)"
  default     = ""
}

# AWS ElastiCache
resource "aws_elasticache_cluster" "acp" {
  count                = var.provider_type == "aws" ? 1 : 0
  cluster_id           = "acp-redis"
  engine               = "redis"
  node_type            = var.node_type
  num_cache_nodes      = 1
  port                 = 6379
  engine_version       = "7.0"

  tags = {
    Application = "acp"
    Component   = "cache"
  }
}

# Azure Cache for Redis
resource "azurerm_redis_cache" "acp" {
  count               = var.provider_type == "azure" ? 1 : 0
  name                = "acp-redis"
  resource_group_name = var.resource_group_name
  location            = var.location
  capacity            = 0
  family              = "C"
  sku_name            = "Basic"
  minimum_tls_version = "1.2"
}

output "redis_url" {
  value = var.provider_type == "aws" ? (
    length(aws_elasticache_cluster.acp) > 0 ? "redis://${aws_elasticache_cluster.acp[0].cache_nodes[0].address}:6379/0" : ""
  ) : "redis://localhost:6379/0"
}
