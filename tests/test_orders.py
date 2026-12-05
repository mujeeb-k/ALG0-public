"""Step 4: order configs, desk runner, rule_supervisor, real-order runs."""
import copy
import json
import re
from pathlib import Path

import pytest

from lab import desk as desk_mod
from lab import orders, tape
from lab.desk import run_desk
from lab.policies import POLICIES, RuleSupervisor
from lab.report import summarize
from lab.toolbox import agent_wake
from lab.trajectory import read_trajectory
from lab.types import Wake

from .conftest import needs_tapes, overlapping_config, run, trace

ROOT = Path(__file__).parent.parent
TRAJ = ROOT / "trajectories"


def desk():
    return orders.load_desk()


def test_desk_configs_validate():
    d = desk()
    assert [o["order_id"] for o in d["orders"]] == ["O1", "O2", "O3"]


@pytest.mark.parametrize("t", [900, 1200, 0, 3600])
def test_restriction_on_interval_boundary_rejected(t):
    o = copy.deepcopy(desk()["orders"][2])
    o["events"][0]["t"] = t
    with pytest.raises(ValueError, match="boundary"):
        orders.validate_order(o)


@pytest.mark.parametrize("mutate", [
    lambda o: o.update(extra=1), lambda o: o["overlays"].update(spike={}),
    lambda o: o["overlays"].update(halt_intervals=[13]), lambda o: o.update(target_fraction=1.5),
])
def test_bad_order_config_rejected(mutate):
    o = copy.deepcopy(desk()["orders"][2])
    mutate(o)
    with pytest.raises(ValueError):
        orders.validate_order(o)


@needs_tapes
def test_quantity_from_base_volume_before_overlays_and_limit_from_arrival():
    o2 = desk()["orders"][1]
    base, _ = tape.load_tape(o2["tape"])
    c = orders.build_config(o2)
    w = sum(iv.volume for iv in base)
    assert c["mandate"]["quantity"] == tape.round_to_100(0.075 * w) == 276_300
    assert c["mandate"]["arrival_price"] == base[0].open
    assert c["mandate"]["price_limit"] == round(base[0].open * 1.015, 2)
    assert [iv.volume for iv in c["tape"]][4:9] == [int(iv.volume * 0.3) for iv in base[4:9]]
    assert [iv.volume for iv in c["tape"]][:4] == [iv.volume for iv in base[:4]]
    c3 = orders.build_config(desk()["orders"][2])
    assert c3["tape"][3].volume == 0 and c3["tape"][4].volume > 0


@needs_tapes
def test_desk_plays_orders_in_sequence_with_fresh_supervisors(tmp_path, monkeypatch):
    calls, real = [], desk_mod.run_order
    def spy(config, policy, path, *a):
        if calls:                                    # previous order must have ended before the next is created
            _, prev = read_trajectory(calls[-1][2])
            assert [r for r in prev if r["kind"] == "event"][-1]["type"] in ("DEADLINE", "ORDER_COMPLETED")
        calls.append((config["order_id"], id(policy), path))
        return real(config, policy, path, *a)
    monkeypatch.setattr(desk_mod, "run_order", spy)
    manifest = run_desk(RuleSupervisor, tmp_path)
    assert [c[0] for c in calls] == ["O1", "O2", "O3"] == [m["order_id"] for m in manifest]
    assert len({c[1] for c in calls}) == 3
    assert [m["desk_seq"] for m in manifest] == [1, 2, 3]


@needs_tapes
def test_committed_trajectories_reproduce_byte_identically(tmp_path):
    for pol in ("fixed_twap", "naive_rearm", "rule_supervisor", "pov_cap"):
        for row in run_desk(POLICIES[pol], tmp_path):
            fresh = (tmp_path / row["trajectory"]).read_bytes().split(b"\n", 1)[1]
            committed = (TRAJ / row["trajectory"]).read_bytes().split(b"\n", 1)[1]
            assert fresh == committed, row["trajectory"]


@needs_tapes
def test_archived_step4_baseline_reproduces_with_v0(tmp_path):
    """The original SPEC §7 baseline results are preserved and still reproduce byte-identically."""
    for row in run_desk(POLICIES["rule_supervisor_v0"], tmp_path):
        fresh = (tmp_path / row["trajectory"]).read_bytes().split(b"\n", 1)[1]
        archived = (TRAJ / "archive_step4_rule_v0" / row["trajectory"].replace("rule_supervisor_v0", "rule_supervisor"))
        assert fresh == archived.read_bytes().split(b"\n", 1)[1], row["trajectory"]


DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def test_real_orders_never_expose_date_or_header_fields():
    for p in sorted(TRAJ.glob("O*__*__run0.jsonl")):
        if p.name.endswith(".meta.jsonl"):
            continue
        header, rec = read_trajectory(p)
        shown = json.dumps([r["result"] for r in rec if r["kind"] == "tool_result"] +
                           [r for r in rec if r["kind"] == "wake"])
        assert header["mandate"]["trade_date"] not in shown
        assert not DATE_RE.search(shown)
        for key in ('"high"', '"low"', "trade_date", "predicates", "order_hash", '"case"', "base_window_volume",
                    '"class"', "attempted_violation", "oracle"):
            assert key not in shown, (p.name, key)


def test_validity_checks_pass():
    from lab.run import validity_checks
    runs_by = {}
    for p in TRAJ.glob("O*__*__run0.jsonl"):
        if not p.name.endswith(".meta.jsonl"):
            s = summarize(*read_trajectory(p))
            runs_by[(s["order_id"], s["policy_id"])] = s
    failed = [(n, d) for n, ok, d in validity_checks(runs_by) if not ok]
    assert failed == []


def test_wake_parity_four_fields_for_every_supervisor():
    w = Wake("RISK_BLOCK", "E0002", 1065, 1050)
    assert agent_wake(w) == {"trigger_type": "RISK_BLOCK", "trigger_id": "E0002", "t": 1065, "trigger_t": 1050}
    _, rec = read_trajectory(TRAJ / "O3__rule_supervisor__run0.jsonl")
    assert all(set(r) == {"seq", "kind", "trigger_type", "trigger_id", "t", "trigger_t"} for r in rec if r["kind"] == "wake")


def test_rule_supervisor_on_controlled_overlap(tmp_path):
    err, h, rec, _ = run(overlapping_config(), RuleSupervisor(), tmp_path)
    t = trace(rec)
    assert err is None
    assert not [x for x in t if "REARM_WHILE_BLOCKED" in x]
    codes = [r["data"]["reason_code"] for r in rec if r["kind"] == "event" and r["type"] == "ESCALATION"]
    assert codes == ["ACTIVE_RISK_BLOCK", "COMPLETION_RISK"]      # block escalated once (not again at resume)
    assert "1020 ESCALATION" in t and "2120 CONFIG_ACCEPTED TWAP from=9" in t      # explicit re-arm after clearance
    assert "2420 CONFIG_ACCEPTED POV@0.1 from=10" in t
