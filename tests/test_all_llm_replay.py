"""Every recorded LLM run (all providers, prompts, run indices) replays byte-identically offline, with the cache
rebuilt only from its committed .meta.jsonl. A run whose original ended in a provider error replays that recorded
failure (same exception type), so the trajectory, including SUPERVISOR_DISABLED, is identical."""
import json
from pathlib import Path

import pytest

from lab import orders
from lab.harness import LLMPolicy, seed_cache_from_meta
from lab.toolbox import run_order
from lab.trajectory import read_trajectory
from .conftest import needs_tapes

pytestmark = needs_tapes

TRAJ = Path(__file__).parent.parent / "trajectories"
RUNS = sorted(p for p in TRAJ.glob("O*__llm*__run*.jsonl") if not p.name.endswith(".meta.jsonl"))
DESK = {o["order_id"]: o for o in orders.load_desk()["orders"]}


class NoNetwork:
    def __getattr__(self, name):
        raise AssertionError("network used during replay")


@pytest.mark.parametrize("path", RUNS, ids=[p.stem for p in RUNS])
def test_llm_run_replays_byte_identically(tmp_path, path):
    header, _ = read_trajectory(path)
    meta_path = Path(str(path).replace(".jsonl", ".meta.jsonl"))
    errors = [json.loads(l)["supervisor_error"] for l in meta_path.read_text().splitlines() if "supervisor_error" in l]
    err_type = errors[0].split(":")[0] if errors else None
    seed_cache_from_meta([meta_path], tmp_path / "cache")
    pc = header["policy_config"]
    cfg = orders.build_config(DESK[header["order_id"]])
    pol = LLMPolicy(provider=pc.get("provider", "anthropic"), prompt_version=pc["prompt_version"], model=pc["model"],
                    settings=pc["settings"], policy_id=header["policy_id"], cache_dir=tmp_path / "cache", replay=True,
                    client=NoNetwork(), replay_error=err_type if err_type not in (None, "CacheMiss") else None)
    pol.set_run(cfg["header_extra"]["order_hash"], header["run_idx"])
    out = tmp_path / path.name
    run_order(cfg, pol, str(out))
    assert out.read_bytes().split(b"\n", 1)[1] == path.read_bytes().split(b"\n", 1)[1]
