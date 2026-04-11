# ACP on AWS — VPC + RDS + ElastiCache + ALB + EC2 (production-ready)
#
# Deploy:
#   cd infra/terraform/aws
#   terraform init
#   terraform apply -var="db_password=YourSecurePassword"

terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.0" }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      Project     = var.project_name
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}

locals {
  name_prefix = "${var.project_name}-${var.environment}"
  azs         = ["${var.region}a", "${var.region}b"]
}

# ── Data Sources ──────────────────────────────────────────

data "aws_ami" "amazon_linux" {
  most_recent = true
  owners      = ["amazon"]
  filter {
    name   = "name"
    values = ["al2023-ami-*-x86_64"]
  }
}

# ── VPC + Subnets ─────────────────────────────────────────

resource "aws_vpc" "main" {
  cidr_block           = var.vpc_cidr
  enable_dns_hostnames = true
  enable_dns_support   = true
  tags                 = { Name = "${local.name_prefix}-vpc" }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
  tags   = { Name = "${local.name_prefix}-igw" }
}

resource "aws_subnet" "public" {
  count                   = 2
  vpc_id                  = aws_vpc.main.id
  cidr_block              = cidrsubnet(var.vpc_cidr, 8, count.index)
  availability_zone       = local.azs[count.index]
  map_public_ip_on_launch = true
  tags                    = { Name = "${local.name_prefix}-public-${count.index}" }
}

resource "aws_subnet" "private" {
  count             = 2
  vpc_id            = aws_vpc.main.id
  cidr_block        = cidrsubnet(var.vpc_cidr, 8, count.index + 10)
  availability_zone = local.azs[count.index]
  tags              = { Name = "${local.name_prefix}-private-${count.index}" }
}

resource "aws_eip" "nat" {
  domain = "vpc"
  tags   = { Name = "${local.name_prefix}-nat-eip" }
}

resource "aws_nat_gateway" "main" {
  allocation_id = aws_eip.nat.id
  subnet_id     = aws_subnet.public[0].id
  tags          = { Name = "${local.name_prefix}-nat" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }
  tags = { Name = "${local.name_prefix}-public-rt" }
}

resource "aws_route_table" "private" {
  vpc_id = aws_vpc.main.id
  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.main.id
  }
  tags = { Name = "${local.name_prefix}-private-rt" }
}

resource "aws_route_table_association" "public" {
  count          = 2
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

resource "aws_route_table_association" "private" {
  count          = 2
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private.id
}

# ── Security Groups ───────────────────────────────────────

resource "aws_security_group" "alb" {
  name_prefix = "${local.name_prefix}-alb-"
  vpc_id      = aws_vpc.main.id
  ingress {
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  ingress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
  tags = { Name = "${local.name_prefix}-alb-sg" }
}

resource "aws_security_group" "app" {
  name_prefix = "${local.name_prefix}-app-"
  vpc_id      = aws_vpc.main.id
  description = "ACP Dashboard (3000), Gateway (8080), License Server (4000/4001)"
  ingress {
    from_port       = 3000
    to_port         = 3000
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }
  ingress {
    from_port       = 8080
    to_port         = 8080
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }
  ingress {
    from_port       = 4000
    to_port         = 4001
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
  tags = { Name = "${local.name_prefix}-app-sg" }
}

resource "aws_security_group" "database" {
  name_prefix = "${local.name_prefix}-db-"
  vpc_id      = aws_vpc.main.id
  ingress {
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.app.id]
  }
  tags = { Name = "${local.name_prefix}-db-sg" }
}

resource "aws_security_group" "redis" {
  name_prefix = "${local.name_prefix}-redis-"
  vpc_id      = aws_vpc.main.id
  ingress {
    from_port       = 6379
    to_port         = 6379
    protocol        = "tcp"
    security_groups = [aws_security_group.app.id]
  }
  tags = { Name = "${local.name_prefix}-redis-sg" }
}

# ── RDS PostgreSQL ────────────────────────────────────────

resource "aws_db_subnet_group" "main" {
  name       = "${local.name_prefix}-db-subnet"
  subnet_ids = aws_subnet.private[*].id
  tags       = { Name = "${local.name_prefix}-db-subnet" }
}

resource "aws_db_instance" "main" {
  identifier             = "${local.name_prefix}-db"
  engine                 = "postgres"
  engine_version         = "16"
  instance_class         = var.db_instance_class
  allocated_storage      = var.db_allocated_storage
  db_name                = var.db_name_dashboard
  username               = var.db_username
  password               = var.db_password
  db_subnet_group_name   = aws_db_subnet_group.main.name
  vpc_security_group_ids = [aws_security_group.database.id]
  skip_final_snapshot    = var.environment != "production"
  storage_encrypted      = true
  multi_az               = var.environment == "production"
  tags                   = { Name = "${local.name_prefix}-rds" }
}

# ── ElastiCache Redis ─────────────────────────────────────

resource "aws_elasticache_subnet_group" "main" {
  name       = "${local.name_prefix}-redis-subnet"
  subnet_ids = aws_subnet.private[*].id
}

resource "aws_elasticache_cluster" "main" {
  cluster_id           = "${local.name_prefix}-redis"
  engine               = "redis"
  engine_version       = "7.0"
  node_type            = var.redis_node_type
  num_cache_nodes      = 1
  port                 = 6379
  subnet_group_name    = aws_elasticache_subnet_group.main.name
  security_group_ids   = [aws_security_group.redis.id]
  tags                 = { Name = "${local.name_prefix}-redis" }
}

# ── S3 Audit Bucket ───────────────────────────────────────

resource "aws_s3_bucket" "audit" {
  bucket = "${local.name_prefix}-audit-logs"
  tags   = { Name = "${local.name_prefix}-audit" }
}

resource "aws_s3_bucket_versioning" "audit" {
  bucket = aws_s3_bucket.audit.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "audit" {
  bucket = aws_s3_bucket.audit.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

# ── IAM for EC2 ───────────────────────────────────────────

resource "aws_iam_role" "acp_ec2" {
  name = "${local.name_prefix}-ec2-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.acp_ec2.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy_attachment" "cloudwatch" {
  role       = aws_iam_role.acp_ec2.name
  policy_arn = "arn:aws:iam::aws:policy/CloudWatchAgentServerPolicy"
}

resource "aws_iam_role_policy" "s3_audit" {
  name = "${local.name_prefix}-s3-audit"
  role = aws_iam_role.acp_ec2.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action   = ["s3:PutObject", "s3:GetObject", "s3:ListBucket"]
      Effect   = "Allow"
      Resource = [aws_s3_bucket.audit.arn, "${aws_s3_bucket.audit.arn}/*"]
    }]
  })
}

resource "aws_iam_instance_profile" "acp" {
  name = "${local.name_prefix}-ec2-profile"
  role = aws_iam_role.acp_ec2.name
}

# ── EC2: ACP Dashboard ───────────────────────────────────

resource "aws_instance" "dashboard" {
  ami                    = data.aws_ami.amazon_linux.id
  instance_type          = var.instance_type
  subnet_id              = aws_subnet.private[0].id
  vpc_security_group_ids = [aws_security_group.app.id]
  iam_instance_profile   = aws_iam_instance_profile.acp.name
  key_name               = var.key_pair_name != "" ? var.key_pair_name : null

  user_data = base64encode(templatefile("${path.module}/userdata.sh.tpl", {
    service_name       = "acp-dashboard"
    service_port       = 3000
    working_dir        = "/opt/acp-dashboard"
    app_module         = "app:app"
    git_repo_url       = var.git_repo_url
    deploy_mode        = var.deploy_mode
    sdk_install_mode   = var.sdk_install_mode
    sdk_pip_package    = var.sdk_pip_package
    env_vars = {
      ACP_DATABASE_URL         = "postgresql://${var.db_username}:${var.db_password}@${aws_db_instance.main.endpoint}/${var.db_name_dashboard}"
      ACP_DASHBOARD_PORT       = "3000"
      ACP_DASHBOARD_SECRET_KEY = var.dashboard_secret_key
      ACP_LICENSE_SERVER       = var.license_server_url != "" ? var.license_server_url : "http://${aws_instance.license_server.private_ip}:4000"
      GOOGLE_CLIENT_ID         = var.google_client_id
      GOOGLE_CLIENT_SECRET     = var.google_client_secret
    }
  }))

  tags = { Name = "${local.name_prefix}-dashboard" }

  depends_on = [aws_db_instance.main]
}

# ── EC2: ACP License Server ──────────────────────────────

resource "aws_instance" "license_server" {
  ami                    = data.aws_ami.amazon_linux.id
  instance_type          = var.instance_type
  subnet_id              = aws_subnet.private[0].id
  vpc_security_group_ids = [aws_security_group.app.id]
  iam_instance_profile   = aws_iam_instance_profile.acp.name
  key_name               = var.key_pair_name != "" ? var.key_pair_name : null

  user_data = base64encode(templatefile("${path.module}/userdata.sh.tpl", {
    service_name       = "acp-license"
    service_port       = 4000
    working_dir        = "/opt/acp-license-server"
    app_module         = "app:app"
    git_repo_url       = var.git_repo_url
    deploy_mode        = var.deploy_mode
    sdk_install_mode   = var.sdk_install_mode
    sdk_pip_package    = var.sdk_pip_package
    env_vars = {
      ACP_LICENSE_DB_URL = "postgresql://${var.db_username}:${var.db_password}@${aws_db_instance.main.endpoint}/${var.db_name_licenses}"
      ACP_LICENSE_SECRET = var.acp_license_secret
      ACP_ADMIN_KEY      = var.acp_admin_key
      ACP_LICENSE_PORT   = "4000"
      ADMIN_DASHBOARD_PORT = "4001"
    }
  }))

  tags = { Name = "${local.name_prefix}-license-server" }

  depends_on = [aws_db_instance.main]
}

# ── EC2: ACP Gateway ─────────────────────────────────────

resource "aws_instance" "gateway" {
  ami                    = data.aws_ami.amazon_linux.id
  instance_type          = var.instance_type
  subnet_id              = aws_subnet.private[0].id
  vpc_security_group_ids = [aws_security_group.app.id]
  iam_instance_profile   = aws_iam_instance_profile.acp.name
  key_name               = var.key_pair_name != "" ? var.key_pair_name : null

  user_data = base64encode(templatefile("${path.module}/userdata.sh.tpl", {
    service_name       = "acp-gateway"
    service_port       = 8080
    working_dir        = "/opt/acp-gateway"
    app_module         = "app.main:create_app"
    git_repo_url       = var.git_repo_url
    deploy_mode        = var.deploy_mode
    sdk_install_mode   = var.sdk_install_mode
    sdk_pip_package    = var.sdk_pip_package
    env_vars = {
      ACP_DATABASE_URL = "postgresql://${var.db_username}:${var.db_password}@${aws_db_instance.main.endpoint}/${var.db_name_dashboard}"
      ACP_REDIS_URL    = "redis://${aws_elasticache_cluster.main.cache_nodes[0].address}:6379"
      ACP_GATEWAY_PORT = "8080"
    }
  }))

  tags = { Name = "${local.name_prefix}-gateway" }

  depends_on = [aws_db_instance.main, aws_elasticache_cluster.main]
}

# ── Application Load Balancer ─────────────────────────────

resource "aws_lb" "main" {
  name               = "${local.name_prefix}-alb"
  internal           = false
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb.id]
  subnets            = aws_subnet.public[*].id
  tags               = { Name = "${local.name_prefix}-alb" }
}

resource "aws_lb_target_group" "dashboard" {
  name     = "${local.name_prefix}-dashboard-tg"
  port     = 3000
  protocol = "HTTP"
  vpc_id   = aws_vpc.main.id
  health_check {
    path                = "/health"
    healthy_threshold   = 2
    unhealthy_threshold = 3
    interval            = 30
  }
}

resource "aws_lb_target_group" "gateway" {
  name     = "${local.name_prefix}-gateway-tg"
  port     = 8080
  protocol = "HTTP"
  vpc_id   = aws_vpc.main.id
  health_check {
    path                = "/health"
    healthy_threshold   = 2
    unhealthy_threshold = 3
    interval            = 30
  }
}

resource "aws_lb_target_group" "license" {
  name     = "${local.name_prefix}-license-tg"
  port     = 4000
  protocol = "HTTP"
  vpc_id   = aws_vpc.main.id
  health_check {
    path                = "/health"
    healthy_threshold   = 2
    unhealthy_threshold = 3
    interval            = 30
  }
}

resource "aws_lb_target_group_attachment" "dashboard" {
  target_group_arn = aws_lb_target_group.dashboard.arn
  target_id        = aws_instance.dashboard.id
  port             = 3000
}

resource "aws_lb_target_group_attachment" "gateway" {
  target_group_arn = aws_lb_target_group.gateway.arn
  target_id        = aws_instance.gateway.id
  port             = 8080
}

resource "aws_lb_target_group_attachment" "license" {
  target_group_arn = aws_lb_target_group.license.arn
  target_id        = aws_instance.license_server.id
  port             = 4000
}

# HTTP listener — redirect to HTTPS if SSL, otherwise forward to dashboard
resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.main.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.dashboard.arn
  }
}

# ── HTTPS Listener (when SSL cert is available) ──────────

resource "aws_lb_listener" "https" {
  count             = var.create_ssl_cert && var.domain_name != "" ? 1 : 0
  load_balancer_arn = aws_lb.main.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = aws_acm_certificate.main[0].arn

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.dashboard.arn
  }
}

# Redirect HTTP to HTTPS when SSL is enabled
resource "aws_lb_listener_rule" "http_redirect" {
  count        = var.create_ssl_cert && var.domain_name != "" ? 1 : 0
  listener_arn = aws_lb_listener.http.arn
  priority     = 1

  action {
    type = "redirect"
    redirect {
      port        = "443"
      protocol    = "HTTPS"
      status_code = "HTTP_301"
    }
  }

  condition {
    path_pattern { values = ["/*"] }
  }
}

# ── ACM SSL Certificate (optional) ───────────────────────

resource "aws_acm_certificate" "main" {
  count             = var.create_ssl_cert && var.domain_name != "" ? 1 : 0
  domain_name       = var.domain_name
  subject_alternative_names = ["*.${var.domain_name}"]
  validation_method = "DNS"
  tags              = { Name = "${local.name_prefix}-cert" }

  lifecycle { create_before_destroy = true }
}
