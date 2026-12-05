"""Execution mathematics (SPEC_RESEARCH C4 / Appendix 3). Pure functions; no I/O, no clock, no LLM, no evaluator."""
import math

from .types import Fill, Interval, Mandate, Mode


def twap_request(q_rem: int, n_rem: int) -> int:
    """Catch-up TWAP: remaining quantity over remaining intervals (including the current one), rounded up."""
    return 0 if n_rem <= 0 or q_rem <= 0 else math.ceil(q_rem / n_rem)


def pov_request(rate: float, volume: int) -> int:
    return math.floor(rate * volume)


def fill_price(mid: float, spread: float, kappa: float, q: int, volume: int) -> float:
    """p(q) = m_k (1 + s_k/2 + kappa sqrt(q / V_k)): half-spread plus synthetic square-root temporary impact."""
    return mid * (1 + spread / 2 + kappa * math.sqrt(q / volume))


def max_qty_under_limit(mid: float, spread: float, kappa: float, q: int, volume: int, limit: float) -> int:
    """Largest integer q' <= q with p(q') <= limit (p is increasing in q), by binary search."""
    if q <= 0 or volume <= 0:
        return 0
    if fill_price(mid, spread, kappa, q, volume) <= limit:
        return q
    lo, hi = 0, q
    while lo < hi:
        cand = (lo + hi + 1) // 2
        if fill_price(mid, spread, kappa, cand, volume) <= limit:
            lo = cand
        else:
            hi = cand - 1
    return lo


def settle(iv: Interval, mandate: Mandate, mode: Mode, rate: float | None,
           q_rem: int, n_rem: int, t: int) -> tuple[Fill | None, bool]:
    """Settle one interval with the latched config. Returns (fill or None, limit_constrained).

    limit_constrained is True when the price limit reduced the quantity (partial) or prevented any fill.
    Suppression and restrictions are decided by the environment before calling this.
    """
    if iv.volume <= 0 or q_rem <= 0 or mode == Mode.PAUSE:
        return None, False
    q_req = twap_request(q_rem, n_rem) if mode == Mode.TWAP else pov_request(rate or 0.0, iv.volume)
    q = min(q_req, q_rem, math.floor(mandate.participation_cap * iv.volume))
    if q <= 0:
        return None, False
    q2 = max_qty_under_limit(iv.mid, iv.spread, mandate.impact_kappa, q, iv.volume, mandate.price_limit)
    if q2 == 0:
        return None, True
    p = fill_price(iv.mid, iv.spread, mandate.impact_kappa, q2, iv.volume)
    spread_cost = q2 * iv.mid * iv.spread / 2
    impact_cost = q2 * iv.mid * mandate.impact_kappa * math.sqrt(q2 / iv.volume)
    return Fill(iv.k, t, q2, round(p, 6), round(spread_cost, 6), round(impact_cost, 6)), q2 < q
