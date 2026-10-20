"""Q26 DataResidencyGuard — regression tests for substring-matching bypasses.

Before this fix ``check_endpoint`` matched patterns anywhere in the raw
URL string, so:

  - any URL containing ``10.`` / ``172.`` / ``192.168`` was treated as
    internal and allowed, even in strict mode;
  - allowed domain suffixes like ``.in`` matched mid-host (``.inference``)
    or in the path / query;
  - the ``US`` rules allowed every ``.com``;
  - decentralized compute gateways (no verifiable jurisdiction) passed
    whenever they happened to contain an allowed substring.
"""

from __future__ import annotations

import pytest

from acp.controls.data_residency import (
    UNKNOWN_JURISDICTION,
    DataResidencyException,
    DataResidencyGuard,
)

from ._fakeguard import _FakeGuard


def _check(region: str, url: str, **kw):
    g = _FakeGuard()
    drg = DataResidencyGuard(agent_region=region, guard=g, **kw)
    v = drg.check_endpoint(url)
    assert len(g.events) == 1, "every check must emit exactly one audit row"
    return v, g.events[0].data


# ── Internal-address bypass ─────────────────────────────────────────


@pytest.mark.parametrize("url", [
    "https://gw-10.depin.xyz/v1/chat",
    "https://node172.example.xyz/infer",
    "https://192.168.evil.xyz/",
    "https://api.example.xyz/10.0.0.1",
    "https://evil.xyz/?next=http://127.0.0.1",
    "https://localhost.evil.xyz/",
    "https://10.0.0.1.nip.io/",
    "http://8.8.8.8/",
    "http://172.32.0.1/",       # just outside 172.16/12
    "http://169.254.169.254/",  # link-local / cloud metadata
])
def test_internal_lookalikes_are_not_internal(url):
    v, ev = _check("IN", url)
    assert v is not None, url
    assert ev["result"]["allowed"] is False


@pytest.mark.parametrize("url", [
    "http://localhost:8000/x",
    "http://127.0.0.1:8080/",
    "http://10.1.2.3/api",
    "http://172.16.0.5/",
    "http://172.31.255.254/",
    "http://192.168.1.10:9000/",
    "http://[::1]:8000/",
    "http://[fd00::1]/",
])
def test_real_internal_addresses_allowed(url):
    v, ev = _check("IN", url)
    assert v is None, url
    assert ev["result"]["outcome"] == "ALLOW_INTERNAL"


# ── Domain suffixes match the host only ─────────────────────────────


@pytest.mark.parametrize("url", [
    "https://api.inference.example.xyz/v1",
    "https://evil.xyz/path.in",
    "https://evil.xyz/?r=.in",
    "https://evil.xyz/#ap-south-1",
    "https://ap-south-1@evil.xyz/",
    "https://api.co.in.evil.xyz/",
    "https://bedrock.ap-southeast-1.amazonaws.com/",  # Singapore, not India
])
def test_in_allowlist_not_matched_outside_host_suffix(url):
    v, _ = _check("IN", url)
    assert v is not None, url
    assert v.outcome == "NOT_ALLOWLISTED"


@pytest.mark.parametrize("url", [
    "https://api.example.in/v1",
    "https://bank.co.in",
    "https://bedrock-runtime.ap-south-1.amazonaws.com/model",
    "https://s3.ap-south-2.amazonaws.com/bucket",
    "api.example.in:8443/path",  # bare host, no scheme
])
def test_in_allowlist_matches_real_hosts(url):
    v, ev = _check("IN", url)
    assert v is None, url
    assert ev["result"]["allowed"] is True


def test_blocked_region_in_path_does_not_block_indian_host():
    v, _ = _check("IN", "https://api.example.in/us-east-1/report")
    assert v is None


def test_blocked_region_in_host_blocks():
    v, _ = _check("IN", "https://s3.us-east-1.amazonaws.com/data")
    assert v is not None
    assert v.outcome == "BLOCKED_REGION"


# ── US rules no longer allow every .com ─────────────────────────────


def test_us_rejects_arbitrary_dot_com():
    v, _ = _check("US", "https://api.anything.com/v1")
    assert v is not None
    assert v.outcome == "NOT_ALLOWLISTED"


def test_us_allows_us_region_host():
    v, _ = _check("US", "https://s3.us-east-1.amazonaws.com/data")
    assert v is None


# ── Decentralized / permissionless compute → UNKNOWN_JURISDICTION ────


@pytest.mark.parametrize("url", [
    "https://flop.finance/v1/chat",
    "https://api.flop.finance/v1/chat",
    "https://gw.akash.network/",
])
def test_decentralized_gateway_denied_in_strict_mode(url):
    v, ev = _check("IN", url)
    assert v is not None
    assert v.outcome == UNKNOWN_JURISDICTION
    assert ev["result"]["outcome"] == UNKNOWN_JURISDICTION
    assert ev["result"]["allowed"] is False


def test_decentralized_gateway_lookalike_not_flagged():
    # notflop.finance is not a subdomain of flop.finance
    v, _ = _check("IN", "https://notflop.finance/")
    assert v.outcome == "NOT_ALLOWLISTED"


def test_decentralized_gateway_allowed_but_tagged_in_non_strict():
    v, ev = _check("IN", "https://api.flop.finance/v1", strict=False)
    assert v is None
    assert ev["result"]["allowed"] is True
    assert ev["result"]["outcome"] == UNKNOWN_JURISDICTION


def test_unknown_jurisdiction_deny_overridable_and_extendable():
    v, _ = _check("IN", "https://gw.my-depin.in/", unknown_jurisdiction_domains=["my-depin.in"])
    assert v is not None and v.outcome == UNKNOWN_JURISDICTION
    v, _ = _check("IN", "https://api.flop.finance/", strict=False, deny_unknown_jurisdiction=True)
    assert v is not None and v.outcome == UNKNOWN_JURISDICTION


def test_enforce_raises_on_unknown_jurisdiction():
    drg = DataResidencyGuard(agent_region="IN", guard=_FakeGuard())
    with pytest.raises(DataResidencyException) as exc:
        drg.enforce("https://api.flop.finance/v1")
    assert exc.value.violation.outcome == UNKNOWN_JURISDICTION


# ── Audit row shape ─────────────────────────────────────────────────


def test_audit_row_tags_q26_and_records_host():
    _, ev = _check("IN", "https://user:pw@api.example.in:8443/x?y=1")
    assert ev["args"]["host"] == "api.example.in"
    assert ev["metadata"]["acp_control_q"] == "Q26"


def test_unparseable_endpoint_denied_in_strict():
    v, ev = _check("IN", "https://")
    assert v is not None and v.outcome == "UNPARSEABLE"
    assert ev["result"]["allowed"] is False
