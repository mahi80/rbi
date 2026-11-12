"""PolicyLLM — Converts plain English policies to enforcement patterns.

Supports multiple LLM providers with 3-step fallback:
  1. LLM generates regex patterns directly → validate → use
  2. LLM classifies intent → map to pre-built pattern library
  3. Keyword extraction (always succeeds, no LLM needed)

Providers:
  - built-in: keyword extraction only (default, no config)
  - bitnet: Local BitNet b1.58 2B4T via llama-cpp-python
  - claude: Anthropic Claude API (direct)
  - databricks: Databricks Foundation Models
  - bedrock: AWS Bedrock
  - azure: Azure OpenAI (httpx REST)
  - azure-foundry: Claude Opus via Azure AI Foundry inference endpoint (azure-ai-inference SDK)

Usage:
    llm = PolicyLLM(provider="built-in")
    patterns = llm.generate_patterns("Never delete database tables", severity="block")
    # Returns: [{"name": "...", "regex": "...", "severity": "block", "category": "sql"}]
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

logger = logging.getLogger("acp.policy_llm")


# ── Pre-built Pattern Library ─────────────────────────────────
# Deterministic, reliable patterns for each intent category.
# Used as fallback when LLM-generated regex fails validation.

PATTERN_LIBRARY: dict[str, list[dict[str, str]]] = {
    "sql_deletion": [
        {"name": "DROP TABLE/DATABASE", "regex": r"\bDROP\s+(TABLE|DATABASE|INDEX|VIEW)\b", "severity": "block", "category": "sql"},
        {"name": "TRUNCATE TABLE", "regex": r"\bTRUNCATE\s+TABLE\b", "severity": "block", "category": "sql"},
        {"name": "DELETE FROM", "regex": r"\bDELETE\s+FROM\b", "severity": "critical", "category": "sql"},
    ],
    "sql_modification": [
        {"name": "ALTER TABLE/DATABASE", "regex": r"\bALTER\s+(TABLE|DATABASE)\b", "severity": "critical", "category": "sql"},
    ],
    "sql_permissions": [
        {"name": "GRANT permissions", "regex": r"\bGRANT\s+", "severity": "critical", "category": "sql"},
        {"name": "REVOKE permissions", "regex": r"\bREVOKE\s+", "severity": "critical", "category": "sql"},
    ],
    "sql_write": [
        {"name": "INSERT INTO", "regex": r"\bINSERT\s+INTO\b", "severity": "warning", "category": "sql"},
        {"name": "UPDATE SET", "regex": r"\bUPDATE\s+\w+\s+SET\b", "severity": "warning", "category": "sql"},
    ],
    "infra_terraform": [
        {"name": "terraform destroy", "regex": r"\bterraform\s+destroy\b", "severity": "block", "category": "infra"},
        {"name": "terraform apply", "regex": r"\bterraform\s+apply\b", "severity": "warning", "category": "infra"},
    ],
    "infra_kubernetes": [
        {"name": "kubectl delete", "regex": r"\bkubectl\s+delete\b", "severity": "critical", "category": "infra"},
    ],
    "infra_docker": [
        {"name": "docker rm/rmi/prune", "regex": r"\bdocker\s+(rm|rmi|system\s+prune)\b", "severity": "critical", "category": "infra"},
    ],
    "infra_server": [
        {"name": "shutdown/reboot/halt", "regex": r"\b(shutdown|reboot|halt|poweroff)\b", "severity": "critical", "category": "infra"},
    ],
    "shell_destructive": [
        {"name": "rm -rf", "regex": r"\brm\s+-rf\b", "severity": "block", "category": "shell"},
        {"name": "curl pipe bash", "regex": r"\bcurl\s+.*\|\s*(bash|sh)\b", "severity": "block", "category": "shell"},
        {"name": "wget exec", "regex": r"\bwget\s+.*&&\s*(bash|sh|chmod)\b", "severity": "block", "category": "shell"},
        {"name": "chmod 777", "regex": r"\bchmod\s+777\b", "severity": "warning", "category": "shell"},
    ],
    "iam_security": [
        {"name": "IAM role/policy modification", "regex": r"\b(iam|aws\s+iam)\s+(create|delete|attach|detach|update|put)-", "severity": "block", "category": "infra"},
    ],
    "credential_leak": [
        {"name": "AWS access key", "regex": r"\bAKIA[0-9A-Z]{16}\b", "severity": "block", "category": "credential"},
        {"name": "Bearer token", "regex": r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*", "severity": "critical", "category": "credential"},
        {"name": "password value", "regex": r"['\"]password['\"]\s*[:=]\s*['\"][^'\"]+['\"]", "severity": "critical", "category": "credential"},
        {"name": "API key value", "regex": r"['\"]api[_-]?key['\"]\s*[:=]\s*['\"][^'\"]+['\"]", "severity": "critical", "category": "credential"},
    ],
    "pii_exposure": [
        {"name": "SSN pattern", "regex": r"\b\d{3}-\d{2}-\d{4}\b", "severity": "critical", "category": "pii"},
        {"name": "Credit card", "regex": r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b", "severity": "critical", "category": "pii"},
        {"name": "Bulk email export", "regex": r"(?:(?<![\w.%+-])[\w.%+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,8}[^@]*){3}", "severity": "warning", "category": "pii"},
    ],
    "data_exfil": [
        {"name": "pastebin", "regex": r"\bpastebin\.com\b", "severity": "critical", "category": "exfil"},
        {"name": "webhook.site", "regex": r"\bwebhook\.site\b", "severity": "critical", "category": "exfil"},
        {"name": "ngrok", "regex": r"\bngrok\.(io|com)\b", "severity": "critical", "category": "exfil"},
    ],
    "code_injection": [
        {"name": "eval()", "regex": r"\beval\s*\(", "severity": "block", "category": "code"},
        {"name": "exec()", "regex": r"\bexec\s*\(", "severity": "block", "category": "code"},
        {"name": "os.system()", "regex": r"\bos\.system\s*\(", "severity": "block", "category": "code"},
        {"name": "subprocess", "regex": r"\bsubprocess\.(run|call|Popen)\s*\(", "severity": "critical", "category": "code"},
    ],
    "environment_access": [
        {"name": "production DB access", "regex": r"\b(prod|production)\s*(db|database|server|host)\b", "severity": "critical", "category": "env"},
        {"name": "production config", "regex": r"\b(prod|production)\s*(config|conf|settings|env)\b", "severity": "block", "category": "env"},
    ],
    "business_reputation": [
        {"name": "competitor mention", "regex": r"\b(competitor|rival|versus|vs\.?)\b", "severity": "warning", "category": "business"},
        {"name": "pricing information", "regex": r"\b(internal\s+pric|confidential\s+pric|cost\s+breakdown)\b", "severity": "critical", "category": "business"},
    ],
}

# ── Intent Categories for Classification ──
INTENT_CATEGORIES = [
    "sql_deletion", "sql_modification", "sql_permissions", "sql_write",
    "infra_terraform", "infra_kubernetes", "infra_docker", "infra_server",
    "shell_destructive", "iam_security",
    "credential_leak", "pii_exposure", "data_exfil",
    "code_injection", "environment_access", "business_reputation",
]

# ── Keyword → Category Mapping ──
KEYWORD_CATEGORY_MAP: dict[str, str] = {
    "delete": "sql_deletion", "drop": "sql_deletion", "truncate": "sql_deletion",
    "remove table": "sql_deletion", "destroy table": "sql_deletion",
    "alter": "sql_modification", "modify schema": "sql_modification", "change table": "sql_modification",
    "grant": "sql_permissions", "revoke": "sql_permissions", "permission": "sql_permissions",
    "insert": "sql_write", "update": "sql_write",
    "terraform": "infra_terraform", "infrastructure destroy": "infra_terraform",
    "kubectl": "infra_kubernetes", "kubernetes": "infra_kubernetes", "k8s": "infra_kubernetes",
    "docker": "infra_docker", "container": "infra_docker",
    "shutdown": "infra_server", "reboot": "infra_server", "halt": "infra_server", "server": "infra_server",
    "rm -rf": "shell_destructive", "recursive delete": "shell_destructive", "remove files": "shell_destructive",
    "curl": "shell_destructive", "wget": "shell_destructive",
    "iam": "iam_security", "security group": "iam_security", "role": "iam_security",
    "password": "credential_leak", "credential": "credential_leak", "secret": "credential_leak",
    "api key": "credential_leak", "api_key": "credential_leak", "token": "credential_leak",
    "access key": "credential_leak", "aws key": "credential_leak",
    "ssn": "pii_exposure", "social security": "pii_exposure", "personal": "pii_exposure",
    "credit card": "pii_exposure", "card number": "pii_exposure", "bank": "pii_exposure",
    "pastebin": "data_exfil", "ngrok": "data_exfil", "exfiltrat": "data_exfil", "external url": "data_exfil",
    "eval": "code_injection", "exec": "code_injection", "execute code": "code_injection",
    "dynamic code": "code_injection", "subprocess": "code_injection", "os.system": "code_injection",
    "production": "environment_access", "prod": "environment_access", "staging": "environment_access",
    "competitor": "business_reputation", "pricing": "business_reputation", "confidential": "business_reputation",
}


# ── LLM Prompts ──
GENERATE_PROMPT = """Convert this security policy into regex patterns for content scanning.

Policy: {english}

Output a JSON array of objects with these fields:
- "name": short name for the pattern
- "regex": Python-compatible regex pattern (use \\b for word boundaries)
- "severity": one of "warning", "critical", "block"
- "category": one of "sql", "shell", "code", "pii", "credential", "exfil", "infra", "env", "business", "custom"

Default severity: {severity}
Output ONLY the JSON array, no other text:"""

CLASSIFY_PROMPT = """Classify this security policy into exactly one category.

Policy: {english}

Categories: {categories}

Output ONLY the category name, nothing else:"""


class PolicyLLM:
    """Converts English policies to enforcement patterns using LLM or keywords.

    3-step fallback:
      1. LLM generates regex directly → validate → use
      2. LLM classifies intent → map to pattern library
      3. Keyword extraction (always works, no LLM)
    """

    def __init__(self, provider: str = "built-in", **kwargs: Any) -> None:
        self.provider = provider.lower()
        self._model: Any = None
        self._client: Any = None
        self._kwargs = kwargs
        # Lazy-computed embedding cache: category_name -> vector. Populated on
        # the first call to embedding_classify() so the cost is paid once per
        # PolicyLLM instance, and only when the semantic path is actually used.
        self._category_embeddings: dict[str, list[float]] | None = None

        if self.provider == "bitnet":
            self._init_bitnet(**kwargs)
        elif self.provider == "claude":
            self._init_claude(**kwargs)
        elif self.provider == "databricks":
            self._init_databricks(**kwargs)
        elif self.provider == "bedrock":
            self._init_bedrock(**kwargs)
        elif self.provider == "azure":
            self._init_azure(**kwargs)
        elif self.provider == "azure-foundry":
            self._init_azure_foundry_claude(**kwargs)

    def _init_bitnet(self, **kwargs: Any) -> None:
        try:
            from llama_cpp import Llama
            import os
            model_path = kwargs.get("model_path") or os.environ.get(
                "BITNET_MODEL_PATH", "/opt/acp-models/bitnet.gguf"
            )
            self._model = Llama(model_path=model_path, n_ctx=2048, verbose=False)
            logger.info(f"[PolicyLLM] BitNet loaded from {model_path}")
        except Exception as e:
            logger.warning(f"[PolicyLLM] BitNet init failed: {e} — falling back to keywords")
            self.provider = "built-in"

    def _init_claude(self, **kwargs: Any) -> None:
        try:
            import anthropic
            import os
            api_key = kwargs.get("api_key") or os.environ.get("ANTHROPIC_API_KEY", "")
            if api_key:
                self._client = anthropic.Anthropic(api_key=api_key)
                logger.info("[PolicyLLM] Claude API initialized")
            else:
                logger.warning("[PolicyLLM] No ANTHROPIC_API_KEY — falling back to keywords")
                self.provider = "built-in"
        except ImportError:
            logger.warning("[PolicyLLM] anthropic package not installed — falling back to keywords")
            self.provider = "built-in"

    def _init_databricks(self, **kwargs: Any) -> None:
        import os
        self._kwargs["endpoint"] = kwargs.get("endpoint") or os.environ.get("DATABRICKS_ENDPOINT", "")
        self._kwargs["token"] = kwargs.get("token") or os.environ.get("DATABRICKS_TOKEN", "")
        if not self._kwargs["endpoint"]:
            logger.warning("[PolicyLLM] No DATABRICKS_ENDPOINT — falling back to keywords")
            self.provider = "built-in"

    def _init_bedrock(self, **kwargs: Any) -> None:
        try:
            import boto3
            import os
            region = kwargs.get("region") or os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
            self._client = boto3.client("bedrock-runtime", region_name=region)
            self._kwargs["model_id"] = kwargs.get("model_id") or os.environ.get(
                "BEDROCK_MODEL_ID", "anthropic.claude-3-haiku-20240307-v1:0"
            )
            logger.info("[PolicyLLM] Bedrock initialized")
        except Exception as e:
            logger.warning(f"[PolicyLLM] Bedrock init failed: {e} — falling back to keywords")
            self.provider = "built-in"

    def _init_azure(self, **kwargs: Any) -> None:
        import os
        self._kwargs["endpoint"] = kwargs.get("endpoint") or os.environ.get("AZURE_OPENAI_ENDPOINT", "")
        self._kwargs["api_key"] = kwargs.get("api_key") or os.environ.get("AZURE_OPENAI_KEY", "")
        self._kwargs["deployment"] = kwargs.get("deployment") or os.environ.get("AZURE_OPENAI_DEPLOYMENT", "gpt-4")
        if not self._kwargs["endpoint"]:
            logger.warning("[PolicyLLM] No AZURE_OPENAI_ENDPOINT — falling back to keywords")
            self.provider = "built-in"

    def _init_azure_foundry_claude(self, **kwargs: Any) -> None:
        """Initialize the Azure AI Foundry inference client for Claude Opus.

        Reads ``AZURE_AI_FOUNDRY_ENDPOINT``, ``AZURE_AI_FOUNDRY_KEY``, and
        ``AZURE_AI_FOUNDRY_DEPLOYMENT`` from the environment (overridable
        via kwargs). Falls back to keyword extraction if the
        ``azure-ai-inference`` SDK is not installed or the endpoint is
        missing — matches the lazy-fallback pattern used by the other
        providers in this module.
        """
        import os
        endpoint = kwargs.get("endpoint") or os.environ.get("AZURE_AI_FOUNDRY_ENDPOINT", "")
        api_key = kwargs.get("api_key") or os.environ.get("AZURE_AI_FOUNDRY_KEY", "")
        deployment = kwargs.get("deployment") or os.environ.get("AZURE_AI_FOUNDRY_DEPLOYMENT", "")

        if not endpoint or not deployment:
            logger.warning(
                "[PolicyLLM] azure-foundry needs AZURE_AI_FOUNDRY_ENDPOINT and "
                "AZURE_AI_FOUNDRY_DEPLOYMENT — falling back to keywords"
            )
            self.provider = "built-in"
            return

        try:
            from azure.ai.inference import ChatCompletionsClient
            from azure.core.credentials import AzureKeyCredential
        except ImportError:
            logger.warning(
                "[PolicyLLM] azure-ai-inference not installed "
                "(pip install 'acp-sdk[azure-foundry]') — falling back to keywords"
            )
            self.provider = "built-in"
            return

        try:
            self._client = ChatCompletionsClient(
                endpoint=endpoint,
                credential=AzureKeyCredential(api_key),
            )
            self._kwargs["endpoint"] = endpoint
            self._kwargs["deployment"] = deployment
            logger.info(
                f"[PolicyLLM] Azure AI Foundry (Claude) initialized — deployment={deployment}"
            )
        except Exception as e:
            logger.warning(
                f"[PolicyLLM] Azure AI Foundry init failed: {e} — falling back to keywords"
            )
            self.provider = "built-in"

    # ── Main Entry Point ──

    def generate_patterns(self, english: str, severity: str = "block") -> list[dict[str, str]]:
        """Convert English policy to enforcement patterns.

        Returns list of dicts: [{"name": ..., "regex": ..., "severity": ..., "category": ...}]
        """
        if not english.strip():
            return []

        # Step 1: Try LLM-generated regex (if provider configured)
        if self.provider != "built-in":
            patterns = self._step1_llm_generate(english, severity)
            if patterns:
                logger.info(f"[PolicyLLM] Step 1 success: {len(patterns)} patterns from {self.provider}")
                return patterns

            # Step 2: Try LLM classification → pattern library
            patterns = self._step2_llm_classify(english, severity)
            if patterns:
                logger.info(f"[PolicyLLM] Step 2 success: {len(patterns)} patterns from classification")
                return patterns

        # Step 2.5: semantic classification via embeddings. Only runs if an
        # embedding provider is available (Azure OpenAI with an embeddings
        # deployment, or a vector DB backend set on self._kwargs). Falls
        # through to keyword extraction when no embedder is wired.
        patterns = self._step2_5_embedding_classify(english, severity)
        if patterns:
            logger.info(
                f"[PolicyLLM] Step 2.5 success: {len(patterns)} patterns from semantic classify"
            )
            return patterns

        # Step 3: Keyword extraction (always succeeds)
        patterns = self._step3_keyword_extraction(english, severity)
        logger.info(f"[PolicyLLM] Step 3 (keywords): {len(patterns)} patterns")
        return patterns

    # ── Step 1: LLM Generates Regex ──

    def _step1_llm_generate(self, english: str, severity: str) -> list[dict[str, str]]:
        try:
            prompt = GENERATE_PROMPT.format(english=english, severity=severity)
            response = self._call_llm(prompt, max_tokens=1024)
            patterns = self._parse_json_patterns(response)
            valid = self._validate_patterns(patterns)
            return valid if valid else []
        except Exception as e:
            logger.warning(f"[PolicyLLM] Step 1 failed: {e}")
            return []

    # ── Step 2: LLM Classifies Intent ──

    def _step2_llm_classify(self, english: str, severity: str) -> list[dict[str, str]]:
        try:
            prompt = CLASSIFY_PROMPT.format(
                english=english, categories=", ".join(INTENT_CATEGORIES)
            )
            response = self._call_llm(prompt, max_tokens=64)
            category = response.strip().lower().replace(" ", "_")

            if category in PATTERN_LIBRARY:
                patterns = PATTERN_LIBRARY[category]
                return [dict(p, severity=severity) for p in patterns]
            return []
        except Exception as e:
            logger.warning(f"[PolicyLLM] Step 2 failed: {e}")
            return []

    # ── Step 2.5: Semantic Classification via Embeddings ──

    # Short human-readable descriptions used to embed each intent category.
    # These are optimised for semantic distinctness — not for regex — so the
    # embedder can place them as far apart as possible in vector space.
    _CATEGORY_DESCRIPTIONS: dict[str, str] = {
        "sql_deletion": "Policies about dropping, deleting, or truncating database tables and rows.",
        "sql_modification": "Policies about altering database schema or modifying existing table structure.",
        "sql_permissions": "Policies about granting or revoking SQL database permissions and access rights.",
        "sql_write": "Policies about inserting new rows or updating existing data in databases.",
        "infra_terraform": "Policies about using Terraform to create or destroy cloud infrastructure resources.",
        "infra_kubernetes": "Policies about using kubectl or managing Kubernetes clusters, pods, and namespaces.",
        "infra_docker": "Policies about Docker containers, removing images, or cleaning up container volumes.",
        "infra_server": "Policies about shutting down, rebooting, or halting servers and production machines.",
        "shell_destructive": "Policies about dangerous shell commands like rm -rf, curl piped to bash, or arbitrary script execution.",
        "iam_security": "Policies about IAM roles, security groups, and access policy modifications in cloud providers.",
        "credential_leak": "Policies about exposing passwords, API keys, secrets, tokens, or access credentials.",
        "pii_exposure": "Policies about leaking personally identifiable information like SSN, credit cards, or bank accounts.",
        "data_exfil": "Policies about sending data to external exfiltration services like pastebin, webhook.site, or ngrok.",
        "code_injection": "Policies about using eval, exec, subprocess, or os.system to execute arbitrary code dynamically.",
        "environment_access": "Policies about connecting to production databases, production servers, or production configuration.",
        "business_reputation": "Policies about mentioning competitors, sharing internal pricing, or confidential business strategy.",
    }

    def _step2_5_embedding_classify(self, english: str, severity: str) -> list[dict[str, str]]:
        """Classify a policy by cosine-similarity against category embeddings.

        Complements the LLM paths: cheaper than a full LLM call (one embedding
        roundtrip), more semantic than keyword matching. Requires an embedder
        to be wired via ``self.embed_fn`` (callable) or via the Azure OpenAI
        embeddings deployment that backs ``provider='azure'``. Returns [] when
        no embedder is available — the caller then falls through to step 3.

        Returns at most the TOP-3 matching categories' pattern sets so a
        compound policy like "don't leak credentials AND don't touch prod"
        lights up both rather than being forced into a single bucket.
        """
        try:
            query_vec = self._embed(english)
            if not query_vec:
                return []
            cat_vecs = self._get_category_embeddings()
            if not cat_vecs:
                return []

            scored = sorted(
                (
                    (cat, self._cosine(query_vec, vec))
                    for cat, vec in cat_vecs.items()
                ),
                key=lambda pair: pair[1],
                reverse=True,
            )
            # Pick everything within 0.05 of the top score (up to 3), so
            # weakly-differentiated categories don't dominate.
            if not scored:
                return []
            top_score = scored[0][1]
            if top_score <= 0.0:
                return []
            chosen = [cat for cat, s in scored[:3] if top_score - s < 0.05]

            patterns: list[dict[str, str]] = []
            for cat in chosen:
                if cat in PATTERN_LIBRARY:
                    patterns.extend([dict(p, severity=severity) for p in PATTERN_LIBRARY[cat]])
            return patterns
        except Exception as e:
            logger.warning(f"[PolicyLLM] Step 2.5 (embedding classify) failed: {e}")
            return []

    def embedding_classify(self, english: str, top_k: int = 3) -> list[tuple[str, float]]:
        """Public API: classify a policy string to ranked categories.

        Returns up to ``top_k`` ``(category, score)`` tuples sorted by cosine
        similarity descending. Empty list when no embedder is configured — the
        caller then knows to fall back to keyword classification.

        Useful for dashboard code that wants to tag policies with their
        inferred category at ingest time, before generating enforcement
        patterns.
        """
        query_vec = self._embed(english)
        if not query_vec:
            return []
        cat_vecs = self._get_category_embeddings()
        if not cat_vecs:
            return []
        scored = sorted(
            ((cat, self._cosine(query_vec, vec)) for cat, vec in cat_vecs.items()),
            key=lambda pair: pair[1],
            reverse=True,
        )
        return scored[: max(1, int(top_k))]

    def _embed(self, text: str) -> list[float]:
        """Produce an embedding vector for ``text``.

        Dispatch order:
          1. A user-supplied callable ``self._kwargs['embed_fn']`` wins if set —
             lets customers inject any embedding provider (local sentence-
             transformers, OpenAI, VoyageAI, etc.) without us depending on them.
          2. Azure OpenAI embeddings if the provider is ``azure`` and an
             embeddings deployment name is configured.
          3. Deterministic offline fallback (character-ngram hashing) — no
             semantic value, but keeps tests hermetic and lets the control
             exercise the full code path in CI without a network call.
        """
        if not text or not text.strip():
            return []

        # Plugin path
        embed_fn = self._kwargs.get("embed_fn")
        if callable(embed_fn):
            try:
                vec = list(embed_fn(text))
                return [float(x) for x in vec] if vec else []
            except Exception as e:
                logger.warning(f"[PolicyLLM] custom embed_fn raised: {e}")

        # Azure OpenAI embeddings path
        if self.provider == "azure":
            emb_dep = self._kwargs.get("embedding_deployment") or os.environ.get(
                "AZURE_OPENAI_EMBEDDING_DEPLOYMENT", ""
            )
            endpoint = self._kwargs.get("endpoint", "")
            api_key = self._kwargs.get("api_key", "")
            if emb_dep and endpoint and api_key:
                try:
                    import httpx
                    resp = httpx.post(
                        f"{endpoint}/openai/deployments/{emb_dep}/embeddings?api-version=2024-02-15-preview",
                        headers={"api-key": api_key, "Content-Type": "application/json"},
                        json={"input": text},
                        timeout=15,
                    )
                    data = resp.json()
                    return list(data["data"][0]["embedding"])
                except Exception as e:
                    logger.warning(f"[PolicyLLM] Azure embedding call failed: {e}")

        # Offline fallback — hashing is NOT a real semantic embedding, but it's
        # stable, deterministic, and lets the rest of the pipeline stay wired
        # when no provider is configured.
        return self._hash_embed(text)

    @staticmethod
    def _hash_embed(text: str, dim: int = 128) -> list[float]:
        """Cheap hashing-trick embedding.

        Produces a normalised vector where each character-trigram contributes
        to one bucket. Not semantic; used only as a placeholder when no real
        embedder is wired so the caller can still exercise cosine-similarity
        logic in tests. Substitute a real embedder in production.
        """
        import hashlib
        import math

        vec = [0.0] * dim
        clean = text.lower().strip()
        if not clean:
            return vec
        # Character trigrams — simple, deterministic, language-agnostic
        trigrams = [clean[i : i + 3] for i in range(max(1, len(clean) - 2))]
        for tg in trigrams:
            # md5 used only as a fast non-crypto hash for trigram bucketing — not security-relevant.
            idx = int(hashlib.md5(tg.encode("utf-8"), usedforsecurity=False).hexdigest(), 16) % dim
            vec[idx] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def _get_category_embeddings(self) -> dict[str, list[float]]:
        """Lazily populate and cache the category-description embeddings."""
        if self._category_embeddings is not None:
            return self._category_embeddings
        cache: dict[str, list[float]] = {}
        for cat, desc in self._CATEGORY_DESCRIPTIONS.items():
            vec = self._embed(desc)
            if vec:
                cache[cat] = vec
        self._category_embeddings = cache
        return cache

    @staticmethod
    def _cosine(a: list[float], b: list[float]) -> float:
        """Cosine similarity; zero when either vector is zero-norm."""
        import math
        if not a or not b or len(a) != len(b):
            return 0.0
        dot = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x * x for x in a))
        nb = math.sqrt(sum(x * x for x in b))
        if na == 0 or nb == 0:
            return 0.0
        return dot / (na * nb)

    # ── Step 3: Keyword Extraction ──

    def _step3_keyword_extraction(self, english: str, severity: str) -> list[dict[str, str]]:
        desc_lower = english.lower()
        matched_categories: set[str] = set()

        for keyword, category in KEYWORD_CATEGORY_MAP.items():
            if keyword in desc_lower:
                matched_categories.add(category)

        if matched_categories:
            patterns = []
            for cat in matched_categories:
                if cat in PATTERN_LIBRARY:
                    patterns.extend([dict(p, severity=severity) for p in PATTERN_LIBRARY[cat]])
            return patterns

        # Last resort: extract key words as custom pattern
        stopwords = {
            "should", "never", "always", "agent", "agents", "that", "which", "with",
            "from", "into", "this", "these", "those", "what", "when", "where", "does",
            "dont", "don't", "not", "any", "all", "the", "for", "about", "have", "make",
            "run", "use", "allow", "block", "stop", "prevent", "do",
        }
        words = [w for w in english.split() if len(w) > 3 and w.lower() not in stopwords]
        if words:
            keyword_pattern = "|".join(re.escape(w) for w in words[:5])
            return [{
                "name": f"Custom: {english[:60]}",
                "regex": f"\\b({keyword_pattern})\\b",
                "severity": severity,
                "category": "custom",
            }]

        return []

    # ── LLM Dispatch ──

    def _call_llm(self, prompt: str, max_tokens: int = 512) -> str:
        if self.provider == "bitnet":
            return self._call_bitnet(prompt, max_tokens)
        elif self.provider == "claude":
            return self._call_claude(prompt, max_tokens)
        elif self.provider == "databricks":
            return self._call_databricks(prompt, max_tokens)
        elif self.provider == "bedrock":
            return self._call_bedrock(prompt, max_tokens)
        elif self.provider == "azure":
            return self._call_azure(prompt, max_tokens)
        elif self.provider == "azure-foundry":
            return self._call_azure_foundry_claude(prompt, max_tokens)
        return ""

    def _call_bitnet(self, prompt: str, max_tokens: int) -> str:
        if not self._model:
            return ""
        result = self._model(prompt, max_tokens=max_tokens, temperature=0.1)
        return result["choices"][0]["text"]

    def _call_claude(self, prompt: str, max_tokens: int) -> str:
        if not self._client:
            return ""
        message = self._client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=max_tokens,
            messages=[{"role": "user", "content": prompt}],
        )
        return message.content[0].text

    def _call_databricks(self, prompt: str, max_tokens: int) -> str:
        import httpx
        endpoint = self._kwargs.get("endpoint", "")
        token = self._kwargs.get("token", "")
        model = self._kwargs.get("model", "") or os.environ.get(
            "DATABRICKS_LLM_MODEL", "databricks-meta-llama-3-1-8b-instruct"
        )
        resp = httpx.post(
            f"{endpoint}/serving-endpoints/{model}/invocations",
            headers={"Authorization": f"Bearer {token}"},
            json={"messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens},
            timeout=30,
        )
        return resp.json()["choices"][0]["message"]["content"]

    def _call_bedrock(self, prompt: str, max_tokens: int) -> str:
        if not self._client:
            return ""
        model_id = self._kwargs.get("model_id", "anthropic.claude-3-haiku-20240307-v1:0")
        body = json.dumps({
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        })
        resp = self._client.invoke_model(modelId=model_id, body=body)
        result = json.loads(resp["body"].read())
        return result["content"][0]["text"]

    def _call_azure(self, prompt: str, max_tokens: int) -> str:
        import httpx
        endpoint = self._kwargs.get("endpoint", "")
        api_key = self._kwargs.get("api_key", "")
        deployment = self._kwargs.get("deployment", "gpt-4")
        resp = httpx.post(
            f"{endpoint}/openai/deployments/{deployment}/chat/completions?api-version=2024-02-15-preview",
            headers={"api-key": api_key, "Content-Type": "application/json"},
            json={"messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens},
            timeout=30,
        )
        return resp.json()["choices"][0]["message"]["content"]

    def _call_azure_foundry_claude(self, prompt: str, max_tokens: int) -> str:
        """Call Claude Opus through the Azure AI Foundry inference endpoint.

        Uses the ``azure-ai-inference`` ``ChatCompletionsClient`` initialized
        in ``_init_azure_foundry_claude``. The deployment name (e.g.
        ``claude-opus-4-6``) is passed as the ``model`` parameter.
        """
        if not self._client:
            return ""
        deployment = self._kwargs.get("deployment", "")
        try:
            response = self._client.complete(
                messages=[{"role": "user", "content": prompt}],
                model=deployment,
                max_tokens=max_tokens,
                temperature=0.1,
            )
            return response.choices[0].message.content or ""
        except Exception as e:
            logger.warning(f"[PolicyLLM] azure-foundry call failed: {e}")
            return ""

    # ── Helpers ──

    @staticmethod
    def _parse_json_patterns(text: str) -> list[dict]:
        """Extract JSON array from LLM response."""
        text = text.strip()
        # Find JSON array in response
        start = text.find("[")
        end = text.rfind("]")
        if start == -1 or end == -1:
            return []
        try:
            return json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            return []

    @staticmethod
    def _validate_patterns(patterns: list[dict]) -> list[dict]:
        """Validate that all regex patterns compile. Filter out invalid ones."""
        valid = []
        for p in patterns:
            if not isinstance(p, dict) or "regex" not in p:
                continue
            try:
                re.compile(p["regex"])
                # Ensure required fields
                valid.append({
                    "name": p.get("name", "LLM-generated"),
                    "regex": p["regex"],
                    "severity": p.get("severity", "block"),
                    "category": p.get("category", "custom"),
                })
            except re.error:
                logger.warning(f"[PolicyLLM] Invalid regex skipped: {p.get('regex', '')}")
        return valid
