"""ACP Environment — Load and validate environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _get(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


@dataclass
class LLMProviderEnv:
    """LLM provider credentials from environment."""

    # Anthropic
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-20250514"

    # OpenAI
    openai_api_key: str = ""
    openai_model: str = "gpt-4o"

    # Azure OpenAI
    azure_openai_api_key: str = ""
    azure_openai_endpoint: str = ""
    azure_openai_api_version: str = "2024-12-01-preview"
    azure_openai_deployment: str = ""

    # AWS Bedrock
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    aws_region: str = "us-east-1"
    aws_bedrock_model_id: str = ""

    @property
    def available_providers(self) -> list[str]:
        providers = []
        if self.anthropic_api_key:
            providers.append("anthropic")
        if self.openai_api_key:
            providers.append("openai")
        if self.azure_openai_api_key and self.azure_openai_endpoint:
            providers.append("azure_openai")
        if self.aws_access_key_id and self.aws_secret_access_key:
            providers.append("aws_bedrock")
        return providers


@dataclass
class ObservabilityEnv:
    """Observability credentials."""

    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"
    otel_endpoint: str = "http://localhost:4317"
    otel_service_name: str = "acp-platform"

    @property
    def langfuse_available(self) -> bool:
        return bool(self.langfuse_public_key and self.langfuse_secret_key)


@dataclass
class MemoryEnv:
    """Mem0 memory configuration."""

    mem0_api_key: str = ""
    vector_store: str = "qdrant"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""

    @property
    def mem0_available(self) -> bool:
        return bool(self.mem0_api_key) or bool(self.qdrant_url)


@dataclass
class DatabricksEnv:
    """Databricks / Mosaic AI configuration."""

    # Workspace
    host: str = ""
    token: str = ""
    workspace_id: str = ""

    # Models
    model_name: str = "databricks-meta-llama-3-1-70b-instruct"
    model_temperature: float = 0.1
    model_max_tokens: int = 4096

    # Unity Catalog
    catalog: str = "acp_treasury"
    schema: str = "agent_tools"

    # Serving
    serving_endpoint: str = ""

    # MLflow
    experiment_name: str = "/acp-agents/procurement"

    # Monitoring
    monitor_table: str = ""
    drift_check_interval: str = "daily"

    # Guardrails
    guardrail_safety: bool = True
    guardrail_pii_block: bool = True

    # Compute
    cluster_id: str = ""
    serverless: bool = True

    @property
    def available(self) -> bool:
        return bool(self.host and self.token)

    @property
    def serving_url(self) -> str:
        if self.host and self.serving_endpoint:
            return f"{self.host}/serving-endpoints/{self.serving_endpoint}/invocations"
        return ""


@dataclass
class InfraEnv:
    """Infrastructure configuration."""

    # Gateway
    gateway_host: str = "0.0.0.0"
    gateway_port: int = 8080

    # Database
    database_url: str = "postgresql://acp:acp_secret@localhost:5432/acp"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # OPA
    opa_url: str = "http://localhost:8181"

    # Data residency
    data_region: str = "in"
    storage_backend: str = "local"


@dataclass
class AlertingEnv:
    """Alerting configuration."""

    pagerduty_routing_key: str = ""
    slack_webhook_url: str = ""

    @property
    def alerting_available(self) -> bool:
        return bool(self.pagerduty_routing_key or self.slack_webhook_url)


@dataclass
class ACPEnv:
    """Complete ACP environment configuration.

    Usage:
        env = ACPEnv.from_env()
        print(env.llm.available_providers)
        print(env.observability.langfuse_available)
    """

    llm: LLMProviderEnv = field(default_factory=LLMProviderEnv)
    observability: ObservabilityEnv = field(default_factory=ObservabilityEnv)
    memory: MemoryEnv = field(default_factory=MemoryEnv)
    databricks: DatabricksEnv = field(default_factory=DatabricksEnv)
    infra: InfraEnv = field(default_factory=InfraEnv)
    alerting: AlertingEnv = field(default_factory=AlertingEnv)

    @classmethod
    def from_env(cls, dotenv_path: str | None = None) -> ACPEnv:
        """Load configuration from environment variables.

        Optionally loads from a .env file first.
        """
        if dotenv_path:
            _load_dotenv(dotenv_path)

        return cls(
            llm=LLMProviderEnv(
                anthropic_api_key=_get("ANTHROPIC_API_KEY"),
                anthropic_model=_get("ANTHROPIC_MODEL", "claude-sonnet-4-20250514"),
                openai_api_key=_get("OPENAI_API_KEY"),
                openai_model=_get("OPENAI_MODEL", "gpt-4o"),
                azure_openai_api_key=_get("AZURE_OPENAI_API_KEY"),
                azure_openai_endpoint=_get("AZURE_OPENAI_ENDPOINT"),
                azure_openai_api_version=_get("AZURE_OPENAI_API_VERSION", "2024-12-01-preview"),
                azure_openai_deployment=_get("AZURE_OPENAI_DEPLOYMENT"),
                aws_access_key_id=_get("AWS_ACCESS_KEY_ID"),
                aws_secret_access_key=_get("AWS_SECRET_ACCESS_KEY"),
                aws_region=_get("AWS_REGION", "us-east-1"),
                aws_bedrock_model_id=_get("AWS_BEDROCK_MODEL_ID"),
            ),
            observability=ObservabilityEnv(
                langfuse_public_key=_get("LANGFUSE_PUBLIC_KEY"),
                langfuse_secret_key=_get("LANGFUSE_SECRET_KEY"),
                langfuse_host=_get("LANGFUSE_HOST", "https://cloud.langfuse.com"),
                otel_endpoint=_get("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4317"),
                otel_service_name=_get("OTEL_SERVICE_NAME", "acp-platform"),
            ),
            memory=MemoryEnv(
                mem0_api_key=_get("MEM0_API_KEY"),
                vector_store=_get("MEM0_VECTOR_STORE", "qdrant"),
                qdrant_url=_get("MEM0_QDRANT_URL", "http://localhost:6333"),
                qdrant_api_key=_get("MEM0_QDRANT_API_KEY"),
            ),
            databricks=DatabricksEnv(
                host=_get("DATABRICKS_HOST"),
                token=_get("DATABRICKS_TOKEN"),
                workspace_id=_get("DATABRICKS_WORKSPACE_ID"),
                model_name=_get("DATABRICKS_MODEL_NAME", "databricks-meta-llama-3-1-70b-instruct"),
                model_temperature=float(_get("DATABRICKS_MODEL_TEMPERATURE", "0.1")),
                model_max_tokens=int(_get("DATABRICKS_MODEL_MAX_TOKENS", "4096")),
                catalog=_get("DATABRICKS_CATALOG", "acp_treasury"),
                schema=_get("DATABRICKS_SCHEMA", "agent_tools"),
                serving_endpoint=_get("DATABRICKS_SERVING_ENDPOINT", ""),
                experiment_name=_get("MLFLOW_EXPERIMENT_NAME", "/acp-agents/procurement"),
                monitor_table=_get("DATABRICKS_MONITOR_TABLE", ""),
                drift_check_interval=_get("DATABRICKS_DRIFT_CHECK_INTERVAL", "daily"),
                guardrail_safety=_get("DATABRICKS_GUARDRAIL_SAFETY", "true").lower() == "true",
                guardrail_pii_block=_get("DATABRICKS_GUARDRAIL_PII_BLOCK", "true").lower() == "true",
                cluster_id=_get("DATABRICKS_CLUSTER_ID", ""),
                serverless=_get("DATABRICKS_SERVERLESS", "true").lower() == "true",
            ),
            infra=InfraEnv(
                gateway_host=_get("ACP_GATEWAY_HOST", "0.0.0.0"),
                gateway_port=int(_get("ACP_GATEWAY_PORT", "8080")),
                database_url=_get("ACP_DATABASE_URL", "postgresql://acp:acp_secret@localhost:5432/acp"),
                redis_url=_get("ACP_REDIS_URL", "redis://localhost:6379/0"),
                opa_url=_get("OPA_URL", "http://localhost:8181"),
                data_region=_get("ACP_DATA_REGION", "in"),
                storage_backend=_get("ACP_STORAGE_BACKEND", "local"),
            ),
            alerting=AlertingEnv(
                pagerduty_routing_key=_get("PAGERDUTY_ROUTING_KEY"),
                slack_webhook_url=_get("SLACK_WEBHOOK_URL"),
            ),
        )

    def validate(self) -> list[str]:
        """Return list of warnings about missing configuration."""
        warnings = []
        if not self.llm.available_providers:
            warnings.append("No LLM provider configured. Set ANTHROPIC_API_KEY, OPENAI_API_KEY, or AZURE_OPENAI_API_KEY.")
        if not self.observability.langfuse_available:
            warnings.append("Langfuse not configured. Set LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY for observability.")
        return warnings


def _load_dotenv(path: str) -> None:
    """Simple .env file loader (no dependency on python-dotenv)."""
    env_path = Path(path)
    if not env_path.exists():
        return
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip("'\"")
            os.environ.setdefault(key, value)
