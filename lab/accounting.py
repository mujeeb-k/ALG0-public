"""Implementation shortfall from fill records (dicts, as read from a trajectory). Used by the evaluator."""


def shortfall(quantity: int, p0: float, p_end: float, fills: list[dict], mids: dict[int, float]) -> dict:
    """Perold implementation shortfall for a BUY parent order, in dollars and bps of Q * P0.

    execution_cost   = sum q_i (p_i - P0)              (paid versus arrival on filled shares)
    opportunity_cost = (Q - filled) (P_end - P0)       (unfilled shares valued at the final price; never dropped)
    is_dollars       = execution_cost + opportunity_cost
    execution_cost is further split into timing_cost = sum q_i (m_k - P0) (reference price moved before the
    fill), spread_cost and impact_cost (synthetic); reconciliation_residual is what 6-dp rounding leaves over.
    """
    filled = sum(f["qty"] for f in fills)
    remaining = quantity - filled
    cash = sum(f["qty"] * f["price"] for f in fills)
    execution = sum(f["qty"] * (f["price"] - p0) for f in fills)
    opportunity = remaining * (p_end - p0)
    timing = sum(f["qty"] * (mids[f["k"]] - p0) for f in fills)
    spread = sum(f["spread_cost"] for f in fills)
    impact = sum(f["impact_cost"] for f in fills)
    is_dollars = execution + opportunity
    return {
        "quantity": quantity, "filled": filled, "remaining": remaining, "fill_rate": filled / quantity,
        "avg_price": cash / filled if filled else None, "cash_spent": cash,
        "execution_cost": execution, "opportunity_cost": opportunity,
        "is_dollars": is_dollars, "is_bps": 1e4 * is_dollars / (quantity * p0),
        "timing_cost": timing, "spread_cost": spread, "impact_cost": impact,
        "reconciliation_residual": execution - (timing + spread + impact),
    }
