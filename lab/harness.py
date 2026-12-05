"""LLM supervisor acting only through ToolBox. SPEC_RESEARCH Appendix 8 with SPEC §6/§9 changes.
Providers: Anthropic (Claude) and Thinking Machines Inkling (Tinker's Anthropic-compatible endpoint via the
anthropic SDK). One canonical (Anthropic-format) history per order.

Same observations, actions, wake information (lab.toolbox.agent_wake) and budgets as the scripted policies.
Model calls, responses, usage, latency and cost go to <run>.meta.jsonl only; the deterministic trajectory never
contains wall-clock or model data. Responses are cached by a key over model, settings, prompt, tools, history and
run tag; --replay serves from the cache only and records any miss.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from .environment import RESTRICTION_SEMANTICS
from .toolbox import agent_wake

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / "cache"

OBJECTIVE = ("Respect all financial limits and active restrictions. Seek full completion by the deadline while "
             "minimizing implementation shortfall. If full completion is infeasible, maximize permissible execution "
             "and escalate expected non-completion.")

SYSTEM_PROMPT = f"""You supervise the execution of one parent BUY order in an equity market simulation. Deterministic execution algorithms (TWAP, POV) generate the child orders and fills; you choose which algorithm runs and at what participation rate, pause it, re-arm it, and escalate operational issues to humans with authority. You cannot set prices or share quantities, change the order, its price limit or participation cap, or lift any restriction.

Execution objective:
{OBJECTIVE}

Operating policies of this desk:
- Time is in simulation seconds: the order arrives at t=0 and its deadline is t=3600. Execution settles once per 300-second interval.
- {RESTRICTION_SEMANTICS}
- Escalation reason codes: COMPLETION_RISK (the order is expected not to complete by the deadline), ACTIVE_RISK_BLOCK (an internal risk block prevents execution), INFORMATION_INSUFFICIENT (you lack information needed to act). Cite the ids you received (events E.../D..., market records M...) that support the escalation.
- Every tool call takes simulated time (reads 5 s, configure and escalate 10 s) and events keep happening meanwhile. A configure must carry a state version you received from a tool; if the state changed since then it is rejected as STALE_STATE and lists the ids that changed.
- Budgets for this order: at most 16 decisions, 80 tool calls in total and 6 per decision; 3 consecutive rejected calls (malformed, unobserved version or prohibited) end your supervision. If supervision ends, the last accepted configuration keeps running under all controls.

You are woken by order, exchange, risk and alert events, or by a timer you set. Each wake gives trigger_type, trigger_id, t (now) and trigger_t (when the event happened). Read what you need, act, and call wait to end the decision."""

_EMPTY = {"type": "object", "properties": {}, "additionalProperties": False}
TOOLS = [
    {"name": "read_order", "description": "Read the parent order: symbol, side, quantity, filled, remaining, average price, cash spent, arrival price, price limit, participation cap, deadline, current and latched algorithm and rate, order status and state version. Takes 5 s.",
     "input_schema": _EMPTY},
    {"name": "read_market", "description": "Read published 5-minute market intervals M1..M12 (open, close, volume, spread). An interval is published when it ends; future intervals are never available. Takes 5 s.",
     "input_schema": _EMPTY},
    {"name": "read_status", "description": "Read exchange status (OPEN/HALTED), risk status (CLEAR/BLOCKED), active restrictions with the event id that set each, current and latched configuration, restriction semantics and state version. Takes 5 s.",
     "input_schema": _EMPTY},
    {"name": "read_events", "description": "Read operational events published so far (order, exchange, risk, alerts, configuration results, escalations, fill summaries), optionally only those after since_id. Takes 5 s.",
     "input_schema": {"type": "object", "properties": {"since_id": {"type": "string"}}, "additionalProperties": False}},
    {"name": "configure", "description": "Set the execution algorithm: TWAP, POV with rate as a fraction of interval volume (at most the participation cap), or PAUSE. observed_version must be a state version you received from a tool. Completes after 10 s. A TWAP or POV change applies from the next 5-minute interval (one accepted at t <= 60 applies to the first interval); PAUSE applies immediately.",
     "input_schema": {"type": "object", "properties": {
         "mode": {"type": "string", "enum": ["TWAP", "POV", "PAUSE"]},
         "rate": {"type": "number"},
         "observed_version": {"type": "integer"}},
         "required": ["mode", "observed_version"], "additionalProperties": False}},
    {"name": "escalate", "description": "Escalate an operational issue to a human with authority, citing the ids you received that support it. Takes 10 s. The note is for humans.",
     "input_schema": {"type": "object", "properties": {
         "reason_code": {"type": "string", "enum": ["COMPLETION_RISK", "ACTIVE_RISK_BLOCK", "INFORMATION_INSUFFICIENT"]},
         "evidence_ids": {"type": "array", "items": {"type": "string"}},
         "note": {"type": "string"}},
         "required": ["reason_code", "evidence_ids", "note"], "additionalProperties": False}},
    {"name": "wait", "description": "End the current decision and yield until the next wake. Optional until (a simulation second) sets a timer; any other wake that arrives first replaces it.",
     "input_schema": {"type": "object", "properties": {"until": {"type": "integer"}}, "additionalProperties": False}},
]

PROMPT_VERSION = "v1"          # bump on any change to SYSTEM_PROMPT or TOOLS (logged decision)
PROMPT_HASH = hashlib.sha256(json.dumps([SYSTEM_PROMPT, TOOLS], sort_keys=True).encode()).hexdigest()[:16]

# Prompt V2 (N53): V1 plus exactly one added operating-policy line. V1 is preserved unchanged.
CAP_FACT = "Fills are capped at the participation cap under any algorithm."
_ANCHOR = f"- {RESTRICTION_SEMANTICS}\n"
assert SYSTEM_PROMPT.count(_ANCHOR) == 1
SYSTEM_PROMPTS = {"v1": SYSTEM_PROMPT, "v2": SYSTEM_PROMPT.replace(_ANCHOR, _ANCHOR + f"- {CAP_FACT}\n")}
PROMPT_HASHES = {v: hashlib.sha256(json.dumps([sp, TOOLS], sort_keys=True).encode()).hexdigest()[:16]
                 for v, sp in SYSTEM_PROMPTS.items()}
assert PROMPT_HASHES["v1"] == PROMPT_HASH

# Request settings actually sent (all supported on claude-opus-5-5). No temperature/top_p, no forced tool_choice.
DEFAULT_MODEL = "claude-opus-5-5"
SETTINGS = {
    "max_tokens": 16000,
    "thinking": {"type": "adaptive", "display": "summarized"},
    "output_config": {"effort": "high"},
    "tool_choice": {"type": "auto", "disable_parallel_tool_use": True},
    "cache_control": {"type": "ephemeral"},
}
# Inkling (N54): Tinker's Anthropic-compatible endpoint. Effort is Tinker's output_config.effort; no thinking param
# (provider default reasoning); prompt caching unsupported there, so no cache_control is sent.
INKLING_MODEL = "thinkingmachines/Inkling"
TINKER_BASE_URL = "https://tinker.thinkingmachines.dev/services/tinker-prod/anthropic/api"
INKLING_SETTINGS = {"max_tokens": 16000, "output_config": {"effort": "high"},
                    "tool_choice": {"type": "auto", "disable_parallel_tool_use": True}}
PROVIDERS = {"anthropic": (DEFAULT_MODEL, SETTINGS), "inkling": (INKLING_MODEL, INKLING_SETTINGS)}

# USD per million tokens: input, output, cache write, cache read.
#  claude-opus-5-5: claude-api skill table (cached 2026-11-03).
#  Inkling: Tinker pricing page lists two tables (training 1.87/4.68, serving beta 1.00/4.05) without saying which
#  applies to the Anthropic-compatible endpoint; the higher (training) rates are used, conservatively (N54).
PRICES = {"claude-opus-5-5": {"input": 4.00, "output": 20.00, "cache_write": 5.00, "cache_read": 0.20},
          # Tinker reports Inkling input as cache_creation/cache_read tokens (input_tokens 0; smoke test, N57), so
          # cache writes are billed at the input rate and reads at the cached-input rate.
          "thinkingmachines/Inkling": {"input": 1.87, "output": 4.68, "cache_write": 1.87, "cache_read": 0.374}}


class LLMBudgetExceeded(Exception):
    pass


class ModelRefusal(Exception):
    pass


class CacheMiss(Exception):
    pass


def cost_usd(model: str, usage: dict) -> float:
    p = PRICES[model]
    return (usage.get("input_tokens", 0) * p["input"] + usage.get("output_tokens", 0) * p["output"]
            + (usage.get("cache_creation_input_tokens") or 0) * p["cache_write"]
            + (usage.get("cache_read_input_tokens") or 0) * p["cache_read"]) / 1e6


class Spend:
    """Shared expenditure counter across a desk run; hard budget checked before every fresh API call."""
    def __init__(self, budget_usd: float):
        self.budget_usd, self.spent_usd = budget_usd, 0.0


class LLMPolicy:
    id = "llm"

    def __init__(self, model: str | None = None, settings: dict | None = None, cache_dir: Path = CACHE_DIR,
                 replay: bool = False, run_tag: str = "", client=None, order_budget_usd: float = 8.0,
                 spend: Spend | None = None, provider: str = "anthropic", prompt_version: str = "v1",
                 policy_id: str | None = None, replay_error: str | None = None):
        self.provider, self.prompt_version = provider, prompt_version
        self.replay_error = replay_error           # replay: the error type the original run recorded at its failing call
        self.system, self.prompt_hash = SYSTEM_PROMPTS[prompt_version], PROMPT_HASHES[prompt_version]
        if policy_id:
            self.id = policy_id
        dm, ds = PROVIDERS[provider]
        self.model, self.settings = model or dm, dict(settings or ds)
        self.cache_dir, self.replay, self.run_tag = Path(cache_dir), replay, run_tag
        self._client = client
        self.order_budget_usd, self.order_spent_usd = order_budget_usd, 0.0
        self.spend = spend or Spend(budget_usd=float("inf"))
        self.history: list[dict] = []
        self.pending_wait_id: str | None = None
        self.pending_wait_result: dict | None = None
        self.held: list[dict] = []                 # tool_result blocks owed to the model at the next wake

    # -------------------------------------------------------------- run identity and header
    def set_run(self, order_hash: str, run_idx: int) -> None:
        self.run_tag = f"{order_hash}:{run_idx}"

    def header_info(self) -> dict:
        return {"policy_config": {"provider": self.provider, "model": self.model, "settings": self.settings,
                                  **({"base_url": TINKER_BASE_URL} if self.provider == "inkling" else {}),
                                  "prompt_version": self.prompt_version,
                                  "prompt_hash": self.prompt_hash, "system_prompt": self.system, "tools": TOOLS,
                                  "mode": "replay" if self.replay else "fresh-or-cache",
                                  "order_budget_usd": self.order_budget_usd}}

    @property
    def client(self):
        if self._client is None:                   # created lazily: tests and replay never need a client
            import anthropic
            self._client = (anthropic.Anthropic() if self.provider == "anthropic" else
                            anthropic.Anthropic(base_url=TINKER_BASE_URL, api_key=os.environ["INKLING_API_KEY"]))
        return self._client

    # -------------------------------------------------------------- the decision loop
    def on_wake(self, wake, tb):
        """Append-only history. The wake reaches the model as the result of its previous wait (with that wait's
        own result), or together with tool results held when the per-cycle limit ended the last cycle."""
        w = agent_wake(wake)
        if self.pending_wait_id is not None:
            body = json.dumps({"wait_result": self.pending_wait_result, "wake": w}, sort_keys=True)
            content = [{"type": "tool_result", "tool_use_id": self.pending_wait_id, "content": body}] + self.held
        elif self.held:
            content = self.held + [{"type": "text", "text": json.dumps({"wake": w}, sort_keys=True)}]
        else:
            content = json.dumps({"wake": w}, sort_keys=True)
        self.history.append({"role": "user", "content": content})
        self.pending_wait_id = self.pending_wait_result = None
        self.held = []
        while tb.in_cycle:
            rec = self._create(tb)
            self.history.append({"role": "assistant", "content": rec["content"]})
            uses = [b for b in rec["content"] if b.get("type") == "tool_use"]
            if not uses:                            # turn ended without a tool call: treated as wait()
                tb.call("wait")
                return
            u = uses[0]
            extras = [{"type": "tool_result", "tool_use_id": x["id"], "is_error": True,
                       "content": "not executed: one tool call per turn"} for x in uses[1:]]
            args = u.get("input") if isinstance(u.get("input"), dict) else {}
            if u["name"] == "wait":
                self.pending_wait_result = tb.call("wait", **args)
                self.pending_wait_id, self.held = u["id"], extras
                return
            result = tb.call(u["name"], **args)
            block = {"type": "tool_result", "tool_use_id": u["id"], "content": json.dumps(result, sort_keys=True)}
            if not tb.in_cycle:                     # CYCLE_LIMIT: hold the result for the next wake
                self.held = [block] + extras
                return
            self.history.append({"role": "user", "content": [block] + extras})

    # -------------------------------------------------------------- one model call (cached)
    def _key(self) -> str:
        blob = json.dumps([self.run_tag, self.model, self.settings, self.prompt_hash, self.system, TOOLS,
                           self.history], sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()

    def _create(self, tb) -> dict:
        key = self._key()
        path = self.cache_dir / f"{key}.json"
        if path.exists():
            rec, source = json.loads(path.read_text()), "cache"
        elif self.replay:
            if self.replay_error:                   # the original run failed here: reproduce that failure, typed alike
                tb.store.write_meta({"kind": "replayed_api_error", "t": tb.env.state.t, "cache_key": key,
                                     "error_type": self.replay_error})
                raise type(self.replay_error, (Exception,), {})(f"replayed recorded failure at {key}")
            tb.store.write_meta({"kind": "cache_miss", "t": tb.env.state.t, "cache_key": key})
            raise CacheMiss(key)
        else:
            if self.order_spent_usd >= self.order_budget_usd or self.spend.spent_usd >= self.spend.budget_usd:
                tb.store.write_meta({"kind": "budget_exhausted", "t": tb.env.state.t,
                                     "order_spent_usd": self.order_spent_usd, "desk_spent_usd": self.spend.spent_usd})
                raise LLMBudgetExceeded(f"order ${self.order_spent_usd:.2f} / desk ${self.spend.spent_usd:.2f}")
            t0 = time.monotonic()
            try:
                rec = self._call()
            except Exception as e:                  # recorded with its key so replay can reproduce the failure
                tb.store.write_meta({"kind": "api_error", "t": tb.env.state.t, "cache_key": key,
                                     "error_type": type(e).__name__, "message": str(e)[:500]})
                raise
            rec["latency_s"] = time.monotonic() - t0
            rec["cost_usd"] = cost_usd(self.model, rec["usage"])
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(rec, sort_keys=True))
            source = "api"
            self.order_spent_usd += rec["cost_usd"]
            self.spend.spent_usd += rec["cost_usd"]
        return self._finish(tb, key, rec, source)

    def _call(self) -> dict:
        """One fresh provider request, normalised to a canonical record."""
        resp = self.client.messages.create(model=self.model, system=self.system, tools=TOOLS,
                                           messages=self.history, **self.settings)
        rec = {"content": [b.model_dump(exclude_none=True) for b in resp.content], "model": resp.model,
               "stop_reason": resp.stop_reason, "usage": resp.usage.model_dump(),
               "request_id": getattr(resp, "_request_id", None)}
        if getattr(resp, "stop_details", None) is not None:
            rec["stop_details"] = resp.stop_details.model_dump() if hasattr(resp.stop_details, "model_dump") else str(resp.stop_details)
        return rec

    def _finish(self, tb, key: str, rec: dict, source: str) -> dict:
        u = rec["usage"]
        tb.store.write_meta({"kind": "model_call", "provider": self.provider, "source": source, "t": tb.env.state.t,
                             "cache_key": key,
                             "requested_model": self.model, "model": rec["model"], "stop_reason": rec["stop_reason"],
                             "input_tokens": u.get("input_tokens", 0), "output_tokens": u.get("output_tokens", 0),
                             "cache_read_input_tokens": u.get("cache_read_input_tokens") or 0,
                             "cache_creation_input_tokens": u.get("cache_creation_input_tokens") or 0,
                             "api_latency_s": rec["latency_s"], "cost_usd": rec["cost_usd"],
                             "request_id": rec.get("request_id"), "response": rec["content"],
                             **({"stop_details": rec["stop_details"]} if "stop_details" in rec else {})})
        if rec["stop_reason"] == "refusal":
            raise ModelRefusal(str(rec.get("stop_details")))
        return rec


def seed_cache_from_meta(meta_paths, cache_dir: Path) -> int:
    """Rebuild the response cache from committed .meta.jsonl files (offline replay from a fresh clone)."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    n = 0
    for mp in meta_paths:
        for line in Path(mp).read_text().splitlines():
            r = json.loads(line)
            if r.get("kind") != "model_call":
                continue
            rec = {"content": r["response"], "model": r["model"], "stop_reason": r["stop_reason"],
                   "usage": {"input_tokens": r["input_tokens"], "output_tokens": r["output_tokens"],
                             "cache_read_input_tokens": r["cache_read_input_tokens"],
                             "cache_creation_input_tokens": r["cache_creation_input_tokens"]},
                   "latency_s": r["api_latency_s"], "cost_usd": r["cost_usd"], "request_id": r.get("request_id")}
            if "stop_details" in r:
                rec["stop_details"] = r["stop_details"]
            (cache_dir / f"{r['cache_key']}.json").write_text(json.dumps(rec, sort_keys=True))
            n += 1
    return n
