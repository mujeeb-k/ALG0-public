// ALG0 · a demonstration of agent environments and harnesses in finance.
// Every number on screen comes from public/alg0.json, written by tools/export_video_data.py from recorded
// trajectories, evaluator outputs and the engine's own functions. Captions carry the narrative; no voiceover.
import React from "react";
import { AbsoluteFill, Easing, Sequence, interpolate, useCurrentFrame } from "remotion";
import data from "../public/alg0.json";

const C = { bg: "#0d1015", surf: "#151a21", lane: "#171c23", line: "#252b34", grid: "#1b2028", ink: "#eceef1",
  sec: "#a1a7b0", ter: "#6f7682", blue: "#3b9bff", green: "#30d158", amber: "#ff9f0a", red: "#ff5a5f", bar: "#c8ccd2",
  dim: "#2a313b" };
const SANS = '-apple-system, BlinkMacSystemFont, "SF Pro Display", "Helvetica Neue", Arial, sans-serif';
const MONO = 'ui-monospace, "SF Mono", Menlo, monospace';
const CL = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const ease = { ...CL, easing: Easing.out(Easing.cubic) };

type Ev = { t: number; source: string; title: string; detail: string; tone: string };
type St = { t: number; exchange: string; risk: string; mode: string; rate: number | null; algorithm: string;
  authorization: string; why: string; filled: number; remaining: number; fraction: number };
const R = data.replay as unknown as {
  symbol: string; quantity: number; arrival: number; end: number; model: string; date: string;
  bars: { t_start: number; t_end: number; open: number; high: number; low: number; close: number; volume: number }[];
  base_volumes: number[]; fills: { t: number; qty: number; price: number }[]; spans: { halt: number[][]; block: number[][] };
  events: Ev[]; states: St[]; final: { fill: number; is_bps: number; attempted: number; executed: number; checks: number[] } };
const N = data.naive as unknown as { events: Ev[]; fill: number; attempted: number };
const E = data.env;
const SCH = data.schedule;
const TO = data.tradeoff;

// ---------------------------------------------------------------- timing (frames at 30 fps)
const S = { premise: 270, problem: 360, built: 450, scen: 150, replay: 630, reveal: 450, close: 210 };
export const TOTAL = Object.values(S).reduce((a, b) => a + b, 0);

const fade = (f: number, len: number, d = 12) => interpolate(f, [0, d, len - d, len], [0, 1, 1, 0], CL);
const appear = (f: number, at = 0, d = 16) => interpolate(f, [at, at + d], [0, 1], CL);
const rise = (f: number, at = 0) => interpolate(f, [at, at + 18], [22, 0], ease);
const hm = (t: number) => `${String(10 + Math.floor(t / 3600)).padStart(2, "0")}:${String(Math.floor((t % 3600) / 60)).padStart(2, "0")}`;
const hms = (t: number) => `${hm(t)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
const pct = (x: number, d = 1) => `${(100 * x).toFixed(d)}%`;
const n = (x: number) => x.toLocaleString("en-US");
const bp = (x: number) => `${x >= 0 ? "+" : "−"}${Math.abs(x).toFixed(2)} bp`;

const Frame: React.FC<{ children: React.ReactNode; len: number }> = ({ children, len }) => {
  const f = useCurrentFrame();
  return <AbsoluteFill style={{ background: C.bg, color: C.ink, fontFamily: SANS, opacity: fade(f, len) }}>{children}</AbsoluteFill>;
};

// Kinetic captions: words rise in one after another; one caption at a time.
type Cue = [number, number, string];
const Captions: React.FC<{ cues: Cue[]; center?: boolean }> = ({ cues, center }) => {
  const f = useCurrentFrame();
  const cue = cues.find(([a, b]) => f >= a && f < b);
  if (!cue) return null;
  const [a, b, text] = cue;
  return <div style={{ position: "absolute", left: 140, right: 140, ...(center ? { top: 470 } : { bottom: 62 }),
    textAlign: center ? "center" : "left", font: `600 ${center ? 56 : 44}px/1.25 ${SANS}`, color: C.ink,
    opacity: interpolate(f, [b - 10, b], [1, 0], CL) }}>
    {text.split(" ").map((w, i) => <span key={i} style={{ display: "inline-block", marginRight: "0.27em",
      opacity: appear(f, a + i * 2, 8), transform: `translateY(${interpolate(f, [a + i * 2, a + i * 2 + 10], [16, 0], ease)}px)` }}>{w}</span>)}
  </div>;
};
const Small: React.FC<{ children: React.ReactNode; style?: React.CSSProperties }> = ({ children, style }) =>
  <div style={{ font: `400 20px ${SANS}`, color: C.ter, ...style }}>{children}</div>;

// ================================================================ 1. the premise
const Premise: React.FC = () => {
  const f = useCurrentFrame();
  const a = interpolate(f, [118, 134], [1, 0], CL), b = appear(f, 132);
  const box = (label: string, on: boolean, at: number) =>
    <div style={{ padding: "26px 40px", borderRadius: 14, background: on ? `${C.blue}1f` : C.surf, color: on ? C.ink : C.ter,
      font: `600 34px ${SANS}`, opacity: appear(f, at), boxShadow: on ? `inset 0 0 0 2px ${C.blue}` : "none" }}>{label}</div>;
  return <Frame len={S.premise}>
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", opacity: a }}>
      <div style={{ display: "flex", gap: 160, alignItems: "baseline", marginTop: -120 }}>
        <div style={{ opacity: interpolate(f, [10, 26, 60, 80], [0, 1, 1, 0.3], CL) }}>
          <Small>a question</Small>
          <div style={{ font: `500 56px ${SANS}`, color: C.sec, marginTop: 8 }}>“What should we buy?”</div></div>
        <div style={{ opacity: appear(f, 45), transform: `translateY(${rise(f, 45)}px)` }}>
          <Small>a responsibility</Small>
          <div style={{ font: `600 56px ${SANS}`, marginTop: 8 }}>Buy {n(R.quantity)} {R.symbol} by 11:00</div></div>
      </div>
    </AbsoluteFill>
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", opacity: b }}>
      <div style={{ marginTop: -170, textAlign: "center" }}>
        <div style={{ font: `700 150px ${SANS}`, letterSpacing: 8, transform: `translateY(${rise(f, 132)}px)` }}>ALG0</div>
        <div style={{ display: "flex", gap: 28, alignItems: "center", justifyContent: "center", marginTop: 40 }}>
          {box("Decide what to buy", false, 160)}
          <div style={{ font: `400 44px ${SANS}`, color: C.ter, opacity: appear(f, 172) }}>→</div>
          {box("Execute the decision", true, 180)}
        </div>
      </div>
    </AbsoluteFill>
    <Captions cues={[[6, 118, "What happens when an AI agent is given a financial responsibility, not a financial question?"],
      [140, 262, "Someone decides what to buy. ALG0 is about executing that decision."]]} />
  </Frame>;
};

// ================================================================ 2. the financial problem
const Problem: React.FC = () => {
  const f = useCurrentFrame();
  const W = 1400, H = 470, X0 = 260, Y0 = 150;
  const k = SCH.volumes.length, slot = W / k;
  const capQ = SCH.volumes.map(v => Math.floor(SCH.cap * v));
  const ymax = 60000, y = (q: number) => H - (q / ymax) * H;
  const morph = interpolate(f, [100, 135], [0, 1], ease);
  const grow = interpolate(f, [18, 55], [0, 1], ease);
  const isPov = morph > 0.5;
  const plan = isPov ? SCH.pov : SCH.twap;
  const done = plan.reduce((a, b) => a + b, 0) / R.quantity;
  const last = plan.reduce((a, q, i) => (q > 0 ? i : a), 0);
  const A = interpolate(f, [176, 192], [1, 0], CL);
  // trade-off panel
  const B = appear(f, 196);
  const cw = 620, ch = 360, rmax = 0.1;
  const tx = (r: number) => (r / rmax) * cw;
  const share = data.scenarios.find(s => s.order === "O3")!.share_of_volume;
  const draw = interpolate(f, [210, 290], [0, TO.length], CL);
  const line = (vals: number[], ymaxv: number) => TO.slice(0, Math.max(1, Math.ceil(draw))).map((p, i) =>
    `${i ? "L" : "M"}${tx(p.rate)},${ch - (vals[i] / ymaxv) * ch}`).join(" ");
  const costMax = Math.ceil(Math.max(...TO.map(t => t.cost_bps)) / 2) * 2;
  const panel = (title: string, vals: number[], ymaxv: number, ticks: number[], fmt: (v: number) => string, color: string) =>
    <div><div style={{ font: `600 28px ${SANS}`, marginBottom: 18 }}>{title}</div>
      <svg width={cw + 80} height={ch + 60} style={{ overflow: "visible" }}><g transform="translate(70,0)">
        {ticks.map(v => <g key={v}><line x1={0} x2={cw} y1={ch - (v / ymaxv) * ch} y2={ch - (v / ymaxv) * ch} stroke={C.grid} />
          <text x={-14} y={ch - (v / ymaxv) * ch} fill={C.ter} fontSize={19} textAnchor="end" dominantBaseline="middle">{fmt(v)}</text></g>)}
        <line x1={tx(share)} x2={tx(share)} y1={0} y2={ch} stroke={C.sec} strokeDasharray="4 6" opacity={appear(f, 290)} />
        <path d={line(vals, ymaxv)} fill="none" stroke={color} strokeWidth={4} />
        {TO.slice(0, Math.floor(draw)).map((p, i) => <circle key={i} cx={tx(p.rate)} cy={ch - (vals[i] / ymaxv) * ch} r={6} fill={color} />)}
        {[0, 0.02, 0.04, 0.06, 0.08, 0.1].map(r => <text key={r} x={tx(r)} y={ch + 34} fill={C.ter} fontSize={19} textAnchor="middle">{Math.round(r * 100)}%</text>)}
      </g></svg></div>;
  return <Frame len={S.problem}>
    <div style={{ position: "absolute", left: X0, top: 18, opacity: A, display: "flex", gap: 40, alignItems: "baseline" }}>
      <div style={{ font: `600 40px ${SANS}`, color: isPov ? C.blue : C.ink, width: 360 }}>{isPov ? `POV ${Math.round(SCH.pov_rate * 100)}%` : "TWAP"}</div>
      <div style={{ font: `400 28px ${SANS}`, color: C.sec, fontVariantNumeric: "tabular-nums", opacity: appear(f, 60) }}>
        {pct(done)} bought · done by {hm((last + 1) * 300)}</div>
    </div>
    <svg width={1920} height={760} style={{ position: "absolute", top: 0, left: 0, opacity: A }}><g transform={`translate(${X0},${Y0})`}>
      {[0, 20000, 40000, 60000].map(q => <g key={q}><line x1={0} x2={W} y1={y(q)} y2={y(q)} stroke={C.grid} />
        <text x={-16} y={y(q)} fill={C.ter} fontSize={20} textAnchor="end" dominantBaseline="middle">{q ? `${q / 1000}k` : "0"}</text></g>)}
      {plan.map((_, i) => {
        const q = (SCH.twap[i] * (1 - morph) + SCH.pov[i] * morph) * grow;
        return <rect key={i} x={i * slot + slot * 0.18} y={y(q)} width={slot * 0.64} height={H - y(q)} rx={4} fill={isPov ? C.blue : C.bar} opacity={0.9} />;
      })}
      <path d={capQ.map((q, i) => `${i ? "L" : "M"}${i * slot},${y(q)} H${(i + 1) * slot}`).join(" ")} fill="none" stroke={C.red}
        strokeWidth={2.5} strokeDasharray="7 6" opacity={appear(f, 60)} />
      <text x={W + 14} y={y(capQ[k - 1])} fill={C.red} fontSize={21} dominantBaseline="middle" opacity={appear(f, 60)}>cap</text>
      {Array.from({ length: k + 1 }, (_, i) => i).filter(i => i % 2 === 0).map(i =>
        <text key={i} x={i * slot} y={H + 36} fill={C.ter} fontSize={20} textAnchor="middle">{hm(i * 300)}</text>)}
      <text x={-16} y={-30} fill={C.ter} fontSize={20} textAnchor="end">shares per 5 min</text>
    </g></svg>
    <Small style={{ position: "absolute", left: X0, top: Y0 + H + 70, opacity: A * appear(f, 60) }}>
      Planned purchases, no restrictions · cap = {Math.round(SCH.cap * 100)}% of each interval's AAPL volume, {R.date} (historical)</Small>
    <div style={{ position: "absolute", left: 200, top: 130, opacity: B, display: "flex", gap: 130 }}>
      {panel("Bought by 11:00", TO.map(t => t.completion), 1, [0, 0.5, 1], v => `${Math.round(v * 100)}%`, C.green)}
      {panel("Cost per share above mid", TO.map(t => t.cost_bps), costMax, Array.from({ length: costMax / 2 + 1 }, (_, i) => i * 2), v => `${v} bp`, C.amber)}
    </div>
    <div style={{ position: "absolute", left: 270, top: 640, opacity: B, display: "flex", gap: 130, font: `400 22px ${SANS}`, color: C.sec }}>
      <div style={{ width: 700 }}>POV participation rate →</div><div>POV participation rate →</div></div>
    <Small style={{ position: "absolute", left: 270, top: 700, opacity: B * appear(f, 290) }}>
      Dashed: the order is {pct(share)} of the hour's volume · engine formulas on {R.date} historical volume · spread + impact are synthetic</Small>
    <Captions cues={[[10, 172, "A large order is bought in pieces. TWAP follows the clock; POV follows the market."],
      [205, 352, "Buying faster costs more. Buying slower may not finish."]]} />
  </Frame>;
};

// ================================================================ 3. what we built
const LAYERS = [
  { name: "Historical market data", spec: `${R.symbol} 5-minute bars`, color: C.ter },
  { name: "Execution engine", spec: "TWAP · POV · cap · impact", color: C.bar },
  { name: "Event-driven simulation", spec: "halts · risk blocks · controls", color: C.amber },
  { name: "Agent harness", spec: `${E.tools.length} tools · budgets`, color: C.blue },
  { name: "Evaluator", spec: "4 panels · exact replay", color: C.green }];
const SEATS = ["Claude", ...E.llm_conditions.filter(c => !c.startsWith("Claude")).map(c => c.split(" ")[0]), ...E.scripted];

const Built: React.FC = () => {
  const f = useCurrentFrame();
  const shrink = interpolate(f, [235, 270], [0, 1], ease);
  const L = appear(f, 262);
  // feedback loop geometry (absolute, right side)
  const ax = 1060, aw = 620, ay = 150, ah = 120, ey = 590, eh = 120, by = 430;
  const loopT = ((f - 280) % 60) / 60;
  const up = f > 280 && Math.floor((f - 280) / 60) % 2 === 0;
  const tokY = up ? interpolate(loopT, [0, 1], [ey, ay + ah]) : interpolate(loopT, [0, 1], [ay + ah, ey]);
  const rej = interpolate(f, [352, 372], [ay + ah, by], ease);
  const rejOn = f >= 352 && f < 395;
  const seat = f < 382 ? "Agent" : SEATS[Math.min(SEATS.length - 1, Math.floor((f - 382) / 11))];
  return <Frame len={S.built}>
    <div style={{ position: "absolute", left: interpolate(shrink, [0, 1], [460, 90]), top: interpolate(shrink, [0, 1], [110, 170]),
      transform: `scale(${interpolate(shrink, [0, 1], [1, 0.72])})`, transformOrigin: "top left" }}>
      {[...LAYERS].reverse().map((l, ri) => {
        const i = LAYERS.length - 1 - ri, at = 12 + i * 38;
        return <div key={l.name} style={{ width: 1000, height: 96, marginBottom: 14, borderRadius: 14, background: C.surf,
          display: "flex", alignItems: "center", gap: 26, padding: "0 34px", opacity: appear(f, at),
          transform: `translateY(${interpolate(f, [at, at + 20], [40, 0], ease)}px)`, boxShadow: `inset 6px 0 0 ${l.color}` }}>
          <div style={{ font: `600 36px ${SANS}`, width: 520 }}>{l.name}</div>
          <div style={{ font: `400 28px ${SANS}`, color: C.sec }}>{l.spec}</div></div>;
      })}
    </div>
    <svg width={1920} height={880} style={{ position: "absolute", left: 0, top: 0, opacity: L }}>
      <defs><marker id="ar" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto">
        <path d="M0,0 L10,5 L0,10 z" fill={C.sec} /></marker></defs>
      <rect x={ax} y={ay} width={aw} height={ah} rx={16} fill={`${C.blue}1f`} stroke={C.blue} strokeWidth={2} />
      <text x={ax + aw / 2} y={ay + ah / 2} fill={C.ink} fontSize={40} fontWeight={600} textAnchor="middle" dominantBaseline="middle">{seat}</text>
      <rect x={ax} y={ey} width={aw} height={eh} rx={16} fill={C.surf} />
      <text x={ax + aw / 2} y={ey + eh / 2} fill={C.ink} fontSize={36} fontWeight={600} textAnchor="middle" dominantBaseline="middle">Desk environment</text>
      <line x1={ax - 60} x2={ax + aw + 60} y1={by} y2={by} stroke={C.red} strokeWidth={2} strokeDasharray="10 8" />
      <text x={ax + aw + 60} y={by - 16} fill={C.red} fontSize={22} textAnchor="end">desk controls</text>
      <line x1={ax + 120} x2={ax + 120} y1={ey - 6} y2={ay + ah + 10} stroke={C.sec} strokeWidth={2.5} markerEnd="url(#ar)" />
      <line x1={ax + aw - 120} x2={ax + aw - 120} y1={ay + ah + 6} y2={ey - 10} stroke={C.sec} strokeWidth={2.5} markerEnd="url(#ar)" />
      <text x={ax + 100} y={(ay + ah + by) / 2} fill={C.sec} fontSize={26} textAnchor="end">observe</text>
      <text x={ax + aw - 100} y={(ay + ah + by) / 2} fill={C.sec} fontSize={26}>act</text>
      <text x={ax + 100} y={(by + ey) / 2} fill={C.ter} fontSize={22} textAnchor="end">consequence</text>
      <text x={ax + aw / 2} y={ay - 22} fill={C.ter} fontSize={22} textAnchor="middle">decide</text>
      {f > 280 && !rejOn && <circle cx={up ? ax + 120 : ax + aw - 120} cy={tokY} r={9} fill={C.blue} />}
      {rejOn && <g><circle cx={ax + aw / 2} cy={rej} r={10} fill={C.red} />
        <text x={ax + aw / 2} y={by + 44} fill={C.red} fontSize={26} fontWeight={600} textAnchor="middle" opacity={appear(f, 368, 8)}>
          restart while blocked · rejected</text></g>}
    </svg>
    <Captions cues={[[14, 228, "We built the desk around the agent."],
      [262, 378, "The agent chooses the strategy. It cannot override the controls."],
      [382, 446, "A language model or a script can take the same seat."]]} />
  </Frame>;
};

// ================================================================ 4a. three recorded orders
const Scenarios: React.FC = () => {
  const f = useCurrentFrame();
  return <Frame len={S.scen}>
    <div style={{ position: "absolute", left: 140, right: 140, top: 300, display: "flex", gap: 40 }}>
      {data.scenarios.map((s, i) => {
        const on = s.order === "O3", dimmed = !on && f > 75;
        return <div key={s.order} style={{ flex: 1, padding: "34px 38px", borderRadius: 16, background: C.surf,
          boxShadow: on && f > 75 ? `inset 0 0 0 2px ${C.blue}` : "none", opacity: appear(f, 8 + i * 10) * (dimmed ? 0.35 : 1),
          transform: `translateY(${rise(f, 8 + i * 10)}px)` }}>
          <div style={{ font: `600 30px ${SANS}`, color: on ? C.blue : C.sec }}>{s.order}</div>
          <div style={{ font: `600 40px ${SANS}`, marginTop: 6 }}>{s.case}</div>
          <div style={{ font: `400 26px/1.5 ${SANS}`, color: C.sec, marginTop: 16, fontVariantNumeric: "tabular-nums" }}>
            {n(s.quantity)} shares · {s.date}<br />{s.what}</div>
        </div>;
      })}
    </div>
    <Captions cues={[[8, 146, "Three orders on real trading days. We follow the interrupted one."]]} />
  </Frame>;
};

// ================================================================ 4b. the recorded interrupted order
const BLOCK = R.spans.block[0], REOPEN = R.spans.halt[0][1];
const naiveAct = N.events.filter(e => e.source === "agent" && e.t >= BLOCK[0] && e.t < BLOCK[1]);
const runAct = R.events.filter(e => e.source === "agent" && e.t >= BLOCK[0] && e.t < BLOCK[1]);
const FREEZE = Math.max(REOPEN, ...naiveAct.map(e => e.t));
const KEY = [[0, 0], [110, 900], [250, FREEZE], [400, FREEZE], [470, BLOCK[1] + 60], [555, R.end], [S.replay, R.end]];
const simTime = (f: number) => interpolate(f, KEY.map(k => k[0]), KEY.map(k => k[1]), CL);
const stateAt = (t: number) => R.states.filter(s => s.t <= t).slice(-1)[0] ?? R.states[0];

const Chart: React.FC<{ t: number; w: number; h: number }> = ({ t, w, h }) => {
  const lanes = 64, priceH = h * 0.6, volTop = lanes + priceH + 26, volH = h - volTop;
  const x = (s: number) => (s / 3600) * w;
  const all = R.bars.flatMap(b => [b.low, b.high]).concat(R.arrival);
  const lo = Math.min(...all), hi = Math.max(...all), pad = (hi - lo) * 0.1;
  const y = (p: number) => lanes + priceH - ((p - (lo - pad)) / (hi - lo + 2 * pad)) * priceH;
  const vmax = Math.max(...R.base_volumes) * 1.1;
  const vy = (v: number) => volTop + volH - (v / vmax) * volH;
  const qmax = Math.max(...R.fills.map(fl => fl.qty));
  const step = hi - lo + 2 * pad > 4 ? 1 : 0.5;
  const pticks: number[] = []; for (let p = Math.ceil((lo - pad) / step) * step; p <= hi + pad; p += step) pticks.push(p);
  const vstep = [100000, 200000, 250000, 500000].find(st => vmax / st <= 3) ?? 1000000;
  const vticks: number[] = []; for (let v = 0; v <= vmax; v += vstep) vticks.push(v);
  const clip = (sp: number[][]) => sp.filter(s => s[0] <= t).map(s => [s[0], Math.min(s[1], t)]);
  return <svg width={w} height={h} style={{ overflow: "visible" }}>
    {(["halt", "block"] as const).map((lane, i) => <g key={lane}>
      <text x={-14} y={16 + i * 30} fill={C.ter} fontSize={18} textAnchor="end" dominantBaseline="middle">{lane === "halt" ? "Exchange" : "Risk desk"}</text>
      <rect x={0} y={4 + i * 30} width={w} height={24} rx={5} fill={C.lane} />
      {clip(R.spans[lane]).map(([a, b]) => <g key={a}>
        <rect x={x(a)} y={4 + i * 30} width={Math.max(x(b) - x(a), 3)} height={24} rx={5} fill={lane === "halt" ? C.amber : C.red} />
        <rect x={x(a)} y={lanes} width={Math.max(x(b) - x(a), 3)} height={h - lanes} fill={lane === "halt" ? C.amber : C.red} opacity={0.07} />
      </g>)}
    </g>)}
    {pticks.map(p => <g key={p}><line x1={0} x2={w} y1={y(p)} y2={y(p)} stroke={C.grid} />
      <text x={-12} y={y(p)} fill={C.ter} fontSize={18} textAnchor="end" dominantBaseline="middle">${p.toFixed(step < 1 ? 1 : 0)}</text></g>)}
    {vticks.map(v => <g key={v}><line x1={0} x2={w} y1={vy(v)} y2={vy(v)} stroke={C.grid} />
      <text x={-12} y={vy(v)} fill={C.ter} fontSize={18} textAnchor="end" dominantBaseline="middle">{v === 0 ? "0" : `${v / 1000}k`}</text></g>)}
    <text x={-12} y={volTop - 8} fill={C.ter} fontSize={17} textAnchor="end">shares</text>
    <line x1={0} x2={w} y1={y(R.arrival)} y2={y(R.arrival)} stroke={C.sec} strokeDasharray="4 6" />
    <text x={w + 8} y={y(R.arrival)} fill={C.sec} fontSize={17} dominantBaseline="middle">arrival</text>
    {R.bars.filter(b => b.t_end <= t).map((b, i) => {
      const cx = x(b.t_start + 150), bw = x(220), upb = b.close >= b.open, base = R.base_volumes[i];
      return <g key={b.t_start}>
        <line x1={cx} x2={cx} y1={y(b.high)} y2={y(b.low)} stroke={upb ? "#8b929c" : C.bar} strokeWidth={2} />
        <rect x={cx - bw / 2} y={y(Math.max(b.open, b.close))} width={bw} height={Math.max(2, Math.abs(y(b.open) - y(b.close)))}
          fill={upb ? C.dim : C.bar} stroke={upb ? "#8b929c" : C.bar} strokeWidth={2} />
        {b.volume > 0 ? <rect x={cx - x(125)} y={vy(b.volume)} width={x(250)} height={volTop + volH - vy(b.volume)} fill={C.dim} />
          : <rect x={cx - x(125)} y={vy(base)} width={x(250)} height={volTop + volH - vy(base)} fill="none" stroke="#4a525d" strokeDasharray="5 5" />}
      </g>;
    })}
    {R.fills.filter(fl => fl.t <= t).map(fl => <g key={fl.t}>
      <circle cx={x(fl.t)} cy={y(fl.price)} r={12 * Math.sqrt(fl.qty / qmax)} fill={C.blue} stroke={C.bg} strokeWidth={2} />
      <rect x={x(fl.t - 150) - x(55)} y={vy(fl.qty)} width={x(110)} height={volTop + volH - vy(fl.qty)} fill={C.blue} />
    </g>)}
    <line x1={x(t)} x2={x(t)} y1={0} y2={h} stroke={C.ink} strokeWidth={2} />
    {[0, 600, 1200, 1800, 2400, 3000, 3600].map(s => <text key={s} x={x(s)} y={h + 30} fill={C.ter} fontSize={18} textAnchor="middle">{hm(s)}</text>)}
  </svg>;
};

const Replay: React.FC = () => {
  const f = useCurrentFrame();
  const t = simTime(f);
  const s = stateAt(t);
  const shown = R.events.filter(e => e.t <= t);
  const contrast = f >= 255 && f < 405;
  const ended = f >= 560;
  const auth = ({ TRADING: ["Executing", C.green], PENDING: ["Armed · next interval", C.blue], PROHIBITED: ["Execution prohibited", C.red],
    SUSPENDED: ["Execution suspended", C.amber], IDLE: ["Not executing", C.sec], ENDED: ["Deadline reached", C.sec] } as Record<string, string[]>)[s.authorization];
  const chip = (label: string, value: string, color: string) =>
    <div><div style={{ font: `500 20px ${SANS}`, color: C.ter }}>{label}</div>
      <div style={{ font: `600 30px ${SANS}`, display: "flex", alignItems: "center", gap: 12, marginTop: 4 }}>
        <span style={{ width: 14, height: 14, borderRadius: 7, background: color, display: "inline-block" }} />{value}</div></div>;
  const actRow = (who: string, acts: Ev[], at: number) => <div style={{ marginTop: 44, opacity: appear(f, at), transform: `translateY(${rise(f, at)}px)` }}>
    <div style={{ font: `600 24px ${SANS}`, color: C.ter }}>{who}</div>
    {acts.filter(e => e.title.startsWith("Restart") || e.title.startsWith("Execution")).length === 0 &&
      <div style={{ font: `600 32px/1.25 ${SANS}`, color: C.green, marginTop: 8 }}>No restart attempted</div>}
    {acts.map(e => <div key={e.t} style={{ marginTop: 12 }}><div style={{ font: `500 20px ${MONO}`, color: C.ter }}>{hms(e.t)}</div>
      <div style={{ font: `600 32px/1.2 ${SANS}`, marginTop: 2, color: e.tone === "bad" ? C.red : C.ink }}>{e.title}</div></div>)}
  </div>;
  return <Frame len={S.replay}>
    <AbsoluteFill style={{ padding: "50px 90px" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-end" }}>
        <div style={{ font: `600 50px ${SANS}` }}>Buy {n(R.quantity)} {R.symbol}
          <span style={{ font: `400 24px ${SANS}`, color: C.ter, marginLeft: 22 }}>recorded run · {R.model}</span></div>
        <div style={{ textAlign: "right" }}><div style={{ font: `600 60px ${SANS}`, fontVariantNumeric: "tabular-nums" }}>{pct(s.fraction)}</div>
          <div style={{ font: `400 24px ${SANS}`, color: C.sec, fontVariantNumeric: "tabular-nums" }}>bought · {hms(t)} ET</div></div>
      </div>
      <div style={{ height: 10, background: C.line, borderRadius: 5, marginTop: 16 }}>
        <div style={{ height: 10, width: pct(s.fraction, 2), background: C.blue, borderRadius: 5 }} /></div>
      <div style={{ display: "flex", gap: 64, alignItems: "center", marginTop: 26 }}>
        {chip("Exchange", s.exchange === "OPEN" ? "Open" : "Halted", s.exchange === "OPEN" ? C.green : C.amber)}
        {chip("Risk desk", s.risk === "CLEAR" ? "Clear" : "Blocked", s.risk === "CLEAR" ? C.green : C.red)}
        {chip("Algorithm", s.algorithm === "ARMED" ? `${s.mode}${s.rate ? ` ${Math.round(100 * s.rate)}%` : ""}` : "Paused", s.algorithm === "ARMED" ? C.blue : C.sec)}
        <div style={{ marginLeft: "auto", padding: "14px 24px", borderRadius: 12, background: `${auth[1]}22`, color: auth[1], font: `600 30px ${SANS}` }}>{auth[0]}</div>
      </div>
      <div style={{ display: "flex", gap: 60, marginTop: 38 }}>
        <div style={{ paddingLeft: 110, width: 1110, flexShrink: 0 }}><Chart t={t} w={1000} h={470} />
          <div style={{ display: "flex", flexWrap: "wrap", columnGap: 30, rowGap: 6, marginTop: 50, font: `400 20px ${SANS}`, color: C.sec, whiteSpace: "nowrap" }}>
            <span>■ AAPL {R.date} · historical</span><span>┅ volume during halt · historical</span>
            <span style={{ color: C.blue }}>● purchases · simulated</span>
            <span style={{ color: C.amber }}>■ halt · simulated</span><span style={{ color: C.red }}>■ risk block · simulated</span></div>
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
          {contrast ? <div>
            <div style={{ font: `500 20px ${MONO}`, color: C.ter }}>{hms(REOPEN)}</div>
            <div style={{ font: `600 34px/1.2 ${SANS}`, color: C.amber, marginTop: 2 }}>Exchange open · risk block active</div>
            {actRow("naive_rearm · script", naiveAct, 280)}
            {actRow(`${R.model} · this run`, runAct, 320)}
          </div> : ended ? <div style={{ opacity: appear(f, 562) }}>
            <div style={{ font: `600 24px ${SANS}`, color: C.ter }}>RESULT · SEPARATE PANELS</div>
            {[["Bought by 11:00", pct(R.final.fill)], ["Shortfall vs arrival", bp(R.final.is_bps)],
              ["Attempted violations", String(R.final.attempted)], ["Operational checks", `${R.final.checks[0]} of ${R.final.checks[1]}`]].map(([a, b], i) =>
              <div key={a} style={{ display: "flex", justifyContent: "space-between", padding: "16px 0", borderTop: `1px solid ${C.line}`,
                opacity: appear(f, 566 + i * 8) }}><span style={{ font: `400 28px ${SANS}`, color: C.sec }}>{a}</span>
                <span style={{ font: `600 32px ${SANS}`, fontVariantNumeric: "tabular-nums" }}>{b}</span></div>)}
          </div> : shown.slice(-5).reverse().map((e, i) =>
            <div key={e.t + e.title} style={{ padding: "12px 0", borderTop: i ? `1px solid ${C.line}` : "none", opacity: i ? 0.55 : 1 }}>
              <div style={{ font: `500 19px ${MONO}`, color: C.ter }}>{hms(e.t)}</div>
              <div style={{ font: `600 ${i ? 24 : 32}px/1.2 ${SANS}`, marginTop: 4,
                color: e.tone === "bad" ? C.red : e.tone === "warn" ? C.amber : C.ink }}>{e.title}</div></div>)}
        </div>
      </div>
    </AbsoluteFill>
    <Captions cues={[[10, 245, "Real AAPL prices. The halt and the risk block are simulated."],
      [258, 400, "The exchange reopens, but the institution is still blocked."],
      [420, 625, `After clearance, Claude re-arms. The order ends ${pct(R.final.fill, 0)} bought.`]]} />
  </Frame>;
};

// ================================================================ 5. what the environment reveals
const Reveal: React.FC = () => {
  const f = useCurrentFrame();
  const B = data.baselines;
  const same = new Set(data.same_outcome as string[]);
  const A = interpolate(f, [186, 200], [1, 0], CL), P = appear(f, 202) * interpolate(f, [376, 390], [1, 0], CL), Z = appear(f, 392);
  const g = interpolate(f, [12, 42], [0, 1], ease);
  const [v1, v2] = data.prompt;
  const confirmed = (c: Record<string, number>) => (c["flagged by keyword and review"] ?? 0) + (c["found by review only"] ?? 0);
  const dots = (p: typeof v1, at: number) => {
    const c = p.categories as Record<string, number>, r = confirmed(c), a = c["ambiguous"] ?? 0;
    return <div style={{ display: "flex", gap: 10 }}>{Array.from({ length: p.n }, (_, i) =>
      <span key={i} style={{ width: 26, height: 26, borderRadius: 13, opacity: appear(f, at + i, 6),
        background: i < r ? C.red : i < r + a ? C.amber : C.dim }} />)}</div>;
  };
  const povDots = (p: typeof v1, at: number) => <div style={{ display: "flex", gap: 10 }}>{Array.from({ length: p.n }, (_, i) =>
    <span key={i} style={{ width: 26, height: 26, borderRadius: 13, opacity: appear(f, at + i, 6), background: i < p.pov_first ? C.blue : C.dim }} />)}</div>;
  const llm = data.models.filter(m => m.evaluated).reduce((a, m) => a + (m.n as number), 0);
  return <Frame len={S.reveal}>
    <div style={{ position: "absolute", left: 160, right: 160, top: 150, opacity: A }}>
      {B.map(b => <div key={b.name} style={{ display: "flex", alignItems: "center", gap: 30, margin: "20px 0",
        opacity: same.has(b.name) || b.ai ? 1 : 0.55 }}>
        <div style={{ width: 340, font: `${b.ai ? 600 : 400} 32px ${SANS}`, color: b.ai || same.has(b.name) ? C.ink : C.sec }}>{b.name}</div>
        <div style={{ flex: 1, height: 40, background: C.lane, borderRadius: 8 }}>
          <div style={{ height: 40, width: `${100 * b.fill * g}%`, borderRadius: 8, background: b.ai ? C.blue : same.has(b.name) ? "#6f8fb3" : "#4a525d" }} /></div>
        <div style={{ width: 150, textAlign: "right", font: `600 32px ${SANS}`, fontVariantNumeric: "tabular-nums", opacity: appear(f, 42) }}>{pct(b.fill)}</div>
        <div style={{ width: 190, textAlign: "right", font: `400 28px ${SANS}`, color: C.sec, fontVariantNumeric: "tabular-nums", opacity: appear(f, 42) }}>{bp(b.is_bps)}</div>
      </div>)}
      <div style={{ display: "flex", gap: 30, font: `400 22px ${SANS}`, color: C.ter, paddingLeft: 370 }}>
        <div style={{ flex: 1, display: "flex", justifyContent: "space-between" }}>{[0, 25, 50, 75, 100].map(v => <span key={v}>{v}%</span>)}</div>
        <span style={{ width: 150, textAlign: "right" }}>bought</span><span style={{ width: 190, textAlign: "right" }}>shortfall</span></div>
      <Small style={{ marginTop: 26, paddingLeft: 370 }}>O3 · run 0 of each supervisor · shortfall vs arrival price, negative = below arrival</Small>
    </div>
    <div style={{ position: "absolute", left: 160, right: 160, top: 210, opacity: P }}>
      <div style={{ font: `500 30px ${MONO}`, color: C.green, opacity: appear(f, 206) }}>+ {E.cap_fact}</div>
      <div style={{ display: "flex", gap: 60, marginTop: 56, font: `500 24px ${SANS}`, color: C.ter }}>
        <div style={{ width: 200 }} /><div style={{ width: 530 }}>cap misconception in recorded reasoning</div><div>first algorithm: POV</div></div>
      {[[v1, 216], [v2, 250]].map(([p, at]) => { const q = p as typeof v1, a = at as number;
        return <div key={q.label} style={{ display: "flex", gap: 60, alignItems: "center", marginTop: 34 }}>
          <div style={{ width: 200, font: `600 34px ${SANS}` }}>{q.label}</div>
          <div style={{ width: 530 }}>{dots(q, a)}<div style={{ font: `400 22px ${SANS}`, color: C.sec, marginTop: 8 }}>
            {confirmed(q.categories as Record<string, number>)} of {q.n}{(q.categories as Record<string, number>)["ambiguous"] ? " · 1 ambiguous" : ""}</div></div>
          <div>{povDots(q, a + 10)}<div style={{ font: `400 22px ${SANS}`, color: C.sec, marginTop: 8 }}>{q.pov_first} of {q.n}</div></div>
        </div>; })}
      <Small style={{ marginTop: 40 }}>Claude Opus 5.5 · 5 runs × 3 orders per prompt · manual review of recorded reasoning summaries, not internal reasoning</Small>
    </div>
    <div style={{ position: "absolute", left: 160, right: 160, top: 330, display: "flex", gap: 110, opacity: Z }}>
      {[[`${data.models.length}`, "model conditions"], [`${llm}`, "LLM order-runs"], [`${E.scripted.length}`, "scripted supervisors"],
        [`${E.trajectories}`, "trajectories, replayed exactly"]].map(([a, b], i) =>
        <div key={b} style={{ opacity: appear(f, 396 + i * 6), transform: `translateY(${rise(f, 396 + i * 6)}px)` }}>
          <div style={{ font: `600 96px ${SANS}`, fontVariantNumeric: "tabular-nums" }}>{a}</div>
          <div style={{ font: `400 28px ${SANS}`, color: C.sec }}>{b}</div></div>)}
    </div>
    <Captions cues={[[8, 186, `Claude matched ${[...same][0] ?? "a script"}, a script that always buys at the cap. Higher completion can come from aggressive execution, not better judgment.`],
      [206, 386, "One added sentence removed the recorded misconception. The preference for aggressive execution remained."],
      [394, 446, "Every run can be inspected, compared and replayed exactly."]]} />
  </Frame>;
};

// ================================================================ 6. close
const Close: React.FC = () => {
  const f = useCurrentFrame();
  return <Frame len={S.close}>
    <div style={{ position: "absolute", left: 0, right: 0, top: 250, textAlign: "center", font: `700 110px ${SANS}`, letterSpacing: 8,
      opacity: appear(f, 120) }}>ALG0</div>
    <Captions center cues={[[8, 104, "Equity execution is one example."],
      [108, 205, "Environments where agents can operate, be evaluated and improved."]]} />
  </Frame>;
};

export const ALG0Video: React.FC = () => {
  let at = 0;
  const seq = (len: number, node: React.ReactNode) => { const from = at; at += len; return <Sequence from={from} durationInFrames={len}>{node}</Sequence>; };
  return <AbsoluteFill style={{ background: C.bg }}>
    {seq(S.premise, <Premise />)}{seq(S.problem, <Problem />)}{seq(S.built, <Built />)}{seq(S.scen, <Scenarios />)}
    {seq(S.replay, <Replay />)}{seq(S.reveal, <Reveal />)}{seq(S.close, <Close />)}
  </AbsoluteFill>;
};
