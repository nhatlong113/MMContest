"""Hidden truth (the ONLY module that reads the simulator's demand — INV-10).

Day T's walk-in demand is redrawn for every session seed from its generative parameters
(``data/sim_truth_params.json``: NegBin(mean, dispersion) per item, split over the hours with the
category's hourly profile — §10.2, §10.5b). The default seed reproduces the reference table
``sim_truth_demand`` exactly (checked by a test), so robustness over ≥ 30 seeds covers different
demand days, not only different agent behaviour.
"""

from __future__ import annotations

import json
import math
from datetime import date
from functools import lru_cache
from pathlib import Path

import numpy as np

from app.domain.core import SELLING_HOURS, rng_for

TRUTH_FILE = "sim_truth_params.json"


@lru_cache(maxsize=4)
def _params(data_dir: str) -> dict[tuple[str, str], tuple[float, float]]:
    rows = json.loads((Path(data_dir) / TRUTH_FILE).read_text(encoding="utf-8"))
    return {(str(r["item_id"]), str(r["date"])): (float(r["mean"]), float(r["dispersion"])) for r in rows}


def daily_truth(
    data_dir: Path, *, seed: int, item_id: str, d: date, shares: dict[int, float]
) -> dict[int, int]:
    """True walk-in demand per hour at the reference price (same draws as the data generator)."""
    mean, r = _params(str(data_dir))[(item_id, d.isoformat())]
    g = rng_for(seed, "truth", item_id, d.isoformat())
    total = int(g.negative_binomial(r, r / (r + mean)))
    profile = np.array([shares[h] for h in SELLING_HOURS])
    split = g.multinomial(total, profile / sum(shares[h] for h in SELLING_HOURS))  # same sum as the generator
    return {h: int(q) for h, q in zip(SELLING_HOURS, split, strict=True)}


def hourly_walkin_demand(
    data_dir: Path,
    *,
    seed: int,
    item_id: str,
    d: date,
    shares: dict[int, float],
    list_price: int,
    p_ref: int,
) -> dict[int, int]:
    """True walk-in demand per hour, adjusted for in-session price changes (§10.2 φ rule)."""
    base = daily_truth(data_dir, seed=seed, item_id=item_id, d=d, shares=shares)
    if list_price == p_ref:
        return base
    phi = math.pow(list_price / p_ref, -1.2)
    out: dict[int, int] = {}
    for h, q in base.items():
        g = rng_for(seed, "phi", item_id, d.isoformat(), h)
        out[h] = int(g.binomial(q, phi)) if phi <= 1 else q + int(g.poisson(q * (phi - 1)))
    return out


def split_half_hour(q: int) -> tuple[int, int]:
    """Hour 13 is split at 13:30: integer halves, remainder to the first half (§2.2 rule 2)."""
    return q - q // 2, q // 2


def even_split(total: int, n: int) -> list[int]:
    """Integer split into n parts, remainder to the earliest parts."""
    base, rem = divmod(total, n)
    return [base + (1 if i < rem else 0) for i in range(n)]
