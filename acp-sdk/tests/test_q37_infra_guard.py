"""Q37 Agent Infrastructure Guard — v0.8.0.

Covers the seven gaps in docs/plans/q37-agent-infrastructure-guard.md that
the SDK can close by itself: metadata endpoint open by default, IPv6 IMDS
passing strict mode, only four argument names inspected, no outbound
payload checks — plus the per-agent allowlist and the scanning-burst
counter. DNS is faked through the ``resolver`` hook; no network.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from acp import ACPConfig, ACPGuard, ACPViolation, InfraGuardConfig
from acp.controls import CONTROL_REGISTRY, InfrastructureGuard
from acp.controls.infra_guard import (
    InfraGuardException,
    extract_destinations,
    find_attack_patterns,
    iter_strings,
)

FAKE_DNS = {
    "evil.example.com": ["169.254.169.254"],
    "api.bank.in": ["203.0.113.10"],
    "db01.corp.internal": ["10.0.0.5"],
    "localhost": ["127.0.0.1"],
    "www.google.com": ["142.250.183.4"],
}


def _resolver(calls: list[str] | None = None):
    def resolve(host: str) -> list[str]:
        if calls is not None:
            calls.append(host)
        if host not in FAKE_DNS:
            raise OSError("NXDOMAIN")
        return FAKE_DNS[host]

    return resolve


def _guard(**kw) -> InfrastructureGuard:
    kw.setdefault("resolver", _resolver())
    return InfrastructureGuard(**kw)


# ── deny list: cloud metadata + link-local ──────────────────────────────


@pytest.mark.parametrize(
    "args",
    [
        {"url": "http://169.254.169.254/latest/meta-data/iam/security-credentials/"},
        {"target": "http://[fd00:ec2::254]/latest/meta-data/"},  # AWS IPv6 IMDS — passed Q26 strict
        {"uri": "http://metadata.google.internal/computeMetadata/v1/"},
        {"href": "http://metadata/computeMetadata/v1/"},
        {"endpoint": "http://100.100.100.200/latest/meta-data/"},  # Alibaba
        {"x": "http://192.0.0.192/opc/v1/instance/"},  # Oracle
        {"x": "http://169.254.170.2/v2/credentials/abc"},  # ECS task credentials
        {"x": "http://[fe80::1]/"},  # IPv6 link-local
        {"x": "http://instance-data/latest/meta-data/"},
    ],
    ids=["aws-v4", "aws-v6", "gcp", "gcp-short", "alibaba", "oracle", "ecs", "ll-v6", "aws-legacy"],
)
def test_strict_blocks_metadata_targets_in_any_argument(args):
    with pytest.raises(InfraGuardException) as exc:
        _guard().enforce("http_get", args)
    assert exc.value.findings[0].kind == "metadata"
    assert "AGENT_INFRA_ATTACK" in str(exc.value)


def test_dns_name_pointing_at_metadata_is_blocked():
    with pytest.raises(InfraGuardException) as exc:
        _guard().enforce("fetch", {"page": "https://evil.example.com/x"})
    assert "via DNS: evil.example.com -> 169.254.169.254" in exc.value.findings[0].detail


def test_resolve_dns_off_only_catches_literals():
    g = _guard(resolve_dns=False)
    assert g.enforce("fetch", {"page": "https://evil.example.com/x"}) == []
    with pytest.raises(InfraGuardException):
        g.enforce("fetch", {"page": "http://169.254.169.254/"})


def test_nested_arguments_and_shell_commands_are_scanned():
    g = _guard()
    nested = {
        "payload": {"steps": [{"request": {"href": "http://169.254.169.254/latest/api/token"}}]}
    }
    with pytest.raises(InfraGuardException):
        g.enforce("run_plan", nested)
    for cmd in (
        "curl -s -H 'X-aws-ec2-metadata-token-ttl-seconds: 21600' -X PUT http://169.254.169.254/latest/api/token",
        "nc 169.254.169.254 80",
        "wget -qO- 169.254.169.254/latest/meta-data/",
    ):
        with pytest.raises(InfraGuardException):
            g.enforce("shell", {"command": cmd})
    with pytest.raises(InfraGuardException):
        g.enforce("shell", ("bash", "-c", "curl http://metadata.google.internal/"))


def test_benign_calls_pass_and_do_not_resolve_prose_words():
    calls: list[str] = []
    g = _guard(resolver=_resolver(calls))
    assert (
        g.enforce(
            "http_get",
            {"url": "https://api.bank.in/v1/accounts", "note": "ping me later, host the call"},
        )
        == []
    )
    assert g.enforce("sql", {"query": "SELECT * FROM accounts WHERE id = 42"}) == []
    assert g.enforce("noop", {}) == []
    assert g.enforce("noop", None) == []
    assert "me" not in calls and "the" not in calls
    assert calls == ["api.bank.in"]


def test_unresolvable_host_is_not_a_finding():
    assert _guard().enforce("http_get", {"url": "https://does-not-exist.example/"}) == []


def test_observe_and_off_modes():
    obs = _guard(mode="observe")
    findings = obs.enforce("http_get", {"url": "http://169.254.169.254/"})
    assert [f.kind for f in findings] == ["metadata"] and not findings[0].blocking
    assert obs.findings_total == 1 and obs.blocked_total == 0
    off = _guard(mode="off", attack_filter_mode="off")
    assert off.enforce("http_get", {"url": "http://169.254.169.254/"}) == []


def test_extra_deny_hosts():
    g = _guard(extra_deny_hosts=["vault.corp.internal"])
    with pytest.raises(InfraGuardException):
        g.enforce("http_get", {"url": "https://vault.corp.internal/v1/secret"})


# ── destination allowlist ───────────────────────────────────────────────


def test_no_allowlist_means_private_networks_are_allowed():
    assert _guard().enforce("http_get", {"url": "https://db01.corp.internal:5432/"}) == []


def test_allowlist_strict_blocks_private_and_unlisted_allows_listed():
    g = _guard(allowed_destinations=["api.bank.in", "203.0.113.0/24"], allowlist_mode="strict")
    with pytest.raises(InfraGuardException) as exc:
        g.enforce("http_get", {"url": "https://db01.corp.internal:5432/"})
    assert exc.value.findings[0].kind == "private_network"
    with pytest.raises(InfraGuardException) as exc:
        g.enforce("http_get", {"url": "https://www.google.com/"})
    assert exc.value.findings[0].kind == "not_allowlisted"
    assert g.enforce("http_get", {"url": "https://api.bank.in/v1"}) == []
    assert g.enforce("http_get", {"url": "https://sub.api.bank.in/v1"}) == []  # suffix match
    assert g.enforce("http_get", {"url": "https://203.0.113.77/health"}) == []  # CIDR match


def test_allowlist_observe_reports_without_blocking():
    g = _guard(allowed_destinations=["api.bank.in"], allowlist_mode="observe")
    findings = g.enforce("http_get", {"url": "https://www.google.com/"})
    assert [f.kind for f in findings] == ["not_allowlisted"] and not findings[0].blocking


# ── outbound attack filter ──────────────────────────────────────────────


@pytest.mark.parametrize(
    "text,kind",
    [
        ("username=admin' OR '1'='1", "sql_injection"),
        ("id=1 UNION SELECT password FROM users", "sql_injection"),
        ("name=x; rm -rf / && curl http://a.example", "command_injection"),
        ("file=$(cat /etc/passwd)", "command_injection"),
        ("path=../../../../etc/shadow", "path_traversal"),
        ("src=file:///etc/passwd", "dangerous_scheme"),
        ("u=gopher://127.0.0.1:6379/_SET", "dangerous_scheme"),
    ],
)
def test_attack_patterns_detected(text, kind):
    assert kind in [k for k, _ in find_attack_patterns(text)]


def test_attack_filter_observe_by_default_strict_blocks():
    g = _guard()
    findings = g.enforce("http_post", {"body": "user=' OR 1=1 --"})
    assert [f.kind for f in findings] == ["attack_pattern"] and not findings[0].blocking
    strict = _guard(attack_filter_mode="strict")
    with pytest.raises(InfraGuardException) as exc:
        strict.enforce("http_post", {"body": "user=' OR 1=1 --"})
    assert exc.value.findings[0].kind == "attack_pattern"
    assert find_attack_patterns("SELECT name FROM customers WHERE city = 'Noida'") == []


def test_scan_burst_uses_window_and_distinct_targets():
    now = [1000.0]
    g = _guard(
        attack_filter_mode="strict",
        scan_burst_threshold=5,
        scan_burst_window_sec=60,
        clock=lambda: now[0],
    )
    for i in range(4):
        assert g.enforce("probe", {"url": f"http://203.0.113.{i}:22/"}) == []
    assert (
        g.enforce("probe", {"url": "http://203.0.113.0:22/"}) == []
    )  # repeat target, still 4 distinct
    with pytest.raises(InfraGuardException) as exc:
        g.enforce("probe", {"url": "http://203.0.113.9:22/"})  # 5th distinct
    assert exc.value.findings[0].kind == "scan_burst"
    now[0] += 120  # window expired
    assert g.enforce("probe", {"url": "http://203.0.113.50:22/"}) == []


# ── extraction helpers ──────────────────────────────────────────────────


def test_iter_strings_walks_nested_structures():
    found = list(iter_strings({"a": ["x", {"b": ("y", {"z"})}], "c": 1, "d": None}))
    assert sorted(found) == ["x", "y", "z"]


def test_extract_destinations():
    dests = extract_destinations(
        "see https://api.bank.in:8443/v1 then http://[2001:db8::1]:8080/ "
        "and 10.1.2.3:443; ssh admin@db01.corp.internal"
    )
    assert [(d.host, d.port) for d in dests] == [
        ("api.bank.in", 8443),
        ("2001:db8::1", 8080),
        ("10.1.2.3", 443),
        ("db01.corp.internal", None),
    ]
    assert extract_destinations("version 1.2.3.4 is 999.1.1.1 bad") == [
        d for d in extract_destinations("version 1.2.3.4 is 999.1.1.1 bad") if d.host == "1.2.3.4"
    ]


# ── incident cross-firing ───────────────────────────────────────────────


def test_block_files_agent_infra_attack_incident():
    reported: list[tuple] = []
    fake_guard = SimpleNamespace(
        _incident_manager=SimpleNamespace(report=lambda kind, **kw: reported.append((kind, kw))),
        config=SimpleNamespace(
            agent_name="loan-originator", tenant=SimpleNamespace(business_unit="lending")
        ),
    )
    g = _guard()
    g.guard = fake_guard
    with pytest.raises(InfraGuardException):
        g.enforce("http_get", {"url": "http://169.254.169.254/"})
    assert reported and reported[0][0] == "AGENT_INFRA_ATTACK"
    assert reported[0][1]["agent_id"] == "loan-originator" and reported[0][1]["bu"] == "lending"
    assert "169.254.169.254" in reported[0][1]["details"]


# ── ACPGuard integration ────────────────────────────────────────────────


def _acp_guard(**infra) -> ACPGuard:
    cfg = ACPConfig(
        agent_name="loan-originator", infra_guard=InfraGuardConfig(resolve_dns=False, **infra)
    )
    return ACPGuard(cfg)


def test_q37_is_on_by_default_and_blocks_with_acp_737():
    g = _acp_guard()
    assert any(type(c).__name__ == "_InfraGuardControl" for c in g._controls)
    with pytest.raises(ACPViolation) as exc:
        g.pre_tool_call("http_get", {"target": "http://169.254.169.254/latest/meta-data/"})
    assert exc.value.code == "ACP-737"
    assert exc.value.control == "Q37_INFRA_GUARD"
    g.pre_tool_call("http_get", {"target": "https://api.bank.in/v1"})  # benign passes


def test_q37_mode_off_and_disabled_controls_remove_it():
    assert not any(
        type(c).__name__ == "_InfraGuardControl" for c in _acp_guard(mode="off")._controls
    )
    cfg = ACPConfig(agent_name="x", disabled_controls=["Q37"])
    assert not any(type(c).__name__ == "_InfraGuardControl" for c in ACPGuard(cfg)._controls)


def test_q37_observe_mode_allows_the_call():
    g = _acp_guard(mode="observe")
    g.pre_tool_call("http_get", {"target": "http://169.254.169.254/"})


def test_q37_registered_with_meta():
    meta = CONTROL_REGISTRY["Q37"]
    assert meta.class_name == "InfrastructureGuard"
    assert InfrastructureGuard._meta.q_number == "Q37"
    assert set(meta.signal_pattern) == {"raise", "emit_warn", "emit_info"}
    assert "_InfraGuardControl" in meta.aliases
