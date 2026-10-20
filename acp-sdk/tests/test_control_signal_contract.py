"""Contract test — every control's declared `signal_pattern` matches its source.

Added v0.4.3 in response to a code review that found 5 controls with no
explicit signal channel. The fix added a `signal_pattern` field to
`ControlMeta` (declarative metadata) and emits to Q32 ProvenanceMarker
and Q33 SemanticRateLimiter (the two controls that genuinely had no
governance signal). This test then locks the contract: a control whose
metadata declares ``("raise", "emit_warn")`` must actually have a
``raise XxxViolation(...)`` AND a ``"event": "control_fired"`` log
emit somewhere in its source file. Drift is caught at CI time.

The test is deliberately grep-flavoured rather than AST-based — the
markers we care about are textual conventions (the structured-extra
dict literal, the typed exception class names) and a regex over source
is faster + more legible than an AST walk that would have to handle
class scoping, decorators, and conditional branches.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from acp.controls._meta import CONTROL_REGISTRY, SIGNAL_CHANNELS

# Each control's source file. Hardcoded because the class_name → file
# mapping isn't 1-to-1 (Q3 PromptRegistry → versioning.py;
# Q21 StateManager → disaster_recovery.py).
_CONTROLS_DIR = Path(__file__).resolve().parents[1] / "acp" / "controls"

_FILE_FOR: dict[str, str] = {
    "Q1":  "loop_guard.py",
    "Q2":  "policy_engine.py",
    "Q3":  "versioning.py",
    "Q4":  "tracing.py",
    "Q5":  "saga.py",
    "Q6":  "autonomy.py",
    "Q7":  "quality.py",
    "Q8":  "security.py",
    "Q9":  "determinism.py",
    "Q10": "drift.py",
    "Q11": "cost.py",
    "Q12": "feedback.py",
    "Q13": "compliance.py",
    "Q14": "fairness.py",
    "Q15": "explainability.py",
    "Q16": "dependency.py",
    "Q17": "experiment.py",
    "Q18": "tenant.py",
    "Q19": "consent.py",
    "Q20": "agent_auth.py",
    "Q21": "disaster_recovery.py",
    "Q22": "sla.py",
    "Q23": "redteam.py",
    "Q24": "orchestration.py",
    "Q25": "pii_scanner.py",
    "Q26": "data_residency.py",
    "Q27": "incident_manager.py",
    "Q28": "hallucination_guard.py",
    "Q29": "injection_firewall.py",
    "Q30": "tool_permissions.py",
    "Q31": "memory_governance.py",
    "Q32": "provenance.py",
    "Q33": "rate_limiter.py",
    "Q34": "confidentiality.py",
    "Q35": "data_flow.py",
    "Q36": "mcp_trust.py",
    "Q37": "infra_guard.py",
}


# Match `raise SomeCapitalizedException(...)` allowing any
# Capitalized\w* identifier — covers all suffixes used in the codebase
# (Violation, Error, Required, Block, Triggered, Failed, Denied,
# CredentialInjection, SecurityGate, DataResidencyException, etc.).
_RAISE_RE = re.compile(r"\braise\s+[A-Z]\w+\(")
_EMIT_WARN_MARKER = '"event": "control_fired"'
_EMIT_INFO_MARKER = '"event": "control_action"'


def test_every_signal_pattern_value_is_known():
    """Every channel name in any control's signal_pattern must be in
    the declared SIGNAL_CHANNELS set. Catches typos like 'emit_warm'."""
    for q, meta in CONTROL_REGISTRY.items():
        if not meta.signal_pattern:
            continue  # undeclared, separate test below
        for channel in meta.signal_pattern:
            assert channel in SIGNAL_CHANNELS, (
                f"{q} signal_pattern contains unknown channel "
                f"{channel!r}; allowed: {sorted(SIGNAL_CHANNELS)}"
            )


def test_passive_is_not_combined():
    """`passive` is a standalone declaration — combining it with any
    other channel is incoherent (a control either has signals or
    doesn't). Catches an easy mis-classification."""
    for q, meta in CONTROL_REGISTRY.items():
        if "passive" in meta.signal_pattern and len(meta.signal_pattern) > 1:
            pytest.fail(
                f"{q} declared 'passive' alongside other channels "
                f"{meta.signal_pattern}; pick one"
            )


def test_every_control_declares_a_signal_pattern():
    """Migration completeness check — every control in the registry
    must declare its signal pattern. Empty tuple = TODO. Surfacing
    these here so a new contributor can't add a control without
    declaring the channel.
    """
    missing = [q for q, meta in CONTROL_REGISTRY.items() if not meta.signal_pattern]
    assert not missing, (
        f"{len(missing)} control(s) have no signal_pattern declared: "
        f"{missing}. Pick from: {sorted(SIGNAL_CHANNELS)} "
        f"(see _meta.py module docstring for the convention)"
    )


@pytest.mark.parametrize("q", sorted(_FILE_FOR.keys(), key=lambda x: int(x[1:])))
def test_signal_pattern_matches_source(q):
    """For each control, assert the declared pattern matches the
    actual file contents. The strict claim is *containment*: declared
    'raise' means the file MUST have at least one `raise X(`; declared
    'emit_warn' means the file MUST have ``"event": "control_fired"``
    somewhere; etc. We DON'T forbid extra channels the source happens
    to use beyond what's declared — controls evolve and adding a
    log call shouldn't break this test as long as the registry stays
    in sync.

    `passive` is the exception: if declared, the file MUST NOT contain
    raises or emits (otherwise the declaration is a lie).
    """
    meta = CONTROL_REGISTRY.get(q)
    if meta is None:
        pytest.skip(f"{q}: not in registry")
    if not meta.signal_pattern:
        pytest.skip(f"{q}: signal_pattern undeclared")

    path = _CONTROLS_DIR / _FILE_FOR[q]
    if not path.exists():
        pytest.skip(f"{q}: file {path.name} not found")
    src = path.read_text(encoding="utf-8")

    has_raise = bool(_RAISE_RE.search(src))
    has_emit_warn = _EMIT_WARN_MARKER in src
    has_emit_info = _EMIT_INFO_MARKER in src

    if "passive" in meta.signal_pattern:
        assert not has_raise, (
            f"{q} declared 'passive' but {path.name} contains a "
            f"`raise X(` somewhere — registry is wrong, or remove the raise"
        )
        assert not has_emit_warn, (
            f"{q} declared 'passive' but {path.name} contains "
            f'{_EMIT_WARN_MARKER!r} — registry is wrong, or remove the emit'
        )
        assert not has_emit_info, (
            f"{q} declared 'passive' but {path.name} contains "
            f'{_EMIT_INFO_MARKER!r} — registry is wrong, or remove the emit'
        )
        return

    if "raise" in meta.signal_pattern:
        assert has_raise, (
            f"{q} declared 'raise' but {path.name} has no "
            f"`raise X(` pattern. Either add the raise, or remove "
            f"'raise' from the registry's signal_pattern."
        )
    if "emit_warn" in meta.signal_pattern:
        assert has_emit_warn, (
            f"{q} declared 'emit_warn' but {path.name} has no "
            f'{_EMIT_WARN_MARKER!r} extra. Either add the structured '
            f"log, or remove 'emit_warn' from the registry's "
            f"signal_pattern."
        )
    if "emit_info" in meta.signal_pattern:
        assert has_emit_info, (
            f"{q} declared 'emit_info' but {path.name} has no "
            f'{_EMIT_INFO_MARKER!r} extra. Either add the structured '
            f"log, or remove 'emit_info' from the registry's "
            f"signal_pattern."
        )
