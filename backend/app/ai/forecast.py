"""D1 (walk-in demand of day T) and D2 (same-day pre-orders of day T) — SYSTEM_DESIGN.md §7.5, §10.2.

Data contract (INV-10, no leakage):

* The forecast for day T runs at T−1 19:00, so it reads **sales data dated ≤ T−2 only**
  (``data_until_date = T − 2``). Every accessor of :class:`History` takes the target date and filters
  by that cut-off itself; callers cannot widen it.
* Calendar features come from :class:`CalendarDay`, which carries the fixed calendar fields and
  ``rain_forecast`` only — it has no field for the observed weather, so it cannot be read by mistake.
  The simulator's hidden demand table is never loaded by this module.
* ``preorder_locked_T`` (pre-orders locked at T−1 19:00) is passed in explicitly by the caller.

Censored demand (§7.5): a day on which a batch sold out is not dropped; its label is re-estimated per
batch with the hourly shares of the item's category (``label_imputed = true``).

Methods (``forecasts.method``): ``catboost_global`` (one MultiQuantile model for all merchants),
``moving_avg`` (7 days T−8…T−2) and ``cold_start`` (< 14 days of data) — the last two give a mean whose
quantiles come from ``NegBin(mean, dispersion 5)`` — and ``poisson_ma`` for D2.
If the session's list price differs from ``p_ref`` all walk-in quantiles are multiplied by
``φ = (p / p_ref)^(−1.2)`` and rounded down (§10.2).
"""

from __future__ import annotations

import json
import math
import time
from bisect import bisect_right
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

from app.ai.scenarios import (
    QUANTILE_LEVELS,
    monotone_quantiles,
    negbin_quantiles,
    poisson_quantiles,
)
from app.ai.types import Quantiles, RunMeta
from app.domain.core import round_half_up
from app.domain.enums import AiRunStatus, ForecastMethod, ForecastTarget, SalesChannel

# ----------------------------------------------------------------------------- constants
DATA_LAG_DAYS = 2  # forecast at T−1 19:00 uses data up to the end of T−2
MIN_HISTORY_DAYS = 14  # fewer days of walk-in data → cold_start
MA_WINDOW_DAYS = 7  # moving_avg and D2 window: T−8 … T−2
PRICE_ELASTICITY = -1.2  # φ = (p / p_ref)^(−1.2), same assumption as the simulator (§10.2)
LUNCH_HOURS: tuple[int, ...] = tuple(range(10, 16))
DINNER_HOURS: tuple[int, ...] = tuple(range(16, 21))
IMPUTE_CAP_FACTOR = 3  # imputed batch demand ≤ 3 × sold in that batch
# §7.5 denominator: hours before the stock-out hour plus half of the stock-out hour (sold out mid-hour).
STOCKOUT_HOUR_OBSERVED_WEIGHT = 0.5
# sales_history keeps one walk-in total per day; when the per-batch split is not recorded it is
# estimated from the expected observed share of each batch, counting half of the stock-out hour.
SPLIT_STOCKOUT_HOUR_WEIGHT = 0.5

CAT_FEATURES: tuple[str, ...] = ("merchant_id", "item_id", "category")
NUM_FEATURES: tuple[str, ...] = (
    "dow",
    "is_weekend",
    "is_holiday",
    "rain_forecast",
    "list_price",
    "lag_2",
    "lag_7",
    "lag_14",
    "rmean_7",
    "rmean_28",
    "rstd_7",
    "stockout_rate_14",
    "preorder_locked_T",
)
FEATURE_NAMES: tuple[str, ...] = CAT_FEATURES + NUM_FEATURES

MODEL_FILE = "forecast.cbm"
MANIFEST_FILE = "forecast_manifest.json"
MOVING_AVG_VERSION = "moving_avg7-negbin5-v1"
COLD_START_VERSION = "cold_start-negbin5-v1"
SAME_DAY_VERSION = "poisson_ma7-v1"
NO_MODEL_VERSION = "none"

FeatureValue = str | float


# ----------------------------------------------------------------------------- input records
def _as_date(value: object) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _opt_int(value: object) -> int | None:
    return None if value is None else int(str(value))


@dataclass(frozen=True)
class SalesRow:
    """One observed ``sales_history`` row (adapter ``SalesHistorySource``)."""

    item_id: str
    date: date
    channel: str  # SalesChannel value
    qty_sold: int
    stockout_hour_lunch: int | None = None  # 10–15, hour of the last sale of a sold-out lunch batch
    stockout_hour_dinner: int | None = None  # 16–20
    qty_sold_lunch: int | None = None  # optional per-batch split (not in the synthetic data)
    qty_sold_dinner: int | None = None

    @classmethod
    def from_dict(cls, row: Mapping[str, Any]) -> SalesRow:
        return cls(
            item_id=str(row["item_id"]),
            date=_as_date(row["date"]),
            channel=str(row["channel"]),
            qty_sold=int(row["qty_sold"]),
            stockout_hour_lunch=_opt_int(row.get("stockout_hour_lunch")),
            stockout_hour_dinner=_opt_int(row.get("stockout_hour_dinner")),
            qty_sold_lunch=_opt_int(row.get("qty_sold_lunch")),
            qty_sold_dinner=_opt_int(row.get("qty_sold_dinner")),
        )


@dataclass(frozen=True)
class ItemInfo:
    item_id: str
    merchant_id: str
    category: str  # menu_items.category (cold start, hourly shares)
    ref_price_vnd: int  # p_ref = default_list_price_vnd: the price of every historical sale

    @classmethod
    def from_dict(cls, row: Mapping[str, Any]) -> ItemInfo:
        return cls(
            item_id=str(row["item_id"]),
            merchant_id=str(row["merchant_id"]),
            category=str(row["category"]),
            ref_price_vnd=int(row["default_list_price_vnd"]),
        )


@dataclass(frozen=True)
class MerchantInfo:
    merchant_id: str
    category: str
    daily_cook_capacity: int

    @classmethod
    def from_dict(cls, row: Mapping[str, Any]) -> MerchantInfo:
        return cls(
            merchant_id=str(row["merchant_id"]),
            category=str(row["category"]),
            daily_cook_capacity=int(row["daily_cook_capacity"]),
        )


@dataclass(frozen=True)
class CalendarDay:
    """The calendar fields a forecast may use (INV-10). Deliberately has no observed-weather field."""

    date: date
    dow: int
    is_weekend: bool
    is_holiday: bool
    rain_forecast: bool  # forecast available at T−1 19:00

    @classmethod
    def from_dict(cls, row: Mapping[str, Any]) -> CalendarDay:
        return cls(
            date=_as_date(row["date"]),
            dow=int(row["dow"]),
            is_weekend=bool(row["is_weekend"]),
            is_holiday=bool(row["is_holiday"]),
            rain_forecast=bool(row["rain_forecast"]),
        )


@dataclass(frozen=True)
class DayLabel:
    """D1 training label of one (item, day): walk-in demand, re-estimated on sold-out days."""

    label: int
    imputed: bool  # label_imputed
    stockout: bool


@dataclass(frozen=True)
class ForecastResult:
    """One ``forecasts`` row: ``{item_id, target_date, p10…p90, method, model_version}``."""

    item_id: str
    target_date: date
    target: ForecastTarget
    quantiles: Quantiles
    method: ForecastMethod
    model_version: str
    data_until_date: date
    mean: float | None = None  # m (fallback methods) or ν (D2); None for the CatBoost model
    notes: tuple[str, ...] = ()


# ----------------------------------------------------------------------------- censored demand
def _share(shares: Mapping[int, float], hour: int) -> float:
    return float(shares.get(hour, 0.0))


def impute_batch_demand(
    sold: int, stockout_hour: int | None, batch_hours: Sequence[int], shares: Mapping[int, float]
) -> int:
    """§7.5 per-batch re-estimation of a sold-out batch.

    ``ceil(sold × Σ_{h' ∈ batch} share[h'] / Σ_{h' ∈ batch, h' < h} share[h'])``, capped at ``3 × sold``;
    a batch that did not sell out keeps its observed sales.
    """
    if sold < 0:
        raise ValueError("sold must be >= 0")
    if stockout_hour is None:
        return sold
    if stockout_hour not in batch_hours:
        raise ValueError(f"stock-out hour {stockout_hour} is outside the batch hours {tuple(batch_hours)}")
    cap = IMPUTE_CAP_FACTOR * sold
    batch_share = sum(_share(shares, h) for h in batch_hours)
    observed = sum(_share(shares, h) for h in batch_hours if h < stockout_hour)
    observed += STOCKOUT_HOUR_OBSERVED_WEIGHT * _share(shares, stockout_hour)
    if observed <= 0.0:
        return cap
    # round(…, 9) keeps float noise (e.g. 10.000000000000002) from adding a portion
    return min(math.ceil(round(sold * batch_share / observed, 9)), cap)


def _observed_fraction(
    stockout_hour: int | None, batch_hours: Sequence[int], shares: Mapping[int, float]
) -> float:
    if stockout_hour is None:
        return sum(_share(shares, h) for h in batch_hours)
    before = sum(_share(shares, h) for h in batch_hours if h < stockout_hour)
    return before + SPLIT_STOCKOUT_HOUR_WEIGHT * _share(shares, stockout_hour)


def split_sold_by_batch(
    sold: int, stockout_hour_lunch: int | None, stockout_hour_dinner: int | None, shares: Mapping[int, float]
) -> tuple[int, int]:
    """Estimate (lunch, dinner) walk-in sales from the daily total when the split is not recorded."""
    lunch = _observed_fraction(stockout_hour_lunch, LUNCH_HOURS, shares)
    dinner = _observed_fraction(stockout_hour_dinner, DINNER_HOURS, shares)
    if lunch + dinner <= 0.0:
        return sold, 0
    sold_lunch = min(sold, round_half_up(sold * lunch / (lunch + dinner)))
    return sold_lunch, sold - sold_lunch


def impute_walk_in_label(row: SalesRow, shares: Mapping[int, float]) -> DayLabel:
    """Daily D1 label = sum of the two (re-estimated) batches; observed sales on normal days."""
    if row.channel != SalesChannel.WALK_IN:
        raise ValueError("only walk_in rows carry a D1 label")
    h_lunch, h_dinner = row.stockout_hour_lunch, row.stockout_hour_dinner
    if h_lunch is None and h_dinner is None:
        return DayLabel(label=row.qty_sold, imputed=False, stockout=False)
    if row.qty_sold_lunch is not None and row.qty_sold_dinner is not None:
        sold_lunch, sold_dinner = row.qty_sold_lunch, row.qty_sold_dinner
    else:
        sold_lunch, sold_dinner = split_sold_by_batch(row.qty_sold, h_lunch, h_dinner, shares)
    label = impute_batch_demand(sold_lunch, h_lunch, LUNCH_HOURS, shares) + impute_batch_demand(
        sold_dinner, h_dinner, DINNER_HOURS, shares
    )
    return DayLabel(label=label, imputed=True, stockout=True)


# ----------------------------------------------------------------------------- history
def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def _pstdev(values: Sequence[float]) -> float:
    mu = _mean(values)
    return math.sqrt(sum((v - mu) ** 2 for v in values) / len(values))


def hourly_shares_from_rows(rows: Iterable[Mapping[str, Any]]) -> dict[str, dict[int, float]]:
    """``hourly_profiles`` rows → {category: {hour: share}}."""
    out: dict[str, dict[int, float]] = {}
    for r in rows:
        out.setdefault(str(r["category"]), {})[int(r["hour"])] = float(r["share"])
    return out


class History:
    """Read-only index of the observed history of one cluster.

    Every query takes the target date T and only looks at sales dated ≤ T − 2 (INV-10).
    """

    def __init__(
        self,
        items: Iterable[ItemInfo],
        merchants: Iterable[MerchantInfo],
        calendar: Iterable[CalendarDay],
        sales: Iterable[SalesRow],
        hourly_shares: Mapping[str, Mapping[int, float]],
    ) -> None:
        self.items: dict[str, ItemInfo] = {i.item_id: i for i in items}
        self.merchants: dict[str, MerchantInfo] = {m.merchant_id: m for m in merchants}
        self.calendar: dict[date, CalendarDay] = {c.date: c for c in calendar}
        self._walk: dict[str, dict[date, DayLabel]] = {i: {} for i in self.items}
        self._meal_plan: dict[str, dict[date, int]] = {i: {} for i in self.items}
        self._same_day: dict[str, dict[date, int]] = {i: {} for i in self.items}
        for row in sales:
            item = self.items.get(row.item_id)
            if item is None:
                raise ValueError(f"sales row for unknown item {row.item_id}")
            if row.qty_sold < 0:
                raise ValueError(f"negative qty_sold for {row.item_id} on {row.date}")
            if row.channel == SalesChannel.WALK_IN:
                shares = hourly_shares.get(item.category)
                if shares is None:
                    raise ValueError(f"no hourly profile for category {item.category}")
                self._put(self._walk[row.item_id], row, impute_walk_in_label(row, shares))
            elif row.channel == SalesChannel.PREORDER_MEAL_PLAN:
                self._put(self._meal_plan[row.item_id], row, row.qty_sold)
            elif row.channel == SalesChannel.PREORDER_SAME_DAY:
                self._put(self._same_day[row.item_id], row, row.qty_sold)
            # golden_hour (and unknown) channels are not used by D1/D2
        self._walk_dates: dict[str, list[date]] = {i: sorted(v) for i, v in self._walk.items()}

    @staticmethod
    def _put(series: dict[date, Any], row: SalesRow, value: object) -> None:
        if row.date in series:
            raise ValueError(f"duplicate {row.channel} row for {row.item_id} on {row.date}")
        series[row.date] = value

    # -- construction from the reference JSON files (data/) — only the fields a forecast may use
    @classmethod
    def from_records(
        cls,
        menu_items: Iterable[Mapping[str, Any]],
        merchants: Iterable[Mapping[str, Any]],
        calendar_features: Iterable[Mapping[str, Any]],
        sales_history: Iterable[Mapping[str, Any]],
        hourly_profiles: Iterable[Mapping[str, Any]],
    ) -> History:
        return cls(
            items=[ItemInfo.from_dict(r) for r in menu_items],
            merchants=[MerchantInfo.from_dict(r) for r in merchants],
            calendar=[CalendarDay.from_dict(r) for r in calendar_features],
            sales=[SalesRow.from_dict(r) for r in sales_history],
            hourly_shares=hourly_shares_from_rows(hourly_profiles),
        )

    @classmethod
    def from_json_dir(cls, data_dir: Path) -> History:
        def read(name: str) -> list[dict[str, Any]]:
            rows: list[dict[str, Any]] = json.loads((data_dir / f"{name}.json").read_text(encoding="utf-8"))
            return rows

        return cls.from_records(
            menu_items=read("menu_items"),
            merchants=read("merchants"),
            calendar_features=read("calendar_features"),
            sales_history=read("sales_history"),
            hourly_profiles=read("hourly_profiles"),
        )

    # -- cut-off
    @staticmethod
    def data_until(target_date: date) -> date:
        return target_date - timedelta(days=DATA_LAG_DAYS)

    def _item(self, item_id: str) -> ItemInfo:
        try:
            return self.items[item_id]
        except KeyError:
            raise KeyError(f"unknown item {item_id}") from None

    def history_days(self, item_id: str, target_date: date) -> int:
        """Number of days with walk-in data dated ≤ T − 2."""
        self._item(item_id)
        return bisect_right(self._walk_dates[item_id], self.data_until(target_date))

    def _walk_window(self, item_id: str, target_date: date, first_lag: int, last_lag: int) -> list[DayLabel]:
        """Labels of days T−last_lag … T−first_lag (inclusive), with first_lag ≥ DATA_LAG_DAYS."""
        if first_lag < DATA_LAG_DAYS:
            raise ValueError("windows must end at T−2 or earlier")
        series = self._walk[item_id]
        out: list[DayLabel] = []
        for lag in range(last_lag, first_lag - 1, -1):
            lab = series.get(target_date - timedelta(days=lag))
            if lab is not None:
                out.append(lab)
        return out

    def walk_label(self, item_id: str, target_date: date, lag: int) -> int | None:
        """Label of day T − lag (lag ≥ 2)."""
        window = self._walk_window(item_id, target_date, lag, lag)
        return window[0].label if window else None

    def moving_average(self, item_id: str, target_date: date) -> float | None:
        """``moving_avg``: mean walk-in label of days T−8 … T−2 (re-estimated on sold-out days)."""
        self._item(item_id)
        window = self._walk_window(item_id, target_date, DATA_LAG_DAYS, DATA_LAG_DAYS + MA_WINDOW_DAYS - 1)
        return _mean([lab.label for lab in window]) if window else None

    def same_day_mean(self, item_id: str, target_date: date) -> float | None:
        """D2 ``ν``: mean same-day pre-orders of days T−8 … T−2."""
        self._item(item_id)
        series = self._same_day[item_id]
        values = [
            series[d]
            for lag in range(DATA_LAG_DAYS, DATA_LAG_DAYS + MA_WINDOW_DAYS)
            if (d := target_date - timedelta(days=lag)) in series
        ]
        return _mean(values) if values else None

    def same_day_count(self, item_id: str, day: date) -> int | None:
        """Observed same-day pre-orders of ``day`` (evaluation only; forecasts use :meth:`same_day_mean`)."""
        return self._same_day[item_id].get(day)

    def meal_plan_count(self, item_id: str, day: date) -> int:
        """Meal-plan pre-orders of ``day`` (locked at day−1 19:00): the training value of
        ``preorder_locked_T``. At prediction time the caller passes the locked count instead."""
        return self._meal_plan[item_id].get(day, 0)

    def cold_start_mean(self, item_id: str, target_date: date) -> float:
        """``cold_start``: mean level of the cluster's items of the same ``menu_items.category``
        (their 7-day moving average) × (merchant capacity / mean capacity of same-type merchants)."""
        item = self._item(item_id)

        def levels(same_category: bool) -> list[float]:
            out: list[float] = []
            for other in self.items.values():
                if other.item_id == item_id or (same_category and other.category != item.category):
                    continue
                if self.history_days(other.item_id, target_date) < MIN_HISTORY_DAYS:
                    continue
                ma = self.moving_average(other.item_id, target_date)
                if ma is not None:
                    out.append(ma)
            return out

        peer_levels = levels(same_category=True) or levels(same_category=False)
        if not peer_levels:
            return 0.0
        ratio = 1.0
        merchant = self.merchants.get(item.merchant_id)
        if merchant is not None:
            same_type = [
                m.daily_cook_capacity for m in self.merchants.values() if m.category == merchant.category
            ]
            ratio = merchant.daily_cook_capacity / _mean(same_type)
        return _mean(peer_levels) * ratio

    # -- D1 features
    def features(self, item_id: str, target_date: date, preorder_locked: int) -> dict[str, FeatureValue]:
        """§7.5 feature vector for (item, T); sales windows end at T − 2."""
        item = self._item(item_id)
        cal = self.calendar.get(target_date)
        if cal is None:
            raise KeyError(f"no calendar features for {target_date}")
        if preorder_locked < 0:
            raise ValueError("preorder_locked must be >= 0")
        nan = math.nan

        def lag(k: int) -> float:
            v = self.walk_label(item_id, target_date, k)
            return nan if v is None else float(v)

        w7 = [float(x.label) for x in self._walk_window(item_id, target_date, 2, 8)]
        w28 = [float(x.label) for x in self._walk_window(item_id, target_date, 2, 29)]
        so14 = [1.0 if x.stockout else 0.0 for x in self._walk_window(item_id, target_date, 2, 15)]
        return {
            "merchant_id": item.merchant_id,
            "item_id": item.item_id,
            "category": item.category,
            "dow": float(cal.dow),
            "is_weekend": float(cal.is_weekend),
            "is_holiday": float(cal.is_holiday),
            "rain_forecast": float(cal.rain_forecast),
            # history is observed at p_ref only; a different session price is handled by φ
            "list_price": float(item.ref_price_vnd),
            "lag_2": lag(2),
            "lag_7": lag(7),
            "lag_14": lag(14),
            "rmean_7": _mean(w7) if w7 else nan,
            "rmean_28": _mean(w28) if w28 else nan,
            "rstd_7": _pstdev(w7) if w7 else nan,
            "stockout_rate_14": _mean(so14) if so14 else nan,
            "preorder_locked_T": float(preorder_locked),
        }

    def training_examples(self) -> Iterator[tuple[str, date, dict[str, FeatureValue], DayLabel]]:
        """(item_id, date, features, label) for every day with ≥ 14 days of earlier data (T − 2 rule)."""
        for item_id in sorted(self.items):
            for day in self._walk_dates[item_id]:
                if day not in self.calendar or self.history_days(item_id, day) < MIN_HISTORY_DAYS:
                    continue
                feats = self.features(item_id, day, self.meal_plan_count(item_id, day))
                yield item_id, day, feats, self._walk[item_id][day]


def feature_vector(features: Mapping[str, FeatureValue]) -> list[FeatureValue]:
    return [features[name] for name in FEATURE_NAMES]


# ----------------------------------------------------------------------------- price adjustment
def price_factor(list_price_vnd: int, ref_price_vnd: int) -> float:
    """φ = (p / p_ref)^(−1.2) (§10.2)."""
    if list_price_vnd <= 0 or ref_price_vnd <= 0:
        raise ValueError("prices must be > 0")
    return float((list_price_vnd / ref_price_vnd) ** PRICE_ELASTICITY)


def scale_quantiles(q: Quantiles, phi: float) -> Quantiles:
    """Multiply every quantile by φ and round down (monotonicity is preserved)."""

    def f(v: int) -> int:
        return math.floor(v * phi + 1e-9)

    return Quantiles(p10=f(q.p10), p50=f(q.p50), p75=f(q.p75), p90=f(q.p90))


# ----------------------------------------------------------------------------- D1 model
class ForecastModel:
    """D1 forecaster: the global CatBoost MultiQuantile model plus its baselines.

    Load once per process (:func:`get_forecast_model`); a missing or unreadable model gives a
    fallback-only instance (``moving_avg``), recorded in ``RunMeta``.
    """

    def __init__(
        self, booster: Any | None, manifest: Mapping[str, Any] | None, load_error: str | None = None
    ) -> None:
        self._booster = booster
        self._manifest: dict[str, Any] = dict(manifest or {})
        self.load_error = load_error

    @classmethod
    def load(cls, models_dir: Path) -> ForecastModel:
        model_path, manifest_path = models_dir / MODEL_FILE, models_dir / MANIFEST_FILE
        try:
            manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
            if tuple(manifest.get("feature_names", ())) != FEATURE_NAMES:
                raise ValueError("feature names of the trained model differ from this code")
            from catboost import CatBoostRegressor

            booster = CatBoostRegressor()
            booster.load_model(str(model_path))
        except Exception as exc:  # any load failure → documented fallback, never a crash
            return cls(None, None, load_error=f"{type(exc).__name__}: {exc}")
        return cls(booster, manifest)

    @property
    def is_loaded(self) -> bool:
        return self._booster is not None

    @property
    def manifest(self) -> dict[str, Any]:
        return dict(self._manifest)

    @property
    def model_version(self) -> str:
        return (
            str(self._manifest.get("model_version", NO_MODEL_VERSION)) if self.is_loaded else NO_MODEL_VERSION
        )

    @property
    def selected_method(self) -> ForecastMethod:
        """Method chosen on the held-out test split (CatBoost only if it beat the baseline)."""
        if not self.is_loaded:
            return ForecastMethod.MOVING_AVG
        return ForecastMethod(self._manifest.get("selected_method", ForecastMethod.CATBOOST_GLOBAL))

    def predict_raw(self, rows: Sequence[Sequence[FeatureValue]]) -> list[list[float]]:
        """Raw CatBoost output (one row of 4 quantiles per input row, unsorted, unrounded)."""
        if self._booster is None:
            raise RuntimeError("no CatBoost model loaded")
        pred = self._booster.predict([list(r) for r in rows], thread_count=1)
        out: list[list[float]] = (
            np.asarray(pred, dtype=np.float64).reshape(len(rows), len(QUANTILE_LEVELS)).tolist()
        )
        return out

    def forecast_walk_in(
        self,
        history: History,
        item_ids: Iterable[str],
        target_date: date,
        *,
        preorder_locked: Mapping[str, int] | None = None,
        list_prices: Mapping[str, int] | None = None,
    ) -> tuple[dict[str, ForecastResult], RunMeta]:
        """D1 for several items of day T (one CatBoost call). ``preorder_locked`` = pre-orders locked
        at T−1 19:00; ``list_prices`` = the session's list price (defaults to p_ref)."""
        started = time.perf_counter()
        locked = preorder_locked or {}
        prices = list_prices or {}
        until = History.data_until(target_date)
        results: dict[str, ForecastResult] = {}
        pending: list[str] = []
        rows: list[list[FeatureValue]] = []
        run_notes: list[str] = []
        status = AiRunStatus.OK
        if not self.is_loaded:
            status = AiRunStatus.FALLBACK
            run_notes.append(f"model unavailable ({self.load_error}); moving_avg used")
        elif self.selected_method != ForecastMethod.CATBOOST_GLOBAL:
            run_notes.append(
                f"selected_method={self.selected_method} (CatBoost did not beat it on the test split)"
            )
        use_model = self.selected_method == ForecastMethod.CATBOOST_GLOBAL
        if use_model and target_date not in history.calendar:
            use_model = False
            run_notes.append(f"no calendar features for {target_date}; moving_avg used")

        for item_id in item_ids:
            if history.history_days(item_id, target_date) < MIN_HISTORY_DAYS:
                results[item_id] = self._from_mean(
                    item_id,
                    target_date,
                    until,
                    ForecastMethod.COLD_START,
                    history.cold_start_mean(item_id, target_date),
                )
            elif use_model:
                pending.append(item_id)
                rows.append(
                    feature_vector(history.features(item_id, target_date, int(locked.get(item_id, 0))))
                )
            else:
                results[item_id] = self._moving_avg(history, item_id, target_date, until)

        if pending:
            try:
                raw = self.predict_raw(rows)
            except Exception as exc:  # pragma: no cover - defensive: a corrupt model must not stop the day
                status = AiRunStatus.FALLBACK
                run_notes.append(f"CatBoost prediction failed ({type(exc).__name__}); moving_avg used")
                for item_id in pending:
                    results[item_id] = self._moving_avg(history, item_id, target_date, until)
            else:
                for item_id, values in zip(pending, raw, strict=True):
                    results[item_id] = ForecastResult(
                        item_id=item_id,
                        target_date=target_date,
                        target=ForecastTarget.WALK_IN,
                        quantiles=monotone_quantiles(values),
                        method=ForecastMethod.CATBOOST_GLOBAL,
                        model_version=self.model_version,
                        data_until_date=until,
                    )

        for item_id, res in list(results.items()):
            results[item_id] = _apply_price(res, history.items[item_id], prices.get(item_id))

        fallback_used = any(r.method != ForecastMethod.CATBOOST_GLOBAL for r in results.values())
        if fallback_used and status == AiRunStatus.OK:
            status = AiRunStatus.FALLBACK
        meta = RunMeta(
            module="D1",
            model_version=self.model_version,
            status=str(status),
            latency_ms=round_half_up((time.perf_counter() - started) * 1000.0),
            fallback_used=fallback_used,
            notes=tuple(run_notes),
        )
        return results, meta

    def forecast_walk_in_item(
        self,
        history: History,
        item_id: str,
        target_date: date,
        *,
        preorder_locked: int = 0,
        list_price_vnd: int | None = None,
    ) -> ForecastResult:
        prices = {} if list_price_vnd is None else {item_id: list_price_vnd}
        results, _ = self.forecast_walk_in(
            history, [item_id], target_date, preorder_locked={item_id: preorder_locked}, list_prices=prices
        )
        return results[item_id]

    def _moving_avg(self, history: History, item_id: str, target_date: date, until: date) -> ForecastResult:
        m = history.moving_average(item_id, target_date)
        if m is None:  # ≥ 14 days of data but none in T−8…T−2 (data gap)
            return self._from_mean(
                item_id,
                target_date,
                until,
                ForecastMethod.COLD_START,
                history.cold_start_mean(item_id, target_date),
                ("no walk-in data in T-8..T-2",),
            )
        return self._from_mean(item_id, target_date, until, ForecastMethod.MOVING_AVG, m)

    @staticmethod
    def _from_mean(
        item_id: str,
        target_date: date,
        until: date,
        method: ForecastMethod,
        mean: float,
        notes: tuple[str, ...] = (),
    ) -> ForecastResult:
        return ForecastResult(
            item_id=item_id,
            target_date=target_date,
            target=ForecastTarget.WALK_IN,
            quantiles=negbin_quantiles(mean),
            method=method,
            model_version=MOVING_AVG_VERSION if method == ForecastMethod.MOVING_AVG else COLD_START_VERSION,
            data_until_date=until,
            mean=mean,
            notes=notes,
        )


def _apply_price(res: ForecastResult, item: ItemInfo, list_price_vnd: int | None) -> ForecastResult:
    if list_price_vnd is None or list_price_vnd == item.ref_price_vnd:
        return res
    phi = price_factor(list_price_vnd, item.ref_price_vnd)
    return ForecastResult(
        item_id=res.item_id,
        target_date=res.target_date,
        target=res.target,
        quantiles=scale_quantiles(res.quantiles, phi),
        method=res.method,
        model_version=res.model_version,
        data_until_date=res.data_until_date,
        mean=None if res.mean is None else res.mean * phi,
        notes=(*res.notes, f"điều chỉnh theo giá, giả định (φ={phi:.3f})"),
    )


@lru_cache(maxsize=4)
def _cached_model(models_dir: str) -> ForecastModel:
    return ForecastModel.load(Path(models_dir))


def get_forecast_model(models_dir: Path) -> ForecastModel:
    """Process-wide D1 model (loaded once per directory)."""
    return _cached_model(str(models_dir.resolve()))


# ----------------------------------------------------------------------------- D2
def forecast_same_day(
    history: History, item_ids: Iterable[str], target_date: date
) -> tuple[dict[str, ForecastResult], RunMeta]:
    """D2: ``ν = mean same-day pre-orders of T−8…T−2``; quantiles of ``Poisson(ν)`` (method poisson_ma).

    An item without same-day history gets ``ν = 0`` (all quantiles 0) and a note.
    """
    started = time.perf_counter()
    until = History.data_until(target_date)
    results: dict[str, ForecastResult] = {}
    for item_id in item_ids:
        nu = history.same_day_mean(item_id, target_date)
        results[item_id] = ForecastResult(
            item_id=item_id,
            target_date=target_date,
            target=ForecastTarget.PREORDER_SAME_DAY,
            quantiles=poisson_quantiles(nu or 0.0),
            method=ForecastMethod.POISSON_MA,
            model_version=SAME_DAY_VERSION,
            data_until_date=until,
            mean=nu or 0.0,
            notes=() if nu is not None else ("no same-day history in T-8..T-2: nu = 0",),
        )
    meta = RunMeta(
        module="D2",
        model_version=SAME_DAY_VERSION,
        status=str(AiRunStatus.OK),
        latency_ms=round_half_up((time.perf_counter() - started) * 1000.0),
    )
    return results, meta
