# AWS License Server DR — us-west-2 Warm Replica

> ⚠️ **DEPRECATED — ARCHIVED FOR REFERENCE ONLY**
>
> The ACP license server is now **monolithic with the dashboard**: the
> `acp-license-server/` code runs inside the `acp-google` container on
> port 4000, alongside the dashboard on port 8080. `license.acpgovernance.com`
> is Cloudflare-LB-routed to the SAME Azure VMs as the dashboard (just
> a different upstream port via nginx). DR for the license server is
> included in the Azure DR covered by `azure-dr.tf`; no separate AWS
> replica is needed.
>
> This file is retained as reference in case the architecture is later
> split back out into a dedicated AWS license server. The AWS EC2 at
> `34.233.166.175` (us-east-1) currently runs a legacy instance but is
> not in the active DR path.
>
> See `README.md` and `cloudflare-lb.md` for the current DR topology.
>
> ---

**Primary (historical)**: AWS EC2 t3.micro, `us-east-1`, public IP `34.233.166.175`
**DR (historical plan)**: AWS EC2 t3.micro, `us-west-2`, running warm replica
**DNS**: `license.acpgovernance.com` now fronted by Cloudflare LB pointing at Azure VMs (see `cloudflare-lb.md`)

## Why license server needs its own DR

The RSA-4096 private key on this EC2 **signs** every agent's license
payload. Every ACP-governed agent in the world validates against this
server. If it dies, agents stop validating. Rebuild from scratch takes
~1 hour (git clone `acp-license-server/`, generate keys, re-sign
existing licenses). A warm replica with the **same key** cuts that to
~30 seconds (Cloudflare LB health-check failover).

## One-time provisioning (~15 min)

Run these on your local machine with an IAM principal that can create
EC2 instances in `us-west-2`:

### 1. Launch the replica instance

```bash
# Choose an Amazon Linux 2023 AMI in us-west-2 (check current ID):
AMI=$(aws ec2 describe-images --region us-west-2 \
  --owners amazon \
  --filters "Name=name,Values=al2023-ami-2023.*-x86_64" \
            "Name=state,Values=available" \
  --query "sort_by(Images, &CreationDate)[-1].ImageId" --output text)

aws ec2 run-instances \
  --region us-west-2 \
  --image-id "$AMI" \
  --instance-type t3.micro \
  --key-name <your-us-west-2-keypair> \
  --security-group-ids <sg-allow-443-22> \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=acp-license-dr},{Key=role,Value=license-server-dr}]' \
  --user-data file://cloud-init-license-dr.sh
```

(Create a security group in us-west-2 first that allows 443 from anywhere
and 22 from your home IP.)

### 2. Copy the RSA-4096 private key from primary → DR

**IMPORTANT**: This is the single most sensitive operation in the DR
runbook. The key never touches your laptop in plaintext — use SCP
direct from primary to DR.

On primary (us-east-1) EC2:

```bash
# SSH into primary license server first:
ssh -i <primary-keypair> ec2-user@34.233.166.175

# From there, SCP direct to DR:
sudo scp -i /tmp/us-west-2-key.pem \
  /opt/acp-license-server/keys/private.pem \
  /opt/acp-license-server/keys/public.pem \
  ec2-user@<DR-public-ip>:/tmp/

# Then on DR, move into place:
ssh -i /tmp/us-west-2-key.pem ec2-user@<DR-public-ip> <<'EOF'
sudo mkdir -p /opt/acp-license-server/keys
sudo mv /tmp/private.pem /tmp/public.pem /opt/acp-license-server/keys/
sudo chown root:root /opt/acp-license-server/keys/*.pem
sudo chmod 600 /opt/acp-license-server/keys/private.pem
sudo chmod 644 /opt/acp-license-server/keys/public.pem
EOF

# Finally, DELETE the us-west-2 key from the primary after SCP:
sudo rm /tmp/us-west-2-key.pem
```

### 3. Install license server on DR

On the DR instance (via SSH):

```bash
sudo yum install -y git python3 python3-pip
sudo pip3 install -r /opt/acp-license-server/requirements.txt

# Pull the license server code (mahi80/rbi has acp-license-server/).
sudo -u ec2-user git clone https://github.com/mahi80/rbi.git /home/ec2-user/rbi
sudo cp -r /home/ec2-user/rbi/acp-license-server/* /opt/acp-license-server/

# Create systemd unit.
sudo tee /etc/systemd/system/acp-license.service > /dev/null <<'EOF'
[Unit]
Description=ACP License Server
After=network.target
[Service]
Type=simple
User=acp
WorkingDirectory=/opt/acp-license-server
ExecStart=/usr/bin/python3 -m uvicorn app:app --host 0.0.0.0 --port 443 --ssl-keyfile /opt/acp-license-server/keys/private.pem --ssl-certfile /etc/letsencrypt/live/license.acpgovernance.com/fullchain.pem
Restart=always
[Install]
WantedBy=multi-user.target
EOF

sudo useradd -r -s /bin/false acp || true
sudo chown -R acp:acp /opt/acp-license-server
sudo systemctl daemon-reload
sudo systemctl enable acp-license.service
sudo systemctl start acp-license.service
```

### 4. TLS cert for `license.acpgovernance.com`

Easiest: use **Cloudflare Origin Certificates** (free, 15-year validity)
issued in the Cloudflare dashboard → SSL/TLS → Origin Server. Download
the cert + key, install at `/etc/letsencrypt/live/license.acpgovernance.com/`.

Alternative: use certbot with DNS-01 challenge via Cloudflare API (free
90-day certs, auto-renew). Doesn't require briefly flipping DNS to DR.

### 5. Register DR as origin in Cloudflare LB

See `cloudflare-lb.md` — add the DR EC2's public IP as a secondary origin
for the `license.acpgovernance.com` load balancer pool. Health check
endpoint: `GET /health` on port 443.

## Ongoing maintenance

- **Key rotation**: if you rotate the RSA-4096 key on primary, SCP the
  new one to DR on the same day. Keys out-of-sync = half the agents fail
  validation randomly depending on which origin serves.
- **Cert renewal**: Cloudflare Origin Certificates are 15-year; set a
  calendar reminder. Let's Encrypt certs auto-renew.
- **Cost**: t3.micro is ~$7/mo on-demand, ~$4/mo reserved 1-year. Covers
  free-tier data egress for license validations (tiny payloads).

## Cost of NOT doing DR

If license server goes down:
- Every agent loses validation
- All `govern()` calls fail
- All heartbeats to dashboard fail
- Customers' production pipelines halt

Revenue/reputational cost of a 1-hour outage during business hours is
far higher than the $7/mo DR cost. Worth it.
