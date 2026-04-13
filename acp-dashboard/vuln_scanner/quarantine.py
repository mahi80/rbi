"""Agent Quarantine System — Auto-isolate agents when threats detected.

When AEGIS detects a supply chain attack, backdoor, or critical vulnerability:
1. Auto-pause the agent (quarantine)
2. Log CRITICAL activity
3. Create P1 incident
4. Snapshot evidence
5. Notify CISO

Usage:
    from vuln_scanner.quarantine import quarantine_agent, get_quarantine_status
    quarantine_agent(agent_id, threat_type, evidence, db_session, agent_store)
"""

import json
import time
import logging
from datetime import datetime
from dataclasses import dataclass, asdict

logger = logging.getLogger("aegis.quarantine")


@dataclass
class QuarantineEvent:
    agent_id: str
    agent_name: str
    threat_type: str        # SUPPLY_CHAIN, BACKDOOR, CVE_CRITICAL, BEHAVIOR_ANOMALY, TOKEN_EXFIL
    severity: str           # CRITICAL, HIGH
    evidence: dict          # What was detected
    status: str = "QUARANTINED"  # QUARANTINED, RELEASED, CONFIRMED_THREAT
    quarantined_at: str = ""
    released_at: str = ""
    released_by: str = ""
    resolution: str = ""

    def to_dict(self):
        return asdict(self)


# In-memory quarantine registry (persisted via activity_log in DB)
_quarantine_registry: list[QuarantineEvent] = []


def quarantine_agent(
    agent_id: str,
    agent_name: str,
    threat_type: str,
    evidence: dict,
    agent_store=None,
    db_session_factory=None,
    activity_log_model=None,
    incident_manager=None,
) -> QuarantineEvent:
    """Quarantine an agent — auto-pause + log + create incident.

    Args:
        agent_id: The agent to quarantine
        agent_name: Agent name for display
        threat_type: SUPPLY_CHAIN, BACKDOOR, CVE_CRITICAL, etc.
        evidence: Dict with detection details
        agent_store: PersistentAgentStore (for status update)
        db_session_factory: callable returning DB session
        activity_log_model: ActivityLogModel class
        incident_manager: IncidentManager instance (optional)
    """
    event = QuarantineEvent(
        agent_id=agent_id,
        agent_name=agent_name,
        threat_type=threat_type,
        severity="CRITICAL",
        evidence=evidence,
        quarantined_at=datetime.utcnow().isoformat(),
    )

    # 1. Auto-pause the agent
    try:
        if agent_store:
            agent_store.update_config(agent_id, {"status": "quarantined"})
            logger.warning(f"[QUARANTINE] Agent {agent_name} ({agent_id}) QUARANTINED — {threat_type}")
    except Exception as e:
        logger.error(f"[QUARANTINE] Failed to pause agent: {e}")

    # 2. Log to activity_log
    try:
        if db_session_factory and activity_log_model:
            with db_session_factory() as s:
                entry = activity_log_model(
                    timestamp=datetime.utcnow(),
                    action="QUARANTINE",
                    resource_type="agent",
                    resource_id=agent_id,
                    actor_email="aegis-scanner",
                    actor_role="system",
                    details_json=json.dumps({
                        "threat_type": threat_type,
                        "agent_name": agent_name,
                        "evidence": evidence,
                    }, default=str),
                    severity="CRITICAL",
                    bu="",
                )
                s.add(entry)
                s.commit()
    except Exception as e:
        logger.error(f"[QUARANTINE] Activity log failed: {e}")

    # 3. Create P1 incident
    try:
        if incident_manager:
            incident_manager.report(
                incident_type="SUPPLY_CHAIN_THREAT" if "SUPPLY" in threat_type else "SECURITY_THREAT",
                agent_id=agent_id,
                agent_name=agent_name,
                details=f"Agent quarantined: {threat_type}. Evidence: {json.dumps(evidence, default=str)[:200]}",
            )
    except Exception as e:
        logger.error(f"[QUARANTINE] Incident creation failed: {e}")

    # 4. Store in registry
    _quarantine_registry.append(event)

    return event


def release_agent(agent_id: str, released_by: str, resolution: str = "") -> bool:
    """Release an agent from quarantine."""
    for event in _quarantine_registry:
        if event.agent_id == agent_id and event.status == "QUARANTINED":
            event.status = "RELEASED"
            event.released_at = datetime.utcnow().isoformat()
            event.released_by = released_by
            event.resolution = resolution
            logger.info(f"[QUARANTINE] Agent {agent_id} RELEASED by {released_by}: {resolution}")
            return True
    return False


def get_quarantined_agents() -> list[dict]:
    """Get all currently quarantined agents."""
    return [e.to_dict() for e in _quarantine_registry if e.status == "QUARANTINED"]


def get_quarantine_history() -> list[dict]:
    """Get full quarantine history."""
    return [e.to_dict() for e in _quarantine_registry]


def is_quarantined(agent_id: str) -> bool:
    """Check if an agent is currently quarantined."""
    return any(e.agent_id == agent_id and e.status == "QUARANTINED" for e in _quarantine_registry)
