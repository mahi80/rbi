output "alb_dns" {
  value = aws_lb.main.dns_name
}

output "dashboard_url" {
  value = "http://${aws_lb.main.dns_name}"
}

output "rds_endpoint" {
  value = aws_db_instance.pg.endpoint
}

output "ecr_repository" {
  value = aws_ecr_repository.acp.repository_url
}

output "ecs_cluster" {
  value = aws_ecs_cluster.main.name
}

output "redis_endpoint" {
  value = aws_elasticache_replication_group.redis.primary_endpoint_address
}
