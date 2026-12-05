import math
import pytest

from lab import tape
from lab.tape import from_firstrate_5min, round_to_100
from .conftest import needs_tapes

HEADER = "timestamp,open,high,low,close,volume"
DATE = "2026-11-16"


def bar_rows(date=DATE, start="09:30", end="11:30", base=100.0):
    """Valid contiguous 5-min bars from start to end (exclusive) as CSV lines."""
    h, m = map(int, start.split(":"))
    eh, em = map(int, end.split(":"))
    out, i = [], 0
    while (h, m) < (eh, em):
        o = base + i * 0.1
        c = o + 0.05
        out.append(f"{date} {h:02d}:{m:02d}:00,{o:.2f},{c + 0.02:.2f},{o - 0.02:.2f},{c:.2f},{1000 + i}")
        m += 5
        if m == 60:
            h, m = h + 1, 0
        i += 1
    return out


def write(tmp_path, lines, header=HEADER):
    p = tmp_path / "bars.csv"
    p.write_text("\n".join(([header] if header is not None else []) + lines) + "\n")
    return str(p)


def replace(lines, hhmm, new):
    return [new if l.startswith(f"{DATE} {hhmm}") else l for l in lines]


def test_valid_window_loads_real_prices(tmp_path):
    lines = bar_rows() + bar_rows(date="2026-11-17")
    ivs, prov = from_firstrate_5min(write(tmp_path, lines), DATE)
    assert len(ivs) == 12
    assert [iv.k for iv in ivs] == list(range(1, 13))
    assert ivs[0].t_start == 0 and ivs[0].t_end == 300 and ivs[-1].t_end == 3600
    # 10:00 is the 7th bar from 09:30 -> base + 6*0.1, no rebasing
    assert ivs[0].open == pytest.approx(100.6)
    assert ivs[0].close == pytest.approx(100.65)
    assert ivs[0].mid == pytest.approx((100.6 + 100.65) / 2)
    assert ivs[0].volume == 1006 and isinstance(ivs[0].volume, int)
    assert ivs[0].spread == 0.0001
    assert ivs[0].id == "M1"
    assert prov["date"] == DATE


def test_rejects_wrong_or_missing_header(tmp_path):
    with pytest.raises(ValueError, match="header"):
        from_firstrate_5min(write(tmp_path, bar_rows(), header=None), DATE)
    with pytest.raises(ValueError, match="header"):
        from_firstrate_5min(write(tmp_path, bar_rows(), header="time,o,h,l,c,v"), DATE)


def test_rejects_missing_window_bar(tmp_path):
    lines = [l for l in bar_rows() if not l.startswith(f"{DATE} 10:25")]
    with pytest.raises(ValueError, match="missing bars.*10:25"):
        from_firstrate_5min(write(tmp_path, lines), DATE)


def test_rejects_absent_date(tmp_path):
    with pytest.raises(ValueError, match="missing bars"):
        from_firstrate_5min(write(tmp_path, bar_rows()), "2026-11-18")


@pytest.mark.parametrize("hhmm", ["10:20", "04:15"])  # inside and outside the window
def test_rejects_duplicate_timestamp_anywhere(tmp_path, hhmm):
    lines = bar_rows(start="04:00", end="11:30")
    dup = next(l for l in lines if l.startswith(f"{DATE} {hhmm}"))
    with pytest.raises(ValueError, match="duplicate"):
        from_firstrate_5min(write(tmp_path, lines + [dup]), DATE)


@pytest.mark.parametrize("bad", [
    "100.00,100.01,99.98,100.05,1000",   # high < close
    "100.00,100.10,100.02,100.05,1000",  # low > open
    "100.00,99.00,101.00,100.05,1000",   # high < low
])
def test_rejects_inconsistent_ohlc(tmp_path, bad):
    lines = replace(bar_rows(), "10:30", f"{DATE} 10:30:00,{bad}")
    with pytest.raises(ValueError, match="invalid bar"):
        from_firstrate_5min(write(tmp_path, lines), DATE)


@pytest.mark.parametrize("vol", ["0", "-5", "1234.5", "abc", ""])
def test_rejects_bad_volume(tmp_path, vol):
    lines = replace(bar_rows(), "10:30", f"{DATE} 10:30:00,100,100.1,99.9,100.05,{vol}")
    with pytest.raises(ValueError):
        from_firstrate_5min(write(tmp_path, lines), DATE)


@pytest.mark.parametrize("ohlc", [
    "nan,100.1,99.9,100.05", "100,inf,99.9,100.05", "100,100.1,-inf,100.05",
    "0,100.1,0,100.05", "-1,100.1,-2,100.05", "100,100.1,99.9,x",
])
def test_rejects_non_finite_or_non_positive_price(tmp_path, ohlc):
    lines = replace(bar_rows(), "10:30", f"{DATE} 10:30:00,{ohlc},1000")
    with pytest.raises(ValueError):
        from_firstrate_5min(write(tmp_path, lines), DATE)


def test_rejects_wrong_field_count(tmp_path):
    lines = replace(bar_rows(), "10:30", f"{DATE} 10:30:00,100,100.1,99.9,100.05")
    with pytest.raises(ValueError, match="fields"):
        from_firstrate_5min(write(tmp_path, lines), DATE)


@pytest.mark.parametrize("ts", ["2026-11-16 10:31:00", "2026-11-16 10:30:30", "2026-11-16T10:30:00", "16/11/2026 10:30"])
def test_rejects_off_grid_or_malformed_timestamp(tmp_path, ts):
    lines = bar_rows() + [f"{ts},100,100.1,99.9,100.05,1000"]
    with pytest.raises(ValueError):
        from_firstrate_5min(write(tmp_path, lines), DATE)


def test_round_to_100():
    assert round_to_100(149) == 100
    assert round_to_100(150) == 200
    assert round_to_100(12_345) == 12_300
    assert round_to_100(10) == 100


def test_synthetic_is_deterministic():
    a, b = tape.synthetic(7), tape.synthetic(7)
    assert a == b and len(a) == 12
    assert a != tape.synthetic(8)
    assert all(iv.volume > 0 and iv.low <= min(iv.open, iv.close) <= max(iv.open, iv.close) <= iv.high for iv in a)


@needs_tapes
def test_frozen_tapes_match_hashes():
    files = tape.verify_hashes()  # raises on any mismatch or missing file
    assert len(files) >= 3


@needs_tapes
def test_frozen_tape_round_trip():
    for name in tape.verify_hashes():
        ivs, meta = tape.load_tape(name)
        assert meta["symbol"] == "AAPL" and meta["trade_date"] in name
        assert len(ivs) == 12 and [iv.t_start for iv in ivs] == list(range(0, 3600, 300))
        assert all(math.isfinite(iv.mid) and iv.volume > 0 for iv in ivs)
