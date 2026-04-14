-- ACP Governance Platform — Database Initialization
-- Creates required databases for ACP Dashboard and Langfuse

-- Langfuse needs its own database
SELECT 'CREATE DATABASE langfuse' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'langfuse')\gexec

-- Grant permissions
GRANT ALL PRIVILEGES ON DATABASE langfuse TO acp;
