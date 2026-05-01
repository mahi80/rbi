"""LLM client abstraction.

Hostable backends (Bedrock + PrivateLink, Azure OpenAI private endpoint,
self-hosted Llama/Qwen) get adapter classes here later. For the walking
skeleton we ship two:

  - AnthropicClient: real Anthropic SDK, requires ANTHROPIC_API_KEY.
  - MockClient: deterministic canned responses, used when no API key is
    set so the demo runs offline.

Important: no community multi-provider library (LiteLLM-class). Per the
plan, each provider gets its own thin internal wrapper to keep the
supply-chain surface small.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class LLMResponse:
    text: str
    model: str
    input_tokens: int
    output_tokens: int


class LLMClient:
    name: str = "abstract"
    model: str = "abstract"

    def complete(self, system: str, user: str, max_tokens: int = 2048) -> LLMResponse:
        raise NotImplementedError


class AnthropicClient(LLMClient):
    name = "anthropic"

    def __init__(self, model: str = "claude-sonnet-4-6"):
        from anthropic import Anthropic  # imported lazily

        self._client = Anthropic()
        self.model = model

    def complete(self, system: str, user: str, max_tokens: int = 2048) -> LLMResponse:
        msg = self._client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        text = "".join(
            block.text for block in msg.content if getattr(block, "type", None) == "text"
        )
        return LLMResponse(
            text=text,
            model=self.model,
            input_tokens=msg.usage.input_tokens,
            output_tokens=msg.usage.output_tokens,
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
                    "etc/passwd", "$(", "`whoami`", "; cat", "exec(",
                ] if s in u
            )
            # Pick up tool-reported primitive count
            m = re.search(r'"primitive_count":\s*(\d+)', u)
            if m:
                attack_signals += int(m.group(1))
            if "ip_reputation" in u and "known_malicious" in u:
                attack_signals += 2
            if attack_signals >= 3:
                return _json({
                    "verdict": "malicious",
                    "confidence": 0.93,
                    "summary": "Confirmed attack: payload contains exploit primitives, IP has prior abuse.",
                    "actions": [
                        {"type": "block", "target": "source_ip", "hitl": True, "confidence": 0.93},
                    ],
                })
            if attack_signals >= 1:
                return _json({
                    "verdict": "suspicious",
                    "confidence": 0.65,
                    "summary": "Attack primitives observed without strong corroboration; could be scanner or real attempt.",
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


def get_client(prefer: Optional[str] = None) -> LLMClient:
    """Return the best available client. MockClient if no creds."""
    pref = (prefer or os.environ.get("LLM_BACKEND", "auto")).lower()
    if pref == "mock":
        return MockClient()
    if pref in ("anthropic", "auto") and os.environ.get("ANTHROPIC_API_KEY"):
        try:
            return AnthropicClient()
        except Exception:
            return MockClient()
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
