output "dashboard_url" {
  value       = "https://${var.domain}"
  description = "Dashboard public URL (point DNS to load_balancer_ip first)"
}

output "load_balancer_ip" {
  value       = google_compute_global_address.lb_ip.address
  description = "Create an A record for your domain pointing to this IP"
}

output "vm_name" {
  value       = google_compute_instance.acp.name
  description = "SSH: gcloud compute ssh ${google_compute_instance.acp.name} --zone=${var.zone} --tunnel-through-iap"
}

output "db_private_ip" {
  value       = google_sql_database_instance.acp.private_ip_address
  description = "Cloud SQL private IP (app connects to this)"
}

output "redis_host" {
  value       = google_redis_instance.acp.host
  description = "Memorystore Redis private IP"
}

output "service_account" {
  value       = google_service_account.acp_vm.email
  description = "SA used by VM — has secretAccessor + cloudsql.client"
}

output "next_steps" {
  value = <<EOT

═══════════════════════════════════════════════════════════
 DEPLOYMENT COMPLETE
═══════════════════════════════════════════════════════════

 1. Create DNS A record:
    ${var.domain} → ${google_compute_global_address.lb_ip.address}

 2. Wait 5-15 min for Google-managed SSL cert to provision
    (requires DNS to be resolvable first)

 3. Check status:
    curl https://${var.domain}/health

 4. License (20-agent embedded PRO already configured)
    curl https://${var.domain}/api/license

 5. SSH to VM if needed:
    gcloud compute ssh ${google_compute_instance.acp.name} \\
      --zone=${var.zone} --tunnel-through-iap

EOT
}
