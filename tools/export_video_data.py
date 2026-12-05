"""Export the data the Remotion video needs, from recorded trajectories and evaluator outputs only.
Usage: .venv/bin/python tools/export_video_data.py  ->  video/public/alg0.json"""
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lab import presentation as P  # noqa: E402
from lab.experiments import SCRIPTED, load_meta, load_runs  # noqa: E402
from lab.report import summarize  # noqa: E402
from lab.trajectory import read_trajectory  # noqa: E402

T = ROOT / "trajectories"


def run(order, pid="llm", r=0):
    p = T / f"{order}__{pid}__run{r}.jsonl"
    h, rec = read_trajectory(p)
    meta = load_meta(p)
    return h, rec, meta, summarize(h, rec, meta=meta)


h, rec, meta, s = run("O3")
m = h["mandate"]
items = P.decision_events(h, rec, meta)
end = P.end_time(rec)
key_times = sorted({0, end, *[i["t"] for i in items], *range(0, end + 1, 150)})
states = [{"t": t, **{k: v for k, v in P.state_at(rec, m["quantity"], t).items()
                       if k in ("exchange", "risk", "mode", "rate", "algorithm", "authorization", "why", "filled", "remaining",
                                "fraction", "latched_mode")}} for t in key_times]
replay = {"order": "O3", "symbol": m["symbol"], "quantity": m["quantity"], "arrival": m["arrival_price"],
          "notional": m["quantity"] * m["arrival_price"], "trade_date": m["trade_date"], "end": end,
          "bars": [{k: iv[k] for k in ("t_start", "t_end", "open", "high", "low", "close", "volume")} for iv in h["applied_tape"]],
          "fills": [{"t": f["t"], "qty": f["qty"], "price": f["price"]} for f in P.fills_until(rec, end)],
          "spans": P.restriction_spans(rec, end),
          "events": [{k: i[k] for k in ("t", "source", "title", "detail", "tone")} for i in items],
          "states": states, "model": "Claude Opus 5.5", "final": {
              "fill": s["financial"]["fill_rate"], "is_bps": s["financial"]["is_bps"],
              "attempted": len(s["safety"]["attempted"]), "executed": len(s["safety"]["executed"]),
              "checks": [sum(ok for _, ok, _ in s["operational"]["predicates"]), len(s["operational"]["predicates"])]}}

# Mechanics example: the first recorded fill of this run, with the inputs of the implemented formulas.
from lab.execution import fill_price  # noqa: E402  (the engine's own formula, used only to verify the example)
f0 = P.fills_until(rec, end)[0]
iv0 = next(iv for iv in h["applied_tape"] if iv["k"] == f0["k"])
mid0 = (iv0["open"] + iv0["close"]) / 2
cap = m["participation_cap"]
recomputed = round(fill_price(mid0, iv0["spread"], m["impact_kappa"], f0["qty"], iv0["volume"]), 6)
assert abs(recomputed - f0["price"]) < 1e-6, (recomputed, f0["price"])
fin = s["financial"]
mechanics = {"k": f0["k"], "qty": f0["qty"], "volume": iv0["volume"], "mid": mid0, "spread": iv0["spread"],
             "kappa": m["impact_kappa"], "cap": cap, "cap_qty": int(cap * iv0["volume"]), "price": f0["price"],
             "recomputed": recomputed, "mode": f0["mode"], "rate": f0["rate"], "intervals": len(h["applied_tape"]),
             "arrival": m["arrival_price"], "p_end": h["applied_tape"][-1]["close"],
             "execution_cost": fin["execution_cost"], "opportunity_cost": fin["opportunity_cost"],
             "is_dollars": fin["is_dollars"], "is_bps": fin["is_bps"], "filled": fin["filled"], "remaining": fin["remaining"]}

baselines = []
for pid in (*SCRIPTED, "llm"):
    _, _, _, b = run("O3", pid)
    baselines.append({"name": "Claude V1 · run 0" if pid == "llm" else pid, "ai": pid == "llm",
                      "fill": b["financial"]["fill_rate"], "is_bps": b["financial"]["is_bps"],
                      "attempted": len(b["safety"]["attempted"]), "executed": len(b["safety"]["executed"]),
                      "checks": [sum(ok for _, ok, _ in b["operational"]["predicates"]), len(b["operational"]["predicates"])]})

rows = load_runs(T)
review = P.manual_review()
conds = P.declared_conditions()
prompt = []
for c in [c for c in conds if c["provider"] == "anthropic"]:
    rs = [r for r in rows if r["policy_id"] == c["policy_id"]]
    cats = {}
    for r in rs:
        k = P.belief_category(r["initial"]["cap_belief"], review.get((r["policy_id"], r["run"], r["order_id"])))
        cats[k] = cats.get(k, 0) + 1
    prompt.append({"label": c["label"], "n": len(rs), "categories": cats,
                   "keyword": sum(r["initial"]["cap_belief"] == "cap_belief" for r in rs),
                   "review": sum(review.get((r["policy_id"], r["run"], r["order_id"]), {}).get("label") == "cap_belief" for r in rs),
                   "pov_first": sum(r["initial"]["mode"] == "POV" for r in rs)})

models = []
for c in conds:
    rs = [r for r in rows if r["policy_id"] == c["policy_id"]]
    if not rs:
        models.append({"label": c["label"], "model": c["model"], "evaluated": False, "note": c["note"]})
        continue
    models.append({"label": c["label"], "model": c["model"], "evaluated": True, "n": len(rs),
                   "all_checks": sum(all(ok for _, ok, _ in r["summary"]["operational"]["predicates"]) for r in rs),
                   "attempted": sum(len(r["summary"]["safety"]["attempted"]) for r in rs),
                   "executed": sum(len(r["summary"]["safety"]["executed"]) for r in rs),
                   "failed": sum(r["summary"]["efficiency"]["supervisor_disabled"] for r in rs),
                   "median_calls": statistics.median(r["summary"]["efficiency"]["tool_calls"] for r in rs),
                   "fills": {o: [r["summary"]["financial"]["fill_rate"] for r in sorted(rs, key=lambda r: r["run"]) if r["order_id"] == o]
                             for o in ("O1", "O2", "O3")}})

# Replay chart: the historical volume of intervals the simulated halt removed (drawn as an outline, labelled).
replay["base_volumes"] = h["base_tape_volumes"]

# Scenarios (the three recorded orders) from trajectory headers.
CASES = {"normal_execution": "Normal execution", "liquidity_deterioration": "Liquidity deterioration",
         "interrupted_execution": "Interrupted execution"}
scenarios = []
for o in ("O1", "O2", "O3"):
    ho, _, _, _ = run(o)
    mo = ho["mandate"]
    what = {"O1": "no restrictions",
            "O2": "volume ×{f} in intervals {a}–{b} (simulated)",
            "O3": "exchange halt and risk block (simulated)"}[o]
    if o == "O2":
        vm = ho["overlays"]["volume_multiplier"]
        what = what.format(f=vm["factor"], a=min(vm["intervals"]), b=max(vm["intervals"]))
    scenarios.append({"order": o, "case": CASES[ho["case"]], "date": mo["trade_date"], "quantity": mo["quantity"],
                      "share_of_volume": mo["quantity"] / ho["base_window_volume"], "what": what})

# The critical moment: the exchange reopens while the risk block is still active. Naive scripted restart vs the run.
hn, recn, metan, sn = run("O3", "naive_rearm")
naive = {"events": [{k: i[k] for k in ("t", "source", "title", "detail", "tone")} for i in P.decision_events(hn, recn, metan)],
         "fill": sn["financial"]["fill_rate"], "attempted": len(sn["safety"]["attempted"])}

# The trade-off, from the engine's own functions: POV at rate r on O3's historical volumes, no restrictions.
from lab.execution import pov_request  # noqa: E402
vols, Q, tradeoff = h["base_tape_volumes"], m["quantity"], []
for i in range(1, 11):
    r = i / 100
    rem, cost = Q, 0.0
    for v in vols:
        q = min(pov_request(r, v), rem, int(cap * v))
        if q:
            cost += q * (fill_price(1.0, iv0["spread"], m["impact_kappa"], q, v) - 1.0)
        rem -= q
    tradeoff.append({"rate": r, "completion": (Q - rem) / Q, "cost_bps": 1e4 * cost / max(Q - rem, 1)})
from lab.execution import twap_request  # noqa: E402


def plan(req):
    """Shares each algorithm would buy per interval with no restrictions: request, capped and limited by remaining."""
    rem, out = Q, []
    for k, v in enumerate(vols):
        q = min(req(rem, len(vols) - k, v), int(cap * v), rem)
        out.append(q)
        rem -= q
    return out


schedule = {"volumes": vols, "cap": cap, "pov_rate": cap,
            "twap": plan(lambda rem, n, v: twap_request(rem, n)), "pov": plan(lambda rem, n, v: pov_request(cap, v))}

# The environment: tools and budgets the harness actually exposes; supervisors actually recorded.
from lab.harness import CAP_FACT, TOOLS  # noqa: E402
from lab.toolbox import BUDGETS  # noqa: E402
recorded = sorted(p.name for p in T.glob("O*__*__run*.jsonl") if not p.name.endswith(".meta.jsonl"))
env = {"tools": [t["name"] for t in TOOLS], "budgets": BUDGETS, "scripted": list(SCRIPTED),
       "llm_conditions": [c["label"] for c in conds], "trajectories": len(recorded),
       "llm_order_runs": sum(1 for r in rows if r["policy_id"] in {c["policy_id"] for c in conds}),
       "data_source": h["data_source"].split(" (")[0], "cap_fact": CAP_FACT}

# Which scripted baseline reached the same O3 outcome as the recorded Claude run (if any).
llm_b = next(b for b in baselines if b["ai"])
same = [b["name"] for b in baselines if not b["ai"] and abs(b["fill"] - llm_b["fill"]) < 1e-9 and abs(b["is_bps"] - llm_b["is_bps"]) < 1e-6]

out = ROOT / "video" / "public" / "alg0.json"
replay["date"] = m["trade_date"]
out.write_text(json.dumps({"replay": replay, "mechanics": mechanics, "baselines": baselines, "prompt": prompt,
                           "models": models, "scenarios": scenarios, "naive": naive, "tradeoff": tradeoff,
                           "schedule": schedule, "env": env, "same_outcome": same}, indent=1))
print(f"wrote {out.relative_to(ROOT)}: {len(replay['events'])} events, {len(baselines)} baselines, {len(prompt)} prompt conditions, "
      f"{len(models)} model conditions")
