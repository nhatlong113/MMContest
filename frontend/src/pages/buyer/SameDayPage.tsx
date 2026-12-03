import { useMutation } from '@tanstack/react-query';
import { useState } from 'react';
import { api } from '../../api/endpoints';
import { isApiError } from '../../api/errors';
import type { SameDayResult, SameDaySearchResponse } from '../../api/types';
import { IntentView } from '../../components/IntentView';
import { useToast } from '../../components/Toast';
import { UtteranceInput } from '../../components/UtteranceInput';
import { Alert, Button, Card, ErrorBox, LinkButton, Money, PageTitle, PhaseNotice } from '../../components/ui';
import { useClock } from '../../hooks/clock';
import { phaseIn } from '../../lib/clock';
import { formatDate } from '../../lib/format';

/** UC-B03: same-day pre-order for Thursday lunch (P2–P3, locks immediately). */
export function SameDayPage() {
  const { clock } = useClock();
  const open = phaseIn(clock.phase, ['P2', 'P3']);
  const [res, setRes] = useState<SameDaySearchResponse | null>(null);
  const search = useMutation({ mutationFn: (text: string) => api.sameDaySearch({ text }), onSuccess: setRes });

  return (
    <div className="space-y-4">
      <PageTitle title="Đặt trước trong ngày" description="Đặt bữa trưa Thứ Năm 10/12 từ 20:00 hôm trước đến 10:00. Suất đặt trong ngày khóa ngay khi đặt." />
      {!open && (
        <PhaseNotice>
          {phaseIn(clock.phase, ['P0', 'P1']) ? 'Mở lúc P2 · 20:00 (sau khi chốt gom đơn, khi đã biết nguyên liệu cho ngày mai).' : 'Đã đóng lúc 10:00 (P4).'}
        </PhaseNotice>
      )}
      <Card>
        <UtteranceInput
          label="Trưa nay bạn muốn ăn gì?"
          placeholder="Ví dụ: Trưa nay ăn cơm khoảng 40k, gần trường"
          examples={['Trưa nay ăn cơm khoảng 40k, gần trường', 'bún không cay dưới 45k']}
          submitLabel="Tìm món"
          loading={search.isPending}
          disabled={!open}
          disabledReason="Chỉ đặt trong ngày được ở P2–P3."
          onSubmit={(t) => search.mutate(t)}
        />
      </Card>
      {search.error && <ErrorBox error={search.error} />}
      {res && (
        <Card title={`Gợi ý cho ${formatDate(res.service_date)}`}>
          <IntentView env={res} />
          {res.no_match && (
            <Alert tone="warn" className="mt-2" title="Không có món phù hợp">
              <ul className="list-disc pl-5">
                {res.no_match_reasons.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </Alert>
          )}
          <ul className="mt-3 space-y-2">
            {res.results.map((r) => (
              <ResultRow key={r.item_id} r={r} disabled={!open} />
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}

function ResultRow({ r, disabled }: { r: SameDayResult; disabled: boolean }) {
  const toast = useToast();
  const [done, setDone] = useState<string | null>(null);
  const order = useMutation({
    mutationFn: () => api.createPreorder({ item_id: r.item_id, expected_unit_price_vnd: r.preorder_price_vnd }),
    onSuccess: (p) => {
      setDone(p.pickup_code);
      toast.show({ tone: 'success', title: `Đã đặt ${r.item_name} — mã lấy món ${p.pickup_code}` });
    },
  });
  const current = isApiError(order.error) ? order.error.details?.current_unit_price_vnd : undefined;
  return (
    <li className="rounded-xl border border-ink-line p-3 text-sm">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-medium">{r.item_name}</p>
          <p className="text-xs text-ink-mute">
            {r.merchant_name} · {r.walk_distance_m} m · còn {r.remaining_capacity} suất
          </p>
        </div>
        <span className="shrink-0 text-right">
          <Money vnd={r.preorder_price_vnd} className="font-semibold" />
          {r.list_price_vnd > r.preorder_price_vnd && <Money vnd={r.list_price_vnd} strike className="block text-xs" />}
        </span>
      </div>
      {r.reasons.length > 0 && (
        <ul className="mt-1 list-disc pl-5 text-xs text-ink-mute">
          {r.reasons.map((x) => (
            <li key={x}>{x}</li>
          ))}
        </ul>
      )}
      {order.error && (
        <div className="mt-2">
          <ErrorBox error={order.error} />
          {typeof current === 'number' && <p className="mt-1 text-xs">Giá hiện tại: <Money vnd={current} />. Hãy tìm lại để xác nhận giá mới.</p>}
        </div>
      )}
      <div className="mt-2 flex justify-end">
        {done ? (
          <LinkButton to="/app/nguoi-mua/don-cua-toi">Đã đặt · mã {done} → Đơn của tôi</LinkButton>
        ) : (
          <Button size="sm" loading={order.isPending} disabled={disabled} onClick={() => order.mutate()}>
            Đặt suất này (thanh toán mô phỏng)
          </Button>
        )}
      </div>
    </li>
  );
}
