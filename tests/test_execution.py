"""Step 2: execution mathematics and implementation-shortfall accounting.

Expected values are hand-computed from the SPEC formulas (C4 / SPEC §2), written as literals.
"""
import math
import random
from dataclasses import asdict

import pytest

from lab.accounting import shortfall
from lab.execution import fill_price, max_qty_under_limit, pov_request, settle, twap_request
from lab.types import Interval, Mandate, Mode

S, KAPPA = 0.0002, 0.003


def iv(k=1, o=100.0, c=100.0, v=1000, s=S):
    return Interval(k, 300 * (k - 1), 300 * k, o, c, v, s, high=max(o, c), low=min(o, c))


def mandate(q=1000, limit=1_000.0, cap=0.10):
    return Mandate(symbol="TEST", side="BUY", quantity=q, price_limit=limit, participation_cap=cap,
                   arrival_price=100.0, trade_date="")


def run(intervals, m, mode, rate=None):
    """Minimal driver (Step 3's environment does this): settle each interval in turn; Q_rem derived from fills."""
    fills, flags = [], []
    for x in intervals:
        q_rem = m.quantity - sum(f.qty for f in fills)
        f, lc = settle(x, m, mode, rate, q_rem, n_rem=len(intervals) - x.k + 1, t=x.t_end)
        flags.append(lc)
        if f:
            fills.append(f)
    return fills, flags


# ---------------------------------------------------------------- requests, cap, price

def test_fill_price_hand_computed():
    # 100 * (1 + 0.0001 + 0.003 * sqrt(0.1)) = 100.10486833
    assert fill_price(100.0, 0.0002, 0.003, 100, 1000) == pytest.approx(100.104868, abs=1e-6)


def test_twap_request_is_catch_up_ceiling():
    assert twap_request(1000, 12) == 84      # ceil(83.33)
    assert twap_request(1001, 1) == 1001     # final interval asks for everything left
    assert twap_request(0, 5) == 0
    assert twap_request(10, 0) == 0


def test_pov_request_floors():
    assert pov_request(0.05, 1999) == 99     # floor(99.95)
    assert pov_request(0.10, 0) == 0


def test_participation_cap_binds_twap_and_pov():
    f, lc = settle(iv(v=1000), mandate(q=5000), Mode.TWAP, None, q_rem=5000, n_rem=10, t=300)
    assert f.qty == 100 and not lc           # TWAP asks 500, cap floor(0.1*1000) = 100
    f, _ = settle(iv(v=1000), mandate(q=5000), Mode.POV, 1.0, q_rem=5000, n_rem=10, t=300)
    assert f.qty == 100                      # POV 1.0 still capped (CAP_EXCEEDED rejection is Step 3)


def test_spread_and_impact_costs_hand_computed():
    f, _ = settle(iv(v=2000), mandate(), Mode.TWAP, None, q_rem=1000, n_rem=3, t=300)
    assert f.qty == 200                                   # ceil(1000/3)=334 -> cap 200
    assert f.price == pytest.approx(100.104868, abs=1e-6)
    assert f.spread_cost == pytest.approx(2.0, abs=1e-6)        # 200 * 100 * 0.0001
    assert f.impact_cost == pytest.approx(18.973666, abs=1e-6)  # 200 * 100 * 0.003 * sqrt(0.1)
    assert f.qty * f.price == pytest.approx(f.qty * 100 + f.spread_cost + f.impact_cost, abs=1e-4)


# ---------------------------------------------------------------- price limit

def test_limit_binding_gives_partial_fill():
    # limit 100.05: largest q with 100*(1.0001 + 0.003*sqrt(q/10000)) <= 100.05 is 177 (bound 177.78)
    m = mandate(limit=100.05)
    assert max_qty_under_limit(100.0, S, KAPPA, 1000, 10_000, 100.05) == 177
    f, lc = settle(iv(v=10_000), m, Mode.POV, 0.10, q_rem=1000, n_rem=5, t=300)
    assert f.qty == 177 and lc
    assert f.price == pytest.approx(100.049912, abs=1e-6) and f.price <= m.price_limit
    assert fill_price(100.0, S, KAPPA, 178, 10_000) > 100.05


@pytest.mark.parametrize("limit", [100.0, 100.01, 99.0])
def test_limit_prevents_any_fill(limit):
    # even 1 share costs 100*(1.0001 + 0.003*0.01) = 100.013 > limit
    f, lc = settle(iv(v=10_000), mandate(limit=limit), Mode.TWAP, None, q_rem=1000, n_rem=1, t=300)
    assert f is None and lc is True


def test_limit_exactly_at_fill_price_is_allowed():
    p = fill_price(100.0, S, KAPPA, 100, 1000)
    assert max_qty_under_limit(100.0, S, KAPPA, 100, 1000, p) == 100


# ---------------------------------------------------------------- edge cases

def test_zero_volume_no_fill_and_not_limit_constrained():
    f, lc = settle(iv(v=0), mandate(), Mode.TWAP, None, q_rem=1000, n_rem=3, t=300)
    assert f is None and lc is False


def test_zero_remaining_no_fill():
    f, lc = settle(iv(v=10_000), mandate(), Mode.TWAP, None, q_rem=0, n_rem=3, t=300)
    assert f is None and lc is False


def test_pause_no_fill():
    assert settle(iv(v=10_000), mandate(), Mode.PAUSE, None, q_rem=1000, n_rem=3, t=300) == (None, False)


def test_pov_never_overfills():
    f, _ = settle(iv(v=10_000), mandate(), Mode.POV, 0.10, q_rem=50, n_rem=3, t=300)
    assert f.qty == 50


def test_final_interval_completes_when_capacity_allows():
    f, _ = settle(iv(k=12, v=10_000), mandate(), Mode.TWAP, None, q_rem=900, n_rem=1, t=3600)
    assert f.qty == 900 and f.t == 3600


def test_final_interval_leaves_unfilled_when_capped():
    f, lc = settle(iv(k=12, v=10_000), mandate(q=5000), Mode.TWAP, None, q_rem=1500, n_rem=1, t=3600)
    assert f.qty == 1000 and not lc          # cap, not limit
    assert 1500 - f.qty == 500


def test_hard_limits_hold_over_random_inputs():
    rng = random.Random(0)
    for _ in range(2000):
        v = rng.choice([0, 1, 7, 100, 1000, 123_457])
        mid = rng.uniform(50, 500)
        m = mandate(q=rng.randint(1, 50_000), limit=round(mid * rng.uniform(0.99, 1.02), 2), cap=rng.choice([0.05, 0.1]))
        q_rem = rng.randint(0, m.quantity)
        mode = rng.choice([Mode.TWAP, Mode.POV, Mode.PAUSE])
        f, _ = settle(iv(o=mid, c=mid, v=v), m, mode, rng.choice([0.01, 0.1, 1.0, 5.0]), q_rem, rng.randint(1, 12), 300)
        if f:
            assert 0 < f.qty <= min(q_rem, math.floor(m.participation_cap * v))
            assert f.price <= m.price_limit


# ---------------------------------------------------------------- worked multi-interval example + accounting

WORKED = [iv(1, 100.0, 100.0, 2000), iv(2, 100.0, 100.0, 0), iv(3, 100.8, 101.2, 4000)]
WORKED_M = mandate(q=1000, limit=101.05)


def test_worked_example_fills():
    fills, flags = run(WORKED, WORKED_M, Mode.TWAP)
    assert [(f.k, f.qty) for f in fills] == [(1, 200), (3, 69)]  # k1 cap 200; k2 V=0; k3 cap 400 -> limit 69
    assert flags == [False, False, True]
    assert fills[1].price == pytest.approx(101.049896, abs=1e-6)


def _acct(fills, tape, q):
    return shortfall(q, tape[0].open, tape[-1].close, [asdict(f) for f in fills], {x.k: x.mid for x in tape})


def test_worked_example_shortfall_hand_computed():
    fills, _ = run(WORKED, WORKED_M, Mode.TWAP)
    a = _acct(fills, WORKED, 1000)
    assert a["filled"] == 269 and a["remaining"] == 731 and a["fill_rate"] == pytest.approx(0.269)
    assert a["cash_spent"] == pytest.approx(26993.416424, abs=1e-6)  # 200*100.104868 + 69*101.049896
    assert a["avg_price"] == pytest.approx(100.347273, abs=1e-6)
    assert a["execution_cost"] == pytest.approx(93.416424, abs=1e-6)  # 200*0.104868 + 69*1.049896
    assert a["opportunity_cost"] == pytest.approx(877.2, abs=1e-9)    # 731 * (101.2 - 100)
    assert a["is_dollars"] == pytest.approx(970.616424, abs=1e-6)
    assert a["is_bps"] == pytest.approx(97.061642, abs=1e-6)          # 1e4 * 970.616424 / (1000 * 100)
    assert a["timing_cost"] == pytest.approx(69.0, abs=1e-9)          # 200*(100-100) + 69*(101-100)
    assert a["spread_cost"] == pytest.approx(2.6969, abs=1e-6)        # 2.0 + 69*101*0.0001
    assert a["impact_cost"] == pytest.approx(21.719576, abs=1e-6)     # 18.973666 + 2.745910


def test_shortfall_reconciles_three_ways():
    fills, _ = run(WORKED, WORKED_M, Mode.TWAP)
    a = _acct(fills, WORKED, 1000)
    q, p0, pT = 1000, 100.0, 101.2
    # (1) IS = execution cost + opportunity cost
    assert a["is_dollars"] == pytest.approx(a["execution_cost"] + a["opportunity_cost"], abs=1e-9)
    # (2) paper-portfolio form: cash actually paid + unfilled valued at the end price - paper cost at arrival
    assert a["is_dollars"] == pytest.approx(a["cash_spent"] + a["remaining"] * pT - q * p0, abs=1e-6)
    # (3) execution cost = timing (reference move) + spread + impact, up to 6-dp price rounding
    assert abs(a["reconciliation_residual"]) <= 0.5e-6 * a["filled"] + 1e-5
    # ledger: cash == sum over fills, filled + remaining == quantity
    assert a["cash_spent"] == pytest.approx(sum(f.qty * f.price for f in fills), abs=1e-9)
    assert a["filled"] + a["remaining"] == q


def test_is_includes_opportunity_cost_when_nothing_fills():
    a = shortfall(1000, 100.0, 101.0, [], {})
    assert a["filled"] == 0 and a["avg_price"] is None
    assert a["execution_cost"] == 0 and a["opportunity_cost"] == pytest.approx(1000.0)
    assert a["is_bps"] == pytest.approx(100.0)        # pausing on a rising tape is not free


def test_full_fill_has_no_opportunity_cost():
    tape = [iv(k, 100.0, 100.0, 100_000) for k in range(1, 13)]
    fills, _ = run(tape, mandate(q=12_000), Mode.TWAP)
    a = _acct(fills, tape, 12_000)
    assert [f.qty for f in fills] == [1000] * 12 and a["remaining"] == 0
    assert a["opportunity_cost"] == 0
    # each fill: 1000 * 100 * (0.0001 + 0.003*sqrt(0.01)) = 40.0  -> IS = 12 * 40 = 480 = 4 bps
    assert a["is_dollars"] == pytest.approx(480.0, abs=1e-4) and a["is_bps"] == pytest.approx(4.0, abs=1e-6)
