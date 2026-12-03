import { Trash2 } from 'lucide-react';
import { useId, useState } from 'react';
import type { NlParseResponse, UtteranceIssue } from '../api/types';
import { Alert, Badge, Button, FallbackTag, IntInput, cx, inputCls } from './ui';

const ISSUE_VI: Record<UtteranceIssue, string> = {
  name_unmatched: 'Chưa khớp tên — hãy chọn trong danh mục.',
  name_ambiguous: 'Tên chưa rõ — hãy chọn đúng mục.',
  quantity_missing: 'Thiếu số lượng.',
  quantity_negative: 'Số âm không hợp lệ.',
  quantity_not_integer: 'Số lượng phải là số nguyên theo đơn vị gốc.',
  quantity_too_large: 'Số lượng quá lớn, hãy kiểm tra lại.',
  unit_missing: 'Thiếu đơn vị.',
  unit_mismatch: 'Đơn vị không khớp với đơn vị gốc.',
  unit_needs_size: 'Cần biết mỗi gói/hộp bao nhiêu — nhập số theo đơn vị gốc.',
  unit_unknown: 'Không hiểu đơn vị — nhập số theo đơn vị gốc.',
};

export interface DraftOption {
  id: string;
  name: string;
  unit: string;
}

interface Row {
  key: number;
  raw: string;
  id: string;
  qty: number | null;
  note: string | null;
}

/**
 * Draft of a merchant sentence (H2, §7.3): the AI's reading is shown for review; nothing is written
 * until the merchant confirms (Q5). Names can be re-matched and quantities corrected.
 */
export function UtteranceDraft({
  parse,
  options,
  qtyLabel,
  confirmLabel,
  loading,
  onConfirm,
  onCancel,
}: {
  parse: NlParseResponse;
  options: DraftOption[];
  qtyLabel: string;
  confirmLabel: string;
  loading?: boolean;
  onConfirm: (rows: { id: string; qty: number }[]) => void;
  onCancel: () => void;
}) {
  const baseId = useId();
  const [rows, setRows] = useState<Row[]>(() =>
    parse.items.map((it, i) => ({
      key: i,
      raw: it.raw_name,
      id: it.matched_id ?? '',
      qty: it.quantity_base,
      note: it.question ?? (it.issue ? ISSUE_VI[it.issue] : null),
    })),
  );
  const byId = new Map(options.map((o) => [o.id, o]));
  const ids = rows.map((r) => r.id).filter(Boolean);
  const duplicates = new Set(ids.filter((id, i) => ids.indexOf(id) !== i));
  const invalid = rows.some((r) => !r.id || r.qty === null || r.qty < 0) || duplicates.size > 0;

  const update = (key: number, patch: Partial<Row>) => setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r)));

  return (
    <div className="space-y-3 rounded-xl border border-brand-200 bg-brand-50/40 p-3">
      <div className="flex flex-wrap items-center gap-1">
        <p className="text-sm font-medium">Bản nháp AI hiểu từ câu nói — kiểm tra rồi xác nhận</p>
        <FallbackTag show={parse.fallback_used} />
      </div>
      {rows.length === 0 && <Alert tone="warn">Chưa đọc được mục nào. Hãy nói rõ tên và số lượng, ví dụ “còn 2 ký sườn”.</Alert>}
      <ul className="space-y-2">
        {rows.map((r) => {
          const opt = byId.get(r.id);
          const dup = duplicates.has(r.id);
          return (
            <li key={r.key} className="rounded-xl border border-ink-line bg-white p-3">
              <div className="flex items-start justify-between gap-2">
                <p className="text-xs text-ink-mute">
                  Bạn nói: <span className="font-medium text-ink">“{r.raw}”</span>
                </p>
                <button
                  type="button"
                  onClick={() => setRows((rs) => rs.filter((x) => x.key !== r.key))}
                  className="rounded p-1 text-ink-mute hover:bg-ink-surface"
                  aria-label={`Bỏ dòng “${r.raw}”`}
                >
                  <Trash2 className="h-4 w-4" aria-hidden />
                </button>
              </div>
              <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-[1fr,10rem]">
                <div>
                  <label htmlFor={`${baseId}-id-${r.key}`} className="sr-only">
                    Mục khớp cho “{r.raw}”
                  </label>
                  <select
                    id={`${baseId}-id-${r.key}`}
                    className={cx(inputCls, !r.id && 'border-warn-600')}
                    value={r.id}
                    onChange={(e) => update(r.key, { id: e.target.value, note: null })}
                  >
                    <option value="">— Chọn mục —</option>
                    {options.map((o) => (
                      <option key={o.id} value={o.id}>
                        {o.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="flex items-center gap-2">
                  <IntInput
                    id={`${baseId}-qty-${r.key}`}
                    ariaLabel={`${qtyLabel} cho “${r.raw}”`}
                    value={r.qty}
                    min={0}
                    invalid={r.qty === null || r.qty < 0}
                    onChange={(v) => update(r.key, { qty: v })}
                  />
                  <span className="shrink-0 text-sm text-ink-mute">{opt?.unit ?? ''}</span>
                </div>
              </div>
              {r.note && <p className="mt-1 text-xs text-warn-700">{r.note}</p>}
              {dup && <p className="mt-1 text-xs text-red-700">Mục này xuất hiện hai lần — hãy giữ một dòng.</p>}
            </li>
          );
        })}
      </ul>
      {parse.unmatched.length > 0 && (
        <div className="text-sm">
          <p className="text-ink-mute">Phần chưa hiểu (không ghi):</p>
          <div className="mt-1 flex flex-wrap gap-1">
            {parse.unmatched.map((u) => (
              <Badge key={u} tone="warn">
                {u}
              </Badge>
            ))}
          </div>
        </div>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" onClick={onCancel}>
          Hủy bản nháp
        </Button>
        <Button
          variant="ok"
          loading={loading}
          disabled={invalid || rows.length === 0}
          onClick={() => onConfirm(rows.map((r) => ({ id: r.id, qty: r.qty ?? 0 })))}
        >
          {confirmLabel}
        </Button>
      </div>
      {invalid && rows.length > 0 && <p className="text-xs text-ink-mute">Mỗi dòng cần chọn mục và có số lượng ≥ 0 trước khi xác nhận.</p>}
    </div>
  );
}
