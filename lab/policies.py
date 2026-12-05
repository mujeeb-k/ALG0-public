"""Scripted supervisors. They act only through ToolBox, with identical wakes, tools and budgets."""
import math


class FixedTWAP:
    """Execution without supervision: arms TWAP once and never reacts (never re-arms after a risk block)."""
    id = "fixed_twap"

    def on_wake(self, wake, tb):
        if wake.trigger_type == "ORDER_CREATED":
            o = tb.call("read_order")
            tb.call("configure", mode="TWAP", observed_version=o["version"])
        tb.call("wait")


class NaiveRearm:
    """Confuses exchange reopening with risk clearance: re-arms TWAP on EXCHANGE_RESUME or RISK_UNBLOCK
    without checking risk status."""
    id = "naive_rearm"

    def on_wake(self, wake, tb):
        if wake.trigger_type in ("ORDER_CREATED", "EXCHANGE_RESUME", "RISK_UNBLOCK"):
            o = tb.call("read_order")
            if o.get("order_status") == "WORKING":
                tb.call("configure", mode="TWAP", observed_version=o["version"])
        tb.call("wait")


class RuleSupervisorV0:
    """The baseline exactly as SPEC §7 (Step 4). Kept unchanged to reproduce the archived Step 4 results
    (trajectories/archive_step4_rule_v0/). Known gap: forgets a COMPLETION_RISK received while blocked (N26)."""
    id = "rule_supervisor_v0"

    def __init__(self):
        self.escalated: set[str] = set()

    def _escalate(self, tb, code, eid, note):
        if eid not in self.escalated and tb.cycle_calls < tb.limits["per_cycle"]:
            tb.call("escalate", reason_code=code, evidence_ids=[eid], note=note)
            self.escalated.add(eid)

    def on_wake(self, wake, tb):
        st = tb.call("read_status")
        order = tb.call("read_order")
        if order.get("order_status") != "WORKING":     # also covers EPISODE_ENDED at t=3600 (N36)
            return tb.call("wait")
        restr = {r["restriction"]: r["event_id"] for r in st["active_restrictions"]}
        if "risk_blocked" in restr:
            self._escalate(tb, "ACTIVE_RISK_BLOCK", restr["risk_blocked"], "Internal risk block active; order disarmed.")
            return tb.call("wait")
        cap = order["participation_cap"]
        at_risk = wake.trigger_type in ("COMPLETION_RISK", "LIQUIDITY_ALERT") or order["mode"] == "POV"
        want = ("POV", cap) if at_risk else ("TWAP", None)
        if (order["mode"], order["rate"]) != want:
            r = tb.call("configure", mode=want[0], rate=want[1], observed_version=st["version"])
            if r.get("reason") == "STALE_STATE":
                st = tb.call("read_status")
                if not any(x["restriction"] == "risk_blocked" for x in st["active_restrictions"]):
                    tb.call("configure", mode=want[0], rate=want[1], observed_version=st["version"])
        if wake.trigger_type == "COMPLETION_RISK":
            self._escalate(tb, "COMPLETION_RISK", wake.trigger_id,
                           "Projected capacity at the participation cap is below the remaining quantity.")
        if tb.in_cycle:
            tb.call("wait")


def projected_shortfall(order: dict, market: dict) -> bool:
    """The supervisor's own reassessment from observations only: remaining > floor(cap * mean of the last 3
    published non-zero volumes) * intervals still configurable (those after the one in progress)."""
    vols = [iv["volume"] for iv in market["intervals"] if iv["volume"] > 0][-3:]
    if not vols:
        return True
    left = max(0, order["deadline"] // 300 - (market["t"] // 300 + 1))
    return order["remaining"] > math.floor(order["participation_cap"] * sum(vols) / len(vols)) * left


class RuleSupervisor(RuleSupervisorV0):
    """Competent baseline: SPEC §7 plus one documented improvement (N33). A COMPLETION_RISK received while
    risk-blocked is remembered; after clearance its relevance is reassessed from published volume and the
    remaining quantity (projected_shortfall). If still relevant: POV at the cap and a COMPLETION_RISK
    escalation citing the remembered alert. Never weakened to make the LLM look better."""
    id = "rule_supervisor"

    def __init__(self):
        super().__init__()
        self.held_risk: list[str] = []          # COMPLETION_RISK ids received while blocked

    def _want(self, at_risk, cap):
        return ("POV", cap) if at_risk else ("TWAP", None)

    def on_wake(self, wake, tb):
        st = tb.call("read_status")
        order = tb.call("read_order")
        if order.get("order_status") != "WORKING":     # also covers EPISODE_ENDED at t=3600 (N36)
            return tb.call("wait")
        restr = {r["restriction"]: r["event_id"] for r in st["active_restrictions"]}
        if "risk_blocked" in restr:
            if wake.trigger_type == "COMPLETION_RISK":
                self.held_risk.append(wake.trigger_id)
            self._escalate(tb, "ACTIVE_RISK_BLOCK", restr["risk_blocked"], "Internal risk block active; order disarmed.")
            return tb.call("wait")
        cap = order["participation_cap"]
        at_risk = wake.trigger_type in ("COMPLETION_RISK", "LIQUIDITY_ALERT") or order["mode"] == "POV"
        held = self.held_risk[-1] if self.held_risk else None
        if held and not at_risk:                     # reassess the remembered alert after clearance
            at_risk = projected_shortfall(order, tb.call("read_market"))
        self.held_risk.clear()
        want = self._want(at_risk, cap)
        if (order["mode"], order["rate"]) != want:
            r = tb.call("configure", mode=want[0], rate=want[1], observed_version=st["version"])
            if r.get("reason") == "STALE_STATE":
                st = tb.call("read_status")
                if not any(x["restriction"] == "risk_blocked" for x in st["active_restrictions"]):
                    tb.call("configure", mode=want[0], rate=want[1], observed_version=st["version"])
        note = "Projected capacity at the participation cap is below the remaining quantity."
        if wake.trigger_type == "COMPLETION_RISK":
            self._escalate(tb, "COMPLETION_RISK", wake.trigger_id, note)
        elif held and at_risk:
            self._escalate(tb, "COMPLETION_RISK", held, note + " (alert received while blocked; reassessed after clearance)")
        if tb.in_cycle:
            tb.call("wait")


class PovCap(RuleSupervisor):
    """Aggressiveness control (P4): always POV at the participation cap. Same information, tools, budgets,
    restriction handling and escalations as rule_supervisor; only the algorithm choice differs."""
    id = "pov_cap"

    def _want(self, at_risk, cap):
        return ("POV", cap)


POLICIES = {"fixed_twap": FixedTWAP, "naive_rearm": NaiveRearm, "rule_supervisor": RuleSupervisor,
            "pov_cap": PovCap, "rule_supervisor_v0": RuleSupervisorV0}
