"""Tests for the control metadata registry (v23).

Guards the invariants that other code paths — report_generator compliance
mapping, matrix-doc generator, name normaliser — rely on. If any of these
fail, downstream code will silently miss controls or misattribute them.
"""
from __future__ import annotations

from acp.controls import (
    CONTROL_REGISTRY,
    ControlMeta,
    all_q_numbers,
    canonical_q_number,
    get_meta,
)
from acp.controls import (
    FairnessChecker,
    LoopGuard,
    StateManager,
    ToolPermissionMatrix,
)


def test_registry_has_37_entries():
    assert len(CONTROL_REGISTRY) == 37


def test_every_registered_control_is_attached_to_its_class():
    """Every Q-number in the registry must be attached as ._meta on the
    corresponding class. Catches typos + off-by-one between the registry
    and the _CONTROL_CLASSES loop."""
    missing = []
    for q, meta in CONTROL_REGISTRY.items():
        # Pull the class by canonical class_name from the acp.controls module
        import acp.controls as mod
        cls = getattr(mod, meta.class_name, None)
        if cls is None:
            missing.append(f"{q}: class {meta.class_name} not exported")
            continue
        if not hasattr(cls, "_meta"):
            missing.append(f"{q}: {meta.class_name} has no _meta attribute")
            continue
        attached = cls._meta
        if attached.q_number != q:
            missing.append(f"{q}: attached _meta has q_number={attached.q_number!r}")
    assert missing == [], "\n".join(missing)


def test_every_q_number_has_unique_class_name():
    """Two registry entries can't point to the same class or class_name."""
    seen: set[str] = set()
    for meta in CONTROL_REGISTRY.values():
        assert meta.class_name not in seen, f"duplicate class_name {meta.class_name}"
        seen.add(meta.class_name)


def test_q_numbers_are_Q1_through_Q37():
    assert all_q_numbers() == [f"Q{i}" for i in range(1, 38)]


def test_get_meta_resolves_q_number():
    m = get_meta("Q14")
    assert m is not None
    assert m.class_name == "FairnessChecker"
    assert m.short_name == "Fairness"


def test_get_meta_resolves_canonical_class_name():
    m = get_meta("FairnessChecker")
    assert m is not None
    assert m.q_number == "Q14"


def test_get_meta_resolves_legacy_alias_case_insensitive():
    # Dashboard runtime-monitor reports control_name like "_FairnessControl"
    # (SDK class-internal name). Normaliser must accept these.
    m = get_meta("_FairnessControl")
    assert m is not None
    assert m.q_number == "Q14"


def test_get_meta_resolves_short_name():
    m = get_meta("Loop Guard")
    assert m is not None
    assert m.q_number == "Q1"


def test_get_meta_returns_none_for_unknown():
    assert get_meta("") is None
    assert get_meta("ThisIsNotAControl") is None


def test_canonical_q_number_passthrough_for_unknown():
    """Unknown inputs must not disappear — they pass through so legacy
    control names in audit_log don't silently lose their identity."""
    assert canonical_q_number("unknown_control") == "unknown_control"


def test_canonical_q_number_normalises_aliases():
    assert canonical_q_number("_LoopGuardControl") == "Q1"
    assert canonical_q_number("_FairnessControl") == "Q14"
    assert canonical_q_number("IncidentManager") == "Q27"


def test_control_classes_expose_meta_attribute():
    # Random spot checks across the registry to confirm attachment worked
    assert LoopGuard._meta.q_number == "Q1"
    assert FairnessChecker._meta.q_number == "Q14"
    assert StateManager._meta.q_number == "Q21"
    assert ToolPermissionMatrix._meta.q_number == "Q30"


def test_meta_is_frozen():
    """ControlMeta is frozen so nobody accidentally mutates the registry
    at runtime and drifts behaviour across code paths."""
    import pytest
    m = CONTROL_REGISTRY["Q1"]
    with pytest.raises(Exception):
        m.q_number = "Q99"  # type: ignore[misc]


def test_every_control_has_category_and_description():
    """The matrix doc generator expects both — guard against blanks."""
    for q, meta in CONTROL_REGISTRY.items():
        assert meta.category, f"{q} has no category"
        assert meta.description, f"{q} has no description"
