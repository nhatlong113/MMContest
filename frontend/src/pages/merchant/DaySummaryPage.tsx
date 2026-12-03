import type { ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, Leaf } from 'lucide-react';
import { isNotAvailable } from '../../api/client';
import { api, qk } from '../../api/endpoints';
import type { DaySummaryData } from '../../api/types';
import { StockCount } from '../../components/StockCount';
import { Alert, Badge, Card, ErrorBox, Explanations, Money, PageTitle, PhaseNotice, SimTag, Spinner, Stat, cx } from '../../components/ui';
import { useClock } from '../../hooks/clock';
import { formatPercent } from '../../lib/format';
import { northStarVerdict } from '../../lib/northStar';

/** UC-M09: end-of-day reconciliation, North Star card with both guard metrics, baseline comparison. */
export function DaySummaryPage() {
  const { clock } = useClock();
  const p8 = clock.phase === 'P8';
  const summary = useQuery({ queryKey: qk.daySummary, queryFn: ({ signal }) => api.daySummary(signal), enabled: p8 });
  const expected = useQuery({ queryKey: qk.stockExpected, queryFn: ({ signal }) => api.stockExpected(signal), enabled: p8 });

  return (
    <div className="space-y-4">
      <PageTitle
        title="Tổng kết ngày"
        description="So sánh với cách làm thông thường trên cùng nhu cầu mô phỏng. Kết quả mô phỏng, không phải số liệu thực tế."
      />
      {!p8 && <PhaseNotice>Tổng kết có ở P8 · 21:00 (đóng ngày). Bấm “Sang giai đoạn tiếp” trên thanh đồng hồ để đến đó.</PhaseNotice>}
      {p8 && (
        <>
          {expected.data && !isNotAvailable(expected.data) && !expected.data.reconciled && (
            <Card title="Đối soát số dư cuối ngày" subtitle="Suất còn lại lúc đóng ngày bị bỏ (an toàn thực phẩm). Báo số dư thực tế, hoặc bấm “Đúng như sổ”.">
              <StockCount key={expected.data.items.map((i) => `${i.item_id}:${i.expected_on_hand}`).join('|')} context="end_of_day" data={expected.data} />
            </Card>
          )}
          {expected.error && <ErrorBox error={expected.error} onRetry={() => void expected.refetch()} />}
          {summary.isPending && <Spinner />}
          {summary.error && <ErrorBox error={summary.error} onRetry={() => void summary.refetch()} />}
          {summary.data && isNotAvailable(summary.data) && <PhaseNotice>Tổng kết đang được tính…</PhaseNotice>}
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

  return (
    <div className="space-y-4">
      {s.close_status === 'provisional' && <Alert tone="warn">Bản tạm theo sổ — chưa đối soát. Số bỏ chính thức được chốt khi quán xác nhận số dư.</Alert>}

      <Card tone="brand" title={<>North Star · Suất ăn không bị bỏ đi <SimTag /></>} subtitle="= suất bị bỏ theo cách làm thông thường − suất bị bỏ khi dùng hệ thống (một ngày mô phỏng)">
        <p className="text-4xl font-bold tabular-nums text-brand-700">{ns.portions_saved}</p>
        <p className="text-sm text-ink-mute">suất (cách cũ bỏ {ns.baseline_discarded}, hệ thống bỏ {ns.discarded})</p>
        <div className="mt-3">
          {verdict.kind === 'reduced' ? (
            <Badge tone="ok" className="text-sm">
              <Leaf className="h-4 w-4" aria-hidden /> {verdict.label}
            </Badge>
          ) : (
            <Alert tone="warn">{verdict.label}</Alert>
          )}
        </div>
        <p className="mt-3 text-xs font-medium text-ink">Hai chỉ số chặn (luôn hiển thị cùng North Star):</p>
        <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
          <Stat
            tone={ns.walk_in_lost <= ns.baseline_walk_in_lost ? 'ok' : 'warn'}
            label={<>Khách vãng lai bị lỡ <SimTag /></>}
            value={`${ns.walk_in_lost} so với ${ns.baseline_walk_in_lost}`}
            sub={ns.walk_in_lost <= ns.baseline_walk_in_lost ? 'không cao hơn cách cũ' : 'cao hơn cách cũ'}
          />
          <Stat
            tone={ns.gross_profit_vnd >= ns.baseline_gross_profit_vnd ? 'ok' : 'warn'}
            label={<>Lãi gộp <SimTag /></>}
            value={<Money vnd={ns.gross_profit_vnd} />}
            sub={<>cách cũ: <Money vnd={ns.baseline_gross_profit_vnd} /></>}
          />
        </div>
      </Card>

      <Card title={<>So với cách làm thông thường <SimTag /></>} subtitle="Kết quả mô phỏng, không phải số liệu thực tế.">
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

      <Card title={<>Chỉ số của quán <SimTag /></>}>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <Stat label="Tiết kiệm gom đơn" value={<Money vnd={s.groupbuy_saving_vnd} />} tone="ok" />
          <Stat label="Tỉ lệ bỏ" value={s.discard_rate === null ? '—' : formatPercent(s.discard_rate)} />
          <Stat label="Tỉ lệ chuyển kênh" value={s.channel_switch_rate === null ? '—' : formatPercent(s.channel_switch_rate)} sub="phản ánh giả định θ" />
          <Stat label="Lãng phí nguyên liệu" value={<Money vnd={s.ingredient_waste_vnd} />} />
        </div>
        <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3">
          <Stat label="Doanh thu đặt trước" value={<Money vnd={t.revenue_preorder_vnd} />} />
          <Stat label="Doanh thu vãng lai" value={<Money vnd={t.revenue_walk_in_vnd} />} />
          <Stat label="Doanh thu giờ vàng" value={<Money vnd={t.revenue_gh_vnd} />} />
        </div>
      </Card>

      <Card title={<>Theo món <SimTag /></>}>
        <ul className="space-y-2">
          {s.items.map((i) => (
            <li key={i.item_id} className="rounded-xl border border-ink-line p-3 text-sm">
              <p className="font-medium">{i.name}</p>
              <p className="text-xs text-ink-mute">
                Nấu {i.cooked_lunch} trưa + {i.cooked_dinner} chiều · đặt trước đã lấy {i.preorder_picked} (không đến {i.no_show}) · vãng lai {i.walk_in_sold} · giờ vàng{' '}
                {i.gh_sold} · bỏ {i.discarded} (cách cũ {i.baseline_discarded}) · khách bị lỡ {i.walk_in_lost} (cách cũ {i.baseline_walk_in_lost})
              </p>
              <p className="text-xs">
                Lãi gộp <Money vnd={i.gross_profit_vnd} className="font-semibold" /> · cách cũ <Money vnd={i.baseline_gross_profit_vnd} />
              </p>
            </li>
          ))}
        </ul>
        <Explanations items={s.explanations} />
      </Card>
    </div>
  );
}
