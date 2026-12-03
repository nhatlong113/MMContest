"""Buyer side (UC-B01…B06): meal plans (H1 → G1 → T5), edits, same-day orders, golden-hour search
(H1 → G1 → T6) and reservations, orders / impact and the simulated self-pickup.

AI endpoints (``understand`` / ``propose_meal_plan`` / ``search_*``) take a ``transaction`` factory:
they read a snapshot, run H1 / E5 / solvers **outside** any write transaction (§9), then log every AI
run to ``ai_runs`` in a short write transaction that locks the session row. Write use cases take an
open ``(db, sess)`` from ``deps.write``. Every sentence shown to the buyer is a template (BR-21).
"""

from __future__ import annotations

import hashlib
import importlib
import uuid
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.combo import best_combos
from app.ai.mealplan import plan_meals
from app.ai.nlu.engine import LLMGate, parse_buyer_intent
from app.ai.nlu.schemas import WEEKDAYS, BuyerIntent, Screen, finalize_intent
from app.ai.nlu.text import format_vnd
from app.ai.retrieval import retrieve
from app.ai.types import Candidate, Excluded, PlanDayIn, RetrievalOut, RunMeta
from app.config import Settings
from app.db import models as m
from app.db.engine import lock_session_row
from app.domain.core import DINNER_BATCH_TIME, PICKUP_END, PICKUP_START, at, lock_time_for
from app.domain.enums import (
    MealPlanStatus,
    Phase,
    PickedUpBy,
    PreorderSource,
    PreorderStatus,
    ReservationStatus,
)
from app.services import goldenhour_service as gh
from app.services import preorder_service
from app.services.clock_service import is_advancing
from app.services.errors import DomainError
from app.services.refdata import RefData
from app.services.semantic import SemanticIndex, index_for
from app.services.session_service import JUDGE_BUYER, log_ai, utcnow

Transaction = Callable[[], AbstractContextManager[Session]]

BUYER = JUDGE_BUYER
PROPOSAL_TTL = timedelta(minutes=15)  # real time (§8 meal_plan_proposals)
MAX_PLAN_DAYS = 5
SCAN_DAYS = 31
# A lunch is a meal: drinks are never proposed as the day's lunch (still orderable explicitly).
NON_MEAL_CATEGORIES = frozenset({"do_uong"})
MAX_RESULTS = 10
H1_EDITED_VERSION = "user_edit"

NOTE_TEXT: dict[str, str] = {
    "no_budget_filter": "Chưa lọc theo ngân sách vì bạn chưa nói số tiền",
    "no_budget_limit": "Không giới hạn ngân sách tổng vì bạn chưa nói số tiền",
    "people_defaulted_1": "Mặc định 1 người vì bạn chưa nói số người",
    "budget_total_from_per_meal": "Ngân sách tổng = ngân sách mỗi suất × số người",
    "e5_unavailable": "Chưa dùng được so khớp ngữ nghĩa, chỉ xếp theo giá và sở thích (chế độ dự phòng)",
}
H1_FALLBACK_NOTE = "Đang dùng bộ phân tích câu dự phòng (chế độ dự phòng)"

EXCLUSION_LABELS: dict[str, str] = {
    "over_budget": "vượt ngân sách mỗi suất",
    "insufficient_qty": "đã hết suất",
    "spicy": "là món cay",
    "spicy_unknown": "quán chưa xác nhận độ cay",
    "not_vegetarian": "không phải món chay",
    "vegetarian_unknown": "quán chưa xác nhận món chay",
    "allergen": "có thành phần bạn cần tránh",
    "allergens_unknown": "quán chưa khai báo thành phần dị ứng",
    "avoid_keyword": "có từ bạn muốn tránh",
}
SAFETY_CODES = {
    "spicy",
    "spicy_unknown",
    "not_vegetarian",
    "vegetarian_unknown",
    "allergen",
    "allergens_unknown",
}

EMPTY_DUPLICATE = "Bạn đã có suất cho ngày này (mỗi ngày tối đa một suất)"
EMPTY_SOLD_OUT = "Các món phù hợp đã hết suất đặt trước cho ngày này"


@dataclass(frozen=True)
class AiContext:
    settings: Settings
    semantic: SemanticIndex
    llm_gate: LLMGate | None = None


@dataclass(frozen=True)
class Snapshot:
    session_id: uuid.UUID
    phase: str
    sim_now: datetime
    service_date: date
    seed: int
    judge_merchant_id: str


# ============================================================================ helpers
def warm_up() -> None:
    """Called by app.main at start-up: load E5 and precompute the item embeddings."""
    # Imported dynamically: the service layer does not depend on the API layer at type-check time.
    deps = importlib.import_module("app.api.deps")
    embedding = importlib.import_module("app.api.v1.embedding")
    st = getattr(deps, "_STATE", None)
    if st is not None:
        index_for(embedding.embedder(), st.ref)


def _require_phase(phase: str, *allowed: Phase) -> None:
    if Phase(phase) not in allowed:
        raise DomainError(
            "PHASE_NOT_ALLOWED",
            "Thao tác không dùng được ở giai đoạn hiện tại",
            {"phase": phase, "allowed": [p.value for p in allowed]},
        )


def _snapshot(db: Session, sid: uuid.UUID, *allowed: Phase) -> Snapshot:
    sess = db.get(m.DemoSession, sid)
    if sess is None:
        raise DomainError("SESSION_NOT_FOUND", "Phiên không tồn tại hoặc đã hết hạn")
    if is_advancing(sess):
        raise DomainError("PHASE_NOT_ALLOWED", "Phiên đang tua đồng hồ, vui lòng chờ")
    if allowed:
        _require_phase(sess.phase, *allowed)
    return Snapshot(sid, sess.phase, sess.sim_now, sess.service_date, sess.seed, sess.judge_merchant_id)


def _log_runs(
    transaction: Transaction, sid: uuid.UUID, runs: Sequence[tuple[RunMeta, dict[str, Any], dict[str, Any]]]
) -> list[uuid.UUID]:
    with transaction() as db:
        if lock_session_row(db, sid) is None:
            raise DomainError("SESSION_NOT_FOUND", "Phiên không tồn tại hoặc đã hết hạn")
        return [log_ai(db, sid, meta, inp, out) for meta, inp, out in runs]


def _settings(db: Session, sid: uuid.UUID) -> dict[str, m.ItemSetting]:
    return {s.item_id: s for s in db.scalars(select(m.ItemSetting).where(m.ItemSetting.session_id == sid))}


def _remaining(
    db: Session, sid: uuid.UUID, settings: dict[str, m.ItemSetting], days: Iterable[date]
) -> dict[tuple[str, date], int]:
    """Remaining pre-order capacity per (item, day) — BR-07."""
    days = list(days)
    used: dict[tuple[str, date], int] = {}
    if days:
        rows = db.execute(
            select(m.Preorder.item_id, m.Preorder.service_date, func.sum(m.Preorder.qty))
            .where(
                m.Preorder.session_id == sid,
                m.Preorder.service_date.in_(days),
                m.Preorder.status.in_(preorder_service.COUNTED),
            )
            .group_by(m.Preorder.item_id, m.Preorder.service_date)
        ).all()
        used = {(i, d): int(q) for i, d, q in rows}
    return {
        (iid, d): max(0, s.preorder_capacity - used.get((iid, d), 0))
        for iid, s in settings.items()
        for d in days
    }


def _item_candidate(ref: RefData, setting: m.ItemSetting, available: int) -> Candidate:
    it = ref.items[setting.item_id]
    return Candidate(
        candidate_id=it.item_id,
        item_id=it.item_id,
        merchant_id=it.merchant_id,
        name=it.name,
        description=it.description,
        tags=it.tags,
        category=it.category,
        is_spicy=it.is_spicy,
        is_vegetarian=it.is_vegetarian,
        allergens=it.allergens,
        list_price_vnd=setting.list_price_vnd,
        price_vnd=setting.preorder_price_vnd,
        available=available,
        walk_distance_m=ref.merchants[it.merchant_id].walk_distance_m,
    )


def is_working_day(ref: RefData, d: date) -> bool:
    cal = ref.calendar.get(d)
    if cal is not None:
        return not cal.is_weekend and not cal.is_holiday
    return d.weekday() < 5


def orderable_days(ref: RefData, service_date: date, now: datetime) -> list[date]:
    """UC-B01 (2): up to 5 working days from the service date whose lock time is still ahead (BR-08)."""
    out: list[date] = []
    d = service_date
    for _ in range(SCAN_DAYS):
        if is_working_day(ref, d) and now < lock_time_for(d):
            out.append(d)
            if len(out) == MAX_PLAN_DAYS:
                break
        d += timedelta(days=1)
    return out


def _key_base(key: str) -> str:
    """Meal-plan keys are stored in String(80) and suffixed with ':<date>' for each pre-order."""
    return key if len(key) <= 64 else hashlib.sha256(key.encode()).hexdigest()[:64]


def exclusion_summary(excluded: Sequence[Excluded]) -> list[str]:
    """Template sentences: which constraints excluded how many items, plus how to relax (§7.4)."""
    counts = Counter(ex.reason.partition(":")[0] for ex in excluded)
    out = [
        f"{n} món bị loại vì {EXCLUSION_LABELS.get(code, code)}"
        for code, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    if "over_budget" in counts:
        out.append("Gợi ý: nới ngân sách mỗi suất để có thêm lựa chọn")
    if counts.keys() & SAFETY_CODES:
        out.append("Gợi ý: ràng buộc an toàn/dị ứng luôn được giữ nguyên; thử bớt các yêu cầu khác")
    if "avoid_keyword" in counts:
        out.append("Gợi ý: bớt từ khóa muốn tránh")
    return out


# ============================================================================ H1
def _intent_notes(meta: RunMeta, extra: Iterable[str] = ()) -> list[str]:
    notes = [NOTE_TEXT[n] for n in (*meta.notes, *extra) if n in NOTE_TEXT]
    if meta.fallback_used:
        notes.append(H1_FALLBACK_NOTE)
    return list(dict.fromkeys(notes))


def understand(
    text: str, screen: Screen, intent_override: dict[str, Any] | None, ai: AiContext
) -> tuple[BuyerIntent, RunMeta]:
    """H1, or the intent edited by the judge on the form (re-validated with the H1 schema)."""
    if intent_override is None:
        return parse_buyer_intent(text, screen, llm_gate=ai.llm_gate, settings=ai.settings)
    try:
        raw = BuyerIntent.model_validate(intent_override)
    except ValidationError as exc:
        raise DomainError(
            "VALIDATION_ERROR",
            "Yêu cầu đã sửa không đúng định dạng",
            {
                "violations": [
                    {
                        "code": "VALIDATION_ERROR",
                        "message": e["msg"],
                        "ref": ".".join(str(x) for x in e["loc"]),
                    }
                    for e in exc.errors()
                ]
            },
        ) from exc
    intent, notes = finalize_intent(raw, screen, understood=True)
    return intent, RunMeta("H1", H1_EDITED_VERSION, "ok", 0, notes=notes)


def _h1_run(
    text: str, screen: Screen, edited: bool, intent: BuyerIntent, meta: RunMeta
) -> tuple[RunMeta, dict[str, Any], dict[str, Any]]:
    return meta, {"screen": screen, "text": text, "edited": edited}, intent.model_dump(mode="json")


def _envelope(
    intent: BuyerIntent,
    meta: RunMeta,
    run_id: uuid.UUID | None,
    *,
    extra_notes: Iterable[str] = (),
    extra_fallback: bool = False,
) -> dict[str, Any]:
    return {
        "intent": intent.model_dump(mode="json"),
        "needs_clarification": intent.needs_clarification,
        "clarification_question": intent.clarification_question,
        "fallback_used": meta.fallback_used or extra_fallback,
        "ai_run_id": str(run_id) if run_id else None,
        "notes": _intent_notes(meta, extra_notes),
    }


def parse_intent(
    transaction: Transaction, sid: uuid.UUID, ai: AiContext, *, screen: Screen, text: str
) -> dict[str, Any]:
    """POST /buyer/intent (all phases)."""
    with transaction() as db:
        _snapshot(db, sid)
    intent, meta = understand(text, screen, None, ai)
    (run_id,) = _log_runs(transaction, sid, [_h1_run(text, screen, False, intent, meta)])
    return _envelope(intent, meta, run_id)


def _g1(
    intent: BuyerIntent, text: str, screen: Screen, cands: Sequence[Candidate], ai: AiContext
) -> RetrievalOut:
    sem = ai.semantic
    out = retrieve(intent, text, screen, cands, sem.embedder, sem.item_embeddings)
    if "e5_unavailable" in out.meta.notes:
        out = replace(out, meta=replace(out.meta, status="fallback", fallback_used=True))
    return out


def _g1_log(out: RetrievalOut, screen: Screen) -> tuple[RunMeta, dict[str, Any], dict[str, Any]]:
    return (
        out.meta,
        {"screen": screen, "candidates": len(out.scored) + len(out.excluded)},
        {
            "scored": [
                {"id": s.candidate.candidate_id, "score": s.score, "r": s.r, "v": s.v, "u": s.u}
                for s in out.scored[:20]
            ],
            "excluded": [{"id": e.candidate.candidate_id, "reason": e.reason} for e in out.excluded],
        },
    )


# ============================================================================ UC-B01 propose
def propose_meal_plan(
    transaction: Transaction,
    sid: uuid.UUID,
    ref: RefData,
    ai: AiContext,
    *,
    text: str,
    intent_override: dict[str, Any] | None = None,
    now_real: datetime | None = None,
) -> dict[str, Any]:
    """H1 → orderable days (BR-08) → G1 → T5 → ``meal_plan_proposals`` (no pre-order, no capacity)."""
    with transaction() as db:
        snap = _snapshot(db, sid)
        horizon = orderable_days(ref, snap.service_date, snap.sim_now)
        settings = _settings(db, sid)
        remaining = _remaining(db, sid, settings, horizon)
        taken = {d for d in horizon if preorder_service.buyer_has_day(db, sid, BUYER, d)}
    intent, h1 = understand(text, "meal_plan", intent_override, ai)
    h1_log = _h1_run(text, "meal_plan", intent_override is not None, intent, h1)
    if intent.needs_clarification:
        (run_id,) = _log_runs(transaction, sid, [h1_log])
        return {**_envelope(intent, h1, run_id), "proposal": None}

    days = [d for d in horizon if not intent.days or WEEKDAYS[d.weekday()] in intent.days]
    cands = [
        _item_candidate(ref, s, max((remaining[(iid, d)] for d in days if d not in taken), default=0))
        for iid, s in sorted(settings.items())
        if ref.items[iid].category not in NON_MEAL_CATEGORIES
    ]
    g1 = _g1(intent, text, "meal_plan", cands, ai)
    plan_in = [
        PlanDayIn(
            d.isoformat(),
            () if d in taken else tuple(s for s in g1.scored if remaining[(s.candidate.item_id, d)] >= 1),
        )
        for d in days
    ]
    t5 = plan_meals(plan_in, intent.variety == "no_repeat_plan", snap.seed)
    out_days: list[dict[str, Any]] = []
    for d, pd in zip(days, t5.days, strict=True):
        if pd.item_id is None:
            if d in taken:
                reason = EMPTY_DUPLICATE
            elif not g1.scored:
                reason = "; ".join(["Không có món phù hợp", *exclusion_summary(g1.excluded)[:2]])
            elif not any(remaining[(s.candidate.item_id, d)] >= 1 for s in g1.scored):
                reason = EMPTY_SOLD_OUT
            else:
                reason = pd.empty_reason or EMPTY_SOLD_OUT
            out_days.append(_plan_day(ref, d, None, None, None, [], reason))
            continue
        s = settings[pd.item_id]
        out_days.append(
            _plan_day(ref, d, pd.item_id, s.preorder_price_vnd, s.list_price_vnd, list(pd.reasons), None)
        )
    total = sum(int(x["price_vnd"] or 0) for x in out_days)
    budget = intent.budget_per_meal_vnd
    assert budget is not None  # required on the meal_plan screen (§7.2)
    runs = [
        h1_log,
        _g1_log(g1, "meal_plan"),
        (t5.meta, {"days": [d.isoformat() for d in days], "variety": intent.variety}, {"days": out_days}),
    ]
    extra_fallback = g1.meta.fallback_used or t5.meta.fallback_used
    extra_notes = g1.meta.notes
    empty = all(x["item_id"] is None for x in out_days)
    with transaction() as db:
        if lock_session_row(db, sid) is None:
            raise DomainError("SESSION_NOT_FOUND", "Phiên không tồn tại hoặc đã hết hạn")
        run_ids = [log_ai(db, sid, meta, inp, out) for meta, inp, out in runs]
        proposal: dict[str, Any] | None = None
        if not empty:
            created = now_real or utcnow()
            payload = {"days": out_days, "total_vnd": total, "relaxations": list(t5.relaxations)}
            row = m.MealPlanProposal(
                session_id=sid,
                buyer_id=BUYER,
                request_text=text[:500],
                intent=intent.model_dump(mode="json"),
                budget_per_meal_vnd=budget,
                ai_run_id=run_ids[0],
                payload=payload,
                created_at=created,
                expires_at=created + PROPOSAL_TTL,
                used=False,
            )
            db.add(row)
            db.flush()
            proposal = {
                "proposal_id": str(row.proposal_id),
                "budget_per_meal_vnd": budget,
                "expires_at": row.expires_at,
                **payload,
            }
    if empty:
        raise DomainError(
            "EMPTY_PLAN",
            "Không ngày nào có món phù hợp. Hãy nới ngân sách hoặc bớt ràng buộc.",
            {
                "intent": intent.model_dump(mode="json"),
                "days": out_days,
                "suggestions": exclusion_summary(g1.excluded),
                "ai_run_id": str(run_ids[0]),
            },
        )
    env = _envelope(intent, h1, run_ids[0], extra_notes=extra_notes, extra_fallback=extra_fallback)
    return {**env, "proposal": proposal}


def _plan_day(
    ref: RefData,
    d: date,
    item_id: str | None,
    price: int | None,
    list_price: int | None,
    reasons: list[str],
    empty_reason: str | None,
) -> dict[str, Any]:
    it = ref.items[item_id] if item_id else None
    return {
        "date": d.isoformat(),
        "item_id": item_id,
        "item_name": it.name if it else None,
        "merchant_id": it.merchant_id if it else None,
        "merchant_name": ref.merchants[it.merchant_id].name if it else None,
        "price_vnd": price,
        "list_price_vnd": list_price,
        "reasons": reasons,
        "empty_reason": empty_reason,
    }


# ============================================================================ UC-B01 confirm
def confirm_meal_plan(
    db: Session,
    sess: m.DemoSession,
    ref: RefData,
    *,
    proposal_id: uuid.UUID,
    idempotency_key: str,
    now_real: datetime | None = None,
) -> dict[str, Any]:
    """All-or-nothing: re-check lock, duplicate day, price and capacity of every day (BR-07/08/18/26)."""
    sid = sess.session_id
    prop = db.get(m.MealPlanProposal, proposal_id)
    if prop is None or prop.session_id != sid or prop.buyer_id != BUYER:
        raise DomainError("NOT_FOUND", "Không tìm thấy đề xuất gói")
    if prop.used or (now_real or utcnow()) >= prop.expires_at:
        raise DomainError("PROPOSAL_EXPIRED", "Đề xuất đã hết hạn hoặc đã dùng, vui lòng lập lại gói")
    now = sess.sim_now
    days = [x for x in prop.payload["days"] if x.get("item_id")]
    conflicts: list[dict[str, str]] = []
    for x in days:
        d = date.fromisoformat(x["date"])
        iid = str(x["item_id"])
        setting = db.get(m.ItemSetting, (sid, iid))
        assert setting is not None
        if now >= lock_time_for(d):
            conflicts.append({"date": x["date"], "reason": "locked"})
        if preorder_service.buyer_has_day(db, sid, BUYER, d):
            conflicts.append({"date": x["date"], "reason": "duplicate_day"})
        if setting.preorder_price_vnd != x["price_vnd"]:
            conflicts.append({"date": x["date"], "reason": "price_changed"})
        if preorder_service.capacity_used(db, sid, iid, d) + 1 > setting.preorder_capacity:
            conflicts.append({"date": x["date"], "reason": "capacity_full"})
    if conflicts:
        raise DomainError(
            "PROPOSAL_CONFLICT",
            "Gói đã thay đổi so với lúc đề xuất, vui lòng lập lại gói",
            {"conflicts": conflicts},
        )
    base = _key_base(idempotency_key)
    plan = m.MealPlan(
        session_id=sid,
        buyer_id=BUYER,
        request_text=prop.request_text,
        intent=prop.intent,
        budget_per_meal_vnd=prop.budget_per_meal_vnd,
        status=MealPlanStatus.ACTIVE.value,
        idempotency_key=base,
        ai_run_id=prop.ai_run_id,
    )
    db.add(plan)
    db.flush()
    created = [
        preorder_service.create_preorder(
            db,
            sess,
            ref,
            buyer_id=BUYER,
            item_id=str(x["item_id"]),
            service_date=date.fromisoformat(x["date"]),
            expected_unit_price_vnd=int(x["price_vnd"]),
            source=PreorderSource.MEAL_PLAN,
            idempotency_key=f"{base}:{x['date']}",
            now=now,
            plan_id=plan.plan_id,
            check_br09=False,  # BR-09 only gates same-day orders (T−1 20:00 → T 10:00)
        )
        for x in days
    ]
    prop.used = True
    db.flush()
    return {
        "plan_id": str(plan.plan_id),
        "preorders": [preorder_view(p, sess, ref) for p in created],
        "total_vnd": sum(p.unit_price_vnd * p.qty for p in created),
    }


# ============================================================================ UC-B02
def _own_preorder(db: Session, sess: m.DemoSession, preorder_id: uuid.UUID) -> m.Preorder:
    p = db.get(m.Preorder, preorder_id)
    if p is None or p.session_id != sess.session_id or p.buyer_id != BUYER:
        raise DomainError("NOT_FOUND", "Không tìm thấy suất đặt trước")
    return p


def _ensure_modifiable(p: m.Preorder, now: datetime) -> None:
    if p.status != PreorderStatus.HELD.value or now >= lock_time_for(p.service_date):
        raise DomainError(
            "LOCKED", "Suất đã khóa, không sửa/hủy được", {"lock_at": lock_time_for(p.service_date)}
        )


def modify_preorder(
    db: Session,
    sess: m.DemoSession,
    ref: RefData,
    preorder_id: uuid.UUID,
    *,
    item_id: str,
    expected_unit_price_vnd: int,
    idempotency_key: str,
) -> dict[str, Any]:
    """Change the item of a held pre-order = cancel + new pre-order in one transaction (UC-B02)."""
    p = _own_preorder(db, sess, preorder_id)
    if item_id not in ref.items:
        raise DomainError("NOT_FOUND", "Món không tồn tại")
    _ensure_modifiable(p, sess.sim_now)
    if item_id == p.item_id:
        raise DomainError("VALIDATION_ERROR", "Hãy chọn một món khác với món hiện tại")
    preorder_service.cancel_preorder(db, sess, p, sess.sim_now)
    new = preorder_service.create_preorder(
        db,
        sess,
        ref,
        buyer_id=BUYER,
        item_id=item_id,
        service_date=p.service_date,
        expected_unit_price_vnd=expected_unit_price_vnd,
        source=PreorderSource.MEAL_PLAN,
        idempotency_key=idempotency_key,
        now=sess.sim_now,
        plan_id=p.plan_id,
        check_br09=False,
    )
    return preorder_view(new, sess, ref)


def cancel_preorder(db: Session, sess: m.DemoSession, ref: RefData, preorder_id: uuid.UUID) -> dict[str, Any]:
    p = _own_preorder(db, sess, preorder_id)
    _ensure_modifiable(p, sess.sim_now)
    preorder_service.cancel_preorder(db, sess, p, sess.sim_now)
    return preorder_view(p, sess, ref)


def alternatives(db: Session, sess: m.DemoSession, ref: RefData, preorder_id: uuid.UUID) -> dict[str, Any]:
    """Other items of the same day still accepting pre-orders, with p_pre (UC-B02)."""
    p = _own_preorder(db, sess, preorder_id)
    _ensure_modifiable(p, sess.sim_now)
    settings = _settings(db, sess.session_id)
    rem = _remaining(db, sess.session_id, settings, [p.service_date])
    out = []
    for iid, s in sorted(settings.items()):
        it = ref.items[iid]
        left = rem[(iid, p.service_date)]
        if iid == p.item_id or left < 1 or it.category in NON_MEAL_CATEGORIES:
            continue
        out.append(
            {
                "item_id": iid,
                "item_name": it.name,
                "merchant_id": it.merchant_id,
                "merchant_name": ref.merchants[it.merchant_id].name,
                "preorder_price_vnd": s.preorder_price_vnd,
                "list_price_vnd": s.list_price_vnd,
                "remaining_capacity": left,
            }
        )
    return {
        "preorder_id": str(p.preorder_id),
        "service_date": p.service_date.isoformat(),
        "alternatives": out,
    }


# ============================================================================ UC-B03
SAME_DAY_PHASES = (Phase.P2, Phase.P3)


def search_same_day(
    transaction: Transaction,
    sid: uuid.UUID,
    ref: RefData,
    ai: AiContext,
    *,
    text: str,
    intent_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """H1 (same_day) → G1 over day-T items still accepting orders (capacity BR-07 and BR-09)."""
    with transaction() as db:
        snap = _snapshot(db, sid, *SAME_DAY_PHASES)
        d = snap.service_date
        settings = _settings(db, sid)
        remaining = _remaining(db, sid, settings, [d])
        cands = []
        for iid, s in sorted(settings.items()):
            if ref.items[iid].category in NON_MEAL_CATEGORIES:
                continue
            left = remaining[(iid, d)]
            if left > 0 and preorder_service.br09_violations(
                db, sid, ref, ref.items[iid].merchant_id, d, {iid: 1}
            ):
                left = 0  # the merchant has no ingredients/capacity for one more (BR-09)
            cands.append(_item_candidate(ref, s, left))
        duplicate = preorder_service.buyer_has_day(db, sid, BUYER, d)
    intent, h1 = understand(text, "same_day", intent_override, ai)
    h1_log = _h1_run(text, "same_day", intent_override is not None, intent, h1)
    base = {"service_date": d.isoformat(), "already_has_preorder": duplicate}
    if intent.needs_clarification:
        (run_id,) = _log_runs(transaction, sid, [h1_log])
        return {
            **_envelope(intent, h1, run_id),
            **base,
            "results": [],
            "no_match": False,
            "no_match_reasons": [],
        }
    g1 = _g1(intent, text, "same_day", cands, ai)
    run_ids = _log_runs(transaction, sid, [h1_log, _g1_log(g1, "same_day")])
    results = [
        {
            "item_id": s.candidate.item_id,
            "item_name": s.candidate.name,
            "merchant_id": s.candidate.merchant_id,
            "merchant_name": ref.merchants[s.candidate.merchant_id].name,
            "walk_distance_m": s.candidate.walk_distance_m,
            "preorder_price_vnd": s.candidate.price_vnd,
            "list_price_vnd": s.candidate.list_price_vnd,
            "remaining_capacity": s.candidate.available,
            "score": s.score,
            "reasons": list(s.reasons),
        }
        for s in g1.scored[:MAX_RESULTS]
    ]
    env = _envelope(intent, h1, run_ids[0], extra_notes=g1.meta.notes, extra_fallback=g1.meta.fallback_used)
    return {
        **env,
        **base,
        "results": results,
        "no_match": not results,
        "no_match_reasons": exclusion_summary(g1.excluded) if not results else [],
    }


def order_same_day(
    db: Session,
    sess: m.DemoSession,
    ref: RefData,
    *,
    item_id: str,
    expected_unit_price_vnd: int,
    idempotency_key: str,
) -> dict[str, Any]:
    """UC-B03: price (BR-18), duplicate day (BR-26), capacity (BR-07), BR-09 → ``locked`` at once."""
    if item_id not in ref.items:
        raise DomainError("NOT_FOUND", "Món không tồn tại")
    _require_phase(sess.phase, *SAME_DAY_PHASES)
    p = preorder_service.create_preorder(
        db,
        sess,
        ref,
        buyer_id=BUYER,
        item_id=item_id,
        service_date=sess.service_date,
        expected_unit_price_vnd=expected_unit_price_vnd,
        source=PreorderSource.SAME_DAY,
        idempotency_key=idempotency_key,
        now=sess.sim_now,
        check_br09=True,
    )
    return preorder_view(p, sess, ref)


# ============================================================================ UC-B04
@dataclass(frozen=True)
class _OfferSnap:
    offer_id: str
    item_id: str
    merchant_id: str
    price_vnd: int
    list_price_vnd: int
    qty_remaining: int
    window_end: datetime


def search_golden_hour(
    transaction: Transaction,
    sid: uuid.UUID,
    ref: RefData,
    ai: AiContext,
    *,
    text: str,
    intent_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """H1 (golden_hour) → G1 over visible offers → T6: up to 3 combos of N portions at one merchant."""
    with transaction() as db:
        snap = _snapshot(db, sid, Phase.P7)
        offers = [
            _OfferSnap(
                str(o.offer_id),
                o.item_id,
                o.merchant_id,
                o.price_vnd,
                o.list_price_vnd,
                o.qty_remaining,
                o.window_end,
            )
            for o in gh.visible_offers(db, sid, snap.sim_now)
        ]
    intent, h1 = understand(text, "golden_hour", intent_override, ai)
    h1_log = _h1_run(text, "golden_hour", intent_override is not None, intent, h1)
    if intent.needs_clarification:
        (run_id,) = _log_runs(transaction, sid, [h1_log])
        return {**_envelope(intent, h1, run_id), "combos": [], "no_match": False, "no_match_reasons": []}
    by_id = {o.offer_id: o for o in offers}
    cands = [
        Candidate(
            candidate_id=o.offer_id,
            item_id=o.item_id,
            merchant_id=o.merchant_id,
            name=ref.items[o.item_id].name,
            description=ref.items[o.item_id].description,
            tags=ref.items[o.item_id].tags,
            category=ref.items[o.item_id].category,
            is_spicy=ref.items[o.item_id].is_spicy,
            is_vegetarian=ref.items[o.item_id].is_vegetarian,
            allergens=ref.items[o.item_id].allergens,
            list_price_vnd=o.list_price_vnd,
            price_vnd=o.price_vnd,
            available=o.qty_remaining,
            walk_distance_m=ref.merchants[o.merchant_id].walk_distance_m,
        )
        for o in offers
    ]
    g1 = _g1(intent, text, "golden_hour", cands, ai)
    people = intent.people or 1
    budget = intent.budget_total_vnd
    t6 = best_combos(list(g1.scored), people, budget)
    scored = {s.candidate.candidate_id: s for s in g1.scored}
    combos = []
    for c in t6.combos:
        lines: list[dict[str, Any]] = []
        hard: list[str] = []
        for ln in c.lines:
            o = by_id[ln.candidate_id]
            lines.append(
                {
                    "offer_id": o.offer_id,
                    "item_id": o.item_id,
                    "item_name": ref.items[o.item_id].name,
                    "qty": ln.qty,
                    "unit_price_vnd": ln.unit_price_vnd,
                    "list_price_vnd": o.list_price_vnd,
                }
            )
            hard += [r for r in scored[ln.candidate_id].reasons if not r.startswith("Tiết kiệm")]
        list_total = sum(int(x["list_price_vnd"]) * int(x["qty"]) for x in lines)
        reasons = [f"Đủ {people} suất ở cùng một quán, lấy một lần"]
        if budget is not None:
            reasons.append(f"Vừa ngân sách: {format_vnd(c.total_vnd)} ≤ {format_vnd(budget)}")
        if c.saving_vnd > 0:
            reasons.append(f"Tiết kiệm {format_vnd(c.saving_vnd)} so với giá thường")
        reasons.append("Nấu lúc 16:00 hôm nay (mẻ chiều)")
        reasons += list(dict.fromkeys(hard))
        combos.append(
            {
                "merchant_id": c.merchant_id,
                "merchant_name": ref.merchants[c.merchant_id].name,
                "walk_distance_m": ref.merchants[c.merchant_id].walk_distance_m,
                "cooked_at": at(snap.service_date, DINNER_BATCH_TIME).isoformat(),
                "window_end": min(by_id[ln.candidate_id].window_end for ln in c.lines).isoformat(),
                "lines": lines,
                "total_vnd": c.total_vnd,
                "list_total_vnd": list_total,
                "saving_vnd": c.saving_vnd,
                "score": c.score,
                "reasons": reasons,
            }
        )
    no_match_reasons: list[str] = []
    if not combos:
        if not offers:
            no_match_reasons.append("Hiện chưa có ưu đãi giờ vàng nào đang mở")
        no_match_reasons += [n.removeprefix("no_match: ") for n in t6.meta.notes if n.startswith("no_match")]
        no_match_reasons += exclusion_summary(g1.excluded)
        if budget is not None:
            no_match_reasons.append("Gợi ý: tăng ngân sách hoặc giảm số người")
    run_ids = _log_runs(
        transaction,
        sid,
        [
            h1_log,
            _g1_log(g1, "golden_hour"),
            (t6.meta, {"people": people, "budget_total_vnd": budget}, {"combos": combos}),
        ],
    )
    env = _envelope(intent, h1, run_ids[0], extra_notes=g1.meta.notes, extra_fallback=g1.meta.fallback_used)
    return {**env, "combos": combos, "no_match": not combos, "no_match_reasons": no_match_reasons}


# ============================================================================ UC-B05
def reserve(
    db: Session,
    sess: m.DemoSession,
    ref: RefData,
    *,
    lines: Sequence[tuple[uuid.UUID, int, int]],
    idempotency_key: str,
) -> dict[str, Any]:
    """One all-or-nothing reservation group (BR-22) with price re-check (BR-18) and hold limit (BR-28)."""
    for oid, _, _ in lines:
        o = db.get(m.GoldenHourOffer, oid)
        if o is None or o.session_id != sess.session_id:
            raise DomainError("NOT_FOUND", "Không tìm thấy ưu đãi", {"offer_id": str(oid)})
    _require_phase(sess.phase, Phase.P7)
    group = gh.reserve(
        db,
        sess,
        buyer_id=BUYER,
        lines=[(oid, qty, expected) for oid, qty, expected in lines],
        idempotency_key=idempotency_key,
        now=sess.sim_now,
    )
    return reservation_view(db, group, sess, ref)


def _own_group(db: Session, sess: m.DemoSession, group_id: uuid.UUID) -> m.ReservationGroup:
    g = db.get(m.ReservationGroup, group_id)
    if g is None or g.session_id != sess.session_id or g.buyer_id != BUYER:
        raise DomainError("NOT_FOUND", "Không tìm thấy nhóm đặt giữ")
    return g


def cancel_reservation(db: Session, sess: m.DemoSession, ref: RefData, group_id: uuid.UUID) -> dict[str, Any]:
    g = _own_group(db, sess, group_id)
    _require_phase(sess.phase, Phase.P7)
    if g.status == ReservationStatus.EXPIRED.value:
        raise DomainError("HOLD_EXPIRED", "Nhóm đặt giữ đã hết hạn")
    gh.cancel_group(db, g)
    return reservation_view(db, g, sess, ref)


# ============================================================================ UC-B06
def preorder_view(p: m.Preorder, sess: m.DemoSession, ref: RefData) -> dict[str, Any]:
    lock_at = lock_time_for(p.service_date)
    return {
        "preorder_id": str(p.preorder_id),
        "service_date": p.service_date.isoformat(),
        "item_id": p.item_id,
        "item_name": ref.items[p.item_id].name,
        "merchant_id": p.merchant_id,
        "merchant_name": ref.merchants[p.merchant_id].name,
        "is_judge_merchant": p.merchant_id == sess.judge_merchant_id,
        "qty": p.qty,
        "unit_price_vnd": p.unit_price_vnd,
        "list_price_vnd": p.list_price_vnd,
        "saving_vnd": max(0, (p.list_price_vnd - p.unit_price_vnd) * p.qty),
        "source": p.source,
        "status": p.status,
        "pickup_code": p.pickup_code,
        "picked_up_by": p.picked_up_by,
        "lock_at": lock_at,
        "can_modify": p.status == PreorderStatus.HELD.value and sess.sim_now < lock_at,
        "payment_status": p.payment_status,
        "plan_id": str(p.plan_id) if p.plan_id else None,
    }


def reservation_view(db: Session, g: m.ReservationGroup, sess: m.DemoSession, ref: RefData) -> dict[str, Any]:
    lines: list[dict[str, Any]] = []
    for ln in db.scalars(
        select(m.ReservationLine)
        .where(m.ReservationLine.group_id == g.group_id)
        .order_by(m.ReservationLine.offer_id)
    ):
        o = db.get(m.GoldenHourOffer, ln.offer_id)
        assert o is not None
        lines.append(
            {
                "offer_id": str(o.offer_id),
                "item_id": o.item_id,
                "item_name": ref.items[o.item_id].name,
                "qty": ln.qty,
                "unit_price_vnd": ln.unit_price_vnd,
                "list_price_vnd": o.list_price_vnd,
            }
        )
    list_total = sum(int(x["list_price_vnd"]) * int(x["qty"]) for x in lines)
    return {
        "group_id": str(g.group_id),
        "merchant_id": g.merchant_id,
        "merchant_name": ref.merchants[g.merchant_id].name,
        "is_judge_merchant": g.merchant_id == sess.judge_merchant_id,
        "status": g.status,
        "pickup_code": g.pickup_code,
        "hold_expires_at": g.hold_expires_at,
        "total_vnd": g.total_vnd,
        "list_total_vnd": list_total,
        "saving_vnd": max(0, list_total - g.total_vnd),
        "payment_status": g.payment_status,
        "picked_up_by": g.picked_up_by,
        "lines": lines,
    }


def _my_preorders(db: Session, sid: uuid.UUID) -> list[m.Preorder]:
    return list(
        db.scalars(
            select(m.Preorder)
            .where(m.Preorder.session_id == sid, m.Preorder.buyer_id == BUYER)
            .order_by(m.Preorder.service_date, m.Preorder.sim_created_at, m.Preorder.preorder_id)
        )
    )


def _my_groups(db: Session, sid: uuid.UUID) -> list[m.ReservationGroup]:
    return list(
        db.scalars(
            select(m.ReservationGroup)
            .where(m.ReservationGroup.session_id == sid, m.ReservationGroup.buyer_id == BUYER)
            .order_by(m.ReservationGroup.sim_created_at, m.ReservationGroup.group_id)
        )
    )


def orders(db: Session, sess: m.DemoSession, ref: RefData) -> dict[str, Any]:
    sid = sess.session_id
    return {
        "preorders": [preorder_view(p, sess, ref) for p in _my_preorders(db, sid)],
        "reservations": [reservation_view(db, g, sess, ref) for g in _my_groups(db, sid)],
    }


ACTIVE_GROUP = (ReservationStatus.HELD.value, ReservationStatus.PICKED_UP.value)


def impact(db: Session, sess: m.DemoSession, ref: RefData) -> dict[str, Any]:
    """Savings vs list price over active / picked-up orders (refunded ones excluded) and portions rescued."""
    sid = sess.session_id
    pre = [p for p in _my_preorders(db, sid) if p.status != PreorderStatus.CANCELLED.value]
    saving = sum(max(0, (p.list_price_vnd - p.unit_price_vnd) * p.qty) for p in pre)
    groups = [g for g in _my_groups(db, sid) if g.status in ACTIVE_GROUP]
    rescued = 0
    gh_saving = 0
    for g in groups:
        view = reservation_view(db, g, sess, ref)
        gh_saving += int(view["saving_vnd"])
        if g.status == ReservationStatus.PICKED_UP.value:
            rescued += sum(int(x["qty"]) for x in view["lines"])
    return {
        "saving_vnd": saving + gh_saving,
        "preorder_saving_vnd": saving,
        "gh_saving_vnd": gh_saving,
        "gh_portions_rescued": rescued,
        "preorders_count": len(pre),
        "reservations_count": len(groups),
    }


def self_pickup(db: Session, sess: m.DemoSession, ref: RefData, order_id: uuid.UUID) -> dict[str, Any]:
    """ "Tôi đã đến lấy (mô phỏng)": the simulated merchant confirms at once; the judge's own merchant
    (M01) must confirm with the pickup code in the merchant role (MERCHANT_CONFIRM_REQUIRED)."""
    now = sess.sim_now
    p = db.get(m.Preorder, order_id)
    if p is not None and p.session_id == sess.session_id and p.buyer_id == BUYER:
        _require_phase(sess.phase, Phase.P5)
        if p.status != PreorderStatus.LOCKED.value:
            raise DomainError("LOCKED", "Suất không ở trạng thái chờ lấy", {"status": p.status})
        if not (at(p.service_date, PICKUP_START) <= now < at(p.service_date, PICKUP_END)):
            raise DomainError("OUTSIDE_PICKUP_WINDOW", "Ngoài khung giờ lấy suất (11:00–13:30)")
        if p.merchant_id == sess.judge_merchant_id:
            raise DomainError(
                "MERCHANT_CONFIRM_REQUIRED",
                "Đơn ở quán của bạn: hãy chuyển sang vai quán và nhập mã lấy món",
                {"pickup_code": p.pickup_code},
            )
        preorder_service.pick_up_preorder(db, sess, p, now, PickedUpBy.AUTO_AGENT)
        return {"order_id": str(p.preorder_id), "owner_type": "preorder", "picked_up_by": p.picked_up_by}
    g = _own_group(db, sess, order_id)
    _require_phase(sess.phase, Phase.P7)
    if g.status == ReservationStatus.EXPIRED.value or (
        g.status == ReservationStatus.HELD.value and now >= g.hold_expires_at
    ):
        raise DomainError("HOLD_EXPIRED", "Nhóm đặt giữ đã hết hạn")
    if g.status != ReservationStatus.HELD.value:
        raise DomainError("LOCKED", "Nhóm đặt giữ không còn hiệu lực", {"status": g.status})
    if g.merchant_id == sess.judge_merchant_id:
        raise DomainError(
            "MERCHANT_CONFIRM_REQUIRED",
            "Đơn ở quán của bạn: hãy chuyển sang vai quán và nhập mã lấy món",
            {"pickup_code": g.pickup_code},
        )
    gh.pick_up_group(db, sess, g, now, PickedUpBy.AUTO_AGENT)
    return {"order_id": str(g.group_id), "owner_type": "reservation_group", "picked_up_by": g.picked_up_by}
