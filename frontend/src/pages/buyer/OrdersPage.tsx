import { useMutation, useQuery } from '@tanstack/react-query';
import { CheckCircle2 } from 'lucide-react';
import { api, qk } from '../../api/endpoints';
import { hasCode } from '../../api/errors';
import type { BuyerPreorder, BuyerReservation, PreorderStatus, ReservationStatus } from '../../api/types';
import { GoToMerchantButton } from '../../components/AppShell';
import { useToast } from '../../components/Toast';
import { Badge, Button, Card, Empty, ErrorBox, Money, PageTitle, SimTag, Spinner, Stat } from '../../components/ui';
import { useClock } from '../../hooks/clock';
import { formatDate } from '../../lib/format';
import { HoldCountdown } from './BuyerGoldenHour';

const PRE_STATUS: Record<PreorderStatus, { label: string; tone: 'info' | 'brand' | 'ok' | 'warn' | 'neutral' }> = {
  held: { label: 'sửa được', tone: 'info' },
  locked: { label: 'chờ lấy', tone: 'brand' },
  picked_up: { label: 'đã lấy', tone: 'ok' },
  no_show: { label: 'không đến', tone: 'warn' },
  cancelled: { label: 'đã hủy', tone: 'neutral' },
};
const RES_STATUS: Record<ReservationStatus, { label: string; tone: 'brand' | 'ok' | 'warn' | 'neutral' }> = {
  held: { label: 'đang giữ', tone: 'brand' },
  picked_up: { label: 'đã lấy', tone: 'ok' },
  expired: { label: 'hết hạn · đã hoàn tiền', tone: 'warn' },
  cancelled: { label: 'đã hủy · đã hoàn tiền', tone: 'neutral' },
};

/** UC-B06: orders, pickup codes, savings, "Tôi đã đến lấy (mô phỏng)". */
export function OrdersPage() {
  const orders = useQuery({ queryKey: qk.orders, queryFn: ({ signal }) => api.orders(signal) });
  const impact = useQuery({ queryKey: qk.impact, queryFn: ({ signal }) => api.impact(signal) });
  const reservations = orders.data?.reservations ?? [];
  const preorders = [...(orders.data?.preorders ?? [])].sort((a, b) => a.service_date.localeCompare(b.service_date));
  return (
    <div className="space-y-4">
      <PageTitle title="Đơn của tôi" description="Đưa mã cho quán khi đến lấy." />
      {impact.data && (
        <div className="grid grid-cols-2 gap-2">
          <Stat tone="ok" label={<>Đã tiết kiệm <SimTag /></>} value={<Money vnd={impact.data.saving_vnd} />} />
          <Stat tone="brand" label={<>Suất cứu được <SimTag /></>} value={impact.data.gh_portions_rescued} />
        </div>
      )}
      {impact.error && <ErrorBox error={impact.error} />}
      {orders.isPending && <Spinner />}
      {orders.error && <ErrorBox error={orders.error} onRetry={() => void orders.refetch()} />}
      {orders.data && (
        <>
          {reservations.length > 0 && (
            <Card title="Giờ vàng">
              <ul className="divide-y divide-ink-line">
                {reservations.map((r) => (
                  <ReservationRow key={r.group_id} r={r} />
                ))}
              </ul>
            </Card>
          )}
          <Card title="Bữa trưa">
            {preorders.length === 0 ? (
              <Empty>Chưa có suất. Đặt ở tab “Bữa trưa”.</Empty>
            ) : (
              <ul className="divide-y divide-ink-line">
                {preorders.map((p) => (
                  <PreorderRow key={p.preorder_id} p={p} />
                ))}
              </ul>
            )}
          </Card>
        </>
      )}
    </div>
  );
}

function SelfPickup({ orderId, isJudgeMerchant }: { orderId: string; isJudgeMerchant: boolean }) {
  const toast = useToast();
  const m = useMutation({
    mutationFn: () => api.selfPickup(orderId),
    onSuccess: () => toast.show({ tone: 'success', title: 'Quán đã xác nhận bạn lấy món' }),
  });
  if (isJudgeMerchant) {
    return (
      <div className="mt-2 space-y-2">
        <p className="text-xs text-ink-mute">Đơn ở quán Cô Ba (vai của bạn): sang vai Quán để nhập mã.</p>
        <GoToMerchantButton />
      </div>
    );
  }
  return (
    <div className="mt-2">
      {m.error && <ErrorBox error={m.error} />}
      {hasCode(m.error, 'MERCHANT_CONFIRM_REQUIRED') && <GoToMerchantButton />}
      <Button size="sm" variant="ok" loading={m.isPending} onClick={() => m.mutate()} icon={<CheckCircle2 className="h-4 w-4" aria-hidden />}>
        Tôi đã lấy (mô phỏng)
      </Button>
    </div>
  );
}

function PreorderRow({ p }: { p: BuyerPreorder }) {
  const { clock } = useClock();
  const st = PRE_STATUS[p.status];
  const pickupTime = clock.phase === 'P5' && p.status === 'locked';
  return (
    <li className="py-2.5 text-sm">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-xs font-semibold text-brand-700">{formatDate(p.service_date)} · 11:00–13:30</p>
          <p className="font-medium">
            {p.qty} × {p.item_name} <span className="font-normal text-ink-mute">· {p.merchant_name}</span>
          </p>
          <Badge tone={st.tone}>{st.label}</Badge>
        </div>
        <div className="shrink-0 text-right">
          <p className="font-mono text-lg font-bold tracking-widest" aria-label={`Mã lấy món ${p.pickup_code.split('').join(' ')}`}>
            {p.pickup_code}
          </p>
          <Money vnd={p.unit_price_vnd * p.qty} className="text-xs" />
        </div>
      </div>
      {pickupTime && <SelfPickup orderId={p.preorder_id} isJudgeMerchant={p.is_judge_merchant} />}
    </li>
  );
}

function ReservationRow({ r }: { r: BuyerReservation }) {
  const { clock } = useClock();
  const st = RES_STATUS[r.status];
  return (
    <li className="py-2.5 text-sm">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-medium">{r.merchant_name}</p>
          <p className="text-xs text-ink-mute">{r.lines.map((l) => `${l.qty} × ${l.item_name}`).join(', ')}</p>
          <Badge tone={st.tone}>{st.label}</Badge>
          {r.status === 'held' && (
            <div>
              <HoldCountdown expiresAt={r.hold_expires_at} />
            </div>
          )}
        </div>
        <div className="shrink-0 text-right">
          <p className="font-mono text-lg font-bold tracking-widest" aria-label={`Mã lấy món ${r.pickup_code.split('').join(' ')}`}>
            {r.pickup_code}
          </p>
          <Money vnd={r.total_vnd} className="text-xs font-semibold" /> <Money vnd={r.list_total_vnd} strike className="text-xs" />
        </div>
      </div>
      {r.status === 'held' && clock.phase === 'P7' && <SelfPickup orderId={r.group_id} isJudgeMerchant={r.is_judge_merchant} />}
    </li>
  );
}
