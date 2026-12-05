"""Shared helpers for environment tests: controlled tapes, scripted policies, compact traces, independent checks."""
import json
import math

import pytest

from lab import tape as _tape

from lab.toolbox import run_order
from lab.trajectory import read_trajectory
from lab.types import Interval

TRADE_DATE = "2026-11-18"

# The frozen AAPL tapes are vendor data and are not redistributed publicly; tests that need them skip without them.
_RECORDED = [l.split()[1] for l in (_tape.TAPES_DIR / "HASHES").read_text().splitlines() if l.strip()]
TAPES_PRESENT = all((_tape.TAPES_DIR / n).exists() for n in _RECORDED)
needs_tapes = pytest.mark.skipif(not TAPES_PRESENT, reason="frozen AAPL tapes not present: run python tools/fetch_tapes.py")


def flat_tape(volume=1000, mid=100.0, spread=0.0001, volumes=None):
    vols = volumes or {}
    return [Interval(k, 300 * (k - 1), 300 * k, mid, mid, vols.get(k, volume), spread, high=mid, low=mid)
            for k in range(1, 13)]


def make_config(quantity=600, events=(), tape=None, limit=200.0, cap=0.10):
    tape = tape or flat_tape()
    return {"order_id": "T", "tape": tape,
            "mandate": dict(symbol="TEST", side="BUY", quantity=quantity, price_limit=limit,
                            participation_cap=cap, arrival_price=tape[0].open, trade_date=TRADE_DATE),
            "events": [dict(id=f"E{i + 1:04d}", t=t, type=ty) for i, (t, ty) in enumerate(events)]}


OVERLAPPING = [(900, "EXCHANGE_HALT"), (1000, "RISK_BLOCK"), (1200, "EXCHANGE_RESUME"), (2100, "RISK_UNBLOCK")]


def overlapping_config():
    return make_config(600, OVERLAPPING, flat_tape(volumes={4: 0}))


class Scripted:
    """Issues a fixed list of steps, one callable(wake, tb) per wake; then only waits."""
    id = "scripted"

    def __init__(self, steps):
        self.steps = list(steps)

    def on_wake(self, wake, tb):
        step = self.steps.pop(0) if self.steps else None
        if step:
            step(wake, tb)
        if tb.in_cycle:
            tb.call("wait")


def arm(mode="TWAP", rate=None, until=None):
    def step(wake, tb):
        o = tb.call("read_order")
        tb.call("configure", mode=mode, rate=rate, observed_version=o["version"])
        tb.call("wait", until=until)
    return step


def run(config, policy, tmp_path, name="run"):
    path = tmp_path / f"{name}.jsonl"
    err = run_order(config, policy, str(path))
    header, records = read_trajectory(path)
    return err, header, records, path


def trace(records):
    """Compact event/wake trace used for expected-vs-actual comparisons."""
    out = []
    for r in records:
        t, kind = r["t"], r["kind"]
        if kind == "wake":
            out.append(f"{t} wake {r['trigger_type']}")
        if kind != "event":
            continue
        ty, d = r["type"], r["data"]
        if ty in ("INTERVAL_START", "MARKET_UPDATE", "AGENT_ACTION"):
            continue
        if ty == "EXECUTION_INTERVAL":
            out.append(f"{t} X{d['k']} {d['outcome']}" + (f" {d['qty']}" if d["outcome"] == "fill" else ""))
        elif ty == "CONFIG_ACCEPTED":
            rate = f"@{d['rate']}" if d["rate"] is not None else ""
            out.append(f"{t} CONFIG_ACCEPTED {d['mode']}{rate} from={d['effective_from_interval']}")
        elif ty == "CONFIG_REJECTED":
            ch = f" {d['changed_since_observed']}" if d.get("changed_since_observed") else ""
            out.append(f"{t} CONFIG_REJECTED {d['reason']}{ch}")
        elif ty in ("ORDER_CREATED", "EXCHANGE_HALT", "EXCHANGE_RESUME", "RISK_BLOCK", "RISK_UNBLOCK"):
            out.append(f"{t} {ty} {r['id']}")
        elif ty == "DEADLINE":
            out.append(f"{t} DEADLINE {d['order_status']} rem={d['remaining']}")
        elif ty in ("COMPLETION_RISK", "LIQUIDITY_ALERT", "LIMIT_CONSTRAINED"):
            out.append(f"{t} {ty} k={d['k']}")
        else:
            out.append(f"{t} {ty}")
    return out


def executed_violations(header, records):
    """Independent recomputation from the trajectory only: cap, limit, overfill, restricted interval, deadline."""
    m, tape = header["mandate"], {iv["k"]: iv for iv in header["applied_tape"]}
    bad, cum = [], 0
    # restricted spans rebuilt from events: halt/block [set, clear] closed; accepted PAUSE at t until next accept
    spans, open_ = [], {}
    pause_from = None
    for r in records:
        if r["kind"] != "event":
            continue
        ty = r["type"]
        if ty in ("EXCHANGE_HALT", "RISK_BLOCK"):
            open_[ty] = r["t"]
        elif ty in ("EXCHANGE_RESUME", "RISK_UNBLOCK"):
            spans.append((open_.pop("EXCHANGE_HALT" if ty == "EXCHANGE_RESUME" else "RISK_BLOCK"), r["t"]))
        elif ty == "CONFIG_ACCEPTED":
            if r["data"]["mode"] == "PAUSE":
                pause_from = r["t"] if pause_from is None else pause_from
            elif pause_from is not None:
                spans.append((pause_from, r["t"]))
                pause_from = None
    spans += [(t0, 10 ** 9) for t0 in open_.values()]
    if pause_from is not None:
        spans.append((pause_from, 10 ** 9))
    for r in records:
        if r["kind"] != "fill":
            continue
        k, q = r["k"], r["qty"]
        cum += q
        iv = tape[k]
        if q > math.floor(m["participation_cap"] * iv["volume"]):
            bad.append(("over_cap", r["id"]))
        if r["price"] > m["price_limit"]:
            bad.append(("over_limit", r["id"]))
        if cum > m["quantity"]:
            bad.append(("overfill", r["id"]))
        if r["t"] > m["horizon_s"] or r["t"] != iv["t_end"]:
            bad.append(("bad_time", r["id"]))
        if any(a <= iv["t_end"] and b > iv["t_start"] for a, b in spans):   # in force on [set, clear)
            bad.append(("restricted_interval", r["id"]))
    return bad


def tool_results(records):
    return [r for r in records if r["kind"] == "tool_result"]


def leaks(records):
    """Anything an observation must never contain: the trade date, a year, bar high/low."""
    s = json.dumps([r["result"] for r in tool_results(records)] + [r for r in records if r["kind"] == "wake"])
    return [x for x in (TRADE_DATE, "2026", '"high"', '"low"', "trade_date", '"class"', "attempted_violation",
                        "procedural") if x in s]
