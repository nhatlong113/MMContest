import { useMutation, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { isNotAvailable } from '../../api/client';
import { api, qk } from '../../api/endpoints';
import type { GhOffer, GhRecItem, GhRecommendation } from '../../api/types';
import { StockCount } from '../../components/StockCount';
import { useToast } from '../../components/Toast';
import {
  Alert,
  Badge,
  Button,
  Card,
  Checkbox,
  ErrorBox,
  Explanations,
  IntInput,
  Money,
  PageTitle,
  PhaseNotice,
  SimTag,
  Spinner,
  cx,
  inputCls,
} from '../../components/ui';
import { useClock } from '../../hooks/clock';
import { phaseIn } from '../../lib/clock';
import { formatClockTime, formatMoney } from '../../lib/format';

/** UC-M07 + UC-M08: afternoon count, golden-hour recommendations, publish / decline / cancel, offers. */
export function GoldenHourPage() {
  const { clock } = useClock();
  const p6 = clock.phase === 'P6';
  return (
    <div className="space-y-4">
      <PageTitle
        title="Giờ vàng"
        description="A · Giờ vàng chỉ bán suất mẻ chiều (nấu 16:00) còn dư theo dự báo, từ 18:00, giá 80/70/60% giá niêm yết và không thấp hơn giá sàn."
      />
      {!phaseIn(clock.phase, ['P6', 'P7', 'P8']) && <PhaseNotice>Mở lúc P6 · 16:00 (Thứ Năm): quán báo số suất mẻ chiều, AI đề xuất giờ vàng.</PhaseNotice>}
      {p6 && <CountSection />}
      {p6 && <RecommendationsSection />}
      {phaseIn(clock.phase, ['P6', 'P7', 'P8']) && <OffersSection />}
    </div>
  );
}

function CountSection() {
  const q = useQuery({ queryKey: qk.stockExpected, queryFn: ({ signal }) => api.stockExpected(signal) });
  return (
    <Card title="Số suất mẻ chiều đang có" subtitle="Mẻ trưa đã hết thời hạn giữ lúc 16:00. Báo số đang có tại quán (gồm cả suất đã đăng giờ vàng chưa lấy).">
      {q.isPending && <Spinner />}
      {q.error && <ErrorBox error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && isNotAvailable(q.data) && <PhaseNotice>Số dự kiến chưa có.</PhaseNotice>}
      {q.data && !isNotAvailable(q.data) && (
        <StockCount key={q.data.items.map((i) => `${i.item_id}:${i.expected_on_hand}:${i.reported_on_hand ?? ''}`).join('|')} context="afternoon_16h" data={q.data} />
      )}
    </Card>
  );
}

function RecommendationsSection() {
  const q = useQuery({ queryKey: qk.ghRecs, queryFn: ({ signal }) => api.ghRecommendations(signal) });
  return (
    <section aria-labelledby="gh-recs" className="space-y-3">
      <h2 id="gh-recs" className="text-base font-semibold">
        Đề xuất giờ vàng của AI
      </h2>
      {q.isPending && <Spinner />}
      {q.error && <ErrorBox error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && isNotAvailable(q.data) && <PhaseNotice>Đề xuất đang được tính…</PhaseNotice>}
      {q.data && !isNotAvailable(q.data) && q.data.items.map((it) => <RecCard key={`${it.item_id}:${it.recommendation?.rec_id ?? ''}:${it.active_offer?.offer_id ?? ''}`} item={it} />)}
    </section>
  );
}

function RecCard({ item }: { item: GhRecItem }) {
  if (!item.eligible) {
    return (
      <Card as="article" tone="muted" title={item.name} actions={<Badge>không đủ điều kiện</Badge>}>
        <p className="text-sm text-ink-mute">{item.ineligible_reason ?? 'Món không đủ điều kiện giờ vàng.'}</p>
      </Card>
    );
  }
  if (item.active_offer) return <ActiveOfferCard item={item} offer={item.active_offer} />;
  if (!item.recommendation) {
    return (
      <Card as="article" title={item.name}>
        <p className="text-sm text-ink-mute">Chưa có đề xuất cho món này.</p>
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
    onSuccess: () => toast.show({ tone: 'success', title: `Đã đăng giờ vàng “${item.name}”: ${k} suất × ${formatMoney(price)} (mở 18:00)` }),
  });
  const decline = useMutation({
    mutationFn: () => api.declineRecommendation(rec.rec_id),
    onSuccess: () => toast.show({ tone: 'info', title: `Không mở giờ vàng cho “${item.name}”` }),
  });
  const R = rec.free_stock;
  const kBad = k === null || k < 1 || k > R;
  const rec0 = rec.recommended;
  const busy = publish.isPending || decline.isPending;

  return (
    <Card
      as="article"
      title={item.name}
      subtitle={
        <>
          Tồn tự do mẻ chiều: <strong className="text-ink">{R} suất</strong> · giá niêm yết <Money vnd={item.list_price_vnd} /> · giá sàn <Money vnd={item.floor_price_vnd} />
          {item.window_end ? ` · khung 18:00–${formatClockTime(item.window_end)}` : ''}
        </>
      }
      actions={
        rec.decision === 'declined' ? <Badge>đã chọn không mở</Badge> : <Badge tone="warn">chờ quyết định</Badge>
      }
    >
      <p className="text-sm">
        AI đề xuất: <strong>{optionLabel(rec0.k, rec0.price_vnd)}</strong>
        {rec0.price_level ? <span className="text-ink-mute"> (mức {rec0.price_level.slice(1)}%)</span> : null}
      </p>

      <div className="mt-3">
        <p className="mb-1 text-xs text-ink-mute">
          Các phương án (giá trị kỳ vọng trên 200 kịch bản) <SimTag />
        </p>
        <table className="w-full text-left text-xs">
          <thead className="text-ink-mute">
            <tr>
              <th scope="col" className="py-1 pr-2 font-medium">Phương án</th>
              <th scope="col" className="py-1 pr-2 text-right font-medium">Doanh thu</th>
              <th scope="col" className="py-1 pr-2 text-right font-medium">Suất bỏ</th>
              <th scope="col" className="py-1 text-right font-medium">Ăn mòn</th>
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
                    {isRec && <span className="ml-1 font-semibold text-brand-700">· đề xuất</span>}
                  </td>
                  <td className="py-1.5 pr-2 text-right tabular-nums">{formatMoney(o.exp_revenue_vnd)}</td>
                  <td className="py-1.5 pr-2 text-right tabular-nums">{o.exp_waste}</td>
                  <td className="py-1.5 text-right tabular-nums">{o.exp_cannibalized}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <p className="mt-1 text-[11px] text-ink-mute">“Ăn mòn” = số khách lẽ ra mua giá gốc chuyển sang mua giờ vàng (giả định θ).</p>
      </div>
      <Explanations items={rec.explanations} />

      <div className="mt-3 grid grid-cols-2 gap-3">
        <div className="space-y-1">
          <label htmlFor={`k-${item.item_id}`} className="block text-sm font-medium">
            Số suất (1–{R})
          </label>
          <IntInput id={`k-${item.item_id}`} value={k} min={1} max={R} invalid={kBad && R > 0} onChange={setK} disabled={R === 0} />
        </div>
        <div className="space-y-1">
          <label htmlFor={`price-${item.item_id}`} className="block text-sm font-medium">
            Giá giờ vàng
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
      <div className="mt-3">
        <Checkbox
          id={`safety-${item.item_id}`}
          checked={safety}
          onChange={setSafety}
          label="Tôi xác nhận món còn đảm bảo an toàn thực phẩm đến hết khung giờ vàng."
        />
      </div>
      {publish.error && <div className="mt-2"><ErrorBox error={publish.error} /></div>}
      {decline.error && <div className="mt-2"><ErrorBox error={decline.error} /></div>}
      <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:justify-end">
        <Button variant="secondary" loading={decline.isPending} disabled={busy || rec.decision === 'declined'} onClick={() => decline.mutate()}>
          Không mở giờ vàng món này
        </Button>
        <Button loading={publish.isPending} disabled={busy || kBad || !safety || R === 0} onClick={() => publish.mutate()}>
          Đăng {k && !kBad ? `${k} suất × ${formatMoney(price)}` : 'giờ vàng'}
        </Button>
      </div>
      {R === 0 && <p className="mt-2 text-xs text-ink-mute">Không còn suất tự do mẻ chiều để mở giờ vàng.</p>}
    </Card>
  );
}

function ActiveOfferCard({ item, offer }: { item: GhRecItem; offer: GhOffer }) {
  const { clock } = useClock();
  const toast = useToast();
  const cancel = useMutation({
    mutationFn: () => api.cancelOffer(offer.offer_id),
    onSuccess: () => toast.show({ tone: 'info', title: `Đã hủy ưu đãi “${item.name}” — AI tính lại đề xuất mới` }),
  });
  return (
    <Card as="article" title={item.name} actions={<Badge tone="ok">đã đăng</Badge>}>
      <OfferLine offer={offer} />
      {cancel.error && <div className="mt-2"><ErrorBox error={cancel.error} /></div>}
      {clock.phase === 'P6' && (
        <div className="mt-3 flex justify-end">
          <Button size="sm" variant="danger" loading={cancel.isPending} onClick={() => cancel.mutate()}>
            Hủy ưu đãi (chỉ trước 18:00)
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
      <p className="text-xs text-ink-mute">
        Còn {offer.qty_remaining} · đang giữ {offer.held_qty} · đã lấy {offer.picked_up_qty}
      </p>
    </div>
  );
}

function OffersSection() {
  const q = useQuery({ queryKey: qk.ghOffers, queryFn: ({ signal }) => api.ghOffers(signal) });
  return (
    <Card title="Ưu đãi giờ vàng của quán" subtitle="Cập nhật theo từng bước giờ của đồng hồ mô phỏng (18:00, 19:00, 20:00).">
      {q.isPending && <Spinner />}
      {q.error && <ErrorBox error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && isNotAvailable(q.data) && <PhaseNotice>Chưa có ưu đãi.</PhaseNotice>}
      {q.data && !isNotAvailable(q.data) &&
        (q.data.offers.length === 0 ? (
          <Alert tone="info">Quán chưa đăng ưu đãi giờ vàng nào hôm nay.</Alert>
        ) : (
          <ul className="space-y-2">
            {q.data.offers.map((o) => (
              <li key={o.offer_id} className="rounded-xl border border-ink-line p-3">
                <p className="mb-1 font-medium">{o.name}</p>
                <OfferLine offer={o} />
              </li>
            ))}
          </ul>
        ))}
    </Card>
  );
}
