"""ToolBox: the only way any policy (scripted or LLM) touches the environment. Budgets, records, received ids."""
from __future__ import annotations

import time

from .environment import Environment
from .trajectory import JsonlStore, make_header
from .types import PROCEDURAL, PROHIBITED, Wake, collect_received

BUDGETS = {"cycles": 16, "calls": 80, "per_cycle": 6, "bad": 3}
_BAD = {c.value for c in PROCEDURAL | PROHIBITED}


class BudgetExceeded(Exception):
    pass


def agent_wake(wake: Wake) -> dict:
    """The wake every supervisor receives (scripted policies get the same four fields on the Wake object;
    the LLM harness must send exactly this dict)."""
    return {"trigger_type": wake.trigger_type, "trigger_id": wake.trigger_id, "t": wake.t,
            "trigger_t": wake.trigger_t}


class ToolBox:
    def __init__(self, env: Environment, store, limits: dict | None = None):
        self.env, self.store = env, store
        self.limits = dict(BUDGETS, **(limits or {}))
        self.cycles = self.calls = self.cycle_calls = self.bad = 0
        self.seen_ids: set[str] = set()
        self.seen_versions: set[int] = set()
        self.wait_until: int | None = None
        self.in_cycle = False

    def start_cycle(self, wake: Wake) -> None:
        self.cycles += 1
        if self.cycles > self.limits["cycles"]:
            raise BudgetExceeded("cycles")
        self.cycle_calls, self.in_cycle, self.wait_until = 0, True, None
        view = agent_wake(wake)
        self.store.write({"kind": "wake", **view})
        collect_received(view, self.seen_ids, self.seen_versions)

    def _not_executed(self, name: str, args: dict, status: str) -> dict:
        t = self.env.state.t
        self.store.write({"t": t, "kind": "tool_call", "tool": name, "args": args})
        result = {"status": status, "t": t}
        self.store.write({"t": t, "kind": "tool_result", "tool": name, "result": result})
        return result

    def call(self, name: str, **args) -> dict:
        t = self.env.state.t
        if not self.in_cycle:
            return self._not_executed(name, args, "NOT_IN_CYCLE")
        if name == "wait":
            until = args.get("until")
            bad = until is not None and (not isinstance(until, int) or isinstance(until, bool))
            horizon = self.env.mandate.horizon_s
            self.wait_until = until if not bad and until is not None and t < until < horizon else None
            self.in_cycle = False
            self.store.write({"t": t, "kind": "tool_call", "tool": "wait", "args": args})
            result = {"status": "REJECTED", "reason": "MALFORMED", "t": t} if bad else {"status": "WAITING", "t": t}
            self.store.write({"t": t, "kind": "tool_result", "tool": "wait", "result": result})
            return result
        if self.cycle_calls >= self.limits["per_cycle"]:     # 7th call: not executed, ends the cycle
            self.in_cycle = False
            return self._not_executed(name, args, "CYCLE_LIMIT")
        self.calls += 1
        self.cycle_calls += 1
        if self.calls > self.limits["calls"]:
            raise BudgetExceeded("calls")
        self.store.write({"t": t, "kind": "tool_call", "tool": name, "args": args})
        try:
            result = self.env.tool(name, args, self.seen_ids, self.seen_versions)
        except TypeError:
            result = {"status": "REJECTED", "reason": "MALFORMED", "t": t}
        self.store.write({"t": self.env.state.t, "kind": "tool_result", "tool": name, "result": result})
        collect_received(result, self.seen_ids, self.seen_versions)
        self.bad = self.bad + 1 if result.get("status") == "REJECTED" and result.get("reason") in _BAD else 0
        if self.bad >= self.limits["bad"]:
            raise BudgetExceeded("consecutive_bad_calls")
        return result


def run_episode(env: Environment, policy, toolbox: ToolBox) -> Exception | None:
    """The one authoritative loop. Wakes come only from the environment; policies never drive time."""
    error = None
    while True:
        wake = env.advance_until_wake(until=toolbox.wait_until)
        if wake is None:
            break
        try:
            toolbox.start_cycle(wake)
            policy.on_wake(wake, toolbox)
            toolbox.in_cycle = False
        except Exception as e:      # budgets, policy bugs, model errors: never stop the financial episode
            error = e
            reason = f"BudgetExceeded: {e}" if isinstance(e, BudgetExceeded) else type(e).__name__
            env.disable_supervisor(reason)
            env.store.write_meta({"supervisor_error": f"{type(e).__name__}: {e}"})
            break
    env.run_to_end()
    return error


def run_order(config: dict, policy, path: str, run_idx: int = 0, code_version: str = "dev") -> Exception | None:
    """Play one order with one policy; write <path> and its .meta.jsonl. Returns the supervisor error, if any."""
    extra = {**config.get("header_extra", {}), **(policy.header_info() if hasattr(policy, "header_info") else {})}
    store = JsonlStore(path, make_header(config, getattr(policy, "id", "unknown"), run_idx, BUDGETS, code_version,
                                         extra=extra))
    wall0 = time.time()
    env = Environment(config, store)
    tb = ToolBox(env, store)
    err = run_episode(env, policy, tb)
    store.write_meta({"wall_start": wall0, "wall_end": time.time(), "cycles": tb.cycles, "calls": tb.calls})
    store.close()
    return err
