"""Trajectory files: <run>.jsonl (deterministic) and <run>.meta.jsonl (runtime data, never compared)."""
from __future__ import annotations

import json
from dataclasses import asdict

from .types import SCHEMA_VERSION, round6

SIMULATED = ["spread", "impact", "fills", "halts", "risk_blocks"]


def _dumps(obj) -> str:
    return json.dumps(round6(obj), sort_keys=True, separators=(",", ":"), allow_nan=False)


def make_header(config: dict, policy_id: str, run_idx: int, budgets: dict | None = None,
                code_version: str = "dev", extra: dict | None = None) -> dict:
    """Evaluator-only header (line 1). Never shown to the agent."""
    return {
        "schema_version": SCHEMA_VERSION, "kind": "header", "order_id": config["order_id"],
        "policy_id": policy_id, "run_idx": run_idx, "code_version": code_version, "budgets": budgets or {},
        "mandate": dict(config["mandate"], horizon_s=3600, interval_s=300,
                        impact_kappa=config["mandate"].get("impact_kappa", 0.003)),
        "applied_tape": [asdict(iv) for iv in config["tape"]],
        "events": config.get("events", []),
        "data_source": config.get("data_source", "controlled test tape"),
        "simulated": SIMULATED,
        **(extra or {}),
    }


class JsonlStore:
    def __init__(self, path: str, header: dict):
        self.path = path
        self.f = open(path, "w")
        self.meta = open(path.removesuffix(".jsonl") + ".meta.jsonl", "w")
        self.seq = 0
        self.f.write(_dumps(header) + "\n")

    def write(self, record: dict) -> None:
        self.seq += 1
        self.f.write(_dumps({"seq": self.seq, **record}) + "\n")

    def write_meta(self, record: dict) -> None:   # wall-clock and model data: never part of reproducibility
        self.meta.write(json.dumps(round6(record), sort_keys=True) + "\n")

    def close(self) -> None:
        self.f.close()
        self.meta.close()


def read_trajectory(path) -> tuple[dict, list[dict]]:
    with open(path) as f:
        lines = [json.loads(line) for line in f]
    return lines[0], lines[1:]
