import { useMutation, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { isNotAvailable } from '../../api/client';
import { api, qk } from '../../api/endpoints';
import type { GhOffer, GhRecItem, GhRecommendation } from '../../api/types';
import { StockCount } from '../../components/StockCount';
import { useToast } from '../../components/Toast';
import { PickupWidget } from '../../components/PickupWidget';
import {
  Badge,
  Button,
  Card,
  Checkbox,
  Details,
  Empty,
  ErrorBox,
  IntInput,
  Money,
  PageTitle,
  PhaseHint,
  SimTag,
  Spinner,
  cx,
  inputCls,
} from '../../components/ui';
import { useClock } from '../../hooks/clock';
import { opensAt, phaseIn } from '../../lib/clock';
import { formatClockTime, formatMoney } from '../../lib/format';

/** UC-M07 + UC-M08: afternoon count, golden-hour recommendations and publishing (P6), pickup + offers (P7), offers (P8). */
export function GoldenHourPage() {
  const { clock } = useClock();
  const p6 = clock.phase === 'P6';
  return (
    <div className="space-y-4">
      <PageTitle title="Giờ vàng" description="Bán suất mẻ chiều còn dư, giảm giá từ 18:00." />
      {!phaseIn(clock.phase, ['P6', 'P7', 'P8']) && <PhaseHint>{opensAt('P6')}</PhaseHint>}
      {p6 && <CountSection />}
      {p6 && <RecommendationsSection />}
      {clock.phase === 'P7' && <PickupWidget title="Lấy món · giờ vàng" tone="brand" />}
      {phaseIn(clock.phase, ['P7', 'P8']) && <OffersSection />}
    </div>
  );
}

function CountSection() {
  const q = useQuery({ queryKey: qk.stockExpected, queryFn: ({ signal }) => api.stockExpected(signal) });
  const data = q.data && !isNotAvailable(q.data) ? q.data : null;
  const reported = data?.items.some((i) => i.reported_on_hand !== null) ?? false;
  return (
    <Details
      summary={
        <span className="flex items-center gap-2">
          <span>Bước 1 · Đếm suất mẻ chiều</span>
          {reported ? <Badge tone="ok">đã báo</Badge> : <Badge>tùy chọn</Badge>}
        </span>
      }
    >
      {q.isPending && <Spinner />}
      {q.error && <ErrorBox error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && isNotAvailable(q.data) && <PhaseHint>Chưa có số dự kiến.</PhaseHint>}
      {data && (
        <>
          <p className="mb-3 text-xs text-ink-mute">Báo số đang có tại quán; AI tính lại đề xuất.</p>
          <StockCount key={data.items.map((i) => `${i.item_id}:${i.expected_on_hand}:${i.reported_on_hand ?? ''}`).join('|')} context="afternoon_16h" data={data} />
        </>
      )}
    </Details>
  );
}

function RecommendationsSection() {
  const q = useQuery({ queryKey: qk.ghRecs, queryFn: ({ signal }) => api.ghRecommendations(signal) });
  return (
    <section aria-labelledby="gh-recs" className="space-y-3">
      <h2 id="gh-recs" className="text-base font-semibold">
        Bước 2 · Đăng giờ vàng
      </h2>
      {q.isPending && <Spinner />}
      {q.error && <ErrorBox error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && isNotAvailable(q.data) && <PhaseHint>Đang tính đề xuất…</PhaseHint>}
      {q.data && !isNotAvailable(q.data) && q.data.items.map((it) => <RecCard key={`${it.item_id}:${it.recommendation?.rec_id ?? ''}:${it.active_offer?.offer_id ?? ''}`} item={it} />)}
    </section>
  );
}

function RecCard({ item }: { item: GhRecItem }) {
  if (!item.eligible) {
    return (
      <div className="flex items-center justify-between gap-2 rounded-2xl border border-ink-line bg-ink-surface px-4 py-3 text-sm">
        <span className="min-w-0">
          <span className="block font-medium">{item.name}</span>
          <span className="text-xs text-ink-mute">{item.ineligible_reason ?? 'Không đủ điều kiện giờ vàng.'}</span>
        </span>
        <Badge>không mở</Badge>
      </div>
    );
  }
  if (item.active_offer) return <ActiveOfferCard item={item} offer={item.active_offer} />;
  if (!item.recommendation) {
    return (
      <Card as="article" title={item.name}>
        <p className="text-sm text-ink-mute">Chưa có đề xuất.</p>
      </Card>
    );
  }
  return <RecEditor item={item} rec={item.recommendation} />;
}

function optionLabel(k: number, price: number | null): string {
  return k === 0 || price === null ? 'Không mở' : `${k} suất × ${formatMoney(price)}`;
}

function RecEditor({ item, rec }: { item: GhRecItem; rec: GhRecommendation }) {
  const toast = useToast();
  const [k, setK] = useState<number | null>(rec.recommended.k);
  const [price, setPrice] = useState<number>(rec.recommended.price_vnd ?? item.price_levels[0]?.price_vnd ?? 0);
  const [safety, setSafety] = useState(false);
  const publish = useMutation({
    mutationFn: () => api.publishOffer({ rec_id: rec.rec_id, qty_total: k ?? 0, price_vnd: price, safety_attested: safety }),
    onSuccess: () => toast.show({ tone: 'success', title: `Đã đăng “${item.name}”: ${k} suất × ${formatMoney(price)}` }),
  });
  const decline = useMutation({
    mutationFn: () => api.declineRecommendation(rec.rec_id),
    onSuccess: () => toast.show({ tone: 'info', title: `Không mở giờ vàng “${item.name}”` }),
  });
  const R = rec.free_stock;
  const kBad = k === null || k < 1 || k > R;
  const rec0 = rec.recommended;
  const busy = publish.isPending || decline.isPending;
  const custom = k !== rec0.k || price !== rec0.price_vnd;

  return (
    <Card
      as="article"
      title={item.name}
      subtitle={`còn ${R} suất mẻ chiều${item.window_end ? ` · bán 18:00–${formatClockTime(item.window_end)}` : ''}`}
      actions={rec.decision === 'declined' ? <Badge>đã chọn không mở</Badge> : <Badge tone="warn">chờ bạn</Badge>}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2 rounded-xl bg-brand-50 px-3 py-2">
        <span className="text-xs font-medium text-brand-700">{custom ? 'Bạn chọn' : 'AI đề xuất'}</span>
        {k && !kBad ? (
          <span className="text-right">
            <strong className="text-lg tabular-nums">
              {k} × {formatMoney(price)}
            </strong>{' '}
            <Money vnd={item.list_price_vnd} strike className="text-xs" />
          </span>
        ) : (
          <strong className="text-lg">{rec0.k === 0 ? 'Không mở' : '—'}</strong>
        )}
      </div>

      <Details summary="Sửa số suất / giá · vì sao?" className="mt-3">
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1">
            <label htmlFor={`k-${item.item_id}`} className="block text-sm font-medium">
              Số suất (1–{R})
            </label>
            <IntInput id={`k-${item.item_id}`} value={k} min={1} max={R} invalid={kBad && R > 0} onChange={setK} disabled={R === 0} />
          </div>
          <div className="space-y-1">
            <label htmlFor={`price-${item.item_id}`} className="block text-sm font-medium">
              Giá
            </label>
            <select id={`price-${item.item_id}`} className={inputCls} value={price} onChange={(e) => setPrice(Number(e.target.value))}>
              {item.price_levels.map((l) => (
                <option key={l.price_level} value={l.price_vnd}>
                  {formatMoney(l.price_vnd)} ({l.price_level.slice(1)}%)
                </option>
              ))}
            </select>
          </div>
        </div>
        <p className="mt-2 text-xs text-ink-mute">
          Giá niêm yết <Money vnd={item.list_price_vnd} /> · giá sàn <Money vnd={item.floor_price_vnd} />
        </p>
        <p className="mb-1 mt-3 text-xs text-ink-mute">
          So sánh phương án <SimTag />
        </p>
        <table className="w-full text-left text-xs">
          <thead className="text-ink-mute">
            <tr>
              <th scope="col" className="py-1 pr-2 font-medium">Phương án</th>
              <th scope="col" className="py-1 pr-2 text-right font-medium">Doanh thu</th>
              <th scope="col" className="py-1 pr-2 text-right font-medium">Bỏ</th>
              <th scope="col" className="py-1 text-right font-medium" title="Khách lẽ ra mua giá gốc chuyển sang giờ vàng (giả định θ)">
                Ăn mòn
              </th>
            </tr>
          </thead>
          <tbody>
            {rec.options.map((o) => {
              const isRec = o.k === rec0.k && o.price_vnd === rec0.price_vnd;
              const selectable = o.k > 0 && o.price_vnd !== null;
              return (
                <tr key={`${o.k}-${o.price_level ?? 'none'}`} className={cx('border-t border-ink-line', isRec && 'bg-brand-50')}>
                  <td className="py-1.5 pr-2">
                    {selectable ? (
                      <button
                        type="button"
                        className="rounded text-left text-brand-700 underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-600"
                        onClick={() => {
                          setK(o.k);
                          if (o.price_vnd !== null) setPrice(o.price_vnd);
                        }}
                      >
                        {optionLabel(o.k, o.price_vnd)}
                      </button>
                    ) : (
                      optionLabel(o.k, o.price_vnd)
                    )}
                    {isRec && <span className="ml-1 font-semibold text-brand-700">· AI</span>}
                  </td>
                  <td className="py-1.5 pr-2 text-right tabular-nums">{formatMoney(o.exp_revenue_vnd)}</td>
                  <td className="py-1.5 pr-2 text-right tabular-nums">{o.exp_waste}</td>
                  <td className="py-1.5 text-right tabular-nums">{o.exp_cannibalized}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <p className="mt-1 text-[11px] text-ink-mute">Ăn mòn = khách lẽ ra mua giá gốc chuyển sang giờ vàng (giả định θ).</p>
        {rec.explanations.length > 0 && (
          <ul className="mt-3 list-disc space-y-0.5 pl-5 text-sm text-ink-mute">
            {rec.explanations.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
        )}
      </Details>

      <div className="mt-3">
        <Checkbox id={`safety-${item.item_id}`} checked={safety} onChange={setSafety} label="Món còn an toàn thực phẩm đến hết giờ vàng." />
      </div>
      {publish.error && (
        <div className="mt-2">
          <ErrorBox error={publish.error} />
        </div>
      )}
      {decline.error && (
        <div className="mt-2">
          <ErrorBox error={decline.error} />
        </div>
      )}
      <div className="mt-3 flex flex-col-reverse gap-2 sm:flex-row sm:items-center sm:justify-end">
        <Button variant="ghost" loading={decline.isPending} disabled={busy || rec.decision === 'declined'} onClick={() => decline.mutate()}>
          Không mở món này
        </Button>
        <Button loading={publish.isPending} disabled={busy || kBad || !safety || R === 0} onClick={() => publish.mutate()}>
          Đăng giờ vàng
        </Button>
      </div>
      {R === 0 && <p className="mt-2 text-xs text-ink-mute">Hết suất mẻ chiều để mở giờ vàng.</p>}
    </Card>
  );
}

function ActiveOfferCard({ item, offer }: { item: GhRecItem; offer: GhOffer }) {
  const { clock } = useClock();
  const toast = useToast();
  const cancel = useMutation({
    mutationFn: () => api.cancelOffer(offer.offer_id),
    onSuccess: () => toast.show({ tone: 'info', title: `Đã hủy ưu đãi “${item.name}”` }),
  });
  return (
    <Card as="article" title={item.name} actions={<Badge tone="ok">đã đăng</Badge>}>
      <OfferLine offer={offer} />
      {cancel.error && <div className="mt-2"><ErrorBox error={cancel.error} /></div>}
      {clock.phase === 'P6' && (
        <div className="mt-3 flex justify-end">
          <Button size="sm" variant="danger" loading={cancel.isPending} onClick={() => cancel.mutate()}>
            Hủy ưu đãi
          </Button>
        </div>
      )}
    </Card>
  );
}

const OFFER_STATUS: Record<GhOffer['status'], { label: string; tone: 'ok' | 'warn' | 'neutral' | 'danger' }> = {
  published: { label: 'đang mở', tone: 'ok' },
  sold_out: { label: 'hết suất', tone: 'warn' },
  cancelled: { label: 'đã hủy', tone: 'danger' },
  closed: { label: 'đã đóng', tone: 'neutral' },
};

function OfferLine({ offer }: { offer: GhOffer }) {
  const st = OFFER_STATUS[offer.status];
  return (
    <div className="text-sm">
      <p>
        <strong>{offer.qty_total} suất</strong> × <Money vnd={offer.price_vnd} className="font-semibold" />{' '}
        <Money vnd={offer.list_price_vnd} strike /> · {formatClockTime(offer.window_start)}–{formatClockTime(offer.window_end)}{' '}
        <Badge tone={st.tone}>{st.label}</Badge>
      </p>
      <div className="mt-1 flex flex-wrap gap-1">
        <Badge>còn {offer.qty_remaining}</Badge>
        <Badge tone="info">giữ {offer.held_qty}</Badge>
        <Badge tone="ok">lấy {offer.picked_up_qty}</Badge>
      </div>
    </div>
  );
}

function OffersSection() {
  const q = useQuery({ queryKey: qk.ghOffers, queryFn: ({ signal }) => api.ghOffers(signal) });
  return (
    <Card title="Ưu đãi của quán">
      {q.isPending && <Spinner />}
      {q.error && <ErrorBox error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && isNotAvailable(q.data) && <PhaseHint>Chưa có ưu đãi.</PhaseHint>}
      {q.data &&
        !isNotAvailable(q.data) &&
        (q.data.offers.length === 0 ? (
          <Empty>Hôm nay quán chưa đăng giờ vàng.</Empty>
        ) : (
          <ul className="divide-y divide-ink-line">
            {q.data.offers.map((o) => (
              <li key={o.offer_id} className="py-2">
                <p className="font-medium">{o.name}</p>
                <OfferLine offer={o} />
              </li>
            ))}
          </ul>
        ))}
    </Card>
  );
}
