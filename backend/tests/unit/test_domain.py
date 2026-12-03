from __future__ import annotations

from datetime import datetime
from itertools import pairwise

import pytest

from app.domain.core import (
    CLOCK,
    SERVICE_DATE,
    default_item_settings,
    floor_1000,
    gh_eligible,
    gh_window_end,
    price_levels,
    rng_for,
    round_half_up,
    seed_for,
    target_point,
    validate_item_settings,
)
from app.domain.enums import Phase, PriceLevel, Step


def test_floor_1000() -> None:
    assert floor_1000(32999) == 32000
    assert floor_1000(0) == 0
    with pytest.raises(ValueError):
        floor_1000(-1)


def test_round_half_up() -> None:
    assert round_half_up(0.5) == 1
    assert round_half_up(1.49) == 1
    assert round_half_up(2.5) == 3


def test_seed_is_stable_and_key_sensitive() -> None:
    assert seed_for("a", 1) == seed_for("a", 1)
    assert seed_for("a", 1) != seed_for("a", 2)
    assert rng_for("x").integers(0, 1000) == rng_for("x").integers(0, 1000)


def test_br02_price_levels_p40k() -> None:
    assert price_levels(40000, 24000) == [
        (PriceLevel.L80, 32000),
        (PriceLevel.L70, 28000),
        (PriceLevel.L60, 24000),
    ]
    assert price_levels(40000, 30000) == [(PriceLevel.L80, 32000)]
    assert price_levels(40000, 33000) == []


def test_br02_dedupe_low_price_keeps_higher_level() -> None:
    # p=5,000 -> 4,000 / 3,000 / 3,000 : keep L70 for 3,000, drop L60
    assert price_levels(5000, 1000) == [(PriceLevel.L80, 4000), (PriceLevel.L70, 3000)]


def test_br05_window_and_br04_eligibility() -> None:
    assert gh_window_end(SERVICE_DATE, 6) == datetime(2026, 12, 10, 21, 0)
    assert gh_window_end(SERVICE_DATE, 3) == datetime(2026, 12, 10, 19, 0)
    assert gh_eligible(True, 6, 40000, 24000)
    assert not gh_eligible(True, 2, 40000, 24000)  # window would end at 18:00
    assert not gh_eligible(True, 6, 40000, 33000)  # empty Λ
    assert not gh_eligible(False, 6, 40000, 24000)


def test_default_settings_and_br01() -> None:
    p_pre, f, cap = default_item_settings(40000, 120, 5)
    assert (p_pre, f, cap) == (36000, 24000, 12)
    assert validate_item_settings(40000, p_pre, f) == []
    assert validate_item_settings(40000, 41000, f)
    assert validate_item_settings(40000, p_pre, 0)


def test_clock_order_and_targets() -> None:
    assert [p.index for p in CLOCK] == list(range(11))
    assert all(a.sim_at < b.sim_at for a, b in pairwise(CLOCK))
    assert target_point("P7").step == Step.P7A
    assert target_point("P7c").sim_at.hour == 20
    assert target_point("P8").phase == Phase.P8
