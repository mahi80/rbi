"""Q35 Cross-Agent Data Flow Control — A2A data lineage + taint tracking.

Tracks data flowing between agents in A2A chains. Once data is "tainted"
with PII, restrictions follow it across the entire chain. Enforces
BU-level flow rules and consent requirements.

Usage:
    from acp.controls.data_flow import DataFlowController
    controller = DataFlowController()
    record = controller.track_send("agent_a", "agent_b", ["customer_name"], "CONFIDENTIAL")
    allowed = controller.check_flow("banking", "marketing", ["PII"])  # blocked!
    lineage = controller.get_lineage("trace-123")
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field

logger = logging.getLogger("acp.data_flow")


# Tags that automatically taint data
PII_TAGS = {"PII", "AADHAAR", "PAN", "SSN", "CREDIT_CARD", "EMAIL", "PHONE", "ACCOUNT_NUMBER"}

# Default BU flow rules: (source_bu, target_bu) -> allowed
# True = allowed, False = blocked, "consent" = requires consent
DEFAULT_BU_FLOW_RULES: dict[tuple[str, str], str] = {
    ("banking", "wealth"): "consent",
    ("banking", "insurance"): "consent",
    ("banking", "marketing"): "blocked",
    ("wealth", "banking"): "consent",
    ("wealth", "marketing"): "blocked",
    ("insurance", "banking"): "consent",
    ("insurance", "marketing"): "blocked",
    ("marketing", "banking"): "blocked",
    ("marketing", "wealth"): "blocked",
}


@dataclass
class DataFlowRecord:
    """A single data flow event between agents."""

    id: str = ""
    trace_id: str = ""
    source_agent: str = ""
    target_agent: str = ""
    source_bu: str = ""
    target_bu: str = ""
    data_tags: list[str] = field(default_factory=list)
    classification: str = "INTERNAL"
    tainted: bool = False
    taint_reason: str = ""
    consent_ids: list[str] = field(default_factory=list)
    timestamp: float = 0.0
    allowed: bool = True
    blocked_reason: str = ""


@dataclass
class FlowCheckResult:
    """Result of a flow permission check."""

    allowed: bool = True
    reason: str = ""
    requires_consent: bool = False
    tainted: bool = False
    taint_tags: list[str] = field(default_factory=list)


class DataFlowController:
    """Cross-agent data flow control with taint tracking.

    Features:
        - Track data flowing between agents with full metadata
        - PII taint propagation: once tainted, restrictions follow data
        - BU-level flow rules: banking -> marketing blocked
        - Consent requirements for cross-BU PII flows
        - Full lineage: trace data through entire A2A chain
    """

    def __init__(
        self,
        bu_flow_rules: dict[tuple[str, str], str] | None = None,
        taint_propagation: bool = True,
        require_consent_for_cross_bu: bool = True,
    ):
        self.bu_flow_rules = bu_flow_rules or DEFAULT_BU_FLOW_RULES
        self.taint_propagation = taint_propagation
        self.require_consent_for_cross_bu = require_consent_for_cross_bu
        self._records: list[DataFlowRecord] = []
        self._tainted_traces: dict[str, list[str]] = {}  # trace_id -> taint tags

    def track_send(
        self,
        source_agent: str,
        target_agent: str,
        data_tags: list[str],
        classification: str = "INTERNAL",
        source_bu: str = "",
        target_bu: str = "",
        trace_id: str = "",
        consent_ids: list[str] | None = None,
    ) -> DataFlowRecord:
        """Track data being sent from one agent to another.

        Args:
            source_agent: Sending agent name.
            target_agent: Receiving agent name.
            data_tags: Tags describing the data (e.g., ["PII", "customer_name"]).
            classification: Data classification level.
            source_bu: Source business unit.
            target_bu: Target business unit.
            trace_id: Distributed trace ID for lineage.
            consent_ids: Customer consent references.

        Returns:
            DataFlowRecord with flow metadata and taint status.
        """
        trace_id = trace_id or str(uuid.uuid4())
        tainted = self.is_tainted(data_tags)
        taint_reason = ""

        # Check for inherited taint from earlier in the chain
        if self.taint_propagation and trace_id in self._tainted_traces:
            inherited_tags = self._tainted_traces[trace_id]
            tainted = True
            taint_reason = f"Inherited taint from chain: {inherited_tags}"

        if tainted and not taint_reason:
            pii_found = [t for t in data_tags if t.upper() in PII_TAGS]
            taint_reason = f"PII tags detected: {pii_found}"

        # Propagate taint forward
        if tainted and self.taint_propagation:
            existing = self._tainted_traces.get(trace_id, [])
            new_tags = list(set(existing + [t for t in data_tags if t.upper() in PII_TAGS]))
            self._tainted_traces[trace_id] = new_tags

        # Check flow rules
        flow_check = self.check_flow(source_bu, target_bu, data_tags, consent_ids)

        record = DataFlowRecord(
            id=str(uuid.uuid4())[:8],
            trace_id=trace_id,
            source_agent=source_agent,
            target_agent=target_agent,
            source_bu=source_bu,
            target_bu=target_bu,
            data_tags=data_tags,
            classification=classification,
            tainted=tainted,
            taint_reason=taint_reason,
            consent_ids=consent_ids or [],
            timestamp=time.time(),
            allowed=flow_check.allowed,
            blocked_reason=flow_check.reason if not flow_check.allowed else "",
        )

        self._records.append(record)

        log_level = logging.WARNING if not flow_check.allowed or tainted else logging.INFO
        logger.log(
            log_level,
            f"[Q35] DATA_FLOW: {source_agent}({source_bu}) -> {target_agent}({target_bu}) "
            f"tags={data_tags} tainted={tainted} allowed={flow_check.allowed} "
            f"trace={trace_id}"
        )

        return record

    def check_flow(
        self,
        source_bu: str,
        target_bu: str,
        data_tags: list[str] | None = None,
        consent_ids: list[str] | None = None,
    ) -> FlowCheckResult:
        """Check if data can flow between business units.

        Args:
            source_bu: Source business unit.
            target_bu: Target business unit.
            data_tags: Tags on the data being transferred.
            consent_ids: Consent references from the data subject.

        Returns:
            FlowCheckResult with allowed/blocked status.
        """
        data_tags = data_tags or []
        consent_ids = consent_ids or []
        tainted = self.is_tainted(data_tags)
        taint_tags = [t for t in data_tags if t.upper() in PII_TAGS]

        # Same BU — always allowed
        if source_bu == target_bu or not source_bu or not target_bu:
            return FlowCheckResult(allowed=True, reason="SAME_BU", tainted=tainted, taint_tags=taint_tags)

        # Check BU flow rules
        key = (source_bu.lower(), target_bu.lower())
        rule = self.bu_flow_rules.get(key, "consent" if self.require_consent_for_cross_bu else "allowed")

        if rule == "blocked":
            return FlowCheckResult(
                allowed=False,
                reason=f"BU flow blocked: {source_bu} -> {target_bu}",
                tainted=tainted, taint_tags=taint_tags,
            )

        if rule == "consent":
            if tainted and not consent_ids:
                return FlowCheckResult(
                    allowed=False,
                    reason=f"Cross-BU tainted flow requires consent: {source_bu} -> {target_bu}",
                    requires_consent=True, tainted=tainted, taint_tags=taint_tags,
                )

        return FlowCheckResult(
            allowed=True, reason="ALLOWED",
            tainted=tainted, taint_tags=taint_tags,
        )

    def is_tainted(self, data_tags: list[str]) -> bool:
        """Check if data is tainted (contains PII tags)."""
        return any(t.upper() in PII_TAGS for t in data_tags)

    def get_lineage(self, trace_id: str) -> list[DataFlowRecord]:
        """Get the full data flow lineage for a trace ID.

        Returns:
            Ordered list of DataFlowRecords in the chain.
        """
        records = [r for r in self._records if r.trace_id == trace_id]
        records.sort(key=lambda r: r.timestamp)
        return records

    def get_taint_chain(self, trace_id: str) -> list[str]:
        """Get accumulated taint tags for a trace."""
        return self._tainted_traces.get(trace_id, [])

    def enforce(
        self,
        source_agent: str,
        target_agent: str,
        data_tags: list[str],
        source_bu: str = "",
        target_bu: str = "",
    ) -> DataFlowRecord:
        """Track and enforce — raise if flow is blocked."""
        record = self.track_send(
            source_agent, target_agent, data_tags,
            source_bu=source_bu, target_bu=target_bu,
        )
        if not record.allowed:
            raise DataFlowBlocked(
                f"[ACP-Q35] FLOW_BLOCKED: {source_agent}({source_bu}) -> "
                f"{target_agent}({target_bu}). Reason: {record.blocked_reason}. "
                f"Tags: {data_tags}",
                record=record,
            )
        return record

    @property
    def total_flows(self) -> int:
        return len(self._records)

    @property
    def blocked_flows(self) -> int:
        return sum(1 for r in self._records if not r.allowed)

    @property
    def tainted_flows(self) -> int:
        return sum(1 for r in self._records if r.tainted)


class DataFlowBlocked(Exception):
    """Raised when a cross-agent data flow is blocked by policy."""

    def __init__(self, message: str, record: DataFlowRecord | None = None):
        super().__init__(message)
        self.record = record
