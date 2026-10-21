################################################################################
# AEGIS sandbox — Azure (roadmap 1.6)
#
# A self-contained twin of "one slice of a bank's stack" so every claim in the
# CISO assessment can be exercised without a bank:
#
#   Sentinel (hub)  ← Front Door WAF logs, Defender for Servers alerts,
#                     vendor CEF (Zscaler / CrowdStrike / Imperva / F5) via AMA,
#                     Sophos via the content-hub connector
#   Logic Apps      ← the "hands": one HTTP-trigger playbook per action type
#                     (AEGIS_SOAR_VENDOR=sentinel), undo playbooks included
#   SOC VM          ← ACP dashboard (built from this repo) + the AEGIS agent
#   Target VM       ← OWASP Juice Shop behind Front Door + WAF
#   Runner VM       ← nuclei / ZAP / Atomic Red Team scenario runner
#   F5 BIG-IP VE    ← optional, BYOL trial key (F5WafConnector live smoke)
#
# Proof plan (scenario ↔ assessment strength): docs/plans/aegis-sandbox-proof-plan.md
# Runbook: README.md in this directory.
################################################################################

locals {
  name = var.prefix
  tags = var.tags
}

resource "random_string" "suffix" {
  length  = 6
  upper   = false
  special = false
}

resource "azurerm_resource_group" "sb" {
  name     = var.resource_group
  location = var.location
  tags     = local.tags
}

# ── Network ───────────────────────────────────────────────────────────────────

resource "azurerm_virtual_network" "sb" {
  name                = "${local.name}-vnet"
  location            = azurerm_resource_group.sb.location
  resource_group_name = azurerm_resource_group.sb.name
  address_space       = ["10.42.0.0/16"]
  tags                = local.tags
}

resource "azurerm_subnet" "soc" {
  name                 = "soc"
  resource_group_name  = azurerm_resource_group.sb.name
  virtual_network_name = azurerm_virtual_network.sb.name
  address_prefixes     = ["10.42.1.0/24"]
}

resource "azurerm_subnet" "target" {
  name                 = "target"
  resource_group_name  = azurerm_resource_group.sb.name
  virtual_network_name = azurerm_virtual_network.sb.name
  address_prefixes     = ["10.42.2.0/24"]
}

resource "azurerm_subnet" "runner" {
  name                 = "runner"
  resource_group_name  = azurerm_resource_group.sb.name
  virtual_network_name = azurerm_virtual_network.sb.name
  address_prefixes     = ["10.42.3.0/24"]
}

resource "azurerm_subnet" "f5_external" {
  name                 = "f5-external"
  resource_group_name  = azurerm_resource_group.sb.name
  virtual_network_name = azurerm_virtual_network.sb.name
  address_prefixes     = ["10.42.4.0/24"]
}

# SOC VM: SSH + dashboard from the admin range; syslog/CEF from inside the VNet.
resource "azurerm_network_security_group" "soc" {
  name                = "${local.name}-nsg-soc"
  location            = azurerm_resource_group.sb.location
  resource_group_name = azurerm_resource_group.sb.name
  tags                = local.tags

  security_rule {
    name                       = "ssh-admin"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "22"
    source_address_prefix      = var.admin_cidr
    destination_address_prefix = "*"
  }
  security_rule {
    name                       = "dashboard-admin"
    priority                   = 110
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "3000"
    source_address_prefix      = var.admin_cidr
    destination_address_prefix = "*"
  }
  security_rule {
    name                       = "syslog-vnet"
    priority                   = 120
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "514"
    source_address_prefix      = "VirtualNetwork"
    destination_address_prefix = "*"
  }
}

# Target VM: SSH from admin; app port from Front Door's backend range and the runner subnet only.
resource "azurerm_network_security_group" "target" {
  name                = "${local.name}-nsg-target"
  location            = azurerm_resource_group.sb.location
  resource_group_name = azurerm_resource_group.sb.name
  tags                = local.tags

  security_rule {
    name                       = "ssh-admin"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "22"
    source_address_prefix      = var.admin_cidr
    destination_address_prefix = "*"
  }
  security_rule {
    name                       = "app-frontdoor"
    priority                   = 110
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "3000"
    source_address_prefix      = "AzureFrontDoor.Backend"
    destination_address_prefix = "*"
  }
  security_rule {
    name                       = "app-vnet"
    priority                   = 120
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "3000"
    source_address_prefix      = "VirtualNetwork"
    destination_address_prefix = "*"
  }
}

resource "azurerm_network_security_group" "runner" {
  name                = "${local.name}-nsg-runner"
  location            = azurerm_resource_group.sb.location
  resource_group_name = azurerm_resource_group.sb.name
  tags                = local.tags

  security_rule {
    name                       = "ssh-admin"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "22"
    source_address_prefix      = var.admin_cidr
    destination_address_prefix = "*"
  }
}

resource "azurerm_subnet_network_security_group_association" "soc" {
  subnet_id                 = azurerm_subnet.soc.id
  network_security_group_id = azurerm_network_security_group.soc.id
}

resource "azurerm_subnet_network_security_group_association" "target" {
  subnet_id                 = azurerm_subnet.target.id
  network_security_group_id = azurerm_network_security_group.target.id
}

resource "azurerm_subnet_network_security_group_association" "runner" {
  subnet_id                 = azurerm_subnet.runner.id
  network_security_group_id = azurerm_network_security_group.runner.id
}

# ── Log Analytics + Microsoft Sentinel (the alert hub) ────────────────────────

resource "azurerm_log_analytics_workspace" "sb" {
  name                = "${local.name}-law"
  location            = azurerm_resource_group.sb.location
  resource_group_name = azurerm_resource_group.sb.name
  sku                 = "PerGB2018"
  retention_in_days   = var.law_retention_days
  tags                = local.tags
}

# Sentinel is free for the first 31 days on a new workspace (up to 10 GB/day).
resource "azurerm_sentinel_log_analytics_workspace_onboarding" "sb" {
  workspace_id                 = azurerm_log_analytics_workspace.sb.id
  customer_managed_key_enabled = false
}

# Defender for Cloud → Sentinel (Defender for Servers alerts land in SecurityAlert).
resource "azurerm_security_center_subscription_pricing" "servers" {
  count         = var.enable_defender_for_servers ? 1 : 0
  tier          = "Standard"
  resource_type = "VirtualMachines"
  subplan       = "P2"
}

resource "azurerm_sentinel_data_connector_azure_security_center" "sb" {
  count                      = var.enable_defender_for_servers ? 1 : 0
  name                       = "${local.name}-defender"
  log_analytics_workspace_id = azurerm_sentinel_log_analytics_workspace_onboarding.sb.workspace_id
  subscription_id            = var.subscription_id
  depends_on                 = [azurerm_security_center_subscription_pricing.servers]
}

# ── Service principal the AEGIS SentinelConsumer reads with (Log Analytics Reader only) ──

resource "azuread_application" "sentinel_reader" {
  display_name = "${local.name}-sentinel-reader"
}

resource "azuread_service_principal" "sentinel_reader" {
  application_id = azuread_application.sentinel_reader.application_id
}

resource "azuread_application_password" "sentinel_reader" {
  application_object_id = azuread_application.sentinel_reader.object_id
  display_name          = "aegis-sandbox"
  end_date_relative     = "2160h" # 90 days — the sandbox is a 6-week exercise
}

resource "azurerm_role_assignment" "sentinel_reader" {
  scope                = azurerm_log_analytics_workspace.sb.id
  role_definition_name = "Log Analytics Reader"
  principal_id         = azuread_service_principal.sentinel_reader.object_id
}

# ── CEF / syslog landing zone: vendor appliances (Zscaler NSS, Imperva, F5, CrowdStrike SIEM
#    connector) forward to the SOC VM on 514; the Azure Monitor Agent ships it to CommonSecurityLog.

resource "azurerm_monitor_data_collection_rule" "cef" {
  name                = "${local.name}-dcr-cef"
  location            = azurerm_resource_group.sb.location
  resource_group_name = azurerm_resource_group.sb.name
  kind                = "Linux"
  tags                = local.tags

  destinations {
    log_analytics {
      workspace_resource_id = azurerm_log_analytics_workspace.sb.id
      name                  = "law"
    }
  }

  data_flow {
    streams      = ["Microsoft-CommonSecurityLog"]
    destinations = ["law"]
  }

  data_sources {
    syslog {
      name           = "cef"
      facility_names = ["local4"]
      log_levels     = ["*"]
      streams        = ["Microsoft-CommonSecurityLog"]
    }
  }
}

# ── Bank-side bucket analogue: dataset exports + receipts live here, never on a laptop ──

resource "azurerm_storage_account" "datasets" {
  name                            = "aegissb${random_string.suffix.result}"
  resource_group_name             = azurerm_resource_group.sb.name
  location                        = azurerm_resource_group.sb.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false
  tags                            = local.tags
}

resource "azurerm_storage_container" "datasets" {
  name                  = "aegis-datasets"
  storage_account_name  = azurerm_storage_account.datasets.name
  container_access_type = "private"
}

resource "azurerm_storage_container" "receipts" {
  name                  = "aegis-receipts"
  storage_account_name  = azurerm_storage_account.datasets.name
  container_access_type = "private"
}
