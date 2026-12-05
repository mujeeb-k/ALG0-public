"""Step 3: deterministic replay. Same config + same action log => byte-identical trajectory (header excluded)."""
from pathlib import Path

import pytest

from lab.policies import FixedTWAP, NaiveRearm
from lab.trajectory import read_trajectory

from .conftest import make_config, overlapping_config, run

GOLDEN = Path(__file__).parent / "golden"


def body(path):
    return Path(path).read_bytes().split(b"\n", 1)[1]


class ActionReplay:
    """Re-issues the tool calls recorded in a trajectory, grouped by wake, in order."""
    id = "replay"

    def __init__(self, records):
        self.cycles, cur = [], None
        for r in records:
            if r["kind"] == "wake":
                cur = []
                self.cycles.append(cur)
            elif r["kind"] == "tool_call":
                cur.append((r["tool"], r["args"]))

    def on_wake(self, wake, tb):
        for tool, args in self.cycles.pop(0):
            tb.call(tool, **args)


CASES = {
    "overlap_naive_rearm": (overlapping_config, NaiveRearm),
    "overlap_fixed_twap": (overlapping_config, FixedTWAP),
    "normal_fixed_twap": (lambda: make_config(1200), FixedTWAP),
}


@pytest.mark.parametrize("name", CASES)
def test_same_policy_twice_is_byte_identical(tmp_path, name):
    cfg, pol = CASES[name]
    _, _, _, a = run(cfg(), pol(), tmp_path, "a")
    _, _, _, b = run(cfg(), pol(), tmp_path, "b")
    assert body(a) == body(b)
    assert Path(str(a).replace(".jsonl", ".meta.jsonl")).exists()


@pytest.mark.parametrize("name", CASES)
def test_action_log_replay_is_byte_identical(tmp_path, name):
    cfg, pol = CASES[name]
    _, _, rec, a = run(cfg(), pol(), tmp_path, "orig")
    _, _, _, b = run(cfg(), ActionReplay(rec), tmp_path, "replayed")
    assert body(a) == body(b)


@pytest.mark.parametrize("name", CASES)
def test_matches_committed_golden(tmp_path, name):
    cfg, pol = CASES[name]
    _, _, _, a = run(cfg(), pol(), tmp_path, name)
    assert body(a) == body(GOLDEN / f"{name}.jsonl")


def test_meta_differs_but_is_not_part_of_trajectory(tmp_path):
    _, _, _, a = run(make_config(1200), FixedTWAP(), tmp_path, "a")
    meta = Path(str(a).replace(".jsonl", ".meta.jsonl")).read_text()
    assert "wall_" in meta and "wall_" not in Path(a).read_text()


def test_trajectory_serialization_is_canonical(tmp_path):
    _, _, _, a = run(overlapping_config(), NaiveRearm(), tmp_path, "a")
    import json
    for line in Path(a).read_text().splitlines():
        obj = json.loads(line)
        assert line == json.dumps(obj, sort_keys=True, separators=(",", ":"))
