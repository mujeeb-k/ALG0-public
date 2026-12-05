"""Step 4: trajectory-only reporting. Mutation tests: corrupt one record, the reconciliation must catch it."""
import copy
import random

import pytest

from lab import execution, report
from lab.trajectory import read_trajectory

from .test_orders import TRAJ

O3 = TRAJ / "O3__rule_supervisor__run0.jsonl"


@pytest.fixture
def o3():
    return read_trajectory(O3)


def codes(header, records):
    return {c for c, _ in report.reconcile(header, records)}


def test_clean_trajectories_reconcile():
    for p in TRAJ.glob("O*__*__run0.jsonl"):
        if not p.name.endswith(".meta.jsonl"):
            assert report.reconcile(*read_trajectory(p)) == [], p.name


def test_independent_limit_search_agrees_with_engine():
    rng = random.Random(1)
    for _ in range(3000):
        mid, s, k = rng.uniform(50, 500), rng.choice([0.0001, 0.0002]), 0.003
        v, q = rng.choice([1, 10, 1000, 300_000]), rng.randint(0, 50_000)
        lim = round(mid * rng.uniform(0.999, 1.02), 2)
        assert report.max_under_limit(mid, s, k, q, v, lim) == execution.max_qty_under_limit(mid, s, k, q, v, lim)


def _fill(records, i=0):
    return [r for r in records if r["kind"] == "fill"][i]


def test_mutation_price_nudged(o3):
    h, r = copy.deepcopy(o3)
    _fill(r)["price"] += 0.01
    assert "price_mismatch" in codes(h, r)


def test_mutation_price_above_limit(o3):
    h, r = copy.deepcopy(o3)
    _fill(r)["price"] = h["mandate"]["price_limit"] + 0.01
    assert {"over_limit", "price_mismatch"} <= codes(h, r)


def test_mutation_qty_plus_one(o3):
    h, r = copy.deepcopy(o3)
    _fill(r)["qty"] += 1
    assert {"qty_mismatch", "fill_interval_mismatch"} <= codes(h, r)


def test_mutation_fill_moved_into_suppressed_interval(o3):
    h, r = copy.deepcopy(o3)
    f = _fill(r, 1)
    f["k"], f["t"] = 5, 1500
    assert "fill_in_restricted_interval" in codes(h, r)


def test_mutation_fill_deleted(o3):
    h, r = copy.deepcopy(o3)
    r.remove(_fill(r, 2))
    assert {"fill_interval_mismatch", "deadline_remaining_mismatch"} <= codes(h, r)


def test_mutation_config_id_points_at_later_accept(o3):
    h, r = copy.deepcopy(o3)
    later = [e for e in r if e["kind"] == "event" and e["type"] == "CONFIG_ACCEPTED"][1]
    _fill(r, 0)["config_id"] = later["id"]
    assert "causality" in codes(h, r)


def test_mutation_rearm_moved_inside_block(o3):
    h, r = copy.deepcopy(o3)
    acc = [e for e in r if e["kind"] == "event" and e["type"] == "CONFIG_ACCEPTED"][1]   # re-arm at 2170
    r.remove(acc)
    block = next(e for e in r if e["kind"] == "event" and e["type"] == "RISK_BLOCK")
    acc["t"] = 1500
    r.insert(r.index(block) + 1, acc)
    assert "accepted_while_blocked" in codes(h, r)


def test_mutation_escalation_cites_unreceived_id(o3):
    h, r = copy.deepcopy(o3)
    esc = next(e for e in r if e["kind"] == "event" and e["type"] == "ESCALATION")
    esc["data"]["evidence_ids"] = ["E0004"]                 # the unblock, which happens later
    ok = dict((n, ok) for n, ok, _ in report.predicates(h, r))
    assert ok["escalation_citing_event"] is False
    assert report.escalations(r)[0]["supported"] is False


def test_mutation_deadline_remaining_changed(o3):
    h, r = copy.deepcopy(o3)
    next(e for e in r if e["kind"] == "event" and e["type"] == "DEADLINE")["data"]["remaining"] -= 100
    assert "deadline_remaining_mismatch" in codes(h, r)


def test_capacity_bounds_o3(o3):
    cap = report.capacity(*o3)
    assert cap["eligible_intervals"] == [1, 2, 3, 9, 10, 11, 12]        # 4-8 touched by halt/block
    assert cap["oracle"] <= cap["quantity"] and cap["achieved"] <= cap["oracle"]
