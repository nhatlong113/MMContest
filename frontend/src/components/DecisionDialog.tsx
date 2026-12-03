import { useNavigate } from 'react-router-dom';
import { useState } from 'react';
import { api } from '../api/endpoints';
import type { Alpha, CookPlanResponse, GhRecItem, GhRecommendationsResponse, NeedsResponse, PendingDecision } from '../api/types';
import { useClock } from '../hooks/clock';
import { targetLabel } from '../lib/clock';
import { formatMoney, formatQty } from '../lib/format';
import { Modal } from './Modal';
import { Alert, Badge, Button, Checkbox, ErrorBox, Explanations, SimTag, inputCls } from './ui';

/**
 * Decision dialog of §2.2 rules 3/4 (P1, P4, P6). Opens whenever GET /clock reports `pending_decision`,
 * so it is restored after a reload. The system never decides for the judge: each choice is an explicit click.
 */
export function DecisionDialog() {
  const { clock, decisionOpen, closeDecision } = useClock();
  const pending = clock.pending_decision;
  if (!pending) return null;
  return (
    <Modal
      open={decisionOpen}
      onClose={closeDecision}
      size="lg"
      dismissLabel="Để sau"
      title={TITLES[pending.kind]}
      description="Đồng hồ mô phỏng dừng ở đây vì quán của bạn (M01 · Cơm Tấm Cô Ba) cần chọn một phương án. Hệ thống không quyết định thay bạn."
    >
      <DecisionBody key={`${clock.epoch}:${pending.kind}`} pending={pending} />
    </Modal>
  );
}

const TITLES: Record<PendingDecision['kind'], string> = {
  needs: 'P1 · Nhu cầu nguyên liệu cho ngày mai',
  cook_plan: 'P4 · Duyệt kế hoạch nấu hai mẻ',
  golden_hour: 'P6 · Giờ vàng tối nay',
};

function useDecide() {
  const { continueAfterDecision, resumeTarget, busy } = useClock();
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const run = async (fn: () => Promise<unknown>) => {
    setError(null);
    setLoading(true);
    try {
      await fn();
      await continueAfterDecision();
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  };
  return { run, error, loading: loading || busy, resumeTarget };
}

function DecisionBody({ pending }: { pending: PendingDecision }) {
  switch (pending.kind) {
    case 'needs':
      return <NeedsDecision payload={pending.payload} />;
    case 'cook_plan':
      return <CookPlanDecision payload={pending.payload} />;
    case 'golden_hour':
      return <GoldenHourDecision payload={pending.payload} />;
  }
}

function ResumeNote({ target }: { target: ReturnType<typeof useDecide>['resumeTarget'] }) {
  if (!target) return null;
  return <p className="text-xs text-ink-mute">Sau khi bạn chọn, đồng hồ tiếp tục tua đến {targetLabel(target)}.</p>;
}

function EditLink({ to, label }: { to: string; label: string }) {
  const navigate = useNavigate();
  const { closeDecision } = useClock();
  return (
    <Button
      variant="secondary"
      onClick={() => {
        closeDecision();
        navigate(to);
      }}
    >
      {label}
    </Button>
  );
}

// ------------------------------------------------------------------------------------------- P1
function NeedsDecision({ payload }: { payload: NeedsResponse }) {
  const { run, error, loading, resumeTarget } = useDecide();
  const [alpha, setAlpha] = useState<Alpha>(payload.alpha ?? 0.75);
  const toBuy = payload.lines.filter((l) => l.need_recommended > 0);
  return (
    <div className="space-y-3">
      <p className="text-sm">
        AI đã dự báo nhu cầu ngày Thứ Năm 10/12 và quy ra nguyên liệu cần mua thêm (mức phục vụ α = {String(payload.alpha).replace('.', ',')}).
        <SimTag text="dự báo" />
      </p>
      <ul className="divide-y divide-ink-line rounded-xl border border-ink-line text-sm">
        {(toBuy.length > 0 ? toBuy : payload.lines).slice(0, 12).map((l) => (
          <li key={l.ingredient_id} className="flex items-center justify-between gap-2 px-3 py-2">
            <span className="min-w-0 truncate">{l.name}</span>
            <span className="shrink-0 text-right tabular-nums text-ink-mute">
              tối thiểu {formatQty(l.need_min, l.base_unit)} · <strong className="text-ink">đề xuất {formatQty(l.need_recommended, l.base_unit)}</strong>
            </span>
          </li>
        ))}
      </ul>
      {payload.warnings.map((w) => (
        <Alert key={w} tone="warn">
          {w}
        </Alert>
      ))}
      <Explanations items={payload.explanations} />
      <div className="space-y-1">
        <label htmlFor="dlg-alpha" className="block text-sm font-medium">
          Mức phục vụ α (xác suất đủ nguyên liệu)
        </label>
        <select id="dlg-alpha" className={inputCls} value={alpha} onChange={(e) => setAlpha(Number(e.target.value) as Alpha)}>
          <option value={0.5}>0,50 — mua ít, rủi ro thiếu cao hơn</option>
          <option value={0.75}>0,75 — mặc định</option>
          <option value={0.9}>0,90 — mua nhiều hơn, ít rủi ro thiếu</option>
        </select>
      </div>
      {error ? <ErrorBox error={error} /> : null}
      <div className="flex flex-col gap-2">
        <Button loading={loading} onClick={() => void run(() => api.confirmNeeds({ choice: 'groupbuy', alpha }))} data-autofocus>
          Xác nhận theo đề xuất và tham gia gom đơn
        </Button>
        <Button variant="secondary" loading={loading} onClick={() => void run(() => api.confirmNeeds({ choice: 'standalone', alpha }))}>
          Tự mua riêng theo đề xuất (không gom)
        </Button>
        <EditLink to="/app/quan/nguyen-lieu" label="Xem / sửa số cần mua trước" />
      </div>
      <ResumeNote target={resumeTarget} />
    </div>
  );
}

// ------------------------------------------------------------------------------------------- P4
function CookPlanDecision({ payload }: { payload: CookPlanResponse }) {
  const { run, error, loading, resumeTarget } = useDecide();
  const accept = () =>
    api.approveCookPlan({
      items: payload.items.map((i) => ({ item_id: i.item_id, lunch_qty: i.recommended_lunch_qty, dinner_qty: i.recommended_dinner_qty })),
    });
  return (
    <div className="space-y-3">
      <p className="text-sm">
        AI đề xuất số suất cho <strong>mẻ trưa (nấu 10:00)</strong> và <strong>mẻ chiều (nấu 16:00)</strong>, không vượt P90 dự báo vãng lai cộng suất đặt trước đã khóa.
      </p>
      <ul className="divide-y divide-ink-line rounded-xl border border-ink-line text-sm">
        {payload.items.map((i) => (
          <li key={i.item_id} className="px-3 py-2">
            <div className="flex items-center justify-between gap-2">
              <span className="min-w-0 truncate font-medium">{i.name}</span>
              <span className="shrink-0 tabular-nums">
                trưa <strong>{i.recommended_lunch_qty}</strong> · chiều <strong>{i.recommended_dinner_qty}</strong>
              </span>
            </div>
            <p className="text-xs text-ink-mute">
              {i.locked_preorders} suất đặt trước · dự báo vãng lai {i.walk_p10}–{i.walk_p90} · dư kỳ vọng {i.expected_waste} suất
              <SimTag />
            </p>
          </li>
        ))}
      </ul>
      <Explanations items={payload.explanations} />
      <Alert tone="info">Không có lựa chọn bỏ qua: suất đặt trước đã khóa phải được nấu (BR-24).</Alert>
      {error ? <ErrorBox error={error} /> : null}
      <div className="flex flex-col gap-2">
        <Button loading={loading} onClick={() => void run(accept)} data-autofocus>
          Duyệt theo đề xuất
        </Button>
        <EditLink to="/app/quan/ke-hoach-nau" label="Sửa rồi duyệt" />
      </div>
      <ResumeNote target={resumeTarget} />
    </div>
  );
}

// ------------------------------------------------------------------------------------------- P6
function pendingGhItems(payload: GhRecommendationsResponse): (GhRecItem & { recommendation: NonNullable<GhRecItem['recommendation']> })[] {
  return payload.items.filter(
    (i): i is GhRecItem & { recommendation: NonNullable<GhRecItem['recommendation']> } =>
      i.eligible && i.active_offer === null && i.recommendation !== null && i.recommendation.decision === 'pending',
  );
}

function GoldenHourDecision({ payload }: { payload: GhRecommendationsResponse }) {
  const { run, error, loading, resumeTarget } = useDecide();
  const [safety, setSafety] = useState(false);
  const items = pendingGhItems(payload);

  const publishAll = async () => {
    for (const it of items) {
      const r = it.recommendation.recommended;
      if (r.k > 0 && r.price_vnd !== null) {
        await api.publishOffer({ rec_id: it.recommendation.rec_id, qty_total: r.k, price_vnd: r.price_vnd, safety_attested: true });
      } else {
        await api.declineRecommendation(it.recommendation.rec_id);
      }
    }
  };
  const declineAll = async () => {
    for (const it of items) await api.declineRecommendation(it.recommendation.rec_id);
  };

  return (
    <div className="space-y-3">
      <p className="text-sm">
        Giờ vàng chỉ bán suất <strong>mẻ chiều (nấu 16:00)</strong>, từ 18:00, giá ≥ giá sàn. Đề xuất của AI cho các món chưa đăng:
      </p>
      <ul className="divide-y divide-ink-line rounded-xl border border-ink-line text-sm">
        {items.map((it) => {
          const r = it.recommendation.recommended;
          return (
            <li key={it.item_id} className="flex items-center justify-between gap-2 px-3 py-2">
              <span className="min-w-0">
                <span className="block truncate font-medium">{it.name}</span>
                <span className="text-xs text-ink-mute">tồn tự do mẻ chiều: {it.recommendation.free_stock} suất</span>
              </span>
              {r.k > 0 && r.price_vnd !== null ? (
                <span className="shrink-0 text-right tabular-nums">
                  {r.k} suất × <strong>{formatMoney(r.price_vnd)}</strong>
                  <span className="block text-xs text-ink-mute line-through">{formatMoney(it.list_price_vnd)}</span>
                </span>
              ) : (
                <Badge>Không mở (k = 0)</Badge>
              )}
            </li>
          );
        })}
        {items.length === 0 && <li className="px-3 py-2 text-ink-mute">Không còn món nào chờ quyết định.</li>}
      </ul>
      <Checkbox
        id="dlg-safety"
        checked={safety}
        onChange={setSafety}
        label="Tôi xác nhận các món còn đảm bảo an toàn thực phẩm đến hết khung giờ vàng (bắt buộc để đăng)."
      />
      {error ? <ErrorBox error={error} /> : null}
      <div className="flex flex-col gap-2">
        <Button loading={loading} disabled={!safety || items.length === 0} onClick={() => void run(publishAll)}>
          Đăng theo đề xuất
        </Button>
        <EditLink to="/app/quan/gio-vang" label="Sửa rồi đăng" />
        <Button variant="secondary" loading={loading} disabled={items.length === 0} onClick={() => void run(declineAll)}>
          Không mở giờ vàng hôm nay
        </Button>
      </div>
      <ResumeNote target={resumeTarget} />
    </div>
  );
}
