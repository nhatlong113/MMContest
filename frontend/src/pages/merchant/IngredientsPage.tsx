import { useMutation, useQuery } from '@tanstack/react-query';
import { Snowflake } from 'lucide-react';
import { useState } from 'react';
import { isNotAvailable } from '../../api/client';
import { api, qk } from '../../api/endpoints';
import type { Alpha, GroupbuyResult, IngredientsResponse, NeedsData, NlParseResponse } from '../../api/types';
import { useToast } from '../../components/Toast';
import { UtteranceDraft } from '../../components/UtteranceDraft';
import { UtteranceInput } from '../../components/UtteranceInput';
import {
  Alert,
  Badge,
  Button,
  Card,
  Details,
  ErrorBox,
  Explanations,
  IntInput,
  Money,
  PageTitle,
  PhaseHint,
  Segmented,
  SimTag,
  Spinner,
  Stat,
} from '../../components/ui';
import { useClock } from '../../hooks/clock';
import { opensAt, phaseIn } from '../../lib/clock';
import { formatDate, formatMoney, formatQty } from '../../lib/format';

/** Stock by sentence (UC-M01) + needs and group-buy choice (UC-M03) + group-buy result (UC-M04), ordered by phase. */
export function IngredientsPage() {
  const { clock } = useClock();
  const after = phaseIn(clock.phase, ['P2', 'P3', 'P4', 'P5', 'P6', 'P7', 'P8']);
  return (
    <div className="space-y-4">
      <PageTitle title="Nguyên liệu" description="Đi chợ chung với quán gần bạn để có giá sỉ." />
      {clock.phase === 'P0' && (
        <>
          <StockSection primary />
          <PhaseHint>Nhu cầu & gom đơn: {opensAt('P1').toLowerCase()}</PhaseHint>
        </>
      )}
      {clock.phase === 'P1' && (
        <>
          <NeedsSection />
          <StockSection />
        </>
      )}
      {after && (
        <>
          <ResultSection />
          <StockSection />
        </>
      )}
    </div>
  );
}

// --------------------------------------------------------------------------------------- UC-M01
function StockSection({ primary = false }: { primary?: boolean }) {
  const { clock } = useClock();
  const toast = useToast();
  const q = useQuery({ queryKey: qk.ingredients, queryFn: ({ signal }) => api.ingredients(signal) });
  const [draft, setDraft] = useState<NlParseResponse | null>(null);
  const [draftNo, setDraftNo] = useState(0);
  const parse = useMutation({
    mutationFn: (text: string) => api.nlParse({ context: 'ingredient_stock', text }),
    onSuccess: (res) => {
      setDraft(res);
      setDraftNo((n) => n + 1);
    },
  });
  const adjust = useMutation({
    mutationFn: (rows: { id: string; qty: number }[]) =>
      api.adjustIngredients({ items: rows.map((r) => ({ ingredient_id: r.id, qty_base: r.qty })), ai_run_id: draft?.ai_run_id ?? null }),
    onSuccess: (res) => {
      setDraft(null);
      toast.show({
        tone: 'success',
        title: `Đã cập nhật tồn ${res.adjusted.length} nguyên liệu`,
        lines: res.needs_recomputed ? ['Nhu cầu đã tính lại — hãy chọn lại gom đơn.'] : undefined,
      });
    },
  });

  const data: IngredientsResponse | undefined = q.data;
  const canAdjust = data?.can_adjust ?? false;

  const editor = data && canAdjust && (
    <div className="space-y-3">
      {clock.phase === 'P1' && <Alert tone="warn">Sửa tồn lúc này sẽ tính lại nhu cầu.</Alert>}
      <UtteranceInput
        label="Còn bao nhiêu nguyên liệu?"
        placeholder="còn 2 ký sườn, 5 ký gạo, trứng 30 quả"
        examples={['còn 2 ký sườn, 5 ký gạo, trứng còn 30 quả', 'nước mắm còn 1 lít rưỡi']}
        submitLabel="Đọc câu nói"
        submitVariant={primary ? 'primary' : 'secondary'}
        loading={parse.isPending}
        onSubmit={(t) => parse.mutate(t)}
      />
      {parse.error && <ErrorBox error={parse.error} />}
      {draft && (
        <UtteranceDraft
          key={draftNo}
          parse={draft}
          options={data.catalog.map((c) => ({ id: c.ingredient_id, name: c.name, unit: c.base_unit === 'cai' ? 'cái' : c.base_unit }))}
          qtyLabel="Tồn mới"
          confirmLabel="Lưu tồn mới"
          loading={adjust.isPending}
          onCancel={() => setDraft(null)}
          onConfirm={(rows) => adjust.mutate(rows)}
        />
      )}
      {adjust.error && <ErrorBox error={adjust.error} />}
    </div>
  );

  const list = data && (
    <ul className="divide-y divide-ink-line">
      {data.ingredients.map((ing) => {
        const nextExpiry = [...ing.lots].filter((l) => l.qty_remaining > 0).sort((a, b) => a.expiry_date.localeCompare(b.expiry_date))[0];
        return (
          <li key={ing.ingredient_id} className="flex items-center justify-between gap-2 py-2 text-sm">
            <span className="min-w-0">
              <span className="flex items-center gap-1 font-medium">
                {ing.name}
                {ing.needs_cold && <Snowflake className="h-3.5 w-3.5 text-blue-600" aria-label="cần bảo quản lạnh" />}
              </span>
              {nextExpiry && <span className="text-xs text-ink-mute">hạn {formatDate(nextExpiry.expiry_date)}</span>}
            </span>
            <span className={ing.qty_on_hand === 0 ? 'text-ink-mute' : 'font-semibold tabular-nums'}>{formatQty(ing.qty_on_hand, ing.base_unit)}</span>
          </li>
        );
      })}
    </ul>
  );

  if (!primary) {
    return (
      <Details summary={`Tồn kho${data ? ` · ${data.ingredients.length} nguyên liệu` : ''}`}>
        {q.isPending && <Spinner />}
        {q.error && <ErrorBox error={q.error} onRetry={() => void q.refetch()} />}
        {editor && <div className="mb-3">{editor}</div>}
        {list}
      </Details>
    );
  }
  return (
    <Card title="Cập nhật tồn kho">
      {q.isPending && <Spinner />}
      {q.error && <ErrorBox error={q.error} onRetry={() => void q.refetch()} />}
      {editor}
      {data && !canAdjust && <PhaseHint>Chưa sửa được tồn lúc này.</PhaseHint>}
      {data && (
        <Details summary={`Tồn hiện tại · ${data.ingredients.length} nguyên liệu`} className="mt-3">
          {list}
          <p className="mt-2 text-xs text-ink-mute">Số bạn nói là tồn mới; lô hết hạn trước được dùng trước.</p>
        </Details>
      )}
    </Card>
  );
}

// --------------------------------------------------------------------------------------- UC-M03
const ALPHA_OPTIONS: { value: Alpha; label: string }[] = [
  { value: 0.5, label: '50%' },
  { value: 0.75, label: '75%' },
  { value: 0.9, label: '90%' },
];

function NeedsSection() {
  const [alpha, setAlpha] = useState<Alpha>(0.75);
  const q = useQuery({ queryKey: qk.needs(alpha), queryFn: ({ signal }) => api.needs(alpha, signal) });

  return (
    <Card title={<>Cần mua cho ngày mai <SimTag text="dự báo" /></>}>
      <Segmented label="Mức đủ hàng" value={alpha} options={ALPHA_OPTIONS} onChange={setAlpha} />
      <div className="mt-3">
        {q.isPending && <Spinner />}
        {q.error && <ErrorBox error={q.error} onRetry={() => void q.refetch()} />}
        {q.data && isNotAvailable(q.data) && <PhaseHint>Đang tính nhu cầu…</PhaseHint>}
        {q.data && !isNotAvailable(q.data) && <NeedsEditor key={`${q.data.cycle_id}:${alpha}:${q.data.participation?.choice ?? ''}`} data={q.data} alpha={alpha} />}
      </div>
    </Card>
  );
}

function NeedsEditor({ data, alpha }: { data: NeedsData; alpha: Alpha }) {
  const toast = useToast();
  const [edits, setEdits] = useState<Record<string, number | null>>({});
  const confirm = useMutation({
    mutationFn: (choice: 'groupbuy' | 'standalone') => {
      const needs =
        choice === 'groupbuy'
          ? Object.entries(edits)
              .filter((e): e is [string, number] => e[1] !== null)
              .map(([ingredient_id, need_confirmed]) => ({ ingredient_id, need_confirmed }))
          : undefined;
      return api.confirmNeeds({ choice, alpha, ...(needs && needs.length > 0 ? { needs } : {}) });
    },
    onSuccess: (_r, choice) =>
      toast.show({ tone: 'success', title: choice === 'groupbuy' ? 'Đã xác nhận và tham gia gom đơn' : 'Đã chọn tự mua riêng theo đề xuất' }),
  });
  const valueOf = (id: string, fallback: number) => (id in edits ? (edits[id] ?? null) : fallback);
  const belowMin = data.lines.filter((l) => {
    const v = valueOf(l.ingredient_id, l.need_confirmed ?? l.need_recommended);
    return v === null || v < l.need_min;
  });
  const p = data.participation;

  const toBuy = data.lines.filter((l) => l.need_recommended > 0).length;

  return (
    <div className="space-y-3">
      {p && (
        <Alert tone="success">
          Đã chọn <strong>{p.choice === 'groupbuy' ? 'gom đơn' : 'mua riêng'}</strong>. Đổi được trước 20:00.
        </Alert>
      )}
      <p className="text-sm text-ink-mute">
        <strong className="text-ink">{toBuy}</strong> nguyên liệu cần mua · sửa số nếu muốn
      </p>
      <ul className="divide-y divide-ink-line rounded-xl border border-ink-line">
        {data.lines.map((l) => {
          const v = valueOf(l.ingredient_id, l.need_confirmed ?? l.need_recommended);
          const bad = v === null || v < l.need_min;
          const unit = l.base_unit === 'cai' ? 'cái' : l.base_unit;
          return (
            <li key={l.ingredient_id} className="px-3 py-2 text-sm">
              <div className="flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <label htmlFor={`need-${l.ingredient_id}`} className="block font-medium">
                    {l.name}
                  </label>
                  <p className="text-xs text-ink-mute">
                    còn {formatQty(l.inv_usable, l.base_unit)} · tối thiểu {formatQty(l.need_min, l.base_unit)}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  <IntInput
                    id={`need-${l.ingredient_id}`}
                    value={v}
                    min={l.need_min}
                    invalid={bad}
                    onChange={(nv) => setEdits((e) => ({ ...e, [l.ingredient_id]: nv }))}
                    className="w-24 text-right"
                  />
                  <span className="w-6 text-xs text-ink-mute">{unit}</span>
                </div>
              </div>
              {bad && <p className="mt-1 text-xs text-red-700">Ít nhất {formatQty(l.need_min, l.base_unit)}</p>}
              {l.warnings.map((w) => (
                <p key={w} className="mt-1 text-xs text-warn-700">
                  {w}
                </p>
              ))}
            </li>
          );
        })}
      </ul>
      {data.warnings.map((w) => (
        <Alert key={w} tone="warn">
          {w}
        </Alert>
      ))}
      {confirm.error && <ErrorBox error={confirm.error} />}
      <div className="flex flex-col-reverse gap-2 sm:flex-row sm:items-center sm:justify-end">
        <Button variant="ghost" loading={confirm.isPending} onClick={() => confirm.mutate('standalone')}>
          Tự mua riêng
        </Button>
        <Button loading={confirm.isPending} disabled={belowMin.length > 0} onClick={() => confirm.mutate('groupbuy')}>
          Gom đơn với số này
        </Button>
      </div>
      <Details summary="Vì sao?">
        <ul className="list-disc space-y-0.5 pl-5 text-sm text-ink-mute">
          <li>Tối thiểu = đủ cho suất đặt trước đã khóa.</li>
          <li>Đề xuất = đủ hàng với xác suất đã chọn, trên 200 kịch bản nhu cầu (mô phỏng).</li>
          <li>Mua riêng dùng đúng số đề xuất. Đến 20:00 chưa chọn thì hệ thống không tự đặt hàng.</li>
          {data.explanations.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
      </Details>
    </div>
  );
}

// --------------------------------------------------------------------------------------- UC-M04
function ResultSection() {
  const q = useQuery({ queryKey: qk.groupbuyResult, queryFn: ({ signal }) => api.groupbuyResult(signal) });
  return (
    <Card title="Kết quả gom đơn">
      {q.isPending && <Spinner />}
      {q.error && <ErrorBox error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && isNotAvailable(q.data) && <PhaseHint>Chưa có kết quả.</PhaseHint>}
      {q.data && !isNotAvailable(q.data) && <GroupbuyView r={q.data} />}
    </Card>
  );
}

const DECIDED_BY_VI: Record<string, string> = {
  merchant: 'bạn chọn',
  auto_agent: 'tác nhân mô phỏng',
  auto_setting: 'tự mua riêng theo cài đặt',
  auto_obligation: 'chưa chọn — chỉ mua đủ suất đã khóa',
};

function GroupbuyView({ r }: { r: GroupbuyResult }) {
  return (
    <div className="space-y-3">
      <div className="rounded-xl bg-ok-50 p-3">
        <p className="text-xs text-ok-700">
          Tiết kiệm so với mua riêng <SimTag />
        </p>
        <p className="text-3xl font-bold tabular-nums text-ok-700">{formatMoney(r.saving_vnd)}</p>
      </div>
      <div className="grid grid-cols-2 gap-2">
        <Stat label="Nếu mua riêng" value={<Money vnd={r.standalone_cost_vnd} />} />
        <Stat
          label="Bạn trả"
          value={<Money vnd={r.group_cost_vnd} />}
          sub={r.delivery_fee_vnd > 0 ? <>gồm giao <Money vnd={r.delivery_fee_vnd} /></> : undefined}
        />
      </div>
      <div className="flex flex-wrap gap-1">
        <Badge tone={r.participated ? 'ok' : 'neutral'}>{r.participated ? 'Gom đơn' : 'Mua riêng'}</Badge>
        {r.decided_by && <Badge>{DECIDED_BY_VI[r.decided_by] ?? r.decided_by}</Badge>}
        {r.cycle_status === 'fallback_standalone' && <Badge tone="warn">dự phòng: mọi quán mua riêng</Badge>}
        {r.cycle_status === 'delivered' && <Badge tone="info">đã giao 06:00</Badge>}
      </div>
      <Details summary={`Chi tiết đơn hàng · ${r.lines.length} dòng`}>
        <ul className="divide-y divide-ink-line text-sm">
          {r.lines.map((l, i) => (
            <li key={`${l.ingredient_id}-${l.supplier_id}-${i}`} className="flex items-start justify-between gap-2 py-2">
              <span className="min-w-0">
                <span className="block font-medium">{l.ingredient_name}</span>
                <span className="text-xs text-ink-mute">
                  {l.supplier_name} · {l.mode === 'group' ? 'gom' : 'riêng'} · bậc {l.tier_no}
                </span>
              </span>
              <span className="shrink-0 text-right">
                <Money vnd={l.cost_vnd} className="font-semibold" />
                <span className="block text-xs text-ink-mute">
                  {l.packs} × <Money vnd={l.price_per_pack_vnd} /> ({formatQty(l.qty_base, l.base_unit)})
                </span>
              </span>
            </li>
          ))}
          {r.lines.length === 0 && <li className="py-2 text-ink-mute">Không cần mua thêm.</li>}
        </ul>
      </Details>
      <Explanations items={r.explanations} />
    </div>
  );
}
