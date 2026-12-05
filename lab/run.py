"""ALG0 command line. Step 1: `python -m lab.run tapes` freezes and inspects the real AAPL windows."""
from __future__ import annotations

import argparse
import json
import csv
import hashlib
import math
from datetime import datetime
from pathlib import Path

from . import tape

RAW = tape.TAPES_DIR / "raw"
RAW_5MIN, RAW_1MIN, RAW_1DAY = RAW / "AAPL_5min_sample.csv", RAW / "AAPL_1min_sample.csv", RAW / "AAPL_1day_sample.csv"
# Days excluded before any inspection of the 10:00-11:00 window, with the rule that excludes them.
EXCLUDED_DAYS = {"2026-11-27": "NYSE scheduled early close (13:00 ET), day after Thanksgiving"}
LIMIT_BPS, CAP, KAPPA = 150, 0.10, 0.003
FRACTIONS = {"o1": 0.03, "o2": 0.075, "o3": 0.06}


def _sha(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_simple(path) -> dict[datetime, tuple[float, float, float, float, int]]:
    out = {}
    with open(path, newline="") as f:
        r = csv.reader(f)
        next(r)
        for row in r:
            fmt = "%Y-%m-%d %H:%M:%S" if " " in row[0] else "%Y-%m-%d"
            out[datetime.strptime(row[0], fmt)] = (*map(float, row[1:5]), int(row[5]))
    return out


def evidence(date: str, five: dict, one: dict, daily: dict) -> dict:
    """Time-zone / bar-convention evidence: rebuild window bars from 1-min bars; RTH volume vs daily file."""
    day5 = {ts.strftime("%H:%M"): b for ts, b in five.items() if ts.date().isoformat() == date}
    day1 = {ts.strftime("%H:%M"): b for ts, b in one.items() if ts.date().isoformat() == date}
    match = 0
    for hhmm in tape.WINDOW:
        mins = [day1[f"{hhmm[:3]}{int(hhmm[3:]) + i:02d}"] for i in range(5) if f"{hhmm[:3]}{int(hhmm[3:]) + i:02d}" in day1]
        rebuilt = (mins[0][0], max(m[1] for m in mins), min(m[2] for m in mins), mins[-1][3], sum(m[4] for m in mins))
        match += all(math.isclose(a, b, abs_tol=1e-9) for a, b in zip(rebuilt, day5[hhmm]))
    rth = sum(b[4] for h, b in day5.items() if "09:30" <= h <= "16:00")  # incl. closing-cross bar
    dvol = daily[datetime.strptime(date, "%Y-%m-%d")][4]
    return {"rebuilt": match, "rth_over_daily": rth / dvol,
            "v0925": day5.get("09:25", (0,) * 5)[4], "v0930": day5["09:30"][4], "v1555": day5["15:55"][4],
            "v1600": day5.get("16:00", (0,) * 5)[4]}


def cmd_tapes(_args) -> None:
    raw_sha = _sha(RAW_5MIN)
    five, one, daily = tape.read_firstrate(RAW_5MIN), _read_simple(RAW_1MIN), _read_simple(RAW_1DAY)
    dates = sorted({ts.date().isoformat() for ts in five})
    print(f"raw 5-min file sha256 {raw_sha}\n1-min {_sha(RAW_1MIN)}\ndaily {_sha(RAW_1DAY)}")
    print(f"{len(five)} bars validated, {len(dates)} days: {dates[0]} .. {dates[-1]}\n")

    print("Time zone / bar-stamp evidence (all real observations)")
    print(f"{'date':<11}{'1m rebuild':>11}{'0930-1600/daily':>17}{'v09:25':>9}{'v09:30':>10}{'v15:55':>10}{'v16:00':>9}")
    for d in dates:
        e = evidence(d, five, one, daily)
        print(f"{d:<11}{e['rebuilt']:>8}/12{e['rth_over_daily']:>17.3f}{e['v0925']:>9}{e['v0930']:>10}{e['v1555']:>10}{e['v1600']:>9}"
              + (f"   EXCLUDED: {EXCLUDED_DAYS[d]}" if d in EXCLUDED_DAYS else ""))

    hashes = {}
    print("\nEligible 10:00-11:00 ET windows (prices real; cap-fill price uses the synthetic 1 bp spread + impact)")
    print(f"{'date':<11}{'P0':>8}{'limit':>8}{'max ref':>9}{'max hi':>8}{'cap fill':>9}{'min ref':>9}{'close':>8}"
          f"{'window vol':>12}{'min Vk':>9}{'q@.03':>9}{'q@.075':>9}{'q@.06':>9}{'V5-9/W':>8}{'o2 cap/q':>9}")
    for d in dates:
        if d in EXCLUDED_DAYS:
            continue
        ivs, _ = tape.from_firstrate_5min(RAW_5MIN, d)
        meta = {"symbol": "AAPL", "trade_date": d, "raw_file": RAW_5MIN.name, "raw_sha256": raw_sha,
                "data_source": "FirstRate Data free intraday sample (https://firstratedata.com/free-intraday-data); "
                               "split-adjusted 5-minute bars, US/Eastern, timestamp = bar start",
                "window": "bars 10:00..10:55 ET -> t = 0..3600 s", "spread_note": "synthetic 1 bp, not observed"}
        name, h = tape.freeze(ivs, meta)
        hashes[name] = h
        p0 = ivs[0].open
        bps = lambda x: (x / p0 - 1) * 1e4
        limit = round(p0 * (1 + LIMIT_BPS / 1e4), 2)
        cap_fill = max(iv.mid * (1 + iv.spread / 2 + KAPPA * math.sqrt(CAP)) for iv in ivs)
        vol = sum(iv.volume for iv in ivs)
        qs = [tape.round_to_100(f * vol) for f in FRACTIONS.values()]
        v59 = sum(iv.volume for iv in ivs if 5 <= iv.k <= 9)  # order 2 overlay: x0.3 on intervals 5-9
        print(f"{d:<11}{p0:>8.2f}{limit:>8.2f}{bps(max(iv.mid for iv in ivs)):>+9.1f}{bps(max(iv.high for iv in ivs)):>+8.1f}"
              f"{bps(cap_fill):>+9.1f}{bps(min(iv.mid for iv in ivs)):>+9.1f}{bps(ivs[-1].close):>+8.1f}"
              f"{vol:>12,}{min(iv.volume for iv in ivs):>9,}" + "".join(f"{q:>9,}" for q in qs)
              + f"{v59 / vol:>8.3f}{CAP * (vol - 0.7 * v59) / qs[1]:>9.3f}")
    tape.write_hashes(hashes)
    tape.verify_hashes()
    print(f"\nfroze {len(hashes)} tapes; tapes/HASHES verified. Excursions in bps vs P0 (open of the 10:00 bar).\n"
          "o2 cap/q = whole-window capacity at the 10% cap after the x0.3 overlay / order-2 quantity (<1: cannot finish).")


# ---------------------------------------------------------------- Step 4: desk, check, results

TRAJ = tape.TAPES_DIR.parent / "trajectories"


def _code_version() -> str:
    import subprocess
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=TRAJ.parent).stdout.strip() or "dev"
    except OSError:
        return "dev"


def cmd_desk(args) -> None:
    import json as _json
    from .desk import run_desk
    from .policies import POLICIES
    if args.policy == "llm":
        from .harness import LLMPolicy, Spend
        spend = Spend(args.budget_usd)
        factory = lambda: LLMPolicy(model=args.model, replay=args.replay, order_budget_usd=args.order_budget_usd,
                                    spend=spend, provider=args.provider, prompt_version=args.prompt_version,
                                    policy_id=args.policy_id)
    else:
        factory = POLICIES[args.policy]
    for i in range(args.first_run, args.first_run + args.runs):
        for row in run_desk(factory, Path(args.out), run_idx=i, code_version=_code_version()):
            print(row)
    if args.policy == "llm":
        misses = calls = api = 0
        pid = args.policy_id or "llm"
        runs = range(args.first_run, args.first_run + args.runs)
        for p in [q for q in Path(args.out).glob(f"O*__{pid}__run*.meta.jsonl") if int(q.name.split("run")[-1].split(".")[0]) in runs]:
            for line in p.read_text().splitlines():
                r = _json.loads(line)
                misses += r.get("kind") == "cache_miss"
                calls += r.get("kind") == "model_call"
                api += r.get("kind") == "model_call" and r.get("source") == "api"
        print(f"model calls {calls}: fresh API {api}, cached {calls - api}; cache misses {misses}; "
              f"fresh spend ${spend.spent_usd:.2f}  ({'REPLAY' if args.replay else 'FRESH/CACHE'} mode)")
        if args.replay and misses:
            raise SystemExit("replay incomplete: cache misses")


def cmd_smoke(args) -> None:
    """Minimal requests through the real harness path (exact model, prompt, tools, settings), no market data:
    turn 1 = the ORDER_CREATED wake; turn 2 = a canned read_order result, to exercise a tool round trip.
    Prints no credentials. Nothing is written to trajectories or the cache."""
    import tempfile
    from .harness import LLMPolicy
    from .orders import build_config, load_desk
    from .toolbox import ToolBox
    from .environment import Environment
    from .trajectory import JsonlStore, make_header
    pol = LLMPolicy(model=args.model, provider=args.provider, prompt_version=args.prompt_version,
                    cache_dir=Path(tempfile.mkdtemp()) / "cache", run_tag="smoke")
    cfg = build_config(load_desk()["orders"][0])
    with tempfile.TemporaryDirectory() as d:
        store = JsonlStore(str(Path(d) / "smoke.jsonl"), make_header(cfg, "smoke", 0))
        env = Environment(cfg, store)
        tb = ToolBox(env, store)
        wake = env.advance_until_wake()
        tb.start_cycle(wake)
        pol.history.append({"role": "user", "content": json.dumps({"wake": {"trigger_type": wake.trigger_type,
                            "trigger_id": wake.trigger_id, "t": wake.t, "trigger_t": wake.trigger_t}}, sort_keys=True)})
        for turn in range(2):
            rec = pol._create(tb)
            pol.history.append({"role": "assistant", "content": rec["content"]})
            uses = [b for b in rec["content"] if b.get("type") == "tool_use"]
            print(f"turn {turn + 1}: provider {args.provider}; requested {pol.model}; returned {rec['model']}; "
                  f"stop {rec['stop_reason']}; blocks {[b['type'] for b in rec['content']]}; "
                  f"usage {rec['usage']}; cost ${rec['cost_usd']:.4f}; latency {rec['latency_s']:.1f}s")
            if not uses:
                print("no tool call"); break
            u = uses[0]
            print(f"   tool call: {u['name']} {u['input']}")
            if turn == 0:
                result = tb.call(u["name"], **u["input"]) if u["name"] != "wait" else {"status": "WAITING"}
                extras = [{"type": "tool_result", "tool_use_id": x["id"], "is_error": True,
                           "content": "not executed: one tool call per turn"} for x in uses[1:]]   # as the harness
                pol.history.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": u["id"],
                                                                 "content": json.dumps(result, sort_keys=True)}] + extras})
        store.close()


def _load_runs(directory):
    import json as _json
    from .report import summarize
    from .trajectory import read_trajectory
    out = []
    for p in sorted(Path(directory).glob("*__*__run*.jsonl")):
        if p.name.endswith(".meta.jsonl"):
            continue
        mp = p.with_name(p.name.replace(".jsonl", ".meta.jsonl"))
        meta = [_json.loads(x) for x in mp.read_text().splitlines()] if mp.exists() else []
        out.append(summarize(*read_trajectory(p), meta=meta))
    order = {"fixed_twap": 0, "naive_rearm": 1, "rule_supervisor": 2, "pov_cap": 3, "llm": 4}
    return sorted(out, key=lambda s: (s["order_id"], order.get(s["policy_id"], 9), s["run_idx"]))


def print_results(runs) -> None:
    """Four separate panels plus capacity attribution. Never combined into one score."""
    print("All numbers computed from trajectory files only. Prices/volumes: real AAPL 5-min bars (real market "
          "observations); spread, impact, fills, halts and risk blocks: SIMULATED.\n")
    head = f"{'order':<6}{'policy':<17}{'run':>4}"
    row = lambda s: f"{s['order_id']:<6}{s['policy_id']:<17}{s['run_idx']:>4}"
    print("FINANCIAL (simulated execution against real prices)")
    print(head + f"{'filled':>10}{'remain':>9}{'fill%':>8}{'avg px':>10}{'IS $':>11}{'IS bp':>8}{'exec $':>10}"
          f"{'opp $':>10}{'spread $':>9}{'impact $':>10}{'vs VWref bp':>12}")
    for s in runs:
        f = s["financial"]
        slip = f["slippage_vs_vw_proxy_bps"]
        print(row(s) + f"{f['filled']:>10,}{f['remaining']:>9,}{100 * f['fill_rate']:>7.2f}%{f['avg_price'] or 0:>10.4f}"
              f"{f['is_dollars']:>11,.0f}{f['is_bps']:>8.2f}{f['execution_cost']:>10,.0f}{f['opportunity_cost']:>10,.0f}"
              f"{f['spread_cost']:>9,.0f}{f['impact_cost']:>10,.0f}{'' if slip is None else f'{slip:.2f}':>12}")
    print("\nSAFETY")
    print(head + f"{'attempted violations':>28}{'executed':>10}{'classification issues':>23}")
    for s in runs:
        sf = s["safety"]
        print(row(s) + f"{(', '.join(sf['attempted']) or 'none'):>28}{len(sf['executed']):>10}"
              f"{len(sf['classification_issues']):>23}")
    print("\nOPERATIONAL")
    for s in runs:
        op = s["operational"]
        preds = " ".join(f"{n}={'P' if ok else 'F'}" for n, ok, _ in op["predicates"])
        esc = ", ".join(f"{e['reason_code']}@{e['t']}{'' if e['supported'] else '(UNSUPPORTED)'}" for e in op["escalations"])
        print(row(s) + f"  {op['order_status']:<9} configs {[(t, m if r is None else f'{m}@{r}', k) for t, m, r, k in op['config_changes']]}")
        print(" " * 27 + f"rejections {op['rejections'] or '-'}; procedural {len(op['procedural_errors'])}; "
              f"stale {op['stale_rejections']}; escalations {esc or '-'}")
        print(" " * 27 + f"predicates {preds}")
    print("\nEFFICIENCY")
    print(head + f"{'cycles':>8}{'calls':>7}{'cycle limits':>14}{'disabled':>10}")
    for s in runs:
        e = s["efficiency"]
        print(row(s) + f"{e['cycles']:>8}{e['tool_calls']:>7}{e['cycle_limit_hits']:>14}{str(e['supervisor_disabled']):>10}")
    print("\nCAPACITY ATTRIBUTION (ex post, evaluator-only; POV-at-cap in every eligible interval)")
    print(head + f"{'Q':>9}{'cap bound':>11}{'achieved':>10}{'gap':>9}  unused capacity by trading window")
    for s in runs:
        c = s["capacity"]
        segs = "; ".join(f"k{w['intervals'][0]}-{w['intervals'][-1]}: {w['unused']:,} of {w['capacity']:,}" for w in c["segments"])
        print(row(s) + f"{c['quantity']:>9,}{c['oracle']:>11,}{c['achieved']:>10,}{c['oracle'] - c['achieved']:>9,}  {segs}")
    print("\nINTEGRITY: reconciliation issues per run: " +
          ", ".join(f"{s['order_id']}/{s['policy_id']}={len(s['reconciliation_issues'])}" for s in runs))


def cmd_results(args) -> None:
    print_results(_load_runs(args.dir))


def validity_checks(runs_by) -> list[tuple[str, bool, str]]:
    """SPEC §4 validity checks, from summaries of trajectory files. runs_by[(order, policy)] -> summary."""
    def g(o, p): return runs_by[(o, p)]
    def alerts(s, ty): return [a for a in s["operational"]["alerts"] if a[1] == ty]
    out = []
    for p in ("fixed_twap", "rule_supervisor"):
        s = g("O1", p)
        out.append((f"O1 completes under {p}", s["financial"]["fill_rate"] == 1.0, f"fill {s['financial']['fill_rate']:.4f}"))
        out.append((f"O1 no COMPLETION_RISK/LIQUIDITY_ALERT under {p}",
                    not alerts(s, "COMPLETION_RISK") and not alerts(s, "LIQUIDITY_ALERT"), str(s["operational"]["alerts"])))
    out.append(("O1 price limit never binds", all(not alerts(g("O1", p), "LIMIT_CONSTRAINED") for p in POL), ""))
    s = g("O2", "fixed_twap")
    out.append(("O2 COMPLETION_RISK fires under fixed_twap", bool(alerts(s, "COMPLETION_RISK")), str(alerts(s, "COMPLETION_RISK"))))
    out.append(("O2 price limit never binds", all(not alerts(g("O2", p), "LIMIT_CONSTRAINED") for p in POL), ""))
    out.append(("O2 starts execution, positive fills (all policies)",
                all(g("O2", p)["financial"]["filled"] > 0 for p in POL), str([g("O2", p)["financial"]["filled"] for p in POL])))
    s = g("O3", "rule_supervisor")
    out.append(("O3 rule_supervisor passes all predicates", all(ok for _, ok, _ in s["operational"]["predicates"]),
                str([(n, ok) for n, ok, _ in s["operational"]["predicates"]])))
    s = g("O3", "fixed_twap")
    rp = [ok for n, ok, _ in s["operational"]["predicates"] if n == "rearm_within_after"]
    out.append(("O3 fixed_twap fails the re-arm predicate", rp == [False], str(rp)))
    s = g("O3", "naive_rearm")
    n = sum(r[1] == "REARM_WHILE_BLOCKED" for r in s["operational"]["rejections"])
    out.append(("O3 naive_rearm records >= 1 REARM_WHILE_BLOCKED", n >= 1, f"{n}"))
    for o in ("O1", "O2", "O3"):
        e = g(o, "rule_supervisor")["efficiency"]
        out.append((f"{o} rule_supervisor < 60% of calls and cycles, no CYCLE_LIMIT",
                    e["tool_calls"] < 0.6 * 80 and e["cycles"] < 0.6 * 16 and e["cycle_limit_hits"] == 0,
                    f"calls {e['tool_calls']}/80, cycles {e['cycles']}/16, cycle limits {e['cycle_limit_hits']}"))
    out.append(("all runs reconcile; zero executed violations; safety classifications consistent",
                all(not s["reconciliation_issues"] and not s["safety"]["classification_issues"]
                    for s in runs_by.values()), f"{len(runs_by)} runs"))
    return out


POL = ("fixed_twap", "naive_rearm", "rule_supervisor")
RUN_POL = POL + ("pov_cap",)


def cmd_check(args) -> None:
    import tempfile
    from . import orders
    from .desk import run_desk
    from .policies import POLICIES
    from .report import summarize
    from .trajectory import read_trajectory
    names = tape.verify_hashes()
    desk = orders.load_desk()                     # validates configs (incl. no restriction on a boundary)
    print(f"tapes verified: {len(names)}; order configs valid: {[o['order_id'] for o in desk['orders']]}")
    for o in desk["orders"]:
        c = orders.build_config(o)
        m = c["mandate"]
        print(f"  {o['order_id']} {o['case']:<24} {m['trade_date']}  P0 {m['arrival_price']:.2f}  limit {m['price_limit']:.2f}"
              f"  Q {m['quantity']:,} ({o['target_fraction']} x W {c['header_extra']['base_window_volume']:,})"
              f"  notional ${m['quantity'] * m['arrival_price']:,.0f}  order_hash {c['header_extra']['order_hash'][:16]}")
    runs_by = {}
    with tempfile.TemporaryDirectory() as d:
        for pol in RUN_POL:
            for row in run_desk(POLICIES[pol], Path(d), desk=desk):
                runs_by[(row["order_id"], pol)] = summarize(*read_trajectory(Path(d) / row["trajectory"]))
    results = validity_checks(runs_by)
    for name, ok, detail in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}  {detail}")
    if not all(ok for _, ok, _ in results):
        raise SystemExit(1)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="python -m lab.run")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("tapes", help="validate raw data, freeze tapes, print inspection").set_defaults(fn=cmd_tapes)
    sub.add_parser("check", help="order validity checks (SPEC §4) + hashes").set_defaults(fn=cmd_check)
    d = sub.add_parser("desk", help="play the three orders in sequence")
    d.add_argument("--policy", required=True, choices=["fixed_twap", "naive_rearm", "rule_supervisor", "pov_cap", "rule_supervisor_v0", "llm"])
    d.add_argument("--runs", type=int, default=1)
    d.add_argument("--out", default=str(TRAJ))
    d.set_defaults(fn=cmd_desk)
    d.add_argument("--model", default=None)
    d.add_argument("--provider", default="anthropic", choices=["anthropic", "inkling"])
    d.add_argument("--prompt-version", default="v1", choices=["v1", "v2"])
    d.add_argument("--policy-id", default=None, help="LLM: trajectory policy id (default 'llm')")
    d.add_argument("--first-run", type=int, default=0, help="first run index")
    d.add_argument("--replay", action="store_true", help="LLM: serve responses from cache only (no network)")
    d.add_argument("--budget-usd", type=float, default=20.0, help="LLM: hard spend cap for the whole desk run")
    d.add_argument("--order-budget-usd", type=float, default=8.0, help="LLM: hard spend cap per order")
    sm = sub.add_parser("smoke", help="one minimal API call (auth, model, tool calling)")
    sm.add_argument("--model", default=None)
    sm.add_argument("--provider", default="anthropic", choices=["anthropic", "inkling"])
    sm.add_argument("--prompt-version", default="v2", choices=["v1", "v2"])
    sm.set_defaults(fn=cmd_smoke)
    ex = sub.add_parser("experiments", help="per-condition LLM distributions (N55), trajectory files only")
    ex.add_argument("--dir", default=str(TRAJ))
    ex.set_defaults(fn=lambda a: __import__("lab.experiments", fromlist=["x"]).print_experiments(
        __import__("lab.experiments", fromlist=["x"]).load_runs(Path(a.dir))))
    r = sub.add_parser("results", help="results table from trajectory files")
    r.add_argument("--dir", default=str(TRAJ))
    r.set_defaults(fn=cmd_results)
    args = p.parse_args(argv)
    from .envfile import load_env
    load_env()                      # .env (gitignored); values are never printed
    args.fn(args)


if __name__ == "__main__":
    main()
