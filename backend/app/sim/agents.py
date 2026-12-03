"""Simulated buyers placing same-day pre-orders (UC-S07, §10.4).

Per item, the day's same-day orders ~ Poisson(λ_sd,i) (same rate as the history channel, so D2 is
unbiased), split between the windows 20:00–06:00 (10/14) and 06:00–10:00 (4/14) with a binomial
draw. Orders go through the normal UC-B03 service; a rejection (BR-07 / BR-09) drops the order.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.db import models as m
from app.domain.core import rng_for
from app.domain.enums import PreorderSource
from app.services import preorder_service
from app.services.errors import DomainError
from app.services.refdata import RefData

NIGHT_SHARE = 10 / 14


def same_day_counts(seed: int, ref: RefData, item_id: str, service_date: str) -> tuple[int, int]:
    """(orders placed 20:00–06:00, orders placed 06:00–10:00) for one item."""
    g = rng_for(seed, "same_day_orders", item_id, service_date)
    total = int(g.poisson(ref.same_day_rate.get(item_id, 0.0)))
    night = int(g.binomial(total, NIGHT_SHARE))
    return night, total - night


def place_same_day(
    db: Session, sess: m.DemoSession, ref: RefData, *, window: int, now: datetime
) -> tuple[int, int]:
    """window 0 = 20:00–06:00 (entering P3), 1 = 06:00–10:00 (entering P4). Returns (placed, rejected)."""
    placed = rejected = 0
    d = sess.service_date
    for iid in sorted(ref.items):
        counts = same_day_counts(sess.seed, ref, iid, d.isoformat())
        offset = 0 if window == 0 else counts[0]
        for n in range(offset + 1, offset + counts[window] + 1):
            buyer = f"sd_{iid}_{n}"
            try:
                preorder_service.create_preorder(
                    db,
                    sess,
                    ref,
                    buyer_id=buyer,
                    item_id=iid,
                    service_date=d,
                    expected_unit_price_vnd=None,
                    source=PreorderSource.SAME_DAY,
                    idempotency_key=f"agent:{buyer}",
                    now=now,
                    check_br09=True,
                )
                placed += 1
            except DomainError:
                rejected += 1
    return placed, rejected
