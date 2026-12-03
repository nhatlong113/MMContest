import { useMutation } from '@tanstack/react-query';
import { useState } from 'react';
import { api } from '../api/endpoints';
import type { CheckpointContext, NlParseResponse, StockExpectedData } from '../api/types';
import { useToast } from './Toast';
import { UtteranceDraft } from './UtteranceDraft';
import { UtteranceInput } from './UtteranceInput';
import { Button, ErrorBox, IntInput } from './ui';

const COPY: Record<CheckpointContext, { label: string; placeholder: string; examples: string[]; formTitle: string; submit: string }> = {
  afternoon_16h: {
    label: 'Báo số suất mẻ chiều đang có bằng câu nói',
    placeholder: 'Ví dụ: cơm sườn còn 14, bì chả còn 6',
    examples: ['cơm sườn còn 14, bì chả còn 6'],
    formTitle: 'Hoặc nhập số đã đếm',
    submit: 'Gửi số đã đếm',
  },
  end_of_day: {
    label: 'Báo số dư cuối ngày bằng câu nói',
    placeholder: 'Ví dụ: còn 3 suất sườn, bì chả hết sạch',
    examples: ['còn 3 suất sườn, bì chả hết sạch'],
    formTitle: 'Hoặc nhập số dư từng món',
    submit: 'Gửi số dư',
  },
};

/**
 * Stock count by sentence (H2) or by form (UC-M07 at 16:00, UC-M09 at 21:00). The expected count from the
 * ledger is shown next to every item; nothing is written before the merchant confirms.
 */
export function StockCount({ context, data }: { context: CheckpointContext; data: StockExpectedData }) {
  const toast = useToast();
  const copy = COPY[context];
  const [draft, setDraft] = useState<NlParseResponse | null>(null);
  const [draftNo, setDraftNo] = useState(0);
  const [form, setForm] = useState<Record<string, number | null>>(() =>
    Object.fromEntries(data.items.map((i) => [i.item_id, i.reported_on_hand ?? i.expected_on_hand])),
  );
  const parse = useMutation({
    mutationFn: (text: string) => api.nlParse({ context, text }),
    onSuccess: (r) => {
      setDraft(r);
      setDraftNo((n) => n + 1);
    },
  });
  const submit = useMutation({
    mutationFn: (args: { items: { item_id: string; reported_on_hand: number }[]; source: 'merchant_nl' | 'merchant_form'; aiRunId?: string | null }) =>
      api.stockCheckpoint({ context, items: args.items, source: args.source, ai_run_id: args.aiRunId ?? null }),
    onSuccess: () => {
      setDraft(null);
      toast.show({
        tone: 'success',
        title: context === 'afternoon_16h' ? 'Đã ghi số suất mẻ chiều — đề xuất giờ vàng được tính lại' : 'Đã đối soát cuối ngày',
      });
    },
  });

  const options = data.items.map((i) => ({ id: i.item_id, name: i.name, unit: 'suất' }));
  const formInvalid = data.items.some((i) => {
    const v = form[i.item_id];
    return v === null || v === undefined || v < 0;
  });

  // end_of_day must include every item (§9.3): spoken items override the ledger, others keep the expected count.
  const fromDraft = (rows: { id: string; qty: number }[]) => {
    if (context !== 'end_of_day') return rows.map((r) => ({ item_id: r.id, reported_on_hand: r.qty }));
    const spoken = new Map(rows.map((r) => [r.id, r.qty]));
    return data.items.map((i) => ({ item_id: i.item_id, reported_on_hand: spoken.get(i.item_id) ?? i.expected_on_hand }));
  };

  return (
    <div className="space-y-4">
      <UtteranceInput
        label={copy.label}
        placeholder={copy.placeholder}
        examples={copy.examples}
        submitLabel="Đọc câu nói"
        loading={parse.isPending}
        onSubmit={(t) => parse.mutate(t)}
      />
      {parse.error && <ErrorBox error={parse.error} />}
      {draft && (
        <UtteranceDraft
          key={draftNo}
          parse={draft}
          options={options}
          qtyLabel="Số suất"
          confirmLabel="Xác nhận số suất"
          loading={submit.isPending}
          onCancel={() => setDraft(null)}
          onConfirm={(rows) => submit.mutate({ items: fromDraft(rows), source: 'merchant_nl', aiRunId: draft.ai_run_id })}
        />
      )}
      {context === 'end_of_day' && draft && (
        <p className="text-xs text-ink-mute">Món bạn không nhắc tới được giữ theo số dự kiến trong sổ.</p>
      )}

      <div>
        <p className="mb-2 text-sm font-medium">{copy.formTitle}</p>
        <ul className="divide-y divide-ink-line rounded-xl border border-ink-line">
          {data.items.map((i) => (
            <li key={i.item_id} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
              <div className="min-w-0">
                <label htmlFor={`count-${context}-${i.item_id}`} className="block font-medium">
                  {i.name}
                </label>
                <p className="text-xs text-ink-mute">
                  Theo sổ: {i.expected_on_hand} suất (tự do {i.free_stock}
                  {i.open_preorders > 0 ? `, đặt trước chưa lấy ${i.open_preorders}` : ''}
                  {i.open_gh > 0 ? `, giờ vàng đang giữ/đăng ${i.open_gh}` : ''})
                  {i.reported_on_hand !== null ? ` · đã báo ${i.reported_on_hand}` : ''}
                </p>
              </div>
              <IntInput
                id={`count-${context}-${i.item_id}`}
                value={form[i.item_id] ?? null}
                min={0}
                invalid={(form[i.item_id] ?? -1) < 0}
                onChange={(v) => setForm((f) => ({ ...f, [i.item_id]: v }))}
                className="w-20 shrink-0 text-center"
              />
            </li>
          ))}
        </ul>
        {submit.error && (
          <div className="mt-2">
            <ErrorBox error={submit.error} />
          </div>
        )}
        <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:justify-end">
          {context === 'end_of_day' && (
            <Button
              variant="secondary"
              loading={submit.isPending}
              onClick={() =>
                submit.mutate({
                  items: data.items.map((i) => ({ item_id: i.item_id, reported_on_hand: i.expected_on_hand })),
                  source: 'merchant_form',
                })
              }
            >
              Đúng như sổ
            </Button>
          )}
          <Button
            loading={submit.isPending}
            disabled={formInvalid}
            onClick={() =>
              submit.mutate({
                items: data.items.map((i) => ({ item_id: i.item_id, reported_on_hand: form[i.item_id] ?? 0 })),
                source: 'merchant_form',
              })
            }
          >
            {copy.submit}
          </Button>
        </div>
      </div>
    </div>
  );
}
