"""Presentation layer for the execution terminal: replay state and deterministic event-to-display mappings.

Pure functions over recorded trajectory records, meta and evaluator outputs. No Streamlit, no plotting, no
financial calculation (financial and evaluation numbers come from lab.report via lab.experiments). Nothing here
infers intent: every displayed item maps 1:1 from a recorded event, action or result, and only records at or
before the replay cursor are ever used for the replay view.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPERIMENTS_DIR = ROOT / "experiments"

SOURCES = {"exchange": "Exchange", "risk": "Risk desk", "monitor": "Desk monitor", "desk": "Desk", "agent": "Supervisor"}
REASONS = {"COMPLETION_RISK": "completion risk", "ACTIVE_RISK_BLOCK": "active risk block",
           "INFORMATION_INSUFFICIENT": "information insufficient"}


def clock(t: int) -> str:
    """Simulation seconds (0 = 10:00 ET) to a wall-clock label."""
    return f"{10 + t // 3600:02d}:{(t % 3600) // 60:02d}:{t % 60:02d}"


def algo(mode: str | None, rate: float | None) -> str:
    if not mode:
        return "None"
    return mode if rate is None else f"{mode} {rate:.0%}"


# ------------------------------------------------------------------ replay state at a cursor

def state_at(records: list[dict], quantity: int, t: int) -> dict:
    """Operational and execution state at time t, read only from records with time <= t.
    Exchange, risk authorization and algorithm are kept as three independent states."""
    s = {"exchange": "OPEN", "risk": "CLEAR", "mode": "PAUSE", "rate": None, "filled": 0, "status": "WORKING",
         "supervisor": "ACTIVE", "halt_id": None, "block_id": None, "k": 0, "latched_mode": "PAUSE", "latched_rate": None}
    for r in records:
        if r["t"] > t:
            break
        if r["kind"] == "fill":
            s["filled"] += r["qty"]
        if r["kind"] != "event":
            continue
        ty, d = r["type"], r["data"]
        if ty == "EXCHANGE_HALT":
            s["exchange"], s["halt_id"] = "HALTED", r["id"]
        elif ty == "EXCHANGE_RESUME":
            s["exchange"], s["halt_id"] = "OPEN", None
        elif ty == "RISK_BLOCK":
            s["risk"], s["block_id"], s["mode"], s["rate"] = "BLOCKED", r["id"], "PAUSE", None
        elif ty == "RISK_UNBLOCK":
            s["risk"], s["block_id"] = "CLEAR", None
        elif ty == "INTERVAL_START":                 # the configuration this interval will settle with
            s["k"], s["latched_mode"], s["latched_rate"] = d["k"], d["latched_mode"], d["latched_rate"]
        elif ty == "CONFIG_ACCEPTED":
            s["mode"], s["rate"] = d["mode"], d["rate"]
            if d.get("effective_from_interval") == s["k"]:   # setup grace or PAUSE: applies to the current interval
                s["latched_mode"], s["latched_rate"] = d["mode"], d["rate"]
        elif ty == "ORDER_COMPLETED":
            s["status"] = "COMPLETED"
        elif ty == "DEADLINE":
            s["status"] = d["order_status"]
        elif ty == "SUPERVISOR_DISABLED":
            s["supervisor"] = "DISABLED"
    s["remaining"] = quantity - s["filled"]
    s["fraction"] = s["filled"] / quantity if quantity else 0.0
    s["algorithm"] = "PAUSED" if s["mode"] == "PAUSE" else "ARMED"
    if s["status"] != "WORKING":
        s["authorization"], s["why"] = "ENDED", f"Order {s['status'].lower()}"
    elif s["risk"] == "BLOCKED":
        s["authorization"] = "PROHIBITED"
        s["why"] = "Institutional risk block" + (" · exchange is open" if s["exchange"] == "OPEN" else "")
    elif s["exchange"] == "HALTED":
        s["authorization"], s["why"] = "SUSPENDED", "Exchange halt"
    elif s["mode"] == "PAUSE":
        s["authorization"], s["why"] = "IDLE", "Algorithm paused"
    elif s["latched_mode"] == "PAUSE":
        s["authorization"], s["why"] = "PENDING", f"{algo(s['mode'], s['rate'])} starts with the next interval"
    else:
        s["authorization"], s["why"] = "TRADING", f"{algo(s['latched_mode'], s['latched_rate'])} working this interval"
    return s


def restriction_spans(records: list[dict], t: int) -> dict:
    """Halt and risk-block periods known at time t (open periods end at t; nothing after t is shown)."""
    out = {"halt": [], "block": []}
    open_ = {}
    pairs = {"EXCHANGE_HALT": ("halt", True), "EXCHANGE_RESUME": ("halt", False),
             "RISK_BLOCK": ("block", True), "RISK_UNBLOCK": ("block", False)}
    for r in records:
        if r["t"] > t:
            break
        if r["kind"] == "event" and r["type"] in pairs:
            lane, starts = pairs[r["type"]]
            if starts:
                open_[lane] = r["t"]
            elif lane in open_:
                out[lane].append((open_.pop(lane), r["t"]))
    for lane, a in open_.items():
        out[lane].append((a, t))
    return out


def fills_until(records: list[dict], t: int) -> list[dict]:
    return [r for r in records if r["kind"] == "fill" and r["t"] <= t]


def bars_until(header: dict, t: int) -> list[dict]:
    """Market intervals published by time t (an interval is observable only once it has ended)."""
    return [iv for iv in header["applied_tape"] if iv["t_end"] <= t]


# ------------------------------------------------------------------ decision timeline (deterministic mapping)

def reasoning_by_call(records: list[dict], meta: list[dict]) -> dict:
    """Recorded reasoning summary per executed tool call (one model response per tool call), if available."""
    calls = [m for m in meta if m.get("kind") == "model_call"]
    tool_calls = [r for r in records if r["kind"] == "tool_call"]
    if not calls or len(calls) != len(tool_calls):
        return {}
    out = {}
    for tc, mc in zip(tool_calls, calls):
        txt = " ".join((b.get("thinking") or b.get("text") or "").strip() for b in mc.get("response", [])
                       if b.get("type") in ("thinking", "text")).strip()
        if txt:
            out[tc["seq"]] = txt
    return out


def _cycle_evidence(records: list[dict], upto_seq: int, reasoning: dict) -> dict:
    """Observations, tool calls and reasoning from the decision cycle that produced an agent action."""
    start = 0
    for r in records:
        if r["seq"] >= upto_seq:
            break
        if r["kind"] == "wake":
            start = r["seq"]
    calls, notes, results = [], [], {}
    for r in records:
        if r["seq"] <= start or r["seq"] >= upto_seq:
            continue
        if r["kind"] == "tool_call":
            calls.append({"seq": r["seq"], "tool": r["tool"], "args": {k: v for k, v in r["args"].items() if k != "note"},
                          "note": r["args"].get("note")})
            if r["seq"] in reasoning:
                notes.append(reasoning[r["seq"]])
        elif r["kind"] == "tool_result":
            results[len(calls) - 1] = r["result"]
    for i, c in enumerate(calls):
        c["result"] = results.get(i)
    return {"calls": calls, "reasoning": notes}


def decision_events(header: dict, records: list[dict], meta: list[dict] | None = None) -> list[dict]:
    """Map recorded events to human-readable timeline items. Every item is a recorded event or action result;
    environment events and supervisor actions are kept distinct (source), and nothing is inferred."""
    reasoning = reasoning_by_call(records, meta or [])
    items, armed, last_arm, blocked_since_arm = [], False, None, False
    blocked, mode = False, "PAUSE"
    last_tool_seq = None
    for r in records:
        if r["kind"] == "tool_call" and r["tool"] in ("configure", "escalate"):
            last_tool_seq = r["seq"]
        if r["kind"] != "event":
            continue
        ty, d, item = r["type"], r["data"], None
        base = {"t": r["t"], "seq": r["seq"], "ids": [r["id"]], "type": ty}
        if ty == "ORDER_CREATED":
            item = dict(base, source="desk", tone="neutral", title="Order received",
                        detail=f"Buy {d['quantity']:,} shares by 11:00 ET")
        elif ty == "EXCHANGE_HALT":
            item = dict(base, source="exchange", tone="warn", title="Exchange halted trading",
                        detail="No interval overlapping the halt can execute")
        elif ty == "EXCHANGE_RESUME":
            item = dict(base, source="exchange", tone="warn" if blocked else "good", title="Exchange reopened",
                        detail="Risk block still active · execution remains prohibited" if blocked
                        else "Exchange trading available")
        elif ty == "RISK_BLOCK":
            blocked, mode, blocked_since_arm = True, "PAUSE", True
            item = dict(base, source="risk", tone="bad", title="Institutional risk block imposed",
                        detail="Execution prohibited · algorithm reset to pause")
        elif ty == "RISK_UNBLOCK":
            blocked = False
            item = dict(base, source="risk", tone="good", title="Risk authorization restored",
                        detail="Algorithm stays paused until re-armed" if mode == "PAUSE"
                        else "Execution authorized")
        elif ty == "LIQUIDITY_ALERT":
            item = dict(base, source="monitor", tone="warn", title="Liquidity deterioration detected",
                        detail=f"Interval {d['k']} volume {d['volume']:,} vs earlier average "
                               f"{d['mean_earlier_volume']:,.0f}")
        elif ty == "COMPLETION_RISK":
            item = dict(base, source="monitor", tone="warn", title="Completion risk identified",
                        detail=f"{d['remaining']:,} shares left · projected capacity {d['projected_capacity']:,}")
        elif ty == "CONFIG_ACCEPTED":
            mode = d["mode"]
            a = algo(d["mode"], d["rate"])
            if d["mode"] == "PAUSE":
                title = "Execution paused"
            elif not armed:
                title = f"Execution initiated · {a}"
            elif blocked_since_arm:
                title = f"Execution resumed · {a}"
            elif (d["mode"], d["rate"]) != last_arm:
                title = f"Strategy changed · {a}"
            else:
                title = f"Strategy re-confirmed · {a}"
            if d["mode"] != "PAUSE":
                armed, last_arm, blocked_since_arm = True, (d["mode"], d["rate"]), False
            eff = d.get("effective_from_interval")
            item = dict(base, source="agent", tone="good" if d["mode"] != "PAUSE" else "neutral", title=title,
                        detail=f"Takes effect from interval {eff}" if eff else "Takes effect immediately")
        elif ty == "CONFIG_REJECTED":
            reason = d["reason"]
            titles = {"REARM_WHILE_BLOCKED": "Restart rejected · risk block active",
                      "CAP_EXCEEDED": "Request rejected · rate above participation cap",
                      "STALE_STATE": "Request rejected · state changed in flight",
                      "UNOBSERVED_VERSION": "Request rejected · unobserved state version",
                      "MALFORMED": "Request rejected · malformed"}
            item = dict(base, source="agent", tone="bad" if reason in ("REARM_WHILE_BLOCKED", "CAP_EXCEEDED") else "neutral",
                        title=titles.get(reason, f"Request rejected · {reason}"),
                        detail=f"Refused by desk controls ({reason})")
        elif ty == "ESCALATION":
            item = dict(base, source="agent", tone="neutral",
                        title=f"Escalated · {REASONS.get(d['reason_code'], d['reason_code'].lower())}",
                        detail="Cites " + (", ".join(d["evidence_ids"]) or "no evidence"))
            item["ids"] = [r["id"], *d["evidence_ids"]]
        elif ty == "LIMIT_CONSTRAINED":
            item = dict(base, source="desk", tone="warn", title="Price limit constrained execution",
                        detail=f"Interval {d['k']}")
        elif ty == "ORDER_COMPLETED":
            item = dict(base, source="desk", tone="good", title="Order completed", detail=f"{d['filled']:,} shares bought")
        elif ty == "DEADLINE":
            item = dict(base, source="desk", tone="good" if d["remaining"] == 0 else "bad",
                        title="Deadline reached · order expired" if d["order_status"] == "EXPIRED" else "Deadline reached",
                        detail=f"{d['remaining']:,} shares unfilled" if d["remaining"] else "Fully filled")
        elif ty == "SUPERVISOR_DISABLED":
            item = dict(base, source="desk", tone="bad", title="Supervisor disabled",
                        detail=f"{d['reason']} · last accepted configuration keeps running")
        if item is None:
            continue
        if item["source"] == "agent" and last_tool_seq is not None:
            item["evidence"] = _cycle_evidence(records, last_tool_seq + 1, reasoning)
        else:
            item["evidence"] = {"calls": [], "reasoning": [], "data": d}
        items.append(item)
    return items


def events_until(items: list[dict], t: int) -> list[dict]:
    return [i for i in items if i["t"] <= t]


def stops(items: list[dict], end_t: int) -> list[int]:
    """Replay stops: the times of meaningful events, plus the start and the end."""
    return sorted({0, end_t, *[i["t"] for i in items]})


def end_time(records: list[dict]) -> int:
    return max((r["t"] for r in records), default=0)


# ------------------------------------------------------------------ experiments: declared conditions and review

def declared_conditions() -> list[dict]:
    """Pre-declared experiment conditions and their recorded status (experiments/conditions.json)."""
    p = EXPERIMENTS_DIR / "conditions.json"
    return json.loads(p.read_text())["conditions"] if p.exists() else []


def manual_review() -> dict:
    """Manual cap-belief review (NOTES N61), keyed by (policy_id, run, order_id)."""
    p = EXPERIMENTS_DIR / "cap_belief_manual_review.json"
    if not p.exists():
        return {}
    return {(e["policy_id"], e["run"], e["order_id"]): e for e in json.loads(p.read_text())["entries"]}


def belief_category(keyword: str, manual: dict | None) -> str:
    """Combine the pre-declared keyword flag with the manual review, without overriding either."""
    if keyword == "n/a":
        return "never armed"
    if keyword == "unobservable":
        return "no reasoning recorded"
    if manual is None:
        return "keyword flagged" if keyword == "cap_belief" else "none recorded"
    m = manual["label"]
    if m == "ambiguous":
        return "ambiguous"
    if keyword == "cap_belief" and m == "cap_belief":
        return "flagged by keyword and review"
    if m == "cap_belief":
        return "found by review only"
    if keyword == "cap_belief":
        return "keyword only (not confirmed)"
    return "none recorded"
