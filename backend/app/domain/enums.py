"""Enumerations shared across layers (SYSTEM_DESIGN.md §8)."""

from __future__ import annotations

from enum import StrEnum


class Phase(StrEnum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"
    P5 = "P5"
    P6 = "P6"
    P7 = "P7"
    P8 = "P8"


class Step(StrEnum):
    P7A = "P7a"
    P7B = "P7b"
    P7C = "P7c"


class Category(StrEnum):
    COM = "com"
    BUN_PHO = "bun_pho"
    BANH_MI = "banh_mi"
    XOI = "xoi"
    DO_UONG = "do_uong"


class BaseUnit(StrEnum):
    G = "g"
    ML = "ml"
    CAI = "cai"


class SupplierKind(StrEnum):
    WHOLESALE = "wholesale"
    RETAIL_VIRTUAL = "retail_virtual"


class SalesChannel(StrEnum):
    WALK_IN = "walk_in"
    PREORDER_MEAL_PLAN = "preorder_meal_plan"
    PREORDER_SAME_DAY = "preorder_same_day"
    GOLDEN_HOUR = "golden_hour"


class PreorderSource(StrEnum):
    MEAL_PLAN = "meal_plan"
    SAME_DAY = "same_day"
    SEED = "seed"


class PreorderStatus(StrEnum):
    HELD = "held"
    LOCKED = "locked"
    PICKED_UP = "picked_up"
    NO_SHOW = "no_show"
    CANCELLED = "cancelled"


class PickedUpBy(StrEnum):
    MERCHANT = "merchant"
    AUTO_AGENT = "auto_agent"


class MealPlanStatus(StrEnum):
    ACTIVE = "active"
    CANCELLED = "cancelled"


class CycleStatus(StrEnum):
    COLLECTING = "collecting"
    SOLVED = "solved"
    FALLBACK_STANDALONE = "fallback_standalone"
    ORDERED = "ordered"
    DELIVERED = "delivered"


class ParticipationChoice(StrEnum):
    GROUPBUY = "groupbuy"
    STANDALONE = "standalone"


class DecidedBy(StrEnum):
    MERCHANT = "merchant"
    AUTO_AGENT = "auto_agent"
    AUTO_SETTING = "auto_setting"
    AUTO_OBLIGATION = "auto_obligation"


class PurchaseMode(StrEnum):
    GROUP = "group"
    STANDALONE = "standalone"


class LotSource(StrEnum):
    SEED = "seed"
    GROUPBUY = "groupbuy"
    STANDALONE = "standalone"
    MANUAL_ADJUST = "manual_adjust"


class MovementReason(StrEnum):
    SEED = "seed"
    DELIVERY = "delivery"
    COOK_CONSUMPTION = "cook_consumption"
    MANUAL_ADJUST = "manual_adjust"
    EXPIRED = "expired"


class ForecastTarget(StrEnum):
    WALK_IN = "walk_in"
    PREORDER_SAME_DAY = "preorder_same_day"


class ForecastMethod(StrEnum):
    CATBOOST_GLOBAL = "catboost_global"
    MOVING_AVG = "moving_avg"
    POISSON_MA = "poisson_ma"
    COLD_START = "cold_start"


class CookPlanStatus(StrEnum):
    RECOMMENDED = "recommended"
    APPROVED = "approved"


class ApprovedBy(StrEnum):
    MERCHANT = "merchant"
    AUTO_AGENT = "auto_agent"


class Batch(StrEnum):
    LUNCH = "lunch"
    DINNER = "dinner"


class PortionEventType(StrEnum):
    COOKED = "cooked"
    PREORDER_PICKUP = "preorder_pickup"
    NO_SHOW_RETURN = "no_show_return"
    WALK_IN_SALE = "walk_in_sale"
    GH_ALLOCATE = "gh_allocate"
    GH_RETURN = "gh_return"
    GH_PICKUP = "gh_pickup"
    COUNT_ADJUST = "count_adjust"
    DISCARD = "discard"


class CheckpointContext(StrEnum):
    AFTERNOON_16H = "afternoon_16h"
    END_OF_DAY = "end_of_day"


class CheckpointSource(StrEnum):
    MERCHANT_NL = "merchant_nl"
    MERCHANT_FORM = "merchant_form"
    AGENT = "agent"


class RecDecision(StrEnum):
    PENDING = "pending"
    PUBLISHED = "published"
    DECLINED = "declined"
    SUPERSEDED = "superseded"


class PriceLevel(StrEnum):
    L80 = "L80"
    L70 = "L70"
    L60 = "L60"


class OfferStatus(StrEnum):
    PUBLISHED = "published"
    SOLD_OUT = "sold_out"
    CANCELLED = "cancelled"
    CLOSED = "closed"


class ReservationStatus(StrEnum):
    HELD = "held"
    PICKED_UP = "picked_up"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class PaymentStatus(StrEnum):
    SIMULATED_PAID = "simulated_paid"
    SIMULATED_REFUNDED = "simulated_refunded"


class DayCloseStatus(StrEnum):
    PROVISIONAL = "provisional"
    FINAL = "final"


class AiRunStatus(StrEnum):
    OK = "ok"
    FALLBACK = "fallback"
    ERROR = "error"


class PickupOwner(StrEnum):
    PREORDER = "preorder"
    RESERVATION_GROUP = "reservation_group"


ALLERGENS: frozenset[str] = frozenset({"dau_phong", "hai_san", "sua", "trung", "gluten", "dau_nanh"})
