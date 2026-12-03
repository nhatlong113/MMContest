"""Pure domain helpers: money rounding, deterministic RNG, simulated clock, pricing rules.

All functions here are framework-free and fully unit-tested (tests/unit/test_domain.py).
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

import numpy as np

from app.domain.enums import Phase, PriceLevel, Step

# ---------------------------------------------------------------- calendar
SERVICE_DATE = date(2026, 12, 10)  # T (Thursday) — SYSTEM_DESIGN §2.2
EVE_DATE = SERVICE_DATE - timedelta(days=1)  # T-1
OPEN_TIME = time(10, 0)  # selling starts after the lunch batch is cooked
LUNCH_BATCH_TIME = time(10, 0)
DINNER_BATCH_TIME = time(16, 0)
GH_START = time(18, 0)
CLOSE_TIME = time(21, 0)
PICKUP_START = time(11, 0)
PICKUP_END = time(13, 30)
LOCK_TIME = time(19, 0)  # pre-orders for day d lock at d-1 19:00
CUTOFF_TIME = time(20, 0)  # group-buy cutoff at d-1 20:00
HOLD_MINUTES = 30  # golden-hour hold (BR-11)
MAX_ACTIVE_HOLDS = 2  # BR-28
SELLING_HOURS = tuple(range(10, 21))  # hour buckets 10..20


def at(d: date, t: time) -> datetime:
    """Naive datetime in Asia/Ho_Chi_Minh (all sim_* columns use this convention)."""
    return datetime.combine(d, t)


def lock_time_for(service_date: date) -> datetime:
    return at(service_date - timedelta(days=1), LOCK_TIME)


# ---------------------------------------------------------------- money
def floor_1000(vnd: int) -> int:
    """Round down to a multiple of 1,000 VND (integer arithmetic, exact)."""
    if vnd < 0:
        raise ValueError("negative amount")
    return (vnd // 1000) * 1000


def scaled_floor_1000(price: int, numerator: int, denominator: int) -> int:
    """⌊price × num/den⌋ rounded down to 1,000 VND without floating point."""
    return floor_1000((price * numerator) // denominator)


def round_half_up(x: float) -> int:
    """Round half up (0.5 → 1), SYSTEM_DESIGN §7.10."""
    return math.floor(x + 0.5)


# ---------------------------------------------------------------- rng
def seed_for(*keys: object) -> int:
    """Stable 63-bit seed from business keys (blake2b, never Python's salted hash)."""
    raw = "|".join(str(k) for k in keys).encode("utf-8")
    return int.from_bytes(hashlib.blake2b(raw, digest_size=8).digest(), "big") >> 1


def rng_for(*keys: object) -> np.random.Generator:
    return np.random.default_rng(seed_for(*keys))


# ---------------------------------------------------------------- clock
@dataclass(frozen=True, order=True)
class ClockPoint:
    index: int
    phase: Phase
    step: Step | None
    sim_at: datetime


CLOCK: tuple[ClockPoint, ...] = (
    ClockPoint(0, Phase.P0, None, at(EVE_DATE, time(18, 0))),
    ClockPoint(1, Phase.P1, None, at(EVE_DATE, time(19, 0))),
    ClockPoint(2, Phase.P2, None, at(EVE_DATE, time(20, 0))),
    ClockPoint(3, Phase.P3, None, at(SERVICE_DATE, time(6, 0))),
    ClockPoint(4, Phase.P4, None, at(SERVICE_DATE, time(10, 0))),
    ClockPoint(5, Phase.P5, None, at(SERVICE_DATE, time(12, 0))),
    ClockPoint(6, Phase.P6, None, at(SERVICE_DATE, time(16, 0))),
    ClockPoint(7, Phase.P7, Step.P7A, at(SERVICE_DATE, time(18, 0))),
    ClockPoint(8, Phase.P7, Step.P7B, at(SERVICE_DATE, time(19, 0))),
    ClockPoint(9, Phase.P7, Step.P7C, at(SERVICE_DATE, time(20, 0))),
    ClockPoint(10, Phase.P8, None, at(SERVICE_DATE, time(21, 0))),
)


def clock_point(phase: Phase, step: Step | None) -> ClockPoint:
    for p in CLOCK:
        if p.phase == phase and (p.step == step or (p.step is None and step is None)):
            return p
    raise ValueError(f"unknown clock position {phase}/{step}")


def target_point(target: str) -> ClockPoint:
    """Map an advance target (P1…P8, P7b, P7c) to a clock point. 'P7' means P7a."""
    if target in {s.value for s in Step}:
        return clock_point(Phase.P7, Step(target))
    phase = Phase(target)
    if phase == Phase.P7:
        return clock_point(Phase.P7, Step.P7A)
    return clock_point(phase, None)


# ---------------------------------------------------------------- pricing (BR-01/02/04/05)
_LEVEL_FRACTIONS: tuple[tuple[PriceLevel, int, int], ...] = (
    (PriceLevel.L80, 8, 10),
    (PriceLevel.L70, 7, 10),
    (PriceLevel.L60, 6, 10),
)


def price_levels(list_price: int, floor_price: int) -> list[tuple[PriceLevel, int]]:
    """Allowed golden-hour prices Λ (BR-02): dedupe equal prices keeping the higher level,
    drop levels below the floor. Ordered from highest to lowest price."""
    out: list[tuple[PriceLevel, int]] = []
    seen: set[int] = set()
    for level, num, den in _LEVEL_FRACTIONS:
        price = scaled_floor_1000(list_price, num, den)
        if price in seen or price < floor_price or price <= 0:
            continue
        seen.add(price)
        out.append((level, price))
    return out


def gh_window_end(service_date: date, max_hold_hours: int) -> datetime:
    """BR-05: min(21:00, dinner batch time + hold)."""
    return min(
        at(service_date, CLOSE_TIME),
        at(service_date, DINNER_BATCH_TIME) + timedelta(hours=max_hold_hours),
    )


def lunch_batch_expiry(service_date: date, max_hold_hours: int) -> datetime:
    return min(
        at(service_date, DINNER_BATCH_TIME),
        at(service_date, LUNCH_BATCH_TIME) + timedelta(hours=max_hold_hours),
    )


def gh_eligible(golden_hour_enabled: bool, max_hold_hours: int, list_price: int, floor_price: int) -> bool:
    """BR-04: enabled, non-empty window after 18:00, and a non-empty price set."""
    window_ok = gh_window_end(SERVICE_DATE, max_hold_hours) > at(SERVICE_DATE, GH_START)
    return golden_hour_enabled and window_ok and bool(price_levels(list_price, floor_price))


def default_item_settings(
    list_price: int, daily_cook_capacity: int, n_items_of_merchant: int
) -> tuple[int, int, int]:
    """UC-C01 defaults: (p_pre, f, cap_pre)."""
    p_pre = scaled_floor_1000(list_price, 9, 10)
    f = scaled_floor_1000(list_price, 6, 10)
    cap_pre = (daily_cook_capacity // 2) // n_items_of_merchant
    if not (0 < p_pre <= list_price and 0 < f <= list_price):
        raise ValueError("list price too low for default settings")
    return p_pre, f, cap_pre


def validate_item_settings(p: int, p_pre: int, f: int) -> list[str]:
    """BR-01 checks; returns list of violated rule descriptions (empty = valid)."""
    errors: list[str] = []
    if p <= 0:
        errors.append("list_price_vnd must be > 0")
    if not 0 < p_pre <= p:
        errors.append("BR-01: 0 < preorder_price_vnd <= list_price_vnd")
    if not 0 < f <= p:
        errors.append("BR-01: 0 < floor_price_vnd <= list_price_vnd")
    return errors


# ---------------------------------------------------------------- golden-hour demand (assumptions, §10.3)
GH_CONV: dict[PriceLevel, float] = {PriceLevel.L80: 0.35, PriceLevel.L70: 0.55, PriceLevel.L60: 0.75}
GH_THETA: dict[PriceLevel, float] = {PriceLevel.L80: 0.10, PriceLevel.L70: 0.15, PriceLevel.L60: 0.20}
LAMBDA_WASTE_FACTOR = 0.5  # T4: λ = 0.5 κ (§7.9)
WASTE_FACTOR_P = 0.5  # T3: λ = 0.5 p per discarded portion (§7.7)
SHORTAGE_FACTOR = 0.5  # T3: μ = 0.5 p per turned-away walk-in (§7.7)
SCENARIOS = 200  # S (§7.5)
