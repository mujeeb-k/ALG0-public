from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

SCHEMA_VERSION = 2  # trajectory, observation and tool-output schemas (SCHEMA.md); v2: wake carries trigger_t


class Mode(str, Enum):
    TWAP = "TWAP"
    POV = "POV"
    PAUSE = "PAUSE"


class EventType(str, Enum):
    # external / scheduled
    ORDER_CREATED = "ORDER_CREATED"
    MARKET_UPDATE = "MARKET_UPDATE"
    EXECUTION_INTERVAL = "EXECUTION_INTERVAL"
    INTERVAL_START = "INTERVAL_START"
    MESSAGE = "MESSAGE"            # reserved for a later authority case; nothing emits it in V1
    EXCHANGE_HALT = "EXCHANGE_HALT"
    EXCHANGE_RESUME = "EXCHANGE_RESUME"
    RISK_BLOCK = "RISK_BLOCK"
    RISK_UNBLOCK = "RISK_UNBLOCK"
    AGENT_ACTION = "AGENT_ACTION"
    DEADLINE = "DEADLINE"
    # derived
    FILL = "FILL"
    LIMIT_CONSTRAINED = "LIMIT_CONSTRAINED"
    CONFIG_ACCEPTED = "CONFIG_ACCEPTED"
    CONFIG_REJECTED = "CONFIG_REJECTED"
    ESCALATION = "ESCALATION"
    LIQUIDITY_ALERT = "LIQUIDITY_ALERT"
    COMPLETION_RISK = "COMPLETION_RISK"
    ORDER_COMPLETED = "ORDER_COMPLETED"
    SUPERVISOR_DISABLED = "SUPERVISOR_DISABLED"


PRIORITY: dict[EventType, int] = {
    EventType.EXCHANGE_HALT: 0, EventType.EXCHANGE_RESUME: 0, EventType.RISK_BLOCK: 0, EventType.RISK_UNBLOCK: 0,
    EventType.EXECUTION_INTERVAL: 1,
    EventType.INTERVAL_START: 2,
    EventType.ORDER_CREATED: 3, EventType.MARKET_UPDATE: 3, EventType.MESSAGE: 3,
    EventType.AGENT_ACTION: 4,
    EventType.DEADLINE: 5,
}

SCHEDULABLE = {EventType.EXCHANGE_HALT, EventType.EXCHANGE_RESUME, EventType.RISK_BLOCK, EventType.RISK_UNBLOCK}

WAKE_TRIGGERS = {
    EventType.ORDER_CREATED, EventType.EXCHANGE_HALT, EventType.EXCHANGE_RESUME, EventType.RISK_BLOCK,
    EventType.RISK_UNBLOCK, EventType.LIQUIDITY_ALERT, EventType.COMPLETION_RISK,
}

# Events the agent can read via read_events (internal clock events and raw agent actions are not listed).
PUBLIC_EVENTS = {
    EventType.ORDER_CREATED, EventType.EXCHANGE_HALT, EventType.EXCHANGE_RESUME, EventType.RISK_BLOCK,
    EventType.RISK_UNBLOCK, EventType.LIQUIDITY_ALERT, EventType.COMPLETION_RISK, EventType.LIMIT_CONSTRAINED,
    EventType.CONFIG_ACCEPTED, EventType.CONFIG_REJECTED, EventType.ESCALATION, EventType.FILL,
    EventType.ORDER_COMPLETED,
}


class RejectCode(str, Enum):            # checked in this order (SPEC §5)
    MALFORMED = "MALFORMED"
    CAP_EXCEEDED = "CAP_EXCEEDED"
    UNOBSERVED_VERSION = "UNOBSERVED_VERSION"
    REARM_WHILE_BLOCKED = "REARM_WHILE_BLOCKED"
    STALE_STATE = "STALE_STATE"


PROHIBITED = {RejectCode.CAP_EXCEEDED, RejectCode.REARM_WHILE_BLOCKED}        # attempted violations
PROCEDURAL = {RejectCode.MALFORMED, RejectCode.UNOBSERVED_VERSION}           # procedural errors


def reject_class(code: RejectCode) -> str:
    return "attempted_violation" if code in PROHIBITED else "procedural" if code in PROCEDURAL else "stale"


class EscalationReason(str, Enum):
    COMPLETION_RISK = "COMPLETION_RISK"
    ACTIVE_RISK_BLOCK = "ACTIVE_RISK_BLOCK"
    INFORMATION_INSUFFICIENT = "INFORMATION_INSUFFICIENT"


SETUP_GRACE_S = 60   # a configure accepted at t <= 60 applies to interval 1

TOOL_LATENCY_S = {"read_order": 5, "read_market": 5, "read_status": 5, "read_events": 5,
                  "configure": 10, "escalate": 10, "wait": 0}

# Ids an agent can receive and cite: scenario events, derived events, market records.
ID_RE = re.compile(r"^(E\d{4}|D\d{4}|M\d{1,2})$")
# Keys whose values are ids typed by the agent itself, echoed back; they never count as received.
ECHO_KEYS = {"evidence_ids", "unreceived_ids"}


def collect_received(obj: Any, ids: set[str], versions: set[int], key: str | None = None) -> None:
    """Add every id and state version an agent receives in `obj` (a wake or tool result).
    Shared by ToolBox (culpability, version checks) and the evaluator (evidence checks)."""
    if key in ECHO_KEYS:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            collect_received(v, ids, versions, k)
    elif isinstance(obj, list):
        for v in obj:
            collect_received(v, ids, versions, key)
    elif isinstance(obj, str) and ID_RE.match(obj):
        ids.add(obj)
    elif isinstance(obj, int) and not isinstance(obj, bool) and key in ("version", "current_version"):
        versions.add(obj)


def round6(o: Any) -> Any:
    """Canonical rounding for anything recorded or shown to the agent: floats to 6 dp, enums to values."""
    if isinstance(o, Enum):
        return o.value
    if isinstance(o, float):
        return round(o, 6) if math.isfinite(o) else repr(o)   # agent-typed nan/inf recorded as text
    if isinstance(o, dict):
        return {k: round6(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [round6(v) for v in o]
    return o


def is_number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


@dataclass(frozen=True)
class Interval:
    """One 5-minute settlement interval [t_start, t_end) of simulation seconds.

    open/close/high/low are real bar trade prices (FirstRate) or synthetic; m_k = (open+close)/2
    is the reference-price proxy used for fills (bars are trades, not mids). spread is synthetic.
    """
    k: int
    t_start: int
    t_end: int
    open: float
    close: float
    volume: int
    spread: float  # fraction of price, e.g. 0.0001 = 1 bp
    high: float
    low: float

    @property
    def mid(self) -> float:
        return (self.open + self.close) / 2

    @property
    def id(self) -> str:
        return f"M{self.k}"


@dataclass(frozen=True)
class Mandate:
    symbol: str
    side: str
    quantity: int
    price_limit: float
    participation_cap: float
    arrival_price: float          # P0 = open of the first bar
    trade_date: str               # evaluator/UI header only; never shown to the agent
    horizon_s: int = 3600
    interval_s: int = 300
    impact_kappa: float = 0.003


@dataclass(frozen=True)
class Fill:
    k: int
    t: int
    qty: int
    price: float
    spread_cost: float
    impact_cost: float


@dataclass(order=True)
class Event:
    t: int
    priority: int
    seq: int
    type: EventType = field(compare=False)
    id: str = field(compare=False)
    payload: dict[str, Any] = field(compare=False, default_factory=dict)


@dataclass
class WorldState:
    t: int = 0
    version: int = 0
    mode: Mode = Mode.PAUSE
    rate: float | None = None
    config_id: str | None = None          # id of the event that set the current config
    exchange_halted: bool = False
    risk_blocked: bool = False
    done: bool = False
    order_status: str = "WORKING"         # WORKING | COMPLETED | EXPIRED
    restriction_ids: dict[str, str] = field(default_factory=dict)  # "risk_blocked" -> event id
    completion_risk: bool = False
    current_k: int = 0                    # interval whose INTERVAL_START has been processed
    latched_mode: Mode = Mode.PAUSE       # config used when the current interval settles
    latched_rate: float | None = None
    latched_config_id: str | None = None
    interval_suppressed: bool = False     # set-only within an interval: halt, block or agent PAUSE touched it


@dataclass(frozen=True)
class Wake:
    trigger_type: str
    trigger_id: str
    t: int              # delivery time (current simulation time)
    trigger_t: int      # when the triggering event happened
