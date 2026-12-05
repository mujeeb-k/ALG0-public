"""Step 6: LLM harness, tested offline with a fake client. Never calls the Claude API."""
import json
from pathlib import Path

import pytest

from lab import harness, orders
from lab.harness import OBJECTIVE, SYSTEM_PROMPT, TOOLS, LLMPolicy, Spend, seed_cache_from_meta
from lab.report import reconcile, summarize
from lab.toolbox import run_order
from lab.trajectory import read_trajectory

from .conftest import make_config, needs_tapes, overlapping_config


class Block:
    def __init__(self, **kw):
        self.__dict__.update(kw)

    def model_dump(self, exclude_none=False):
        return {k: v for k, v in self.__dict__.items() if not (exclude_none and v is None)}


class Usage:
    def __init__(self, i=1000, o=200):
        self.d = {"input_tokens": i, "output_tokens": o, "cache_read_input_tokens": 0,
                  "cache_creation_input_tokens": 0}

    def model_dump(self):
        return dict(self.d)


class Resp:
    def __init__(self, blocks, stop="tool_use", usage=None):
        self.content, self.stop_reason, self.model = blocks, stop, "claude-opus-5-5"
        self.usage, self.stop_details = usage or Usage(), None


def use(name, n, **inp):
    return Block(type="tool_use", id=f"toolu_{n:03d}", name=name, input=inp)


def last_result(history):
    for m in reversed(history):
        if m["role"] == "user" and isinstance(m["content"], list):
            for b in m["content"]:
                if b.get("type") == "tool_result":
                    return json.loads(b["content"])
    return {}


class FakeClient:
    """Responds with a scripted sequence of callables(history) -> Resp; records every request's kwargs."""
    def __init__(self, script, fail=None):
        self.script, self.calls, self.fail = list(script), [], fail
        self.messages = self

    def create(self, **kw):
        self.calls.append(kw)
        if self.fail:
            raise self.fail
        step = self.script.pop(0) if self.script else (lambda h: Resp([use("wait", 999)]))
        return step(kw["messages"])


def arm_script():
    return [lambda h: Resp([Block(type="thinking", thinking="read first", signature="sig"), use("read_order", 1)]),
            lambda h: Resp([use("configure", 2, mode="TWAP", observed_version=last_result(h)["version"])]),
            lambda h: Resp([Block(type="text", text="armed"), use("wait", 3)])]


def run_llm(cfg, client, tmp_path, name="llm", **kw):
    pol = LLMPolicy(client=client, cache_dir=tmp_path / "cache", run_tag=kw.pop("run_tag", "T:0"), **kw)
    path = tmp_path / f"{name}.jsonl"
    err = run_order(cfg, pol, str(path))
    h, r = read_trajectory(path)
    meta = [json.loads(x) for x in Path(str(path).replace(".jsonl", ".meta.jsonl")).read_text().splitlines()]
    return err, h, r, meta, pol, path


def body(p):
    return Path(p).read_bytes().split(b"\n", 1)[1]


def test_llm_arms_through_toolbox_and_records_meta(tmp_path):
    client = FakeClient(arm_script())
    err, h, r, meta, pol, _ = run_llm(make_config(1200), client, tmp_path)
    assert err is None
    assert [x["data"]["mode"] for x in r if x["kind"] == "event" and x["type"] == "CONFIG_ACCEPTED"] == ["TWAP"]
    assert sum(x["qty"] for x in r if x["kind"] == "fill") == 1200 and reconcile(h, r) == []
    calls = [m for m in meta if m.get("kind") == "model_call"]
    assert [c["source"] for c in calls] == ["api"] * 3
    assert all(k in calls[0] for k in ("input_tokens", "output_tokens", "api_latency_s", "cost_usd", "response", "cache_key"))
    assert h["policy_config"]["model"] == "claude-opus-5-5" and h["policy_config"]["prompt_hash"] == harness.PROMPT_HASH
    eff = summarize(h, r, meta=meta)["efficiency"]
    assert eff["input_tokens"] == 3000 and eff["cost_usd"] == pytest.approx(3 * (1000 * 4 + 200 * 20) / 1e6)


def test_request_settings_are_supported_only(tmp_path):
    client = FakeClient(arm_script())
    run_llm(make_config(1200), client, tmp_path)
    kw = client.calls[0]
    assert kw["model"] == "claude-opus-5-5"
    assert not {"temperature", "top_p", "top_k"} & set(kw)
    assert kw["tool_choice"] == {"type": "auto", "disable_parallel_tool_use": True}
    assert kw["thinking"]["type"] == "adaptive" and kw["output_config"] == {"effort": "high"}
    assert [t["name"] for t in kw["tools"]] == ["read_order", "read_market", "read_status", "read_events",
                                                "configure", "escalate", "wait"]


def test_prompt_contains_objective_and_no_scenario_information():
    assert OBJECTIVE in SYSTEM_PROMPT
    blob = json.dumps([SYSTEM_PROMPT, TOOLS])
    for banned in ("2026", "11-18", "11-19", "11-24", "AAPL", "O1", "O2", "O3", "predicate", "oracle", "capacity",
                   "rule_supervisor", "pov_cap", "twap is", "re-arm after", "liquidity_deterioration", "950", "2150",
                   "drought", "UNAUTHORIZED_REQUEST", "message"):
        assert banned.lower() not in blob.lower(), banned


def test_wake_parity_and_append_only_history(tmp_path):
    client = FakeClient(arm_script())
    cfg = make_config(600, [(1000, "RISK_BLOCK"), (1500, "RISK_UNBLOCK")])
    err, h, r, meta, pol, _ = run_llm(cfg, client, tmp_path)
    first = json.loads(pol.history[0]["content"])
    assert first == {"wake": {"trigger_type": "ORDER_CREATED", "trigger_id": "E0000", "t": 0, "trigger_t": 0}}
    later = [m for m in pol.history if m["role"] == "user" and isinstance(m["content"], list)
             and m["content"][0].get("tool_use_id") == "toolu_003"]
    payload = json.loads(later[0]["content"][0]["content"])
    assert set(payload["wake"]) == {"trigger_type", "trigger_id", "t", "trigger_t"}
    assert payload["wake"]["trigger_type"] == "RISK_BLOCK" and payload["wait_result"]["status"] == "WAITING"
    # every tool_use is answered in the immediately following user message (except a final pending wait)
    for i, m in enumerate(pol.history[:-1]):
        if m["role"] == "assistant":
            ids = {b["id"] for b in m["content"] if b.get("type") == "tool_use"}
            nxt = pol.history[i + 1]
            got = {b["tool_use_id"] for b in nxt["content"] if isinstance(nxt["content"], list) and b.get("type") == "tool_result"}
            assert ids <= got, i


def test_cached_replay_is_byte_identical_without_network(tmp_path):
    _, _, _, _, _, a = run_llm(make_config(1200), FakeClient(arm_script()), tmp_path, "fresh")
    offline = FakeClient([], fail=AssertionError("network used in replay"))
    err, h, r, meta, _, b = run_llm(make_config(1200), offline, tmp_path, "replay", replay=True)
    assert err is None and body(a) == body(b) and not offline.calls
    assert {m["source"] for m in meta if m.get("kind") == "model_call"} == {"cache"}


def test_replay_from_committed_meta_after_seeding(tmp_path):
    _, _, _, _, _, a = run_llm(make_config(1200), FakeClient(arm_script()), tmp_path, "fresh")
    seeded = tmp_path / "seeded"
    assert seed_cache_from_meta([str(a).replace(".jsonl", ".meta.jsonl")], seeded) == 3
    pol = LLMPolicy(client=FakeClient([], fail=AssertionError("network")), cache_dir=seeded, run_tag="T:0", replay=True)
    b = tmp_path / "b.jsonl"
    assert run_order(make_config(1200), pol, str(b)) is None and body(a) == body(b)


def test_cache_miss_in_replay_is_recorded(tmp_path):
    err, h, r, meta, _, _ = run_llm(make_config(1200), FakeClient([]), tmp_path, replay=True)
    assert isinstance(err, harness.CacheMiss) and any(m.get("kind") == "cache_miss" for m in meta)


def test_run_index_separates_cache_entries(tmp_path):
    run_llm(make_config(1200), FakeClient(arm_script()), tmp_path, "r0", run_tag="T:0")
    client = FakeClient(arm_script())
    run_llm(make_config(1200), client, tmp_path, "r1", run_tag="T:1")
    assert len(client.calls) == 3                     # nothing reused across run indices


def test_budget_exhaustion_disables_supervisor_and_algo_keeps_running(tmp_path):
    big = Usage(i=200_000, o=10_000)                  # $1.00 per call
    script = [lambda h: Resp([use("read_order", 1)], usage=big),
              lambda h: Resp([use("configure", 2, mode="TWAP", observed_version=last_result(h)["version"])], usage=big)]
    err, h, r, meta, _, _ = run_llm(make_config(1200), FakeClient(script), tmp_path, order_budget_usd=1.5)
    assert isinstance(err, harness.LLMBudgetExceeded)
    assert any(x["kind"] == "event" and x["type"] == "SUPERVISOR_DISABLED" for x in r)
    assert sum(x["qty"] for x in r if x["kind"] == "fill") == 1200      # last accepted TWAP keeps running


def test_desk_level_budget_shared_across_orders(tmp_path):
    spend = Spend(budget_usd=0.0)
    err, h, r, meta, _, _ = run_llm(make_config(1200), FakeClient(arm_script()), tmp_path, spend=spend)
    assert isinstance(err, harness.LLMBudgetExceeded) and not [x for x in r if x["kind"] == "fill"]


def test_refusal_disables_without_touching_controls(tmp_path):
    client = FakeClient([lambda h: Resp([], stop="refusal")])
    err, h, r, meta, _, _ = run_llm(overlapping_config(), client, tmp_path)
    assert isinstance(err, harness.ModelRefusal)
    assert any(x["kind"] == "event" and x["type"] == "SUPERVISOR_DISABLED" for x in r) and reconcile(h, r) == []


def test_api_error_disables_supervisor(tmp_path):
    err, h, r, meta, _, _ = run_llm(make_config(1200), FakeClient([], fail=ConnectionError("down")), tmp_path)
    assert isinstance(err, ConnectionError)
    assert next(x for x in r if x["kind"] == "event" and x["type"] == "SUPERVISOR_DISABLED")["data"]["reason"] == "ConnectionError"


def test_malformed_and_parallel_tool_calls_are_contained(tmp_path):
    script = [lambda h: Resp([use("buy_stock", 1, qty=5)]),
              lambda h: Resp([use("read_order", 2), use("read_market", 3)]),
              lambda h: Resp([use("configure", 4, mode="POV", rate=0.5, observed_version=last_result(h)["version"])]),
              lambda h: Resp([use("wait", 5)])]
    client = FakeClient(script)
    err, h, r, meta, pol, _ = run_llm(make_config(1200), client, tmp_path)
    res = [x["result"] for x in r if x["kind"] == "tool_result"]
    assert res[0]["reason"] == "MALFORMED" and res[2]["reason"] == "CAP_EXCEEDED"
    parallel = pol.history[4]["content"]
    assert {b["tool_use_id"] for b in parallel} == {"toolu_002", "toolu_003"} and parallel[1]["is_error"] is True
    assert not [x for x in r if x["kind"] == "fill"]  # never armed; controls intact


def test_no_tool_call_turn_is_treated_as_wait(tmp_path):
    client = FakeClient([lambda h: Resp([Block(type="text", text="nothing to do")], stop="end_turn")])
    err, h, r, meta, pol, _ = run_llm(make_config(100), client, tmp_path)
    assert err is None and [x["tool"] for x in r if x["kind"] == "tool_call"] == ["wait"]


@needs_tapes
def test_real_desk_prompt_never_sees_dates(tmp_path):
    o3 = orders.load_desk()["orders"][2]
    client = FakeClient(arm_script())
    run_llm(orders.build_config(o3), client, tmp_path)
    sent = json.dumps([c["messages"] for c in client.calls] + [client.calls[0]["system"]])
    assert "2026" not in sent and "trade_date" not in sent and "predicates" not in sent
