# ACP on Azure — VNet + PostgreSQL Flexible + Redis + App Gateway + VMs (production-ready)
#
# Deploy:
#   cd infra/terraform/azure
#   terraform init
#   terraform apply -var="db_password=YourSecurePassword" -var="admin_ssh_public_key=$(cat ~/.ssh/id_rsa.pub)"

terraform {
  required_version = ">= 1.5"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 3.0" }
  }
}

provider "azurerm" {
  features {}
}

locals {
  name_prefix = "${var.project_name}-${var.environment}"
  common_tags = {
    Project     = var.project_name
    Environment = var.environment
    ManagedBy   = "terraform"
  }
}

# ── Resource Group ───────────────────────────────────────

resource "azurerm_resource_group" "main" {
  name     = var.resource_group_name
  location = var.location
  tags     = local.common_tags
}

# ── VNet + Subnets ───────────────────────────────────────

resource "azurerm_virtual_network" "main" {
  name                = "${local.name_prefix}-vnet"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  address_space       = var.vnet_address_space
  tags                = local.common_tags
}

resource "azurerm_subnet" "app" {
  name                 = "${local.name_prefix}-app-subnet"
  resource_group_name  = azurerm_resource_group.main.name
  virtual_network_name = azurerm_virtual_network.main.name
  address_prefixes     = ["10.0.1.0/24"]
}

resource "azurerm_subnet" "data" {
  name                 = "${local.name_prefix}-data-subnet"
  resource_group_name  = azurerm_resource_group.main.name
  virtual_network_name = azurerm_virtual_network.main.name
  address_prefixes     = ["10.0.2.0/24"]

  delegation {
    name = "postgresql-delegation"
    service_delegation {
      name    = "Microsoft.DBforPostgreSQL/flexibleServers"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

resource "azurerm_subnet" "appgw" {
  name                 = "${local.name_prefix}-appgw-subnet"
  resource_group_name  = azurerm_resource_group.main.name
  virtual_network_name = azurerm_virtual_network.main.name
  address_prefixes     = ["10.0.3.0/24"]
}

# ── Network Security Groups ─────────────────────────────

resource "azurerm_network_security_group" "app" {
  name                = "${local.name_prefix}-app-nsg"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.common_tags

  security_rule {
    name                       = "Allow-Dashboard"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "3000"
    source_address_prefix      = "*"
    destination_address_prefix = "*"
  }

  security_rule {
    name                       = "Allow-Gateway"
    priority                   = 110
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "8080"
    source_address_prefix      = "*"
    destination_address_prefix = "*"
  }

  security_rule {
    name                       = "Allow-License-Server"
    priority                   = 120
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "4000"
    source_address_prefix      = "*"
    destination_address_prefix = "*"
  }

  security_rule {
    name                       = "Allow-License-Admin"
    priority                   = 130
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "4001"
    source_address_prefix      = "*"
    destination_address_prefix = "*"
  }

  security_rule {
    name                       = "Allow-SSH"
    priority                   = 200
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "22"
    source_address_prefixes    = var.ssh_allowed_cidrs
    destination_address_prefix = "*"
  }
}

resource "azurerm_network_security_group" "data" {
  name                = "${local.name_prefix}-data-nsg"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.common_tags

  security_rule {
    name                       = "Allow-PostgreSQL-from-App"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "5432"
    source_address_prefix      = "10.0.1.0/24"
    destination_address_prefix = "*"
  }

  security_rule {
    name                       = "Allow-Redis-from-App"
    priority                   = 110
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "6380"
    source_address_prefix      = "10.0.1.0/24"
    destination_address_prefix = "*"
  }

  security_rule {
    name                       = "Deny-All-Inbound"
    priority                   = 4096
    direction                  = "Inbound"
    access                     = "Deny"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = "*"
    destination_address_prefix = "*"
  }
}

resource "azurerm_subnet_network_security_group_association" "app" {
  subnet_id                 = azurerm_subnet.app.id
  network_security_group_id = azurerm_network_security_group.app.id
}

resource "azurerm_subnet_network_security_group_association" "data" {
  subnet_id                 = azurerm_subnet.data.id
  network_security_group_id = azurerm_network_security_group.data.id
}

# ── PostgreSQL Flexible Server ───────────────────────────

resource "azurerm_private_dns_zone" "postgresql" {
  name                = "${local.name_prefix}.postgres.database.azure.com"
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.common_tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "postgresql" {
  name                  = "${local.name_prefix}-pg-dns-link"
  resource_group_name   = azurerm_resource_group.main.name
  private_dns_zone_name = azurerm_private_dns_zone.postgresql.name
  virtual_network_id    = azurerm_virtual_network.main.id
  registration_enabled  = false
  tags                  = local.common_tags
}

resource "azurerm_postgresql_flexible_server" "main" {
  name                   = "${local.name_prefix}-pgflex"
  location               = azurerm_resource_group.main.location
  resource_group_name    = azurerm_resource_group.main.name
  version                = var.db_version
  administrator_login    = var.db_username
  administrator_password = var.db_password
  sku_name               = var.db_sku_name
  storage_mb             = var.db_storage_mb
  delegated_subnet_id    = azurerm_subnet.data.id
  private_dns_zone_id    = azurerm_private_dns_zone.postgresql.id
  zone                   = "1"

  backup_retention_days        = var.environment == "production" ? 35 : 7
  geo_redundant_backup_enabled = var.environment == "production"

  tags = local.common_tags

  depends_on = [azurerm_private_dns_zone_virtual_network_link.postgresql]
}

resource "azurerm_postgresql_flexible_server_database" "dashboard" {
  name      = var.db_name_dashboard
  server_id = azurerm_postgresql_flexible_server.main.id
  charset   = "UTF8"
  collation = "en_US.utf8"
}

resource "azurerm_postgresql_flexible_server_database" "licenses" {
  name      = var.db_name_licenses
  server_id = azurerm_postgresql_flexible_server.main.id
  charset   = "UTF8"
  collation = "en_US.utf8"
}

# ── Azure Cache for Redis ────────────────────────────────

resource "azurerm_redis_cache" "main" {
  name                = "${local.name_prefix}-redis"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  capacity            = var.redis_capacity
  family              = var.redis_sku == "Premium" ? "P" : "C"
  sku_name            = var.redis_sku
  enable_non_ssl_port = false
  minimum_tls_version = "1.2"

  redis_configuration {}

  tags = local.common_tags
}

# ── Storage Account (Audit Logs) ─────────────────────────

resource "azurerm_storage_account" "audit" {
  name                     = replace("${var.project_name}${var.environment}audit", "-", "")
  location                 = azurerm_resource_group.main.location
  resource_group_name      = azurerm_resource_group.main.name
  account_tier             = "Standard"
  account_replication_type = var.environment == "production" ? "GRS" : "LRS"
  min_tls_version          = "TLS1_2"

  blob_properties {
    versioning_enabled = true
  }

  tags = local.common_tags
}

resource "azurerm_storage_container" "audit_logs" {
  name                  = "audit-logs"
  storage_account_name  = azurerm_storage_account.audit.name
  container_access_type = "private"
}

# ── Public IPs (dev access — production uses App Gateway) ─

resource "azurerm_public_ip" "dashboard" {
  name                = "${local.name_prefix}-dashboard-pip"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  allocation_method   = "Static"
  sku                 = "Standard"
  tags                = local.common_tags
}

resource "azurerm_public_ip" "license_server" {
  name                = "${local.name_prefix}-license-pip"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  allocation_method   = "Static"
  sku                 = "Standard"
  tags                = local.common_tags
}

resource "azurerm_public_ip" "gateway" {
  name                = "${local.name_prefix}-gateway-pip"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  allocation_method   = "Static"
  sku                 = "Standard"
  tags                = local.common_tags
}

# ── Network Interfaces ───────────────────────────────────

resource "azurerm_network_interface" "dashboard" {
  name                = "${local.name_prefix}-dashboard-nic"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.common_tags

  ip_configuration {
    name                          = "internal"
    subnet_id                     = azurerm_subnet.app.id
    private_ip_address_allocation = "Dynamic"
    public_ip_address_id          = azurerm_public_ip.dashboard.id
  }
}

resource "azurerm_network_interface" "license_server" {
  name                = "${local.name_prefix}-license-nic"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.common_tags

  ip_configuration {
    name                          = "internal"
    subnet_id                     = azurerm_subnet.app.id
    private_ip_address_allocation = "Dynamic"
    public_ip_address_id          = azurerm_public_ip.license_server.id
  }
}

resource "azurerm_network_interface" "gateway" {
  name                = "${local.name_prefix}-gateway-nic"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.common_tags

  ip_configuration {
    name                          = "internal"
    subnet_id                     = azurerm_subnet.app.id
    private_ip_address_allocation = "Dynamic"
    public_ip_address_id          = azurerm_public_ip.gateway.id
  }
}

# ── Linux VM: ACP Dashboard ─────────────────────────────

resource "azurerm_linux_virtual_machine" "dashboard" {
  name                            = "${local.name_prefix}-dashboard-vm"
  location                        = azurerm_resource_group.main.location
  resource_group_name             = azurerm_resource_group.main.name
  size                            = var.vm_size
  admin_username                  = var.admin_username
  disable_password_authentication = true
  network_interface_ids           = [azurerm_network_interface.dashboard.id]

  admin_ssh_key {
    username   = var.admin_username
    public_key = var.admin_ssh_public_key
  }

  os_disk {
    name                 = "${local.name_prefix}-dashboard-osdisk"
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

  custom_data = base64encode(<<-CLOUDINIT
#!/bin/bash
set -euo pipefail

# Install Python 3.12
apt-get update -y
apt-get install -y software-properties-common
add-apt-repository -y ppa:deadsnakes/ppa
apt-get update -y
apt-get install -y python3.12 python3.12-venv python3.12-dev git

# Deploy ACP platform
mkdir -p /opt/acp
%{ if var.deploy_mode == "git" }
git clone ${var.git_repo_url} /opt/acp || true
%{ endif }

# Install ACP SDK
%{ if var.sdk_install_mode == "pip" }
pip3.12 install ${var.sdk_pip_package} 2>/dev/null || echo "[ACP] SDK pip install skipped"
%{ endif }
%{ if var.sdk_install_mode == "source" }
if [ -d "/opt/acp/acp-sdk" ]; then
    cd /opt/acp/acp-sdk && pip3.12 install . && cd -
fi
%{ endif }

# Set up Dashboard
cd /opt/acp/acp-dashboard
python3.12 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt 2>/dev/null || .venv/bin/pip install flask gunicorn psycopg2-binary

# Write environment file
cat > /opt/acp/acp-dashboard/.env <<EOF
ACP_DATABASE_URL=postgresql://${var.db_username}:${var.db_password}@${azurerm_postgresql_flexible_server.main.fqdn}/${var.db_name_dashboard}
ACP_DASHBOARD_PORT=3000
ACP_DASHBOARD_SECRET_KEY=${var.dashboard_secret_key}
ACP_LICENSE_SERVER=http://${azurerm_network_interface.license_server.private_ip_address}:4000
GOOGLE_CLIENT_ID=${var.google_client_id}
GOOGLE_CLIENT_SECRET=${var.google_client_secret}
EOF

# Create systemd service
cat > /etc/systemd/system/acp-dashboard.service <<EOF
[Unit]
Description=ACP Dashboard
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/opt/acp/acp-dashboard
EnvironmentFile=/opt/acp/acp-dashboard/.env
ExecStart=/opt/acp/acp-dashboard/.venv/bin/gunicorn app:app --bind 0.0.0.0:3000 --workers 4
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable acp-dashboard
systemctl start acp-dashboard
CLOUDINIT
  )

  tags = merge(local.common_tags, { Name = "${local.name_prefix}-dashboard" })

  depends_on = [
    azurerm_postgresql_flexible_server.main,
    azurerm_postgresql_flexible_server_database.dashboard,
  ]
}

# ── Linux VM: ACP License Server ────────────────────────

resource "azurerm_linux_virtual_machine" "license_server" {
  name                            = "${local.name_prefix}-license-vm"
  location                        = azurerm_resource_group.main.location
  resource_group_name             = azurerm_resource_group.main.name
  size                            = var.vm_size
  admin_username                  = var.admin_username
  disable_password_authentication = true
  network_interface_ids           = [azurerm_network_interface.license_server.id]

  admin_ssh_key {
    username   = var.admin_username
    public_key = var.admin_ssh_public_key
  }

  os_disk {
    name                 = "${local.name_prefix}-license-osdisk"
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

  custom_data = base64encode(<<-CLOUDINIT
#!/bin/bash
set -euo pipefail

# Install Python 3.12
apt-get update -y
apt-get install -y software-properties-common
add-apt-repository -y ppa:deadsnakes/ppa
apt-get update -y
apt-get install -y python3.12 python3.12-venv python3.12-dev git

# Deploy ACP platform
mkdir -p /opt/acp
%{ if var.deploy_mode == "git" }
git clone ${var.git_repo_url} /opt/acp || true
%{ endif }

# Install ACP SDK
%{ if var.sdk_install_mode == "pip" }
pip3.12 install ${var.sdk_pip_package} 2>/dev/null || echo "[ACP] SDK pip install skipped"
%{ endif }
%{ if var.sdk_install_mode == "source" }
if [ -d "/opt/acp/acp-sdk" ]; then
    cd /opt/acp/acp-sdk && pip3.12 install . && cd -
fi
%{ endif }

# Set up License Server
cd /opt/acp/acp-license-server
python3.12 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt 2>/dev/null || .venv/bin/pip install flask gunicorn psycopg2-binary

# Write environment file
cat > /opt/acp/acp-license-server/.env <<EOF
ACP_LICENSE_DB_URL=postgresql://${var.db_username}:${var.db_password}@${azurerm_postgresql_flexible_server.main.fqdn}/${var.db_name_licenses}
ACP_LICENSE_SECRET=${var.acp_license_secret}
ACP_ADMIN_KEY=${var.acp_admin_key}
ACP_LICENSE_PORT=4000
ADMIN_DASHBOARD_PORT=4001
EOF

# Create systemd service
cat > /etc/systemd/system/acp-license.service <<EOF
[Unit]
Description=ACP License Server
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/opt/acp/acp-license-server
EnvironmentFile=/opt/acp/acp-license-server/.env
ExecStart=/opt/acp/acp-license-server/.venv/bin/gunicorn app:app --bind 0.0.0.0:4000 --workers 4
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable acp-license
systemctl start acp-license
CLOUDINIT
  )

  tags = merge(local.common_tags, { Name = "${local.name_prefix}-license-server" })

  depends_on = [
    azurerm_postgresql_flexible_server.main,
    azurerm_postgresql_flexible_server_database.licenses,
  ]
}

# ── Linux VM: ACP Gateway ───────────────────────────────

resource "azurerm_linux_virtual_machine" "gateway" {
  name                            = "${local.name_prefix}-gateway-vm"
  location                        = azurerm_resource_group.main.location
  resource_group_name             = azurerm_resource_group.main.name
  size                            = var.vm_size
  admin_username                  = var.admin_username
  disable_password_authentication = true
  network_interface_ids           = [azurerm_network_interface.gateway.id]

  admin_ssh_key {
    username   = var.admin_username
    public_key = var.admin_ssh_public_key
  }

  os_disk {
    name                 = "${local.name_prefix}-gateway-osdisk"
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

  custom_data = base64encode(<<-CLOUDINIT
#!/bin/bash
set -euo pipefail

# Install Python 3.12
apt-get update -y
apt-get install -y software-properties-common
add-apt-repository -y ppa:deadsnakes/ppa
apt-get update -y
apt-get install -y python3.12 python3.12-venv python3.12-dev git

# Deploy ACP platform
mkdir -p /opt/acp
%{ if var.deploy_mode == "git" }
git clone ${var.git_repo_url} /opt/acp || true
%{ endif }

# Install ACP SDK
%{ if var.sdk_install_mode == "pip" }
pip3.12 install ${var.sdk_pip_package} 2>/dev/null || echo "[ACP] SDK pip install skipped"
%{ endif }
%{ if var.sdk_install_mode == "source" }
if [ -d "/opt/acp/acp-sdk" ]; then
    cd /opt/acp/acp-sdk && pip3.12 install . && cd -
fi
%{ endif }

# Set up Gateway
cd /opt/acp/acp-gateway
python3.12 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt 2>/dev/null || .venv/bin/pip install flask gunicorn psycopg2-binary redis

# Write environment file
cat > /opt/acp/acp-gateway/.env <<EOF
ACP_DATABASE_URL=postgresql://${var.db_username}:${var.db_password}@${azurerm_postgresql_flexible_server.main.fqdn}/${var.db_name_dashboard}
ACP_REDIS_URL=rediss://:${azurerm_redis_cache.main.primary_access_key}@${azurerm_redis_cache.main.hostname}:${azurerm_redis_cache.main.ssl_port}
ACP_GATEWAY_PORT=8080
EOF

# Create systemd service
cat > /etc/systemd/system/acp-gateway.service <<EOF
[Unit]
Description=ACP Gateway
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/opt/acp/acp-gateway
EnvironmentFile=/opt/acp/acp-gateway/.env
ExecStart=/opt/acp/acp-gateway/.venv/bin/gunicorn app.main:create_app --bind 0.0.0.0:8080 --workers 4
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable acp-gateway
systemctl start acp-gateway
CLOUDINIT
  )

  tags = merge(local.common_tags, { Name = "${local.name_prefix}-gateway" })

  depends_on = [
    azurerm_postgresql_flexible_server.main,
    azurerm_redis_cache.main,
  ]
}

# ── Application Gateway ──────────────────────────────────

resource "azurerm_public_ip" "appgw" {
  name                = "${local.name_prefix}-appgw-pip"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  allocation_method   = "Static"
  sku                 = "Standard"
  tags                = local.common_tags
}

resource "azurerm_application_gateway" "main" {
  name                = "${local.name_prefix}-appgw"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.common_tags

  sku {
    name     = "Standard_v2"
    tier     = "Standard_v2"
    capacity = 1
  }

  gateway_ip_configuration {
    name      = "appgw-ip-config"
    subnet_id = azurerm_subnet.appgw.id
  }

  frontend_ip_configuration {
    name                 = "appgw-frontend-ip"
    public_ip_address_id = azurerm_public_ip.appgw.id
  }

  frontend_port {
    name = "http-port"
    port = 80
  }

  frontend_port {
    name = "https-port"
    port = 443
  }

  # ── Backend Pools ──────────────────────────────────────

  backend_address_pool {
    name         = "dashboard-pool"
    ip_addresses = [azurerm_network_interface.dashboard.private_ip_address]
  }

  backend_address_pool {
    name         = "license-pool"
    ip_addresses = [azurerm_network_interface.license_server.private_ip_address]
  }

  backend_address_pool {
    name         = "gateway-pool"
    ip_addresses = [azurerm_network_interface.gateway.private_ip_address]
  }

  # ── Backend HTTP Settings ──────────────────────────────

  backend_http_settings {
    name                  = "dashboard-http-settings"
    cookie_based_affinity = "Disabled"
    port                  = 3000
    protocol              = "Http"
    request_timeout       = 30

    probe_name = "dashboard-health"
  }

  backend_http_settings {
    name                  = "license-http-settings"
    cookie_based_affinity = "Disabled"
    port                  = 4000
    protocol              = "Http"
    request_timeout       = 30

    probe_name = "license-health"
  }

  backend_http_settings {
    name                  = "gateway-http-settings"
    cookie_based_affinity = "Disabled"
    port                  = 8080
    protocol              = "Http"
    request_timeout       = 30

    probe_name = "gateway-health"
  }

  # ── Health Probes ──────────────────────────────────────

  probe {
    name                                      = "dashboard-health"
    pick_host_name_from_backend_http_settings = true
    path                                      = "/health"
    protocol                                  = "Http"
    interval                                  = 30
    timeout                                   = 10
    unhealthy_threshold                       = 3
  }

  probe {
    name                                      = "license-health"
    pick_host_name_from_backend_http_settings = true
    path                                      = "/health"
    protocol                                  = "Http"
    interval                                  = 30
    timeout                                   = 10
    unhealthy_threshold                       = 3
  }

  probe {
    name                                      = "gateway-health"
    pick_host_name_from_backend_http_settings = true
    path                                      = "/health"
    protocol                                  = "Http"
    interval                                  = 30
    timeout                                   = 10
    unhealthy_threshold                       = 3
  }

  # ── HTTP Listener (default) ────────────────────────────

  http_listener {
    name                           = "http-listener"
    frontend_ip_configuration_name = "appgw-frontend-ip"
    frontend_port_name             = "http-port"
    protocol                       = "Http"
  }

  # ── URL Path Map (routing rules) ──────────────────────

  url_path_map {
    name                               = "url-path-map"
    default_backend_address_pool_name  = "dashboard-pool"
    default_backend_http_settings_name = "dashboard-http-settings"

    path_rule {
      name                       = "gateway-route"
      paths                      = ["/api/*", "/gateway/*", "/mcp/*"]
      backend_address_pool_name  = "gateway-pool"
      backend_http_settings_name = "gateway-http-settings"
    }

    path_rule {
      name                       = "license-route"
      paths                      = ["/license/*", "/licenses/*"]
      backend_address_pool_name  = "license-pool"
      backend_http_settings_name = "license-http-settings"
    }
  }

  request_routing_rule {
    name               = "main-routing-rule"
    priority           = 100
    rule_type          = "PathBasedRouting"
    http_listener_name = "http-listener"
    url_path_map_name  = "url-path-map"
  }

  depends_on = [
    azurerm_linux_virtual_machine.dashboard,
    azurerm_linux_virtual_machine.license_server,
    azurerm_linux_virtual_machine.gateway,
  ]
}

# ── DNS Zone (optional) ──────────────────────────────────

resource "azurerm_dns_zone" "main" {
  count               = var.create_dns_zone && var.domain_name != "" ? 1 : 0
  name                = var.domain_name
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.common_tags
}
