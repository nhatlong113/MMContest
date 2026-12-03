"""ORM models — one class per table of SYSTEM_DESIGN.md §8.

Conventions:
- Money: integer VND. Quantities: integer (portions / base units / packs).
- sim_* datetimes are naive local time (Asia/Ho_Chi_Minh); *_at real times are naive UTC.
- Session-scoped tables carry ``session_id`` (Uuid) and every query filters on it.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


def session_fk() -> ForeignKey:
    return ForeignKey("demo_sessions.session_id", ondelete="CASCADE")


# =====================================================================================
# Reference (global, read-only, synthetic)
# =====================================================================================
class Cluster(Base):
    __tablename__ = "clusters"
    cluster_id: Mapped[str] = mapped_column(String(8), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)


class Merchant(Base):
    __tablename__ = "merchants"
    merchant_id: Mapped[str] = mapped_column(String(8), primary_key=True)
    cluster_id: Mapped[str] = mapped_column(ForeignKey("clusters.cluster_id"))
    name: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(16))
    open_time: Mapped[time] = mapped_column(Time)
    close_time: Mapped[time] = mapped_column(Time)
    daily_cook_capacity: Mapped[int] = mapped_column(Integer)
    cold_storage_g: Mapped[int] = mapped_column(Integer)
    ingredient_budget_vnd: Mapped[int] = mapped_column(Integer)
    walk_distance_m: Mapped[int] = mapped_column(Integer)
    default_auto_standalone: Mapped[bool] = mapped_column(Boolean, default=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (
        CheckConstraint("daily_cook_capacity > 0", name="capacity_pos"),
        CheckConstraint("cold_storage_g > 0", name="cold_pos"),
        CheckConstraint("ingredient_budget_vnd > 0", name="budget_pos"),
        CheckConstraint("walk_distance_m >= 0", name="walk_nonneg"),
        CheckConstraint("open_time < close_time", name="hours_order"),
    )


class MenuItem(Base):
    __tablename__ = "menu_items"
    item_id: Mapped[str] = mapped_column(String(8), primary_key=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.merchant_id"), index=True)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    is_spicy: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    is_vegetarian: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    allergens: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    default_list_price_vnd: Mapped[int] = mapped_column(Integer)
    bom_cost_ref_vnd: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(16))
    __table_args__ = (
        CheckConstraint("default_list_price_vnd > 0", name="price_pos"),
        CheckConstraint("bom_cost_ref_vnd > 0", name="bom_cost_pos"),
    )


class Ingredient(Base):
    __tablename__ = "ingredients"
    ingredient_id: Mapped[str] = mapped_column(String(8), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    aliases: Mapped[list[str]] = mapped_column(JSON, default=list)
    base_unit: Mapped[str] = mapped_column(String(4))
    storage_g_per_unit: Mapped[int] = mapped_column(Integer)
    needs_cold: Mapped[bool] = mapped_column(Boolean)
    shelf_life_days: Mapped[int] = mapped_column(Integer)
    __table_args__ = (
        CheckConstraint("storage_g_per_unit > 0", name="storage_pos"),
        CheckConstraint("shelf_life_days >= 1", name="shelf_pos"),
        CheckConstraint("base_unit in ('g','ml','cai')", name="unit_enum"),
    )


class Recipe(Base):
    __tablename__ = "recipes"
    item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.item_id"), primary_key=True)
    ingredient_id: Mapped[str] = mapped_column(ForeignKey("ingredients.ingredient_id"), primary_key=True)
    qty_per_portion: Mapped[int] = mapped_column(Integer)
    __table_args__ = (CheckConstraint("qty_per_portion > 0", name="qty_pos"),)


class Supplier(Base):
    __tablename__ = "suppliers"
    supplier_id: Mapped[str] = mapped_column(String(8), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(16))
    delivery_fee_per_drop_vnd: Mapped[int] = mapped_column(Integer)
    cutoff_time: Mapped[time] = mapped_column(Time)
    delivery_time: Mapped[time] = mapped_column(Time)
    __table_args__ = (CheckConstraint("delivery_fee_per_drop_vnd >= 0", name="fee_nonneg"),)


class SupplierOffer(Base):
    __tablename__ = "supplier_offers"
    offer_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    supplier_id: Mapped[str] = mapped_column(ForeignKey("suppliers.supplier_id"))
    ingredient_id: Mapped[str] = mapped_column(ForeignKey("ingredients.ingredient_id"))
    pack_size: Mapped[int] = mapped_column(Integer)
    available_packs: Mapped[int | None] = mapped_column(Integer, nullable=True)
    __table_args__ = (
        UniqueConstraint("supplier_id", "ingredient_id", name="uq_offer_pair"),
        CheckConstraint("pack_size > 0", name="pack_pos"),
        CheckConstraint("available_packs is null or available_packs >= 0", name="avail_nonneg"),
    )


class SupplierPriceTier(Base):
    __tablename__ = "supplier_price_tiers"
    offer_id: Mapped[str] = mapped_column(ForeignKey("supplier_offers.offer_id"), primary_key=True)
    tier_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    min_packs: Mapped[int] = mapped_column(Integer)
    price_per_pack_vnd: Mapped[int] = mapped_column(Integer)
    __table_args__ = (
        CheckConstraint("tier_no >= 1", name="tier_pos"),
        CheckConstraint("min_packs >= 1", name="min_pos"),
        CheckConstraint("price_per_pack_vnd > 0", name="price_pos"),
    )


class CalendarFeature(Base):
    __tablename__ = "calendar_features"
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    dow: Mapped[int] = mapped_column(Integer)
    is_weekend: Mapped[bool] = mapped_column(Boolean)
    is_holiday: Mapped[bool] = mapped_column(Boolean)
    rain: Mapped[bool] = mapped_column(Boolean)
    rain_forecast: Mapped[bool] = mapped_column(Boolean)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)


class HourlyProfile(Base):
    __tablename__ = "hourly_profiles"
    category: Mapped[str] = mapped_column(String(16), primary_key=True)
    hour: Mapped[int] = mapped_column(Integer, primary_key=True)
    share: Mapped[float] = mapped_column(Float)
    __table_args__ = (CheckConstraint("hour between 10 and 20", name="hour_range"),)


class HoldPolicy(Base):
    __tablename__ = "hold_policy"
    category: Mapped[str] = mapped_column(String(16), primary_key=True)
    max_hold_hours: Mapped[int] = mapped_column(Integer)
    is_assumption: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (CheckConstraint("max_hold_hours > 0", name="hold_pos"),)


class SalesHistory(Base):
    __tablename__ = "sales_history"
    item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.item_id"), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    channel: Mapped[str] = mapped_column(String(24), primary_key=True)
    qty_sold: Mapped[int] = mapped_column(Integer)
    qty_available: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stockout: Mapped[bool] = mapped_column(Boolean, default=False)
    stockout_hour_lunch: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stockout_hour_dinner: Mapped[int | None] = mapped_column(Integer, nullable=True)
    unit_price_vnd: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(24), default="synthetic_generator")
    __table_args__ = (
        CheckConstraint("qty_sold >= 0", name="qty_nonneg"),
        CheckConstraint("unit_price_vnd > 0", name="price_pos"),
    )


class SimTruthDemand(Base):
    """Hidden walk-in demand per hour. Only app.sim may read this table (INV-10)."""

    __tablename__ = "sim_truth_demand"
    item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.item_id"), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    hour: Mapped[int] = mapped_column(Integer, primary_key=True)
    true_demand: Mapped[int] = mapped_column(Integer)
    __table_args__ = (CheckConstraint("true_demand >= 0", name="demand_nonneg"),)


class GhDemandParam(Base):
    __tablename__ = "gh_demand_params"
    item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.item_id"), primary_key=True)
    beta: Mapped[float] = mapped_column(Float)
    is_assumption: Mapped[bool] = mapped_column(Boolean, default=True)


class SyntheticBuyer(Base):
    __tablename__ = "synthetic_buyers"
    buyer_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    cluster_id: Mapped[str] = mapped_column(ForeignKey("clusters.cluster_id"))
    display_name: Mapped[str] = mapped_column(Text)
    lunch_budget_vnd: Mapped[int] = mapped_column(Integer)
    prefs: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    p_meal_plan: Mapped[float] = mapped_column(Float)
    p_same_day: Mapped[float] = mapped_column(Float)
    p_golden_hour: Mapped[float] = mapped_column(Float)
    p_pickup: Mapped[float] = mapped_column(Float)


class ModelRegistry(Base):
    __tablename__ = "model_registry"
    model_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(String(32))
    trained_until_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    artifact_path: Mapped[str] = mapped_column(Text)
    dataset_version: Mapped[str] = mapped_column(String(64))


class SessionCreation(Base):
    """Global (not session-scoped): dedupe double-click on 'Trải nghiệm ngay'."""

    __tablename__ = "session_creations"
    idempotency_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime)


# =====================================================================================
# Session-scoped
# =====================================================================================
class DemoSession(Base):
    __tablename__ = "demo_sessions"
    session_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    seed: Mapped[int] = mapped_column(Integer)
    service_date: Mapped[date] = mapped_column(Date)
    sim_now: Mapped[datetime] = mapped_column(DateTime)
    phase: Mapped[str] = mapped_column(String(4))
    step: Mapped[str | None] = mapped_column(String(4), nullable=True)
    advancing: Mapped[bool] = mapped_column(Boolean, default=False)
    advancing_since: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=0)
    epoch: Mapped[int] = mapped_column(Integer, default=0)
    judge_merchant_id: Mapped[str] = mapped_column(String(8))
    judge_buyer_id: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime)


class PickupCode(Base):
    __tablename__ = "pickup_codes"
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk(), primary_key=True)
    code: Mapped[str] = mapped_column(String(6), primary_key=True)
    owner_type: Mapped[str] = mapped_column(String(24))
    owner_id: Mapped[uuid.UUID] = mapped_column(Uuid)


class MerchantSetting(Base):
    __tablename__ = "merchant_settings"
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk(), primary_key=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.merchant_id"), primary_key=True)
    auto_standalone_if_unconfirmed: Mapped[bool] = mapped_column(Boolean)


class ItemSetting(Base):
    __tablename__ = "item_settings"
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk(), primary_key=True)
    item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.item_id"), primary_key=True)
    list_price_vnd: Mapped[int] = mapped_column(Integer)
    preorder_price_vnd: Mapped[int] = mapped_column(Integer)
    floor_price_vnd: Mapped[int] = mapped_column(Integer)
    preorder_capacity: Mapped[int] = mapped_column(Integer)
    golden_hour_enabled: Mapped[bool] = mapped_column(Boolean)
    __table_args__ = (
        CheckConstraint("list_price_vnd > 0", name="p_pos"),
        CheckConstraint("preorder_price_vnd > 0 and preorder_price_vnd <= list_price_vnd", name="ppre"),
        CheckConstraint("floor_price_vnd > 0 and floor_price_vnd <= list_price_vnd", name="floor"),
        CheckConstraint("preorder_capacity >= 0", name="cap_nonneg"),
    )


class IngredientLot(Base):
    __tablename__ = "ingredient_lots"
    lot_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk(), index=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.merchant_id"))
    ingredient_id: Mapped[str] = mapped_column(ForeignKey("ingredients.ingredient_id"))
    qty_initial: Mapped[int] = mapped_column(Integer)
    qty_remaining: Mapped[int] = mapped_column(Integer)
    total_cost_vnd: Mapped[int] = mapped_column(Integer)
    received_date: Mapped[date] = mapped_column(Date)
    expiry_date: Mapped[date] = mapped_column(Date)
    seq: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(16))
    allocation_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    __table_args__ = (
        CheckConstraint("qty_initial > 0", name="init_pos"),
        CheckConstraint("qty_remaining >= 0 and qty_remaining <= qty_initial", name="remaining"),
        CheckConstraint("total_cost_vnd >= 0", name="cost_nonneg"),
        CheckConstraint("expiry_date >= received_date", name="expiry_order"),
        UniqueConstraint("session_id", "seq", name="uq_lot_seq"),
        Index("ix_lot_fefo", "session_id", "merchant_id", "ingredient_id", "expiry_date"),
    )


class InventoryMovement(Base):
    __tablename__ = "inventory_movements"
    move_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk(), index=True)
    lot_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ingredient_lots.lot_id", ondelete="CASCADE"))
    qty_delta: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(20))
    cost_vnd: Mapped[int] = mapped_column(Integer)
    ref_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    sim_at: Mapped[datetime] = mapped_column(DateTime)
    __table_args__ = (
        CheckConstraint("qty_delta <> 0", name="delta_nonzero"),
        CheckConstraint("cost_vnd >= 0", name="cost_nonneg"),
    )


class AiRun(Base):
    __tablename__ = "ai_runs"
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk(), index=True)
    module: Mapped[str] = mapped_column(String(8))
    input: Mapped[dict[str, Any]] = mapped_column(JSON)
    output: Mapped[dict[str, Any]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(10))
    model_version: Mapped[str] = mapped_column(String(64))
    latency_ms: Mapped[int] = mapped_column(Integer)
    fallback_used: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class MealPlan(Base):
    __tablename__ = "meal_plans"
    plan_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk(), index=True)
    buyer_id: Mapped[str] = mapped_column(String(16))
    request_text: Mapped[str] = mapped_column(String(500))
    intent: Mapped[dict[str, Any]] = mapped_column(JSON)
    budget_per_meal_vnd: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10))
    idempotency_key: Mapped[str] = mapped_column(String(80))
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    __table_args__ = (
        CheckConstraint("budget_per_meal_vnd > 0", name="budget_pos"),
        UniqueConstraint("session_id", "idempotency_key", name="uq_plan_idem"),
    )


class MealPlanProposal(Base):
    __tablename__ = "meal_plan_proposals"
    proposal_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk(), index=True)
    buyer_id: Mapped[str] = mapped_column(String(16))
    request_text: Mapped[str] = mapped_column(String(500))
    intent: Mapped[dict[str, Any]] = mapped_column(JSON)
    budget_per_meal_vnd: Mapped[int] = mapped_column(Integer)
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used: Mapped[bool] = mapped_column(Boolean, default=False)


class Preorder(Base):
    __tablename__ = "preorders"
    preorder_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk())
    buyer_id: Mapped[str] = mapped_column(String(16))
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.merchant_id"))
    item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.item_id"))
    plan_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    service_date: Mapped[date] = mapped_column(Date)
    qty: Mapped[int] = mapped_column(Integer)
    unit_price_vnd: Mapped[int] = mapped_column(Integer)
    list_price_vnd: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(12))
    pickup_code: Mapped[str] = mapped_column(String(6))
    picked_up_by: Mapped[str | None] = mapped_column(String(12), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(120))
    payment_status: Mapped[str] = mapped_column(String(20))
    sim_created_at: Mapped[datetime] = mapped_column(DateTime)
    sim_locked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    sim_closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    __table_args__ = (
        CheckConstraint("qty >= 1", name="qty_pos"),
        CheckConstraint("unit_price_vnd > 0", name="price_pos"),
        UniqueConstraint("session_id", "idempotency_key", name="uq_preorder_idem"),
        Index("ix_preorder_item_day", "session_id", "item_id", "service_date", "status"),
        Index("ix_preorder_buyer_day", "session_id", "buyer_id", "service_date"),
    )


class GroupbuyCycle(Base):
    __tablename__ = "groupbuy_cycles"
    cycle_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk())
    cluster_id: Mapped[str] = mapped_column(ForeignKey("clusters.cluster_id"))
    service_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(24))
    solver_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    total_group_cost_vnd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_standalone_cost_vnd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    solve_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    __table_args__ = (UniqueConstraint("session_id", "cluster_id", "service_date", name="uq_cycle"),)


class GroupbuyNeed(Base):
    __tablename__ = "groupbuy_needs"
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk())
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("groupbuy_cycles.cycle_id", ondelete="CASCADE"), primary_key=True
    )
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.merchant_id"), primary_key=True)
    ingredient_id: Mapped[str] = mapped_column(ForeignKey("ingredients.ingredient_id"), primary_key=True)
    inv_usable: Mapped[int] = mapped_column(Integer)
    need_min: Mapped[int] = mapped_column(Integer)
    need_recommended: Mapped[int] = mapped_column(Integer)
    need_confirmed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    service_level_alpha: Mapped[float] = mapped_column(Float)
    confirmed_by: Mapped[str | None] = mapped_column(String(12), nullable=True)
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list)
    __table_args__ = (
        CheckConstraint("inv_usable >= 0 and need_min >= 0", name="nonneg"),
        CheckConstraint("need_recommended >= need_min", name="rec_ge_min"),
        CheckConstraint("need_confirmed is null or need_confirmed >= need_min", name="br13"),
    )


class GroupbuyParticipation(Base):
    __tablename__ = "groupbuy_participation"
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk())
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("groupbuy_cycles.cycle_id", ondelete="CASCADE"), primary_key=True
    )
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.merchant_id"), primary_key=True)
    choice: Mapped[str] = mapped_column(String(12))
    decided_by: Mapped[str] = mapped_column(String(16))
    sim_decided_at: Mapped[datetime] = mapped_column(DateTime)


class GroupbuyPurchaseLine(Base):
    __tablename__ = "groupbuy_purchase_lines"
    line_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk())
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("groupbuy_cycles.cycle_id", ondelete="CASCADE"), index=True
    )
    mode: Mapped[str] = mapped_column(String(12))
    merchant_id: Mapped[str | None] = mapped_column(String(8), nullable=True)
    supplier_id: Mapped[str] = mapped_column(ForeignKey("suppliers.supplier_id"))
    ingredient_id: Mapped[str] = mapped_column(ForeignKey("ingredients.ingredient_id"))
    tier_no: Mapped[int] = mapped_column(Integer)
    packs: Mapped[int] = mapped_column(Integer)
    price_per_pack_vnd: Mapped[int] = mapped_column(Integer)
    line_cost_vnd: Mapped[int] = mapped_column(Integer)
    __table_args__ = (
        CheckConstraint("packs > 0", name="packs_pos"),
        CheckConstraint("line_cost_vnd = packs * price_per_pack_vnd", name="cost_eq"),
        CheckConstraint(
            "(mode = 'group' and merchant_id is null) or (mode = 'standalone' and merchant_id is not null)",
            name="mode_merchant",
        ),
        Index(
            "uq_line_group",
            "cycle_id",
            "supplier_id",
            "ingredient_id",
            unique=True,
            sqlite_where=text("mode = 'group'"),
            postgresql_where=text("mode = 'group'"),
        ),
        Index(
            "uq_line_standalone",
            "cycle_id",
            "merchant_id",
            "supplier_id",
            "ingredient_id",
            unique=True,
            sqlite_where=text("mode = 'standalone'"),
            postgresql_where=text("mode = 'standalone'"),
        ),
    )


class GroupbuyAllocation(Base):
    __tablename__ = "groupbuy_allocations"
    allocation_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk())
    line_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("groupbuy_purchase_lines.line_id", ondelete="CASCADE"), index=True
    )
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.merchant_id"))
    packs: Mapped[int] = mapped_column(Integer)
    qty_base: Mapped[int] = mapped_column(Integer)
    cost_vnd: Mapped[int] = mapped_column(Integer)
    delivered: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (CheckConstraint("packs > 0", name="packs_pos"),)


class GroupbuyMerchantSummary(Base):
    __tablename__ = "groupbuy_merchant_summary"
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk())
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("groupbuy_cycles.cycle_id", ondelete="CASCADE"), primary_key=True
    )
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.merchant_id"), primary_key=True)
    participated: Mapped[bool] = mapped_column(Boolean)
    group_cost_vnd: Mapped[int] = mapped_column(Integer)
    standalone_cost_vnd: Mapped[int] = mapped_column(Integer)
    saving_vnd: Mapped[int] = mapped_column(Integer)
    delivery_fee_vnd: Mapped[int] = mapped_column(Integer)
    __table_args__ = (
        CheckConstraint("saving_vnd >= 0", name="inv05_saving"),
        CheckConstraint("saving_vnd = standalone_cost_vnd - group_cost_vnd", name="saving_eq"),
    )


class Forecast(Base):
    __tablename__ = "forecasts"
    forecast_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk())
    item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.item_id"))
    target_date: Mapped[date] = mapped_column(Date)
    target: Mapped[str] = mapped_column(String(20))
    p10: Mapped[int] = mapped_column(Integer)
    p50: Mapped[int] = mapped_column(Integer)
    p75: Mapped[int] = mapped_column(Integer)
    p90: Mapped[int] = mapped_column(Integer)
    data_until_date: Mapped[date] = mapped_column(Date)
    method: Mapped[str] = mapped_column(String(20))
    model_version: Mapped[str] = mapped_column(String(64))
    __table_args__ = (
        UniqueConstraint("session_id", "item_id", "target_date", "target", name="uq_forecast"),
        CheckConstraint("0 <= p10 and p10 <= p50 and p50 <= p75 and p75 <= p90", name="monotone"),
    )


class CookPlan(Base):
    __tablename__ = "cook_plans"
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk(), primary_key=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.merchant_id"), primary_key=True)
    item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.item_id"), primary_key=True)
    service_date: Mapped[date] = mapped_column(Date, primary_key=True)
    forecast_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    locked_preorders: Mapped[int] = mapped_column(Integer)
    kappa_vnd: Mapped[int] = mapped_column(Integer)
    walk_p10: Mapped[int] = mapped_column(Integer)
    walk_p50: Mapped[int] = mapped_column(Integer)
    walk_p90: Mapped[int] = mapped_column(Integer)
    lunch_cap: Mapped[int] = mapped_column(Integer)  # P90(W_L)
    dinner_cap: Mapped[int] = mapped_column(Integer)  # P90(W_D)
    recommended_lunch_qty: Mapped[int] = mapped_column(Integer)
    recommended_dinner_qty: Mapped[int] = mapped_column(Integer)
    approved_lunch_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    approved_dinner_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dinner_cooked_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(12))
    approved_by: Mapped[str | None] = mapped_column(String(12), nullable=True)
    expected_walk_sales: Mapped[int] = mapped_column(Integer)
    expected_gh_sales: Mapped[int] = mapped_column(Integer)
    expected_waste: Mapped[int] = mapped_column(Integer)
    expected_profit_vnd: Mapped[int] = mapped_column(Integer)
    solver_status: Mapped[str] = mapped_column(String(24))
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    __table_args__ = (
        CheckConstraint("locked_preorders >= 0 and kappa_vnd >= 0", name="nonneg"),
        CheckConstraint(
            "recommended_lunch_qty >= locked_preorders and recommended_lunch_qty <= locked_preorders + lunch_cap",
            name="br06_lunch",
        ),
        CheckConstraint(
            "recommended_dinner_qty >= 0 and recommended_dinner_qty <= dinner_cap",
            name="br06_dinner",
        ),
        CheckConstraint(
            "approved_lunch_qty is null or (approved_lunch_qty >= locked_preorders and approved_lunch_qty <= locked_preorders + lunch_cap)",
            name="br06_lunch_appr",
        ),
        CheckConstraint(
            "approved_dinner_qty is null or (approved_dinner_qty >= 0 and approved_dinner_qty <= dinner_cap)",
            name="br06_dinner_appr",
        ),
    )


class PortionEvent(Base):
    __tablename__ = "portion_events"
    event_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk())
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.merchant_id"))
    item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.item_id"))
    service_date: Mapped[date] = mapped_column(Date)
    type: Mapped[str] = mapped_column(String(20))
    batch: Mapped[str] = mapped_column(String(8))
    qty: Mapped[int] = mapped_column(Integer)
    ref_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    sim_at: Mapped[datetime] = mapped_column(DateTime)
    __table_args__ = (
        CheckConstraint(
            "(type = 'count_adjust' and qty <> 0) or (type <> 'count_adjust' and qty > 0)",
            name="qty_rule",
        ),
        Index("ix_portion_item", "session_id", "item_id", "service_date", "batch"),
    )


class StockCheckpoint(Base):
    __tablename__ = "stock_checkpoints"
    checkpoint_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk(), index=True)
    item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.item_id"))
    context: Mapped[str] = mapped_column(String(16))
    sim_at: Mapped[datetime] = mapped_column(DateTime)
    expected_on_hand: Mapped[int] = mapped_column(Integer)
    reported_on_hand: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(16))
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    __table_args__ = (CheckConstraint("reported_on_hand >= 0", name="reported_nonneg"),)


class GoldenHourRecommendation(Base):
    __tablename__ = "golden_hour_recommendations"
    rec_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk())
    seq: Mapped[int] = mapped_column(Integer)
    item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.item_id"))
    service_date: Mapped[date] = mapped_column(Date)
    free_stock: Mapped[int] = mapped_column(Integer)
    recommended_k: Mapped[int] = mapped_column(Integer)
    recommended_price_level: Mapped[str | None] = mapped_column(String(4), nullable=True)
    recommended_price_vnd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    options: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    decision: Mapped[str] = mapped_column(String(12))
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    __table_args__ = (UniqueConstraint("session_id", "item_id", "service_date", "seq", name="uq_rec_seq"),)


class GoldenHourOffer(Base):
    __tablename__ = "golden_hour_offers"
    offer_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk())
    rec_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("golden_hour_recommendations.rec_id"))
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.merchant_id"))
    item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.item_id"))
    service_date: Mapped[date] = mapped_column(Date)
    qty_total: Mapped[int] = mapped_column(Integer)
    qty_remaining: Mapped[int] = mapped_column(Integer)
    price_vnd: Mapped[int] = mapped_column(Integer)
    price_level: Mapped[str] = mapped_column(String(4))
    list_price_vnd: Mapped[int] = mapped_column(Integer)
    window_start: Mapped[datetime] = mapped_column(DateTime)
    window_end: Mapped[datetime] = mapped_column(DateTime)
    safety_attested: Mapped[bool] = mapped_column(Boolean)
    published_by: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(12))
    __table_args__ = (
        CheckConstraint("qty_total >= 1", name="total_pos"),
        CheckConstraint("qty_remaining >= 0 and qty_remaining <= qty_total", name="inv02"),
        CheckConstraint("safety_attested", name="br19"),
        CheckConstraint("window_end > window_start", name="window"),
        Index(
            "uq_offer_active",
            "session_id",
            "item_id",
            "service_date",
            unique=True,
            sqlite_where=text("status in ('published','sold_out')"),
            postgresql_where=text("status in ('published','sold_out')"),
        ),
    )


class ReservationGroup(Base):
    __tablename__ = "reservation_groups"
    group_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk())
    buyer_id: Mapped[str] = mapped_column(String(32))
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.merchant_id"))
    status: Mapped[str] = mapped_column(String(12))
    picked_up_by: Mapped[str | None] = mapped_column(String(12), nullable=True)
    hold_expires_at: Mapped[datetime] = mapped_column(DateTime)
    total_vnd: Mapped[int] = mapped_column(Integer)
    payment_status: Mapped[str] = mapped_column(String(20))
    is_channel_switch: Mapped[bool] = mapped_column(Boolean, default=False)
    pickup_code: Mapped[str] = mapped_column(String(6))
    idempotency_key: Mapped[str] = mapped_column(String(120))
    sim_created_at: Mapped[datetime] = mapped_column(DateTime)
    __table_args__ = (
        UniqueConstraint("session_id", "idempotency_key", name="uq_resgroup_idem"),
        Index("ix_resgroup_buyer", "session_id", "buyer_id", "status"),
    )


class ReservationLine(Base):
    __tablename__ = "reservation_lines"
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk())
    group_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("reservation_groups.group_id", ondelete="CASCADE"), primary_key=True
    )
    offer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("golden_hour_offers.offer_id"), primary_key=True)
    qty: Mapped[int] = mapped_column(Integer)
    unit_price_vnd: Mapped[int] = mapped_column(Integer)
    __table_args__ = (CheckConstraint("qty >= 1", name="qty_pos"),)


class DayClose(Base):
    __tablename__ = "day_close"
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk(), primary_key=True)
    item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.item_id"), primary_key=True)
    service_date: Mapped[date] = mapped_column(Date, primary_key=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.merchant_id"))
    cooked_lunch: Mapped[int] = mapped_column(Integer)
    cooked_dinner: Mapped[int] = mapped_column(Integer)
    discarded_lunch: Mapped[int] = mapped_column(Integer)
    discarded_dinner: Mapped[int] = mapped_column(Integer)
    discarded: Mapped[int] = mapped_column(Integer)
    preorder_picked: Mapped[int] = mapped_column(Integer)
    no_show: Mapped[int] = mapped_column(Integer)
    walk_in_sold: Mapped[int] = mapped_column(Integer)
    gh_sold: Mapped[int] = mapped_column(Integer)
    gh_switched: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12))
    revenue_preorder_vnd: Mapped[int] = mapped_column(Integer)
    revenue_no_show_vnd: Mapped[int] = mapped_column(Integer)
    revenue_walk_in_vnd: Mapped[int] = mapped_column(Integer)
    revenue_gh_vnd: Mapped[int] = mapped_column(Integer)
    ingredient_cost_vnd: Mapped[int] = mapped_column(Integer)
    gross_profit_vnd: Mapped[int] = mapped_column(Integer)
    baseline_ingredient_cost_vnd: Mapped[int] = mapped_column(Integer)
    baseline_discarded: Mapped[int] = mapped_column(Integer)
    baseline_gross_profit_vnd: Mapped[int] = mapped_column(Integer)
    walk_in_lost: Mapped[int] = mapped_column(Integer)
    baseline_walk_in_lost: Mapped[int] = mapped_column(Integer)
    __table_args__ = (
        CheckConstraint("discarded = discarded_lunch + discarded_dinner", name="discard_sum"),
        CheckConstraint("walk_in_lost >= 0 and baseline_walk_in_lost >= 0", name="lost_nonneg"),
    )


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk(), primary_key=True)
    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    endpoint: Mapped[str] = mapped_column(Text)
    request_hash: Mapped[str] = mapped_column(String(64))
    response_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    http_status: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class Notification(Base):
    """Feed shown in GET /clock (§9.1 notifications[])."""

    __tablename__ = "notifications"
    notification_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk(), index=True)
    sim_at: Mapped[datetime] = mapped_column(DateTime)
    text: Mapped[str] = mapped_column(Text)
    seq: Mapped[int] = mapped_column(Integer)


class BaselineResult(Base):
    """Shadow 'usual way' world per item (§10.5), computed at day close."""

    __tablename__ = "baseline_results"
    session_id: Mapped[uuid.UUID] = mapped_column(session_fk(), primary_key=True)
    item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.item_id"), primary_key=True)
    cooked_lunch: Mapped[int] = mapped_column(Integer)
    cooked_dinner: Mapped[int] = mapped_column(Integer)
    sold_walk_in: Mapped[int] = mapped_column(Integer)
    sold_converted_preorder: Mapped[int] = mapped_column(Integer)
    discarded: Mapped[int] = mapped_column(Integer)
    revenue_vnd: Mapped[int] = mapped_column(Integer)
    ingredient_cost_vnd: Mapped[int] = mapped_column(Integer)
