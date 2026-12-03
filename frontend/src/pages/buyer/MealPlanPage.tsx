import { useMutation, useQuery } from '@tanstack/react-query';
import { CalendarCheck } from 'lucide-react';
import { useState } from 'react';
import { api, qk } from '../../api/endpoints';
import { hasCode, isApiError } from '../../api/errors';
import type { BuyerIntent, BuyerPreorder, MealPlanDay, ProposeMealPlanResponse } from '../../api/types';
import { IntentView } from '../../components/IntentView';
import { useToast } from '../../components/Toast';
import { UtteranceInput } from '../../components/UtteranceInput';
import { Alert, Badge, Button, Card, Checkbox, Details, Empty, ErrorBox, Field, Money, PageTitle, PhaseHint, Spinner, inputCls } from '../../components/ui';
import { useClock } from '../../hooks/clock';
import { opensAt, phaseIn } from '../../lib/clock';
import { formatDate, formatMoney, formatSimTime, parseMoneyInput } from '../../lib/format';
import { SameDaySection } from './SameDayPage';

/** Buyer "Bữa trưa": same-day order (when open) + multi-day lunch plan (UC-B01) + upcoming pre-orders (UC-B02). */
export function LunchPage() {
  const { clock } = useClock();
  const sameDayOpen = phaseIn(clock.phase, ['P2', 'P3']);
  return (
    <div className="space-y-4">
      <PageTitle title="Bữa trưa" description="Đặt trước để quán nấu vừa đủ." />
      {sameDayOpen && <SameDaySection />}
      <MealPlanSection primary={!sameDayOpen} />
      {!sameDayOpen && (
        <PhaseHint>
          Đặt trong ngày: {phaseIn(clock.phase, ['P0', 'P1']) ? opensAt('P2').toLowerCase() : 'đã đóng lúc 10:00'}
        </PhaseHint>
      )}
      <UpcomingPreorders />
    </div>
  );
}

function MealPlanSection({ primary }: { primary: boolean }) {
  const toast = useToast();
  const [text, setText] = useState('');
  const [result, setResult] = useState<ProposeMealPlanResponse | null>(null);
  const [resultNo, setResultNo] = useState(0);
  const propose = useMutation({
    mutationFn: (body: { text: string; intent?: BuyerIntent }) => api.proposeMealPlan(body),
    onSuccess: (r) => {
      setResult(r);
      setResultNo((n) => n + 1);
    },
  });
  const confirm = useMutation({
    mutationFn: (proposalId: string) => api.confirmMealPlan(proposalId),
    onSuccess: (r) => {
      setResult(null);
      toast.show({ tone: 'success', title: `Đã đặt ${r.preorders.length} bữa trưa · ${formatMoney(r.total_vnd)}` });
    },
  });
  const emptyDetails = isApiError(propose.error) && propose.error.code === 'EMPTY_PLAN' ? propose.error.details : null;

  return (
    <Card title="Gói bữa trưa cả tuần" subtitle="Tối đa 5 ngày · mỗi ngày khóa lúc 19:00 hôm trước">
      <UtteranceInput
        label="Bạn muốn ăn trưa thế nào?"
        placeholder="35k một bữa, không cay, đừng lặp món"
        examples={['Tuần này ăn trưa khoảng 35k một bữa, không cay, đừng lặp món, gần cổng B', 'Ăn chay 40k mỗi bữa, thứ 5 và thứ 6']}
        submitLabel="Lập gói"
        submitVariant={primary ? 'primary' : 'secondary'}
        loading={propose.isPending}
        onSubmit={(t) => {
          setText(t);
          propose.mutate({ text: t });
        }}
      />
      {propose.error && !emptyDetails && (
        <div className="mt-3">
          <ErrorBox error={propose.error} />
        </div>
      )}
      {emptyDetails && (
        <div className="mt-4 space-y-2">
          {emptyDetails.intent && (
            <IntentView env={{ intent: emptyDetails.intent, needs_clarification: false, clarification_question: null, fallback_used: false, ai_run_id: null, notes: [] }} />
          )}
          <Alert tone="warn" title="Không lập được gói">
            {propose.error instanceof Error ? propose.error.message : ''}
          </Alert>
          {emptyDetails.days && <DayList days={emptyDetails.days} />}
        </div>
      )}
      {result && (
        <div className="mt-4 space-y-3 border-t border-ink-line pt-4">
          <IntentView env={result} />
          <IntentEditor key={resultNo} intent={result.intent} loading={propose.isPending} onApply={(intent) => propose.mutate({ text, intent })} />
          {result.proposal && (
            <>
              {result.proposal.relaxations.map((r) => (
                <Alert key={r} tone="info">
                  {r}
                </Alert>
              ))}
              <DayList days={result.proposal.days} />
              {confirm.error && <ErrorBox error={confirm.error} title={hasCode(confirm.error, 'PROPOSAL_CONFLICT') ? 'Gói không còn đặt được nguyên vẹn' : undefined} />}
              {hasCode(confirm.error, 'PROPOSAL_CONFLICT', 'PROPOSAL_EXPIRED') && (
                <Button variant="secondary" onClick={() => propose.mutate({ text, intent: result.intent })} loading={propose.isPending}>
                  Đề xuất lại
                </Button>
              )}
              <Button
                className="w-full"
                variant="ok"
                loading={confirm.isPending}
                disabled={result.proposal.days.every((d) => !d.item_id)}
                onClick={() => result.proposal && confirm.mutate(result.proposal.proposal_id)}
                icon={<CalendarCheck className="h-4 w-4" aria-hidden />}
              >
                Đặt gói · {formatMoney(result.proposal.total_vnd)}
              </Button>
              <p className="text-center text-xs text-ink-mute">Thanh toán mô phỏng · đặt cả gói hoặc không ngày nào</p>
            </>
          )}
        </div>
      )}
    </Card>
  );
}

function DayList({ days }: { days: MealPlanDay[] }) {
  return (
    <ol className="space-y-2">
      {days.map((d) => (
        <li key={d.date} className="rounded-xl border border-ink-line p-3 text-sm">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="text-xs font-semibold uppercase text-brand-700">{formatDate(d.date)}</p>
              {d.item_id ? (
                <p className="font-medium">
                  {d.item_name} <span className="font-normal text-ink-mute">· {d.merchant_name}</span>
                </p>
              ) : (
                <p className="text-ink-mute">Để trống</p>
              )}
            </div>
            {d.price_vnd !== null && (
              <span className="shrink-0 text-right">
                <Money vnd={d.price_vnd} className="font-semibold" />
                {d.list_price_vnd !== null && d.list_price_vnd > d.price_vnd && <Money vnd={d.list_price_vnd} strike className="block text-xs" />}
              </span>
            )}
          </div>
          {d.reasons.length > 0 && (
            <Details summary="Vì sao?" className="mt-2">
              <ul className="list-disc pl-5 text-xs text-ink-mute">
                {d.reasons.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </Details>
          )}
          {d.empty_reason && <p className="mt-1 text-xs text-warn-700">{d.empty_reason}</p>}
        </li>
      ))}
    </ol>
  );
}

/** Lets the judge correct what the AI understood; the server re-validates with the H1 schema. */
function IntentEditor({ intent, loading, onApply }: { intent: BuyerIntent; loading: boolean; onApply: (i: BuyerIntent) => void }) {
  const [open, setOpen] = useState(false);
  const [budget, setBudget] = useState(intent.budget_per_meal_vnd !== null ? String(intent.budget_per_meal_vnd) : '');
  const [notSpicy, setNotSpicy] = useState(intent.must.not_spicy === true);
  const [veg, setVeg] = useState(intent.must.vegetarian === true);
  const [noRepeat, setNoRepeat] = useState(intent.variety === 'no_repeat_plan');
  const parsed = parseMoneyInput(budget);
  if (!open) {
    return (
      <Button size="sm" variant="ghost" className="-ml-2" onClick={() => setOpen(true)}>
        Sửa yêu cầu
      </Button>
    );
  }
  return (
    <div className="mt-3 space-y-3 rounded-xl border border-ink-line p-3">
      <Field htmlFor="mp-budget" label="Ngân sách mỗi bữa" hint={parsed ? formatMoney(parsed) : 'Ví dụ 35k'} error={budget && !parsed ? 'Không đọc được số tiền' : null}>
        <input id="mp-budget" className={inputCls} value={budget} onChange={(e) => setBudget(e.target.value)} inputMode="numeric" />
      </Field>
      <Checkbox id="mp-ns" checked={notSpicy} onChange={setNotSpicy} label="Không cay" />
      <Checkbox id="mp-veg" checked={veg} onChange={setVeg} label="Món chay" />
      <Checkbox id="mp-nr" checked={noRepeat} onChange={setNoRepeat} label="Không lặp món trong cả gói" />
      <Button
        size="sm"
        loading={loading}
        disabled={!parsed}
        onClick={() =>
          onApply({
            ...intent,
            budget_per_meal_vnd: parsed,
            must: { ...intent.must, not_spicy: notSpicy ? true : null, vegetarian: veg ? true : null },
            variety: noRepeat ? 'no_repeat_plan' : null,
            missing_fields: [],
            clarification_question: null,
            needs_clarification: false,
          })
        }
      >
        Đề xuất lại
      </Button>
    </div>
  );
}

function UpcomingPreorders() {
  const q = useQuery({ queryKey: qk.orders, queryFn: ({ signal }) => api.orders(signal) });
  const list = (q.data?.preorders ?? [])
    .filter((p) => p.status === 'held' || p.status === 'locked')
    .sort((a, b) => a.service_date.localeCompare(b.service_date));
  return (
    <Card title="Suất sắp tới">
      {q.isPending && <Spinner />}
      {q.error && <ErrorBox error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && list.length === 0 && <Empty>Chưa có suất nào.</Empty>}
      <ul className="divide-y divide-ink-line">
        {list.map((p) => (
          <PlanPreorderRow key={p.preorder_id} p={p} />
        ))}
      </ul>
    </Card>
  );
}

function PlanPreorderRow({ p }: { p: BuyerPreorder }) {
  const toast = useToast();
  const [showAlt, setShowAlt] = useState(false);
  const alt = useQuery({ queryKey: qk.alternatives(p.preorder_id), queryFn: ({ signal }) => api.alternatives(p.preorder_id, signal), enabled: showAlt && p.can_modify });
  const cancel = useMutation({ mutationFn: () => api.cancelPreorder(p.preorder_id), onSuccess: () => toast.show({ tone: 'info', title: `Đã hủy suất ${formatDate(p.service_date)}` }) });
  const modify = useMutation({
    mutationFn: (a: { item_id: string; price: number }) => api.modifyPreorder(p.preorder_id, { item_id: a.item_id, expected_unit_price_vnd: a.price }),
    onSuccess: () => {
      setShowAlt(false);
      toast.show({ tone: 'success', title: `Đã đổi món ngày ${formatDate(p.service_date)}` });
    },
  });
  return (
    <li className="py-2.5 text-sm">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-xs font-semibold text-brand-700">{formatDate(p.service_date)}</p>
          <p className="font-medium">
            {p.item_name} <span className="font-normal text-ink-mute">· {p.merchant_name}</span>
          </p>
          {p.can_modify && <p className="text-xs text-ink-mute">sửa được đến {formatSimTime(p.lock_at)}</p>}
        </div>
        <div className="shrink-0 text-right">
          <Money vnd={p.unit_price_vnd} className="font-semibold" />
          <div>
            <Badge tone={p.can_modify ? 'info' : 'neutral'}>{p.status === 'locked' ? 'đã khóa' : p.status === 'held' ? 'đang giữ' : p.status}</Badge>
          </div>
        </div>
      </div>
      {p.can_modify && (
        <div className="mt-1 flex flex-wrap gap-1">
          <Button size="sm" variant="ghost" className="-ml-2" aria-expanded={showAlt} onClick={() => setShowAlt((v) => !v)}>
            Đổi món
          </Button>
          <Button size="sm" variant="ghostDanger" loading={cancel.isPending} onClick={() => cancel.mutate()}>
            Hủy suất
          </Button>
        </div>
      )}
      {cancel.error && <ErrorBox error={cancel.error} />}
      {modify.error && <ErrorBox error={modify.error} />}
      {showAlt && (
        <div className="mt-2">
          {alt.isPending && <Spinner />}
          {alt.error && <ErrorBox error={alt.error} />}
          {alt.data && (
            <ul className="divide-y divide-ink-line rounded-xl border border-ink-line">
              {alt.data.alternatives.length === 0 && <li className="px-3 py-2 text-ink-mute">Không còn món khác ngày này.</li>}
              {alt.data.alternatives.map((a) => (
                <li key={a.item_id} className="flex items-center justify-between gap-2 px-3 py-2">
                  <span className="min-w-0">
                    {a.item_name} <span className="text-xs text-ink-mute">· {a.merchant_name} · còn {a.remaining_capacity}</span>
                  </span>
                  <Button size="sm" loading={modify.isPending} onClick={() => modify.mutate({ item_id: a.item_id, price: a.preorder_price_vnd })}>
                    {formatMoney(a.preorder_price_vnd)}
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </li>
  );
}
