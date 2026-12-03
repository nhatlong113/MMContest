"""Simulated clock (§2.2, §9.1, UC-C02): one clock point at a time, each in its own transaction.

Moving from point i to i+1 runs the jobs of §5 (UC-S01…S10) in time order. Before leaving — or right
after entering — P1, P4 and P6, the judge's merchant (M01) must have decided; ``approvals`` may
pre-authorise exactly those choices, otherwise the advance stops at that phase (status "stopped").
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.ai.groupbuy import solve_standalone
from app.db import models as m
from app.db.engine import lock_session_row
from app.domain.core import CLOCK, PICKUP_END, ClockPoint, at, clock_point, target_point
from app.domain.enums import ApprovedBy, Batch, DecidedBy, ParticipationChoice, Phase, PickedUpBy, Step
from app.services import (
    cookplan_service,
    dayclose_service,
    forecast_service,
    ghrec_service,
    groupbuy_service,
    inventory,
    kitchen_service,
    needs_service,
    preorder_service,
)
from app.services import goldenhour_service as gh
from app.services.errors import DomainError
from app.services.refdata import RefData
from app.services.session_service import bump_version, notify, utcnow
from app.sim import agents, baseline, market

ADVANCING_STALE_AFTER = timedelta(minutes=5)
DECISION_PHASES = {Phase.P1: "needs", Phase.P4: "cook_plan", Phase.P6: "golden_hour"}


@dataclass(frozen=True)
class ClockConfig:
    data_dir: Path
    models_dir: Path


@dataclass
class Job:
    name: str
    phase: str
    summary: str

    def as_dict(self) -> dict[str, str | None]:
        step = self.phase if self.phase in {s.value for s in Step} else None
        return {
            "name": self.name,
            "phase": "P7" if step else self.phase,
            "step": step,
            "summary": self.summary,
        }


@dataclass
class AdvanceResult:
    status: str  # advanced | stopped
    stopped_at: str | None
    jobs: list[Job] = field(default_factory=list)


def current_point(sess: m.DemoSession) -> ClockPoint:
    return clock_point(Phase(sess.phase), Step(sess.step) if sess.step else None)


def is_advancing(sess: m.DemoSession, now: datetime | None = None) -> bool:
    """A crashed advance must not block the session forever."""
    if not sess.advancing:
        return False
    since = sess.advancing_since or sess.last_seen_at
    return (now or utcnow()) - since < ADVANCING_STALE_AFTER


# ----------------------------------------------------------------------------- decisions
def judge_decided(db: Session, sess: m.DemoSession, ref: RefData, phase: Phase) -> bool:
    if phase == Phase.P1:
        return needs_service.judge_decided(db, sess, ref)
    if phase == Phase.P4:
        return cookplan_service.judge_decided(db, sess)
    if phase == Phase.P6:
        return ghrec_service.judge_decided(db, sess, ref)
    return True


def pending_kind(db: Session, sess: m.DemoSession, ref: RefData) -> str | None:
    phase = Phase(sess.phase)
    if phase in DECISION_PHASES and not judge_decided(db, sess, ref, phase):
        return DECISION_PHASES[phase]
    return None


def apply_approval(
    db: Session, sess: m.DemoSession, ref: RefData, cfg: ClockConfig, phase: Phase, approvals: dict[str, Any]
) -> bool:
    """Apply a pre-authorised choice for ``phase`` if one was sent. Returns True when applied."""
    now = sess.sim_now
    if phase == Phase.P1 and "p1" in approvals:
        a = approvals["p1"]
        needs_service.confirm(
            db,
            sess,
            ref,
            choice=ParticipationChoice(a["choice"]),
            alpha=a.get("alpha"),
            confirmed=None,
            data_dir=cfg.data_dir,
            now=now,
            decided_by=DecidedBy.MERCHANT,
        )
        return True
    if phase == Phase.P4 and "p4" in approvals:
        if approvals["p4"].get("choice") != "accept_recommendation":
            raise DomainError("VALIDATION_ERROR", "p4 chỉ nhận accept_recommendation")
        cookplan_service.approve(db, sess, ref, sess.judge_merchant_id, None, by=ApprovedBy.MERCHANT, now=now)
        return True
    if phase == Phase.P6 and "p6" in approvals:
        a = approvals["p6"]
        choice = a.get("choice")
        if choice == "accept_recommendation" and a.get("safety_attested") is not True:
            raise DomainError("SAFETY_NOT_ATTESTED", "Cần xác nhận an toàn thực phẩm (BR-19)")
        for rec in ghrec_service.pending_for_judge(db, sess, ref):
            if choice == "accept_recommendation":
                ghrec_service.accept(db, sess, ref, rec, PickedUpBy.MERCHANT, now)
            elif choice == "no_golden_hour":
                gh.decline(db, sess, rec.rec_id)
            else:
                raise DomainError("VALIDATION_ERROR", "p6 không hợp lệ")
        return True
    return False


# ----------------------------------------------------------------------------- transitions
def _sim(
    db: Session,
    sess: m.DemoSession,
    ref: RefData,
    start: datetime,
    end: datetime,
    jobs: list[Job],
    phase: str,
) -> None:
    stats = market.simulate(db, sess, ref, start, end)
    gh.expire_holds(db, sess.session_id, end)
    jobs.append(
        Job(
            "simulate",
            phase,
            f"{start:%H:%M}–{end:%H:%M}: bán vãng lai {stats.walk_in_sold}, lỡ khách {stats.walk_in_lost}, "
            f"lấy suất đặt trước {stats.preorder_picked}, giờ vàng (tác nhân) {stats.gh_agent_sold}",
        )
    )


def run_transition(
    db: Session, sess: m.DemoSession, ref: RefData, cfg: ClockConfig, nxt: ClockPoint
) -> list[Job]:
    """Every job of the move from the current point to ``nxt`` (same order as §2.2 / §5 S-table)."""
    jobs: list[Job] = []
    prev = sess.sim_now
    d = sess.service_date
    label = nxt.step.value if nxt.step else nxt.phase.value
    t = nxt.sim_at

    if nxt.phase == Phase.P5:
        _sim(db, sess, ref, prev, t, jobs, label)
    elif nxt.phase == Phase.P6:
        noon_end = at(d, PICKUP_END)
        _sim(db, sess, ref, prev, noon_end, jobs, label)
        n = preorder_service.process_no_shows(db, sess, d, noon_end)
        jobs.append(Job("no_show", label, f"13:30: {n} suất không đến lấy, trả về tồn mẻ trưa"))
        _sim(db, sess, ref, noon_end, t, jobs, label)
    elif nxt.phase in (Phase.P7, Phase.P8):
        _sim(db, sess, ref, prev, t, jobs, label)

    sess.sim_now = t
    sess.phase = nxt.phase.value
    sess.step = nxt.step.value if nxt.step else None
    locked = preorder_service.lock_due(db, sess, t)
    if locked:
        jobs.append(Job("lock_preorders", label, f"Khóa {locked} suất đặt trước"))

    if nxt.phase == Phase.P1:
        forecast_service.run_forecasts(db, sess, ref, data_dir=cfg.data_dir, models_dir=cfg.models_dir)
        needs_service.compute_all_on_p1(db, sess, ref, data_dir=cfg.data_dir, now=t)
        jobs.append(Job("forecast_needs", label, "Dự báo ngày T và nhu cầu nguyên liệu của mọi quán"))
    elif nxt.phase == Phase.P2:
        groupbuy_service.solve_cycle(db, sess, ref, t)
        jobs.append(Job("groupbuy", label, "Chốt gom đơn và đặt hàng nhà cung cấp"))
    elif nxt.phase == Phase.P3:
        placed, rejected = agents.place_same_day(db, sess, ref, window=0, now=t)
        lots = groupbuy_service.deliver(db, sess, ref, t)
        written_off = inventory.expire_before(db, sess.session_id, d, t)
        jobs.append(
            Job(
                "same_day_agents",
                label,
                f"Đặt trong ngày (20:00–06:00): {placed} suất, bị từ chối {rejected}",
            )
        )
        jobs.append(
            Job(
                "deliveries",
                label,
                f"Nhận {lots} lô hàng; loại nguyên liệu hết hạn trị giá {written_off:,}đ".replace(",", "."),
            )
        )
    elif nxt.phase == Phase.P4:
        placed, rejected = agents.place_same_day(db, sess, ref, window=1, now=t)
        cookplan_service.recommend_all_and_auto_approve(db, sess, ref, t)
        jobs.append(
            Job(
                "same_day_agents",
                label,
                f"Đặt trong ngày (06:00–10:00): {placed} suất, bị từ chối {rejected}",
            )
        )
        jobs.append(Job("cook_plan", label, "Đóng đặt trong ngày; tính kế hoạch nấu hai mẻ cho mọi quán"))
    elif nxt.phase == Phase.P6:
        discarded = kitchen_service.discard_batch(db, sess, ref, Batch.LUNCH, t)
        kitchen_service.cook_dinner_all(db, sess, ref, t)
        ghrec_service.recommend_all_on_p6(db, sess, ref, t)
        jobs.append(Job("lunch_expiry", label, f"16:00: bỏ {discarded} suất mẻ trưa hết thời hạn giữ"))
        jobs.append(Job("dinner_cook", label, "Nấu mẻ chiều theo kế hoạch đã duyệt; tính đề xuất giờ vàng"))
    elif nxt.phase == Phase.P8:
        gh.close_offers(db, sess.session_id, t)
        quotas = groupbuy_service.quotas_for(db, sess, ref)
        base = baseline.run_baseline(
            db, sess, ref, quotas=quotas, solve_standalone=solve_standalone, snapshot_at=CLOCK[2].sim_at
        )
        baseline.store_baseline(db, sess, base)
        dayclose_service.write_provisional(
            db, sess, ref, baseline=base, true_walkins=baseline.total_true_walkins(db, sess, ref)
        )
        dayclose_service.reconcile_agents(db, sess, ref, t)
        jobs.append(Job("day_close", label, "Đóng ưu đãi, tổng kết tạm và so sánh với cách làm thông thường"))
    for j in jobs:
        notify(db, sess, j.summary, t)
    bump_version(sess)
    db.flush()
    return jobs


# ----------------------------------------------------------------------------- advance
def advance(
    transaction: Callable[[], Any],
    session_id: uuid.UUID,
    ref: RefData,
    cfg: ClockConfig,
    *,
    from_phase: str,
    from_step: str | None,
    target: str,
    approvals: dict[str, Any],
) -> AdvanceResult:
    """Advance step by step; ``transaction()`` returns a context manager yielding a DB session that
    commits on success. Steps already run before a stop or an error are kept (§2.2 rule 4)."""
    try:
        goal = target_point(target)
    except ValueError as exc:
        raise DomainError("VALIDATION_ERROR", "Đích tua không hợp lệ", {"target": target}) from exc
    with transaction() as db:
        sess = _locked(db, session_id)
        cur = current_point(sess)
        if sess.phase != from_phase or (sess.step or None) != (from_step or None):
            raise DomainError(
                "PHASE_NOT_ALLOWED", "Giai đoạn trên giao diện đã cũ, vui lòng tải lại", _pos(sess)
            )
        if is_advancing(sess):
            raise DomainError("PHASE_NOT_ALLOWED", "Phiên đang tua", _pos(sess))
        if goal.index <= cur.index or cur.phase == Phase.P8:
            raise DomainError("PHASE_NOT_ALLOWED", "Chỉ tua tới giai đoạn sau", _pos(sess))
        sess.advancing = True
        sess.advancing_since = utcnow()
    result = AdvanceResult("advanced", None)
    try:
        while True:
            with transaction() as db:
                sess = _locked(db, session_id)
                cur = current_point(sess)
                phase = cur.phase
                if phase in DECISION_PHASES and not judge_decided(db, sess, ref, phase):
                    apply_approval(db, sess, ref, cfg, phase, approvals)
                    if not judge_decided(db, sess, ref, phase):
                        if cur.index < goal.index:
                            result.status, result.stopped_at = "stopped", phase.value
                        break
                if cur.index >= goal.index:
                    break
                nxt = CLOCK[cur.index + 1]
                result.jobs += run_transition(db, sess, ref, cfg, nxt)
                sess.advancing_since = utcnow()
    finally:
        with transaction() as db:
            sess = _locked(db, session_id)
            sess.advancing = False
            sess.advancing_since = None
            bump_version(sess)
    return result


def _locked(db: Session, session_id: uuid.UUID) -> m.DemoSession:
    sess = lock_session_row(db, session_id)
    if sess is None:
        raise DomainError("SESSION_NOT_FOUND", "Phiên không tồn tại hoặc đã hết hạn")
    return sess


def _pos(sess: m.DemoSession) -> dict[str, Any]:
    return {"phase": sess.phase, "step": sess.step}
