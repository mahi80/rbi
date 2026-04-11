# ACP Networking Module — VPC/VNet + security groups for ACP services

variable "provider_type" {
  default = "aws"
}

variable "vpc_cidr" {
  default = "10.0.0.0/16"
}

# AWS VPC
resource "aws_vpc" "acp" {
  count      = var.provider_type == "aws" ? 1 : 0
  cidr_block = var.vpc_cidr
  tags       = { Name = "acp-vpc" }
}

resource "aws_subnet" "acp_private" {
  count             = var.provider_type == "aws" ? 2 : 0
  vpc_id            = aws_vpc.acp[0].id
  cidr_block        = cidrsubnet(var.vpc_cidr, 8, count.index + 1)
  availability_zone = data.aws_availability_zones.available.names[count.index]
  tags              = { Name = "acp-private-${count.index}" }
}

resource "aws_security_group" "acp_gateway" {
  count  = var.provider_type == "aws" ? 1 : 0
  name   = "acp-gateway-sg"
  vpc_id = aws_vpc.acp[0].id

  ingress {
    from_port   = 8080
    to_port     = 8080
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
    description = "ACP Gateway"
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

data "aws_availability_zones" "available" {
  state = "available"
}

output "vpc_id" {
  value = var.provider_type == "aws" && length(aws_vpc.acp) > 0 ? aws_vpc.acp[0].id : ""
}
