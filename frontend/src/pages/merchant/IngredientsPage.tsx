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
  ErrorBox,
  Explanations,
  IntInput,
  Money,
  PageTitle,
  PhaseNotice,
  SimTag,
  Spinner,
  Stat,
  inputCls,
} from '../../components/ui';
import { useClock } from '../../hooks/clock';
import { phaseIn } from '../../lib/clock';
import { formatDate, formatQty } from '../../lib/format';

export function IngredientsPage() {
  const { clock } = useClock();
  return (
    <div className="space-y-4">
      <PageTitle
        title="Nguyên liệu & Gom đơn"
        description="D · Đi chợ chung: AI dự báo nhu cầu ngày mai, quy ra nguyên liệu; 20:00 gom đơn nhiều quán để đạt giá sỉ — không quán nào trả hơn mua riêng."
      />
      <StockSection />
      <NeedsSection />
      {phaseIn(clock.phase, ['P2', 'P3', 'P4', 'P5', 'P6', 'P7', 'P8']) ? (
        <ResultSection />
      ) : (
        <Card title="Kết quả gom đơn">
          <PhaseNotice>Gom đơn chốt lúc P2 · 20:00 (Thứ Tư). Kết quả và tiền tiết kiệm sẽ hiện ở đây.</PhaseNotice>
        </Card>
      )}
    </div>
  );
}

// --------------------------------------------------------------------------------------- UC-M01
function StockSection() {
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
        lines: res.needs_recomputed ? ['Nhu cầu nguyên liệu đã được tính lại — hãy chọn lại gom đơn / mua riêng.'] : undefined,
      });
    },
  });

  const data: IngredientsResponse | undefined = q.data;
  const canAdjust = data?.can_adjust ?? false;

  return (
    <Card title="Tồn nguyên liệu" subtitle="Theo lô còn hạn (dùng trước lô hết hạn trước — FEFO). Đơn vị gốc: g, ml hoặc cái.">
      {q.isPending && <Spinner />}
      {q.error && <ErrorBox error={q.error} onRetry={() => void q.refetch()} />}
      {data && (
        <>
          <ul className="divide-y divide-ink-line rounded-xl border border-ink-line">
            {data.ingredients.map((ing) => {
              const nextExpiry = [...ing.lots].filter((l) => l.qty_remaining > 0).sort((a, b) => a.expiry_date.localeCompare(b.expiry_date))[0];
              return (
                <li key={ing.ingredient_id} className="flex items-center justify-between gap-2 px-3 py-2 text-sm">
                  <span className="min-w-0">
                    <span className="flex items-center gap-1 font-medium">
                      {ing.name}
                      {ing.needs_cold && <Snowflake className="h-3.5 w-3.5 text-blue-600" aria-label="cần bảo quản lạnh" />}
                    </span>
                    <span className="text-xs text-ink-mute">
                      {ing.lots.filter((l) => l.qty_remaining > 0).length} lô
                      {nextExpiry ? ` · lô gần hết hạn: ${formatDate(nextExpiry.expiry_date)}` : ''}
                    </span>
                  </span>
                  <span className={ing.qty_on_hand === 0 ? 'text-ink-mute' : 'font-semibold tabular-nums'}>{formatQty(ing.qty_on_hand, ing.base_unit)}</span>
                </li>
              );
            })}
          </ul>

          <div className="mt-4 space-y-3">
            {clock.phase === 'P1' && canAdjust && (
              <Alert tone="warn">Cập nhật tồn ở P1 sẽ tính lại nhu cầu nguyên liệu và xóa lựa chọn gom đơn trước đó (bạn chọn lại).</Alert>
            )}
            <UtteranceInput
              label="Cập nhật tồn bằng câu nói"
              placeholder="Ví dụ: còn 2 ký sườn, 5 ký gạo, trứng còn 30 quả"
              examples={['còn 2 ký sườn, 5 ký gạo, trứng còn 30 quả', 'nước mắm còn 1 lít rưỡi']}
              submitLabel="Đọc câu nói"
              loading={parse.isPending}
              disabled={!canAdjust}
              disabledReason="Chỉ cập nhật tồn được ở P0–P1 (và ở P3 nếu quán tự mua riêng, để nhập lượng đã mua)."
              onSubmit={(t) => parse.mutate(t)}
            />
            {parse.error && <ErrorBox error={parse.error} />}
            {draft && (
              <UtteranceDraft
                key={draftNo}
                parse={draft}
                options={data.catalog.map((c) => ({ id: c.ingredient_id, name: c.name, unit: c.base_unit === 'cai' ? 'cái' : c.base_unit }))}
                qtyLabel="Tồn mới"
                confirmLabel="Xác nhận cập nhật tồn"
                loading={adjust.isPending}
                onCancel={() => setDraft(null)}
                onConfirm={(rows) => adjust.mutate(rows)}
              />
            )}
            {adjust.error && <ErrorBox error={adjust.error} />}
            <p className="text-xs text-ink-mute">Số bạn xác nhận là tồn mới (không phải phần chênh lệch). Giảm → trừ dần các lô theo FEFO; tăng → tạo một lô mới.</p>
          </div>
        </>
      )}
    </Card>
  );
}

// --------------------------------------------------------------------------------------- UC-M03
function NeedsSection() {
  const { clock } = useClock();
  const [alpha, setAlpha] = useState<Alpha>(0.75);
  const active = clock.phase === 'P1';
  const q = useQuery({ queryKey: qk.needs(alpha), queryFn: ({ signal }) => api.needs(alpha, signal), enabled: active });

  if (!active) {
    return (
      <Card title="Nhu cầu nguyên liệu cho ngày mai">
        <PhaseNotice>
          {clock.phase === 'P0'
            ? 'Mở lúc P1 · 19:00: khi suất đặt trước ngày Thứ Năm khóa, AI dự báo và quy ra nguyên liệu cần mua.'
            : 'Đã chốt lúc 20:00. Xem kết quả gom đơn bên dưới.'}
        </PhaseNotice>
      </Card>
    );
  }
  return (
    <Card
      title="Nhu cầu nguyên liệu cho ngày mai"
      subtitle="Tối thiểu = đủ cho suất đặt trước đã khóa; đề xuất = theo mức phục vụ α trên 200 kịch bản nhu cầu (mô phỏng)."
    >
      <div className="mb-3 space-y-1">
        <label htmlFor="alpha" className="block text-sm font-medium">
          Mức phục vụ α (xem trước)
        </label>
        <select id="alpha" className={inputCls} value={alpha} onChange={(e) => setAlpha(Number(e.target.value) as Alpha)}>
          <option value={0.5}>0,50 — mua ít, rủi ro thiếu cao hơn</option>
          <option value={0.75}>0,75 — mặc định</option>
          <option value={0.9}>0,90 — mua nhiều hơn, ít rủi ro thiếu</option>
        </select>
      </div>
      {q.isPending && <Spinner />}
      {q.error && <ErrorBox error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && isNotAvailable(q.data) && <PhaseNotice>Nhu cầu đang được tính, vui lòng chờ…</PhaseNotice>}
      {q.data && !isNotAvailable(q.data) && <NeedsEditor key={`${q.data.cycle_id}:${alpha}:${q.data.participation?.choice ?? ''}`} data={q.data} alpha={alpha} />}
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

  return (
    <div className="space-y-3">
      {p && (
        <Alert tone="success">
          Đã chọn: <strong>{p.choice === 'groupbuy' ? 'tham gia gom đơn' : 'tự mua riêng'}</strong>
          {p.decided_by === 'merchant' ? ' (do bạn chọn)' : ''}. Bạn vẫn có thể đổi trước 20:00.
        </Alert>
      )}
      <ul className="space-y-2">
        {data.lines.map((l) => {
          const v = valueOf(l.ingredient_id, l.need_confirmed ?? l.need_recommended);
          const bad = v === null || v < l.need_min;
          return (
            <li key={l.ingredient_id} className="rounded-xl border border-ink-line p-3 text-sm">
              <div className="flex items-start justify-between gap-2">
                <p className="font-medium">{l.name}</p>
                {l.need_recommended === 0 && <Badge>không cần mua</Badge>}
              </div>
              <div className="mt-1 grid grid-cols-3 gap-2 text-xs text-ink-mute">
                <span>
                  Tồn còn hạn
                  <span className="block font-medium tabular-nums text-ink">{formatQty(l.inv_usable, l.base_unit)}</span>
                </span>
                <span>
                  Tối thiểu
                  <span className="block font-medium tabular-nums text-ink">{formatQty(l.need_min, l.base_unit)}</span>
                </span>
                <span>
                  Đề xuất
                  <span className="block font-medium tabular-nums text-ink">{formatQty(l.need_recommended, l.base_unit)}</span>
                </span>
              </div>
              <div className="mt-2 flex items-center gap-2">
                <label htmlFor={`need-${l.ingredient_id}`} className="shrink-0 text-xs text-ink-mute">
                  Cần mua (xác nhận)
                </label>
                <IntInput
                  id={`need-${l.ingredient_id}`}
                  value={v}
                  min={l.need_min}
                  invalid={bad}
                  onChange={(nv) => setEdits((e) => ({ ...e, [l.ingredient_id]: nv }))}
                  className="w-full max-w-[10rem]"
                />
                <span className="text-xs text-ink-mute">{l.base_unit === 'cai' ? 'cái' : l.base_unit}</span>
              </div>
              {bad && <p className="mt-1 text-xs text-red-700">Không thấp hơn tối thiểu {formatQty(l.need_min, l.base_unit)} (đủ cho suất đã khóa).</p>}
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
      <Explanations items={data.explanations} />
      {confirm.error && <ErrorBox error={confirm.error} />}
      <div className="flex flex-col gap-2 sm:flex-row sm:justify-end">
        <Button variant="secondary" loading={confirm.isPending} onClick={() => confirm.mutate('standalone')}>
          Tự mua riêng theo đề xuất
        </Button>
        <Button loading={confirm.isPending} disabled={belowMin.length > 0} onClick={() => confirm.mutate('groupbuy')}>
          Xác nhận & tham gia gom đơn
        </Button>
      </div>
      <p className="text-xs text-ink-mute">
        Mua riêng dùng đúng số đề xuất (không dùng số đã sửa). Nếu đến 20:00 chưa chọn, hệ thống không tự đặt hàng thay bạn.
      </p>
    </div>
  );
}

// --------------------------------------------------------------------------------------- UC-M04
function ResultSection() {
  const q = useQuery({ queryKey: qk.groupbuyResult, queryFn: ({ signal }) => api.groupbuyResult(signal) });
  return (
    <Card title="Kết quả gom đơn" subtitle="So với mua riêng theo bảng giá có trong hệ thống (nhà cung cấp + chợ lẻ tham chiếu).">
      {q.isPending && <Spinner />}
      {q.error && <ErrorBox error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && isNotAvailable(q.data) && <PhaseNotice>Kết quả gom đơn chưa có.</PhaseNotice>}
      {q.data && !isNotAvailable(q.data) && <GroupbuyView r={q.data} />}
    </Card>
  );
}

const DECIDED_BY_VI: Record<string, string> = {
  merchant: 'do bạn chọn',
  auto_agent: 'tác nhân mô phỏng',
  auto_setting: 'theo cài đặt tự mua riêng',
  auto_obligation: 'chưa chọn — chỉ mua đủ cho suất đã khóa',
};

function GroupbuyView({ r }: { r: GroupbuyResult }) {
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-1">
        <Badge tone={r.participated ? 'ok' : 'neutral'}>{r.participated ? 'Tham gia gom đơn' : 'Mua riêng'}</Badge>
        {r.decided_by && <Badge>{DECIDED_BY_VI[r.decided_by] ?? r.decided_by}</Badge>}
        {r.cycle_status === 'fallback_standalone' && <Badge tone="warn">bộ tối ưu dự phòng: mọi quán mua riêng</Badge>}
        {r.cycle_status === 'delivered' && <Badge tone="info">đã giao 06:00</Badge>}
      </div>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
        <Stat label={<>Nếu mua riêng <SimTag /></>} value={<Money vnd={r.standalone_cost_vnd} />} />
        <Stat label={<>Chi phí của bạn <SimTag /></>} value={<Money vnd={r.group_cost_vnd} />} sub={r.delivery_fee_vnd > 0 ? <>gồm phí giao <Money vnd={r.delivery_fee_vnd} /></> : undefined} />
        <Stat tone="ok" label={<>Tiết kiệm <SimTag /></>} value={<Money vnd={r.saving_vnd} />} />
      </div>
      <ul className="divide-y divide-ink-line rounded-xl border border-ink-line text-sm">
        {r.lines.map((l, i) => (
          <li key={`${l.ingredient_id}-${l.supplier_id}-${i}`} className="px-3 py-2">
            <div className="flex items-start justify-between gap-2">
              <span className="min-w-0">
                <span className="block font-medium">{l.ingredient_name}</span>
                <span className="text-xs text-ink-mute">
                  {l.supplier_name} · {l.mode === 'group' ? 'gom đơn' : 'mua riêng'} · bậc giá {l.tier_no}
                </span>
              </span>
              <span className="shrink-0 text-right">
                <Money vnd={l.cost_vnd} className="font-semibold" />
                <span className="block text-xs text-ink-mute">
                  {l.packs} gói × <Money vnd={l.price_per_pack_vnd} /> ({formatQty(l.qty_base, l.base_unit)})
                </span>
              </span>
            </div>
          </li>
        ))}
        {r.lines.length === 0 && <li className="px-3 py-2 text-ink-mute">Không cần mua thêm nguyên liệu.</li>}
      </ul>
      <Explanations items={r.explanations} />
    </div>
  );
}
