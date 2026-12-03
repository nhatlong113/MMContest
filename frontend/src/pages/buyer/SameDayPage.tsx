import { useMutation } from '@tanstack/react-query';
import { useState } from 'react';
import { api } from '../../api/endpoints';
import { isApiError } from '../../api/errors';
import type { SameDayResult, SameDaySearchResponse } from '../../api/types';
import { IntentView } from '../../components/IntentView';
import { useToast } from '../../components/Toast';
import { UtteranceInput } from '../../components/UtteranceInput';
import { Alert, Button, Card, Details, ErrorBox, LinkButton, Money } from '../../components/ui';

/** UC-B03: same-day pre-order for Thursday lunch (open P2–P3, locks immediately). Rendered only while open. */
export function SameDaySection() {
  const [res, setRes] = useState<SameDaySearchResponse | null>(null);
  const search = useMutation({ mutationFn: (text: string) => api.sameDaySearch({ text }), onSuccess: setRes });

  return (
    <Card tone="brand" title="Trưa nay ăn gì?" subtitle="Đặt đến 10:00 · thanh toán mô phỏng">
      <UtteranceInput
        label="Bạn muốn ăn gì?"
        placeholder="cơm khoảng 40k, gần trường"
        examples={['Trưa nay ăn cơm khoảng 40k, gần trường', 'bún không cay dưới 45k']}
        submitLabel="Tìm món"
        loading={search.isPending}
        onSubmit={(t) => search.mutate(t)}
      />
      {search.error && (
        <div className="mt-3">
          <ErrorBox error={search.error} />
        </div>
      )}
      {res && (
        <div className="mt-4 space-y-3">
          <IntentView env={res} />
          {res.no_match && (
            <Alert tone="warn" title="Không có món phù hợp">
              <ul className="list-disc pl-5">
                {res.no_match_reasons.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </Alert>
          )}
          <ul className="space-y-2">
            {res.results.map((r) => (
              <ResultRow key={r.item_id} r={r} />
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}

function ResultRow({ r }: { r: SameDayResult }) {
  const toast = useToast();
  const [done, setDone] = useState<string | null>(null);
  const order = useMutation({
    mutationFn: () => api.createPreorder({ item_id: r.item_id, expected_unit_price_vnd: r.preorder_price_vnd }),
    onSuccess: (p) => {
      setDone(p.pickup_code);
      toast.show({ tone: 'success', title: `Đã đặt ${r.item_name} · mã ${p.pickup_code}` });
    },
  });
  const current = isApiError(order.error) ? order.error.details?.current_unit_price_vnd : undefined;
  return (
    <li className="rounded-xl border border-ink-line bg-white p-3 text-sm">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-medium">{r.item_name}</p>
          <p className="text-xs text-ink-mute">
            {r.merchant_name} · {r.walk_distance_m} m · còn {r.remaining_capacity}
          </p>
        </div>
        <span className="shrink-0 text-right">
          <Money vnd={r.preorder_price_vnd} className="font-semibold" />
          {r.list_price_vnd > r.preorder_price_vnd && <Money vnd={r.list_price_vnd} strike className="block text-xs" />}
        </span>
      </div>
      {r.reasons.length > 0 && (
        <Details summary="Vì sao hợp?" className="mt-2">
          <ul className="list-disc pl-5 text-xs text-ink-mute">
            {r.reasons.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
        </Details>
      )}
      {order.error && (
        <div className="mt-2">
          <ErrorBox error={order.error} />
          {typeof current === 'number' && (
            <p className="mt-1 text-xs">
              Giá mới: <Money vnd={current} />. Hãy tìm lại.
            </p>
          )}
        </div>
      )}
      <div className="mt-2 flex justify-end">
        {done ? (
          <LinkButton to="/app/nguoi-mua/don-cua-toi">Mã {done} · Xem đơn</LinkButton>
        ) : (
          <Button size="sm" loading={order.isPending} onClick={() => order.mutate()}>
            Đặt món này
          </Button>
        )}
      </div>
    </li>
  );
}
