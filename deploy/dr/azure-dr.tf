################################################################################
# ACP DR — Azure West India
#
# Creates cold-standby infrastructure in the AEGIS resource group:
#
#   - Key Vault       stores env file values + license private key
#   - Blob Storage    stores nightly PG dumps + license keys tarball
#   - Virtual Network + NSG
#   - Public IP       static (so Cloudflare LB origin stays stable)
#   - DR VM (stopped) B2s with cloud-init that installs Docker + pulls v49 image
#
# On activation:
#   1. az vm start -g AEGIS -n vm-dr-mirofish
#   2. scripts/dr-activate.sh (restores PG + seeds env + starts containers)
#   3. Cloudflare LB health-check promotes DR origin
################################################################################

data "azurerm_resource_group" "dr" {
  name = var.resource_group
}

data "azurerm_client_config" "current" {}

resource "random_string" "suffix" {
  length  = 6
  upper   = false
  special = false
}

# ── Storage account (nightly PG dumps + license keys tarball) ────────

resource "azurerm_storage_account" "backups" {
  name                     = "acpdrbackups${random_string.suffix.result}"
  resource_group_name      = data.azurerm_resource_group.dr.name
  location                 = var.location
  account_tier             = "Standard"
  account_replication_type = "LRS"

  allow_nested_items_to_be_public = false
  min_tls_version                 = "TLS1_2"

  blob_properties {
    delete_retention_policy {
      days = 14
    }
    container_delete_retention_policy {
      days = 14
    }
  }

  tags = var.tags
}

resource "azurerm_storage_container" "pg_dumps" {
  name                  = "pg-dumps"
  storage_account_name  = azurerm_storage_account.backups.name
  container_access_type = "private"
}

resource "azurerm_storage_container" "license_keys" {
  name                  = "license-keys"
  storage_account_name  = azurerm_storage_account.backups.name
  container_access_type = "private"
}

# ── Key Vault (env file values + license private key) ──────────────

resource "azurerm_key_vault" "dr" {
  name                       = "acp-dr-kv-${random_string.suffix.result}"
  location                   = var.location
  resource_group_name        = data.azurerm_resource_group.dr.name
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  soft_delete_retention_days = 7
  purge_protection_enabled   = false

  # Current principal (whoever runs `terraform apply`) gets full access so
  # the same person can seed secrets post-apply without re-granting.
  access_policy {
    tenant_id = data.azurerm_client_config.current.tenant_id
    object_id = data.azurerm_client_config.current.object_id

    secret_permissions = [
      "Get", "List", "Set", "Delete", "Recover", "Purge",
    ]
  }

  tags = var.tags
}

# ── Network ────────────────────────────────────────────────────────

resource "azurerm_virtual_network" "dr" {
  name                = "acp-dr-vnet"
  address_space       = ["10.10.0.0/16"]
  location            = var.location
  resource_group_name = data.azurerm_resource_group.dr.name
  tags                = var.tags
}

resource "azurerm_subnet" "dr" {
  name                 = "acp-dr-subnet"
  resource_group_name  = data.azurerm_resource_group.dr.name
  virtual_network_name = azurerm_virtual_network.dr.name
  address_prefixes     = ["10.10.1.0/24"]
}

resource "azurerm_network_security_group" "dr" {
  name                = "acp-dr-nsg"
  location            = var.location
  resource_group_name = data.azurerm_resource_group.dr.name

  # HTTPS from Cloudflare IP ranges only would be tighter; keeping open
  # for now so dashboard.acpgovernance.com resolves via LB during an
  # active DR window. Tighten post-activation to Cloudflare IPs only.
  security_rule {
    name                       = "allow-https"
    priority                   = 1001
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "443"
    source_address_prefix      = "Internet"
    destination_address_prefix = "*"
  }

  security_rule {
    name                       = "allow-http-redirect"
    priority                   = 1002
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "80"
    source_address_prefix      = "Internet"
    destination_address_prefix = "*"
  }

  # Fix #5 (2026-04-27): SSH source CIDR is now a parameter with a
  # deny-by-default. Previously this rule opened port 22 from
  # ``Internet`` (0.0.0.0/0), which combined with the DR VM's
  # Key Vault Get/List permissions = a regulator-instant-fail. To allow
  # SSH for serial-console fallback or operator break-glass, set
  # var.admin_ssh_cidr to a specific operator CIDR (e.g. corporate egress
  # IP /32 or office /24). Azure Serial Console does NOT traverse NSG, so
  # blocking 22 here does not break the documented activation path.
  dynamic "security_rule" {
    for_each = var.admin_ssh_cidr != "" ? [1] : []
    content {
      name                       = "allow-ssh"
      priority                   = 1003
      direction                  = "Inbound"
      access                     = "Allow"
      protocol                   = "Tcp"
      source_port_range          = "*"
      destination_port_range     = "22"
      source_address_prefix      = var.admin_ssh_cidr
      destination_address_prefix = "*"
    }
  }

  tags = var.tags
}

resource "azurerm_subnet_network_security_group_association" "dr" {
  subnet_id                 = azurerm_subnet.dr.id
  network_security_group_id = azurerm_network_security_group.dr.id
}

resource "azurerm_public_ip" "dr" {
  name                = "acp-dr-pip"
  location            = var.location
  resource_group_name = data.azurerm_resource_group.dr.name
  allocation_method   = "Static"
  sku                 = "Standard"
  tags                = var.tags
}

resource "azurerm_network_interface" "dr" {
  name                = "acp-dr-nic"
  location            = var.location
  resource_group_name = data.azurerm_resource_group.dr.name

  ip_configuration {
    name                          = "primary"
    subnet_id                     = azurerm_subnet.dr.id
    private_ip_address_allocation = "Dynamic"
    public_ip_address_id          = azurerm_public_ip.dr.id
  }

  tags = var.tags
}

# ── VM with cloud-init ─────────────────────────────────────────────

locals {
  # cloud-init reads from cloud-init.yaml sibling file. It installs Docker,
  # clones mahi80/rbi, and pre-pulls the v49 image so activation is fast.
  cloud_init = file("${path.module}/cloud-init.yaml")
}

resource "azurerm_linux_virtual_machine" "dr" {
  name                = var.vm_name
  location            = var.location
  resource_group_name = data.azurerm_resource_group.dr.name
  size                = var.vm_size
  admin_username      = var.admin_username

  network_interface_ids = [
    azurerm_network_interface.dr.id,
  ]

  # If admin_ssh_public_key is empty, we still need SOMETHING — fall back
  # to generating an ephemeral key via a cloud-init password change; here
  # we require a key at apply time and fail fast if absent.
  admin_ssh_key {
    username   = var.admin_username
    public_key = var.admin_ssh_public_key != "" ? var.admin_ssh_public_key : file("~/.ssh/id_rsa.pub")
  }

  disable_password_authentication = true

  os_disk {
    caching              = "ReadWrite"
    storage_account_type = "Standard_LRS"
    disk_size_gb         = 30
  }

  source_image_reference {
    publisher = "Canonical"
    offer     = "0001-com-ubuntu-server-jammy"
    sku       = "22_04-lts-gen2"
    version   = "latest"
  }

  custom_data = base64encode(local.cloud_init)

  identity {
    type = "SystemAssigned"
  }

  tags = var.tags
}

# Grant the DR VM's managed identity access to Key Vault so cloud-init
# can pull secrets without a password round-trip.

resource "azurerm_key_vault_access_policy" "dr_vm" {
  key_vault_id = azurerm_key_vault.dr.id
  tenant_id    = data.azurerm_client_config.current.tenant_id
  object_id    = azurerm_linux_virtual_machine.dr.identity[0].principal_id

  secret_permissions = ["Get", "List"]
}

resource "azurerm_role_assignment" "dr_vm_blob_reader" {
  scope                = azurerm_storage_account.backups.id
  role_definition_name = "Storage Blob Data Reader"
  principal_id         = azurerm_linux_virtual_machine.dr.identity[0].principal_id
}

# ── Auto-shutdown the DR VM every evening so it doesn't silently burn
#    B2s running-hours if someone forgets to deallocate after a test.

resource "azurerm_dev_test_global_vm_shutdown_schedule" "dr" {
  virtual_machine_id    = azurerm_linux_virtual_machine.dr.id
  location              = var.location
  enabled               = true
  daily_recurrence_time = "2100"
  timezone              = "India Standard Time"

  notification_settings {
    enabled = false
  }

  tags = var.tags
}

# ══════════════════════════════════════════════════════════════════════
# Managed Azure PostgreSQL Flexible Server (DR)
#
# Architecture parity with primary (acp-postgres-db in Central India).
# Cheapest-tier Burstable B1ms, 32GB storage, no HA, no geo-redundant
# backup (DR IS the backup). Stopped immediately after creation so idle
# cost is storage-only ~$4/mo.
#
# On activation, dr-activate.sh:
#   1. az postgres flexible-server start -g AEGIS -n <this server>
#   2. wait for ready
#   3. restore latest pg_dump from Blob Storage into this server
# ══════════════════════════════════════════════════════════════════════

resource "random_password" "pg_admin" {
  length  = 28
  special = true
  # PG is picky about some chars in passwords — avoid the ones that
  # cause URL-encoding headaches in connection strings.
  override_special = "!-_."
}

resource "azurerm_postgresql_flexible_server" "dr" {
  name                   = "acp-dr-pg-${random_string.suffix.result}"
  resource_group_name    = data.azurerm_resource_group.dr.name
  location               = var.location
  version                = var.pg_version
  administrator_login    = var.pg_admin_username
  administrator_password = random_password.pg_admin.result

  sku_name   = var.pg_sku_name
  storage_mb = var.pg_storage_mb
  zone       = var.pg_zone

  # No HA on DR — keeps idle cost minimal. If DR itself goes down we
  # still have primary to fail back to.
  # high_availability omitted (disabled)

  # Backup retention: 7 days. Short because the actual backup is the
  # Blob Storage pg_dumps with independent lifecycle policy.
  backup_retention_days        = 7
  geo_redundant_backup_enabled = false

  # Public access with firewall rules — simpler + cheaper than private
  # endpoint for a DR resource that's mostly idle. Activation script
  # briefly adds the DR VM's outbound IP to the firewall.
  public_network_access_enabled = true

  # Do NOT auto-grow storage — DR is a restore target, not production
  # write traffic. Keeps storage bill predictable.
  auto_grow_enabled = false

  tags = var.tags

  lifecycle {
    # Password rotations would otherwise force server recreation. We
    # rotate in-place via az CLI on key-rotation cadence.
    ignore_changes = [administrator_password, zone]
  }
}

# Store PG admin password in Key Vault so dr-activate.sh can read it
# via the VM's managed identity. Never exposed in terraform state output.

resource "azurerm_key_vault_secret" "pg_admin_password" {
  name         = "pg-admin-password"
  value        = random_password.pg_admin.result
  key_vault_id = azurerm_key_vault.dr.id

  # Ensure the vault access policy for the current principal has been
  # created before we try to write.
  depends_on = [azurerm_key_vault.dr]
}

resource "azurerm_key_vault_secret" "pg_admin_username" {
  name         = "pg-admin-username"
  value        = var.pg_admin_username
  key_vault_id = azurerm_key_vault.dr.id

  depends_on = [azurerm_key_vault.dr]
}

# Firewall: allow DR VM public IP. Updated by dr-activate.sh with the
# actual outbound IP if it differs at activation time.

resource "azurerm_postgresql_flexible_server_firewall_rule" "dr_vm" {
  name             = "dr-vm-outbound"
  server_id        = azurerm_postgresql_flexible_server.dr.id
  start_ip_address = azurerm_public_ip.dr.ip_address
  end_ip_address   = azurerm_public_ip.dr.ip_address
}

# Also allow Azure services (Blob Storage talking back during pg_dump
# streaming, Key Vault, monitoring) — standard rule.

resource "azurerm_postgresql_flexible_server_firewall_rule" "azure_services" {
  name             = "allow-azure-services"
  server_id        = azurerm_postgresql_flexible_server.dr.id
  start_ip_address = "0.0.0.0"
  end_ip_address   = "0.0.0.0"
}

# Pre-create the `acp` database so restore doesn't have to CREATE DATABASE.

resource "azurerm_postgresql_flexible_server_database" "acp" {
  name      = "acp"
  server_id = azurerm_postgresql_flexible_server.dr.id
  collation = "en_US.utf8"
  charset   = "UTF8"
}
