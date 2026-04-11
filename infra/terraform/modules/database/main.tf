# ACP Database Module — PostgreSQL for audit logs, consent, assessments

variable "provider_type" {
  description = "Cloud provider: aws, azure, gcp, local"
  default     = "local"
}

variable "db_name" {
  default = "acp"
}

variable "db_user" {
  default = "acp"
}

variable "db_password" {
  sensitive = true
}

variable "resource_group_name" {
  description = "Azure resource group name (required for azure provider)"
  default     = ""
}

variable "location" {
  description = "Azure region (required for azure provider)"
  default     = ""
}

variable "instance_class" {
  default = "db.t3.micro" # AWS
}

# AWS RDS
resource "aws_db_instance" "acp" {
  count                = var.provider_type == "aws" ? 1 : 0
  identifier           = "acp-postgres"
  engine               = "postgres"
  engine_version       = "16"
  instance_class       = var.instance_class
  allocated_storage    = 20
  db_name              = var.db_name
  username             = var.db_user
  password             = var.db_password
  skip_final_snapshot  = true
  publicly_accessible  = false

  tags = {
    Application = "acp"
    Component   = "database"
  }
}

# Azure Database for PostgreSQL
resource "azurerm_postgresql_flexible_server" "acp" {
  count               = var.provider_type == "azure" ? 1 : 0
  name                = "acp-postgres"
  resource_group_name = var.resource_group_name
  location            = var.location
  version             = "16"
  sku_name            = "B_Standard_B1ms"

  administrator_login    = var.db_user
  administrator_password = var.db_password

  storage_mb = 32768
}

output "connection_string" {
  sensitive = true
  value = var.provider_type == "aws" ? (
    length(aws_db_instance.acp) > 0 ? "postgresql://${var.db_user}:${var.db_password}@${aws_db_instance.acp[0].endpoint}/${var.db_name}" : ""
  ) : "postgresql://${var.db_user}:${var.db_password}@localhost:5432/${var.db_name}"
}
