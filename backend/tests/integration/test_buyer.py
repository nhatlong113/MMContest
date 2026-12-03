"""Buyer use cases UC-B01…B06 through the service layer (SYSTEM_DESIGN §5, §9): meal plans (BR-07/08/18/26,
PROPOSAL_CONFLICT / EXPIRED, EMPTY_PLAN), edits (UC-B02), same-day orders (BR-09/26), golden-hour
search and reservations (BR-22, BR-28), orders / impact and self-pickup, INV-09."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Any, TypeVar

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.ai.retrieval import MODEL_FILE, TOKENIZER_FILE, Embedder
from app.config import REPO_ROOT, Settings
from app.db import models as m
from app.db.engine import lock_session_row
from app.domain.enums import OfferStatus, PreorderStatus, ReservationStatus
from app.services import buyer_service as svc
from app.services import clock_service
from app.services.clock_service import ClockConfig
from app.services.errors import DomainError
from app.services.refdata import RefData
from app.services.semantic import DISABLED, index_for
from app.services.session_service import create_session, utcnow
from tests.integration.helpers import prepared_ref

CFG = ClockConfig(data_dir=REPO_ROOT / "data", models_dir=REPO_ROOT / "models")
APPROVE_ALL: dict[str, Any] = {
    "p1": {"choice": "groupbuy", "alpha": 0.75},
    "p4": {"choice": "accept_recommendation"},
    "p6": {"choice": "accept_recommendation", "safety_attested": True},
}
AI = svc.AiContext(settings=Settings(llm_mode="off", gemini_api_key=""), semantic=DISABLED)
T = date(2026, 12, 10)
PLAN_TEXT = "Tuần này ăn trưa khoảng 40k một bữa, không cay, đừng lặp món"
R = TypeVar("R")


class World:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.ref: RefData = prepared_ref(engine)
        factory = sessionmaker(engine, expire_on_commit=False, autoflush=True)

        @contextmanager
        def tx() -> Iterator[Session]:
            db = factory()
            try:
                with db.begin():
                    yield db
            finally:
                db.close()

        self.tx = tx
        with tx() as db:
            self.sid = create_session(db, self.ref, 20261210, None).session_id

    def write(self, fn: Callable[[Session, m.DemoSession], R]) -> R:
        with self.tx() as db:
            sess = lock_session_row(db, self.sid)
            assert sess is not None
            return fn(db, sess)

    def advance(self, target: str) -> None:
        with self.tx() as db:
            s = db.get(m.DemoSession, self.sid)
            assert s is not None
            phase, step = s.phase, s.step
        res = clock_service.advance(
            self.tx,
            self.sid,
            self.ref,
            CFG,
            from_phase=phase,
            from_step=step,
            target=target,
            approvals=APPROVE_ALL,
        )
        assert res.status == "advanced", res

    def propose(self, text: str = PLAN_TEXT, ai: svc.AiContext = AI, **kw: Any) -> dict[str, Any]:
        return svc.propose_meal_plan(self.tx, self.sid, self.ref, ai, text=text, **kw)

    def confirm(self, proposal_id: str, key: str = "plan-key-1", **kw: Any) -> dict[str, Any]:
        return self.write(
            lambda db, s: svc.confirm_meal_plan(
                db, s, self.ref, proposal_id=uuid.UUID(proposal_id), idempotency_key=key, **kw
            )
        )

    def count(self, model: Any, *where: Any) -> int:
        with Session(self.engine) as db:
            return int(db.scalar(select(func.count()).select_from(model).where(*where)) or 0)


@pytest.fixture()
def world(sqlite_engine: Engine) -> World:
    return World(sqlite_engine)


def _err(fn: Callable[[], Any]) -> DomainError:
    with pytest.raises(DomainError) as exc:
        fn()
    return exc.value


# ============================================================================ UC-B01
def test_meal_plan_propose_and_confirm_creates_held_preorders(world: World) -> None:
    out = world.propose()
    assert not out["needs_clarification"] and out["fallback_used"]  # rule parser (LLM off)
    prop = out["proposal"]
    dates = [d["date"] for d in prop["days"]]
    # H1 days = 5 working days from T whose lock is still ahead (BR-08): Thu, Fri, Mon, Tue, Wed
    assert dates == ["2026-12-10", "2026-12-11", "2026-12-14", "2026-12-15", "2026-12-16"]
    items = [d["item_id"] for d in prop["days"] if d["item_id"]]
    assert len(items) == 5 and len(set(items)) == 5  # variety = no_repeat_plan
    assert all(d["price_vnd"] <= 40000 and d["reasons"] for d in prop["days"])
    assert prop["total_vnd"] == sum(d["price_vnd"] for d in prop["days"])
    modules = {r.module for r in _runs(world)}
    assert {"H1", "G1", "T5"} <= modules

    res = world.confirm(prop["proposal_id"])
    assert len(res["preorders"]) == 5 and res["total_vnd"] == prop["total_vnd"]
    assert all(
        p["status"] == "held" and p["source"] == "meal_plan" and p["can_modify"] for p in res["preorders"]
    )
    assert {p["pickup_code"] for p in res["preorders"]}.__len__() == 5
    with Session(world.engine) as db:
        keys = sorted(
            p.idempotency_key for p in db.scalars(select(m.Preorder).where(m.Preorder.buyer_id == "minh"))
        )
    assert keys == sorted(f"plan-key-1:{d}" for d in dates)
    # the proposal is single-use
    assert _err(lambda: world.confirm(prop["proposal_id"], key="other")).code == "PROPOSAL_EXPIRED"


def _runs(world: World) -> list[m.AiRun]:
    with Session(world.engine) as db:
        return list(db.scalars(select(m.AiRun).where(m.AiRun.session_id == world.sid)))


def test_meal_plan_missing_budget_asks_one_question(world: World) -> None:
    out = world.propose("ăn trưa không cay")
    assert out["needs_clarification"] and out["proposal"] is None
    assert out["clarification_question"] and out["intent"]["missing_fields"] == ["budget_per_meal_vnd"]
    assert [r.module for r in _runs(world)] == ["H1"]  # no G1/T5 while a required field is missing


def test_meal_plan_edited_intent_is_revalidated(world: World) -> None:
    intent = {"budget_per_meal_vnd": 45000, "must": {"vegetarian": True}, "days": ["mon", "tue"]}
    out = world.propose("chay", intent_override=intent)
    days = out["proposal"]["days"]
    assert [d["date"] for d in days] == ["2026-12-14", "2026-12-15"]
    assert all(world.ref.items[d["item_id"]].is_vegetarian is True for d in days)
    bad = _err(lambda: world.propose("x", intent_override={"people": "two", "must": []}))
    assert bad.code == "VALIDATION_ERROR"


def test_inv09_no_allergen_or_spicy_violation(world: World) -> None:
    """INV-09 / BR-17: hard constraints, unknown (null) attributes excluded, never suggested."""
    out = world.propose("ăn trưa 45k, không cay, dị ứng trứng")
    chosen = [d["item_id"] for d in out["proposal"]["days"] if d["item_id"]]
    assert chosen
    for iid in chosen:
        it = world.ref.items[iid]
        assert it.is_spicy is False
        assert it.allergens is not None and "trung" not in it.allergens
    world.advance("P2")
    same = svc.search_same_day(
        world.tx, world.sid, world.ref, AI, text="trưa nay không cay, dị ứng đậu phộng 60k"
    )
    assert same["results"]
    for r in same["results"]:
        it = world.ref.items[r["item_id"]]
        assert it.is_spicy is False and it.allergens is not None and "dau_phong" not in it.allergens
    assert "I0305" not in {r["item_id"] for r in same["results"]}  # is_spicy = null → excluded


def test_empty_plan_when_every_day_is_empty(world: World) -> None:
    err = _err(lambda: world.propose("ăn trưa 5k một bữa"))
    assert err.code == "EMPTY_PLAN" and err.http_status == 422
    assert all(d["item_id"] is None and d["empty_reason"] for d in err.details["days"])
    assert any("ngân sách" in s for s in err.details["suggestions"])
    assert world.count(m.MealPlanProposal) == 0
    assert {"H1", "G1", "T5"} <= {r.module for r in _runs(world)}  # AI runs are still logged


def test_br26_duplicate_day_excluded_from_new_plan_and_same_day(world: World) -> None:
    first = world.propose()["proposal"]
    world.confirm(first["proposal_id"])
    err = _err(lambda: world.propose("ăn trưa 50k"))  # every orderable day already has a lunch
    assert err.code == "EMPTY_PLAN"
    assert all(d["empty_reason"] == svc.EMPTY_DUPLICATE for d in err.details["days"])
    world.advance("P2")
    item = next(i for i in world.ref.items if i != first["days"][0]["item_id"] and i.startswith("I02"))
    price = _p_pre(world, item)
    dup = _err(
        lambda: world.write(
            lambda db, s: svc.order_same_day(
                db, s, world.ref, item_id=item, expected_unit_price_vnd=price, idempotency_key="sd-1"
            )
        )
    )
    assert dup.code == "DUPLICATE_DAY"


def _p_pre(world: World, item_id: str) -> int:
    with Session(world.engine) as db:
        s = db.get(m.ItemSetting, (world.sid, item_id))
        assert s is not None
        return s.preorder_price_vnd


def test_proposal_conflict_all_or_nothing(world: World) -> None:
    """BR-18 price re-check + BR-07 capacity at confirm: PROPOSAL_CONFLICT lists every day, writes nothing."""
    prop = world.propose()["proposal"]
    d0, d1 = prop["days"][0], prop["days"][1]

    def tamper(db: Session, s: m.DemoSession) -> None:
        st = db.get(m.ItemSetting, (s.session_id, d0["item_id"]))
        assert st is not None
        st.preorder_price_vnd -= 1000
        st1 = db.get(m.ItemSetting, (s.session_id, d1["item_id"]))
        assert st1 is not None
        st1.preorder_capacity = 0

    world.write(tamper)
    err = _err(lambda: world.confirm(prop["proposal_id"]))
    assert err.code == "PROPOSAL_CONFLICT"
    assert {"date": d0["date"], "reason": "price_changed"} in err.details["conflicts"]
    assert {"date": d1["date"], "reason": "capacity_full"} in err.details["conflicts"]
    assert world.count(m.Preorder, m.Preorder.buyer_id == "minh") == 0
    assert world.count(m.MealPlan) == 0
    with Session(world.engine) as db:
        row = db.get(m.MealPlanProposal, uuid.UUID(prop["proposal_id"]))
        assert row is not None and not row.used


def test_proposal_conflict_locked_after_lock_time(world: World) -> None:
    """BR-08: a day whose lock time passed between propose and confirm → conflict ``locked``."""
    prop = world.propose()["proposal"]
    world.advance("P1")
    err = _err(lambda: world.confirm(prop["proposal_id"]))
    assert err.code == "PROPOSAL_CONFLICT"
    assert err.details["conflicts"] == [{"date": "2026-12-10", "reason": "locked"}]
    # after the lock, the new plan starts from the next orderable day
    later = world.propose()["proposal"]
    assert later["days"][0]["date"] == "2026-12-11" and len(later["days"]) == 5


def test_proposal_expired_after_15_minutes(world: World) -> None:
    prop = world.propose()["proposal"]
    late = utcnow() + timedelta(minutes=16)
    assert _err(lambda: world.confirm(prop["proposal_id"], now_real=late)).code == "PROPOSAL_EXPIRED"


# ============================================================================ UC-B02
def test_modify_cancel_and_alternatives_before_lock(world: World) -> None:
    res = world.confirm(world.propose()["proposal"]["proposal_id"])
    first = res["preorders"][1]  # Friday
    pid = uuid.UUID(first["preorder_id"])
    alts = world.write(lambda db, s: svc.alternatives(db, s, world.ref, pid))["alternatives"]
    assert alts and all(a["item_id"] != first["item_id"] for a in alts)
    alt = alts[0]
    stale = _err(
        lambda: world.write(
            lambda db, s: svc.modify_preorder(
                db,
                s,
                world.ref,
                pid,
                item_id=alt["item_id"],
                expected_unit_price_vnd=alt["preorder_price_vnd"] + 1000,
                idempotency_key="edit-0",
            )
        )
    )
    assert stale.code == "PRICE_CHANGED"
    assert world.count(m.Preorder, m.Preorder.preorder_id == pid, m.Preorder.status == "held") == 1  # kept
    new = world.write(
        lambda db, s: svc.modify_preorder(
            db,
            s,
            world.ref,
            pid,
            item_id=alt["item_id"],
            expected_unit_price_vnd=alt["preorder_price_vnd"],
            idempotency_key="edit-1",
        )
    )
    assert (
        new["item_id"] == alt["item_id"]
        and new["status"] == "held"
        and new["service_date"] == first["service_date"]
    )
    assert world.count(m.Preorder, m.Preorder.preorder_id == pid, m.Preorder.status == "cancelled") == 1
    cancelled = world.write(
        lambda db, s: svc.cancel_preorder(db, s, world.ref, uuid.UUID(new["preorder_id"]))
    )
    assert cancelled["status"] == "cancelled"
    # Thursday locks at P1: no more edits (LOCKED)
    thu = uuid.UUID(res["preorders"][0]["preorder_id"])
    world.advance("P1")
    assert (
        _err(lambda: world.write(lambda db, s: svc.cancel_preorder(db, s, world.ref, thu))).code == "LOCKED"
    )
    other = uuid.uuid4()
    assert (
        _err(lambda: world.write(lambda db, s: svc.cancel_preorder(db, s, world.ref, other))).code
        == "NOT_FOUND"
    )


# ============================================================================ UC-B03
def test_same_day_search_and_order_phases(world: World) -> None:
    assert _err(lambda: svc.search_same_day(world.tx, world.sid, world.ref, AI, text="cơm 40k")).code == (
        "PHASE_NOT_ALLOWED"
    )
    world.advance("P2")
    out = svc.search_same_day(world.tx, world.sid, world.ref, AI, text="trưa nay ăn cơm khoảng 40k")
    assert out["service_date"] == T.isoformat() and out["results"]
    top = out["results"][0]
    assert top["preorder_price_vnd"] <= 40000 and top["remaining_capacity"] >= 1
    order = world.write(
        lambda db, s: svc.order_same_day(
            db,
            s,
            world.ref,
            item_id=top["item_id"],
            expected_unit_price_vnd=top["preorder_price_vnd"],
            idempotency_key="sd-1",
        )
    )
    assert (
        order["status"] == PreorderStatus.LOCKED.value
        and order["source"] == "same_day"
        and not order["can_modify"]
    )
    none = svc.search_same_day(world.tx, world.sid, world.ref, AI, text="trưa nay 3k")
    assert none["no_match"] and any("ngân sách" in r for r in none["no_match_reasons"])


# ============================================================================ UC-B04 / B05 / B06
def _gh_world(world: World) -> dict[str, Any]:
    world.advance("P7")
    out = svc.search_golden_hour(world.tx, world.sid, world.ref, AI, text="tối nay 2 người, 200k")
    assert out["combos"], out
    return out


def _reserve(world: World, lines: list[tuple[str, int, int]], key: str) -> dict[str, Any]:
    return world.write(
        lambda db, s: svc.reserve(
            db, s, world.ref, lines=[(uuid.UUID(o), q, p) for o, q, p in lines], idempotency_key=key
        )
    )


def test_golden_hour_search_combos_one_merchant_within_budget(world: World) -> None:
    out = _gh_world(world)
    assert len(out["combos"]) <= 3 and len({c["merchant_id"] for c in out["combos"]}) == len(out["combos"])
    for c in out["combos"]:
        assert sum(ln["qty"] for ln in c["lines"]) == 2 and c["total_vnd"] <= 200000
        assert c["saving_vnd"] == c["list_total_vnd"] - c["total_vnd"] and c["reasons"]
    safe = svc.search_golden_hour(
        world.tx, world.sid, world.ref, AI, text="tối nay 1 người, không cay, dị ứng hải sản"
    )
    for c in safe["combos"]:  # INV-09
        for ln in c["lines"]:
            it = world.ref.items[ln["item_id"]]
            assert it.is_spicy is False and it.allergens is not None and "hai_san" not in it.allergens
    broke = svc.search_golden_hour(world.tx, world.sid, world.ref, AI, text="tối nay 3 người, 5k")
    assert broke["no_match"] and broke["no_match_reasons"]
    assert "T6" in {r.module for r in _runs(world)}


def test_br22_reservation_all_or_nothing(world: World) -> None:
    combo = _gh_world(world)["combos"][0]
    ln = combo["lines"][0]
    with Session(world.engine) as db:
        offers = list(
            db.scalars(
                select(m.GoldenHourOffer).where(
                    m.GoldenHourOffer.session_id == world.sid, m.GoldenHourOffer.status == "published"
                )
            )
        )
    same = [o for o in offers if o.merchant_id == combo["merchant_id"] and str(o.offer_id) != ln["offer_id"]]
    first = next(o for o in offers if str(o.offer_id) == ln["offer_id"])
    before = first.qty_remaining
    lines = [(ln["offer_id"], 1, ln["unit_price_vnd"])]
    if same:  # second line asks for more than remains → whole group refused
        lines.append((str(same[0].offer_id), same[0].qty_remaining + 1, same[0].price_vnd))
    else:
        lines[0] = (ln["offer_id"], before + 1, ln["unit_price_vnd"])
    assert _err(lambda: _reserve(world, lines, "r-bad")).code == "OUT_OF_STOCK"
    with Session(world.engine) as db:
        o = db.get(m.GoldenHourOffer, first.offer_id)
        assert o is not None and o.qty_remaining == before
    assert world.count(m.ReservationGroup, m.ReservationGroup.buyer_id == "minh") == 0
    wrong_price = _err(lambda: _reserve(world, [(ln["offer_id"], 1, ln["unit_price_vnd"] + 1000)], "r-price"))
    assert wrong_price.code == "PRICE_CHANGED"
    group = _reserve(world, [(x["offer_id"], x["qty"], x["unit_price_vnd"]) for x in combo["lines"]], "r-ok")
    assert (
        group["status"] == "held"
        and group["total_vnd"] == combo["total_vnd"]
        and len(group["pickup_code"]) == 6
    )
    cancelled = world.write(
        lambda db, s: svc.cancel_reservation(db, s, world.ref, uuid.UUID(group["group_id"]))
    )
    assert cancelled["status"] == "cancelled" and cancelled["payment_status"] == "simulated_refunded"
    with Session(world.engine) as db:
        o = db.get(m.GoldenHourOffer, first.offer_id)
        assert o is not None and o.qty_remaining == before


def test_br28_hold_limit(world: World) -> None:
    _gh_world(world)
    with Session(world.engine) as db:
        offers = [
            (str(o.offer_id), o.price_vnd)
            for o in db.scalars(
                select(m.GoldenHourOffer)
                .where(m.GoldenHourOffer.session_id == world.sid, m.GoldenHourOffer.qty_remaining > 0)
                .order_by(m.GoldenHourOffer.offer_id)
            )
        ]
    assert len(offers) >= 3
    for k in range(2):
        _reserve(world, [(offers[k][0], 1, offers[k][1])], f"h{k}")
    assert _err(lambda: _reserve(world, [(offers[2][0], 1, offers[2][1])], "h2")).code == "HOLD_LIMIT"


def test_reserve_outside_p7_is_phase_not_allowed(world: World) -> None:
    world.advance("P6")
    with Session(world.engine) as db:
        o = db.scalar(select(m.GoldenHourOffer).where(m.GoldenHourOffer.session_id == world.sid))
    assert o is not None
    err = _err(lambda: _reserve(world, [(str(o.offer_id), 1, o.price_vnd)], "early"))
    assert err.code == "PHASE_NOT_ALLOWED"


def test_self_pickup_and_impact(world: World) -> None:
    world.advance("P2")
    item = "I0204"  # M02 (simulated merchant)
    price = _p_pre(world, item)
    pre = world.write(
        lambda db, s: svc.order_same_day(
            db, s, world.ref, item_id=item, expected_unit_price_vnd=price, idempotency_key="sd"
        )
    )
    pid = uuid.UUID(pre["preorder_id"])
    assert (
        _err(lambda: world.write(lambda db, s: svc.self_pickup(db, s, world.ref, pid))).code
        == "PHASE_NOT_ALLOWED"
    )
    world.advance("P5")
    done = world.write(lambda db, s: svc.self_pickup(db, s, world.ref, pid))
    assert done == {"order_id": str(pid), "owner_type": "preorder", "picked_up_by": "auto_agent"}
    again = _err(lambda: world.write(lambda db, s: svc.self_pickup(db, s, world.ref, pid)))
    assert again.code == "LOCKED"

    world.advance("P7")
    with Session(world.engine) as db:
        offers = list(
            db.scalars(
                select(m.GoldenHourOffer)
                .where(
                    m.GoldenHourOffer.session_id == world.sid,
                    m.GoldenHourOffer.status == OfferStatus.PUBLISHED.value,
                )
                .order_by(m.GoldenHourOffer.merchant_id, m.GoldenHourOffer.item_id)
            )
        )
    m01 = next(o for o in offers if o.merchant_id == "M01")
    other = next(o for o in offers if o.merchant_id != "M01")
    g1 = _reserve(world, [(str(m01.offer_id), 1, m01.price_vnd)], "g-m01")
    g2 = _reserve(world, [(str(other.offer_id), 1, other.price_vnd)], "g-other")
    err = _err(
        lambda: world.write(lambda db, s: svc.self_pickup(db, s, world.ref, uuid.UUID(g1["group_id"])))
    )
    assert err.code == "MERCHANT_CONFIRM_REQUIRED"
    ok = world.write(lambda db, s: svc.self_pickup(db, s, world.ref, uuid.UUID(g2["group_id"])))
    assert ok["owner_type"] == "reservation_group" and ok["picked_up_by"] == "auto_agent"

    orders = world.write(lambda db, s: svc.orders(db, s, world.ref))
    assert [p["status"] for p in orders["preorders"]] == ["picked_up"]
    statuses = {r["group_id"]: r["status"] for r in orders["reservations"]}
    assert statuses == {g1["group_id"]: ReservationStatus.HELD.value, g2["group_id"]: "picked_up"}
    assert next(r for r in orders["reservations"] if r["group_id"] == g1["group_id"])["is_judge_merchant"]
    imp = world.write(lambda db, s: svc.impact(db, s, world.ref))
    expected = (
        (pre["list_price_vnd"] - pre["unit_price_vnd"])
        + (m01.list_price_vnd - m01.price_vnd)
        + (other.list_price_vnd - other.price_vnd)
    )
    assert imp["saving_vnd"] == expected and imp["gh_portions_rescued"] == 1
    assert imp["preorders_count"] == 1 and imp["reservations_count"] == 2


# ============================================================================ E5 (semantic score)
HAS_MODEL = (CFG.models_dir / MODEL_FILE).exists() and (CFG.models_dir / TOKENIZER_FILE).exists()


@pytest.mark.skipif(not HAS_MODEL, reason="E5 model not downloaded")
def test_semantic_ranking_with_e5(world: World) -> None:
    sem = index_for(Embedder(CFG.models_dir / MODEL_FILE, CFG.models_dir / TOKENIZER_FILE), world.ref)
    assert sem.available and len(sem.item_embeddings) == len(world.ref.items)
    ai = svc.AiContext(settings=AI.settings, semantic=sem)
    out = world.propose("ăn trưa 50k, thích phở", ai=ai)
    g1 = [r for r in _runs(world) if r.module == "G1"]
    assert g1 and "e5" in g1[-1].model_version and not g1[-1].fallback_used
    names = [d["item_name"] or "" for d in out["proposal"]["days"]]
    assert any("Phở" in n for n in names)


# ============================================================================ HTTP layer (router + deps)
def test_buyer_api_flow(tmp_path: Any) -> None:
    import time

    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'api.db'}", llm_mode="off"))
    with TestClient(app) as c:
        for _ in range(600):
            if c.get("/ready").status_code == 200:
                break
            time.sleep(0.1)
        api = "/api/v1/buyer"
        assert c.post("/api/v1/sessions", headers={"Idempotency-Key": "s1"}).status_code == 201
        intent = c.post(f"{api}/intent", json={"screen": "golden_hour", "text": "tối nay 2 người 80k"}).json()
        assert intent["intent"]["people"] == 2 and intent["ai_run_id"]
        bad = c.post(f"{api}/intent", json={"screen": "golden_hour", "text": "x", "extra": 1})
        assert bad.status_code == 422
        assert (
            c.post(f"{api}/same-day/search", json={"text": "cơm 40k"}).json()["code"] == "PHASE_NOT_ALLOWED"
        )
        prop = c.post(f"{api}/meal-plans/propose", json={"text": PLAN_TEXT}).json()["proposal"]
        body = {"proposal_id": prop["proposal_id"]}
        assert c.post(f"{api}/meal-plans", json=body).json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"
        r1 = c.post(f"{api}/meal-plans", json=body, headers={"Idempotency-Key": "k-plan"})
        r2 = c.post(f"{api}/meal-plans", json=body, headers={"Idempotency-Key": "k-plan"})
        assert r1.status_code == r2.status_code == 201 and r1.json() == r2.json()
        orders = c.get(f"{api}/orders").json()
        assert len(orders["preorders"]) == 5 and orders["reservations"] == []
        fri = orders["preorders"][1]["preorder_id"]
        alts = c.get(f"{api}/preorders/{fri}/alternatives").json()["alternatives"]
        patch = {"item_id": alts[0]["item_id"], "expected_unit_price_vnd": alts[0]["preorder_price_vnd"]}
        changed = c.patch(f"{api}/preorders/{fri}", json=patch, headers={"Idempotency-Key": "k-edit"})
        assert changed.status_code == 200 and changed.json()["item_id"] == alts[0]["item_id"]
        gone = c.delete(
            f"{api}/preorders/{changed.json()['preorder_id']}", headers={"Idempotency-Key": "k-del"}
        )
        assert gone.json()["status"] == "cancelled"
        imp = c.get(f"{api}/impact").json()
        assert imp["preorders_count"] == 4 and imp["saving_vnd"] > 0
        missing = c.post(f"{api}/orders/{uuid.uuid4()}/self-pickup", headers={"Idempotency-Key": "k-p"})
        assert missing.status_code == 404
