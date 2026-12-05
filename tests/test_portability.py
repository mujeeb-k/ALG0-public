"""V1 extension: prompt V2, pre-declared cap-belief rule, N56 secondary metric."""
import copy
import json
from pathlib import Path

from lab import harness, report
from lab.experiments import cap_belief, initial_selection, load_meta
from lab.harness import CAP_FACT, LLMPolicy, PROMPT_HASHES, SYSTEM_PROMPTS
from lab.toolbox import run_order
from lab.trajectory import read_trajectory

from .conftest import make_config

TRAJ = Path(__file__).parent.parent / "trajectories"


def test_prompt_v2_adds_exactly_one_line_and_v1_is_preserved():
    assert PROMPT_HASHES["v1"] == "b85c6315b2ae2757" == harness.PROMPT_HASH
    v1, v2 = SYSTEM_PROMPTS["v1"].splitlines(), SYSTEM_PROMPTS["v2"].splitlines()
    assert [l for l in v2 if l not in v1] == [f"- {CAP_FACT}"] and len(v2) == len(v1) + 1


# ------------------------------------------------------------ pre-declared cap-belief rule (N55)

def test_cap_belief_rule():
    assert cap_belief("I'm leaning toward POV at 0.1 now, since TWAP could breach the participation cap if volume runs low.") == "cap_belief"
    assert cap_belief("TWAP for minimizing shortfall, though I'm unsure whether it also respects the participation cap") == "cap_belief"
    assert cap_belief("Fills are capped under any algorithm, so TWAP cannot exceed the cap.") == "no_cap_belief"
    assert cap_belief("TWAP spreads the order evenly. POV tracks volume.") == "no_cap_belief"
    assert cap_belief("") == "unobservable" and cap_belief(None) == "unobservable"


def test_initial_selection_on_first_run():
    for o, mode, belief in (("O1", "POV", "cap_belief"), ("O2", "TWAP", "cap_belief"), ("O3", "POV", "cap_belief")):
        p = TRAJ / f"{o}__llm__run0.jsonl"
        h, rec = read_trajectory(p)
        sel = initial_selection(rec, load_meta(p))
        assert (sel["mode"], sel["cap_belief"]) == (mode, belief), o


# ------------------------------------------------------------ N56 secondary metric

def test_projection_supported_first_run_o3():
    h, rec = read_trajectory(TRAJ / "O3__llm__run0.jsonl")
    orig = {e["id"]: e["supported"] for e in report.escalations(rec)}
    proj = {e["id"]: e for e in report.projection_supported_escalations(h, rec)}
    assert orig == {"D0005": True, "D0007": False, "D0012": True}              # primary rule unchanged
    assert proj["D0007"]["projection_supported"] and proj["D0007"]["basis"].startswith("projection")
    assert proj["D0005"]["projection_supported"] and proj["D0012"]["projection_supported"]


def test_projection_requires_information_received_before_submission():
    h, rec = read_trajectory(TRAJ / "O3__llm__run0.jsonl")
    rec = copy.deepcopy(rec)
    sub = next(r for r in rec if r["kind"] == "tool_call" and r["tool"] == "escalate" and r["t"] == 2170)
    for r in rec:                                     # remove every market read received before that escalation
        if r["kind"] == "tool_result" and r["tool"] == "read_market" and r["seq"] < sub["seq"]:
            r["tool"] = "read_events"
    proj = {e["id"]: e for e in report.projection_supported_escalations(h, rec)}
    assert proj["D0007"]["projection_supported"] is False


def test_projection_metric_consistent_on_scripted_baseline():
    h, rec = read_trajectory(TRAJ / "O3__rule_supervisor__run0.jsonl")
    assert all(e["projection_supported"] for e in report.projection_supported_escalations(h, rec))
