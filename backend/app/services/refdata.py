"""Immutable in-memory snapshot of the reference data (loaded once per process).

Reference tables are read-only (§8.1), so caching them is safe and avoids repeated queries.
``sim_truth_demand`` is deliberately NOT part of this snapshot (only app.sim reads it).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.types import PriceTier, SupplierOfferIn
from app.db import models as m


@dataclass(frozen=True)
class MerchantRef:
    merchant_id: str
    name: str
    category: str
    daily_cook_capacity: int
    cold_storage_g: int
    ingredient_budget_vnd: int
    walk_distance_m: int
    default_auto_standalone: bool


@dataclass(frozen=True)
class ItemRef:
    item_id: str
    merchant_id: str
    name: str
    description: str
    tags: tuple[str, ...]
    is_spicy: bool | None
    is_vegetarian: bool | None
    allergens: tuple[str, ...] | None
    default_list_price_vnd: int
    category: str
    bom: dict[str, int]


@dataclass(frozen=True)
class IngredientRef:
    ingredient_id: str
    name: str
    aliases: tuple[str, ...]
    base_unit: str
    storage_g_per_unit: int
    needs_cold: bool
    shelf_life_days: int


@dataclass
class RefData:
    merchants: dict[str, MerchantRef]
    items: dict[str, ItemRef]
    ingredients: dict[str, IngredientRef]
    offers: list[SupplierOfferIn]
    hourly: dict[str, dict[int, float]]  # category -> hour -> share
    hold_hours: dict[str, int]  # category -> max hold hours
    calendar: dict[date, m.CalendarFeature]
    gh_beta: dict[str, float]
    same_day_rate: dict[str, float]
    p_pickup_mean: float
    seed_preorders: list[dict[str, object]]
    seed_lots: list[dict[str, object]]
    cluster_id: str = "C01"
    items_by_merchant: dict[str, list[str]] = field(default_factory=dict)

    def rho_lunch(self, category: str) -> float:
        return sum(self.hourly[category][h] for h in range(10, 16))

    def share(self, category: str, hours: range | list[int]) -> float:
        return sum(self.hourly[category][h] for h in hours)


def load_refdata(db: Session, data_dir: Path) -> RefData:
    merchants = {
        r.merchant_id: MerchantRef(
            r.merchant_id,
            r.name,
            r.category,
            r.daily_cook_capacity,
            r.cold_storage_g,
            r.ingredient_budget_vnd,
            r.walk_distance_m,
            r.default_auto_standalone,
        )
        for r in db.scalars(select(m.Merchant).order_by(m.Merchant.merchant_id))
    }
    bom: dict[str, dict[str, int]] = {}
    for r in db.scalars(select(m.Recipe)):
        bom.setdefault(r.item_id, {})[r.ingredient_id] = r.qty_per_portion
    items = {
        r.item_id: ItemRef(
            r.item_id,
            r.merchant_id,
            r.name,
            r.description,
            tuple(r.tags or ()),
            r.is_spicy,
            r.is_vegetarian,
            tuple(r.allergens) if r.allergens is not None else None,
            r.default_list_price_vnd,
            r.category,
            dict(sorted(bom.get(r.item_id, {}).items())),
        )
        for r in db.scalars(select(m.MenuItem).order_by(m.MenuItem.item_id))
    }
    ingredients = {
        r.ingredient_id: IngredientRef(
            r.ingredient_id,
            r.name,
            tuple(r.aliases or ()),
            r.base_unit,
            r.storage_g_per_unit,
            r.needs_cold,
            r.shelf_life_days,
        )
        for r in db.scalars(select(m.Ingredient).order_by(m.Ingredient.ingredient_id))
    }
    suppliers = {s.supplier_id: s for s in db.scalars(select(m.Supplier))}
    tiers: dict[str, list[PriceTier]] = {}
    for t in db.scalars(select(m.SupplierPriceTier).order_by(m.SupplierPriceTier.tier_no)):
        tiers.setdefault(t.offer_id, []).append(PriceTier(t.tier_no, t.min_packs, t.price_per_pack_vnd))
    offers = [
        SupplierOfferIn(
            supplier_id=o.supplier_id,
            ingredient_id=o.ingredient_id,
            pack_size=o.pack_size,
            available_packs=o.available_packs,
            delivery_fee_per_drop_vnd=suppliers[o.supplier_id].delivery_fee_per_drop_vnd,
            tiers=tuple(tiers[o.offer_id]),
        )
        for o in db.scalars(select(m.SupplierOffer).order_by(m.SupplierOffer.offer_id))
    ]
    hourly: dict[str, dict[int, float]] = {}
    for h in db.scalars(select(m.HourlyProfile)):
        hourly.setdefault(h.category, {})[h.hour] = h.share
    hold = {h.category: h.max_hold_hours for h in db.scalars(select(m.HoldPolicy))}
    calendar = {c.date: c for c in db.scalars(select(m.CalendarFeature))}
    gh_beta = {g.item_id: g.beta for g in db.scalars(select(m.GhDemandParam))}
    buyers = list(db.scalars(select(m.SyntheticBuyer)))
    p_mean = sum(b.p_pickup for b in buyers) / len(buyers) if buyers else 0.9
    same_day = {
        r["item_id"]: float(r["lambda_same_day"])
        for r in json.loads((data_dir / "same_day_rates.json").read_text(encoding="utf-8"))
    }
    seed_pre = json.loads((data_dir / "seed_preorders.json").read_text(encoding="utf-8"))
    seed_lots = json.loads((data_dir / "seed_lots.json").read_text(encoding="utf-8"))
    by_m: dict[str, list[str]] = {}
    for it in items.values():
        by_m.setdefault(it.merchant_id, []).append(it.item_id)
    for v in by_m.values():
        v.sort()
    for c in calendar.values():
        db.expunge(c)
    return RefData(
        merchants=merchants,
        items=items,
        ingredients=ingredients,
        offers=offers,
        hourly=hourly,
        hold_hours=hold,
        calendar=calendar,
        gh_beta=gh_beta,
        same_day_rate=same_day,
        p_pickup_mean=p_mean,
        seed_preorders=seed_pre,
        seed_lots=seed_lots,
        items_by_merchant=by_m,
    )
