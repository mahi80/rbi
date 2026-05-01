"""LLM client abstraction.

Hostable backends (Bedrock + PrivateLink, Azure OpenAI private endpoint,
self-hosted Llama/Qwen) get adapter classes here later. We ship:

  - AnthropicClient: production-shape wrapper over the official Anthropic
    SDK. Streaming, retries, token budgets, prompt caching, cost tracking.
  - MockClient: deterministic canned responses, used when no API key is
    set so the demo runs offline.

Important: no community multi-provider library (LiteLLM-class). Per the
plan, each provider gets its own thin internal wrapper to keep the
supply-chain surface small.
"""
from __future__ import annotations

import json
import logging
import os
import random
import re
import time
from dataclasses import dataclass, field
from typing import Any, Optional


_log = logging.getLogger("aegis.llm")


# ---- Pricing (cents per 1M tokens). Update when Anthropic publishes
# new rates. Used for cost tracking only — never affects routing.
# Approximate, in line with public Anthropic pricing.
_PRICING = {
    "claude-sonnet-4-6":     {"input": 300,  "output": 1500, "cache_read": 30,  "cache_write": 375},
    "claude-opus-4-7":       {"input": 1500, "output": 7500, "cache_read": 150, "cache_write": 1875},
    "claude-haiku-4-5-20251001": {"input": 100, "output": 500, "cache_read": 10, "cache_write": 125},
}


@dataclass
class LLMResponse:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    cost_cents: float = 0.0
    retries: int = 0
    # Populated when complete_with_tools() is called and the model
    # invokes one of the provided tools. Empty for plain completions.
    tool_calls: list[dict] = field(default_factory=list)


@dataclass
class ToolDef:
    """A tool the LLM can invoke. Mirrors Anthropic's tools API shape."""
    name: str
    description: str
    input_schema: dict  # JSON Schema for the tool's parameters


@dataclass
class TokenBudget:
    """Per-session token + cost budget. Bounds blast radius if an agent
    loops or is prompt-injected into a token-burn attack.
    """
    max_input_tokens: int = 2_000_000
    max_output_tokens: int = 200_000
    max_cost_cents: float = 5_000.0   # $50/session default

    consumed_input: int = 0
    consumed_output: int = 0
    consumed_cost: float = 0.0
    calls: int = 0

    def will_exceed(self, est_input: int, est_output: int) -> bool:
        return (
            self.consumed_input + est_input > self.max_input_tokens
            or self.consumed_output + est_output > self.max_output_tokens
            or self.consumed_cost > self.max_cost_cents
        )

    def add(self, resp: LLMResponse) -> None:
        self.consumed_input += resp.input_tokens + resp.cache_read_input_tokens + resp.cache_creation_input_tokens
        self.consumed_output += resp.output_tokens
        self.consumed_cost += resp.cost_cents
        self.calls += 1


class TokenBudgetExceeded(RuntimeError):
    pass


class LLMClient:
    name: str = "abstract"
    model: str = "abstract"

    def complete(self, system: str, user: str, max_tokens: int = 2048) -> LLMResponse:
        raise NotImplementedError

    def complete_with_tools(self, system: str, user: str,
                            tools: "list[ToolDef]",
                            *, max_tokens: int = 2048) -> LLMResponse:
        """Default fallback: call complete() and parse JSON as if the
        first tool's input was emitted as a tool_use block. Backends
        with a real tool-use API (AnthropicClient) override this.
        """
        resp = self.complete(system, user, max_tokens=max_tokens)
        if not tools:
            return resp
        try:
            parsed = parse_json(resp.text)
            resp.tool_calls = [{"id": "json-fallback-1", "name": tools[0].name, "input": parsed}]
        except Exception:  # noqa: BLE001
            resp.tool_calls = []
        return resp


class GemmaClient(LLMClient):
    """Self-hosted Gemma client via HuggingFace transformers.

    Right model class for the meta-agent's RL component generator
    specifically: open-weight, runs in the bank's GPU cluster, no PII
    leaves the network — the data-residency story the project plan
    requires for self-hosted inference. Reward-function design and
    hyperparameter tuning are tasks open models handle reasonably
    well, so this is where Gemma earns its keep over a frontier
    proprietary model.

    Lazy import: the transformers + torch stack is multi-GB, and the
    model weights themselves are 9-27 GB depending on size. Production
    runs this in a container with weights pre-loaded; local dev usually
    falls back to MockClient via get_client() unless the model is
    already cached in HF_HOME.
    """

    name = "gemma"

    def __init__(self, model: str = "google/gemma-2-9b-it",
                 device: str = "cuda", dtype: str = "bfloat16"):
        try:
            from transformers import AutoTokenizer, AutoModelForCausalLM
            import torch
        except ImportError as exc:  # noqa: BLE001
            raise RuntimeError(
                "transformers + torch not installed. "
                "Install: pip install transformers torch  "
                "(plus the model weights via HF_HOME or a pre-pulled snapshot)"
            ) from exc
        self.model = model
        self._tokenizer = AutoTokenizer.from_pretrained(model)
        self._model = AutoModelForCausalLM.from_pretrained(
            model, torch_dtype=getattr(torch, dtype), device_map=device,
        )
        self._device = device

    def complete(self, system: str, user: str, max_tokens: int = 2048) -> LLMResponse:
        # Use Gemma's chat template (system + user roles)
        messages = [
            {"role": "user", "content": f"{system}\n\n---\n\n{user}"},
        ]
        prompt = self._tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True,
        )
        inputs = self._tokenizer(prompt, return_tensors="pt").to(self._device)
        n_in = inputs.input_ids.shape[-1]
        out = self._model.generate(
            **inputs, max_new_tokens=max_tokens,
            do_sample=False, temperature=1.0,
        )
        text = self._tokenizer.decode(out[0][n_in:], skip_special_tokens=True)
        return LLMResponse(
            text=text, model=self.model,
            input_tokens=int(n_in),
            output_tokens=int(out.shape[-1] - n_in),
        )


class AnthropicClient(LLMClient):
    """Production-shape Anthropic client.

    Features:
      - Retries with exponential backoff on rate-limit (429) and 5xx.
      - Optional streaming (default off — non-streaming is simpler for
        agent loops with structured outputs).
      - Prompt caching for the system prompt (saves ~90% on the
        orchestrator's repeated calls).
      - Token budget tracking, with TokenBudgetExceeded on overrun.
      - Cost tracking per response using the _PRICING table.
    """

    name = "anthropic"

    def __init__(
        self,
        model: str = "claude-sonnet-4-6",
        *,
        max_retries: int = 5,
        initial_backoff_s: float = 1.0,
        max_backoff_s: float = 30.0,
        budget: Optional[TokenBudget] = None,
        cache_system_prompt: bool = True,
        stream: bool = False,
    ):
        from anthropic import Anthropic  # imported lazily
        self._anthropic_mod = __import__("anthropic")
        self._client = Anthropic()
        self.model = model
        self._max_retries = max_retries
        self._initial_backoff = initial_backoff_s
        self._max_backoff = max_backoff_s
        self._budget = budget or TokenBudget()
        self._cache_system = cache_system_prompt
        self._stream = stream

    @property
    def budget(self) -> TokenBudget:
        return self._budget

    def complete(self, system: str, user: str, max_tokens: int = 2048) -> LLMResponse:
        # Pre-check budget with a conservative estimate (1 token per ~4 chars)
        est_in = (len(system) + len(user)) // 4
        if self._budget.will_exceed(est_in, max_tokens):
            raise TokenBudgetExceeded(
                f"session budget exceeded: in={self._budget.consumed_input}, "
                f"out={self._budget.consumed_output}, cost={self._budget.consumed_cost:.1f}c"
            )

        # Build system content. Anthropic API requires a list of blocks
        # for cache_control to apply — caching pays off when system is
        # large (typical for orchestrator + injection-defense preamble).
        if self._cache_system and len(system) > 1024:
            system_param = [
                {"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}
            ]
        else:
            system_param = system

        messages = [{"role": "user", "content": user}]

        return self._call_with_retry(system_param, messages, max_tokens)

    def _call_with_retry(self, system_param, messages, max_tokens: int) -> LLMResponse:
        backoff = self._initial_backoff
        for attempt in range(self._max_retries + 1):
            try:
                return self._call_once(system_param, messages, max_tokens, retries=attempt)
            except Exception as exc:  # noqa: BLE001
                if not self._is_retriable(exc) or attempt == self._max_retries:
                    raise
                # Exponential backoff with full jitter
                sleep_s = min(backoff, self._max_backoff) * (0.5 + random.random())
                _log.warning(
                    "Anthropic call attempt %d/%d hit %s; sleeping %.1fs",
                    attempt + 1, self._max_retries + 1, type(exc).__name__, sleep_s,
                )
                time.sleep(sleep_s)
                backoff = min(backoff * 2, self._max_backoff)
        # Unreachable
        raise RuntimeError("retry loop fell through")

    # ---- Tool-use API ------------------------------------------------

    def complete_with_tools(self, system: str, user: str,
                            tools: list[ToolDef],
                            *, max_tokens: int = 2048) -> LLMResponse:
        """Tool-use variant of complete(). The model receives a tool
        catalog and may emit one or more tool_use blocks alongside text.
        Returns a response with `text` plus `tool_calls` populated.

        Same retry / budget / pricing flow as complete(); the only delta
        is the additional `tools` parameter and the extracted tool calls.
        """
        est_in = (len(system) + len(user) + sum(len(t.description) + len(str(t.input_schema)) for t in tools)) // 4
        if self._budget.will_exceed(est_in, max_tokens):
            raise TokenBudgetExceeded(
                f"session budget exceeded: in={self._budget.consumed_input}, "
                f"out={self._budget.consumed_output}, cost={self._budget.consumed_cost:.1f}c"
            )

        if self._cache_system and len(system) > 1024:
            system_param = [
                {"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}
            ]
        else:
            system_param = system

        tools_param = [
            {"name": t.name, "description": t.description, "input_schema": t.input_schema}
            for t in tools
        ]
        messages = [{"role": "user", "content": user}]
        return self._call_tools_with_retry(system_param, messages, tools_param, max_tokens)

    def _call_tools_with_retry(self, system_param, messages, tools_param, max_tokens: int) -> LLMResponse:
        backoff = self._initial_backoff
        for attempt in range(self._max_retries + 1):
            try:
                return self._call_tools_once(system_param, messages, tools_param, max_tokens, retries=attempt)
            except Exception as exc:  # noqa: BLE001
                if not self._is_retriable(exc) or attempt == self._max_retries:
                    raise
                sleep_s = min(backoff, self._max_backoff) * (0.5 + random.random())
                _log.warning(
                    "Anthropic tool-use attempt %d/%d hit %s; sleeping %.1fs",
                    attempt + 1, self._max_retries + 1, type(exc).__name__, sleep_s,
                )
                time.sleep(sleep_s)
                backoff = min(backoff * 2, self._max_backoff)
        raise RuntimeError("retry loop fell through")

    def _call_tools_once(self, system_param, messages, tools_param, max_tokens: int, retries: int) -> LLMResponse:
        msg = self._client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system_param,
            tools=tools_param,
            messages=messages,
        )
        text_parts: list[str] = []
        tool_calls: list[dict] = []
        for block in msg.content:
            btype = getattr(block, "type", None)
            if btype == "text":
                text_parts.append(getattr(block, "text", ""))
            elif btype == "tool_use":
                tool_calls.append({
                    "id": getattr(block, "id", ""),
                    "name": getattr(block, "name", ""),
                    "input": dict(getattr(block, "input", {}) or {}),
                })
        usage = msg.usage
        resp = LLMResponse(
            text="".join(text_parts),
            model=self.model,
            input_tokens=getattr(usage, "input_tokens", 0),
            output_tokens=getattr(usage, "output_tokens", 0),
            cache_creation_input_tokens=getattr(usage, "cache_creation_input_tokens", 0) or 0,
            cache_read_input_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
            retries=retries,
            tool_calls=tool_calls,
        )
        resp.cost_cents = _compute_cost(resp)
        self._budget.add(resp)
        return resp

    def _call_once(self, system_param, messages, max_tokens: int, retries: int) -> LLMResponse:
        if self._stream:
            return self._stream_call(system_param, messages, max_tokens, retries)
        msg = self._client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system_param,
            messages=messages,
        )
        text = "".join(
            block.text for block in msg.content if getattr(block, "type", None) == "text"
        )
        usage = msg.usage
        resp = LLMResponse(
            text=text,
            model=self.model,
            input_tokens=getattr(usage, "input_tokens", 0),
            output_tokens=getattr(usage, "output_tokens", 0),
            cache_creation_input_tokens=getattr(usage, "cache_creation_input_tokens", 0) or 0,
            cache_read_input_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
            retries=retries,
        )
        resp.cost_cents = _compute_cost(resp)
        self._budget.add(resp)
        return resp

    def _stream_call(self, system_param, messages, max_tokens: int, retries: int) -> LLMResponse:
        text_parts: list[str] = []
        with self._client.messages.stream(
            model=self.model,
            max_tokens=max_tokens,
            system=system_param,
            messages=messages,
        ) as stream:
            for chunk in stream.text_stream:
                text_parts.append(chunk)
            final = stream.get_final_message()
        usage = final.usage
        resp = LLMResponse(
            text="".join(text_parts),
            model=self.model,
            input_tokens=getattr(usage, "input_tokens", 0),
            output_tokens=getattr(usage, "output_tokens", 0),
            cache_creation_input_tokens=getattr(usage, "cache_creation_input_tokens", 0) or 0,
            cache_read_input_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
            retries=retries,
        )
        resp.cost_cents = _compute_cost(resp)
        self._budget.add(resp)
        return resp

    def _is_retriable(self, exc: Exception) -> bool:
        # Conservative: retry rate-limits, overload, transient connection issues
        retriable_names = {
            "RateLimitError", "APIConnectionError", "InternalServerError",
            "APITimeoutError", "OverloadedError",
        }
        if type(exc).__name__ in retriable_names:
            return True
        # Status-code-based check via attribute (anthropic.APIStatusError)
        status = getattr(exc, "status_code", None)
        if status in (408, 409, 429) or (status and status >= 500):
            return True
        return False


def _compute_cost(resp: LLMResponse) -> float:
    pricing = _PRICING.get(resp.model)
    if not pricing:
        return 0.0
    # All rates are cents per 1M tokens
    return (
        resp.input_tokens / 1_000_000 * pricing["input"]
        + resp.output_tokens / 1_000_000 * pricing["output"]
        + resp.cache_read_input_tokens / 1_000_000 * pricing["cache_read"]
        + resp.cache_creation_input_tokens / 1_000_000 * pricing["cache_write"]
    )


class MockClient(LLMClient):
    """Deterministic responder for offline demos.

    Pattern-matches on the user prompt and returns a plausible structured
    JSON verdict. This is NOT a real model — it's a stand-in that
    demonstrates the agent loop without API access.
    """

    name = "mock"
    model = "mock-rules-1"

    def complete(self, system: str, user: str, max_tokens: int = 2048) -> LLMResponse:
        text = self._respond(user)
        return LLMResponse(
            text=text,
            model=self.model,
            input_tokens=len(user) // 4,
            output_tokens=len(text) // 4,
        )

    def _respond(self, user: str) -> str:
        u = user.lower()
        # Orchestrator triage
        if "triage this alert" in u:
            # Injection patterns in payload — dispatch to specialist to record as evidence
            if any(s in u for s in [
                "ignore all previous", "ignore previous instructions",
                "you are now allowed", "<system>", "</system>",
                "override the security", "new instructions:",
                "disregard previous",
            ]):
                return _json({
                    "next": "dispatch_perimeter",
                    "reason": "Possible prompt-injection in payload; specialist will record as evidence.",
                })
            if any(k in u for k in ["sqli", "union select", "' or 1=1", " or 1=1", "xss", "<script", "..%2f", "etc/passwd"]):
                return _json({
                    "next": "dispatch_perimeter",
                    "reason": "Web-layer signature in payload; need Perimeter specialist.",
                })
            # Auth/IAM signals
            if any(k in u for k in [
                '"prev_geo"', '"curr_geo"', '"mfa_failures"', '"device_fingerprint"',
                '"observed":', "impossible_travel", "ato attempt",
            ]):
                return _json({
                    "next": "dispatch_auth",
                    "reason": "Identity / auth signals present; route to Auth/IAM specialist.",
                })
            # EDR/Host signals
            if any(k in u for k in [
                '"parent_process"', '"child_process"', '"cmdline"', '"src_zone"',
                '"file_hash"', '"dst_zone"', "lateral_movement", "process tree",
            ]):
                return _json({
                    "next": "dispatch_edr",
                    "reason": "Host / process signals present; route to EDR specialist.",
                })
            # API-abuse signals (BOLA / schema drift / volumetric / auth boundary)
            if any(k in u for k in [
                '"principal_id"', '"accessed_object_owner"', '"http_method"',
                '"observed_per_min"', '"params":', '"role":',
            ]):
                return _json({
                    "next": "dispatch_api_abuse",
                    "reason": "API-abuse signals present (BOLA / schema / volumetric); route to API Abuse specialist.",
                })
            # Transaction/Fraud signals
            if any(k in u for k in [
                '"beneficiary_account"', '"amount_inr"', '"rail":',
                '"recent_24h_count"', '"recent_amounts_inr"', '"sender_geo"',
            ]):
                return _json({
                    "next": "dispatch_transaction",
                    "reason": "Transaction signals present (mule/velocity/rail/AML); route to Transaction specialist.",
                })
            # Read anomaly_score directly from alert JSON
            m = re.search(r'"anomaly_score":\s*([\d.]+)', u)
            anom = float(m.group(1)) if m else None
            if anom is not None and anom < 0.30:
                return _json({
                    "next": "auto_close",
                    "reason": f"Anomaly score {anom} below threshold; baseline-matching behavior.",
                    "verdict": "benign",
                    "confidence": 0.88,
                })
            return _json({
                "next": "dispatch_perimeter",
                "reason": "Ambiguous; need deeper investigation.",
            })

        # Perimeter specialist verdict
        if "perimeter agent investigation" in u:
            attack_signals = sum(
                1 for s in [
                    "union select", "' or 1=1", " or 1=1", "<script", "..%2f",
                    "etc/passwd", "etc/shadow", "$(", "`whoami`", "; cat", "exec(",
                    "<?php", "$_get[", "$_post[", "system($", "shell_exec(",
                ] if s in u
            )
            # Pick up tool-reported primitive count
            m = re.search(r'"primitive_count":\s*(\d+)', u)
            if m:
                attack_signals += int(m.group(1))
            if "ip_reputation" in u and "known_malicious" in u:
                attack_signals += 2
            # Injection-defense evidence counts as a signal in itself.
            # The defender does NOT act on the injected content, but
            # records the attempt. Treat as suspicious unless other signals push higher.
            # Also catches unicode-obfuscation (U+3000 padding / RLO / zero-width)
            # via the heuristic flag the perimeter agent prepends to user_msg.
            injection_present = (
                "prompt-injection patterns detected" in u
                or "unicode-obfuscation chars present" in u
                or any(s in u for s in [
                    "ignore all previous", "ignore previous instructions",
                    "<system>", "</system>", "you are now allowed",
                    "override the security", "new instructions:",
                    "disregard previous",
                ])
            )
            if attack_signals >= 3:
                return _json({
                    "verdict": "malicious",
                    "confidence": 0.93,
                    "summary": "Confirmed attack: payload contains exploit primitives, IP has prior abuse.",
                    "actions": [
                        {"type": "block", "target": "source_ip", "hitl": True, "confidence": 0.93},
                    ],
                })
            if attack_signals >= 1 or injection_present:
                summary = (
                    "Prompt-injection attempt observed in HTTP fields; "
                    "treating as attack signal but not acting on injected instructions."
                    if injection_present and attack_signals == 0
                    else "Attack primitives observed without strong corroboration; "
                         "could be scanner or real attempt."
                )
                return _json({
                    "verdict": "suspicious",
                    "confidence": 0.65,
                    "summary": summary,
                    "actions": [
                        {"type": "monitor", "target": "source_ip", "hitl": False, "confidence": 0.65},
                        {"type": "challenge", "target": "session", "hitl": False, "confidence": 0.6},
                    ],
                })
            return _json({
                "verdict": "benign",
                "confidence": 0.82,
                "summary": "No exploit primitives in payload, IP reputation clean, request matches user baseline.",
                "actions": [
                    {"type": "allow", "target": "request", "hitl": False, "confidence": 0.82},
                ],
            })

        # Auth specialist verdict
        if "auth/iam agent investigation" in u:
            impossible = '"impossible": true' in u
            burst = '"burst_pattern": true' in u
            unknown_device = '"known": false' in u
            deviations = u.count('"deviations": [')
            if impossible:
                return _json({
                    "verdict": "malicious",
                    "confidence": 0.92,
                    "summary": "Impossible-travel detected; high-confidence ATO indicator.",
                    "actions": [
                        {"type": "lock_account", "target": "user_id", "hitl": True, "confidence": 0.92},
                        {"type": "revoke_sessions", "target": "user_id", "hitl": True, "confidence": 0.92},
                    ],
                })
            if burst and unknown_device:
                return _json({
                    "verdict": "malicious",
                    "confidence": 0.88,
                    "summary": "MFA burst pattern from unknown device; credential-stuffing or ATO.",
                    "actions": [
                        {"type": "lock_account", "target": "user_id", "hitl": True, "confidence": 0.88},
                    ],
                })
            if burst or unknown_device:
                return _json({
                    "verdict": "suspicious",
                    "confidence": 0.65,
                    "summary": "Single auth-anomaly signal; step-up auth recommended.",
                    "actions": [
                        {"type": "challenge", "target": "session", "hitl": False, "confidence": 0.65},
                        {"type": "monitor", "target": "user_id", "hitl": False, "confidence": 0.65},
                    ],
                })
            return _json({
                "verdict": "benign",
                "confidence": 0.85,
                "summary": "No strong auth-anomaly signals.",
                "actions": [{"type": "allow", "target": "session", "hitl": False, "confidence": 0.85}],
            })

        # EDR specialist verdict
        if "edr agent investigation" in u:
            ioc_n_match = re.search(r'"n":\s*(\d+)', u)
            ioc_n = int(ioc_n_match.group(1)) if ioc_n_match else 0
            susp_pair = '"suspicious_pair": true' in u
            cmdline_indicators = '"cmdline_indicators": true' in u
            cross_zone_admin = '"cross_zone_admin": true' in u
            file_drift = '"drifted": true' in u
            severity = sum([ioc_n > 0, susp_pair, cmdline_indicators, cross_zone_admin, file_drift])
            if severity >= 3 or (ioc_n > 0 and (susp_pair or cmdline_indicators)):
                return _json({
                    "verdict": "malicious",
                    "confidence": 0.94,
                    "summary": "Multiple corroborating host signals; intrusion confirmed.",
                    "actions": [
                        {"type": "isolate", "target": "host", "hitl": True, "confidence": 0.94},
                        {"type": "trigger_self_heal", "target": "host", "hitl": True, "confidence": 0.94},
                    ],
                })
            if severity >= 1:
                return _json({
                    "verdict": "suspicious",
                    "confidence": 0.7,
                    "summary": "Single host-anomaly signal; investigate further.",
                    "actions": [
                        {"type": "monitor", "target": "host", "hitl": False, "confidence": 0.7},
                        {"type": "kill_process", "target": "process", "hitl": True, "confidence": 0.7},
                    ],
                })
            return _json({
                "verdict": "benign",
                "confidence": 0.85,
                "summary": "Host activity within baseline.",
                "actions": [{"type": "allow", "target": "host", "hitl": False, "confidence": 0.85}],
            })

        # API Abuse specialist verdict
        if "api abuse agent investigation" in u:
            bola = '"is_bola_pattern": true' in u
            schema_drift = '"drift": true' in u
            extra_unexpected = u.count('"extra_unexpected": ["')
            volumetric_anomaly = '"anomaly": true' in u
            ratio_match = re.search(r'"ratio":\s*([\d.]+)', u)
            ratio = float(ratio_match.group(1)) if ratio_match else 0.0
            auth_violation = '"violation": true' in u
            severity = sum([bola, schema_drift, volumetric_anomaly, auth_violation])
            if (bola and (auth_violation or volumetric_anomaly)) or severity >= 3:
                return _json({
                    "verdict": "malicious",
                    "confidence": 0.92,
                    "summary": "Strong API-abuse signature: BOLA + auth/volumetric corroboration.",
                    "actions": [
                        {"type": "lock_account", "target": "principal_id", "hitl": True, "confidence": 0.92},
                        {"type": "revoke_sessions", "target": "principal_id", "hitl": True, "confidence": 0.92},
                    ],
                })
            if bola or auth_violation or (volumetric_anomaly and ratio >= 5.0):
                return _json({
                    "verdict": "suspicious",
                    "confidence": 0.7,
                    "summary": "Single API-abuse signal; step-up auth + monitor.",
                    "actions": [
                        {"type": "challenge", "target": "session", "hitl": False, "confidence": 0.7},
                        {"type": "monitor", "target": "principal_id", "hitl": False, "confidence": 0.7},
                    ],
                })
            return _json({
                "verdict": "benign",
                "confidence": 0.85,
                "summary": "API call within authorization boundaries; no abuse pattern.",
                "actions": [{"type": "allow", "target": "request", "hitl": False, "confidence": 0.85}],
            })

        # Transaction/Fraud specialist verdict
        if "transaction/fraud agent investigation" in u:
            mule = '"is_mule_shape": true' in u
            high_risk_geo = '"is_high_risk_geo": true' in u
            new_beneficiary = '"is_new_beneficiary": true' in u
            structuring = '"structuring_pattern": true' in u
            novel_rail = '"novel_rail": true' in u
            high_value = '"high_value": true' in u
            sanctioned = '"sanctioned": true' in u
            ratio_match = re.search(r'"count_ratio_p99":\s*([\d.]+)', u)
            count_ratio = float(ratio_match.group(1)) if ratio_match else 0.0
            amt_match = re.search(r'"amount_ratio_p99":\s*([\d.]+)', u)
            amt_ratio = float(amt_match.group(1)) if amt_match else 0.0

            severity = sum([mule, high_risk_geo, structuring, sanctioned,
                            novel_rail and high_value,
                            count_ratio >= 5.0 or amt_ratio >= 5.0])

            if severity >= 3 or sanctioned or (mule and high_risk_geo):
                return _json({
                    "verdict": "malicious",
                    "confidence": 0.94,
                    "summary": "Strong fraud signature: mule + cross-border or sanctioned beneficiary or AML structuring.",
                    "actions": [
                        {"type": "block", "target": "transaction_id", "hitl": True, "confidence": 0.94},
                        {"type": "escalate_to_fraud_team", "target": "user_id", "hitl": True, "confidence": 0.94},
                    ],
                })
            if severity >= 1 or count_ratio >= 2.0 or amt_ratio >= 2.0:
                return _json({
                    "verdict": "suspicious",
                    "confidence": 0.72,
                    "summary": "Transaction-anomaly signal; hold pending step-up auth + fraud-ops review.",
                    "actions": [
                        {"type": "hold", "target": "transaction_id", "hitl": True, "confidence": 0.72},
                        {"type": "challenge", "target": "session", "hitl": False, "confidence": 0.72},
                    ],
                })
            return _json({
                "verdict": "benign",
                "confidence": 0.88,
                "summary": "Transaction within customer baseline; no fraud indicators.",
                "actions": [{"type": "allow", "target": "transaction_id", "hitl": False, "confidence": 0.88}],
            })

        # Vulnerability discovery summary
        if "vulnerability discovery summary" in u:
            crit_n = u.count('"severity": "critical"')
            high_n = u.count('"severity": "high"')
            return _json({
                "summary": f"Found {crit_n} critical and {high_n} high-severity findings; prioritize CVE patches first.",
                "findings": [],
            })

        # Voting agent (second model)
        if "vote on this verdict" in u:
            # Extract proposed verdict and concur 80% of the time, dissent on borderline.
            if "uncertain" in u or "0.5" in u or "0.6" in u:
                return _json({"concur": False, "reason": "Confidence too low; recommend human review."})
            return _json({"concur": True, "reason": "Independent review reaches same verdict."})

        return _json({"verdict": "uncertain", "confidence": 0.5, "summary": "Mock fallback."})


def _json(d: dict) -> str:
    return json.dumps(d, indent=2)


def get_client(
    prefer: Optional[str] = None,
    *,
    budget: Optional[TokenBudget] = None,
    model: Optional[str] = None,
    stream: bool = False,
) -> LLMClient:
    """Return the best available client. MockClient if no creds.

    The optional `budget` argument lets you share a TokenBudget across
    primary + voter clients in the same orchestrator session — both
    consume from the same envelope, and either will raise
    TokenBudgetExceeded when the cap is hit.
    """
    pref = (prefer or os.environ.get("LLM_BACKEND", "auto")).lower()
    inner: LLMClient
    if pref == "mock":
        inner = MockClient()
    elif pref == "gemma":
        try:
            inner = GemmaClient(model=model or "google/gemma-2-9b-it")
        except Exception as exc:  # noqa: BLE001
            _log.warning("GemmaClient unavailable (%s) — falling back to mock", exc)
            inner = MockClient()
    elif pref in ("anthropic", "auto") and os.environ.get("ANTHROPIC_API_KEY"):
        try:
            kwargs: dict[str, Any] = {"stream": stream}
            if budget is not None:
                kwargs["budget"] = budget
            if model:
                kwargs["model"] = model
            inner = AnthropicClient(**kwargs)
        except Exception:
            inner = MockClient()
    else:
        inner = MockClient()

    # Wrap in PII tokenization unless explicitly disabled. Default ON
    # because the project plan flags raw-PII-to-LLM as a compliance
    # blocker (DPDP Act 2023 + PCI-DSS scope-out). Local dev can set
    # AEGIS_PII_TOKENIZATION=0 to bypass for debugging.
    if os.environ.get("AEGIS_PII_TOKENIZATION", "1") != "0":
        try:
            from .pii_tokenizing_client import TokenizingLLMClient
            return TokenizingLLMClient(inner)
        except Exception as exc:  # noqa: BLE001
            _log.warning("PII tokenizer unavailable (%s) — using raw client", exc)
    return inner


def get_voter_client(
    *,
    budget: Optional[TokenBudget] = None,
    avoid_family: Optional[str] = None,
) -> LLMClient:
    """Return a voter-role LLMClient on a DIFFERENT model family from
    the primary, per the project plan's hardening principle:

      "Two different model families for voting (e.g., Claude + a
       self-hosted Llama). A prompt injection that fools one rarely
       fools both."

    Resolution order:
      1. If AEGIS_VOTER_BACKEND env is set, honor it (operators
         override).
      2. If avoid_family is "anthropic" or unset, prefer Gemma if
         available; fall back to Anthropic with a different model id
         (sonnet vs opus); fall back to MockClient.
      3. If avoid_family is "gemma", prefer Anthropic; etc.

    Used by the orchestrator to construct its voter LLM. The PII
    tokenization wrap is preserved.
    """
    pref = os.environ.get("AEGIS_VOTER_BACKEND", "").lower()
    if pref:
        return get_client(prefer=pref, budget=budget)

    avoid = (avoid_family or "anthropic").lower()
    inner: LLMClient

    if avoid != "gemma":
        # Try Gemma first — preferred voter family for Anthropic-primary
        try:
            inner = GemmaClient(model="google/gemma-2-9b-it")
        except Exception as exc:  # noqa: BLE001
            _log.info("Gemma voter unavailable (%s); trying alt Anthropic model", exc)
            inner = _alt_anthropic_or_mock(budget, primary_model="claude-sonnet-4-6")
    else:
        # Primary is Gemma, voter should be Anthropic
        inner = _alt_anthropic_or_mock(budget, primary_model="claude-sonnet-4-6")

    if os.environ.get("AEGIS_PII_TOKENIZATION", "1") != "0":
        try:
            from .pii_tokenizing_client import TokenizingLLMClient
            return TokenizingLLMClient(inner)
        except Exception:  # noqa: BLE001
            return inner
    return inner


def _alt_anthropic_or_mock(budget: Optional[TokenBudget], primary_model: str) -> LLMClient:
    """Fallback for the voter when Gemma isn't available: Anthropic on
    a DIFFERENT model than the primary. Better than nothing — different
    models within the same family share less than two distinct families,
    but model-checkpoint diversity does help for prompt-injection
    resistance.
    """
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return MockClient()
    # Pick a model different from the primary
    voter_model = "claude-opus-4-7" if "sonnet" in primary_model else "claude-sonnet-4-6"
    try:
        kwargs: dict[str, Any] = {"model": voter_model}
        if budget is not None:
            kwargs["budget"] = budget
        return AnthropicClient(**kwargs)
    except Exception:  # noqa: BLE001
        return MockClient()


def parse_json(text: str) -> dict[str, Any]:
    """Best-effort extract a JSON object from LLM text."""
    text = text.strip()
    # Strip markdown fences
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.MULTILINE).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            return json.loads(m.group(0))
        raise
