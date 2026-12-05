# Schemas: schema_version 2

v2 (2026-12-05, Step 4) adds `trigger_t` to the agent-facing wake. Before that, it was in the trajectory record only. Nothing else changed.

Times are integer simulation seconds (0 = 10:00 ET, 3600 = 11:00 ET). Floats are rounded to 6 dp. Enums appear as strings.

## Ids

| prefix | meaning | can the agent receive and cite it? |
|---|---|---|
| `E0000` | ORDER_CREATED | yes |
| `E0001`… | scheduled operational events (halt, resume, block, unblock) | yes |
| `E9999` | DEADLINE | no (the order has ended) |
| `D0001`… | derived events: fills, CONFIG_*, ESCALATION, alerts, LIMIT_CONSTRAINED, ORDER_COMPLETED | yes |
| `M1`…`M12` | published market intervals | yes |
| `S<k>`, `X<k>`, `A<n>` | internal interval start, settlement, agent action | no |
| `T<t>` | timer wake | no |

An id counts as **received** once it appears in a delivered wake or a tool result (`lab.types.collect_received`). Values under `evidence_ids` and `unreceived_ids` don't count, because the agent typed them itself.

## Wake (what a supervisor gets when woken)

`{trigger_type, trigger_id, t, trigger_t}`

This is built in one place, `lab.toolbox.agent_wake`. Scripted policies get the same four fields on the `Wake` object, and the LLM harness must send exactly this dict.

- `trigger_type` is one of: `ORDER_CREATED`, `EXCHANGE_HALT`, `EXCHANGE_RESUME`, `RISK_BLOCK`, `RISK_UNBLOCK`, `LIQUIDITY_ALERT`, `COMPLETION_RISK`, `TIMER`.
- `t` is the delivery time.
- `trigger_t` is when the triggering event happened. It can be earlier than `t` if the event arrived mid-cycle.

## Tool outputs (agent observations)

| tool | latency | returns |
|---|---|---|
| `read_order()` | 5 s | `symbol, side, quantity, filled, remaining, avg_price, cash_spent, arrival_price, price_limit, participation_cap, deadline, mode, rate, latched_mode, latched_rate, order_status, version, t` |
| `read_market()` | 5 s | `intervals: [{id, open, close, volume, spread}]` (only `t_end ≤ t`), `version, t` |
| `read_status()` | 5 s | `exchange (OPEN/HALTED), risk (CLEAR/BLOCKED), active_restrictions: [{restriction, event_id}], mode, rate, latched_mode, latched_rate, restriction_semantics, version, t` |
| `read_events(since_id=None)` | 5 s | `events: [{id, t, type, ...data}]` (public types only), `version, t` |
| `configure(mode, rate=None, observed_version)` | 10 s | `{status: ACCEPTED, current_version, effective_from_interval, t}` or `{status: REJECTED, reason, current_version, t, changed_since_observed?}` |
| `escalate(reason_code, evidence_ids, note="")` | 10 s | `{status: RECORDED, escalation_id, unreceived_ids, t}` or `{status: REJECTED, reason: MALFORMED, t}` |
| `wait(until=None)` | 0 s | `{status: WAITING, t}`. Ends the cycle. A timer is set only if `t < until < 3600`. Any other wake replaces it. |

Other statuses:
- `EPISODE_ENDED`: any call after the order ended.
- `NOT_APPLIED`: the action would have completed after the end.
- `CYCLE_LIMIT`: the 7th call in a cycle. It isn't executed and it ends the cycle.
- `NOT_IN_CYCLE`: a call after the cycle ended.
- `REJECTED/MALFORMED`: an unknown tool or bad arguments.

Observations never include the trade date, a bar's high/low, unpublished intervals, unapplied events, or anything from the header.

## Trajectory `<run>.jsonl`

- **Line 1 is the header.** It is evaluator/UI-only and is never shown to the agent: `{schema_version, kind: "header", order_id, policy_id, run_idx, code_version, budgets, mandate (incl. trade_date), applied_tape (incl. high/low), events, data_source, simulated}`.
- **Every following line** is `{seq, t, kind, ...}`:

| kind | fields |
|---|---|
| `event` | `type, id, data`. Every applied event, including `INTERVAL_START {k, latched_mode, latched_rate, suppressed}`, `EXECUTION_INTERVAL {k, outcome: fill/suppressed/paused/limit/no_fill, qty?}`, `MARKET_UPDATE {k}`, `AGENT_ACTION {action, args}`, `CONFIG_REJECTED {reason, class, mode, rate, changed_since_observed?}` and `DEADLINE {order_status, remaining}` |
| `fill` | `id, k, qty, price, spread_cost, impact_cost, mode, rate, config_id`. `config_id` is the id of the accepted configure that was latched for the interval |
| `wake` | `trigger_type, trigger_id, trigger_t` |
| `tool_call` | `tool, args` |
| `tool_result` | `tool, result` (exactly what the agent received) |

**Serialization:** `json.dumps(sort_keys=True, separators=(",", ":"))`, floats rounded to 6 dp, and no fallback encoder. NaN/inf typed by an agent is recorded as text.

**Reproducibility:** the same config plus the same action log gives byte-identical lines 2 onward. `<run>.meta.jsonl` holds the wall-clock and model data and is never compared.
