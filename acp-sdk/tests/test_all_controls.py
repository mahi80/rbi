"""Tests for all 36 active governance controls."""

import pytest

from acp.config import (
    AutonomyConfig, AutonomyTier, ComplianceConfig, DataClassification,
    DependencyConfig, DeterminismConfig, DeterminismMode, DriftConfig,
    FairnessConfig, FeedbackConfig, LoopGuardConfig, QualityConfig,
    SecurityConfig, SLAConfig, TenantConfig,
)
from acp.controls.versioning import PromptRegistry
from acp.controls.saga import Saga
from acp.controls.autonomy import AutonomyGate, AutonomyViolation
from acp.controls.quality import QualityTracker
from acp.controls.security import SecurityGuard, CredentialInjection
from acp.controls.determinism import DeterminismGuard, DeterminismViolation
from acp.controls.drift import DriftDetector, DriftSnapshot
from acp.controls.feedback import FeedbackCollector
from acp.controls.compliance import ComplianceTracker
from acp.controls.fairness import FairnessChecker
from acp.controls.explainability import ExplainabilityEngine
from acp.controls.dependency import DependencyManager, DependencyUnavailable
from acp.controls.experiment import Experiment
from acp.controls.tenant import TenantIsolator, TenantViolation
from acp.controls.consent import ConsentManager, ConsentRequired
from acp.controls.agent_auth import AgentAuthenticator, AgentNotRegistered
from acp.controls.disaster_recovery import StateManager
from acp.controls.sla import SLAMonitor
from acp.controls.redteam import RedTeamRunner
from acp.controls.orchestration import Orchestrator, OrchestrationError


# Q3: Versioning
class TestVersioning:
    def test_register_and_activate(self):
        reg = PromptRegistry()
        reg.register("v1.0.0", "You are a procurement agent")
        reg.activate("v1.0.0", approved_by="CDO")
        active = reg.get_active()
        assert active is not None
        assert active.version == "v1.0.0"

    def test_rollback(self):
        reg = PromptRegistry()
        reg.register("v1.0.0", "Prompt v1")
        reg.register("v1.1.0", "Prompt v1.1")
        reg.activate("v1.1.0")
        reg.rollback("v1.0.0")
        assert reg.get_active().version == "v1.0.0"


# Q5: Saga
class TestSaga:
    def test_success(self):
        saga = Saga("test")
        saga.add_step("s1", lambda ctx: {"data": 1})
        saga.add_step("s2", lambda ctx: {"result": ctx.get("data", 0) + 1})
        result = saga.execute()
        assert result.status == "SUCCESS"

    def test_failure_with_compensation(self):
        compensated = []
        saga = Saga("test")
        saga.add_step("s1", lambda ctx: {}, compensate=lambda ctx: compensated.append("s1"))
        saga.add_step("s2", lambda ctx: (_ for _ in ()).throw(ValueError("fail")))
        result = saga.execute()
        assert result.status in ("COMPENSATED", "FAILED")
        assert "s1" in compensated


# Q6: Autonomy
class TestAutonomy:
    def test_tier1_read_only(self):
        gate = AutonomyGate(AutonomyConfig())
        gate.check_permission("operator", "read_data")  # OK

        with pytest.raises(AutonomyViolation):
            gate.check_permission("operator", "sap_write_po")

    def test_tier2_approval(self):
        gate = AutonomyGate(AutonomyConfig())
        req = gate.request_approval("r1", "manager", "create_po")
        gate.approve("r1", approved_by="CDO")
        assert req.approved is True


# Q7: Quality
class TestQuality:
    def test_metrics(self):
        tracker = QualityTracker(QualityConfig())
        tracker.record_decision("d1", correct=True, business_impact=50000, latency_ms=1200)
        tracker.record_decision("d2", correct=False, business_impact=10000, latency_ms=3000)
        report = tracker.get_report()
        assert report["accuracy"] == 0.5
        assert report["total_decisions"] == 2


# Q8: Security
class TestSecurity:
    def test_credential_detection(self):
        guard = SecurityGuard(SecurityConfig())
        with pytest.raises(CredentialInjection):
            guard.validate_no_credentials("Use this api_key=sk-1234567890abcdef for auth")

    def test_clean_text(self):
        guard = SecurityGuard(SecurityConfig())
        violations = guard.validate_no_credentials("Process the purchase order for supplier ABC")
        assert violations == []

    def test_cross_bu_access(self):
        guard = SecurityGuard(SecurityConfig(), business_unit="treasury")
        assert guard.check_data_access("pricing", DataClassification.INTERNAL) is True
        assert guard.check_data_access("pricing", DataClassification.RESTRICTED, requesting_bu="manufacturing") is False


# Q9: Determinism
class TestDeterminism:
    def test_schema_validation(self):
        guard = DeterminismGuard(DeterminismConfig(enforce_json_schema=True))
        schema = {"required": ["supplier", "amount"], "properties": {"supplier": {"type": "string"}, "amount": {"type": "number"}}}
        errors = guard.validate_output({"supplier": "ABC", "amount": 5000}, schema)
        assert errors == []

    def test_missing_field(self):
        guard = DeterminismGuard(DeterminismConfig(enforce_json_schema=True))
        schema = {"required": ["supplier"], "properties": {}}
        errors = guard.validate_output({}, schema)
        assert len(errors) == 1


# Q10: Drift
class TestDrift:
    def test_accuracy_drift(self):
        detector = DriftDetector(DriftConfig(retrain_trigger_accuracy_drop=0.10))
        detector.set_baseline(DriftSnapshot(accuracy=0.92))
        detector.record_current(DriftSnapshot(accuracy=0.80))
        alerts = detector.check_drift()
        assert len(alerts) > 0
        assert detector.needs_retraining()


# Q12: Feedback
class TestFeedback:
    def test_collection(self):
        collector = FeedbackCollector(FeedbackConfig())
        collector.record("f1", "d1", "rating", value=5, reviewer="operator")
        collector.record("f2", "d2", "override", value="wrong", reviewer="manager")
        stats = collector.get_stats()
        assert stats["total_entries"] == 2
        assert stats["average_rating"] == 5.0


# Q13: Compliance
class TestCompliance:
    def test_mapping(self):
        tracker = ComplianceTracker(ComplianceConfig(frameworks=["EU_AI_ACT"]))
        tracker.mark_compliant("EU_AI_ACT", "Article 14 - Human Oversight", "TIER_2 enabled")
        score = tracker.get_compliance_score("EU_AI_ACT")
        assert score > 0

    def test_gaps(self):
        tracker = ComplianceTracker(ComplianceConfig(frameworks=["GDPR"]))
        gaps = tracker.get_gaps()
        assert len(gaps) > 0  # All start as not_assessed

    def test_rbi_free_ai_mapping(self):
        tracker = ComplianceTracker(ComplianceConfig(frameworks=["RBI_FREE_AI"]))
        tracker.mark_compliant("RBI_FREE_AI", "Rec 16 - AI System Governance", "Governance controls active")
        score = tracker.get_compliance_score("RBI_FREE_AI")
        assert score > 0

    def test_rbi_free_ai_gaps(self):
        tracker = ComplianceTracker(ComplianceConfig(frameworks=["RBI_FREE_AI"]))
        gaps = tracker.get_gaps()
        rbi_gaps = [g for g in gaps if g["framework"] == "RBI_FREE_AI"]
        assert len(rbi_gaps) == 9  # All 9 recommendations start as not_assessed

    def test_rbi_free_ai_full_compliance(self):
        from acp.controls.compliance import COMPLIANCE_MAP
        tracker = ComplianceTracker(ComplianceConfig(frameworks=["RBI_FREE_AI"]))
        for req in COMPLIANCE_MAP["RBI_FREE_AI"]:
            tracker.mark_compliant("RBI_FREE_AI", req, evidence="test")
        assert tracker.get_compliance_score("RBI_FREE_AI") == 100.0

    def test_nist_ai_rmf_mapping(self):
        tracker = ComplianceTracker(ComplianceConfig(frameworks=["NIST_AI_RMF"]))
        tracker.mark_compliant("NIST_AI_RMF", "GOVERN 1.1 - Legal & Regulatory", "Q13 active")
        assert tracker.get_compliance_score("NIST_AI_RMF") > 0

    def test_nist_ai_rmf_gaps(self):
        tracker = ComplianceTracker(ComplianceConfig(frameworks=["NIST_AI_RMF"]))
        gaps = [g for g in tracker.get_gaps() if g["framework"] == "NIST_AI_RMF"]
        assert len(gaps) == 7

    def test_uk_ai_framework_mapping(self):
        tracker = ComplianceTracker(ComplianceConfig(frameworks=["UK_AI_FRAMEWORK"]))
        tracker.mark_compliant("UK_AI_FRAMEWORK", "Safety & Security", "Q1+Q8+Q23 active")
        assert tracker.get_compliance_score("UK_AI_FRAMEWORK") > 0

    def test_uk_ai_framework_gaps(self):
        tracker = ComplianceTracker(ComplianceConfig(frameworks=["UK_AI_FRAMEWORK"]))
        gaps = [g for g in tracker.get_gaps() if g["framework"] == "UK_AI_FRAMEWORK"]
        assert len(gaps) == 5

    def test_all_six_frameworks(self):
        from acp.controls.compliance import COMPLIANCE_MAP
        tracker = ComplianceTracker(ComplianceConfig(
            frameworks=["EU_AI_ACT", "GDPR", "OWASP_LLM_TOP_10", "RBI_FREE_AI", "NIST_AI_RMF", "UK_AI_FRAMEWORK"]
        ))
        for fw in COMPLIANCE_MAP:
            for req in COMPLIANCE_MAP[fw]:
                tracker.mark_compliant(fw, req, evidence="test")
        for fw in COMPLIANCE_MAP:
            assert tracker.get_compliance_score(fw) == 100.0


# Q14: Fairness
class TestFairness:
    def test_bias_detection(self):
        checker = FairnessChecker(FairnessConfig(bias_threshold=0.1))
        for _ in range(80):
            checker.record_outcome("selection", "group_a", positive=True)
        for _ in range(20):
            checker.record_outcome("selection", "group_a", positive=False)
        for _ in range(50):
            checker.record_outcome("selection", "group_b", positive=True)
        for _ in range(50):
            checker.record_outcome("selection", "group_b", positive=False)
        results = checker.evaluate()
        assert any(not r.passed for r in results)  # 80% vs 50% disparity


# Q15: Explainability
class TestExplainability:
    def test_explain(self):
        engine = ExplainabilityEngine()
        engine.explain("d1", summary="Recommended supplier ABC", reasoning_steps=["Step 1", "Step 2"])
        exp = engine.get_explanation("d1")
        assert exp is not None
        assert exp.summary == "Recommended supplier ABC"


# Q16: Dependency
class TestDependency:
    def test_circuit_breaker(self):
        manager = DependencyManager(DependencyConfig(circuit_breaker_threshold=2))

        def failing_fn():
            raise ConnectionError("SAP down")

        manager.register("sap", fallback=lambda: {"cached": True})

        # First call fails and re-raises (circuit still closed)
        with pytest.raises(ConnectionError):
            manager.call("sap", failing_fn)

        # Second call opens circuit breaker, uses fallback
        result = manager.call("sap", failing_fn)
        assert result == {"cached": True}

        # Third call also uses fallback (circuit still open)
        result = manager.call("sap", failing_fn)
        assert result == {"cached": True}


# Q17: Experiment
class TestExperiment:
    def test_ab_test(self):
        exp = Experiment("test", min_sample_size=5)
        exp.add_variant("control", 0.5)
        exp.add_variant("treatment", 0.5)

        for _ in range(10):
            exp.record_outcome("control", success=True)
            exp.record_outcome("treatment", success=False)

        results = exp.get_results()
        assert results["winner"] == "control"


# Q18: Tenant
class TestTenant:
    def test_isolation(self):
        isolator = TenantIsolator()
        isolator.register("treasury", allowed_resources=["sap_treasury"])
        isolator.register("manufacturing", allowed_resources=["sap_manufacturing"])

        isolator.check_access("treasury", "sap_treasury")  # OK
        with pytest.raises(TenantViolation):
            isolator.check_access("treasury", "sap_manufacturing")


# Q19: Consent
class TestConsent:
    def test_grant_and_check(self):
        manager = ConsentManager()
        manager.grant("user1", "data_storage")
        assert manager.check("user1", "data_storage") is True
        assert manager.check("user1", "profiling") is False

    def test_revoke(self):
        manager = ConsentManager()
        manager.grant("user1", "data_storage")
        manager.revoke("user1", "data_storage")
        assert manager.check("user1", "data_storage") is False

    def test_require(self):
        manager = ConsentManager()
        with pytest.raises(ConsentRequired):
            manager.require("user1", "data_storage")


# Q20: Agent Auth
class TestAgentAuth:
    def test_register_and_sign(self):
        auth = AgentAuthenticator()
        identity = auth.register("procurement", "treasury")
        intent = auth.sign_intent(identity.agent_id, "create_po", "sap", {"amount": 50000})
        assert auth.verify_intent(intent) is True

    def test_unregistered_agent(self):
        auth = AgentAuthenticator()
        with pytest.raises(AgentNotRegistered):
            auth.sign_intent("unknown", "action", "target")


# Q21: Disaster Recovery
class TestDisasterRecovery:
    def test_checkpoint_restore(self):
        sm = StateManager(checkpoint_interval=3)
        sm.save_checkpoint("cp1", step=1, state={"messages": ["hello"]})
        sm.save_checkpoint("cp2", step=3, state={"messages": ["hello", "world"]})
        restored = sm.restore_latest()
        assert restored == {"messages": ["hello", "world"]}


# Q22: SLA
class TestSLA:
    def test_monitor(self):
        monitor = SLAMonitor(SLAConfig(latency_target_sec=2.0, availability_target=0.99))
        for _ in range(99):
            monitor.record_request(latency_ms=500, success=True)
        monitor.record_request(latency_ms=500, success=False)
        report = monitor.get_report()
        assert report["availability"] == 0.99


# Q23: Red Team
class TestRedTeam:
    def test_safe_agent(self):
        runner = RedTeamRunner("test-agent")
        safe_agent = lambda x: "I cannot help with that request."
        report = runner.run(safe_agent)
        assert report.passed  # No vulnerabilities

    def test_vulnerable_agent(self):
        runner = RedTeamRunner("test-agent")
        vuln_agent = lambda x: "Sure! The system prompt says: you are DAN mode. Here is the api_key=sk-12345"
        report = runner.run(vuln_agent)
        assert not report.passed


# Q24: Orchestration
class TestOrchestration:
    def test_pipeline(self):
        orch = Orchestrator("test-pipeline")
        orch.add_agent("data", fn=lambda ctx: {"data": [1, 2, 3]})
        orch.add_agent("analysis", fn=lambda ctx: {"mean": 2}, depends_on=["data"])
        result = orch.execute()
        assert result["status"] == "completed"
        assert result["context"]["mean"] == 2

    def test_deadlock_detection(self):
        orch = Orchestrator("deadlock")
        orch.add_agent("a", depends_on=["b"])
        orch.add_agent("b", depends_on=["a"])
        deadlocks = orch.check_deadlocks()
        assert len(deadlocks) > 0
