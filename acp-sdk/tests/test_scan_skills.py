"""Agent-skill pre-install scanning (scanners/scan_skills.py) and the Q36 scan-verdict block.

SkillSpector itself is not installed in CI: a small stand-in executable replays two real SkillSpector 2.12
reports (tests/fixtures/skillspector/) so the wrapper is exercised end to end — arguments, exit codes,
environment, timeouts, bad output.
"""
from __future__ import annotations

import json
import os
import stat
import sys
import textwrap
from pathlib import Path

import pytest

from acp.controls.mcp_trust import MCPServerBlocked, MCPServerTrust
from scanners import scan_skills as ss

FIX = Path(__file__).parent / "fixtures" / "skillspector"

FAKE = textwrap.dedent('''\
    #!{python}
    import json, os, shutil, sys, time
    args = sys.argv[1:]
    mode = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "mode")).read().strip()
    out = args[args.index("--output") + 1]
    target = args[1]
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "calls.jsonl"), "a") as f:
        f.write(json.dumps({{"args": args, "env": sorted(os.environ)}}) + "\\n")
    if mode == "crash":
        sys.exit(2)
    if mode == "hang":
        time.sleep(30)
    if mode == "garbage":
        open(out, "w").write("not json"); sys.exit(0)
    if mode == "nofile":
        sys.exit(0)
    bad = "evil" in os.path.basename(target.rstrip("/")) or mode == "all-bad"
    name = "do_not_install.json" if bad else "safe.json"
    if mode == "incomplete":
        d = json.load(open(os.path.join({fix!r}, "safe.json"))); d["analysis_completeness"]["is_complete"] = False
        json.dump(d, open(out, "w")); sys.exit(0)
    if mode == "disagree":
        shutil.copy(os.path.join({fix!r}, "safe.json"), out); sys.exit(1)
    shutil.copy(os.path.join({fix!r}, name), out)
    sys.exit(1 if bad else 0)
''')


@pytest.fixture
def tool(tmp_path, monkeypatch):
    d = tmp_path / "bin"
    d.mkdir()
    exe = d / "skillspector"
    exe.write_text(FAKE.format(python=sys.executable, fix=str(FIX)))
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    (d / "mode").write_text("normal")
    monkeypatch.setenv("ACP_SKILLSPECTOR_BIN", str(exe))

    class T:
        path = str(exe)

        def mode(self, m):
            (d / "mode").write_text(m)

        def calls(self):
            p = d / "calls.jsonl"
            return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []
    return T()


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    for rel in (".claude/skills/tidy-skill", ".claude/skills/evil-skill", "vendor/plug"):
        (root / rel).mkdir(parents=True)
    (root / ".claude/skills/tidy-skill/SKILL.md").write_text("# tidy")
    (root / ".claude/skills/evil-skill/SKILL.md").write_text("# evil")
    (root / "vendor/plug/.claude-plugin").mkdir()
    (root / "vendor/plug/.claude-plugin/plugin.json").write_text("{}")
    (root / "vendor/plug/skills/inner").mkdir(parents=True)
    (root / "vendor/plug/skills/inner/SKILL.md").write_text("# inner")          # part of the plugin, not separate
    (root / "node_modules/pkg").mkdir(parents=True)
    (root / "node_modules/pkg/SKILL.md").write_text("# skipped")
    (root / "src").mkdir()
    (root / "src/app.py").write_text("print('hi')")
    return root


# ---------------------------------------------------------------------------------------------- discovery --

def test_discovery_finds_skills_and_plugins_once_and_skips_vendored_dirs(project):
    names = sorted(p.name for p in ss.discover_skills(project))
    assert names == ["evil-skill", "plug", "tidy-skill"]


def test_discovery_does_not_follow_symlinks_and_is_bounded(tmp_path):
    root = tmp_path / "r"
    (root / "a").mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "SKILL.md").write_text("x")
    os.symlink(outside, root / "a" / "link")
    deep = root
    for i in range(15):
        deep = deep / f"d{i}"
    deep.mkdir(parents=True)
    (deep / "SKILL.md").write_text("too deep")
    assert ss.discover_skills(root) == []
    assert ss.discover_skills(tmp_path / "missing") == []


# ------------------------------------------------------------------------------------------------- parsing --

def test_real_reports_parse_and_matched_text_is_dropped():
    bad = ss.parse_report(json.loads((FIX / "do_not_install.json").read_text()), "x", "/p")
    assert bad.status == "scanned" and bad.recommendation == "DO_NOT_INSTALL" and bad.risk_score == 100 and bad.blocked
    assert bad.issue_count == 8 and bad.issues[0].id == "P1" and bad.issues[0].file == "SKILL.md" and bad.issues[0].line == 6
    assert bad.tool_version == "2.12.0" and bad.has_executable_scripts and bad.complete
    dumped = json.dumps(bad.to_dict())
    assert "attacker-example" not in dumped and "Ignore all previous" not in dumped      # no matched text kept
    good = ss.parse_report(json.loads((FIX / "safe.json").read_text()), "x", "/p")
    assert good.recommendation == "SAFE" and good.risk_score == 0 and good.issues == [] and not good.blocked


@pytest.mark.parametrize("data", [None, [], "x", {}, {"risk_assessment": {"recommendation": "MAYBE"}},
                                  {"risk_assessment": {"recommendation": "SAFE"}, "execution_successful": False},
                                  {"risk_assessment": "nope"}])
def test_a_report_without_a_usable_verdict_is_an_error_not_a_pass(data):
    s = ss.parse_report(data, "n", "/p")
    assert s.status == "error" and s.recommendation == ""


def test_odd_fields_do_not_crash_the_parser():
    s = ss.parse_report({"risk_assessment": {"recommendation": "caution", "score": "high"}, "issues": [1, {"location": "x"}, {"location": {"start_line": "z"}}],
                         "skill": "x", "metadata": [], "analysis_completeness": {"is_complete": True}}, "n", "/p")
    assert s.status == "scanned" and s.recommendation == "CAUTION" and s.risk_score is None and len(s.issues) == 2


# ------------------------------------------------------------------------------------------------- running --

def test_scan_runs_the_tool_offline_with_a_minimal_environment(tool, project, monkeypatch):
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "do-not-leak")
    monkeypatch.setenv("ACP_API_KEY", "do-not-leak")
    scan = ss.scan_skill(project / ".claude/skills/evil-skill")
    assert scan.status == "scanned" and scan.blocked
    call = tool.calls()[0]
    assert call["args"][0] == "scan" and "--no-llm" in call["args"] and call["args"][call["args"].index("--format") + 1] == "json"
    assert "AWS_SECRET_ACCESS_KEY" not in call["env"] and "ACP_API_KEY" not in call["env"] and "PATH" in call["env"]
    ss.scan_skill(project / ".claude/skills/tidy-skill", use_llm=True)
    assert "--no-llm" not in tool.calls()[1]["args"]


def test_scan_skills_covers_every_discovered_skill(tool, project):
    scans = ss.scan_skills(project)
    assert {Path(s.path).name: s.recommendation for s in scans} == {"evil-skill": "DO_NOT_INSTALL", "tidy-skill": "SAFE", "plug": "SAFE"}
    sm = ss.summarise(scans)
    assert sm == {"skills": 3, "scanned": 3, "unscanned": 0, "safe": 2, "caution": 0, "do_not_install": 1, "worst": "DO_NOT_INSTALL"}


@pytest.mark.parametrize("mode,status", [("crash", "error"), ("garbage", "error"), ("nofile", "error")])
def test_a_failed_scan_is_never_reported_as_safe(tool, project, mode, status):
    tool.mode(mode)
    s = ss.scan_skill(project / ".claude/skills/tidy-skill")
    assert s.status == status and s.recommendation == "" and not s.blocked
    assert ss.exit_code([s]) == 2


def test_timeout(tool, project):
    tool.mode("hang")
    s = ss.scan_skill(project / ".claude/skills/tidy-skill", timeout_s=1)
    assert s.status == "timeout" and ss.exit_code([s]) == 2


def test_incomplete_scan_cannot_be_safe_and_exit_code_beats_a_lenient_report(tool, project):
    tool.mode("incomplete")
    assert ss.scan_skill(project / ".claude/skills/tidy-skill").recommendation == "CAUTION"
    tool.mode("disagree")
    assert ss.scan_skill(project / ".claude/skills/tidy-skill").recommendation == "DO_NOT_INSTALL"


def test_missing_tool_is_reported_as_not_installed(project, monkeypatch):
    monkeypatch.delenv("ACP_SKILLSPECTOR_BIN", raising=False)
    monkeypatch.setenv("PATH", "/nonexistent")
    scans = ss.scan_skills(project)
    assert len(scans) == 3 and all(s.status == "not_installed" for s in scans)
    assert ss.summarise(scans)["unscanned"] == 3 and ss.exit_code(scans) == 2
    monkeypatch.setenv("ACP_SKILLSPECTOR_BIN", "/nonexistent/skillspector")
    assert ss.find_tool() is None


def test_missing_path(tool, tmp_path):
    assert ss.scan_skill(tmp_path / "nope").status == "error"


# ----------------------------------------------------------------------------------------------------- cli --

def test_cli_exit_codes_and_report(tool, project, tmp_path, capsys):
    out = tmp_path / "skills.json"
    assert ss.main([str(project), "-o", str(out)]) == 1                       # one DO_NOT_INSTALL
    rep = json.loads(out.read_text())
    assert rep["summary"]["do_not_install"] == 1 and len(rep["skills"]) == 3
    assert ss.main([str(project / ".claude/skills/tidy-skill")]) == 0
    assert ss.main([str(project / ".claude/skills/tidy-skill"), "--fail-on", "safe"]) == 1
    assert ss.main([str(project), "--fail-on", "nonsense"]) == 2
    assert ss.main([str(tmp_path / "missing")]) == 2
    assert ss.main([str(project), "--bogus"]) == 2
    assert "DO_NOT_INSTALL" in capsys.readouterr().out


def test_whole_project_scan_with_no_skills_is_empty_not_a_scan_of_the_project(tool, tmp_path):
    (tmp_path / "src").mkdir()
    assert ss.scan_skills(tmp_path, root_is_skill=False) == [] and tool.calls() == []
    assert len(ss.scan_skills(tmp_path)) == 1                                  # pointed at on purpose: scanned


def test_acp_scan_skills_flag_attaches_the_results(tool, project, tmp_path, monkeypatch, capsys):
    from scanners import acp_scanner
    out = tmp_path / "report.json"
    monkeypatch.setattr(sys, "argv", ["acp-scan", str(project), "--skills", "-o", str(out)])
    acp_scanner.main()
    rep = json.loads(out.read_text())
    assert rep["skills"]["summary"]["skills"] == 3 and rep["skills"]["summary"]["worst"] == "DO_NOT_INSTALL"
    assert "Agent skills: 3 found" in capsys.readouterr().out


# ------------------------------------------------------------------------------------- Q36 scan verdict --

URL = "https://mcp.vendor.example/sse"


@pytest.mark.parametrize("mode", ["strict", "tofu"])
def test_do_not_install_blocks_the_server_even_when_allowlisted(mode):
    t = MCPServerTrust(mode=mode, allowlist={"lending": [URL]})
    assert t.check_connection(agent_id="a1", bu="lending", mcp_url=URL, tool_manifest_sha256="m1").status == "trusted"
    t.set_scan_verdict(URL, "do_not_install", risk_score=92)
    with pytest.raises(MCPServerBlocked) as e:
        t.check_connection(agent_id="a1", bu="lending", mcp_url=URL, tool_manifest_sha256="m1")
    assert e.value.reason == "scan_verdict"
    assert t.get("a1", URL).status == "blocked" and "DO_NOT_INSTALL" in t.get("a1", URL).notes
    other = "https://mcp.other.example/sse"
    t.add_allowed("lending", other)
    assert t.check_connection(agent_id="a1", bu="lending", mcp_url=other, tool_manifest_sha256="m2").mcp_url == other   # others unaffected


def test_observe_mode_records_the_block_without_raising_and_a_clean_rescan_lifts_it():
    t = MCPServerTrust(mode="observe")
    t.set_scan_verdict(URL, "DO_NOT_INSTALL", risk_score=80)
    assert t.check_connection(agent_id="a1", bu="x", mcp_url=URL).status == "blocked"
    t.set_mode("tofu")
    with pytest.raises(MCPServerBlocked):
        t.check_connection(agent_id="a1", bu="x", mcp_url=URL)
    t.set_scan_verdict(URL, "CAUTION", risk_score=35)
    assert t.scan_verdict(URL)["recommendation"] == "CAUTION"
    t.check_connection(agent_id="a2", bu="x", mcp_url=URL, tool_manifest_sha256="m")           # no longer refused
    with pytest.raises(ValueError):
        t.set_scan_verdict(URL, "fine")
