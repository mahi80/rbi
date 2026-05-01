"""Structured evidence chain — the spine of every agent decision.

Every agent verdict produces one of these. Stored to WORM audit log.
Auditors / regulators / SOC analysts read these to understand 'why did
the agent decide what it decided'.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


Verdict = Literal["benign", "suspicious", "malicious", "uncertain"]
Weight = Literal["low", "medium", "high"]
ActionType = Literal[
    "allow",
    "monitor",
    "challenge",
    "throttle",
    "block",
    "isolate",
    "escalate",
    "notify_user",
    "lock_account",
    "revoke_sessions",
    "kill_process",
    "quarantine_file",
    "trigger_self_heal",
    "escalate_to_fraud_team",
    "hold",
    "redact",
    "block_export",
    "quarantine_message",
    "recall_message",
    "force_logout",
    "rotate_credential",
    "escalate_to_hr",
    "snapshot_forensic",
]


class EvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    signal: str
    weight: Weight
    raw_data: dict = Field(default_factory=dict)
    observed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ReasoningStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step: int
    action: str
    observation: str
    conclusion: Optional[str] = None


class RecommendedAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_type: ActionType
    target: str
    reasoning: str
    requires_hitl: bool
    confidence: float = Field(ge=0.0, le=1.0)


class EvidenceChain(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alert_id: str
    investigated_by: str
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = None
    verdict: Verdict
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    reasoning: list[ReasoningStep] = Field(default_factory=list)
    recommended_actions: list[RecommendedAction] = Field(default_factory=list)
    specialist_invocations: list[str] = Field(default_factory=list)
    metadata: dict = Field(default_factory=dict)
    integrity_hash: Optional[str] = None

    def finalize(self) -> "EvidenceChain":
        if self.completed_at is None:
            self.completed_at = datetime.now(timezone.utc)
        return self
