import { useMutation, useQuery } from '@tanstack/react-query';
import { Sunset, Timer } from 'lucide-react';
import { useState } from 'react';
import { api, qk } from '../../api/endpoints';
import type { BuyerReservation, GhCombo, GhSearchResponse } from '../../api/types';
import { IntentView } from '../../components/IntentView';
import { useToast } from '../../components/Toast';
import { UtteranceInput } from '../../components/UtteranceInput';
import { Alert, Badge, Button, Card, Details, ErrorBox, Money, PageTitle } from '../../components/ui';
import { useClock } from '../../hooks/clock';
import { formatClockTime, formatSimCountdown, simMinutesLeft } from '../../lib/format';

/** UC-B04 (search combos by sentence) + UC-B05 (hold a combo for up to 30 simulated minutes) + active holds. */
export function BuyerGoldenHour() {
  const { clock } = useClock();
  const open = clock.phase === 'P7';
  const [res, setRes] = useState<GhSearchResponse | null>(null);
  const search = useMutation({ mutationFn: (text: string) => api.ghSearch({ text }), onSuccess: setRes });

  return (
    <div className="space-y-4">
      <PageTitle title="Giờ vàng" description="Món ngon còn dư, giảm giá từ 18:00." />
      <ActiveHolds />
      {!open ? (
        <div className="flex flex-col items-center gap-2 rounded-2xl border border-dashed border-ink-line bg-white px-4 py-8 text-center">
          <Sunset className="h-8 w-8 text-brand-600" aria-hidden />
          <p className="font-semibold">{clock.phase === 'P8' ? 'Giờ vàng đã đóng lúc 21:00' : 'Mở lúc 18:00 Thứ Năm'}</p>
          <p className="text-sm text-ink-mute">Bấm “Tiếp tục” trên thanh đồng hồ để đến giờ vàng.</p>
        </div>
      ) : (
        <Card tone="brand" title="Tối nay bạn cần gì?" subtitle="Giữ tối đa 30 phút · thanh toán mô phỏng">
          <UtteranceInput
            label="Nói nhu cầu của bạn"
            placeholder="2 người, 80k, không cay"
            examples={['tối nay 2 người, 80k, không cay', '1 suất cơm dưới 30k']}
            submitLabel="Tìm combo"
            loading={search.isPending}
            onSubmit={(t) => search.mutate(t)}
          />
        </Card>
      )}
      {search.error && <ErrorBox error={search.error} />}
      {res && (
        <section aria-labelledby="combo-title" className="space-y-3">
          <h2 id="combo-title" className="text-base font-semibold">
            Combo gợi ý
          </h2>
          <IntentView env={res} />
          {res.no_match && (
            <Alert tone="warn" title="Không có combo phù hợp">
              <ul className="list-disc pl-5">
                {res.no_match_reasons.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </Alert>
          )}
          <ul className="space-y-3">
            {res.combos.map((c) => (
              <ComboCard key={c.merchant_id} combo={c} disabled={!open} />
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function ComboCard({ combo, disabled }: { combo: GhCombo; disabled: boolean }) {
  const toast = useToast();
  const reserve = useMutation({
    mutationFn: () => api.createReservation({ lines: combo.lines.map((l) => ({ offer_id: l.offer_id, qty: l.qty, expected_unit_price_vnd: l.unit_price_vnd })) }),
    onSuccess: (r) => toast.show({ tone: 'success', title: `Đã giữ combo ở ${r.merchant_name} · mã ${r.pickup_code}` }),
  });
  return (
    <li className="rounded-2xl border border-ink-line bg-white p-3 text-sm shadow-sm">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-semibold">{combo.merchant_name}</p>
          <p className="text-xs text-ink-mute">
            {combo.walk_distance_m} m · nấu {formatClockTime(combo.cooked_at)} · đến {formatClockTime(combo.window_end)}
          </p>
        </div>
        <span className="shrink-0 text-right">
          <Money vnd={combo.total_vnd} className="text-base font-bold" />
          <Money vnd={combo.list_total_vnd} strike className="block text-xs" />
          <Badge tone="ok">
            −<Money vnd={combo.saving_vnd} />
          </Badge>
        </span>
      </div>
      <ul className="mt-2 space-y-0.5">
        {combo.lines.map((l) => (
          <li key={l.offer_id} className="flex justify-between gap-2">
            <span>
              {l.qty} × {l.item_name}
            </span>
            <span className="tabular-nums">
              <Money vnd={l.unit_price_vnd} /> <Money vnd={l.list_price_vnd} strike className="text-xs" />
            </span>
          </li>
        ))}
      </ul>
      {combo.reasons.length > 0 && (
        <Details summary="Vì sao hợp?" className="mt-2">
          <ul className="list-disc pl-5 text-xs text-ink-mute">
            {combo.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </Details>
      )}
      {reserve.error && <div className="mt-2"><ErrorBox error={reserve.error} /></div>}
      <div className="mt-2 flex justify-end">
        <Button size="sm" loading={reserve.isPending} disabled={disabled || reserve.isSuccess} onClick={() => reserve.mutate()}>
          {reserve.isSuccess ? `Đã giữ · mã ${reserve.data.pickup_code}` : 'Giữ combo này'}
        </Button>
      </div>
    </li>
  );
}

/** Current holds with a countdown in SIMULATED minutes (§2.2 rule 6): it only moves when the clock advances. */
function ActiveHolds() {
  const q = useQuery({ queryKey: qk.orders, queryFn: ({ signal }) => api.orders(signal) });
  const holds = (q.data?.reservations ?? []).filter((r) => r.status === 'held');
  if (holds.length === 0) return null;
  return (
    <Card title="Bạn đang giữ">
      <ul className="space-y-2">
        {holds.map((r) => (
          <HoldRow key={r.group_id} r={r} />
        ))}
      </ul>
    </Card>
  );
}

export function HoldCountdown({ expiresAt }: { expiresAt: string }) {
  const { clock } = useClock();
  const left = simMinutesLeft(expiresAt, clock.sim_now);
  return (
    <span className="inline-flex items-center gap-1 text-xs font-medium text-warn-700">
      <Timer className="h-3.5 w-3.5" aria-hidden /> giữ đến {formatClockTime(expiresAt)} · {formatSimCountdown(left)}
    </span>
  );
}

function HoldRow({ r }: { r: BuyerReservation }) {
  const cancel = useMutation({ mutationFn: () => api.cancelReservation(r.group_id) });
  return (
    <li className="rounded-xl border border-ink-line bg-white p-3 text-sm">
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="font-medium">{r.merchant_name}</p>
          <p className="text-xs text-ink-mute">{r.lines.map((l) => `${l.qty} × ${l.item_name}`).join(', ')}</p>
          <HoldCountdown expiresAt={r.hold_expires_at} />
        </div>
        <p className="font-mono text-lg font-bold tracking-widest">{r.pickup_code}</p>
      </div>
      {cancel.error && <ErrorBox error={cancel.error} />}
      <div className="mt-2 flex justify-end">
        <Button size="sm" variant="ghostDanger" loading={cancel.isPending} onClick={() => cancel.mutate()}>
          Hủy giữ
        </Button>
      </div>
    </li>
  );
}
