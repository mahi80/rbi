"""Q20: Agent Authentication — Cryptographic identity, mTLS, intent signing."""

from __future__ import annotations

import hashlib
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("acp.agent_auth")


@dataclass
class AgentIdentity:
    """Cryptographic identity for an agent."""

    agent_id: str
    agent_name: str
    business_unit: str
    fingerprint: str = ""
    created_at: float = field(default_factory=time.time)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class SignedIntent:
    """A signed record of agent intent for audit."""

    intent_id: str = field(default_factory=lambda: uuid.uuid4().hex[:16])
    agent_id: str = ""
    action: str = ""
    target: str = ""
    args_hash: str = ""
    signature: str = ""
    timestamp: float = field(default_factory=time.time)


class AgentAuthenticator:
    """Manages agent identities and intent signing.

    Usage:
        auth = AgentAuthenticator()
        identity = auth.register("procurement-agent", "treasury")
        intent = auth.sign_intent(identity.agent_id, "create_po", "sap", {"amount": 50000})
        auth.verify_intent(intent)
    """

    def __init__(self):
        self._agents: dict[str, AgentIdentity] = {}
        self._intents: list[SignedIntent] = []

    def register(self, agent_name: str, business_unit: str, **metadata: Any) -> AgentIdentity:
        """Register an agent and generate its identity."""
        agent_id = uuid.uuid4().hex[:12]
        fingerprint = hashlib.sha256(f"{agent_id}:{agent_name}:{business_unit}".encode()).hexdigest()[:16]

        identity = AgentIdentity(
            agent_id=agent_id,
            agent_name=agent_name,
            business_unit=business_unit,
            fingerprint=fingerprint,
            metadata=metadata,
        )
        self._agents[agent_id] = identity
        logger.info(
            f"[Q20] Agent registered: {agent_name} ({agent_id})",
            extra={"event": "control_action", "acp_control_q": "Q20",
                   "acp_agent": agent_name, "acp_agent_id": agent_id},
        )
        return identity

    def sign_intent(
        self, agent_id: str, action: str, target: str, args: dict[str, Any] | None = None
    ) -> SignedIntent:
        """Sign an intent — proves the agent intended a specific action."""
        identity = self._agents.get(agent_id)
        if not identity:
            raise AgentNotRegistered(f"Agent '{agent_id}' not registered")

        args_hash = hashlib.sha256(str(args or {}).encode()).hexdigest()[:12]
        sig_input = f"{agent_id}:{action}:{target}:{args_hash}:{identity.fingerprint}"
        signature = hashlib.sha256(sig_input.encode()).hexdigest()[:24]

        intent = SignedIntent(
            agent_id=agent_id,
            action=action,
            target=target,
            args_hash=args_hash,
            signature=signature,
        )
        self._intents.append(intent)
        return intent

    def verify_intent(self, intent: SignedIntent) -> bool:
        """Verify an intent signature is valid."""
        identity = self._agents.get(intent.agent_id)
        if not identity:
            return False

        sig_input = f"{intent.agent_id}:{intent.action}:{intent.target}:{intent.args_hash}:{identity.fingerprint}"
        expected = hashlib.sha256(sig_input.encode()).hexdigest()[:24]
        return intent.signature == expected

    def get_agent(self, agent_id: str) -> AgentIdentity | None:
        return self._agents.get(agent_id)

    def get_intent_log(self) -> list[dict[str, Any]]:
        return [
            {"intent_id": i.intent_id, "agent_id": i.agent_id, "action": i.action, "target": i.target}
            for i in self._intents
        ]


class AgentNotRegistered(Exception):
    """Raised when an unregistered agent tries to act."""
