"""Tests for ACPMemory — Mem0 wrapper with governance."""

from acp.config import DataClassification
from acp.memory.acp_memory import ACPMemory


def test_add_and_search():
    memory = ACPMemory(business_unit="treasury")
    memory.add("Prefers supplier XYZ for aluminium", user_id="op1")
    results = memory.search("supplier", user_id="op1")
    assert len(results) == 1
    assert "supplier XYZ" in results[0].content


def test_bu_isolation():
    memory = ACPMemory(business_unit="treasury")
    memory.add("Secret pricing data", user_id="op1")

    # Cross-BU access denied
    results = memory.search("pricing", user_id="op1", requesting_bu="manufacturing")
    assert len(results) == 0


def test_delete_user_data():
    memory = ACPMemory(business_unit="treasury")
    memory.add("Memory 1", user_id="op1")
    memory.add("Memory 2", user_id="op1")
    deleted = memory.delete_user_data("op1")
    assert deleted == 2
    assert len(memory.get_user_memories("op1")) == 0


def test_stats():
    memory = ACPMemory(business_unit="test", retention_days=90)
    memory.add("Test memory", user_id="u1")
    stats = memory.get_stats()
    assert stats["total_memories"] == 1
    assert stats["business_unit"] == "test"
    assert stats["retention_days"] == 90
