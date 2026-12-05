"""Sequential desk runner: orders play back to back; each is its own episode with a fresh supervisor."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import orders as orders_mod
from .toolbox import run_order


def trajectory_path(out_dir: Path, order_id: str, policy_id: str, run_idx: int) -> Path:
    return Path(out_dir) / f"{order_id}__{policy_id}__run{run_idx}.jsonl"


def run_desk(policy_factory, out_dir: Path, run_idx: int = 0, desk: dict | None = None,
             code_version: str = "dev") -> list[dict]:
    """Play every order in desk order. The next order is created only after the previous one has ended
    (run_order returns only once its episode reached ORDER_COMPLETED or DEADLINE)."""
    desk = desk or orders_mod.load_desk()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = []
    for seq, o in enumerate(desk["orders"], start=1):
        policy = policy_factory()                       # fresh supervisor (fresh conversation for an LLM)
        config = orders_mod.build_config(o)
        if hasattr(policy, "set_run"):                  # LLM: cache key includes order hash and run index
            policy.set_run(config["header_extra"]["order_hash"], run_idx)
        path = trajectory_path(out_dir, o["order_id"], policy.id, run_idx)
        err = run_order(config, policy, str(path), run_idx, code_version)
        body = path.read_bytes().split(b"\n", 1)[1]
        manifest.append({"desk_seq": seq, "order_id": o["order_id"], "policy_id": policy.id, "run_idx": run_idx,
                         "trajectory": path.name, "body_sha256": hashlib.sha256(body).hexdigest(),
                         "supervisor_error": None if err is None else type(err).__name__})
    pol = manifest[0]["policy_id"] if manifest else "none"
    (out_dir / f"desk__{pol}__run{run_idx}.json").write_text(json.dumps(manifest, indent=1) + "\n")
    return manifest
