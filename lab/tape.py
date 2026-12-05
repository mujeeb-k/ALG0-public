"""Market tapes: strict FirstRate 5-minute loader, frozen JSON tapes, synthetic fallback."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import random
import re
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from .types import Interval

TAPES_DIR = Path(__file__).resolve().parent.parent / "tapes"
FIRSTRATE_HEADER = ["timestamp", "open", "high", "low", "close", "volume"]
WINDOW = [f"10:{m:02d}" for m in range(0, 60, 5)]  # bar START times, US/Eastern
DEFAULT_SPREAD = 0.0001  # synthetic 1 bp
_INT_RE = re.compile(r"^[0-9]+$")


def round_to_100(x: float) -> int:
    return max(100, int(round(x / 100.0)) * 100)


def synthetic(seed: int, n: int = 12, p0: float = 100.0, sigma_5m: float = 0.0015,
              base_volume: int = 1100, spread: float = DEFAULT_SPREAD) -> list[Interval]:
    """Deterministic fallback tape (symbol SYNTH). Mild U-shaped volume."""
    rng = random.Random(seed)
    shape = [1.25, 1.10, 1.00, 0.95, 0.90, 0.85, 0.85, 0.90, 0.95, 1.00, 1.05, 1.10]
    out, mid = [], p0
    for k in range(1, n + 1):
        close = mid * math.exp(rng.gauss(0.0, sigma_5m))
        vol = int(base_volume * shape[k - 1] * rng.uniform(0.8, 1.2))
        o, c = round(mid, 6), round(close, 6)
        out.append(Interval(k, 300 * (k - 1), 300 * k, o, c, vol, spread, high=max(o, c), low=min(o, c)))
        mid = close
    return out


def _price(s: str, where: str) -> float:
    try:
        x = float(s)
    except ValueError:
        raise ValueError(f"{where}: price {s!r} is not a number") from None
    if not math.isfinite(x) or x <= 0:
        raise ValueError(f"{where}: price {s!r} is not finite and positive")
    return x


def read_firstrate(path: str | Path) -> dict[datetime, tuple[float, float, float, float, int]]:
    """Parse and validate a whole FirstRate 5-minute CSV. Fails loudly on any bad row.

    Checks: exact header; 6 fields per row; 'YYYY-MM-DD HH:MM:SS' timestamps on the 5-minute grid;
    no duplicate timestamps anywhere in the file; finite prices > 0; low <= min(open, close),
    high >= max(open, close); integer volume > 0.
    """
    bars: dict[datetime, tuple[float, float, float, float, int]] = {}
    with open(path, newline="") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        if header != FIRSTRATE_HEADER:
            raise ValueError(f"{path}: unexpected header {header!r}, expected {FIRSTRATE_HEADER}")
        for line_no, row in enumerate(reader, start=2):
            where = f"{path}:{line_no}"
            if len(row) != 6:
                raise ValueError(f"{where}: expected 6 fields, got {len(row)}")
            try:
                ts = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
            except ValueError:
                raise ValueError(f"{where}: bad timestamp {row[0]!r}") from None
            if ts.minute % 5 or ts.second:
                raise ValueError(f"{where}: timestamp {row[0]} is not on the 5-minute grid")
            if ts in bars:
                raise ValueError(f"{where}: duplicate timestamp {row[0]}")
            o, h, l, c = (_price(s, where) for s in row[1:5])
            if not _INT_RE.match(row[5]) or int(row[5]) <= 0:
                raise ValueError(f"{where}: volume {row[5]!r} is not a positive integer")
            v = int(row[5])
            if not (l <= min(o, c) and h >= max(o, c)):
                raise ValueError(f"{where}: invalid bar {(o, h, l, c, v)}")
            bars[ts] = (o, h, l, c, v)
    return bars


def from_firstrate_5min(path: str | Path, date: str, spread: float = DEFAULT_SPREAD) -> tuple[list[Interval], dict]:
    """Load the 10:00-11:00 ET window (12 bars stamped 10:00..10:55) for one day. Real prices, no rebasing."""
    day = {ts.strftime("%H:%M"): bar for ts, bar in read_firstrate(path).items() if ts.date().isoformat() == date}
    missing = [x for x in WINDOW if x not in day]
    if missing:
        raise ValueError(f"{date}: missing bars {missing}")
    out = []
    for k, hhmm in enumerate(WINDOW, start=1):
        o, h, l, c, v = day[hhmm]
        out.append(Interval(k, 300 * (k - 1), 300 * k, o, c, v, spread, high=h, low=l))
    return out, {"source": "FirstRate Data free sample", "file": Path(path).name, "date": date}


# ---------------------------------------------------------------- frozen tapes

def tape_name(symbol: str, date: str) -> str:
    return f"{symbol}_{date}.json"


def freeze(intervals: list[Interval], meta: dict, tape_dir: Path = TAPES_DIR) -> tuple[str, str]:
    """Write one frozen tape as canonical JSON; return (file name, sha256)."""
    doc = dict(meta, intervals=[asdict(iv) for iv in intervals])
    data = (json.dumps(doc, indent=1, sort_keys=True) + "\n").encode()
    name = tape_name(meta["symbol"], meta["trade_date"])
    (tape_dir / name).write_bytes(data)
    return name, hashlib.sha256(data).hexdigest()


def write_hashes(hashes: dict[str, str], tape_dir: Path = TAPES_DIR) -> None:
    (tape_dir / "HASHES").write_text("".join(f"{h}  {n}\n" for n, h in sorted(hashes.items())))


def verify_hashes(tape_dir: Path = TAPES_DIR) -> list[str]:
    """Check every tape listed in HASHES; raise on a mismatch or a missing file. Returns the names."""
    names = []
    for line in (tape_dir / "HASHES").read_text().splitlines():
        expected, name = line.split()
        actual = hashlib.sha256((tape_dir / name).read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"{name}: sha256 {actual} != {expected}")
        names.append(name)
    return names


def load_tape(name: str, tape_dir: Path = TAPES_DIR) -> tuple[list[Interval], dict]:
    doc = json.loads((tape_dir / name).read_text())
    intervals = [Interval(**d) for d in doc.pop("intervals")]
    return intervals, doc
