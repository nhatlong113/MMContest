from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import REPO_ROOT
from app.db import models as m
from app.seed.loader import load_reference, read_json, validate_dataset

DATA = REPO_ROOT / "data"


def test_l2_dataset_invariants() -> None:
    validate_dataset(DATA)


def test_l2_dataset_reproducible(tmp_path: Path) -> None:
    manifest = json.loads((DATA / "manifest.json").read_text())
    before = hashlib.sha256((DATA / "sales_history.json").read_bytes()).hexdigest()
    subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "generate_data.py")], check=True, capture_output=True
    )
    after = hashlib.sha256((DATA / "sales_history.json").read_bytes()).hexdigest()
    assert before == after
    assert json.loads((DATA / "manifest.json").read_text())["dataset_version"] == manifest["dataset_version"]


def test_l2_seed_preorders_within_default_capacity() -> None:
    from app.domain.core import default_item_settings

    items = {i["item_id"]: i for i in read_json(DATA, "menu_items")}
    merchants = {x["merchant_id"]: x for x in read_json(DATA, "merchants")}
    per_merchant: dict[str, int] = {}
    for it in items.values():
        per_merchant[it["merchant_id"]] = per_merchant.get(it["merchant_id"], 0) + 1
    counts: dict[str, int] = {}
    for p in read_json(DATA, "seed_preorders"):
        counts[p["item_id"]] = counts.get(p["item_id"], 0) + 1
    for item_id, n in counts.items():
        it = items[item_id]
        cap = default_item_settings(
            it["default_list_price_vnd"],
            merchants[it["merchant_id"]]["daily_cook_capacity"],
            per_merchant[it["merchant_id"]],
        )[2]
        assert n <= cap


def test_load_reference_sqlite_idempotent(sqlite_engine) -> None:  # type: ignore[no-untyped-def]
    assert load_reference(sqlite_engine, DATA) is True
    assert load_reference(sqlite_engine, DATA) is False
    with Session(sqlite_engine) as db:
        assert db.scalar(select(func.count()).select_from(m.MenuItem)) == 40
        assert db.scalar(select(func.count()).select_from(m.SalesHistory)) == 9600


@pytest.mark.postgres
def test_load_reference_postgres(pg_engine) -> None:  # type: ignore[no-untyped-def]
    assert load_reference(pg_engine, DATA) is True
    with Session(pg_engine) as db:
        assert db.scalar(select(func.count()).select_from(m.SimTruthDemand)) == 440


def test_inv10_truth_params_reproduce_reference_table_for_default_seed(sqlite_engine) -> None:  # type: ignore[no-untyped-def]
    """The simulator redraws day T per seed; the default seed must equal sim_truth_demand."""
    from datetime import date

    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.config import REPO_ROOT
    from app.db import models as m
    from app.sim.truth import daily_truth
    from tests.integration.helpers import prepared_ref

    ref = prepared_ref(sqlite_engine)
    d = date(2026, 12, 10)
    with Session(sqlite_engine) as db:
        table: dict[str, dict[int, int]] = {}
        for r in db.scalars(select(m.SimTruthDemand).where(m.SimTruthDemand.date == d)):
            table.setdefault(r.item_id, {})[r.hour] = r.true_demand
    for iid, item in ref.items.items():
        drawn = daily_truth(
            REPO_ROOT / "data", seed=20261210, item_id=iid, d=d, shares=ref.hourly[item.category]
        )
        assert drawn == table[iid]
    other = daily_truth(REPO_ROOT / "data", seed=7, item_id="I0101", d=d, shares=ref.hourly["com"])
    assert sum(other.values()) >= 0
