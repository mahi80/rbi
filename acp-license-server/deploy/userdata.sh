#!/bin/bash
# ACP License Server — EC2 User Data Script
# Installs Python, clones repo, starts license server on port 4000

set -e

# Install Python 3.12 + pip + git
yum update -y
yum install -y python3.12 python3.12-pip git

# Clone ACP repo
cd /opt
git clone https://github.com/mahi80/ACP_governance_framework-.git acp-platform
cd acp-platform/acp-license-server

# Install dependencies
python3.12 -m pip install fastapi uvicorn cryptography pydantic

# Set environment variables
cat > /opt/acp-env.sh << 'ENVEOF'
export ACP_LICENSE_SECRET="acp-enterprise-secret-$(cat /proc/sys/kernel/random/uuid)"
export ACP_ADMIN_KEY="acp-admin-$(cat /proc/sys/kernel/random/uuid | head -c 16)"
export ACP_LICENSE_PORT=4000
ENVEOF
source /opt/acp-env.sh

# Create systemd service
cat > /etc/systemd/system/acp-license.service << 'SVCEOF'
[Unit]
Description=ACP License Server
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/opt/acp-platform/acp-license-server
EnvironmentFile=/opt/acp-env.sh
ExecStart=/usr/bin/python3.12 app.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
SVCEOF

# Start service
systemctl daemon-reload
systemctl enable acp-license
systemctl start acp-license

# Log the admin key for first-time setup
echo "============================================" >> /var/log/acp-setup.log
echo "ACP License Server Deployed" >> /var/log/acp-setup.log
echo "Port: 4000" >> /var/log/acp-setup.log
echo "Admin Key: $(grep ACP_ADMIN_KEY /opt/acp-env.sh)" >> /var/log/acp-setup.log
echo "============================================" >> /var/log/acp-setup.log
