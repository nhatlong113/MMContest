import { useMutation, useQuery } from '@tanstack/react-query';
import { Minus, Plus } from 'lucide-react';
import { useState } from 'react';
import { isNotAvailable } from '../../api/client';
import { api, qk } from '../../api/endpoints';
import type { CookPlanData, CookPlanItem } from '../../api/types';
import { useToast } from '../../components/Toast';
import { Alert, Badge, Button, Card, ErrorBox, Explanations, IntInput, Money, PageTitle, PhaseNotice, SimTag, Spinner } from '../../components/ui';
import { useClock } from '../../hooks/clock';
import { phaseIn } from '../../lib/clock';

/** UC-M05: two-batch cook plan (lunch 10:00, dinner 16:00), approved as a whole. */
export function CookPlanPage() {
  const { clock } = useClock();
  const readable = phaseIn(clock.phase, ['P4', 'P5', 'P6', 'P7', 'P8']);
  const q = useQuery({ queryKey: qk.cookPlan, queryFn: ({ signal }) => api.cookPlan(signal), enabled: readable });

  return (
    <div className="space-y-4">
      <PageTitle
        title="Kế hoạch nấu"
        description="B · Đặt trước: suất đặt trước đã khóa là nhu cầu chắc chắn; AI cộng dự báo khách vãng lai để đề xuất hai mẻ, không vượt P90 dự báo (không nấu thêm để dành bán giờ vàng)."
      />
      {!readable && <PhaseNotice>Kế hoạch nấu được tính lúc P4 · 10:00 (Thứ Năm), sau khi đóng đặt trước trong ngày.</PhaseNotice>}
      {readable && q.isPending && <Spinner />}
      {q.error && <ErrorBox error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && isNotAvailable(q.data) && <PhaseNotice>Kế hoạch nấu đang được tính…</PhaseNotice>}
      {q.data && !isNotAvailable(q.data) && (
        <PlanEditor key={`${q.data.plan_status}:${q.data.items.map((i) => `${i.recommended_lunch_qty}/${i.recommended_dinner_qty}`).join(',')}`} plan={q.data} canApprove={clock.phase === 'P4'} />
      )}
    </div>
  );
}

type Qty = { lunch: number | null; dinner: number | null };

function PlanEditor({ plan, canApprove }: { plan: CookPlanData; canApprove: boolean }) {
  const toast = useToast();
  const approved = plan.plan_status === 'approved';
  const [qty, setQty] = useState<Record<string, Qty>>(() =>
    Object.fromEntries(
      plan.items.map((i) => [i.item_id, { lunch: i.approved_lunch_qty ?? i.recommended_lunch_qty, dinner: i.approved_dinner_qty ?? i.recommended_dinner_qty }]),
    ),
  );
  const approve = useMutation({
    mutationFn: (mode: 'recommended' | 'edited') =>
      api.approveCookPlan({
        items: plan.items.map((i) => {
          const q = qty[i.item_id];
          return mode === 'recommended' || !q
            ? { item_id: i.item_id, lunch_qty: i.recommended_lunch_qty, dinner_qty: i.recommended_dinner_qty }
            : { item_id: i.item_id, lunch_qty: q.lunch ?? 0, dinner_qty: q.dinner ?? 0 };
        }),
      }),
    onSuccess: () => toast.show({ tone: 'success', title: 'Đã duyệt kế hoạch nấu: mẻ trưa đã nấu, mẻ chiều sẽ nấu lúc 16:00' }),
  });

  const edited = plan.items.some((i) => {
    const q = qty[i.item_id];
    return q && (q.lunch !== i.recommended_lunch_qty || q.dinner !== i.recommended_dinner_qty);
  });
  const outOfBounds = plan.items.filter((i) => {
    const q = qty[i.item_id];
    return !q || q.lunch === null || q.dinner === null || q.lunch < i.lunch_min || q.lunch > i.lunch_max || q.dinner < 0 || q.dinner > i.dinner_max;
  });
  const total = plan.items.reduce((s, i) => s + (qty[i.item_id]?.lunch ?? 0) + (qty[i.item_id]?.dinner ?? 0), 0);

  return (
    <div className="space-y-3">
      {approved ? (
        <Alert tone="success">Kế hoạch đã duyệt. Mẻ trưa đã nấu lúc 10:00; mẻ chiều nấu lúc 16:00. Kế hoạch đã duyệt không sửa được.</Alert>
      ) : canApprove ? (
        <Alert tone="info">Duyệt cả kế hoạch một lần (mọi món). Không có lựa chọn bỏ qua: suất đặt trước đã khóa phải được nấu.</Alert>
      ) : null}
      {plan.items.map((i) => (
        <ItemCard
          key={i.item_id}
          item={i}
          value={qty[i.item_id] ?? { lunch: i.recommended_lunch_qty, dinner: i.recommended_dinner_qty }}
          readOnly={approved || !canApprove}
          onChange={(v) => setQty((s) => ({ ...s, [i.item_id]: v }))}
        />
      ))}
      <p className="text-sm text-ink-mute">
        Tổng: <strong className="text-ink">{total}</strong> / sức nấu {plan.daily_cook_capacity} suất
        {total > plan.daily_cook_capacity && <span className="text-red-700"> — vượt sức nấu</span>}
      </p>
      <Explanations items={plan.explanations} />
      {approve.error && <ErrorBox error={approve.error} title="Chưa duyệt được — không có gì được ghi" />}
      {!approved && canApprove && (
        <div className="flex flex-col gap-2 sm:flex-row sm:justify-end">
          <Button variant="secondary" loading={approve.isPending} disabled={!edited || outOfBounds.length > 0} onClick={() => approve.mutate('edited')}>
            Duyệt kế hoạch đã sửa
          </Button>
          <Button loading={approve.isPending} onClick={() => approve.mutate('recommended')}>
            Duyệt theo đề xuất
          </Button>
        </div>
      )}
    </div>
  );
}

function Stepper({
  id,
  label,
  value,
  min,
  max,
  readOnly,
  onChange,
}: {
  id: string;
  label: string;
  value: number | null;
  min: number;
  max: number;
  readOnly: boolean;
  onChange: (v: number | null) => void;
}) {
  const bad = value === null || value < min || value > max;
  return (
    <div>
      <label htmlFor={id} className="block text-xs text-ink-mute">
        {label} <span className="whitespace-nowrap">({min}–{max})</span>
      </label>
      <div className="mt-1 flex items-center gap-1">
        {!readOnly && (
          <Button size="sm" variant="secondary" aria-label={`Bớt 1 — ${label}`} disabled={value === null || value <= min} onClick={() => onChange((value ?? min) - 1)}>
            <Minus className="h-4 w-4" aria-hidden />
          </Button>
        )}
        <IntInput id={id} value={value} min={min} max={max} disabled={readOnly} invalid={!readOnly && bad} onChange={onChange} className="w-20 text-center" />
        {!readOnly && (
          <Button size="sm" variant="secondary" aria-label={`Thêm 1 — ${label}`} disabled={value !== null && value >= max} onClick={() => onChange((value ?? min) + 1)}>
            <Plus className="h-4 w-4" aria-hidden />
          </Button>
        )}
      </div>
      {!readOnly && bad && <p className="mt-1 text-xs text-red-700">Trong khoảng {min}–{max}</p>}
    </div>
  );
}

function ItemCard({ item, value, readOnly, onChange }: { item: CookPlanItem; value: Qty; readOnly: boolean; onChange: (v: Qty) => void }) {
  return (
    <Card as="article" title={item.name} actions={item.status === 'approved' ? <Badge tone="ok">đã duyệt</Badge> : <Badge tone="brand">đề xuất</Badge>}>
      <div className="grid grid-cols-2 gap-2 text-xs text-ink-mute sm:grid-cols-4">
        <span>
          Suất đặt trước đã khóa
          <span className="block text-sm font-semibold text-ink">{item.locked_preorders}</span>
        </span>
        <span>
          Dự báo vãng lai P10–P50–P90 <SimTag text="dự báo" />
          <span className="block text-sm font-semibold tabular-nums text-ink">
            {item.walk_p10} – {item.walk_p50} – {item.walk_p90}
          </span>
        </span>
        <span>
          Đề xuất AI
          <span className="block text-sm font-semibold text-ink">
            trưa {item.recommended_lunch_qty} · chiều {item.recommended_dinner_qty}
          </span>
        </span>
        <span>
          Kỳ vọng <SimTag />
          <span className="block text-sm text-ink">
            dư {item.expected_waste} suất · lãi <Money vnd={item.expected_profit_vnd} />
          </span>
        </span>
      </div>
      <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Stepper
          id={`${item.item_id}-lunch`}
          label="Mẻ trưa (nấu 10:00)"
          value={value.lunch}
          min={item.lunch_min}
          max={item.lunch_max}
          readOnly={readOnly}
          onChange={(v) => onChange({ ...value, lunch: v })}
        />
        <Stepper
          id={`${item.item_id}-dinner`}
          label="Mẻ chiều (nấu 16:00)"
          value={value.dinner}
          min={0}
          max={item.dinner_max}
          readOnly={readOnly}
          onChange={(v) => onChange({ ...value, dinner: v })}
        />
      </div>
      <p className="mt-2 text-xs text-ink-mute">
        Bán vãng lai kỳ vọng {item.expected_walk_sales} suất, giờ vàng kỳ vọng {item.expected_gh_sales} suất (mô phỏng).
        {item.dinner_cooked_qty !== null ? ` Mẻ chiều đã nấu: ${item.dinner_cooked_qty} suất.` : ''}
      </p>
    </Card>
  );
}
