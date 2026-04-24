output "dr_vm_name" {
  value = azurerm_linux_virtual_machine.dr.name
}

output "dr_vm_public_ip" {
  description = "Static public IP for the DR VM. Point Cloudflare LB origin at this address."
  value       = azurerm_public_ip.dr.ip_address
}

output "dr_key_vault_name" {
  description = "Key Vault holding env secrets + license private key."
  value       = azurerm_key_vault.dr.name
}

output "dr_key_vault_uri" {
  value = azurerm_key_vault.dr.vault_uri
}

output "dr_storage_account" {
  description = "Blob storage account for PG dumps + license keys backups."
  value       = azurerm_storage_account.backups.name
}

output "dr_pg_dumps_container" {
  value = azurerm_storage_container.pg_dumps.name
}

output "dr_license_keys_container" {
  value = azurerm_storage_container.license_keys.name
}

output "dr_pg_fqdn" {
  description = "PostgreSQL Flexible Server FQDN. Connection string built by dr-activate.sh."
  value       = azurerm_postgresql_flexible_server.dr.fqdn
}

output "dr_pg_name" {
  description = "Flexible Server name (for az postgres flexible-server start/stop)."
  value       = azurerm_postgresql_flexible_server.dr.name
}

output "next_steps" {
  description = "What to run after `terraform apply` completes."
  value       = <<-EOT

    ✅ DR infrastructure provisioned in RG ${var.resource_group}, region ${var.location}.

    Next steps (one-time seed + cost optimisation):

      1. STOP the PostgreSQL Flexible Server NOW (it starts running by
         default — a running B1ms burns ~$15/mo; stopped is ~$4/mo):

         az postgres flexible-server stop \
           -g ${var.resource_group} -n ${azurerm_postgresql_flexible_server.dr.name} \
           --subscription ${var.subscription_id}

      2. From vm-mirofish (primary), run the seed script:
         scripts/dr-seed.sh \
           --dr-sub ${var.subscription_id} \
           --dr-kv ${azurerm_key_vault.dr.name} \
           --dr-storage ${azurerm_storage_account.backups.name}

         This copies /root/acp-google.env values → Key Vault, and the
         license-keys volume contents → Blob Storage.

      3. Install the nightly PG dump cron on primary:
         scripts/dr-backup.sh --install

      4. Provision Cloudflare LB per deploy/dr/cloudflare-lb.md,
         pointing the DR pool at ${azurerm_public_ip.dr.ip_address}.

      5. Stop the DR VM to enter cold-standby:
         az vm deallocate -g ${var.resource_group} -n ${var.vm_name} \
           --subscription ${var.subscription_id}

    On DR activation:
      scripts/dr-activate.sh
        (activates PG Flexible Server + VM + restores pg_dump)

    PostgreSQL details:
      FQDN: ${azurerm_postgresql_flexible_server.dr.fqdn}
      Admin user: ${var.pg_admin_username}
      Password: stored in Key Vault as secret `pg-admin-password`
      Initial database: acp (pre-created)

  EOT
}
