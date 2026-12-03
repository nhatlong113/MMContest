import type { ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, Leaf } from 'lucide-react';
import { isNotAvailable } from '../../api/client';
import { api, qk } from '../../api/endpoints';
import type { DaySummaryData } from '../../api/types';
import { StockCount } from '../../components/StockCount';
import { Alert, Card, Details, ErrorBox, Explanations, Money, PageTitle, PhaseHint, SimTag, Spinner, Stat, cx } from '../../components/ui';
import { useClock } from '../../hooks/clock';
import { formatMoney, formatPercent } from '../../lib/format';
import { northStarVerdict } from '../../lib/northStar';

/** UC-M09: end-of-day reconciliation, North Star card with both guard metrics, baseline comparison. */
export function DaySummaryPage() {
  const { clock } = useClock();
  const p8 = clock.phase === 'P8';
  const summary = useQuery({ queryKey: qk.daySummary, queryFn: ({ signal }) => api.daySummary(signal), enabled: p8 });
  const expected = useQuery({ queryKey: qk.stockExpected, queryFn: ({ signal }) => api.stockExpected(signal), enabled: p8 });

  return (
    <div className="space-y-4">
      <PageTitle title="Tổng kết ngày" description="So với cách làm thông thường, cùng nhu cầu mô phỏng." />
      {!p8 && <PhaseHint>Có lúc 21:00 Thứ Năm (đóng ngày)</PhaseHint>}
      {p8 && (
        <>
          {expected.data && !isNotAvailable(expected.data) && !expected.data.reconciled && (
            <Card tone="brand" title="Đối soát cuối ngày" subtitle="Suất còn dư sẽ bị bỏ. Báo số thực tế hoặc chọn “Đúng như sổ”.">
              <StockCount key={expected.data.items.map((i) => `${i.item_id}:${i.expected_on_hand}`).join('|')} context="end_of_day" data={expected.data} />
            </Card>
          )}
          {expected.error && <ErrorBox error={expected.error} onRetry={() => void expected.refetch()} />}
          {summary.isPending && <Spinner />}
          {summary.error && <ErrorBox error={summary.error} onRetry={() => void summary.refetch()} />}
          {summary.data && isNotAvailable(summary.data) && <PhaseHint>Đang tính tổng kết…</PhaseHint>}
          {summary.data && !isNotAvailable(summary.data) && <SummaryView s={summary.data} />}
        </>
      )}
    </div>
  );
}

function SummaryView({ s }: { s: DaySummaryData }) {
  const ns = s.north_star;
  const verdict = northStarVerdict(ns);
  const t = s.totals;
  const rows: { label: string; sys: ReactNode; base: ReactNode; better: boolean | null }[] = [
    { label: 'Suất bị bỏ', sys: ns.discarded, base: ns.baseline_discarded, better: ns.discarded <= ns.baseline_discarded },
    { label: 'Khách vãng lai bị lỡ', sys: ns.walk_in_lost, base: ns.baseline_walk_in_lost, better: ns.walk_in_lost <= ns.baseline_walk_in_lost },
    {
      label: 'Lãi gộp',
      sys: <Money vnd={ns.gross_profit_vnd} />,
      base: <Money vnd={ns.baseline_gross_profit_vnd} />,
      better: ns.gross_profit_vnd >= ns.baseline_gross_profit_vnd,
    },
    {
      label: 'Chi phí nguyên liệu',
      sys: <Money vnd={t.ingredient_cost_vnd} />,
      base: <Money vnd={t.baseline_ingredient_cost_vnd} />,
      better: t.ingredient_cost_vnd <= t.baseline_ingredient_cost_vnd,
    },
  ];

  const lostOk = ns.walk_in_lost <= ns.baseline_walk_in_lost;
  const profitOk = ns.gross_profit_vnd >= ns.baseline_gross_profit_vnd;

  return (
    <div className="space-y-4">
      {s.close_status === 'provisional' && <Alert tone="warn">Bản tạm theo sổ — chưa đối soát.</Alert>}

      <section aria-labelledby="ns-title" className="rounded-2xl border border-brand-200 bg-white p-4 shadow-sm">
        <div className="flex items-start justify-between gap-2">
          <h2 id="ns-title" className="text-sm font-semibold text-ink">
            Suất ăn không bị bỏ đi
          </h2>
          <SimTag />
        </div>
        <p className="mt-1 flex items-baseline gap-2">
          <span className="text-5xl font-bold tabular-nums text-brand-700">{ns.portions_saved}</span>
          <span className="text-sm text-ink-mute">suất</span>
        </p>
        <p className="text-xs text-ink-mute">
          cách cũ bỏ {ns.baseline_discarded} · hệ thống bỏ {ns.discarded}
        </p>
        <p
          role={verdict.kind === 'reduced' ? 'status' : 'alert'}
          className={cx(
            'mt-3 inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-medium',
            verdict.kind === 'reduced' ? 'bg-ok-50 text-ok-700' : 'bg-warn-50 text-warn-700',
          )}
        >
          {verdict.kind === 'reduced' ? <Leaf className="h-4 w-4" aria-hidden /> : <AlertTriangle className="h-4 w-4" aria-hidden />}
          {verdict.label}
        </p>
        <div className="mt-3 grid grid-cols-2 gap-2">
          <GuardStat ok={lostOk} label="Khách bị lỡ" value={String(ns.walk_in_lost)} base={String(ns.baseline_walk_in_lost)} />
          <GuardStat ok={profitOk} label="Lãi gộp" value={formatMoney(ns.gross_profit_vnd)} base={formatMoney(ns.baseline_gross_profit_vnd)} />
        </div>
      </section>

      <Card title={<>So với cách cũ <SimTag /></>}>
        <table className="w-full text-left text-sm">
          <thead className="text-xs text-ink-mute">
            <tr>
              <th scope="col" className="py-1 font-medium">Chỉ số</th>
              <th scope="col" className="py-1 text-right font-medium">Hệ thống</th>
              <th scope="col" className="py-1 text-right font-medium">Cách cũ</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.label} className="border-t border-ink-line">
                <th scope="row" className="py-1.5 font-normal">{r.label}</th>
                <td className={cx('py-1.5 text-right font-semibold tabular-nums', r.better ? 'text-ok-700' : 'text-warn-700')}>
                  <span className="inline-flex items-center gap-1">
                    {r.better ? <CheckCircle2 className="h-3.5 w-3.5" aria-label="không kém hơn" /> : <AlertTriangle className="h-3.5 w-3.5" aria-label="kém hơn" />}
                    {r.sys}
                  </span>
                </td>
                <td className="py-1.5 text-right tabular-nums text-ink-mute">{r.base}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <Details summary="Chỉ số khác của quán">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <Stat label="Tiết kiệm gom đơn" value={<Money vnd={s.groupbuy_saving_vnd} />} tone="ok" />
          <Stat label="Tỉ lệ bỏ" value={s.discard_rate === null ? '—' : formatPercent(s.discard_rate)} />
          <Stat label="Tỉ lệ chuyển kênh" value={s.channel_switch_rate === null ? '—' : formatPercent(s.channel_switch_rate)} sub="giả định θ" />
          <Stat label="Lãng phí nguyên liệu" value={<Money vnd={s.ingredient_waste_vnd} />} />
          <Stat label="Doanh thu đặt trước" value={<Money vnd={t.revenue_preorder_vnd} />} />
          <Stat label="Doanh thu vãng lai" value={<Money vnd={t.revenue_walk_in_vnd} />} />
          <Stat label="Doanh thu giờ vàng" value={<Money vnd={t.revenue_gh_vnd} />} />
        </div>
        <p className="mt-2 text-xs text-ink-mute">Mọi số là mô phỏng, không phải số liệu thực tế.</p>
      </Details>

      <Details summary={`Theo món · ${s.items.length} món`}>
        <ul className="divide-y divide-ink-line">
          {s.items.map((i) => (
            <li key={i.item_id} className="py-2 text-sm">
              <div className="flex items-baseline justify-between gap-2">
                <p className="font-medium">{i.name}</p>
                <Money vnd={i.gross_profit_vnd} className="font-semibold" />
              </div>
              <p className="text-xs text-ink-mute">
                nấu {i.cooked_lunch}+{i.cooked_dinner} · đặt trước {i.preorder_picked} (vắng {i.no_show}) · vãng lai {i.walk_in_sold} · giờ vàng {i.gh_sold}
              </p>
              <p className="text-xs text-ink-mute">
                bỏ {i.discarded} (cũ {i.baseline_discarded}) · lỡ khách {i.walk_in_lost} (cũ {i.baseline_walk_in_lost}) · lãi cũ{' '}
                <Money vnd={i.baseline_gross_profit_vnd} />
              </p>
            </li>
          ))}
        </ul>
      </Details>
      <Explanations items={s.explanations} />
    </div>
  );
}

function GuardStat({ ok, label, value, base }: { ok: boolean; label: string; value: string; base: string }) {
  return (
    <div className={cx('rounded-xl border p-2.5', ok ? 'border-ok-200 bg-ok-50' : 'border-warn-200 bg-warn-50')}>
      <p className="flex items-center gap-1 text-xs text-ink-mute">
        {ok ? <CheckCircle2 className="h-3.5 w-3.5 text-ok-600" aria-label="đạt" /> : <AlertTriangle className="h-3.5 w-3.5 text-warn-700" aria-label="chưa đạt" />}
        {label}
      </p>
      <p className="mt-0.5 font-semibold tabular-nums text-ink">{value}</p>
      <p className="text-xs text-ink-mute">cách cũ {base}</p>
    </div>
  );
}
