# AWS Installation Guide

> Deploy ACP Governance Platform on AWS in ~60 min.
> Uses: EC2 + RDS PostgreSQL + ElastiCache Redis + ALB + ACM.

---

## Architecture

```
          Internet
             │
       ┌─────▼─────┐
       │   Route53 │
       └─────┬─────┘
             │
       ┌─────▼─────┐
       │    ALB    │ ← ACM SSL cert
       └─────┬─────┘
             │  VPC (10.0.0.0/16)
    ┌────────┼────────┐
    │        │        │
┌───▼───┐┌──▼───┐┌───▼───┐
│  AZ1  ││ AZ2  ││ AZ3   │  (3 AZ minimum for RDS Multi-AZ)
└───┬───┘└──┬───┘└───┬───┘
    │       │        │
┌───▼───────┴────────▼───┐
│ EC2 (ACP Dashboard)    │  Private subnet, SG: sg-acp-app
│ Docker: acpgovernance/acp:latest
└───┬────────────┬───────┘
    │            │
┌───▼────┐  ┌────▼──────┐
│  RDS   │  │ElastiCache│
│Postgres│  │  Redis 7  │
│   16   │  │           │
└────────┘  └───────────┘
```

---

## Prerequisites

| Tool | Install | Verify |
|---|---|---|
| AWS CLI v2 | https://aws.amazon.com/cli/ | `aws --version` |
| Docker | https://docs.docker.com/get-docker/ | `docker --version` |
| Terraform (optional) | https://terraform.io | `terraform version` |

**Permissions needed on your AWS account:**
- EC2, RDS, ElastiCache, ALB, ACM, Route 53, IAM, Secrets Manager, VPC, CloudWatch

**Estimated monthly cost (small prod):** ~$225
- EC2 t3.medium: ~$30
- RDS db.t4g.small Multi-AZ: ~$55
- ElastiCache cache.t4g.small: ~$25
- ALB: ~$20
- Data transfer + storage: ~$95

---

## Step 1 — IAM role for EC2

Create IAM role `acp-dashboard-role` that the EC2 instance will assume.

```bash
# Trust policy — allow EC2 to assume this role
cat > trust-policy.json <<EOF
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"Service": "ec2.amazonaws.com"},
    "Action": "sts:AssumeRole"
  }]
}
EOF

aws iam create-role \
  --role-name acp-dashboard-role \
  --assume-role-policy-document file://trust-policy.json
```

Attach managed policies:

```bash
# Pull from ECR (if using private registry)
aws iam attach-role-policy --role-name acp-dashboard-role \
  --policy-arn arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly

# CloudWatch logs
aws iam attach-role-policy --role-name acp-dashboard-role \
  --policy-arn arn:aws:iam::aws:policy/CloudWatchAgentServerPolicy

# Secrets Manager (read license keys, DB passwords)
cat > secrets-policy.json <<EOF
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": ["secretsmanager:GetSecretValue"],
    "Resource": "arn:aws:secretsmanager:*:*:secret:acp/*"
  }]
}
EOF

aws iam put-role-policy \
  --role-name acp-dashboard-role \
  --policy-name acp-secrets-access \
  --policy-document file://secrets-policy.json
```

Create instance profile (EC2 needs this to use the role):

```bash
aws iam create-instance-profile --instance-profile-name acp-dashboard-profile
aws iam add-role-to-instance-profile \
  --instance-profile-name acp-dashboard-profile \
  --role-name acp-dashboard-role
```

---

## Step 2 — VPC + security groups

```bash
# VPC
VPC_ID=$(aws ec2 create-vpc --cidr-block 10.0.0.0/16 \
  --tag-specifications 'ResourceType=vpc,Tags=[{Key=Name,Value=acp-vpc}]' \
  --query Vpc.VpcId --output text)
echo "VPC: $VPC_ID"

# Subnets (one per AZ)
REGION=$(aws configure get region)
SUBNET1=$(aws ec2 create-subnet --vpc-id $VPC_ID --cidr-block 10.0.1.0/24 \
  --availability-zone ${REGION}a --query Subnet.SubnetId --output text)
SUBNET2=$(aws ec2 create-subnet --vpc-id $VPC_ID --cidr-block 10.0.2.0/24 \
  --availability-zone ${REGION}b --query Subnet.SubnetId --output text)
SUBNET3=$(aws ec2 create-subnet --vpc-id $VPC_ID --cidr-block 10.0.3.0/24 \
  --availability-zone ${REGION}c --query Subnet.SubnetId --output text)

# Internet gateway + public routing
IGW=$(aws ec2 create-internet-gateway --query InternetGateway.InternetGatewayId --output text)
aws ec2 attach-internet-gateway --internet-gateway-id $IGW --vpc-id $VPC_ID
RTB=$(aws ec2 create-route-table --vpc-id $VPC_ID --query RouteTable.RouteTableId --output text)
aws ec2 create-route --route-table-id $RTB --destination-cidr-block 0.0.0.0/0 --gateway-id $IGW

# Associate subnets to route table
for s in $SUBNET1 $SUBNET2 $SUBNET3; do
  aws ec2 associate-route-table --subnet-id $s --route-table-id $RTB
  aws ec2 modify-subnet-attribute --subnet-id $s --map-public-ip-on-launch
done
```

Security groups:

```bash
# ALB security group (allow 80, 443 from internet)
SG_ALB=$(aws ec2 create-security-group --group-name acp-alb-sg --description "ACP ALB" --vpc-id $VPC_ID --query GroupId --output text)
aws ec2 authorize-security-group-ingress --group-id $SG_ALB --protocol tcp --port 80 --cidr 0.0.0.0/0
aws ec2 authorize-security-group-ingress --group-id $SG_ALB --protocol tcp --port 443 --cidr 0.0.0.0/0

# App security group (allow 3000 from ALB only)
SG_APP=$(aws ec2 create-security-group --group-name acp-app-sg --description "ACP App" --vpc-id $VPC_ID --query GroupId --output text)
aws ec2 authorize-security-group-ingress --group-id $SG_APP --protocol tcp --port 3000 --source-group $SG_ALB

# RDS security group (allow 5432 from app)
SG_DB=$(aws ec2 create-security-group --group-name acp-db-sg --description "ACP DB" --vpc-id $VPC_ID --query GroupId --output text)
aws ec2 authorize-security-group-ingress --group-id $SG_DB --protocol tcp --port 5432 --source-group $SG_APP

# Redis security group (allow 6379 from app)
SG_REDIS=$(aws ec2 create-security-group --group-name acp-redis-sg --description "ACP Redis" --vpc-id $VPC_ID --query GroupId --output text)
aws ec2 authorize-security-group-ingress --group-id $SG_REDIS --protocol tcp --port 6379 --source-group $SG_APP
```

---

## Step 3 — RDS PostgreSQL 16

```bash
# Subnet group (RDS requires subnets in at least 2 AZs)
aws rds create-db-subnet-group \
  --db-subnet-group-name acp-db-subnet \
  --db-subnet-group-description "ACP DB subnet" \
  --subnet-ids $SUBNET1 $SUBNET2 $SUBNET3

# Generate password, store in Secrets Manager
DB_PASSWORD=$(openssl rand -base64 24 | tr -d "=/+")
aws secretsmanager create-secret \
  --name acp/db-password \
  --secret-string "$DB_PASSWORD"

# Create DB instance
aws rds create-db-instance \
  --db-instance-identifier acp-postgres \
  --db-instance-class db.t4g.small \
  --engine postgres --engine-version 16 \
  --master-username acpadmin \
  --master-user-password "$DB_PASSWORD" \
  --db-name acp \
  --allocated-storage 32 \
  --storage-type gp3 \
  --vpc-security-group-ids $SG_DB \
  --db-subnet-group-name acp-db-subnet \
  --backup-retention-period 7 \
  --multi-az \
  --storage-encrypted \
  --deletion-protection
```

Wait ~10 min, then get the endpoint:
```bash
aws rds describe-db-instances --db-instance-identifier acp-postgres \
  --query 'DBInstances[0].Endpoint.Address' --output text
# → acp-postgres.xxxxxxxx.us-east-1.rds.amazonaws.com
```

---

## Step 4 — ElastiCache Redis 7

```bash
# Subnet group
aws elasticache create-cache-subnet-group \
  --cache-subnet-group-name acp-redis-subnet \
  --cache-subnet-group-description "ACP Redis subnet" \
  --subnet-ids $SUBNET1 $SUBNET2

# Generate Redis auth token, store in Secrets Manager
REDIS_PASSWORD=$(openssl rand -hex 32)
aws secretsmanager create-secret \
  --name acp/redis-password \
  --secret-string "$REDIS_PASSWORD"

# Create replication group (for auth token support)
aws elasticache create-replication-group \
  --replication-group-id acp-redis \
  --replication-group-description "ACP Redis" \
  --node-type cache.t4g.small \
  --engine redis --engine-version 7.1 \
  --num-cache-clusters 1 \
  --cache-subnet-group-name acp-redis-subnet \
  --security-group-ids $SG_REDIS \
  --auth-token "$REDIS_PASSWORD" \
  --transit-encryption-enabled \
  --at-rest-encryption-enabled \
  --automatic-failover-enabled false
```

Get endpoint:
```bash
aws elasticache describe-replication-groups \
  --replication-group-id acp-redis \
  --query 'ReplicationGroups[0].NodeGroups[0].PrimaryEndpoint.Address' --output text
# → acp-redis.xxxxxx.ng.0001.use1.cache.amazonaws.com
```

---

## Step 5 — Launch EC2 instance

```bash
# Use latest Ubuntu 22.04 AMI
AMI=$(aws ec2 describe-images --owners 099720109477 \
  --filters "Name=name,Values=ubuntu/images/hvm-ssd/ubuntu-jammy-22.04-amd64-server-*" \
  --query 'Images[?!(contains(Name, `daily`))]|sort_by(@,&CreationDate)|[-1].ImageId' --output text)

# User data — installs Docker and runs the container on first boot
cat > userdata.sh <<'EOF'
#!/bin/bash
set -e
apt-get update && apt-get install -y docker.io awscli jq
systemctl enable --now docker

# Fetch secrets from Secrets Manager
DB_PASSWORD=$(aws secretsmanager get-secret-value --secret-id acp/db-password --query SecretString --output text)
REDIS_PASSWORD=$(aws secretsmanager get-secret-value --secret-id acp/redis-password --query SecretString --output text)
SECRET_KEY=$(openssl rand -hex 32)
API_KEY=$(openssl rand -hex 32)

# Write env file
cat > /etc/acp.env <<ENV
ACP_DATABASE_URL=postgresql://acpadmin:${DB_PASSWORD}@<RDS_ENDPOINT>:5432/acp?sslmode=require
ACP_REDIS_URL=redis://:${REDIS_PASSWORD}@<REDIS_ENDPOINT>:6379/0
ACP_DASHBOARD_SECRET_KEY=${SECRET_KEY}
ACP_API_KEY=${API_KEY}
ACP_MAX_AGENTS=20
ACP_ENABLE_HEARTBEAT_BUFFER=true
ACP_ADMIN_EMAILS=admin@yourcompany.com
ENVIRONMENT=production
ENV

docker run -d --name acp-dashboard \
  --restart unless-stopped \
  -p 3000:3000 \
  --env-file /etc/acp.env \
  acpgovernance/acp:latest
EOF

# Replace <RDS_ENDPOINT> and <REDIS_ENDPOINT> with actual values
RDS_ENDPOINT=$(aws rds describe-db-instances --db-instance-identifier acp-postgres --query 'DBInstances[0].Endpoint.Address' --output text)
REDIS_ENDPOINT=$(aws elasticache describe-replication-groups --replication-group-id acp-redis --query 'ReplicationGroups[0].NodeGroups[0].PrimaryEndpoint.Address' --output text)
sed -i "s|<RDS_ENDPOINT>|$RDS_ENDPOINT|g" userdata.sh
sed -i "s|<REDIS_ENDPOINT>|$REDIS_ENDPOINT|g" userdata.sh

# Launch EC2
aws ec2 run-instances \
  --image-id $AMI \
  --instance-type t3.medium \
  --subnet-id $SUBNET1 \
  --security-group-ids $SG_APP \
  --iam-instance-profile Name=acp-dashboard-profile \
  --user-data file://userdata.sh \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=acp-dashboard}]' \
  --count 1
```

---

## Step 6 — ACM SSL certificate + ALB

```bash
# Request certificate (validate via DNS in Route 53)
CERT_ARN=$(aws acm request-certificate \
  --domain-name dashboard.yourcompany.com \
  --validation-method DNS \
  --query CertificateArn --output text)

# (Add the DNS validation CNAME to your DNS; wait for "ISSUED" status)

# Create ALB
ALB_ARN=$(aws elbv2 create-load-balancer \
  --name acp-alb \
  --subnets $SUBNET1 $SUBNET2 $SUBNET3 \
  --security-groups $SG_ALB \
  --query 'LoadBalancers[0].LoadBalancerArn' --output text)

# Target group
TG_ARN=$(aws elbv2 create-target-group \
  --name acp-tg \
  --protocol HTTP --port 3000 \
  --vpc-id $VPC_ID \
  --target-type instance \
  --health-check-path /health \
  --query 'TargetGroups[0].TargetGroupArn' --output text)

# Register EC2 instance
INSTANCE_ID=$(aws ec2 describe-instances --filters "Name=tag:Name,Values=acp-dashboard" \
  --query 'Reservations[0].Instances[0].InstanceId' --output text)
aws elbv2 register-targets --target-group-arn $TG_ARN --targets Id=$INSTANCE_ID

# HTTPS listener with ACM cert
aws elbv2 create-listener \
  --load-balancer-arn $ALB_ARN \
  --protocol HTTPS --port 443 \
  --certificates CertificateArn=$CERT_ARN \
  --default-actions Type=forward,TargetGroupArn=$TG_ARN

# HTTP → HTTPS redirect
aws elbv2 create-listener \
  --load-balancer-arn $ALB_ARN \
  --protocol HTTP --port 80 \
  --default-actions '[{"Type":"redirect","RedirectConfig":{"Protocol":"HTTPS","Port":"443","StatusCode":"HTTP_301"}}]'
```

Point `dashboard.yourcompany.com` to the ALB DNS via Route 53:
```bash
ALB_DNS=$(aws elbv2 describe-load-balancers --load-balancer-arns $ALB_ARN --query 'LoadBalancers[0].DNSName' --output text)
echo "CNAME dashboard.yourcompany.com → $ALB_DNS"
```

---

## Step 7 — Verify

```bash
curl https://dashboard.yourcompany.com/health
# {"status": "healthy", ...}

curl https://dashboard.yourcompany.com/health/detailed
# Returns full subsystem status
```

Open in browser:
```
https://dashboard.yourcompany.com
```

Sign in with Google OAuth (configure `GOOGLE_CLIENT_ID` in `/etc/acp.env` first if needed).

---

## Step 8 — Activate 20-agent license

See [20-agent-license.md](20-agent-license.md).

Already set to embedded PRO via `ACP_MAX_AGENTS=20` in userdata. Verify:
```bash
curl https://dashboard.yourcompany.com/api/license
# {"valid": true, "tier": "PRO (Embedded)", "max_agents": 20, "controls_enabled": 35, ...}
```

---

## Terraform alternative (one-command deploy)

```bash
cd deploy/terraform/aws
cp terraform.tfvars.example terraform.tfvars
# Edit: region, domain, admin_email, instance types

terraform init
terraform plan
terraform apply
```

The Terraform module in `deploy/terraform/aws/main.tf` provisions steps 2-7 automatically (everything except Docker container deployment).

---

## Troubleshooting

See [troubleshooting.md](troubleshooting.md) for common AWS errors:
- RDS connection timeout
- ElastiCache AUTH errors
- ALB 502 (target not healthy)
- Docker can't pull image
