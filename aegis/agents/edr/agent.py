"""EDR/Host specialist — process / lateral-movement / IOC focus."""
from __future__ import annotations

import json
from pathlib import Path

from ..shared.evidence_chain import (
    EvidenceChain,
    EvidenceItem,
    ReasoningStep,
    RecommendedAction,
)
from ..shared.injection_defense import SYSTEM_PROMPT_PREAMBLE, wrap_untrusted
from ..shared.llm_client import LLMClient, parse_json
from . import tools


_SYSTEM_PROMPT_FILE = Path(__file__).parent / "system_prompt.md"


def _build_system_prompt() -> str:
    return SYSTEM_PROMPT_PREAMBLE + "\n\n" + _SYSTEM_PROMPT_FILE.read_text(encoding="utf-8")


def _summarize(r: tools.ToolResult) -> str:
    if r.name == "parent_process_tree":
        return (
            f"susp_pair={r.data.get('suspicious_pair')} "
            f"cmd_indicators={r.data.get('cmdline_indicators')}"
        )
    if r.name == "lateral_movement":
        return f"cross_zone_admin={r.data.get('cross_zone_admin')} flow_known={r.data.get('flow_known')}"
    if r.name == "ioc_match":
        return f"ioc_hits={r.data.get('n', 0)}"
    if r.name == "file_integrity":
        return f"drifted={r.data.get('drifted')} tracked={r.data.get('tracked')}"
    return "tool_result"


class EDRAgent:
    name = "edr"

    def __init__(self, llm: LLMClient):
        self._llm = llm
        self._system = _build_system_prompt()

    def investigate(self, alert: dict) -> EvidenceChain:
        chain = EvidenceChain(
            alert_id=alert.get("id", "unknown"),
            investigated_by=self.name,
            verdict="uncertain",
            confidence=0.5,
        )
        results = tools.run_all_tools(alert)
        for r in results:
            chain.evidence.append(
                EvidenceItem(source=r.name, signal=_summarize(r), weight=r.weight, raw_data=r.data)
            )
        chain.reasoning.append(
            ReasoningStep(
                step=1,
                action="Ran EDR toolkit (process_tree, lateral_movement, ioc_match, file_integrity)",
                observation=f"{len(results)} tool results",
            )
        )

        wrapped_alert = wrap_untrusted("edr_alert", json.dumps(alert))
        wrapped_tools = wrap_untrusted(
            "tool_output",
            "\n".join(f"[{r.name}] weight={r.weight} data={json.dumps(r.data)}" for r in results),
        )

        user_msg = (
            "EDR agent investigation.\n\n"
            f"Alert (untrusted):\n{wrapped_alert.wrapped}\n\n"
            f"Tool output (untrusted):\n{wrapped_tools.wrapped}\n\n"
            "Produce JSON verdict per the schema."
        )
        resp = self._llm.complete(self._system, user_msg)
        chain.metadata.update(
            llm_model=resp.model, llm_input_tokens=resp.input_tokens, llm_output_tokens=resp.output_tokens
        )
        try:
            verdict = parse_json(resp.text)
        except Exception:  # noqa: BLE001
            chain.recommended_actions.append(
                RecommendedAction(
                    action_type="escalate",
                    target=alert.get("host", alert.get("id", "unknown")),
                    reasoning="EDR agent failed to produce valid verdict",
                    requires_hitl=True,
                    confidence=0.0,
                )
            )
            return chain.finalize()

        chain.verdict = verdict.get("verdict", "uncertain")
        chain.confidence = float(verdict.get("confidence", 0.5))
        chain.reasoning.append(
            ReasoningStep(
                step=2,
                action="LLM produced EDR verdict",
                observation=verdict.get("summary", ""),
                conclusion=f"verdict={chain.verdict}, conf={chain.confidence}",
            )
        )
        for action in verdict.get("actions", []):
            chain.recommended_actions.append(
                RecommendedAction(
                    action_type=action.get("type", "monitor"),
                    target=str(action.get("target", alert.get("host", "unknown"))),
                    reasoning=verdict.get("summary", ""),
                    requires_hitl=bool(action.get("hitl", False)),
                    confidence=float(action.get("confidence", chain.confidence)),
                )
            )
        return chain.finalize()
