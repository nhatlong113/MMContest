import { useNavigate } from 'react-router-dom';
import type { ReactNode } from 'react';
import { useState } from 'react';
import { api } from '../api/endpoints';
import type { Alpha, CookPlanResponse, GhRecItem, GhRecommendationsResponse, NeedsResponse, PendingDecision } from '../api/types';
import { useClock } from '../hooks/clock';
import { targetLabel } from '../lib/clock';
import { formatMoney, formatQty } from '../lib/format';
import { Modal } from './Modal';
import { Alert, Badge, Button, Checkbox, Details, ErrorBox, Explanations, Segmented, SimTag } from './ui';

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
      description="Đồng hồ dừng chờ bạn chọn. AI chỉ đề xuất."
    >
      <DecisionBody key={`${clock.epoch}:${pending.kind}`} pending={pending} />
    </Modal>
  );
}

const TITLES: Record<PendingDecision['kind'], string> = {
  needs: 'Nguyên liệu cho ngày mai',
  cook_plan: 'Kế hoạch nấu hôm nay',
  golden_hour: 'Giờ vàng tối nay',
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
  return <p className="text-center text-xs text-ink-mute">Chọn xong sẽ tua tiếp đến {targetLabel(target)}.</p>;
}

function EditLink({ to, label }: { to: string; label: string }) {
  const navigate = useNavigate();
  const { closeDecision } = useClock();
  return (
    <Button
      variant="ghost"
      onClick={() => {
        closeDecision();
        navigate(to);
      }}
    >
      {label}
    </Button>
  );
}

function KeyNumber({ value, label }: { value: ReactNode; label: ReactNode }) {
  return (
    <div className="rounded-xl bg-brand-50 px-3 py-2">
      <p className="text-2xl font-bold tabular-nums text-brand-700">{value}</p>
      <p className="text-xs text-ink-mute">{label}</p>
    </div>
  );
}

// ------------------------------------------------------------------------------------------- P1
function NeedsDecision({ payload }: { payload: NeedsResponse }) {
  const { run, error, loading, resumeTarget } = useDecide();
  const [alpha, setAlpha] = useState<Alpha>(payload.alpha ?? 0.75);
  const toBuy = payload.lines.filter((l) => l.need_recommended > 0);
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-2">
        <KeyNumber value={toBuy.length} label={<>nguyên liệu cần mua <SimTag text="dự báo" /></>} />
        <KeyNumber value={`${Math.round(alpha * 100)}%`} label="mức đủ hàng" />
      </div>
      {payload.warnings.map((w) => (
        <Alert key={w} tone="warn">
          {w}
        </Alert>
      ))}
      <Details summary="Chi tiết & tùy chỉnh">
        <ul className="divide-y divide-ink-line text-sm">
          {(toBuy.length > 0 ? toBuy : payload.lines).slice(0, 12).map((l) => (
            <li key={l.ingredient_id} className="flex items-center justify-between gap-2 py-1.5">
              <span className="min-w-0 truncate">{l.name}</span>
              <span className="shrink-0 text-right tabular-nums">
                <strong>{formatQty(l.need_recommended, l.base_unit)}</strong>
                <span className="block text-xs text-ink-mute">tối thiểu {formatQty(l.need_min, l.base_unit)}</span>
              </span>
            </li>
          ))}
        </ul>
        <div className="mt-3">
          <Segmented
            label="Mức đủ hàng"
            value={alpha}
            options={[
              { value: 0.5, label: '50%' },
              { value: 0.75, label: '75%' },
              { value: 0.9, label: '90%' },
            ]}
            onChange={setAlpha}
          />
        </div>
        <Explanations items={payload.explanations} />
      </Details>
      {error ? <ErrorBox error={error} /> : null}
      <div className="flex flex-col gap-2">
        <Button loading={loading} onClick={() => void run(() => api.confirmNeeds({ choice: 'groupbuy', alpha }))} data-autofocus>
          Gom đơn theo đề xuất
        </Button>
        <Button variant="secondary" loading={loading} onClick={() => void run(() => api.confirmNeeds({ choice: 'standalone', alpha }))}>
          Tự mua riêng
        </Button>
        <EditLink to="/app/quan/nguyen-lieu" label="Sửa số cần mua" />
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
  const lunch = payload.items.reduce((s, i) => s + i.recommended_lunch_qty, 0);
  const dinner = payload.items.reduce((s, i) => s + i.recommended_dinner_qty, 0);
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-2">
        <KeyNumber value={lunch} label="suất mẻ trưa (10:00)" />
        <KeyNumber value={dinner} label="suất mẻ chiều (16:00)" />
      </div>
      <Details summary={`Từng món · ${payload.items.length} món`}>
        <ul className="divide-y divide-ink-line text-sm">
          {payload.items.map((i) => (
            <li key={i.item_id} className="py-1.5">
              <div className="flex items-center justify-between gap-2">
                <span className="min-w-0 truncate font-medium">{i.name}</span>
                <span className="shrink-0 tabular-nums">
                  {i.recommended_lunch_qty} + {i.recommended_dinner_qty}
                </span>
              </div>
              <p className="text-xs text-ink-mute">
                {i.locked_preorders} đặt trước · vãng lai {i.walk_p10}–{i.walk_p90} · dư ~{i.expected_waste}
                <SimTag />
              </p>
            </li>
          ))}
        </ul>
        <Explanations items={payload.explanations} />
        <p className="mt-2 text-xs text-ink-mute">Suất đặt trước đã khóa luôn được nấu.</p>
      </Details>
      {error ? <ErrorBox error={error} /> : null}
      <div className="flex flex-col gap-2">
        <Button loading={loading} onClick={() => void run(accept)} data-autofocus>
          Duyệt theo đề xuất
        </Button>
        <EditLink to="/app/quan/bep" label="Sửa rồi duyệt" />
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
  const open = items.filter((it) => it.recommendation.recommended.k > 0 && it.recommendation.recommended.price_vnd !== null);
  const portions = open.reduce((s, it) => s + it.recommendation.recommended.k, 0);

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
      <div className="grid grid-cols-2 gap-2">
        <KeyNumber value={open.length} label="món mở giờ vàng" />
        <KeyNumber value={portions} label={<>suất mẻ chiều <SimTag text="dự báo" /></>} />
      </div>
      <Details summary="Từng món">
        <ul className="divide-y divide-ink-line text-sm">
          {items.map((it) => {
            const r = it.recommendation.recommended;
            return (
              <li key={it.item_id} className="flex items-center justify-between gap-2 py-1.5">
                <span className="min-w-0">
                  <span className="block truncate font-medium">{it.name}</span>
                  <span className="text-xs text-ink-mute">còn {it.recommendation.free_stock} suất</span>
                </span>
                {r.k > 0 && r.price_vnd !== null ? (
                  <span className="shrink-0 text-right tabular-nums">
                    {r.k} × <strong>{formatMoney(r.price_vnd)}</strong>
                    <span className="block text-xs text-ink-mute line-through">{formatMoney(it.list_price_vnd)}</span>
                  </span>
                ) : (
                  <Badge>không mở</Badge>
                )}
              </li>
            );
          })}
          {items.length === 0 && <li className="py-1.5 text-ink-mute">Không còn món chờ quyết định.</li>}
        </ul>
        <p className="mt-2 text-xs text-ink-mute">Chỉ bán suất mẻ chiều, từ 18:00, giá không dưới giá sàn.</p>
      </Details>
      <Checkbox id="dlg-safety" checked={safety} onChange={setSafety} label="Món còn an toàn thực phẩm đến hết giờ vàng (bắt buộc)." />
      {error ? <ErrorBox error={error} /> : null}
      <div className="flex flex-col gap-2">
        <Button loading={loading} disabled={!safety || items.length === 0} onClick={() => void run(publishAll)}>
          Đăng theo đề xuất
        </Button>
        <Button variant="secondary" loading={loading} disabled={items.length === 0} onClick={() => void run(declineAll)}>
          Không mở hôm nay
        </Button>
        <EditLink to="/app/quan/gio-vang" label="Sửa rồi đăng" />
      </div>
      <ResumeNote target={resumeTarget} />
    </div>
  );
}
