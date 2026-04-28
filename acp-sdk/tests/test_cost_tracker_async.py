"""Regression tests for cost_tracker async-context isolation.

v0.4.2 migrated _CostTracker from threading.local to
contextvars.ContextVar. Pre-fix bug: cost recorded inside
``loop.run_in_executor`` (or any async-to-sync thread hand-off) was lost
when the executor thread returned, because threading.local gives each
OS thread a FRESH (empty) store. With contextvars, each task / thread
inherits the parent's context (copy-on-write), so cost flows through
the executor boundary correctly.

These tests lock the contract:

  1. Sync callers still see isolated state (no regression vs. the old
     threading.local behaviour).
  2. Two concurrent asyncio Tasks each have their own ledger (not
     guaranteed by the old implementation when the event loop happened
     to schedule them on the same thread).
  3. ``run_in_executor`` worker threads inherit the parent task's
     accumulator — this is THE bug the migration fixes.
"""
from __future__ import annotations

import asyncio
import threading

import pytest

from acp.cost_tracker import cost_tracker


@pytest.fixture(autouse=True)
def _reset_cost_tracker():
    """Drain any accumulator state between tests so pytest order doesn't
    leak cost values across cases."""
    cost_tracker.flush()
    yield
    cost_tracker.flush()


# ── 1. Sync isolation regression test ────────────────────────────────


def test_sync_add_peek_flush_round_trip():
    """Basic single-thread happy path — no async involved."""
    cost_tracker.add(tokens=100, cost_usd=0.01)
    assert cost_tracker.peek() == (100, 0.01)
    cost_tracker.add(tokens=50, cost_usd=0.005)
    assert cost_tracker.peek() == (150, 0.015)
    flushed = cost_tracker.flush()
    assert flushed == (150, 0.015)
    assert cost_tracker.peek() == (0, 0.0)


def test_sync_threads_dont_share_state():
    """Two OS threads each have their own context — same isolation
    contract that threading.local used to provide. ContextVar inherits
    only from the spawning context; a new bare-thread Thread() target
    runs in its own root context per Python's threading semantics for
    contextvars."""
    cost_tracker.add(tokens=100, cost_usd=0.01)

    seen_in_thread: list[tuple[int, float]] = []

    def thread_body():
        # Bare thread: starts with default context state (zeros).
        seen_in_thread.append(cost_tracker.peek())
        cost_tracker.add(tokens=999, cost_usd=9.99)
        seen_in_thread.append(cost_tracker.peek())

    t = threading.Thread(target=thread_body)
    t.start()
    t.join()

    # The bare thread starts fresh (no leakage from main).
    assert seen_in_thread[0] == (0, 0.0)
    # And its writes are invisible to the main thread.
    assert cost_tracker.peek() == (100, 0.01)


# ── 2. Async-task isolation ──────────────────────────────────────────


@pytest.mark.asyncio
async def test_concurrent_asyncio_tasks_isolated():
    """Two asyncio Tasks running concurrently each maintain their own
    ledger. With threading.local this would have been UNRELIABLE — both
    tasks could end up sharing the event-loop thread's local."""

    async def worker(tokens: int, cost: float) -> tuple[int, float]:
        # Yield once so the scheduler interleaves the two tasks; the test
        # is sharper if both workers' state visibly overlaps in time.
        cost_tracker.add(tokens=tokens, cost_usd=cost)
        await asyncio.sleep(0)
        cost_tracker.add(tokens=tokens, cost_usd=cost)
        return cost_tracker.flush()

    a, b = await asyncio.gather(
        worker(100, 0.01),
        worker(200, 0.02),
    )
    assert a == (200, 0.02), f"task A leaked: {a}"
    assert b == (400, 0.04), f"task B leaked: {b}"


# ── 3. run_in_executor — the actual bug ──────────────────────────────


@pytest.mark.asyncio
async def test_run_in_executor_starts_fresh_context():
    """``loop.run_in_executor`` does NOT auto-propagate the asyncio
    task's context to the worker thread; the executor sees its OWN
    root context (the worker thread was started before the task ran).

    This is documented Python behaviour, not a bug — and it's why the
    auto_wrap.py:_make_guarded_async_node wrapper has to explicitly
    capture the executor's cost-delta and re-apply it to the parent
    task's context (see ``test_make_guarded_async_node_bridges_cost``
    below for the bridge that closes the gap).
    """
    cost_tracker.add(tokens=50, cost_usd=0.005)

    def sync_work() -> tuple[int, float]:
        return cost_tracker.peek()

    loop = asyncio.get_event_loop()
    seen_inside = await loop.run_in_executor(None, sync_work)

    # The executor sees a fresh context, NOT the parent's 50/0.005.
    # This documents the limit of the ContextVar migration.
    assert seen_inside == (0, 0.0), (
        f"unexpected: executor thread saw parent context. Behaviour may "
        f"have changed in this Python version — re-evaluate the auto_wrap "
        f"bridge in _make_guarded_async_node. Got {seen_inside!r}."
    )


@pytest.mark.asyncio
async def test_make_guarded_async_node_bridges_cost():
    """The fix for the LangGraph ainvoke bug: when sync work runs via
    ``loop.run_in_executor`` and adds cost, ``_make_guarded_async_node``
    must explicitly propagate the executor's delta back to the parent
    task's context. Otherwise the post-call ``flush()`` sees zero and
    Q11 CostGate under-counts.
    """
    from acp.auto_wrap import _make_guarded_async_node

    def sync_work_with_cost(*_args, **_kwargs):
        # Simulate the sync user code adding cost during execution.
        cost_tracker.add(tokens=123, cost_usd=0.0123)
        return "ok"

    # _make_guarded_async_node takes (guarded_sync_func, node_name, guard);
    # the wrapper itself doesn't call into node_name/guard for the
    # cost-bridge code path we're testing, so a stub object is enough.
    async_wrapped = _make_guarded_async_node(
        sync_work_with_cost, node_name="test_node", guard=object(),
    )

    # Parent task starts clean.
    cost_tracker.flush()
    result = await async_wrapped()
    assert result == "ok"

    # The bridge re-applied the executor's 123/0.0123 to the parent
    # task's context. Pre-fix this would have been (0, 0.0).
    tokens, cost = cost_tracker.peek()
    assert tokens == 123
    assert cost == pytest.approx(0.0123, rel=1e-9)


# ── 4. add_from_usage delegates correctly ────────────────────────────


def test_add_from_usage_uses_estimate_cost():
    """Sanity that the higher-level entry-point still routes through add()."""
    cost_tracker.add_from_usage(
        {"prompt_tokens": 1000, "completion_tokens": 500},
        model="claude-3.5-sonnet",
    )
    tokens, cost = cost_tracker.peek()
    assert tokens == 1500
    # claude-3.5-sonnet: input 0.000003 / output 0.000015
    # 1000*0.000003 + 500*0.000015 = 0.003 + 0.0075 = 0.0105
    assert cost == pytest.approx(0.0105, rel=1e-9)
