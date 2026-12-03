import { useMutation } from '@tanstack/react-query';
import { CheckCircle2, KeyRound } from 'lucide-react';
import { useState } from 'react';
import { api } from '../../api/endpoints';
import type { ConfirmPickupResponse } from '../../api/types';
import { Button, Card, ErrorBox, Money, PageTitle, PhaseNotice, cx, inputCls } from '../../components/ui';
import { useClock } from '../../hooks/clock';
import { phaseIn } from '../../lib/clock';

const CODE_RE = /^[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{6}$/;

function normalizePickupCode(raw: string): string {
  return raw.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 6);
}

/** UC-M06: confirm that a buyer picked up their order with the 6-character code. */
export function PickupPage() {
  const { clock } = useClock();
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
    <div className="space-y-4">
      <PageTitle title="Lấy món" description="Người mua đọc mã lấy món 6 ký tự; quán nhập mã để xác nhận đã giao." />
      {!open && (
        <PhaseNotice>
          Xác nhận lấy món làm được ở P5 (suất đặt trước, 11:00–13:30) và P7 (đặt giữ giờ vàng, trong khung giờ vàng). Đang ở {clock.phase}.
        </PhaseNotice>
      )}
      <Card title="Nhập mã lấy món">
        <form
          className="flex flex-col gap-2 sm:flex-row sm:items-end"
          onSubmit={(e) => {
            e.preventDefault();
            if (valid) confirm.mutate(code);
          }}
        >
          <div className="flex-1 space-y-1">
            <label htmlFor="pickup-code" className="block text-sm font-medium">
              Mã lấy món
            </label>
            <input
              id="pickup-code"
              value={code}
              disabled={!open}
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              inputMode="text"
              placeholder="VD: K7M2QX"
              aria-describedby="pickup-hint"
              onChange={(e) => setCode(normalizePickupCode(e.target.value))}
              className={cx(inputCls, 'font-mono text-lg uppercase tracking-[0.3em]')}
            />
            <p id="pickup-hint" className="text-xs text-ink-mute">
              6 ký tự (chữ in hoa và số, không có O, I, L, 0, 1). Người mua xem mã trong “Đơn của tôi”.
            </p>
          </div>
          <Button type="submit" variant="ok" disabled={!open || !valid} loading={confirm.isPending} icon={<KeyRound className="h-4 w-4" aria-hidden />}>
            Xác nhận đã giao
          </Button>
        </form>
        {confirm.error && (
          <div className="mt-3">
            <ErrorBox error={confirm.error} />
          </div>
        )}
      </Card>
      {done.length > 0 && (
        <Card title="Vừa xác nhận">
          <ul className="space-y-2" aria-live="polite">
            {done.map((d) => (
              <li key={d.order_id} className="flex items-start gap-2 rounded-xl border border-ok-200 bg-ok-50 p-3 text-sm">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-ok-600" aria-hidden />
                <div className="min-w-0 flex-1">
                  <p className="font-medium">
                    <span className="font-mono">{d.code}</span> · {d.owner_type === 'preorder' ? 'suất đặt trước' : 'đặt giữ giờ vàng'} · {d.buyer_label}
                  </p>
                  <p className="text-ink-mute">
                    {d.lines.map((l) => `${l.qty} × ${l.item_name}`).join(', ')} · <Money vnd={d.total_vnd} /> (đã thanh toán mô phỏng)
                  </p>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
