"""Group buy at 20:00 (UC-S02: quotas → T2a for everyone → T2 for participants) and deliveries at
06:00 (UC-S03: lots from every allocation, FEFO sequence, expiry write-off). BR-14, BR-15, INV-05."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import groupbuy
from app.ai.types import GroupBuyResult, MerchantNeed, PurchaseLineOut, StandaloneResult
from app.db import models as m
from app.domain.enums import (
    CycleStatus,
    DecidedBy,
    LotSource,
    MovementReason,
    ParticipationChoice,
    PurchaseMode,
)
from app.services import inventory
from app.services.errors import DomainError
from app.services.needs_service import cycle_of, needs_rows
from app.services.refdata import RefData
from app.services.session_service import log_ai, notify

Quotas = dict[str, dict[tuple[str, str], int]]
OBLIGATION = "obligation"  # no choice and standing setting off: shopping list only (BR-15)


def _mode(part: m.GroupbuyParticipation | None) -> str:
    if part is None:
        return ParticipationChoice.STANDALONE.value
    return OBLIGATION if part.decided_by == DecidedBy.AUTO_OBLIGATION.value else part.choice


def _choices(
    db: Session, sess: m.DemoSession, ref: RefData, cycle: m.GroupbuyCycle, now: datetime
) -> dict[str, str]:
    """Participation per merchant; BR-15 standing setting for merchants that did not decide."""
    out: dict[str, str] = {}
    for mid in sorted(ref.merchants):
        part = db.get(m.GroupbuyParticipation, (cycle.cycle_id, mid))
        if part is None:
            ms = db.get(m.MerchantSetting, (sess.session_id, mid))
            auto = ms is not None and ms.auto_standalone_if_unconfirmed
            part = m.GroupbuyParticipation(
                session_id=sess.session_id,
                cycle_id=cycle.cycle_id,
                merchant_id=mid,
                choice=ParticipationChoice.STANDALONE.value,
                decided_by=(DecidedBy.AUTO_SETTING if auto else DecidedBy.AUTO_OBLIGATION).value,
                sim_decided_at=now,
            )
            db.add(part)
        out[mid] = _mode(part)
    db.flush()
    return out


def cycle_needs(
    db: Session, ref: RefData, cycle: m.GroupbuyCycle, choices: Mapping[str, str]
) -> dict[str, dict[str, int]]:
    """need_mj per §7.6: confirmed (participants), recommended (standalone), minimum (obligation)."""
    out: dict[str, dict[str, int]] = {}
    for mid in sorted(ref.merchants):
        rows = needs_rows(db, cycle, mid)
        c = choices[mid]
        if c == ParticipationChoice.GROUPBUY.value:
            out[mid] = {r.ingredient_id: int(r.need_confirmed or 0) for r in rows}
        elif c == OBLIGATION:
            out[mid] = {r.ingredient_id: r.need_min for r in rows}
        else:
            out[mid] = {r.ingredient_id: r.need_recommended for r in rows}
    return out


def quotas_for(db: Session, sess: m.DemoSession, ref: RefData) -> Quotas:
    """The supplier quotas of the cycle (also reused by the baseline world, §10.5)."""
    cycle = cycle_of(db, sess, ref)
    if cycle is None:
        return {mid: {} for mid in ref.merchants}
    choices = {
        mid: _mode(db.get(m.GroupbuyParticipation, (cycle.cycle_id, mid))) for mid in sorted(ref.merchants)
    }
    return groupbuy.compute_quotas(ref.offers, cycle_needs(db, ref, cycle, choices))


def _merchant_need(ref: RefData, mid: str, needs: Mapping[str, int]) -> MerchantNeed:
    pos = {j: q for j, q in sorted(needs.items()) if q > 0}
    return MerchantNeed(mid, pos, {j: ref.ingredients[j].shelf_life_days for j in pos})


def _write_line(
    db: Session, sess: m.DemoSession, cycle: m.GroupbuyCycle, line: PurchaseLineOut
) -> m.GroupbuyPurchaseLine:
    row = m.GroupbuyPurchaseLine(
        session_id=sess.session_id,
        cycle_id=cycle.cycle_id,
        mode=line.mode,
        merchant_id=line.merchant_id,
        supplier_id=line.supplier_id,
        ingredient_id=line.ingredient_id,
        tier_no=line.tier_no,
        packs=line.packs,
        price_per_pack_vnd=line.price_per_pack_vnd,
        line_cost_vnd=line.packs * line.price_per_pack_vnd,
    )
    db.add(row)
    db.flush()
    return row


def _write_standalone(
    db: Session, sess: m.DemoSession, ref: RefData, cycle: m.GroupbuyCycle, res: StandaloneResult
) -> None:
    pack = {(o.supplier_id, o.ingredient_id): o.pack_size for o in ref.offers}
    for line in res.lines:
        standalone = PurchaseLineOut(
            PurchaseMode.STANDALONE.value,
            res.merchant_id,
            line.supplier_id,
            line.ingredient_id,
            line.tier_no,
            line.packs,
            line.price_per_pack_vnd,
        )
        row = _write_line(db, sess, cycle, standalone)
        db.add(
            m.GroupbuyAllocation(
                session_id=sess.session_id,
                line_id=row.line_id,
                merchant_id=res.merchant_id,
                packs=line.packs,
                qty_base=line.packs * pack[(line.supplier_id, line.ingredient_id)],
                cost_vnd=line.packs * line.price_per_pack_vnd,
                delivered=False,
            )
        )


def _summary(
    db: Session,
    sess: m.DemoSession,
    cycle: m.GroupbuyCycle,
    mid: str,
    *,
    participated: bool,
    group: int,
    standalone: int,
    fee: int,
) -> None:
    db.add(
        m.GroupbuyMerchantSummary(
            session_id=sess.session_id,
            cycle_id=cycle.cycle_id,
            merchant_id=mid,
            participated=participated,
            group_cost_vnd=group,
            standalone_cost_vnd=standalone,
            saving_vnd=standalone - group,
            delivery_fee_vnd=fee,
        )
    )


def _fee(res: StandaloneResult) -> int:
    return res.cost_vnd - sum(ln.packs * ln.price_per_pack_vnd for ln in res.lines)


def named(ref: RefData, text: str) -> str:
    """Template explanations carry ids; show names to people (BR-21: numbers untouched)."""
    head, sep, rest = text.partition(":")
    if sep and head in ref.ingredients:
        return f"{ref.ingredients[head].name}{sep}{rest}"
    if sep and head.startswith("Quán ") and head[5:] in ref.merchants:
        return f"Quán {ref.merchants[head[5:]].name}{sep}{rest}"
    return text


def solve_cycle(db: Session, sess: m.DemoSession, ref: RefData, now: datetime) -> GroupBuyResult | None:
    """UC-S02 at 20:00. Returns the T2 result (None when nobody joined the group)."""
    cycle = cycle_of(db, sess, ref)
    if cycle is None or cycle.status != CycleStatus.COLLECTING.value:
        raise DomainError("INTERNAL_INVARIANT", "group-buy cycle missing or already solved")
    choices = _choices(db, sess, ref, cycle, now)
    needs = cycle_needs(db, ref, cycle, choices)
    quotas = groupbuy.compute_quotas(ref.offers, needs)
    ordering = [mid for mid in sorted(ref.merchants) if choices[mid] != OBLIGATION]
    standalone = {
        mid: groupbuy.solve_standalone(
            _merchant_need(ref, mid, needs[mid]), ref.offers, quotas[mid], sess.seed
        )
        for mid in ordering
    }
    for mid, res in standalone.items():
        log_ai(
            db,
            sess.session_id,
            res.meta,
            {
                "merchant_id": mid,
                "needs": needs[mid],
                "quotas": {f"{s}|{j}": q for (s, j), q in quotas[mid].items()},
            },
            {"cost_vnd": res.cost_vnd, "lines": [asdict(ln) for ln in res.lines]},
        )
    participants = [mid for mid in ordering if choices[mid] == ParticipationChoice.GROUPBUY.value]
    buyers_alone = [mid for mid in ordering if mid not in participants]
    for mid in buyers_alone:
        _write_standalone(db, sess, ref, cycle, standalone[mid])
        r = standalone[mid]
        _summary(
            db, sess, cycle, mid, participated=False, group=r.cost_vnd, standalone=r.cost_vnd, fee=_fee(r)
        )
    for mid in sorted(ref.merchants):
        if choices[mid] == OBLIGATION:
            notify(
                db,
                sess,
                f"Quán {ref.merchants[mid].name} chưa chọn: nhận danh sách đi chợ (tự mua), không đặt hàng tự động.",
                now,
            )
    result: GroupBuyResult | None = None
    if participants:
        avail = groupbuy.availability_after(ref.offers, [standalone[mid] for mid in buyers_alone])
        result = groupbuy.solve_group(
            [_merchant_need(ref, mid, needs[mid]) for mid in participants],
            ref.offers,
            {mid: standalone[mid] for mid in participants},
            avail,
            sess.seed,
        )
        run_id = log_ai(
            db,
            sess.session_id,
            result.meta,
            {"participants": participants},
            {
                "status": result.status,
                "lines": [asdict(ln) for ln in result.lines],
                "merchant_costs": [asdict(c) for c in result.merchant_costs],
                "explanations": [named(ref, e) for e in result.explanations],
            },
        )
        cycle.ai_run_id = run_id
        if result.status == groupbuy.STATUS_FALLBACK:
            for mid in participants:
                _write_standalone(db, sess, ref, cycle, standalone[mid])
                r = standalone[mid]
                _summary(
                    db,
                    sess,
                    cycle,
                    mid,
                    participated=True,
                    group=r.cost_vnd,
                    standalone=r.cost_vnd,
                    fee=_fee(r),
                )
            cycle.status = CycleStatus.FALLBACK_STANDALONE.value
        else:
            line_ids: dict[tuple[str, str], m.GroupbuyPurchaseLine] = {}
            for line in result.lines:
                line_ids[(line.supplier_id, line.ingredient_id)] = _write_line(db, sess, cycle, line)
            pack = {(o.supplier_id, o.ingredient_id): o.pack_size for o in ref.offers}
            for a in result.allocations:
                row = line_ids[(a.supplier_id, a.ingredient_id)]
                db.add(
                    m.GroupbuyAllocation(
                        session_id=sess.session_id,
                        line_id=row.line_id,
                        merchant_id=a.merchant_id,
                        packs=a.packs,
                        qty_base=a.packs * pack[(a.supplier_id, a.ingredient_id)],
                        cost_vnd=a.cost_vnd,
                        delivered=False,
                    )
                )
            for c in result.merchant_costs:
                _summary(
                    db,
                    sess,
                    cycle,
                    c.merchant_id,
                    participated=True,
                    group=c.group_cost_vnd,
                    standalone=c.standalone_cost_vnd,
                    fee=c.delivery_fee_vnd,
                )
            cycle.status = CycleStatus.SOLVED.value
        cycle.solver_status = result.meta.solver_status
        cycle.solve_ms = result.meta.latency_ms
    else:
        cycle.status = CycleStatus.SOLVED.value
        cycle.solver_status = "NO_PARTICIPANTS"
    db.flush()
    _check_inv05(db, cycle, ref)
    totals = db.scalars(
        select(m.GroupbuyMerchantSummary).where(m.GroupbuyMerchantSummary.cycle_id == cycle.cycle_id)
    )
    rows = list(totals)
    cycle.total_group_cost_vnd = sum(r.group_cost_vnd for r in rows)
    cycle.total_standalone_cost_vnd = sum(r.standalone_cost_vnd for r in rows)
    cycle.status = CycleStatus.ORDERED.value
    saving = cycle.total_standalone_cost_vnd - cycle.total_group_cost_vnd
    notify(
        db,
        sess,
        f"20:00 chốt gom đơn: cả cụm tiết kiệm {saving:,}đ so với mua riêng (mô phỏng).".replace(",", "."),
        now,
    )
    db.flush()
    return result


def _check_inv05(db: Session, cycle: m.GroupbuyCycle, ref: RefData) -> None:
    """INV-05: savings ≥ 0; Σ allocation packs = line packs; packs per offer ≤ availability."""
    problems: list[str] = []
    for s in db.scalars(
        select(m.GroupbuyMerchantSummary).where(m.GroupbuyMerchantSummary.cycle_id == cycle.cycle_id)
    ):
        if s.saving_vnd < 0:
            problems.append(f"saving<0 {s.merchant_id}")
    used: dict[tuple[str, str], int] = {}
    for line in db.scalars(
        select(m.GroupbuyPurchaseLine).where(m.GroupbuyPurchaseLine.cycle_id == cycle.cycle_id)
    ):
        alloc = db.scalars(select(m.GroupbuyAllocation).where(m.GroupbuyAllocation.line_id == line.line_id))
        packs = list(alloc)
        if sum(a.packs for a in packs) != line.packs:
            problems.append(f"allocation packs != line packs {line.line_id}")
        if sum(a.cost_vnd for a in packs) != line.line_cost_vnd:
            problems.append(f"allocation cost != line cost {line.line_id}")
        key = (line.supplier_id, line.ingredient_id)
        used[key] = used.get(key, 0) + line.packs
    for o in ref.offers:
        key = (o.supplier_id, o.ingredient_id)
        if o.available_packs is not None and used.get(key, 0) > o.available_packs:
            problems.append(f"offer {key} over availability")
    if problems:
        raise DomainError("INTERNAL_INVARIANT", "INV-05 violated", {"problems": problems})


def deliver(db: Session, sess: m.DemoSession, ref: RefData, now: datetime) -> int:
    """UC-S03: one lot per allocation, seq by (merchant, ingredient, unit price, supplier). Returns lots."""
    cycle = cycle_of(db, sess, ref)
    if cycle is None or cycle.status != CycleStatus.ORDERED.value:
        return 0
    pack = {(o.supplier_id, o.ingredient_id): o.pack_size for o in ref.offers}
    rows = db.execute(
        select(m.GroupbuyAllocation, m.GroupbuyPurchaseLine)
        .join(m.GroupbuyPurchaseLine, m.GroupbuyPurchaseLine.line_id == m.GroupbuyAllocation.line_id)
        .where(m.GroupbuyPurchaseLine.cycle_id == cycle.cycle_id, m.GroupbuyAllocation.delivered.is_(False))
    ).all()
    ordered = sorted(
        rows,
        key=lambda r: (
            r[0].merchant_id,
            r[1].ingredient_id,
            r[1].price_per_pack_vnd / pack[(r[1].supplier_id, r[1].ingredient_id)],
            r[1].supplier_id,
        ),
    )
    for alloc, line in ordered:
        ing = ref.ingredients[line.ingredient_id]
        inventory.add_lot(
            db,
            sess.session_id,
            merchant_id=alloc.merchant_id,
            ingredient_id=line.ingredient_id,
            qty=alloc.qty_base,
            total_cost_vnd=alloc.cost_vnd,
            received=sess.service_date,
            shelf_life_days=ing.shelf_life_days,
            source=LotSource.GROUPBUY if line.mode == PurchaseMode.GROUP.value else LotSource.STANDALONE,
            reason=MovementReason.DELIVERY,
            sim_at=now,
            allocation_id=alloc.allocation_id,
            ref_id=str(alloc.allocation_id),
        )
        alloc.delivered = True
    cycle.status = CycleStatus.DELIVERED.value
    db.flush()
    return len(ordered)
