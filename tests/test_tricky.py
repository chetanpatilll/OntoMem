"""Runs the hand-written tricky conversations in tricky_cases.py (outside PrefRev's templates)."""

from datetime import datetime

import pytest

from ontomem.core.engine import OntoMemEngine
from tricky_cases import CASES, KNOWN_LIMITS, active


@pytest.mark.parametrize("category,turns,want", CASES, ids=[f"{c}:{t[-1][:40]}" for c, t, _ in CASES])
def test_tricky(category, turns, want):
    assert active(turns) == want


@pytest.mark.parametrize("category,turns,want", KNOWN_LIMITS, ids=[t[-1][:40] for _, t, _ in KNOWN_LIMITS])
@pytest.mark.xfail(reason="known limit of the offline rule extractor", strict=False)
def test_known_limits(category, turns, want):
    assert active(turns) == want


def test_past_and_plan_are_separate_slots():
    e = OntoMemEngine()
    e.observe("u", "I loved our trip to Paris.", datetime(2026, 1, 1))
    e.observe("u", "I'm planning to go back to Paris.", datetime(2026, 2, 1))
    assert {(n.key.what, n.key.intent) for n in e.memory("u").active()} == {("Paris", "past"), ("Paris", "plan")}
