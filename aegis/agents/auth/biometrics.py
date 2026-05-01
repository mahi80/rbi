"""Behavioral biometrics for the Auth/IAM specialist.

The project plan flags this as a key defense against AI-class attackers:
typing rhythm, mouse curves, request timing — signals that are HARDER
for an attacker AI to fake than HTTP headers or session tokens. An
attacker with stolen creds + a fresh session token can pass the
identity layer; making them also pass behavioral signature is what
separates "stolen creds" from "stolen creds + stolen-from-keyboard
behavior."

Production swaps in BioCatch / Castle / Onfido / in-house JS
instrumentation. The walking skeleton ships:

  - A behavioral_baseline_diff() tool that compares observed session
    telemetry against the user's historical baseline.
  - Mock baselines per user_id.
  - A weighted distance score; anything > 0.6 is suspicious.

The auth specialist's tools.py imports this and calls it from
run_all_tools when the alert carries a `behavioral_telemetry` field.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class ToolResult:
    name: str
    data: dict
    weight: str


# Mock baselines. Production: feature store keyed by user_id.
# Values are the user's historical median for each signal.
_BIOMETRIC_BASELINES = {
    "u_42891": {
        "typing_dwell_ms_p50":     108.0,    # avg key-down duration
        "typing_flight_ms_p50":    125.0,    # avg between-key gap
        "mouse_curve_smoothness":  0.78,     # 0-1; 1.0 = perfectly natural arcs
        "request_interarrival_ms": 2400.0,   # avg between successive HTTP requests
        "scroll_velocity_pps":     720.0,    # pixels/sec on long pages
    },
    "u_77104": {
        "typing_dwell_ms_p50":     94.0,
        "typing_flight_ms_p50":    110.0,
        "mouse_curve_smoothness":  0.82,
        "request_interarrival_ms": 1900.0,
        "scroll_velocity_pps":     580.0,
    },
}


def _z_distance(observed: float, baseline: float, *, scale: float) -> float:
    """Normalized distance — how many `scale` units away from baseline."""
    if baseline == 0:
        return 0.0
    return abs(observed - baseline) / scale


def behavioral_baseline_diff(user_id: str | None,
                             telemetry: dict | None) -> ToolResult:
    if not user_id or not telemetry:
        return ToolResult(name="behavioral_biometrics", data={
            "user_id": user_id, "verdict": "insufficient_data",
        }, weight="low")
    baseline = _BIOMETRIC_BASELINES.get(user_id)
    if baseline is None:
        return ToolResult(name="behavioral_biometrics", data={
            "user_id": user_id, "verdict": "no_baseline",
        }, weight="low")

    # Per-signal normalized distance. Scale tuned per signal.
    distances: dict[str, float] = {}
    if "typing_dwell_ms_p50" in telemetry:
        distances["typing_dwell"] = _z_distance(
            float(telemetry["typing_dwell_ms_p50"]),
            baseline["typing_dwell_ms_p50"], scale=40.0,
        )
    if "typing_flight_ms_p50" in telemetry:
        distances["typing_flight"] = _z_distance(
            float(telemetry["typing_flight_ms_p50"]),
            baseline["typing_flight_ms_p50"], scale=50.0,
        )
    if "mouse_curve_smoothness" in telemetry:
        distances["mouse_curve"] = _z_distance(
            float(telemetry["mouse_curve_smoothness"]),
            baseline["mouse_curve_smoothness"], scale=0.25,
        )
    if "request_interarrival_ms" in telemetry:
        distances["request_interarrival"] = _z_distance(
            float(telemetry["request_interarrival_ms"]),
            baseline["request_interarrival_ms"], scale=900.0,
        )
    if "scroll_velocity_pps" in telemetry:
        distances["scroll_velocity"] = _z_distance(
            float(telemetry["scroll_velocity_pps"]),
            baseline["scroll_velocity_pps"], scale=300.0,
        )

    if not distances:
        return ToolResult(name="behavioral_biometrics", data={
            "user_id": user_id, "verdict": "no_signals_provided",
        }, weight="low")

    # Composite distance: Euclidean over the normalized signals.
    composite = math.sqrt(sum(d * d for d in distances.values()) / len(distances))
    drift_score = round(min(composite, 1.0), 3)

    if drift_score >= 0.6:
        weight = "high"
    elif drift_score >= 0.3:
        weight = "medium"
    else:
        weight = "low"

    return ToolResult(name="behavioral_biometrics", data={
        "user_id": user_id,
        "per_signal_distance": {k: round(v, 3) for k, v in distances.items()},
        "drift_score": drift_score,
        "drift_severe": drift_score >= 0.6,
    }, weight=weight)
