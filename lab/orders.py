"""Order configurations: load desk.json, validate, apply overlays to frozen tapes, derive quantity and limit.

Everything order-specific is configuration; the engine has no order-specific code paths.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path

from . import tape as tapes
from .types import SCHEDULABLE, EventType

ROOT = Path(__file__).resolve().parent.parent
DESK_PATH = ROOT / "orders" / "desk.json"
INTERVAL_S = 300
_KEYS = {"order_id", "case", "tape", "target_fraction", "limit_bps", "participation_cap", "impact_kappa",
         "overlays", "events", "predicates"}


def load_desk(path: Path = DESK_PATH) -> dict:
    desk = json.loads(Path(path).read_text())
    ids = [o["order_id"] for o in desk["orders"]]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate order ids")
    for o in desk["orders"]:
        validate_order(o)
    return desk


def validate_order(o: dict) -> None:
    """Fail loudly on a malformed order config. Real configs never put a restriction on a 300 s boundary."""
    if set(o) != _KEYS:
        raise ValueError(f"{o.get('order_id')}: keys {sorted(set(o) ^ _KEYS)} missing or unexpected")
    if not (0 < o["target_fraction"] < 1 and o["limit_bps"] > 0 and 0 < o["participation_cap"] <= 1):
        raise ValueError(f"{o['order_id']}: bad numeric parameters")
    for e in o["events"]:
        if EventType(e["type"]) not in SCHEDULABLE:
            raise ValueError(f"{o['order_id']}: event type {e['type']} cannot be scheduled")
        if e["t"] % INTERVAL_S == 0:
            raise ValueError(f"{o['order_id']}: {e['id']} {e['type']} at t={e['t']} is on an interval boundary; "
                             "schedule restrictions mid-interval (N12)")
    ov = o["overlays"]
    if set(ov) - {"volume_multiplier", "halt_intervals"}:
        raise ValueError(f"{o['order_id']}: unknown overlay {sorted(ov)}")
    ks = list(ov.get("halt_intervals", [])) + list(ov.get("volume_multiplier", {}).get("intervals", []))
    if not all(isinstance(k, int) and 1 <= k <= 12 for k in ks):
        raise ValueError(f"{o['order_id']}: overlay interval out of range")
    if "volume_multiplier" in ov and not 0 <= ov["volume_multiplier"]["factor"] <= 1:
        raise ValueError(f"{o['order_id']}: volume multiplier must be in [0, 1]")


def apply_overlays(base: list, overlays: dict) -> list:
    out = list(base)
    vm = overlays.get("volume_multiplier")
    if vm:
        for k in vm["intervals"]:
            iv = out[k - 1]
            out[k - 1] = replace(iv, volume=int(iv.volume * vm["factor"]))
    for k in overlays.get("halt_intervals", []):
        out[k - 1] = replace(out[k - 1], volume=0)
    return out


def order_hash(o: dict) -> str:
    tape_sha = dict(reversed(line.split()) for line in (tapes.TAPES_DIR / "HASHES").read_text().splitlines())[o["tape"]]
    blob = json.dumps({"order": o, "tape_sha256": tape_sha}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


def build_config(o: dict) -> dict:
    """Environment config for one order. Header-only fields (trade date, predicates, provenance) ride along in
    `header_extra`; the environment never reads them."""
    tapes.verify_hashes()
    base, meta = tapes.load_tape(o["tape"])
    window_volume = sum(iv.volume for iv in base)                     # BEFORE overlays (scenario-author sizing)
    quantity = tapes.round_to_100(o["target_fraction"] * window_volume)
    p0 = base[0].open
    limit = round(p0 * (1 + o["limit_bps"] / 1e4), 2)
    return {
        "order_id": o["order_id"],
        "tape": apply_overlays(base, o["overlays"]),
        "events": o["events"],
        "mandate": dict(symbol=meta["symbol"], side="BUY", quantity=quantity, price_limit=limit,
                        participation_cap=o["participation_cap"], arrival_price=p0, trade_date=meta["trade_date"],
                        impact_kappa=o["impact_kappa"]),
        "data_source": meta["data_source"],
        "header_extra": {"case": o["case"], "order_hash": order_hash(o), "tape_file": o["tape"],
                         "raw_sha256": meta["raw_sha256"], "base_window_volume": window_volume,
                         "target_fraction": o["target_fraction"], "limit_bps": o["limit_bps"],
                         "overlays": o["overlays"], "predicates": o["predicates"],
                         "base_tape_volumes": [iv.volume for iv in base]},
    }
