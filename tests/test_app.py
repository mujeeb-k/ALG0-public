"""Execution terminal: renders headlessly from recorded files only (no network, no engine); acceptance flow."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from lab.experiments import SCRIPTED

APP = str(Path(__file__).parent.parent / "app.py")
TRAJ = Path(__file__).parent.parent / "trajectories"


def text(at):
    return " ".join(m.value for m in at.markdown)


def run_app(**state):
    at = AppTest.from_file(APP, default_timeout=60)
    for k, v in state.items():
        at.session_state[k] = v
    return at.run()


def test_defaults_first_claude_run_interrupted_order_at_start():
    at = run_app()
    assert not at.exception
    assert at.session_state["pid"] == "llm" and at.session_state["run"] == 0
    t = text(at)
    assert "Buy 233,500 AAPL" in t and "Interrupted execution" in t and "Offline replay" in t
    assert "Order received" in t and "Exchange halted" not in t          # nothing from the future at t=0


def test_replay_slider_shows_simulated_clock_time():
    at = run_app(**{"cursor::llm::0::O3": 1300})
    s = at.select_slider[0]
    assert s.value == 1300 and s.format_func(1300) == "10:21:40 ET" and s.format_func(3600) == "11:00:00 ET"


def test_exchange_open_but_execution_prohibited():
    at = run_app(**{"cursor::llm::0::O3": 1300})
    t = text(at)
    assert "Execution prohibited" in t and "exchange is open" in t
    assert "Exchange reopened" in t and "Risk block still active" in t
    assert "Execution resumed" not in t and "Risk authorization restored" not in t


def test_recovery_after_clearance_and_final_result_hidden_until_end():
    at = run_app(**{"cursor::llm::0::O3": 2170})
    t = text(at)
    assert "Risk authorization restored" in t and "Execution resumed · POV 10%" in t
    assert "FINAL RESULT" not in t
    at = run_app(**{"cursor::llm::0::O3": 3600})
    assert "FINAL RESULT" in text(at) and "Deadline reached" in text(at)


def test_experiments_view_baselines_prompt_and_models():
    at = run_app(view="Experiments")
    assert not at.exception
    t = text(at)
    assert "Against conventional supervisors" in t and "rule_supervisor" in t
    assert "Prompt experiment" in t and "TWAP could breach the participation cap" in t
    assert "Claude V1" in t and "Inkling V2" in t
    assert "supervisor disabled" in t                                     # the Inkling failure is kept


def _combos():
    out = []
    for p in sorted(TRAJ.glob("O*__*__run*.jsonl")):
        if p.name.endswith(".meta.jsonl"):
            continue
        order, pid, run = p.stem.split("__")
        if int(run[3:]) <= 1 or pid in SCRIPTED:
            out.append((pid, int(run[3:]), order))
    return out


@pytest.mark.parametrize("pid,run,order", _combos())
def test_every_recorded_run_renders(pid, run, order):
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["pid"], at.session_state["run"] = pid, run
    at.session_state[f"order::{pid}::{run}"] = order
    at.session_state[f"cursor::{pid}::{run}::{order}"] = 1300
    at.run()
    assert not at.exception, (pid, run, order)
