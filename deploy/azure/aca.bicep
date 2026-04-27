// ACP Governance Platform — Azure Container Apps deployment
//
// Provisions:
//   - Log Analytics workspace (required for ACA)
//   - Container Apps Environment
//   - Container App pulling acpgovernance/acp:<imageTag> from Docker Hub
//   - Azure Database for PostgreSQL Flexible Server (B1ms / Burstable)
//   - Firewall rule allowing the ACA outbound IP range to reach Postgres
//
// Deploy:
//   az deployment group create \
//     --resource-group <RG> \
//     --template-file aca.bicep \
//     --parameters location=westindia adminPassword='<strong-password>' \
//                  apiKey='<openssl rand -hex 24>' \
//                  groqApiKey='<console.groq.com key, optional>'
//
// Cost (westindia, on-demand):
//   ACA env (consumption plan): ~$0/mo idle, ~$25-40/mo at low traffic
//   ACA replica (1 vCPU/2 GB):  ~$15/mo per replica running
//   PG Flex B1ms (1 vCore/2GB): ~$25/mo
//   Total at single replica:    ~$40-60/mo
//
// To migrate from VM later: this stack runs the same image acceptance-tested
// on vm-mirofish; flip Cloudflare DNS once smoke tests pass.

@description('Azure region. Pick one with both ACA + PG Flex available.')
param location string = resourceGroup().location

@description('Naming prefix for all resources (must be globally unique for PG).')
param prefix string = 'acp-dr'

@description('ACP image tag (latest production-blessed = v59.5.3-monolith).')
param imageTag string = 'v59.5.3-monolith'

@description('Postgres admin password. Use Key Vault reference in production.')
@secure()
param adminPassword string

@description('ACP API key for agent auth. Generate with: openssl rand -hex 24')
@secure()
param apiKey string

@description('Dashboard session secret. Generate with: openssl rand -hex 32')
@secure()
param dashboardSecretKey string

@description('Optional Groq API key for cloud SLM. Empty = local Ollama only.')
@secure()
param groqApiKey string = ''

@description('Number of replicas (DR cold standby = 1; prod = 2-3 for HA).')
@minValue(1)
@maxValue(10)
param replicaCount int = 1

@description('Enable v59.4 hourly threat-impact scan (recommended).')
param enableThreatImpactScan bool = true

@description('Enable v59.5 auto-pause on CRITICAL match (default OFF — operator-opt-in after watching detection cycles).')
param enableThreatAutoPause bool = false

var pgServerName = '${prefix}-pg-${uniqueString(resourceGroup().id)}'
var acaEnvName = '${prefix}-env'
var acaAppName = '${prefix}-app'
var lawName = '${prefix}-law'

// Log Analytics — required for ACA observability
resource law 'Microsoft.OperationalInsights/workspaces@2022-10-01' = {
  name: lawName
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

// Postgres Flex Server (Burstable B1ms — sized for DR cold-standby + low-volume prod)
resource pg 'Microsoft.DBforPostgreSQL/flexibleServers@2023-12-01-preview' = {
  name: pgServerName
  location: location
  sku: { name: 'Standard_B1ms', tier: 'Burstable' }
  properties: {
    version: '16'
    administratorLogin: 'acpadmin'
    administratorLoginPassword: adminPassword
    storage: { storageSizeGB: 32 }
    backup: { backupRetentionDays: 7, geoRedundantBackup: 'Disabled' }
    highAvailability: { mode: 'Disabled' }
    network: { publicNetworkAccess: 'Enabled' }
  }
}

// Allow Azure services + ACA outbound to reach the PG server.
// Production: replace with private endpoint + VNet integration.
resource pgFwAllowAzure 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2023-12-01-preview' = {
  parent: pg
  name: 'AllowAzureServices'
  properties: { startIpAddress: '0.0.0.0', endIpAddress: '0.0.0.0' }
}

// Create the acp database
resource pgDb 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2023-12-01-preview' = {
  parent: pg
  name: 'acp'
  properties: { charset: 'UTF8', collation: 'en_US.utf8' }
}

// Container Apps Environment (consumption plan = scales to zero on idle)
resource acaEnv 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: acaEnvName
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: law.properties.customerId
        sharedKey: law.listKeys().primarySharedKey
      }
    }
  }
}

// The ACP container app
resource acaApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: acaAppName
  location: location
  properties: {
    managedEnvironmentId: acaEnv.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 3000
        transport: 'auto'
        traffic: [ { latestRevision: true, weight: 100 } ]
      }
      secrets: [
        { name: 'pg-password', value: adminPassword }
        { name: 'api-key',      value: apiKey }
        { name: 'session-key',  value: dashboardSecretKey }
        { name: 'groq-key',     value: groqApiKey }
      ]
    }
    template: {
      containers: [
        {
          name: 'acp-google'
          image: 'acpgovernance/acp:${imageTag}'
          resources: { cpu: json('1.0'), memory: '2.0Gi' }
          env: [
            // PYTHONPATH so alembic can find /app/db.py + bundled SDKs
            // (alembic shim runs from /usr/local/bin/, not /app — without
            // this env var, startup fails ModuleNotFoundError on db).
            { name: 'PYTHONPATH', value: '/app/acp-sdk:/app/acp-evolve:/app' }
            { name: 'ACP_DATABASE_URL', value: 'postgresql://acpadmin:${adminPassword}@${pg.properties.fullyQualifiedDomainName}:5432/acp?sslmode=require' }
            { name: 'ACP_API_KEY', secretRef: 'api-key' }
            { name: 'ACP_DASHBOARD_SECRET_KEY', secretRef: 'session-key' }
            { name: 'GROQ_API_KEY', secretRef: 'groq-key' }
            { name: 'AI_ASSISTANT_MODEL', value: 'llama-3.3-70b-versatile' }
            { name: 'ACP_THREAT_IMPACT_SCAN', value: enableThreatImpactScan ? '1' : '0' }
            { name: 'ACP_THREAT_AUTO_PAUSE', value: enableThreatAutoPause ? '1' : '0' }
            { name: 'ACP_ENABLE_HEARTBEAT_BUFFER', value: 'false' }
            { name: 'AUTH_ENABLED', value: 'false' }
          ]
          probes: [
            { type: 'Liveness',  httpGet: { path: '/api/health', port: 3000 }, periodSeconds: 30, initialDelaySeconds: 60 }
            { type: 'Readiness', httpGet: { path: '/api/health', port: 3000 }, periodSeconds: 10, initialDelaySeconds: 30 }
          ]
        }
      ]
      scale: { minReplicas: replicaCount, maxReplicas: replicaCount }
    }
  }
  dependsOn: [ pgDb ]
}

output appUrl string = 'https://${acaApp.properties.configuration.ingress.fqdn}'
output pgFqdn string = pg.properties.fullyQualifiedDomainName
output pgConnString string = 'postgresql://acpadmin:<set-via-keyvault>@${pg.properties.fullyQualifiedDomainName}:5432/acp?sslmode=require'
