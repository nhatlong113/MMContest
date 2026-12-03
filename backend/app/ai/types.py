"""Input/output contracts of the AI Core (SYSTEM_DESIGN.md §7).

Pure dataclasses: no SQLAlchemy, no FastAPI. Every module returns its result together with a
``RunMeta`` that the calling service persists into ``ai_runs``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.enums import PriceLevel


@dataclass(frozen=True)
class RunMeta:
    module: str  # H1 H2 G1 D1 D2 SG T1 T2a T2 T3 T4 T5 T6
    model_version: str
    status: str  # ok | fallback | error
    latency_ms: int
    fallback_used: bool = False
    solver_status: str | None = None
    notes: tuple[str, ...] = ()


# ----------------------------------------------------------------------------- scenarios
@dataclass(frozen=True)
class Quantiles:
    """Integer quantiles of a non-negative demand, monotone (p10 <= p50 <= p75 <= p90)."""

    p10: int
    p50: int
    p75: int
    p90: int


# ----------------------------------------------------------------------------- T2a / T2
@dataclass(frozen=True)
class PriceTier:
    tier_no: int
    min_packs: int  # tier 1 = minimum order quantity
    price_per_pack_vnd: int  # non-increasing in tier_no


@dataclass(frozen=True)
class SupplierOfferIn:
    supplier_id: str
    ingredient_id: str
    pack_size: int  # base units per pack
    available_packs: int | None  # None = unlimited
    delivery_fee_per_drop_vnd: int
    tiers: tuple[PriceTier, ...]


@dataclass(frozen=True)
class MerchantNeed:
    merchant_id: str
    needs: dict[str, int]  # ingredient_id -> base units to buy (>= 0)
    shelf_life_days: dict[str, int] = field(default_factory=dict)  # for the no-overbuy rule


@dataclass(frozen=True)
class PurchaseLineOut:
    mode: str  # group | standalone
    merchant_id: str | None
    supplier_id: str
    ingredient_id: str
    tier_no: int
    packs: int
    price_per_pack_vnd: int


@dataclass(frozen=True)
class AllocationOut:
    merchant_id: str
    supplier_id: str
    ingredient_id: str
    tier_no: int
    packs: int
    cost_vnd: int


@dataclass(frozen=True)
class MerchantCostOut:
    merchant_id: str
    group_cost_vnd: int
    standalone_cost_vnd: int
    delivery_fee_vnd: int

    @property
    def saving_vnd(self) -> int:
        return self.standalone_cost_vnd - self.group_cost_vnd


@dataclass(frozen=True)
class StandaloneResult:
    merchant_id: str
    cost_vnd: int  # C_m (incl. delivery fees)
    lines: tuple[PurchaseLineOut, ...]  # mode = standalone
    meta: RunMeta


@dataclass(frozen=True)
class GroupBuyResult:
    status: str  # OPTIMAL | FEASIBLE | FALLBACK_STANDALONE
    lines: tuple[PurchaseLineOut, ...]  # mode = group
    allocations: tuple[AllocationOut, ...]
    merchant_costs: tuple[MerchantCostOut, ...]
    explanations: tuple[str, ...]
    meta: RunMeta


# ----------------------------------------------------------------------------- T3
@dataclass(frozen=True)
class CookItemIn:
    item_id: str
    list_price_vnd: int  # p
    gh_value_vnd: int  # σ = min(ḡ, κ); 0 if not golden-hour eligible
    gh_price_vnd: int  # ḡ (for the money-valued expected profit); 0 if not eligible
    preorder_price_vnd: int  # p_pre (for expected profit only)
    kappa_vnd: int  # κ ingredient cost per portion
    locked_preorders: int  # L
    lunch_cap: int  # P90(W_L)
    dinner_cap: int  # P90(W_D)
    walk_lunch_scenarios: tuple[int, ...]  # W_L^s, length S
    walk_dinner_scenarios: tuple[int, ...]  # W_D^s, length S
    gh_scenarios: tuple[int, ...]  # G^s (0s if not eligible), length S
    bom: dict[str, int]  # ingredient_id -> base units per portion
    shortage_cost_vnd: int = 0  # μ: goodwill cost of one turned-away walk-in customer (§7.7)
    waste_penalty_vnd: int | None = None  # λ per discarded portion; None = κ/2 (§7.7)


@dataclass(frozen=True)
class CookPlanIn:
    items: tuple[CookItemIn, ...]
    inventory: dict[str, int]  # ingredient_id -> usable base units at 10:00
    capacity: int  # daily_cook_capacity
    seed: int


@dataclass(frozen=True)
class CookItemOut:
    item_id: str
    lunch_qty: int
    dinner_qty: int
    expected_walk_sales: int
    expected_gh_sales: int
    expected_waste: int
    expected_profit_vnd: int  # money: p_pre·L + E[p·x + ḡ·v] − κ·c, half-up


@dataclass(frozen=True)
class CookPlanOut:
    items: tuple[CookItemOut, ...]
    meta: RunMeta


# ----------------------------------------------------------------------------- T4
@dataclass(frozen=True)
class GhOption:
    k: int
    price_level: PriceLevel | None  # None when k == 0
    price_vnd: int | None
    exp_revenue_vnd: int
    exp_waste: int
    exp_cannibalized: int
    value: float  # objective (for transparency; not money)


@dataclass(frozen=True)
class GoldenHourIn:
    item_id: str
    list_price_vnd: int
    free_stock: int  # R (dinner batch)
    levels: tuple[tuple[PriceLevel, int], ...]  # Λ
    lambda_vnd: float  # waste penalty λ
    w1_scenarios: tuple[int, ...]  # walk-in 16–18 per scenario
    w2_scenarios: tuple[int, ...]  # walk-in in golden-hour window per scenario
    new_customer_scenarios: dict[PriceLevel, tuple[int, ...]]  # G^s(ℓ)
    theta: dict[PriceLevel, float]


@dataclass(frozen=True)
class GoldenHourOut:
    item_id: str
    recommended: GhOption
    options: tuple[GhOption, ...]  # best first, incl. the k = 0 option
    meta: RunMeta


# ----------------------------------------------------------------------------- G1 / T5 / T6
@dataclass(frozen=True)
class Candidate:
    """An orderable thing: a menu item for pre-order, or a golden-hour offer."""

    candidate_id: str  # item_id (pre-order) or offer_id (golden hour)
    item_id: str
    merchant_id: str
    name: str
    description: str
    tags: tuple[str, ...]
    category: str
    is_spicy: bool | None
    is_vegetarian: bool | None
    allergens: tuple[str, ...] | None
    list_price_vnd: int
    price_vnd: int  # applicable price (p_pre or golden-hour price)
    available: int  # remaining capacity / qty_remaining
    walk_distance_m: int


@dataclass(frozen=True)
class Scored:
    candidate: Candidate
    score: float  # S = 0.5R + 0.3V + 0.2U, rounded to 6 decimals
    r: float
    v: float
    u: float
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class Excluded:
    candidate: Candidate
    reason: str


@dataclass(frozen=True)
class RetrievalOut:
    scored: tuple[Scored, ...]  # best first
    excluded: tuple[Excluded, ...]
    meta: RunMeta


@dataclass(frozen=True)
class PlanDayIn:
    date_iso: str
    candidates: tuple[Scored, ...]  # already filtered for that day (capacity, price ≤ budget)


@dataclass(frozen=True)
class PlanDayOut:
    date_iso: str
    item_id: str | None
    merchant_id: str | None
    price_vnd: int | None
    reasons: tuple[str, ...]
    empty_reason: str | None


@dataclass(frozen=True)
class MealPlanOut:
    days: tuple[PlanDayOut, ...]
    total_vnd: int
    relaxations: tuple[str, ...]
    meta: RunMeta


@dataclass(frozen=True)
class ComboLine:
    candidate_id: str
    item_id: str
    qty: int
    unit_price_vnd: int


@dataclass(frozen=True)
class Combo:
    merchant_id: str
    lines: tuple[ComboLine, ...]
    total_vnd: int
    score: float
    saving_vnd: int


@dataclass(frozen=True)
class ComboOut:
    combos: tuple[Combo, ...]  # up to 3, from 3 different merchants
    meta: RunMeta
