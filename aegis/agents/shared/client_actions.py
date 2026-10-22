"""Actions on the *client* behind a confirmed-hostile request — shared by every fast path.

A confirmed attacker (decoy touch, retry-after-stop, control-plane fact) is a client, not an
IP: it will rotate IPs the moment one is blocked. So besides ``block <current IP>`` the chain
carries, when it is safe, an action on the client's TLS fingerprint:

    block     fp:<kind>:<value>;ua:<exact UA>   one non-browser user agent → the whole proxy pool
    challenge fp:<kind>:<value>                 rotating user agents → bare fingerprint, which real
                                                browsers pass and bots fail

and never when the fingerprint could be customers: seen on ≥ ``BENIGN_SHARE_LIMIT`` benign
clients in the campaign window, a ``Mozilla/`` user agent (an agent driving a real browser
looks exactly like a customer), a header-order fingerprint (correlation only), or one in
``AEGIS_FP_ALLOW``. ``requires_hitl`` is left False: whether a block runs without a human is
the response agent's autonomy policy, which is stricter than any single chain.
"""

from __future__ import annotations

from typing import Optional

from .evidence_chain import EvidenceItem, RecommendedAction
from .fingerprint import allowed_fingerprints, client_fingerprint

BENIGN_SHARE_LIMIT = 2


def looks_like_browser(user_agent: str) -> bool:
    return str(user_agent or "").startswith("Mozilla/")


def campaign_identity(alert: dict) -> dict:
    cc = alert.get("campaign_context")
    return (cc.get("identity") or {}) if isinstance(cc, dict) else {}


def client_actions(alert: dict, *, confidence: float, why: str, identity: Optional[dict] = None,
                   evidence: Optional[list[EvidenceItem]] = None) -> list[RecommendedAction]:
    """``block <ip>`` plus the fingerprint action that is safe for this client, or an evidence
    line (appended to ``evidence`` when given) saying why the fingerprint is left alone."""
    ident = identity if identity is not None else campaign_identity(alert)
    fp = client_fingerprint(alert)
    out: list[RecommendedAction] = []
    ip = str(alert.get("source_ip") or "")
    if ip:
        out.append(RecommendedAction(action_type="block", target=ip, requires_hitl=False, confidence=confidence,
                                     reasoning=f"{why}: current IP of the client"))
    if fp is None or fp.strength != "tls":
        return out
    shared = int(ident.get("benign_ips_sharing_fingerprint") or 0)
    held_back = ""
    if shared >= BENIGN_SHARE_LIMIT:
        held_back = f"seen on {shared} benign clients"
    elif looks_like_browser(fp.user_agent):
        held_back = "mainstream browser user agent"
    elif fp.value in allowed_fingerprints():
        held_back = "on AEGIS_FP_ALLOW"
    if held_back:
        if evidence is not None:
            evidence.append(EvidenceItem(source="client_fingerprint", weight="low",
                                         signal=f"Fingerprint not enforced: {held_back} — a fingerprint block could hit customers; acting on the IP only"))
        return out
    single_ua = bool(fp.user_agent) and int(ident.get("distinct_user_agents") or 1) <= 1
    if single_ua:
        out.append(RecommendedAction(action_type="block", target=fp.target(with_user_agent=True), requires_hitl=False,
                                     confidence=confidence,
                                     reasoning=f"{why}: follows the client across its proxy pool — same TLS fingerprint and exact user agent"))
    else:
        out.append(RecommendedAction(action_type="challenge", target=fp.target(with_user_agent=False), requires_hitl=False,
                                     confidence=confidence,
                                     reasoning=f"{why}: client rotates user agents; a bare TLS fingerprint is shared by real browsers, so challenge (browsers pass) rather than block"))
    return out


__all__ = ["client_actions", "campaign_identity", "looks_like_browser", "BENIGN_SHARE_LIMIT"]
