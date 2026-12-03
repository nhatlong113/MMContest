"""Train and evaluate the D1 walk-in forecaster (SYSTEM_DESIGN.md §7.5).

* Training table: one row per (item, day) with ≥ 14 days of earlier data; labels re-estimated on
  sold-out days (``label_imputed``); features from ``app.ai.forecast.History.features`` — the same code
  the API uses, so there is no train/serve skew and every window ends at day − 2 (INV-10).
* Time-ordered split by date: train 70 % · validation 15 % · test 15 % (no shuffling).
* CatBoost ``MultiQuantile:alpha=0.1,0.5,0.75,0.9`` (CPU, 2 threads, fixed seed), early-stopped on the
  validation split, evaluated on the test split against the ``moving_avg`` baseline (NegBin quantiles).
* The deployed model is refit on all rows with the early-stopped number of trees. If CatBoost does not
  beat the baseline on test P50 MAE, the manifest selects ``moving_avg`` and ``predict`` follows it.

All data are synthetic; metrics are measured on synthetic data (labels of sold-out days are estimates).
Run:  cd backend && uv run python ../scripts/train_forecast.py
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from catboost import CatBoostRegressor, Pool

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.ai.forecast import (  # noqa: E402
    CAT_FEATURES,
    FEATURE_NAMES,
    MANIFEST_FILE,
    MODEL_FILE,
    History,
    get_forecast_model,
)
from app.ai.scenarios import (  # noqa: E402
    QUANTILE_LEVELS,
    monotone_quantiles,
    negbin_quantiles,
    poisson_quantiles,
)
from app.ai.types import Quantiles  # noqa: E402
from app.domain.core import SERVICE_DATE  # noqa: E402

DATA_DIR = ROOT / "data"
MODELS_DIR = ROOT / "models"
SEED = 20261210
SPLIT = (0.70, 0.15, 0.15)
LOSS = "MultiQuantile:alpha=" + ",".join(str(a) for a in QUANTILE_LEVELS)
PARAMS: dict[str, Any] = {
    "loss_function": LOSS,
    "eval_metric": LOSS,
    "iterations": 1500,
    "learning_rate": 0.03,
    "depth": 5,
    "l2_leaf_reg": 5.0,
    "random_seed": SEED,
    "thread_count": 2,
    "od_type": "Iter",
    "od_wait": 150,
    "allow_writing_files": False,
    "verbose": False,
}


# ----------------------------------------------------------------------------- table
def build_table(history: History) -> pd.DataFrame:
    records = []
    for item_id, day, feats, lab in history.training_examples():
        records.append(
            {**feats, "date": day, "label": lab.label, "label_imputed": lab.imputed, "_item": item_id}
        )
    return pd.DataFrame.from_records(records)


def time_split(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    dates = sorted(df["date"].unique())
    n_train = int(len(dates) * SPLIT[0])
    n_val = int(len(dates) * SPLIT[1])
    train_dates = set(dates[:n_train])
    val_dates = set(dates[n_train : n_train + n_val])
    test_dates = set(dates[n_train + n_val :])
    return (
        df[df["date"].isin(train_dates)],
        df[df["date"].isin(val_dates)],
        df[df["date"].isin(test_dates)],
    )


def pool(df: pd.DataFrame, with_label: bool = True) -> Pool:
    x = df[list(FEATURE_NAMES)]
    return Pool(x, label=df["label"].astype(float) if with_label else None, cat_features=list(CAT_FEATURES))


# ----------------------------------------------------------------------------- metrics
def metrics(y: np.ndarray, qs: list[Quantiles], mask: np.ndarray | None = None) -> dict[str, float]:
    q = np.array([[x.p10, x.p50, x.p75, x.p90] for x in qs], dtype=np.float64)
    if mask is not None:
        y, q = y[mask], q[mask]
    err = y - q[:, 1]
    pinball = []
    for k, a in enumerate(QUANTILE_LEVELS):
        d = y - q[:, k]
        pinball.append(np.mean(np.maximum(a * d, (a - 1) * d)))
    return {
        "n": int(y.size),
        "mae_p50": round(float(np.mean(np.abs(err))), 4),
        "wape_p50": round(float(np.sum(np.abs(err)) / np.sum(y)), 4),
        "bias_p50": round(float(np.mean(q[:, 1] - y)), 4),
        "coverage_p10_p90": round(float(np.mean((q[:, 0] <= y) & (y <= q[:, 3]))), 4),
        "mean_pinball_loss": round(float(np.mean(pinball)), 4),
    }


def baseline_quantiles(history: History, df: pd.DataFrame) -> list[Quantiles]:
    out = []
    for item_id, day in zip(df["_item"], df["date"], strict=True):
        m = history.moving_average(item_id, day)
        out.append(negbin_quantiles(m if m is not None else history.cold_start_mean(item_id, day)))
    return out


def d2_metrics(history: History, test_dates: list[date]) -> dict[str, float]:
    """D2 sanity check on the test dates: Poisson(ν) quantiles vs observed same-day pre-orders."""
    ys, qs = [], []
    for item_id in sorted(history.items):
        for day in test_dates:
            nu = history.same_day_mean(item_id, day)
            actual = history.same_day_count(item_id, day)
            if actual is not None and nu is not None:
                ys.append(actual)
                qs.append(poisson_quantiles(nu))
    return metrics(np.array(ys, dtype=np.float64), qs)


# ----------------------------------------------------------------------------- main
def main() -> None:
    t0 = time.perf_counter()
    history = History.from_json_dir(DATA_DIR)
    dataset_version = json.loads((DATA_DIR / "manifest.json").read_text(encoding="utf-8"))["dataset_version"]
    df = build_table(history)
    train, val, test = time_split(df)
    print(
        f"rows: train {len(train)} · val {len(val)} · test {len(test)} (imputed labels: {int(df['label_imputed'].sum())})"
    )

    model = CatBoostRegressor(**PARAMS)
    model.fit(pool(train), eval_set=pool(val), use_best_model=True)
    best_iteration = int(model.get_best_iteration())
    print(f"best iteration on validation: {best_iteration}")

    y_test = test["label"].to_numpy(dtype=np.float64)
    observed = ~test["label_imputed"].to_numpy(dtype=bool)
    raw = np.asarray(model.predict(pool(test, with_label=False)), dtype=np.float64)
    cb_q = [monotone_quantiles(r) for r in raw.tolist()]
    ma_q = baseline_quantiles(history, test)
    eval_metrics = {
        "catboost_global": {"all": metrics(y_test, cb_q), "observed_days": metrics(y_test, cb_q, observed)},
        "moving_avg": {"all": metrics(y_test, ma_q), "observed_days": metrics(y_test, ma_q, observed)},
    }
    cb_mae = eval_metrics["catboost_global"]["all"]["mae_p50"]
    ma_mae = eval_metrics["moving_avg"]["all"]["mae_p50"]
    selected = "catboost_global" if cb_mae < ma_mae else "moving_avg"
    test_dates = sorted(test["date"].unique())
    eval_metrics["d2_poisson_ma"] = d2_metrics(history, test_dates)

    # deployed model: refit on every row with the early-stopped number of trees
    final_params = {**PARAMS, "iterations": best_iteration + 1}
    final_params.pop("od_type")
    final_params.pop("od_wait")
    final = CatBoostRegressor(**final_params)
    final.fit(pool(df))
    trained_until = max(df["date"])
    # CatBoost stamps a random guid and the wall-clock time into the file; pin both so that the same
    # data and code give a byte-identical artifact (and therefore the same model_version).
    metadata = final.get_metadata()
    metadata["model_guid"] = f"d1-{dataset_version}"
    metadata["train_finish_time"] = f"{trained_until.isoformat()}T00:00:00Z"
    metadata["dataset_version"] = dataset_version
    MODELS_DIR.mkdir(exist_ok=True)
    model_path = MODELS_DIR / MODEL_FILE
    final.save_model(str(model_path))
    digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
    importance = dict(
        zip(FEATURE_NAMES, (round(float(v), 2) for v in final.get_feature_importance()), strict=True)
    )
    manifest = {
        "name": "d1_walk_in",
        "model_version": f"d1-cbmq-{trained_until.strftime('%Y%m%d')}-{digest[:8]}",
        "dataset_version": dataset_version,
        "trained_until_date": trained_until.isoformat(),
        "synthetic": True,
        "selected_method": selected,
        "selection_rule": "catboost_global if its test P50 MAE < moving_avg test P50 MAE",
        "feature_names": list(FEATURE_NAMES),
        "cat_features": list(CAT_FEATURES),
        "quantile_levels": list(QUANTILE_LEVELS),
        "params": {k: v for k, v in final_params.items() if k not in {"verbose", "allow_writing_files"}},
        "best_iteration_on_validation": best_iteration,
        "split": {
            "method": "time-ordered by date, 70/15/15",
            "train": [str(min(train["date"])), str(max(train["date"]))],
            "validation": [str(min(val["date"])), str(max(val["date"]))],
            "test": [str(min(test["date"])), str(max(test["date"]))],
            "rows": {"train": len(train), "validation": len(val), "test": len(test)},
        },
        "metrics": {
            "note": "test split, model fit on train and early-stopped on validation; synthetic data; "
            "labels of sold-out days are re-estimated (observed_days = days without stock-out)",
            **eval_metrics,
        },
        "deployed_model": "refit on train+validation+test with best_iteration+1 trees",
        "feature_importance": importance,
        "artifact": {"file": MODEL_FILE, "sha256": digest, "size_bytes": model_path.stat().st_size},
    }
    (MODELS_DIR / MANIFEST_FILE).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )

    # smoke test through the runtime path (fresh load, T = SERVICE_DATE)
    loaded = get_forecast_model(MODELS_DIR)
    assert loaded.is_loaded, loaded.load_error
    check = df.iloc[:: max(1, len(df) // 50)]
    via_pandas = np.asarray(final.predict(pool(check, with_label=False)), dtype=np.float64)
    via_runtime = np.asarray(
        loaded.predict_raw([[r[n] for n in FEATURE_NAMES] for r in check.to_dict("records")])
    )
    assert np.allclose(via_pandas, via_runtime), "runtime (list) and training (pandas) predictions differ"
    results, meta = loaded.forecast_walk_in(history, sorted(history.items), SERVICE_DATE)
    sample = {
        k: (r.quantiles.p10, r.quantiles.p50, r.quantiles.p90, str(r.method))
        for k, r in list(results.items())[:3]
    }

    print(json.dumps({k: v for k, v in eval_metrics.items()}, indent=1))
    print(
        f"selected method: {selected}; model {manifest['model_version']} ({model_path.stat().st_size} bytes)"
    )
    print(f"runtime check for {SERVICE_DATE}: {sample} … status={meta.status} latency={meta.latency_ms} ms")
    print(f"done in {time.perf_counter() - t0:.1f} s")


if __name__ == "__main__":
    main()
