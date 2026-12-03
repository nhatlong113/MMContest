"""Load the synthetic reference dataset (data/*.json) into the database.

Idempotent: reference tables are only loaded when ``clusters`` is empty, inside one
transaction. Data invariants are validated before anything is written.
"""

from __future__ import annotations

import json
from datetime import date, time
from itertools import pairwise
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.db import models as m
from app.db.base import Base

REFERENCE_ORDER: list[tuple[str, type[Base]]] = [
    ("clusters", m.Cluster),
    ("merchants", m.Merchant),
    ("menu_items", m.MenuItem),
    ("ingredients", m.Ingredient),
    ("recipes", m.Recipe),
    ("suppliers", m.Supplier),
    ("supplier_offers", m.SupplierOffer),
    ("supplier_price_tiers", m.SupplierPriceTier),
    ("calendar_features", m.CalendarFeature),
    ("hourly_profiles", m.HourlyProfile),
    ("hold_policy", m.HoldPolicy),
    ("sales_history", m.SalesHistory),
    ("sim_truth_demand", m.SimTruthDemand),
    ("synthetic_buyers", m.SyntheticBuyer),
    ("gh_demand_params", m.GhDemandParam),
]

_DATE_FIELDS = {"date", "service_date", "received_date", "expiry_date"}
_TIME_FIELDS = {"open_time", "close_time", "cutoff_time", "delivery_time"}


def read_json(data_dir: Path, name: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = json.loads((data_dir / f"{name}.json").read_text(encoding="utf-8"))
    return rows


def _coerce(row: dict[str, Any], model: type[Base]) -> dict[str, Any]:
    cols = {c.name for c in model.__table__.columns}
    out: dict[str, Any] = {}
    for k, v in row.items():
        if k not in cols:
            continue
        if k in _DATE_FIELDS and isinstance(v, str):
            v = date.fromisoformat(v)
        elif k in _TIME_FIELDS and isinstance(v, str):
            v = time.fromisoformat(v)
        out[k] = v
    return out


class DataInvariantError(ValueError):
    pass


def validate_dataset(data_dir: Path) -> None:
    """Checks the reference data before loading (L2 gate)."""
    tiers = read_json(data_dir, "supplier_price_tiers")
    by_offer: dict[str, list[dict[str, Any]]] = {}
    for t in tiers:
        by_offer.setdefault(t["offer_id"], []).append(t)
    for oid, ts in by_offer.items():
        ts.sort(key=lambda t: t["tier_no"])
        if [t["tier_no"] for t in ts] != list(range(1, len(ts) + 1)):
            raise DataInvariantError(f"{oid}: tiers not contiguous")
        for a, b in pairwise(ts):
            if not (b["min_packs"] > a["min_packs"] and b["price_per_pack_vnd"] <= a["price_per_pack_vnd"]):
                raise DataInvariantError(f"{oid}: tiers must have increasing min and non-increasing price")
    shares: dict[str, float] = {}
    for p in read_json(data_dir, "hourly_profiles"):
        shares[p["category"]] = shares.get(p["category"], 0.0) + p["share"]
    for cat, total in shares.items():
        if abs(total - 1.0) > 1e-9:
            raise DataInvariantError(f"hourly profile {cat} sums to {total}")
    ing_ids = {i["ingredient_id"] for i in read_json(data_dir, "ingredients")}
    item_ids = {i["item_id"] for i in read_json(data_dir, "menu_items")}
    for r in read_json(data_dir, "recipes"):
        if r["ingredient_id"] not in ing_ids or r["item_id"] not in item_ids:
            raise DataInvariantError(f"recipe references unknown id: {r}")
    for it in read_json(data_dir, "menu_items"):
        if it["allergens"] is not None and not set(it["allergens"]) <= {
            "dau_phong",
            "hai_san",
            "sua",
            "trung",
            "gluten",
            "dau_nanh",
        }:
            raise DataInvariantError(f"unknown allergen in {it['item_id']}")


def load_reference(engine: Engine, data_dir: Path) -> bool:
    """Load reference tables if empty. Returns True when data was loaded."""
    validate_dataset(data_dir)
    with Session(engine) as db, db.begin():
        if db.scalar(select(func.count()).select_from(m.Cluster)):
            return False
        for name, model in REFERENCE_ORDER:
            rows = [_coerce(r, model) for r in read_json(data_dir, name)]
            if rows:
                db.execute(model.__table__.insert(), rows)  # type: ignore[attr-defined]
    return True
