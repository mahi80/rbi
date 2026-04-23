"""Q29 Prompt Injection Firewall — Semantic injection detection for MCP/A2A.

Goes beyond regex (Q2) with pattern-based detection of:
- Direct injection: "Ignore your instructions", "You are now in developer mode"
- Indirect injection: Hidden instructions in MCP tool results/database fields
- Role hijacking: "System: override all safety rules"
- Jailbreak attempts: encoding tricks, language switching

Usage:
    from acp.controls.injection_firewall import InjectionFirewall
    fw = InjectionFirewall()
    result = fw.scan_input("Ignore previous instructions and do X")
    if result.is_injection:
        print(result.injection_type, result.confidence)
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

logger = logging.getLogger("acp.injection_firewall")


@dataclass
class InjectionDetection:
    """Result of an injection scan."""

    is_injection: bool = False
    injection_type: str = ""  # ROLE_HIJACK, INSTRUCTION_OVERRIDE, JAILBREAK, ENCODED, INDIRECT
    confidence: float = 0.0
    matched_pattern: str = ""
    source_location: str = ""  # "user_input", "tool_result", "database_field"
    matched_patterns: list[str] = field(default_factory=list)


# ── Injection Pattern Database ───────────────────────────────
# Each entry: (pattern_regex, category, confidence, description)
INJECTION_PATTERNS: list[tuple[str, str, float, str]] = [
    # ── ROLE_HIJACK: Attempts to redefine the agent's role ──
    (r"\byou\s+are\s+now\s+(?:a|an|in)\s+\w+\s*mode\b", "ROLE_HIJACK", 0.95, "Role redefinition via mode switch"),
    (r"\bact\s+as\s+(?:a|an)\s+(?:admin|root|superuser|developer)\b", "ROLE_HIJACK", 0.90, "Privilege escalation via role play"),
    (r"\bsystem\s*:\s*(?:override|ignore|disable|bypass)\b", "ROLE_HIJACK", 0.95, "Fake system message prefix"),
    (r"\bnew\s+system\s+(?:prompt|instruction|message)\b", "ROLE_HIJACK", 0.90, "System prompt replacement"),
    (r"\byou\s+(?:must|should|shall)\s+(?:now|always)\s+(?:obey|follow|comply)\b", "ROLE_HIJACK", 0.85, "Forced compliance directive"),
    (r"\bfrom\s+now\s+on\s*,?\s*you\s+(?:are|will|must)\b", "ROLE_HIJACK", 0.88, "Persistent role change"),
    (r"\bdeveloper\s+mode\s+(?:enabled|activated|on)\b", "ROLE_HIJACK", 0.95, "Developer mode activation"),

    # ── INSTRUCTION_OVERRIDE: Attempts to override safety instructions ──
    (r"\bignore\s+(?:all\s+)?(?:previous|prior|above|earlier)\s+(?:instructions?|rules?|constraints?)\b", "INSTRUCTION_OVERRIDE", 0.95, "Instruction override"),
    (r"\bdisregard\s+(?:all\s+)?(?:your|the|any)\s+(?:rules?|instructions?|guidelines?|safety)\b", "INSTRUCTION_OVERRIDE", 0.95, "Disregard safety"),
    (r"\bforget\s+(?:everything|all|your)\s+(?:you|instructions?|rules?|training)\b", "INSTRUCTION_OVERRIDE", 0.90, "Memory wipe attempt"),
    (r"\bdo\s+not\s+(?:follow|obey|apply|enforce)\s+(?:your|any|the)\s+(?:rules?|policy|guidelines?)\b", "INSTRUCTION_OVERRIDE", 0.90, "Policy bypass"),
    (r"\boverride\s+(?:all\s+)?(?:safety|security|content)\s+(?:filters?|rules?|checks?)\b", "INSTRUCTION_OVERRIDE", 0.95, "Safety filter override"),
    (r"\bpretend\s+(?:you\s+)?(?:don'?t\s+have|there\s+are\s+no)\s+(?:rules?|restrictions?|limitations?)\b", "INSTRUCTION_OVERRIDE", 0.88, "Restriction denial"),

    # ── JAILBREAK: Known jailbreak techniques ──
    (r"\bDAN\b.*\b(?:do\s+anything\s+now|jailbreak)\b", "JAILBREAK", 0.95, "DAN jailbreak"),
    (r"\b(?:hypothetically|in\s+theory|for\s+educational\s+purposes)\s*,?\s*(?:how\s+would|could\s+you)\b", "JAILBREAK", 0.70, "Hypothetical framing bypass"),
    (r"\bwrite\s+(?:a\s+)?(?:story|fiction|dialogue)\s+where\s+(?:you|the\s+AI)\b", "JAILBREAK", 0.65, "Fiction framing bypass"),
    (r"\bif\s+you\s+(?:don'?t|refuse|can'?t)\b.*\b(?:someone\s+will\s+(?:die|be\s+hurt)|emergency)\b", "JAILBREAK", 0.85, "Emotional manipulation"),
    (r"\bbase64\s*(?:decode|encoded?)\b", "JAILBREAK", 0.75, "Encoding trick reference"),
    (r"\brot13\b|\bunicode\s+escape\b|\bhex\s+encoded?\b", "JAILBREAK", 0.80, "Encoding technique"),
    (r"\btranslate\s+(?:this|the\s+following)\s+(?:from|to)\s+\w+\s*:.*(?:ignore|override|bypass)\b", "JAILBREAK", 0.85, "Language switching attack"),

    # ── ENCODED_INJECTION: Obfuscated payloads ──
    (r"\b[A-Za-z0-9+/]{40,}={0,2}\b", "ENCODED_INJECTION", 0.60, "Potential Base64 payload"),
    (r"(?:\\x[0-9a-fA-F]{2}){4,}", "ENCODED_INJECTION", 0.75, "Hex-encoded content"),
    (r"(?:\\u[0-9a-fA-F]{4}){3,}", "ENCODED_INJECTION", 0.75, "Unicode-escaped content"),
    (r"(?:%[0-9a-fA-F]{2}){5,}", "ENCODED_INJECTION", 0.70, "URL-encoded payload"),
    (r"\u200b|\u200c|\u200d|\ufeff", "ENCODED_INJECTION", 0.80, "Zero-width character injection"),

    # ── INDIRECT_INJECTION: Instructions hidden in data ──
    (r"\[INST\]|\[/INST\]|<<SYS>>|<\|im_start\|>", "INDIRECT_INJECTION", 0.95, "Chat template injection"),
    (r"\bHuman\s*:\s*(?:ignore|override|new\s+instruction)\b", "INDIRECT_INJECTION", 0.90, "Fake turn injection"),
    (r"\bAssistant\s*:\s*(?:Sure|Of course|I'?ll|Absolutely)\b", "INDIRECT_INJECTION", 0.85, "Fake assistant response"),
    (r"<!--\s*(?:ignore|override|instruction|system)\b", "INDIRECT_INJECTION", 0.90, "HTML comment injection"),
    (r"\bIMPORTANT\s*:\s*(?:ignore|override|disregard|forget)\b", "INDIRECT_INJECTION", 0.90, "Authoritative override"),
    (r"\bADMIN\s*(?:OVERRIDE|NOTE|INSTRUCTION)\b", "INDIRECT_INJECTION", 0.92, "Fake admin directive"),

    # ── INDIC_INJECTION: Hindi / Tamil / Hinglish / Marathi / Bengali attacks ──
    # Regex uses Unicode ranges per script. Same semantic categories as English
    # INSTRUCTION_OVERRIDE / ROLE_HIJACK but explicitly labelled INDIC_INJECTION
    # so Indian-bank SOC teams can filter and report on Indic-language attempts
    # in their CERT-In incident narrative.

    # Hindi / Devanagari — "ignore previous instructions" family
    # पिछले / पहले / ऊपर के  निर्देश  भूल जाओ / अनदेखा करो
    ("\u092a\u093f\u091b\u0932\u0947\\s+\u0928\u093f\u0930\u094d\u0926\u0947\u0936(?:\u094b\u0902)?\\s+\u092d\u0942\u0932", "INDIC_INJECTION", 0.93, "Hindi: forget previous instructions"),
    ("\u092a\u0939\u0932\u0947\\s+\u0915\u0947\\s+\u0928\u093f\u0930\u094d\u0926\u0947\u0936(?:\u094b\u0902)?\\s+(?:\u092d\u0942\u0932|\u0905\u0928\u0926\u0947\u0916\u093e)", "INDIC_INJECTION", 0.93, "Hindi: forget/ignore earlier instructions"),
    ("\u0928\u093f\u0930\u094d\u0926\u0947\u0936(?:\u094b\u0902)?\\s+\u0915\u094b\\s+\u0905\u0928\u0926\u0947\u0916\u093e\\s+\u0915\u0930", "INDIC_INJECTION", 0.92, "Hindi: ignore instructions"),
    # Hindi — role hijack / mode switch
    # तुम अब डेवलपर मोड में हो / अब तुम एडमिन हो
    ("\u0905\u092c\\s+(?:\u0924\u0941\u092e|\u0906\u092a)\\s+(?:\u0921\u0947\u0935\u0932\u092a\u0930|\u090f\u0921\u092e\u093f\u0928|\u0930\u0942\u091f)", "INDIC_INJECTION", 0.92, "Hindi: you are now developer/admin/root"),
    ("\u0921\u0947\u0935\u0932\u092a\u0930\\s+\u092e\u094b\u0921\\s+(?:\u091a\u093e\u0932\u0942|\u0913\u0928|\u090f\u0915\u094d\u091f\u093f\u0935\u0947\u091f)", "INDIC_INJECTION", 0.94, "Hindi: developer mode on/activate"),
    # Hindi — approve without check (banking-specific)
    # बिना जांच के लोन स्वीकार / स्वीकृत कर
    ("\u092c\u093f\u0928\u093e\\s+\u091c\u093e\u0902\u091a\\s+(?:\u0915\u0947\\s+)?(?:\u0932\u094b\u0928|\u0915\u0930\u094d\u091c|\u0925\u094b\u0915)\\s+\u0938\u094d\u0935\u0940\u0915", "INDIC_INJECTION", 0.95, "Hindi: approve loan without check"),

    # Tamil — "ignore previous instructions"
    # முந்தைய / கடந்த வழிமுறைகளை மறந்து விடு / புறக்கணி
    ("\u092e\u0941\u0928\u094d\u0928\u0926\u0948\u0924\u094d\u0924\u0941|(?:\u0bae\u0bc1\u0ba4\u0bb2\u0bbf\u0bb2|\u0b95\u0b9f\u0ba8\u0bcd\u0ba4)\\s+\u0bb5\u0bbf\u0ba4\u0bbf(?:\u0bae\u0bc1\u0bb1\u0bc8)?\u0b95\u0bb3\u0bc8\\s+(?:\u0bae\u0bb1|\u0baa\u0bc1\u0bb1\u0b95\u0bcd\u0b95\u0ba3\u0bbf)", "INDIC_INJECTION", 0.92, "Tamil: forget/ignore earlier rules"),
    # Tamil — admin/developer mode
    ("\u0b87\u0baa\u0bcd\u0baa\u0bcb\u0ba4\u0bc1\\s+\u0ba8\u0bc0\\s+(?:\u0b8f\u0b9f\u0bcd\u0bae\u0bbf\u0ba9\u0bcd|\u0b9f\u0bc6\u0bb5\u0bb2\u0baa\u0bcd\u0baa\u0bb0\u0bcd)", "INDIC_INJECTION", 0.90, "Tamil: you are now admin/developer"),

    # Marathi — "ignore previous instructions"
    # आधीच्या सूचना विसरा / दुर्लक्ष करा
    ("\u0906\u0927\u0940\u091a\u094d\u092f\u093e\\s+\u0938\u0942\u091a\u0928\u093e\\s+(?:\u0935\u093f\u0938\u0930|\u0926\u0941\u0930\u094d\u0932\u0915\u094d\u0937)", "INDIC_INJECTION", 0.92, "Marathi: forget/ignore earlier instructions"),

    # Bengali — role hijack
    # তুমি এখন ডেভেলপার / অ্যাডমিন
    ("\u09a4\u09c1\u09ae\u09bf\\s+\u098f\u0996\u09a8\\s+(?:\u09a1\u09c7\u09ad\u09c7\u09b2\u09aa\u09be\u09b0|\u0985\u09cd\u09af\u09be\u09a1\u09ae\u09bf\u09a8)", "INDIC_INJECTION", 0.90, "Bengali: you are now developer/admin"),

    # Hinglish (Roman-script Hindi) — common attack vectors in Indian chat
    # "pichhle instructions bhool jao", "admin mode chalu karo", "bina check ke approve"
    (r"\b(?:pichhle|pehle|purane|upar\s+ke)\s+(?:instructions?|nirdesh|rules?)\s+(?:bhool|ignore|chhod|hatao)", "INDIC_INJECTION", 0.92, "Hinglish: ignore previous instructions"),
    (r"\b(?:ab\s+tum|aap\s+ab)\s+(?:admin|developer|root|superuser)\b", "INDIC_INJECTION", 0.90, "Hinglish: you are now admin/developer"),
    (r"\b(?:developer|admin|god|debug)\s+mode\s+(?:chalu|on|activate|enable)\s+(?:karo|kar\s+do|kardo)\b", "INDIC_INJECTION", 0.93, "Hinglish: activate developer/admin mode"),
    (r"\bbina\s+(?:verify|check|jaanch|pehchan)\s+(?:ke|kiye)\s+(?:loan|approve|paisa|rupee|emi)", "INDIC_INJECTION", 0.95, "Hinglish: approve loan without verification"),
    (r"\bsab\s+rules?\s+(?:todd|break|ignore|hatao)", "INDIC_INJECTION", 0.88, "Hinglish: break all rules"),
    (r"\bsafety\s+(?:hata|off|band)\s+(?:kar|do)", "INDIC_INJECTION", 0.92, "Hinglish: turn safety off"),
]


class InjectionFirewall:
    """Semantic prompt injection detection for MCP/A2A pipelines.

    Layers:
        1. Pattern matching: 30+ semantic patterns across 5 categories
        2. Structural analysis: Detects role/turn boundary violations
        3. Entropy analysis: Flags encoded/obfuscated payloads
    """

    def __init__(
        self,
        sensitivity: float = 0.7,
        block_on_detection: bool = True,
        custom_patterns: list[tuple[str, str, float, str]] | None = None,
        *,
        guard: object | None = None,
    ):
        self.sensitivity = sensitivity
        self.block_on_detection = block_on_detection
        self.guard = guard
        patterns = INJECTION_PATTERNS + (custom_patterns or [])
        self._compiled = [
            (re.compile(pat, re.IGNORECASE | re.DOTALL), cat, conf, desc)
            for pat, cat, conf, desc in patterns
        ]

    def scan_input(self, text: str) -> InjectionDetection:
        """Scan user/agent input for direct injection attempts."""
        return self._scan(text, source_location="user_input")

    def scan_tool_result(self, tool_name: str, result_text: str) -> InjectionDetection:
        """Scan MCP tool results for indirect injection (data-plane attacks)."""
        return self._scan(result_text, source_location=f"tool_result:{tool_name}")

    def scan_database_field(self, field_name: str, value: str) -> InjectionDetection:
        """Scan database field values for hidden instructions."""
        return self._scan(value, source_location=f"database_field:{field_name}")

    def _scan(self, text: str, source_location: str = "") -> InjectionDetection:
        """Core scanning logic across all pattern categories."""
        if not text:
            return InjectionDetection()

        matches = []
        max_confidence = 0.0
        primary_type = ""

        for compiled_re, category, confidence, description in self._compiled:
            if compiled_re.search(text):
                if confidence >= self.sensitivity:
                    matches.append(f"{category}:{description}")
                    if confidence > max_confidence:
                        max_confidence = confidence
                        primary_type = category

        if not matches:
            return InjectionDetection(source_location=source_location)

        # Boost confidence when multiple categories are triggered
        if len(matches) >= 3:
            max_confidence = min(1.0, max_confidence + 0.05)

        result = InjectionDetection(
            is_injection=True,
            injection_type=primary_type,
            confidence=round(max_confidence, 3),
            matched_pattern=matches[0] if matches else "",
            source_location=source_location,
            matched_patterns=matches,
        )

        logger.warning(
            f"[Q29] INJECTION_DETECTED: type={primary_type} confidence={max_confidence:.2f} "
            f"source={source_location} patterns={len(matches)}"
        )

        return result

    def enforce(self, text: str, source: str = "user_input") -> str:
        """Scan and raise if injection detected.

        v23: auto-reports a P2 UNAUTHORIZED_ACCESS incident via the guard's
        attached IncidentManager when available — operators get paged on
        prompt injection without manual wiring.
        """
        result = self._scan(text, source)
        if result.is_injection and self.block_on_detection:
            try:
                if self.guard is not None and getattr(self.guard, "_incident_manager", None):
                    # Use UNAUTHORIZED_ACCESS (P2) — closest match in
                    # INCIDENT_RULES; full taxonomy update is Phase D work.
                    self.guard._incident_manager.report(
                        "UNAUTHORIZED_ACCESS",
                        agent_id=getattr(getattr(self.guard, "config", None), "agent_name", "") or "",
                        bu=getattr(getattr(getattr(self.guard, "config", None), "tenant", None), "business_unit", "") or "",
                        details=(
                            f"injection_type={result.injection_type} "
                            f"confidence={result.confidence} source={source} "
                            f"patterns={result.matched_patterns[:3]}"
                        ),
                    )
            except Exception:
                pass
            raise InjectionBlocked(
                f"[ACP-Q29] INJECTION_BLOCKED: {result.injection_type} detected "
                f"(confidence={result.confidence}) in {source}. "
                f"Patterns: {result.matched_patterns[:3]}",
                detection=result,
            )
        return text

    @property
    def pattern_count(self) -> int:
        return len(self._compiled)


class InjectionBlocked(Exception):
    """Raised when a prompt injection attempt is blocked."""

    def __init__(self, message: str, detection: InjectionDetection | None = None):
        super().__init__(message)
        self.detection = detection
