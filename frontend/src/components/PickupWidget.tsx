import { useMutation } from '@tanstack/react-query';
import { CheckCircle2, KeyRound } from 'lucide-react';
import { useId, useState } from 'react';
import { api } from '../api/endpoints';
import type { ConfirmPickupResponse } from '../api/types';
import { useClock } from '../hooks/clock';
import { phaseIn } from '../lib/clock';
import { Button, Card, ErrorBox, Money, PhaseHint, cx, inputCls } from './ui';

const CODE_RE = /^[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{6}$/;

function normalizePickupCode(raw: string): string {
  return raw.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 6);
}

/** UC-M06 "Lấy món": the merchant types the buyer's 6-character code. Open at lunch (P5) and golden hour (P7). */
export function PickupWidget({ title = 'Lấy món', tone = 'default' }: { title?: string; tone?: 'default' | 'brand' }) {
  const { clock } = useClock();
  const id = useId();
  const open = phaseIn(clock.phase, ['P5', 'P7']);
  const [code, setCode] = useState('');
  const [done, setDone] = useState<(ConfirmPickupResponse & { code: string })[]>([]);
  const confirm = useMutation({
    mutationFn: (c: string) => api.confirmPickup(c),
    onSuccess: (res, c) => {
      setDone((d) => [{ ...res, code: c }, ...d].slice(0, 10));
      setCode('');
    },
  });
  const valid = CODE_RE.test(code);

  return (
    <Card title={title} tone={tone}>
      {!open ? (
        <PhaseHint>Mở lúc 11:00 (suất trưa) và 18:00 (giờ vàng)</PhaseHint>
      ) : (
        <form
          className="flex items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (valid) confirm.mutate(code);
          }}
        >
          <div className="min-w-0 flex-1 space-y-1">
            <label htmlFor={`${id}-code`} className="block text-sm font-medium">
              Mã của khách
            </label>
            <input
              id={`${id}-code`}
              value={code}
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              inputMode="text"
              placeholder="K7M2QX"
              aria-describedby={`${id}-hint`}
              onChange={(e) => setCode(normalizePickupCode(e.target.value))}
              className={cx(inputCls, 'font-mono text-lg uppercase tracking-[0.3em]')}
            />
          </div>
          <Button type="submit" variant="ok" disabled={!valid} loading={confirm.isPending} icon={<KeyRound className="h-4 w-4" aria-hidden />}>
            Đã giao
          </Button>
        </form>
      )}
      {open && (
        <p id={`${id}-hint`} className="mt-1 text-xs text-ink-mute">
          6 ký tự, khách xem trong “Đơn của tôi”.
        </p>
      )}
      {confirm.error && (
        <div className="mt-3">
          <ErrorBox error={confirm.error} />
        </div>
      )}
      {done.length > 0 && (
        <ul className="mt-3 space-y-2" aria-live="polite" aria-label="Vừa xác nhận">
          {done.map((d) => (
            <li key={d.order_id} className="flex items-start gap-2 rounded-xl border border-ok-200 bg-ok-50 p-2.5 text-sm">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-ok-600" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="font-medium">
                  <span className="font-mono">{d.code}</span> · {d.buyer_label}
                </p>
                <p className="text-xs text-ink-mute">
                  {d.lines.map((l) => `${l.qty} × ${l.item_name}`).join(', ')} · <Money vnd={d.total_vnd} /> ·{' '}
                  {d.owner_type === 'preorder' ? 'đặt trước' : 'giờ vàng'}
                </p>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
