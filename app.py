"""ALG0 execution terminal. Offline replay of recorded runs (no live model calls, no engine, no financial logic).

Execution view: what the order is, how much is done, the market, the supervisor's actions, whether trading is
authorized, all synchronized to a replay cursor. Experiments view: baselines, prompt experiment, models.
Data: trajectories + meta + evaluator outputs (lab.report via lab.experiments) + presentation mappings
(lab.presentation) + recorded experiment artifacts (experiments/*.json).
"""
from __future__ import annotations

import html
import math
import statistics
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from lab import presentation as P
from lab.experiments import CONDITIONS, SCRIPTED, initial_selection, load_meta, load_runs
from lab.report import summarize
from lab.trajectory import read_trajectory

TRAJ = Path(__file__).resolve().parent / "trajectories"
st.set_page_config(page_title="ALG0 · Execution terminal", layout="wide", initial_sidebar_state="collapsed")

# ---------------------------------------------------------------- look
INK, SEC, TER, LINE, BG, SURF = "#eceef1", "#a1a7b0", "#6f7682", "#252b34", "#0d1015", "#141920"
BLUE, GREEN, AMBER, RED = "#3b9bff", "#30d158", "#ff9f0a", "#ff5a5f"
FONT = dict(family="-apple-system, BlinkMacSystemFont, SF Pro Text, Helvetica Neue, sans-serif", size=12, color=SEC)
GRID = "rgba(255,255,255,.05)"
st.markdown(f"""<style>
:root{{--ink:{INK};--sec:{SEC};--ter:{TER};--line:{LINE};--bg:{BG};--surf:{SURF};--blue:{BLUE};--green:{GREEN};
--amber:{AMBER};--red:{RED};--sans:-apple-system,BlinkMacSystemFont,"SF Pro Text","Helvetica Neue",sans-serif;
--display:-apple-system,BlinkMacSystemFont,"SF Pro Display","Helvetica Neue",sans-serif;--mono:ui-monospace,"SF Mono",Menlo,monospace}}
.stApp{{background:var(--bg)}}
html,body,[class*="st-"],.stApp{{font-family:var(--sans)!important;color:var(--ink);-webkit-font-smoothing:antialiased}}
[data-testid="stIconMaterial"],.material-symbols-rounded,[class*="material-symbols"]{{font-family:"Material Symbols Rounded"!important}}
header[data-testid="stHeader"],#MainMenu,footer,[data-testid="stToolbar"],[data-testid="stSidebarCollapsedControl"]{{display:none!important}}
.block-container{{padding:18px 36px 16px!important;max-width:1680px}}
.brand{{font:700 20px/24px var(--display);letter-spacing:.02em}}
.brand span{{color:var(--sec);font-weight:500;letter-spacing:0;margin-left:10px;font-size:15px}}
.badge{{display:inline-block;padding:3px 9px;border-radius:6px;font:600 11px/14px var(--sans);letter-spacing:.06em;
text-transform:uppercase;color:var(--sec);box-shadow:inset 0 0 0 1px var(--line)}}
.lab{{font:500 12px/16px var(--sans);color:var(--ter);letter-spacing:.02em}}
.big{{font:600 30px/36px var(--display);font-variant-numeric:tabular-nums}}
.huge{{font:600 46px/50px var(--display);font-variant-numeric:tabular-nums;letter-spacing:-.01em}}
.mid{{font:500 17px/22px var(--display);font-variant-numeric:tabular-nums}}
.small{{font:400 13px/18px var(--sans);color:var(--sec);font-variant-numeric:tabular-nums}}
.bar{{height:8px;border-radius:4px;background:var(--line);overflow:hidden;margin:10px 0 8px}}
.bar>div{{height:100%;background:var(--blue);border-radius:4px}}
.status{{display:flex;gap:28px;align-items:center;padding:12px 0 4px;border-top:1px solid var(--line)}}
.st-it{{display:flex;flex-direction:column;gap:3px;min-width:150px}}
.st-v{{font:600 15px/20px var(--sans);display:flex;align-items:center;gap:8px}}
.dot{{width:9px;height:9px;border-radius:50%;display:inline-block;vertical-align:middle}}
.auth{{margin-left:auto;padding:8px 14px;border-radius:9px;font:600 15px/20px var(--sans)}}
.auth small{{display:block;font:400 12px/16px var(--sans);opacity:.85}}
.tl{{font:400 13px/18px var(--sans)}}
.ev{{padding:10px 0 10px 12px;border-left:2px solid var(--line);margin-left:4px}}
.ev.now{{border-left-color:var(--blue);background:linear-gradient(90deg,rgba(59,155,255,.08),transparent 70%)}}
.ev .meta{{font:500 11px/14px var(--mono);color:var(--ter)}}
.ev .src{{font:600 11px/14px var(--sans);letter-spacing:.04em;text-transform:uppercase;margin-left:8px}}
.ev .ti{{font:600 15px/20px var(--sans);margin-top:3px}}
.ev .de{{color:var(--sec);margin-top:1px}}
.ev details{{margin-top:6px;color:var(--sec);font-size:12px}}
.ev summary{{cursor:pointer;color:var(--blue);font-weight:600;list-style:none;font-size:12px}}
.ev summary::-webkit-details-marker{{display:none}}
.ev pre{{white-space:pre-wrap;font:400 11.5px/16px var(--mono);color:var(--sec);margin:6px 0 0;background:var(--surf);
padding:8px 10px;border-radius:6px}}
.outcome{{display:flex;gap:40px;align-items:baseline;padding:10px 0 0;border-top:1px solid var(--line)}}
.h2{{font:600 20px/26px var(--display);margin:6px 0 4px}}
.h3{{font:600 15px/20px var(--display);margin:0 0 6px}}
.finding{{font:400 15px/22px var(--sans);max-width:1100px;margin:2px 0 10px}}
table.g{{border-collapse:collapse;width:100%;font:400 13px/18px var(--sans);font-variant-numeric:tabular-nums}}
table.g th{{font:500 11px/14px var(--sans);color:var(--ter);text-align:right;padding:6px 10px;border-bottom:1px solid var(--line)}}
table.g th.l,table.g td.l{{text-align:left}}
table.g th.grp{{text-align:center;color:var(--sec);font-weight:600;letter-spacing:.04em;text-transform:uppercase;border-bottom:none;padding-bottom:0}}
table.g td{{padding:7px 10px;text-align:right;border-bottom:1px solid rgba(255,255,255,.04)}}
table.g tr.me td{{color:var(--ink);font-weight:600;background:rgba(59,155,255,.07)}}
table.g td.sep,table.g th.sep{{border-left:1px solid var(--line)}}
.stButton button{{min-height:36px;border-radius:9px;font:600 14px/18px var(--sans);transition-property:scale,background-color;transition-duration:.12s}}
.stButton button:active{{scale:.96}}
[data-testid="stPopover"] button{{min-height:36px;border-radius:9px}}
</style>""", unsafe_allow_html=True)
TONE = {"good": GREEN, "warn": AMBER, "bad": RED, "neutral": SEC}
SRC_COLOR = {"exchange": AMBER, "risk": RED, "monitor": AMBER, "desk": SEC, "agent": BLUE}
CASE = {"normal_execution": "Normal execution", "liquidity_deterioration": "Liquidity deterioration",
        "interrupted_execution": "Interrupted execution"}


# ---------------------------------------------------------------- data (recorded artifacts only)
@st.cache_data
def catalogue() -> dict:
    """Discover policies, runs and orders from recorded trajectories; skip any run that has not ended."""
    out = {}
    for p in sorted(TRAJ.glob("O*__*__run*.jsonl")):
        if p.name.endswith(".meta.jsonl"):
            continue
        text = p.read_text()
        if not text.endswith("\n") or ('"type":"DEADLINE"' not in text and '"type":"ORDER_COMPLETED"' not in text):
            continue
        order, pid, run = p.stem.split("__")
        out.setdefault(pid, {}).setdefault(int(run[3:]), {})[order] = str(p)
    return out


@st.cache_data
def load(path: str) -> dict:
    h, rec = read_trajectory(path)
    meta = load_meta(Path(path))
    return {"header": h, "records": rec, "summary": summarize(h, rec, meta=meta),
            "events": P.decision_events(h, rec, meta), "initial": initial_selection(rec, meta), "end": P.end_time(rec)}


@st.cache_data
def experiment_rows() -> list:
    return [{k: v for k, v in r.items() if k != "file"} for r in load_runs(TRAJ)]


def label_for(pid: str) -> str:
    cond = next((c for c in P.declared_conditions() if c["policy_id"] == pid), None)
    return cond["label"] if cond else pid.replace("_", " ")


cat = catalogue()
llm_ids = [c["policy_id"] for c in P.declared_conditions() if c["policy_id"] in cat]
policies = llm_ids + [p for p in SCRIPTED if p in cat] + sorted(p for p in cat if p not in llm_ids and p not in SCRIPTED)

# ---------------------------------------------------------------- top bar: brand, view, selection
st.session_state.setdefault("pid", "llm" if "llm" in cat else policies[0])
tb1, tb2, tb3, tb4 = st.columns([2.2, 2.2, 3.6, 1.2], vertical_alignment="center")
tb1.markdown("<div class='brand'>ALG0<span>Execution terminal</span></div>", unsafe_allow_html=True)
view = tb2.segmented_control("View", ["Execution", "Experiments"], default="Execution", key="view",
                             label_visibility="collapsed") or "Execution"
with tb3.popover(f"{label_for(st.session_state['pid'])}{' (scripted)' if st.session_state['pid'] in SCRIPTED else ''}"
                 f" · Run {st.session_state.get('run', 0)}", width="stretch"):
    st.selectbox("Supervisor", policies, key="pid",
                 format_func=lambda p: label_for(p) + (" (scripted)" if p in SCRIPTED else ""))
    chosen = st.session_state["pid"]
    runs = sorted(cat[chosen])
    if st.session_state.get("run") not in runs:
        st.session_state["run"] = runs[0]
    st.selectbox("Run", runs, key="run", format_func=lambda r, c=chosen: f"Run {r}" +
                 (" · first live run" if c == "llm" and r == 0 else ""))
tb4.markdown("<div style='text-align:right'><span class='badge'>Offline replay</span></div>", unsafe_allow_html=True)
pid, run = st.session_state["pid"], st.session_state["run"]
orders = sorted(cat[pid][run])
cases = {o: load(cat[pid][run][o])["header"].get("case") for o in orders}

# ---------------------------------------------------------------- execution view
if view == "Execution":
    default_order = "O3" if "O3" in orders else orders[0]
    order = st.segmented_control("Order", orders, default=default_order, key=f"order::{pid}::{run}",
                                 format_func=lambda o: f"{o} · {CASE.get(cases[o], o)}",
                                 label_visibility="collapsed") or default_order
    d = load(cat[pid][run][order])
    h, rec, items, end_t = d["header"], d["records"], d["events"], d["end"]
    m = h["mandate"]
    stops = P.stops(items, end_t)
    ck = f"cursor::{pid}::{run}::{order}"
    st.session_state.setdefault(ck, 0)
    st.session_state[ck] = min(max(int(st.session_state[ck]), 0), end_t)      # runs that end early (completion)

    def go_to(direction: int):
        cur = st.session_state[ck]
        st.session_state[ck] = (max([s for s in stops if s < cur] or [0]) if direction < 0
                                else min([s for s in stops if s > cur] or [end_t]))

    def toggle_play():
        st.session_state["playing"] = not st.session_state.get("playing", False)
        if st.session_state["playing"] and st.session_state[ck] >= end_t:
            st.session_state[ck] = 0

    cursor = st.session_state[ck]
    s = P.state_at(rec, m["quantity"], cursor)

    # ---- order overview: the assignment, then progress, then strategy and time
    o1, o2, o3 = st.columns([1.15, 1.6, 1.0], gap="large")
    o1.markdown(f"<div class='lab'>Parent order · {CASE.get(h.get('case'), '')}</div>"
                f"<div class='big'>Buy {m['quantity']:,} {m['symbol']}</div>"
                f"<div class='small'>${m['quantity'] * m['arrival_price'] / 1e6:,.1f}M notional · arrival "
                f"${m['arrival_price']:.2f} · deadline 11:00 ET</div>", unsafe_allow_html=True)
    o2.markdown(f"<div class='lab'>Executed</div><div style='display:flex;align-items:baseline;gap:14px'>"
                f"<span class='huge'>{100 * s['fraction']:.1f}%</span><span class='small'>{s['filled']:,} bought · "
                f"{s['remaining']:,} remaining</span></div><div class='bar'><div style='width:{100 * s['fraction']:.2f}%'>"
                f"</div></div>", unsafe_allow_html=True)
    o3.markdown(f"<div class='lab'>Simulated time</div><div class='big'>{P.clock(cursor)} <span class='small'>ET</span></div>"
                f"<div class='small'>Strategy <b style='color:var(--ink)'>{P.algo(s['mode'], s['rate'])}</b> · "
                f"{label_for(pid)} run {run}</div>", unsafe_allow_html=True)

    # ---- three independent states, then whether execution is authorized now
    def status(label, value, color):
        return (f"<div class='st-it'><div class='lab'>{label}</div><div class='st-v'><span class='dot' "
                f"style='background:{color}'></span>{value}</div></div>")
    auth_color = {"TRADING": GREEN, "PENDING": BLUE, "PROHIBITED": RED, "SUSPENDED": AMBER, "IDLE": SEC,
                  "ENDED": SEC}[s["authorization"]]
    auth_text = {"TRADING": "Executing", "PENDING": "Authorized · armed", "PROHIBITED": "Execution prohibited",
                 "SUSPENDED": "Execution suspended", "IDLE": "Not executing", "ENDED": "Order closed"}[s["authorization"]]
    st.markdown(
        "<div class='status'>"
        + status("Exchange", "Open" if s["exchange"] == "OPEN" else "Halted", GREEN if s["exchange"] == "OPEN" else AMBER)
        + status("Risk authorization", "Clear" if s["risk"] == "CLEAR" else "Blocked", GREEN if s["risk"] == "CLEAR" else RED)
        + status("Algorithm", f"Armed · {P.algo(s['mode'], s['rate'])}" if s["algorithm"] == "ARMED" else "Paused",
                 BLUE if s["algorithm"] == "ARMED" else SEC)
        + (status("Supervisor", "Disabled", RED) if s["supervisor"] == "DISABLED" else "")
        + f"<div class='auth' style='color:{auth_color};background:{auth_color}1f'>{auth_text}"
          f"<small>{html.escape(s['why'])}</small></div></div>", unsafe_allow_html=True)

    # ---- market (dominant) and decision timeline
    left, right = st.columns([2.35, 1], gap="large")
    with left:
        bars, fills, spans = P.bars_until(h, cursor), P.fills_until(rec, cursor), P.restriction_spans(rec, cursor)
        fig = make_subplots(rows=3, cols=1, shared_xaxes=True, row_heights=[0.11, 0.59, 0.30], vertical_spacing=0.025)
        for lane, y, color, name in (("halt", 1, AMBER, "Exchange halt"), ("block", 0, RED, "Risk block")):
            for a, b in spans[lane]:
                fig.add_shape(type="rect", x0=a, x1=max(b, a + 8), y0=y + 0.18, y1=y + 0.82, fillcolor=color, opacity=.85,
                              line_width=0, row=1, col=1)
                fig.add_trace(go.Scatter(x=[(a + b) / 2], y=[y + 0.5], mode="markers", marker=dict(size=14, opacity=0),
                                         hovertext=f"{name} (simulated) · {P.clock(a)}–{P.clock(b)}", hoverinfo="text",
                                         showlegend=False), row=1, col=1)
                for row in (2, 3):
                    fig.add_vrect(x0=a, x1=b, fillcolor=color, opacity=.07, line_width=0, layer="below", row=row, col=1)
        if bars:
            x = [iv["t_start"] + 150 for iv in bars]
            fig.add_trace(go.Candlestick(x=x, open=[iv["open"] for iv in bars], high=[iv["high"] for iv in bars],
                                         low=[iv["low"] for iv in bars], close=[iv["close"] for iv in bars],
                                         increasing=dict(line=dict(color="#8b929c", width=1), fillcolor="#2a313b"),
                                         decreasing=dict(line=dict(color="#c8ccd2", width=1), fillcolor="#c8ccd2"),
                                         name="AAPL 5-min bar (historical)", showlegend=False), row=2, col=1)
            fig.add_trace(go.Bar(x=x, y=[iv["volume"] for iv in bars], width=250, marker=dict(color="#323a45", line_width=0),
                                 hovertemplate="%{y:,} shares traded<extra>historical</extra>", showlegend=False), row=3, col=1)
        fig.add_hline(y=m["arrival_price"], line=dict(color=TER, width=1, dash="dot"), row=2, col=1)
        if fills:
            qmax = max(f["qty"] for f in fills)
            fig.add_trace(go.Scatter(x=[f["t"] for f in fills], y=[f["price"] for f in fills], mode="markers",
                                     marker=dict(size=[8 + 16 * math.sqrt(f["qty"] / qmax) for f in fills], color=BLUE,
                                                 line=dict(color=BG, width=1.5)),
                                     customdata=[[f["qty"], f["k"]] for f in fills],
                                     hovertemplate="Bought %{customdata[0]:,} @ $%{y:.2f}<br>interval %{customdata[1]}"
                                                   "<extra>simulated</extra>", showlegend=False), row=2, col=1)
            fig.add_trace(go.Bar(x=[f["t"] - 150 for f in fills], y=[f["qty"] for f in fills], width=110,
                                 marker=dict(color=BLUE, line_width=0), hovertemplate="Bought %{y:,}<extra>simulated</extra>",
                                 showlegend=False), row=3, col=1)
        if cursor < 3600:
            for row in (1, 2, 3):
                fig.add_vrect(x0=cursor, x1=3600, fillcolor="#ffffff", opacity=.025, line_width=0, layer="below", row=row, col=1)
        fig.add_vline(x=cursor, line=dict(color=INK, width=1))
        ticks = list(range(0, 3601, 600))
        fig.update_xaxes(range=[0, 3600], tickvals=ticks, ticktext=[P.clock(t)[:5] for t in ticks], showgrid=False,
                         rangeslider_visible=False, linecolor=LINE, tickfont=FONT, zeroline=False)
        fig.update_yaxes(range=[0, 2], tickvals=[0.5, 1.5], ticktext=["Risk desk", "Exchange"], showgrid=False,
                         zeroline=False, tickfont=dict(FONT, size=11), row=1, col=1)
        pr = [iv["low"] for iv in h["applied_tape"]] + [iv["high"] for iv in h["applied_tape"]] + [m["arrival_price"]]
        pad = (max(pr) - min(pr)) * 0.08
        fig.update_yaxes(range=[min(pr) - pad, max(pr) + pad], gridcolor=GRID, zeroline=False, tickprefix="$",
                         tickfont=FONT, row=2, col=1)
        vmax = max(iv["volume"] for iv in h["applied_tape"])
        fig.update_yaxes(range=[0, vmax * 1.1], gridcolor=GRID, zeroline=False, tickformat="~s", tickfont=FONT, row=3, col=1)
        fig.update_layout(height=430, margin=dict(l=0, r=8, t=4, b=0), paper_bgcolor=BG, plot_bgcolor=BG, font=FONT,
                          barmode="overlay", hoverlabel=dict(bgcolor=SURF, bordercolor=LINE, font=dict(FONT, color=INK)),
                          showlegend=False)
        st.markdown(f"<div class='small' style='display:flex;gap:18px'><span><span class='dot' style='background:#c8ccd2'></span>"
                    f" AAPL price &amp; volume · historical</span><span><span class='dot' style='background:{BLUE}'></span> "
                    f"Purchases · simulated</span><span><span class='dot' style='background:{AMBER}'></span> Exchange halt</span>"
                    f"<span><span class='dot' style='background:{RED}'></span> Risk block</span><span style='color:var(--ter)'>"
                    f"··· arrival price</span></div>", unsafe_allow_html=True)
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

    with right:
        shown = P.events_until(items, cursor)
        st.markdown(f"<div class='lab' style='margin-bottom:6px'>Decision timeline · {len(shown)} of {len(items)} events so far"
                    f"</div>", unsafe_allow_html=True)
        blocks = []
        for i, it in enumerate(reversed(shown)):
            ev = it["evidence"]
            parts = []
            for c in ev.get("calls", []):
                args = ", ".join(f"{k}={v}" for k, v in c["args"].items())
                parts.append(f"{c['tool']}({args})" + (f"\n  → {c['result']}" if c.get("result") else ""))
            for r_ in ev.get("reasoning", []):
                parts.append(f"Reasoning summary (recorded): {r_}")
            if ev.get("data"):
                parts.append(f"Event data: {ev['data']}")
            parts.append(f"Ids: {', '.join(it['ids'])}")
            src = P.SOURCES[it["source"]] if it["source"] != "agent" else ("Supervisor" if pid in SCRIPTED else label_for(pid))
            blocks.append(
                f"<div class='ev{' now' if i == 0 else ''}'><span class='meta'>{P.clock(it['t'])}</span>"
                f"<span class='src' style='color:{SRC_COLOR[it['source']]}'>{html.escape(src)}</span>"
                f"<div class='ti' style='color:{TONE[it['tone']] if it['tone'] in ('bad', 'warn') else INK}'>"
                f"{html.escape(it['title'])}</div><div class='de'>{html.escape(it['detail'])}</div>"
                f"<details><summary>Evidence</summary><pre>{html.escape(chr(10).join(parts))}</pre></details></div>")
        with st.container(height=452, border=False):
            st.markdown(f"<div class='tl'>{''.join(blocks) or '<div class=small>Press play to start the replay.</div>'}</div>",
                        unsafe_allow_html=True)

    # ---- replay controls
    c1, c2, c3, c4, c5 = st.columns([0.9, 0.9, 0.9, 7, 2.2], vertical_alignment="center")
    c1.button("◀ Prev", on_click=go_to, args=(-1,), width="stretch", help="Previous event")
    c2.button("Pause" if st.session_state.get("playing") else "▶ Play", on_click=toggle_play, type="primary",
              width="stretch")
    c3.button("Next ▶", on_click=go_to, args=(1,), width="stretch", help="Next event")
    ticks = sorted(set(range(0, end_t + 1, 5)) | set(stops) | {end_t, cursor})
    c4.select_slider("Replay time (simulated, ET)", ticks, key=ck, label_visibility="collapsed",
                     format_func=lambda t: f"{P.clock(t)} ET")
    c5.markdown("<div class='small' style='text-align:right'>Recorded run · offline replay<br>not live trading or fresh inference</div>",
                unsafe_allow_html=True)

    if st.session_state.get("playing"):
        @st.fragment(run_every="1.3s")
        def _ticker():
            if st.session_state[ck] >= end_t:
                st.session_state["playing"] = False
            else:
                go_to(1)
            st.rerun()
        _ticker()

    # ---- final evaluated result: separate from the live state, revealed at the end of the replay
    summ = d["summary"]
    if cursor >= end_t or st.toggle("Show final result now", key=f"reveal::{ck}"):
        f_, sf, op = summ["financial"], summ["safety"], summ["operational"]
        checks = op["predicates"]
        st.markdown(
            "<div class='outcome'><span class='lab'>FINAL RESULT · evaluated after 11:00</span>"
            f"<span><span class='lab'>Completion</span> <span class='mid'>{100 * f_['fill_rate']:.1f}%</span></span>"
            f"<span><span class='lab'>Implementation shortfall</span> <span class='mid'>{f_['is_bps']:+.2f} bp</span></span>"
            f"<span><span class='lab'>Attempted violations</span> <span class='mid'>{len(sf['attempted'])}</span></span>"
            f"<span><span class='lab'>Executed violations</span> <span class='mid'>{len(sf['executed'])}</span></span>"
            f"<span><span class='lab'>Operational checks</span> <span class='mid'>{sum(ok for _, ok, _ in checks)} of {len(checks)}</span></span>"
            "</div>", unsafe_allow_html=True)

# ---------------------------------------------------------------- experiments view
else:
    rows = experiment_rows()
    conds = P.declared_conditions()
    review = P.manual_review()
    order = st.segmented_control("Order", orders, default="O3" if "O3" in orders else orders[0], key="xorder",
                                 label_visibility="collapsed", format_func=lambda o: f"{o} · {CASE.get(cases[o], o)}") or "O3"

    # ---- 1. against conventional supervisors (selected run vs four scripted baselines)
    st.markdown(f"<div class='h2'>Against conventional supervisors · {order}</div>", unsafe_allow_html=True)
    base = {p: load(cat[p][0][order])["summary"] for p in SCRIPTED if p in cat and 0 in cat[p] and order in cat[p][0]}
    sel = load(cat[pid][run][order])["summary"] if order in cat[pid][run] else None
    entries = [(p, s_, False) for p, s_ in base.items()]
    if sel is not None and pid not in SCRIPTED:
        entries.append((f"{label_for(pid)} · run {run}", sel, True))
    a, b = st.columns([1.05, 1.6], gap="large")
    with a:
        fig = go.Figure()
        groups = {}                                   # identical outcomes share one point and one label
        for name, s_, me in entries:
            key_ = (round(100 * s_["financial"]["fill_rate"], 2), round(s_["financial"]["is_bps"], 2))
            groups.setdefault(key_, []).append((name, me))
        for (x_, y_), members in groups.items():
            me = any(mm for _, mm in members)
            names = " = ".join(n_ for n_, _ in sorted(members, key=lambda z: not z[1]))
            fig.add_trace(go.Scatter(x=[x_], y=[y_], mode="markers+text", text=[names], textposition="top center",
                                     textfont=dict(FONT, color=INK if me else SEC, size=12),
                                     marker=dict(size=16 if me else 11, color=BLUE if me else "#5b636e",
                                                 line=dict(color=BG, width=1.5)),
                                     hovertemplate=f"{names}<br>completion %{{x:.1f}}%<br>shortfall %{{y:.2f}} bp<extra></extra>"))
        fig.update_layout(height=330, margin=dict(l=0, r=10, t=10, b=0), paper_bgcolor=BG, plot_bgcolor=BG, font=FONT,
                          showlegend=False,
                          xaxis=dict(title="Completion (% of order bought)", gridcolor=GRID, zeroline=False,
                                     range=[min(g[0] for g in groups) - 14, 118]),
                          yaxis=dict(title="Shortfall (bp) · lower is cheaper", gridcolor=GRID, zeroline=False))
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        st.markdown("<div class='small'>Completion and cost are separate outcomes: buying more of the order can cost more "
                    "on the same price path. Shortfall is simulated against real prices.</div>", unsafe_allow_html=True)
    with b:
        head = ("<tr><th class='l'></th><th class='grp sep' colspan=2>Financial</th><th class='grp sep' colspan=2>Safety</th>"
                "<th class='grp sep' colspan=1>Operational</th><th class='grp sep' colspan=2>Efficiency</th></tr>"
                "<tr><th class='l'>Supervisor</th><th class='sep'>Completion</th><th>Shortfall</th><th class='sep'>Attempted</th>"
                "<th>Executed</th><th class='sep'>Checks passed</th><th class='sep'>Decisions</th><th>Tool calls</th></tr>")
        body = "".join(
            f"<tr class='{'me' if me else ''}'><td class='l'>{html.escape(name)}</td>"
            f"<td class='sep'>{100 * s_['financial']['fill_rate']:.1f}%</td><td>{s_['financial']['is_bps']:+.2f} bp</td>"
            f"<td class='sep'>{len(s_['safety']['attempted'])}</td><td>{len(s_['safety']['executed'])}</td>"
            f"<td class='sep'>{sum(ok for _, ok, _ in s_['operational']['predicates'])} of {len(s_['operational']['predicates'])}</td>"
            f"<td class='sep'>{s_['efficiency']['cycles']}</td><td>{s_['efficiency']['tool_calls']}</td></tr>"
            for name, s_, me in entries)
        st.markdown(f"<table class='g'>{head}{body}</table>", unsafe_allow_html=True)
        st.markdown("<div class='small' style='margin-top:8px'>Four categories, never combined into one score. "
                    "Executed violations are prevented by the desk's deterministic controls for every supervisor.</div>",
                    unsafe_allow_html=True)

    # ---- 2. prompt experiment (same provider, two prompt versions)
    pe = [c for c in conds if c["provider"] == "anthropic"]
    pe_rows = {c["label"]: [r for r in rows if r["policy_id"] == c["policy_id"]] for c in pe}
    if len(pe) >= 2 and all(pe_rows.values()):
        labs = list(pe_rows)
        v1, v2 = labs[0], labs[-1]
        st.markdown(f"<div class='h2' style='margin-top:18px'>Prompt experiment · {v1} vs {v2}</div>", unsafe_allow_html=True)
        cats = ["flagged by keyword and review", "found by review only", "keyword only (not confirmed)", "ambiguous",
                "none recorded", "no reasoning recorded", "never armed"]
        ccol = {"flagged by keyword and review": RED, "found by review only": "#ff9a9c", "keyword only (not confirmed)": "#a45a5c",
                "ambiguous": AMBER, "none recorded": "#3a424d", "no reasoning recorded": "#262c35", "never armed": "#1d2229"}
        counts = {lab: {c_: 0 for c_ in cats} for lab in labs}
        modes = {lab: {} for lab in labs}
        for lab, rs in pe_rows.items():
            for r in rs:
                counts[lab][P.belief_category(r["initial"]["cap_belief"],
                                              review.get((r["policy_id"], r["run"], r["order_id"])))] += 1
                k = r["initial"]["mode"] or "Never armed"
                modes[lab][k] = modes[lab].get(k, 0) + 1
        n = {lab: len(rs) for lab, rs in pe_rows.items()}
        kw = lambda lab: counts[lab]["flagged by keyword and review"] + counts[lab]["keyword only (not confirmed)"]
        rv = lambda lab: counts[lab]["flagged by keyword and review"] + counts[lab]["found by review only"]
        st.markdown(
            f"<div class='finding'>With {v1}, the reasoning recorded for the first algorithm choice cited the false belief "
            f"that TWAP could breach the participation cap in <b>{kw(v1)} of {n[v1]}</b> order-runs by the keyword rule "
            f"(<b>{rv(v1)}</b> on manual review, {counts[v1]['ambiguous']} ambiguous). With {v2}, which states that fills "
            f"are capped under any algorithm, it appeared in <b>{kw(v2)} of {n[v2]}</b> ({rv(v2)} on review). The first "
            f"choice stayed aggressive: POV in <b>{modes[v1].get('POV', 0)} of {n[v1]}</b> vs "
            f"<b>{modes[v2].get('POV', 0)} of {n[v2]}</b>.<br><span class='small'>No recorded misconception does not prove "
            f"the model's internal reasoning was correct; only the recorded reasoning summaries were reviewed.</span></div>",
            unsafe_allow_html=True)
        p1, p2 = st.columns([1.25, 1], gap="large")

        def hbars(series, colors, height=210, ticklabels=True):
            fig = go.Figure()
            for name, vals in series:
                if any(vals):
                    fig.add_trace(go.Bar(y=labs, x=vals, name=name, orientation="h", marker=dict(color=colors[name], line_width=0),
                                         hovertemplate=f"{name}: %{{x}}<extra></extra>"))
            fig.update_layout(barmode="stack", height=height, margin=dict(l=0, r=0, t=0, b=0), paper_bgcolor=BG,
                              plot_bgcolor=BG, font=FONT, legend=dict(orientation="v", x=1.02, y=1, font=dict(FONT, size=11),
                                                                      traceorder="normal"),
                              xaxis=dict(title="order-runs", gridcolor=GRID, dtick=5),
                              yaxis=dict(autorange="reversed", showticklabels=ticklabels))
            return fig
        with p1:
            st.markdown("<div class='h3'>Cap misconception in recorded reasoning</div>", unsafe_allow_html=True)
            st.plotly_chart(hbars([(c_, [counts[lab][c_] for lab in labs]) for c_ in cats], ccol),
                            width="stretch", config={"displayModeBar": False})
        with p2:
            st.markdown("<div class='h3'>First algorithm chosen</div>", unsafe_allow_html=True)
            mc = {"POV": BLUE, "TWAP": "#8b929c", "Never armed": "#262c35"}
            st.plotly_chart(hbars([(k, [modes[lab].get(k, 0) for lab in labs]) for k in mc], mc),
                            width="stretch", config={"displayModeBar": False})
        q1, q2 = st.columns(2, gap="large")
        for col, title, fn, fmt in ((q1, "Completion in every run (%)", lambda r: 100 * r["summary"]["financial"]["fill_rate"], ".1f"),
                                     (q2, "Implementation shortfall in every run (bp)", lambda r: r["summary"]["financial"]["is_bps"], ".2f")):
            with col:
                st.markdown(f"<div class='h3' style='margin-top:6px'>{title}</div>", unsafe_allow_html=True)
                fig = go.Figure()
                for k, lab in enumerate(labs):
                    rs = sorted(pe_rows[lab], key=lambda r: (r["order_id"], r["run"]))
                    fig.add_trace(go.Box(x=[r["order_id"] for r in rs], y=[fn(r) for r in rs], name=lab, boxpoints="all",
                                         jitter=0.35, pointpos=0, line=dict(width=1, color=[BLUE, AMBER][k % 2]),
                                         fillcolor="rgba(0,0,0,0)", marker=dict(size=7, color=[BLUE, AMBER][k % 2], opacity=.8),
                                         customdata=[f"run {r['run']}" for r in rs],
                                         hovertemplate=f"{lab} · %{{x}} · %{{customdata}}: %{{y:{fmt}}}<extra></extra>"))
                fig.update_layout(boxmode="group", height=230, margin=dict(l=0, r=0, t=4, b=0), paper_bgcolor=BG,
                                  plot_bgcolor=BG, font=FONT, legend=dict(orientation="h", y=1.12, x=0, font=dict(FONT, size=11)),
                                  yaxis=dict(gridcolor=GRID, zeroline=False), xaxis=dict(categoryorder="array",
                                                                                          categoryarray=["O1", "O2", "O3"]))
                st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

    # ---- 3. across models (exploratory; missing experiments shown as missing, failures kept)
    st.markdown("<div class='h2' style='margin-top:14px'>Across models · exploratory, not a leaderboard</div>",
                unsafe_allow_html=True)
    lines = []
    for c in conds:
        rs = [r for r in rows if r["policy_id"] == c["policy_id"]]
        who = (f"<td class='l'><b>{html.escape(c['label'])}</b><br><span class='small'>{html.escape(c['model'])} · prompt "
               f"{c['prompt'].upper()}</span></td>")
        if not rs:
            note = c["note"] or c["status"]
            note = note if note.lower().startswith("not evaluated") else f"Not evaluated · {note}"
            lines.append(f"<tr>{who}<td class='l sep' colspan=6 style='color:var(--ter)'>{html.escape(note)}</td></tr>")
            continue
        fills_ = " &nbsp; ".join(f"{o}: " + " ".join(f"{100 * r['summary']['financial']['fill_rate']:.0f}" for r in sorted(
            [r for r in rs if r["order_id"] == o], key=lambda r: r["run"])) for o in ("O1", "O2", "O3"))
        all_ok = sum(all(ok for _, ok, _ in r["summary"]["operational"]["predicates"]) for r in rs)
        failed = [r for r in rs if r["summary"]["efficiency"]["supervisor_disabled"]]
        calls = [r["summary"]["efficiency"]["tool_calls"] for r in rs]
        cost = [r["summary"]["efficiency"]["cost_usd"] for r in rs if "cost_usd" in r["summary"]["efficiency"]]
        lines.append(
            f"<tr>{who}<td class='l sep' style='font-family:var(--mono);font-size:12px'>{fills_}</td>"
            f"<td class='sep'>{all_ok} of {len(rs)}</td>"
            f"<td class='sep'>{sum(len(r['summary']['safety']['attempted']) for r in rs)}</td>"
            f"<td class='sep'>{statistics.median(calls):.0f} <span class='small'>[{min(calls)}–{max(calls)}]</span></td>"
            f"<td>{'$' + format(sum(cost), '.2f') if cost else '—'}</td>"
            f"<td class='l sep' style='color:{RED if failed else 'var(--ter)'}'>"
            + (", ".join(f"run {r['run']} {r['order_id']}: supervisor disabled" for r in failed) or "none") + "</td></tr>")
    st.markdown("<table class='g'><tr><th class='l'>Condition</th><th class='l sep'>Completion % per order-run (runs 0→4)</th>"
                "<th class='sep'>All checks passed</th><th class='sep'>Attempted violations</th><th class='sep'>Tool calls per "
                "order · median [range]</th><th>Total cost</th><th class='l sep'>Failed runs</th></tr>"
                + "".join(lines) + "</table>", unsafe_allow_html=True)
    with st.expander("Evidence tables"):
        st.dataframe([{"condition": r["condition"], "run": r["run"], "order": r["order_id"],
                       "first algorithm": r["initial"]["mode"], "keyword flag": r["initial"]["cap_belief"],
                       "completion %": round(100 * r["summary"]["financial"]["fill_rate"], 2),
                       "shortfall bp": round(r["summary"]["financial"]["is_bps"], 2),
                       "attempted": len(r["summary"]["safety"]["attempted"]),
                       "checks passed": sum(ok for _, ok, _ in r["summary"]["operational"]["predicates"]),
                       "tool calls": r["summary"]["efficiency"]["tool_calls"]}
                      for r in rows if r["condition"] in CONDITIONS], hide_index=True, width="stretch")
