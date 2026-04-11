# ── Networking ────────────────────────────────────────────
output "vpc_id" {
  value = aws_vpc.main.id
}

output "alb_dns_name" {
  description = "ALB public DNS — point your domain CNAME here"
  value       = aws_lb.main.dns_name
}

# ── Database ──────────────────────────────────────────────
output "rds_endpoint" {
  value = aws_db_instance.main.endpoint
}

output "dashboard_database_url" {
  description = "Connection string for ACP Dashboard"
  sensitive   = true
  value       = "postgresql://${var.db_username}:${var.db_password}@${aws_db_instance.main.endpoint}/acp_dashboard"
}

output "license_database_url" {
  description = "Connection string for ACP License Server"
  sensitive   = true
  value       = "postgresql://${var.db_username}:${var.db_password}@${aws_db_instance.main.endpoint}/acp_licenses"
}

# ── Cache ─────────────────────────────────────────────────
output "redis_endpoint" {
  value = "${aws_elasticache_cluster.main.cache_nodes[0].address}:6379"
}

# ── Storage ───────────────────────────────────────────────
output "s3_audit_bucket" {
  value = aws_s3_bucket.audit.id
}

# ── Compute ───────────────────────────────────────────────
output "dashboard_instance_id" {
  value = aws_instance.dashboard.id
}

output "license_server_instance_id" {
  value = aws_instance.license_server.id
}

output "gateway_instance_id" {
  value = aws_instance.gateway.id
}

# ── URLs ──────────────────────────────────────────────────
output "dashboard_url" {
  description = "Dashboard URL (via ALB)"
  value       = "http://${aws_lb.main.dns_name}"
}
