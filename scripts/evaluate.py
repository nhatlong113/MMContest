"""Robustness evaluation over many seeds (SYSTEM_DESIGN §10.5b).

Each seed is a different simulated day T (demand redrawn per seed) with simulator parameters
perturbed ×U(0.7, 1.3). The judge's merchant accepts every recommendation. Output: per-seed rows
and a summary (median, min–max, % of days the system loses to the usual way) for the cluster.

Run:  cd backend && uv run python ../scripts/evaluate.py --seeds 30 --out ../docs/evaluation
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import REPO_ROOT
from app.db import models as m
from app.db.base import Base
from app.db.engine import make_engine
from app.seed.loader import load_reference
from app.services import clock_service
from app.services.clock_service import ClockConfig
from app.services.refdata import load_refdata
from app.services.session_service import create_session

APPROVE_ALL = {
    "p1": {"choice": "groupbuy", "alpha": 0.75},
    "p4": {"choice": "accept_recommendation"},
    "p6": {"choice": "accept_recommendation", "safety_attested": True},
}
FIELDS = (
    "discarded",
    "baseline_discarded",
    "walk_in_lost",
    "baseline_walk_in_lost",
    "gross_profit_vnd",
    "baseline_gross_profit_vnd",
    "ingredient_cost_vnd",
    "baseline_ingredient_cost_vnd",
    "gh_sold",
    "gh_switched",
)


def run(seeds: list[int]) -> list[dict[str, int]]:
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    data = REPO_ROOT / "data"
    load_reference(engine, data)
    with Session(engine) as db:
        ref = load_refdata(db, data)
    factory = sessionmaker(engine, expire_on_commit=False)
    cfg = ClockConfig(data, REPO_ROOT / "models")

    @contextmanager
    def tx() -> Iterator[Session]:
        db = factory()
        try:
            with db.begin():
                yield db
        finally:
            db.close()

    rows = []
    for seed in seeds:
        with tx() as db:
            sid: uuid.UUID = create_session(db, ref, seed, None).session_id
        res = clock_service.advance(
            tx, sid, ref, cfg, from_phase="P0", from_step=None, target="P8", approvals=APPROVE_ALL
        )
        assert res.status == "advanced", res
        with Session(engine) as db:
            dc = list(db.scalars(select(m.DayClose).where(m.DayClose.session_id == sid)))
            cyc = db.scalar(select(m.GroupbuyCycle).where(m.GroupbuyCycle.session_id == sid))
            row = {"seed": seed, **{f: sum(int(getattr(r, f)) for r in dc) for f in FIELDS}}
            assert cyc is not None
            row["groupbuy_saving_vnd"] = int(cyc.total_standalone_cost_vnd or 0) - int(
                cyc.total_group_cost_vnd or 0
            )
        rows.append(row)
        print(json.dumps(row), flush=True)
    return rows


def summarise(rows: list[dict[str, int]]) -> dict[str, object]:
    def stat(values: list[float]) -> dict[str, float]:
        return {"median": statistics.median(values), "min": min(values), "max": max(values)}

    n = len(rows)
    saved = [r["baseline_discarded"] - r["discarded"] for r in rows]
    lost = [r["walk_in_lost"] - r["baseline_walk_in_lost"] for r in rows]
    gp = [r["gross_profit_vnd"] - r["baseline_gross_profit_vnd"] for r in rows]
    return {
        "seeds": n,
        "portions_saved": stat(saved),
        "walk_in_lost_minus_baseline": stat(lost),
        "gross_profit_gain_vnd": stat(gp),
        "groupbuy_saving_vnd": stat([r["groupbuy_saving_vnd"] for r in rows]),
        "pct_days_more_waste": 100.0 * sum(s < 0 for s in saved) / n,
        "pct_days_more_lost": 100.0 * sum(x > 0 for x in lost) / n,
        "pct_days_lower_profit": 100.0 * sum(g < 0 for g in gp) / n,
        "pct_days_all_three_win": 100.0
        * sum(s >= 0 and x <= 0 and g >= 0 for s, x, g in zip(saved, lost, gp, strict=True))
        / n,
        "note": "Synthetic simulation, cluster of 8 merchants; not real-world evidence.",
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=30)
    ap.add_argument("--first", type=int, default=1)
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "docs" / "evaluation")
    a = ap.parse_args()
    rows = run(list(range(a.first, a.first + a.seeds)))
    a.out.mkdir(parents=True, exist_ok=True)
    tag = f"{a.first}-{a.first + a.seeds - 1}"
    (a.out / f"seeds_{tag}.json").write_text(
        json.dumps({"rows": rows, "summary": summarise(rows)}, indent=1) + "\n"
    )
    print(json.dumps(summarise(rows), indent=1))


if __name__ == "__main__":
    main()
