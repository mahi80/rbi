# ACP Storage Module — Object storage for audit exports, checkpoints, model artifacts

variable "provider_type" {
  default = "local"
}

variable "bucket_name" {
  default = "acp-audit-logs"
}

variable "region" {
  default = "us-east-1"
}

# AWS S3
resource "aws_s3_bucket" "acp" {
  count  = var.provider_type == "aws" ? 1 : 0
  bucket = var.bucket_name

  tags = {
    Application = "acp"
    Component   = "storage"
  }
}

resource "aws_s3_bucket_versioning" "acp" {
  count  = var.provider_type == "aws" ? 1 : 0
  bucket = aws_s3_bucket.acp[0].id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "acp" {
  count  = var.provider_type == "aws" ? 1 : 0
  bucket = aws_s3_bucket.acp[0].id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# Azure Blob Storage
resource "azurerm_storage_account" "acp" {
  count                    = var.provider_type == "azure" ? 1 : 0
  name                     = "acpauditstorage"
  resource_group_name      = "rg-acp"
  location                 = "eastus"
  account_tier             = "Standard"
  account_replication_type = "LRS"
  min_tls_version          = "TLS1_2"
}

output "bucket_name" {
  value = var.provider_type == "aws" && length(aws_s3_bucket.acp) > 0 ? aws_s3_bucket.acp[0].id : var.bucket_name
}
