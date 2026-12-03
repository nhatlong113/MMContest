import { useMutation, useQuery } from '@tanstack/react-query';
import { Minus, Plus } from 'lucide-react';
import { useState } from 'react';
import { isNotAvailable } from '../../api/client';
import { api, qk } from '../../api/endpoints';
import type { CookPlanData, CookPlanItem } from '../../api/types';
import { useToast } from '../../components/Toast';
import { Badge, Button, Card, Details, ErrorBox, Explanations, IntInput, Money, PageTitle, PhaseHint, SimTag, Spinner, cx } from '../../components/ui';
import { useClock } from '../../hooks/clock';
import { opensAt, phaseIn } from '../../lib/clock';

/** "Bếp" (UC-M05): two-batch cook plan (lunch 10:00, dinner 16:00), approved as a whole at P4; read-only after. */
export function CookPlanPage() {
  const { clock } = useClock();
  const readable = phaseIn(clock.phase, ['P4', 'P5', 'P6', 'P7', 'P8']);
  const q = useQuery({ queryKey: qk.cookPlan, queryFn: ({ signal }) => api.cookPlan(signal), enabled: readable });

  return (
    <div className="space-y-4">
      <PageTitle title="Bếp" description="Hai mẻ: trưa 10:00, chiều 16:00." />
      {!readable && <PhaseHint>Kế hoạch nấu: {opensAt('P4').toLowerCase()}</PhaseHint>}
      {readable && q.isPending && <Spinner />}
      {q.error && <ErrorBox error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && isNotAvailable(q.data) && <PhaseHint>Đang tính kế hoạch nấu…</PhaseHint>}
      {q.data && !isNotAvailable(q.data) && (
        <PlanEditor
          key={`${q.data.plan_status}:${q.data.items.map((i) => `${i.recommended_lunch_qty}/${i.recommended_dinner_qty}`).join(',')}`}
          plan={q.data}
          canApprove={clock.phase === 'P4'}
        />
      )}
    </div>
  );
}

type Qty = { lunch: number | null; dinner: number | null };

function PlanEditor({ plan, canApprove }: { plan: CookPlanData; canApprove: boolean }) {
  const toast = useToast();
  const approved = plan.plan_status === 'approved';
  const initial = (): Record<string, Qty> =>
    Object.fromEntries(
      plan.items.map((i) => [i.item_id, { lunch: i.approved_lunch_qty ?? i.recommended_lunch_qty, dinner: i.approved_dinner_qty ?? i.recommended_dinner_qty }]),
    );
  const [qty, setQty] = useState<Record<string, Qty>>(initial);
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
    onSuccess: () => toast.show({ tone: 'success', title: 'Đã duyệt kế hoạch nấu' }),
  });

  const edited = plan.items.some((i) => {
    const q = qty[i.item_id];
    return q && (q.lunch !== i.recommended_lunch_qty || q.dinner !== i.recommended_dinner_qty);
  });
  const outOfBounds = plan.items.filter((i) => {
    const q = qty[i.item_id];
    return !q || q.lunch === null || q.dinner === null || q.lunch < i.lunch_min || q.lunch > i.lunch_max || q.dinner < 0 || q.dinner > i.dinner_max;
  });
  const sum = (k: 'lunch' | 'dinner') => plan.items.reduce((s, i) => s + (qty[i.item_id]?.[k] ?? 0), 0);
  const total = sum('lunch') + sum('dinner');
  const editable = !approved && canApprove;

  return (
    <div className="space-y-3">
      <Card tone={editable ? 'brand' : 'default'}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="grid grid-cols-3 gap-4">
            <BigNum label="Mẻ trưa" value={sum('lunch')} />
            <BigNum label="Mẻ chiều" value={sum('dinner')} />
            <BigNum label="Sức nấu" value={plan.daily_cook_capacity} muted />
          </div>
          {approved ? <Badge tone="ok">đã duyệt</Badge> : <Badge tone="brand">AI đề xuất</Badge>}
        </div>
        {total > plan.daily_cook_capacity && <p className="mt-2 text-sm text-red-700">Vượt sức nấu ({total} suất).</p>}
        {editable && (
          <>
            {approve.error && (
              <div className="mt-3">
                <ErrorBox error={approve.error} title="Chưa duyệt được — chưa ghi gì" />
              </div>
            )}
            <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-center">
              {edited ? (
                <Button loading={approve.isPending} disabled={outOfBounds.length > 0} onClick={() => approve.mutate('edited')}>
                  Duyệt bản đã sửa
                </Button>
              ) : (
                <Button loading={approve.isPending} onClick={() => approve.mutate('recommended')}>
                  Duyệt theo đề xuất
                </Button>
              )}
              {edited && (
                <Button variant="ghost" disabled={approve.isPending} onClick={() => setQty(initial())}>
                  Về đề xuất AI
                </Button>
              )}
            </div>
            <p className="mt-2 text-xs text-ink-mute">Duyệt một lần cho mọi món. Suất đặt trước đã khóa luôn được nấu.</p>
          </>
        )}
        {approved && <p className="mt-2 text-sm text-ink-mute">Mẻ trưa đã nấu; mẻ chiều nấu lúc 16:00.</p>}
      </Card>

      <ul className="space-y-2">
        {plan.items.map((i) => (
          <ItemRow
            key={i.item_id}
            item={i}
            value={qty[i.item_id] ?? { lunch: i.recommended_lunch_qty, dinner: i.recommended_dinner_qty }}
            readOnly={!editable}
            onChange={(v) => setQty((s) => ({ ...s, [i.item_id]: v }))}
          />
        ))}
      </ul>
      <Explanations items={plan.explanations} />
    </div>
  );
}

function BigNum({ label, value, muted }: { label: string; value: number; muted?: boolean }) {
  return (
    <div>
      <p className="text-xs text-ink-mute">{label}</p>
      <p className={cx('text-2xl font-bold tabular-nums', muted ? 'text-ink-mute' : 'text-ink')}>{value}</p>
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
  if (readOnly) {
    return (
      <div>
        <p className="text-xs text-ink-mute">{label}</p>
        <p className="text-lg font-semibold tabular-nums">{value ?? '—'}</p>
      </div>
    );
  }
  return (
    <div>
      <label htmlFor={id} className="block text-xs text-ink-mute">
        {label} <span className="whitespace-nowrap">({min}–{max})</span>
      </label>
      <div className="mt-1 flex items-center gap-1">
        <Button size="sm" variant="secondary" aria-label={`Bớt 1 — ${label}`} disabled={value === null || value <= min} onClick={() => onChange((value ?? min) - 1)}>
          <Minus className="h-4 w-4" aria-hidden />
        </Button>
        <IntInput id={id} value={value} min={min} max={max} invalid={bad} onChange={onChange} className="w-16 text-center" />
        <Button size="sm" variant="secondary" aria-label={`Thêm 1 — ${label}`} disabled={value !== null && value >= max} onClick={() => onChange((value ?? min) + 1)}>
          <Plus className="h-4 w-4" aria-hidden />
        </Button>
      </div>
      {bad && <p className="mt-1 text-xs text-red-700">Trong khoảng {min}–{max}</p>}
    </div>
  );
}

function ItemRow({ item, value, readOnly, onChange }: { item: CookPlanItem; value: Qty; readOnly: boolean; onChange: (v: Qty) => void }) {
  return (
    <li className="rounded-2xl border border-ink-line bg-white p-3 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">{item.name}</h2>
        <div className="flex flex-wrap gap-1">
          <Badge tone="brand">{item.locked_preorders} đặt trước</Badge>
          <Badge>
            vãng lai {item.walk_p10}–{item.walk_p90}
          </Badge>
        </div>
      </div>
      <div className="mt-2 grid grid-cols-2 gap-3">
        <Stepper
          id={`${item.item_id}-lunch`}
          label="Trưa"
          value={value.lunch}
          min={item.lunch_min}
          max={item.lunch_max}
          readOnly={readOnly}
          onChange={(v) => onChange({ ...value, lunch: v })}
        />
        <Stepper
          id={`${item.item_id}-dinner`}
          label="Chiều"
          value={value.dinner}
          min={0}
          max={item.dinner_max}
          readOnly={readOnly}
          onChange={(v) => onChange({ ...value, dinner: v })}
        />
      </div>
      <Details summary="Chi tiết" className="mt-2">
        <dl className="grid grid-cols-[auto,1fr] gap-x-3 gap-y-1 text-sm">
          <dt className="text-ink-mute">AI đề xuất</dt>
          <dd className="text-right tabular-nums">
            trưa {item.recommended_lunch_qty} · chiều {item.recommended_dinner_qty}
          </dd>
          <dt className="text-ink-mute">
            Vãng lai P10–P50–P90 <SimTag text="dự báo" />
          </dt>
          <dd className="text-right tabular-nums">
            {item.walk_p10} – {item.walk_p50} – {item.walk_p90}
          </dd>
          <dt className="text-ink-mute">
            Kỳ vọng <SimTag />
          </dt>
          <dd className="text-right tabular-nums">
            bán {item.expected_walk_sales} · giờ vàng {item.expected_gh_sales} · dư {item.expected_waste}
          </dd>
          <dt className="text-ink-mute">Lãi kỳ vọng</dt>
          <dd className="text-right">
            <Money vnd={item.expected_profit_vnd} />
          </dd>
          {item.dinner_cooked_qty !== null && (
            <>
              <dt className="text-ink-mute">Mẻ chiều đã nấu</dt>
              <dd className="text-right tabular-nums">{item.dinner_cooked_qty}</dd>
            </>
          )}
        </dl>
      </Details>
      {item.status === 'approved' && <span className="sr-only">Đã duyệt</span>}
    </li>
  );
}
