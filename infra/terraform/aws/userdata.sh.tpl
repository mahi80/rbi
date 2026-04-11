#!/bin/bash
# ACP Service Bootstrap — Amazon Linux 2023
set -euo pipefail

# Install Python 3.12
dnf install -y python3.12 python3.12-pip git

# Deploy ACP platform
%{ if deploy_mode == "git" }
git clone ${git_repo_url} /opt/acp-platform || true
%{ else }
# Binary mode: expects packages pre-installed at /opt/acp-platform (via AMI or S3)
echo "[ACP] Binary deploy mode — skipping git clone"
%{ endif }

# Install ACP SDK
%{ if sdk_install_mode == "pip" }
pip3.12 install ${sdk_pip_package} 2>/dev/null || echo "[ACP] SDK pip install failed — may need --find-links for air-gapped"
%{ endif }
%{ if sdk_install_mode == "source" }
if [ -d "/opt/acp-platform/acp-sdk" ]; then
    cd /opt/acp-platform/acp-sdk && pip3.12 install . && cd -
fi
%{ endif }

# Install service dependencies
cd ${working_dir}
pip3.12 install -r requirements.txt 2>/dev/null || pip3.12 install fastapi uvicorn sqlalchemy psycopg2-binary httpx

# Write environment file
cat > /opt/acp-env-${service_name}.sh << 'ENVEOF'
%{ for key, value in env_vars ~}
${key}=${value}
%{ endfor ~}
ENVEOF
chmod 600 /opt/acp-env-${service_name}.sh

# Create systemd service
cat > /etc/systemd/system/${service_name}.service << 'SVCEOF'
[Unit]
Description=ACP ${service_name}
After=network.target

[Service]
Type=simple
WorkingDirectory=${working_dir}
EnvironmentFile=/opt/acp-env-${service_name}.sh
ExecStart=/usr/bin/python3.12 -m uvicorn ${app_module} --host 0.0.0.0 --port ${service_port}
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
SVCEOF

systemctl daemon-reload
systemctl enable ${service_name}
systemctl start ${service_name}
