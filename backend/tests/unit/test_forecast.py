"""D1 / D2 forecasts (SYSTEM_DESIGN.md §7.5, §10.2) and INV-10 (no leakage)."""

from __future__ import annotations

import ast
import copy
import json
import math
from dataclasses import fields
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from app.ai import forecast as forecast_module
from app.ai import scenarios as scenarios_module
from app.ai.forecast import (
    DINNER_HOURS,
    LUNCH_HOURS,
    MOVING_AVG_VERSION,
    CalendarDay,
    ForecastModel,
    History,
    SalesRow,
    impute_batch_demand,
    impute_walk_in_label,
    price_factor,
    split_sold_by_batch,
)
from app.ai.scenarios import negbin_quantiles, poisson_quantiles
from app.ai.types import Quantiles
from app.domain.core import SERVICE_DATE
from app.domain.enums import ForecastMethod, ForecastTarget

REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = REPO_ROOT / "data"
MODELS_DIR = REPO_ROOT / "models"
FILES = ("menu_items", "merchants", "calendar_features", "sales_history", "hourly_profiles")
COM = {
    10: 0.06,
    11: 0.22,
    12: 0.24,
    13: 0.12,
    14: 0.04,
    15: 0.03,
    16: 0.05,
    17: 0.10,
    18: 0.08,
    19: 0.04,
    20: 0.02,
}

Raw = dict[str, list[dict[str, Any]]]


@pytest.fixture(scope="module")
def raw() -> Raw:
    if not (DATA_DIR / "sales_history.json").exists():
        pytest.skip("synthetic data not generated")
    return {name: json.loads((DATA_DIR / f"{name}.json").read_text(encoding="utf-8")) for name in FILES}


def make_history(raw: Raw) -> History:
    return History.from_records(
        menu_items=raw["menu_items"],
        merchants=raw["merchants"],
        calendar_features=raw["calendar_features"],
        sales_history=raw["sales_history"],
        hourly_profiles=raw["hourly_profiles"],
    )


@pytest.fixture(scope="module")
def history(raw: Raw) -> History:
    return make_history(raw)


@pytest.fixture(scope="module")
def model() -> ForecastModel:
    m = ForecastModel.load(MODELS_DIR)
    if not m.is_loaded:
        pytest.skip(f"trained model not available: {m.load_error}")
    return m


BASELINE = ForecastModel(None, None, load_error="test: baseline only")


# ----------------------------------------------------------------------------- censored demand
def test_d1_imputation_formula_per_batch() -> None:
    # lunch sold out during 12:00: ceil(10 × Σshare[10..15] / (Σshare[10..11] + ½share[12]))
    #   = ceil(10 × 0.71 / 0.40) = ceil(17.75) = 18
    assert impute_batch_demand(10, 12, LUNCH_HOURS, COM) == 18
    # dinner sold out during 19:00: ceil(9 × 0.29 / (0.23 + 0.02)) = ceil(10.44) = 11
    assert impute_batch_demand(9, 19, DINNER_HOURS, COM) == 11
    # capped at 3 × sold
    assert impute_batch_demand(10, 11, LUNCH_HOURS, COM) == 30
    # sold out in the first hour of the batch: only half an hour observed → cap
    assert impute_batch_demand(4, 16, DINNER_HOURS, COM) == 12
    # no stock-out → observed sales
    assert impute_batch_demand(7, None, LUNCH_HOURS, COM) == 7
    # no float noise: 100 × 0.29 / 0.29 must stay 100 (not 101)
    shares = {16: 0.05, 17: 0.10, 18: 0.08, 19: 0.04, 20: 0.02}
    assert impute_batch_demand(100, 20, DINNER_HOURS, {**shares, 20: 0.0}) == 100
    with pytest.raises(ValueError):
        impute_batch_demand(5, 17, LUNCH_HOURS, COM)


def test_d1_label_keeps_sales_on_days_without_stockout() -> None:
    row = SalesRow("I", date(2026, 12, 1), "walk_in", 23)
    assert impute_walk_in_label(row, COM) == forecast_module.DayLabel(23, imputed=False, stockout=False)


def test_d1_label_sums_two_reestimated_batches_and_is_flagged() -> None:
    row = SalesRow(
        "I", date(2026, 12, 1), "walk_in", 19, stockout_hour_lunch=12, qty_sold_lunch=10, qty_sold_dinner=9
    )
    lab = impute_walk_in_label(row, COM)
    assert lab.label == 18 + 9
    assert lab.imputed and lab.stockout
    both = SalesRow("I", date(2026, 12, 1), "walk_in", 19, 12, 19, qty_sold_lunch=10, qty_sold_dinner=9)
    assert impute_walk_in_label(both, COM).label == 18 + 11


def test_d1_split_of_daily_sales_into_batches_when_not_recorded() -> None:
    lunch, dinner = split_sold_by_batch(41, 12, None, COM)
    assert lunch + dinner == 41
    # observed shares: lunch 0.06 + 0.22 + ½·0.24 = 0.40, dinner 0.29 → lunch = round(41 × 0.40/0.69) = 24
    assert (lunch, dinner) == (24, 17)
    assert split_sold_by_batch(0, 12, 18, COM) == (0, 0)
    row = SalesRow("I", date(2026, 12, 1), "walk_in", 41, stockout_hour_lunch=12)
    assert impute_walk_in_label(row, COM).label == impute_batch_demand(24, 12, LUNCH_HOURS, COM) + 17


# ----------------------------------------------------------------------------- INV-10
def _perturb_from(raw: Raw, first_bad_day: date) -> Raw:
    """Copy of the data with every sales row dated ≥ first_bad_day changed, plus extra future rows."""
    out = copy.deepcopy(raw)
    rows = out["sales_history"]
    for r in rows:
        if date.fromisoformat(r["date"]) >= first_bad_day:
            r["qty_sold"] = r["qty_sold"] * 3 + 7
            if r["channel"] == "walk_in":
                r["stockout_hour_lunch"] = 11 if r["stockout_hour_lunch"] is None else None
                r["stockout_hour_dinner"] = 17
    present = {(r["item_id"], r["date"], r["channel"]) for r in rows}
    for item in raw["menu_items"]:
        for k in range(4):  # T−1, T, T+1, T+2 when they are not in the data yet
            day = (first_bad_day + timedelta(days=k)).isoformat()
            for ch in ("walk_in", "preorder_meal_plan", "preorder_same_day"):
                if (item["item_id"], day, ch) not in present:
                    rows.append({"item_id": item["item_id"], "date": day, "channel": ch, "qty_sold": 500})
    return out


@pytest.mark.parametrize("target", [SERVICE_DATE, date(2026, 11, 20)])
def test_inv10_no_leakage_rows_dated_after_t_minus_2_do_not_change_forecasts(raw: Raw, target: date) -> None:
    clean = make_history(raw)
    dirty = make_history(_perturb_from(raw, target - timedelta(days=1)))
    items = sorted(clean.items)
    locked = {i: 3 for i in items}
    for item_id in items:
        assert clean.features(item_id, target, 3) == pytest.approx(
            dirty.features(item_id, target, 3), nan_ok=True
        )
        assert clean.cold_start_mean(item_id, target) == dirty.cold_start_mean(item_id, target)
    loaded = ForecastModel.load(MODELS_DIR)
    for fm in (BASELINE, loaded):
        a, _ = fm.forecast_walk_in(clean, items, target, preorder_locked=locked)
        b, _ = fm.forecast_walk_in(dirty, items, target, preorder_locked=locked)
        assert a == b
        assert all(r.data_until_date == target - timedelta(days=2) for r in a.values())
    assert (
        forecast_module.forecast_same_day(clean, items, target)[0]
        == forecast_module.forecast_same_day(dirty, items, target)[0]
    )


def test_inv10_leakage_test_is_not_vacuous_row_at_t_minus_2_is_used(raw: Raw) -> None:
    clean = make_history(raw)
    dirty = make_history(_perturb_from(raw, SERVICE_DATE - timedelta(days=2)))
    assert (
        clean.features("I0101", SERVICE_DATE, 0)["lag_2"] != dirty.features("I0101", SERVICE_DATE, 0)["lag_2"]
    )
    assert clean.same_day_mean("I0101", SERVICE_DATE) != dirty.same_day_mean("I0101", SERVICE_DATE)


def test_inv10_actual_rain_is_never_read_only_rain_forecast(raw: Raw, history: History) -> None:
    assert "rain" not in {f.name for f in fields(CalendarDay)}
    flipped = copy.deepcopy(raw)
    for c in flipped["calendar_features"]:
        c["rain"] = not c["rain"]
    other = make_history(flipped)
    for item_id in ("I0101", "I0405", "I0703"):
        for target in (SERVICE_DATE, date(2026, 11, 3)):
            assert history.features(item_id, target, 2) == pytest.approx(
                other.features(item_id, target, 2), nan_ok=True
            )
    a, _ = BASELINE.forecast_walk_in(history, sorted(history.items), SERVICE_DATE)
    b, _ = BASELINE.forecast_walk_in(other, sorted(other.items), SERVICE_DATE)
    assert a == b
    # rain_forecast itself is a feature
    forecast_flipped = copy.deepcopy(raw)
    for c in forecast_flipped["calendar_features"]:
        c["rain_forecast"] = not c["rain_forecast"]
    third = make_history(forecast_flipped)
    assert (
        history.features("I0101", SERVICE_DATE, 2)["rain_forecast"]
        != third.features("I0101", SERVICE_DATE, 2)["rain_forecast"]
    )


def _identifiers_and_strings(path: Path) -> tuple[set[str], set[str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    strings: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            strings.add(node.value)
    return names, strings


def test_inv10_forecast_code_never_references_truth_or_actual_rain() -> None:
    paths = [
        Path(forecast_module.__file__),
        Path(scenarios_module.__file__),
        REPO_ROOT / "scripts" / "train_forecast.py",
    ]
    for path in paths:
        names, strings = _identifiers_and_strings(path)
        assert "rain" not in names, path
        assert "rain" not in strings, path
        assert not any(s.startswith("sim_truth") for s in strings), path
        assert not any("sim_truth" in n for n in names), path


# ----------------------------------------------------------------------------- D1 methods
def test_d1_catboost_forecast_for_service_day(model: ForecastModel, history: History) -> None:
    items = sorted(history.items)
    results, meta = model.forecast_walk_in(history, items, SERVICE_DATE)
    assert set(results) == set(items)
    for r in results.values():
        q = r.quantiles
        assert 0 <= q.p10 <= q.p50 <= q.p75 <= q.p90
        assert r.target == ForecastTarget.WALK_IN
        assert r.data_until_date == date(2026, 12, 8)
        assert r.method == model.selected_method
    assert meta.module == "D1"
    assert meta.model_version == model.model_version
    if model.selected_method == ForecastMethod.CATBOOST_GLOBAL:
        assert meta.status == "ok" and not meta.fallback_used
        assert all(r.model_version == model.model_version for r in results.values())


def test_d1_model_manifest_records_versions_and_cutoff(model: ForecastModel) -> None:
    m = model.manifest
    data_manifest = json.loads((DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert m["dataset_version"] == data_manifest["dataset_version"]
    assert m["trained_until_date"] <= (SERVICE_DATE - timedelta(days=2)).isoformat()
    assert m["quantile_levels"] == [0.1, 0.5, 0.75, 0.9]
    assert m["params"]["thread_count"] == 2
    assert {"catboost_global", "moving_avg"} <= set(m["metrics"])
    assert len(model.model_version) <= 64  # forecasts.model_version is String(64)


def test_d1_moving_avg_uses_days_t8_to_t2_and_negbin_quantiles(history: History) -> None:
    res = BASELINE.forecast_walk_in_item(history, "I0101", SERVICE_DATE)
    labels = [history.walk_label("I0101", SERVICE_DATE, k) for k in range(2, 9)]
    assert None not in labels
    mean = sum(x for x in labels if x is not None) / 7
    assert res.method == ForecastMethod.MOVING_AVG
    assert res.model_version == MOVING_AVG_VERSION
    assert res.mean == pytest.approx(mean)
    assert res.quantiles == negbin_quantiles(mean)


def test_d1_missing_model_falls_back_to_moving_avg(tmp_path: Path, history: History) -> None:
    fm = ForecastModel.load(tmp_path)
    assert not fm.is_loaded and fm.load_error
    results, meta = fm.forecast_walk_in(history, ["I0101", "I0201"], SERVICE_DATE)
    assert {r.method for r in results.values()} == {ForecastMethod.MOVING_AVG}
    assert meta.status == "fallback" and meta.fallback_used
    assert meta.notes


def _keep_last_days(raw: Raw, item_id: str, n_days: int) -> History:
    short = copy.deepcopy(raw)
    first_kept = SERVICE_DATE - timedelta(days=2 + n_days - 1)
    short["sales_history"] = [
        r
        for r in short["sales_history"]
        if r["item_id"] != item_id or date.fromisoformat(r["date"]) >= first_kept
    ]
    return make_history(short)


def test_d1_cold_start_for_items_with_less_than_14_days(raw: Raw) -> None:
    h = _keep_last_days(raw, "I0301", 13)  # T−14 … T−2
    assert h.history_days("I0301", SERVICE_DATE) == 13
    res = BASELINE.forecast_walk_in_item(h, "I0301", SERVICE_DATE)
    assert res.method == ForecastMethod.COLD_START
    peers = [i for i, it in h.items.items() if it.category == "com" and i != "I0301"]
    peer_mean = sum(h.moving_average(i, SERVICE_DATE) or 0.0 for i in peers) / len(peers)
    caps = {m.merchant_id: m.daily_cook_capacity for m in h.merchants.values() if m.category == "com"}
    expected = peer_mean * caps["M03"] / (sum(caps.values()) / len(caps))
    assert res.mean == pytest.approx(expected)
    assert res.quantiles == negbin_quantiles(expected)
    # 14 days is enough for the regular method
    h14 = _keep_last_days(raw, "I0301", 14)
    assert h14.history_days("I0301", SERVICE_DATE) == 14
    assert BASELINE.forecast_walk_in_item(h14, "I0301", SERVICE_DATE).method == ForecastMethod.MOVING_AVG


def test_d1_price_change_scales_quantiles_by_phi_and_rounds_down(history: History) -> None:
    base = BASELINE.forecast_walk_in_item(history, "I0101", SERVICE_DATE)
    same = BASELINE.forecast_walk_in_item(history, "I0101", SERVICE_DATE, list_price_vnd=40000)
    assert same == base
    dearer = BASELINE.forecast_walk_in_item(history, "I0101", SERVICE_DATE, list_price_vnd=50000)
    phi = price_factor(50000, 40000)
    assert phi == pytest.approx(1.25**-1.2)
    q = base.quantiles
    assert dearer.quantiles == Quantiles(*(math.floor(v * phi) for v in (q.p10, q.p50, q.p75, q.p90)))
    assert any("giá" in n for n in dearer.notes)
    cheaper = BASELINE.forecast_walk_in_item(history, "I0101", SERVICE_DATE, list_price_vnd=32000)
    assert cheaper.quantiles.p50 >= base.quantiles.p50


def test_d1_price_change_does_not_change_model_features(model: ForecastModel, history: History) -> None:
    base = model.forecast_walk_in_item(history, "I0201", SERVICE_DATE)
    dearer = model.forecast_walk_in_item(history, "I0201", SERVICE_DATE, list_price_vnd=54000)
    phi = price_factor(54000, 45000)
    q = base.quantiles
    assert dearer.quantiles == Quantiles(*(math.floor(v * phi) for v in (q.p10, q.p50, q.p75, q.p90)))


# ----------------------------------------------------------------------------- D2
def test_d2_poisson_of_same_day_mean_over_t8_to_t2(history: History) -> None:
    results, meta = forecast_module.forecast_same_day(history, ["I0101", "I0701"], SERVICE_DATE)
    for item_id, r in results.items():
        counts = [history.same_day_count(item_id, SERVICE_DATE - timedelta(days=k)) for k in range(2, 9)]
        nu = sum(c for c in counts if c is not None) / 7
        assert r.mean == pytest.approx(nu)
        assert r.quantiles == poisson_quantiles(nu)
        assert r.method == ForecastMethod.POISSON_MA
        assert r.target == ForecastTarget.PREORDER_SAME_DAY
    assert meta.module == "D2"


def test_d2_item_without_same_day_history_has_zero_quantiles(history: History) -> None:
    early = date(2026, 9, 1)  # before pre-orders were launched in the synthetic history
    res = forecast_module.forecast_same_day(history, ["I0101"], early)[0]["I0101"]
    assert res.quantiles == Quantiles(0, 0, 0, 0)
    assert res.notes
