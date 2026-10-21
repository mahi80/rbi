################################################################################
# VMs: SOC (dashboard + AEGIS), target app (Juice Shop), attack runner, optional F5 VE.
# All Ubuntu 24.04, SSH-key only, auto-shutdown every evening.
################################################################################

locals {
  vm_image = {
    publisher = "Canonical"
    offer     = "ubuntu-24_04-lts"
    sku       = "server"
    version   = "latest"
  }
  admin_user = "azureuser"
}

# ── Public IPs ────────────────────────────────────────────────────────────────

resource "azurerm_public_ip" "soc" {
  name                = "${local.name}-pip-soc"
  location            = azurerm_resource_group.sb.location
  resource_group_name = azurerm_resource_group.sb.name
  allocation_method   = "Static"
  sku                 = "Standard"
  tags                = local.tags
}

resource "azurerm_public_ip" "target" {
  name                = "${local.name}-pip-target"
  location            = azurerm_resource_group.sb.location
  resource_group_name = azurerm_resource_group.sb.name
  allocation_method   = "Static"
  sku                 = "Standard"
  tags                = local.tags
}

resource "azurerm_public_ip" "runner" {
  name                = "${local.name}-pip-runner"
  location            = azurerm_resource_group.sb.location
  resource_group_name = azurerm_resource_group.sb.name
  allocation_method   = "Static"
  sku                 = "Standard"
  tags                = local.tags
}

# ── NICs ──────────────────────────────────────────────────────────────────────

resource "azurerm_network_interface" "soc" {
  name                = "${local.name}-nic-soc"
  location            = azurerm_resource_group.sb.location
  resource_group_name = azurerm_resource_group.sb.name
  tags                = local.tags

  ip_configuration {
    name                          = "primary"
    subnet_id                     = azurerm_subnet.soc.id
    private_ip_address_allocation = "Static"
    private_ip_address            = "10.42.1.10"
    public_ip_address_id          = azurerm_public_ip.soc.id
  }
}

resource "azurerm_network_interface" "target" {
  name                = "${local.name}-nic-target"
  location            = azurerm_resource_group.sb.location
  resource_group_name = azurerm_resource_group.sb.name
  tags                = local.tags

  ip_configuration {
    name                          = "primary"
    subnet_id                     = azurerm_subnet.target.id
    private_ip_address_allocation = "Static"
    private_ip_address            = "10.42.2.10"
    public_ip_address_id          = azurerm_public_ip.target.id
  }
}

resource "azurerm_network_interface" "runner" {
  name                = "${local.name}-nic-runner"
  location            = azurerm_resource_group.sb.location
  resource_group_name = azurerm_resource_group.sb.name
  tags                = local.tags

  ip_configuration {
    name                          = "primary"
    subnet_id                     = azurerm_subnet.runner.id
    private_ip_address_allocation = "Static"
    private_ip_address            = "10.42.3.10"
    public_ip_address_id          = azurerm_public_ip.runner.id
  }
}

# ── SOC VM ────────────────────────────────────────────────────────────────────

resource "azurerm_linux_virtual_machine" "soc" {
  name                            = "${local.name}-vm-soc"
  location                        = azurerm_resource_group.sb.location
  resource_group_name             = azurerm_resource_group.sb.name
  size                            = var.soc_vm_size
  admin_username                  = local.admin_user
  disable_password_authentication = true
  network_interface_ids           = [azurerm_network_interface.soc.id]
  custom_data                     = base64encode(file("${path.module}/cloud-init/soc.yaml"))
  tags                            = merge(local.tags, { role = "soc" })

  admin_ssh_key {
    username   = local.admin_user
    public_key = var.ssh_public_key
  }

  os_disk {
    name                 = "${local.name}-osdisk-soc"
    caching              = "ReadWrite"
    storage_account_type = "Premium_LRS"
    disk_size_gb         = 128
  }

  source_image_reference {
    publisher = local.vm_image.publisher
    offer     = local.vm_image.offer
    sku       = local.vm_image.sku
    version   = local.vm_image.version
  }

  identity {
    type = "SystemAssigned"
  }
}

# The SOC VM can write dataset exports / receipts to the bank-side bucket analogue.
resource "azurerm_role_assignment" "soc_blob" {
  scope                = azurerm_storage_account.datasets.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_linux_virtual_machine.soc.identity[0].principal_id
}

# Azure Monitor Agent: ships the rsyslog CEF stream (514/local4) to CommonSecurityLog.
resource "azurerm_virtual_machine_extension" "soc_ama" {
  name                       = "AzureMonitorLinuxAgent"
  virtual_machine_id         = azurerm_linux_virtual_machine.soc.id
  publisher                  = "Microsoft.Azure.Monitor"
  type                       = "AzureMonitorLinuxAgent"
  type_handler_version       = "1.30"
  auto_upgrade_minor_version = true
  automatic_upgrade_enabled  = true
  tags                       = local.tags
}

resource "azurerm_monitor_data_collection_rule_association" "soc_cef" {
  name                    = "${local.name}-dcra-cef"
  target_resource_id      = azurerm_linux_virtual_machine.soc.id
  data_collection_rule_id = azurerm_monitor_data_collection_rule.cef.id
  depends_on              = [azurerm_virtual_machine_extension.soc_ama]
}

# ── Target app VM (OWASP Juice Shop on :3000, origin of Front Door) ───────────

resource "azurerm_linux_virtual_machine" "target" {
  name                            = "${local.name}-vm-target"
  location                        = azurerm_resource_group.sb.location
  resource_group_name             = azurerm_resource_group.sb.name
  size                            = var.target_vm_size
  admin_username                  = local.admin_user
  disable_password_authentication = true
  network_interface_ids           = [azurerm_network_interface.target.id]
  custom_data                     = base64encode(file("${path.module}/cloud-init/target.yaml"))
  tags                            = merge(local.tags, { role = "target" })

  admin_ssh_key {
    username   = local.admin_user
    public_key = var.ssh_public_key
  }

  os_disk {
    name                 = "${local.name}-osdisk-target"
    caching              = "ReadWrite"
    storage_account_type = "Standard_LRS"
    disk_size_gb         = 32
  }

  source_image_reference {
    publisher = local.vm_image.publisher
    offer     = local.vm_image.offer
    sku       = local.vm_image.sku
    version   = local.vm_image.version
  }
}

# ── Attack runner VM ──────────────────────────────────────────────────────────

resource "azurerm_linux_virtual_machine" "runner" {
  name                            = "${local.name}-vm-runner"
  location                        = azurerm_resource_group.sb.location
  resource_group_name             = azurerm_resource_group.sb.name
  size                            = var.runner_vm_size
  admin_username                  = local.admin_user
  disable_password_authentication = true
  network_interface_ids           = [azurerm_network_interface.runner.id]
  custom_data                     = base64encode(file("${path.module}/cloud-init/runner.yaml"))
  tags                            = merge(local.tags, { role = "runner" })

  admin_ssh_key {
    username   = local.admin_user
    public_key = var.ssh_public_key
  }

  os_disk {
    name                 = "${local.name}-osdisk-runner"
    caching              = "ReadWrite"
    storage_account_type = "Standard_LRS"
    disk_size_gb         = 32
  }

  source_image_reference {
    publisher = local.vm_image.publisher
    offer     = local.vm_image.offer
    sku       = local.vm_image.sku
    version   = local.vm_image.version
  }
}

# ── Auto-shutdown (every VM, every evening) ───────────────────────────────────

locals {
  shutdown_vms = var.shutdown_time == "" ? {} : {
    soc    = azurerm_linux_virtual_machine.soc.id
    target = azurerm_linux_virtual_machine.target.id
    runner = azurerm_linux_virtual_machine.runner.id
  }
}

resource "azurerm_dev_test_global_vm_shutdown_schedule" "vms" {
  for_each              = local.shutdown_vms
  virtual_machine_id    = each.value
  location              = azurerm_resource_group.sb.location
  enabled               = true
  daily_recurrence_time = var.shutdown_time
  timezone              = var.shutdown_timezone

  notification_settings {
    enabled = false
  }
}

# ── Optional: F5 BIG-IP VE (BYOL — enter the 30-day trial key in the BIG-IP UI) ──
# Single-NIC deployment: management UI on :8443, data plane on :80/:443 of the same IP.
# Point an ASM policy at 10.42.2.10:3000 and log ASM events to the SOC VM (10.42.1.10:514,
# "key=value" remote logger) — that exercises the F5 ingest path and F5WafConnector live.

resource "azurerm_marketplace_agreement" "f5" {
  count     = var.enable_f5 ? 1 : 0
  publisher = "f5-networks"
  offer     = "f5-big-ip-byol"
  plan      = "f5-big-all-2slot-byol"
}

resource "azurerm_public_ip" "f5" {
  count               = var.enable_f5 ? 1 : 0
  name                = "${local.name}-pip-f5"
  location            = azurerm_resource_group.sb.location
  resource_group_name = azurerm_resource_group.sb.name
  allocation_method   = "Static"
  sku                 = "Standard"
  tags                = local.tags
}

resource "azurerm_network_security_group" "f5" {
  count               = var.enable_f5 ? 1 : 0
  name                = "${local.name}-nsg-f5"
  location            = azurerm_resource_group.sb.location
  resource_group_name = azurerm_resource_group.sb.name
  tags                = local.tags

  security_rule {
    name                       = "mgmt-admin"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_ranges    = ["22", "8443"]
    source_address_prefix      = var.admin_cidr
    destination_address_prefix = "*"
  }
  security_rule {
    name                       = "data-plane"
    priority                   = 110
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_ranges    = ["80", "443"]
    source_address_prefix      = "*"
    destination_address_prefix = "*"
  }
}

resource "azurerm_subnet_network_security_group_association" "f5" {
  count                     = var.enable_f5 ? 1 : 0
  subnet_id                 = azurerm_subnet.f5_external.id
  network_security_group_id = azurerm_network_security_group.f5[0].id
}

resource "azurerm_network_interface" "f5" {
  count               = var.enable_f5 ? 1 : 0
  name                = "${local.name}-nic-f5"
  location            = azurerm_resource_group.sb.location
  resource_group_name = azurerm_resource_group.sb.name
  tags                = local.tags

  ip_configuration {
    name                          = "primary"
    subnet_id                     = azurerm_subnet.f5_external.id
    private_ip_address_allocation = "Static"
    private_ip_address            = "10.42.4.10"
    public_ip_address_id          = azurerm_public_ip.f5[0].id
  }
}

resource "azurerm_linux_virtual_machine" "f5" {
  count                           = var.enable_f5 ? 1 : 0
  name                            = "${local.name}-vm-f5"
  location                        = azurerm_resource_group.sb.location
  resource_group_name             = azurerm_resource_group.sb.name
  size                            = var.f5_vm_size
  admin_username                  = local.admin_user
  disable_password_authentication = true
  network_interface_ids           = [azurerm_network_interface.f5[0].id]
  tags                            = merge(local.tags, { role = "f5" })

  admin_ssh_key {
    username   = local.admin_user
    public_key = var.ssh_public_key
  }

  os_disk {
    name                 = "${local.name}-osdisk-f5"
    caching              = "ReadWrite"
    storage_account_type = "Premium_LRS"
  }

  plan {
    publisher = "f5-networks"
    product   = "f5-big-ip-byol"
    name      = "f5-big-all-2slot-byol"
  }

  source_image_reference {
    publisher = "f5-networks"
    offer     = "f5-big-ip-byol"
    sku       = "f5-big-all-2slot-byol"
    version   = "latest"
  }

  depends_on = [azurerm_marketplace_agreement.f5]
}

resource "azurerm_dev_test_global_vm_shutdown_schedule" "f5" {
  count                 = var.enable_f5 && var.shutdown_time != "" ? 1 : 0
  virtual_machine_id    = azurerm_linux_virtual_machine.f5[0].id
  location              = azurerm_resource_group.sb.location
  enabled               = true
  daily_recurrence_time = var.shutdown_time
  timezone              = var.shutdown_timezone

  notification_settings {
    enabled = false
  }
}
