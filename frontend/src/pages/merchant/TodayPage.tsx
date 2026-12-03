import { ArrowRight, CheckCircle2, ChevronRight, Circle, CircleDot, Settings2 } from 'lucide-react';
import type { ReactNode } from 'react';
import { Fragment } from 'react';
import type { Phase } from '../../api/types';
import { PickupWidget } from '../../components/PickupWidget';
import { Button, Card, Details, LinkButton, cx } from '../../components/ui';
import { useClock } from '../../hooks/clock';
import { PHASES, nextTarget, phaseInfo, positionOf, targetLabel } from '../../lib/clock';
import { formatClockTime } from '../../lib/format';

const DECISION_CTA = {
  needs: 'Chọn gom đơn',
  cook_plan: 'Duyệt kế hoạch nấu',
  golden_hour: 'Duyệt giờ vàng',
} as const;

/** Where the "do it now" button goes when no decision dialog is pending. */
const PHASE_LINK: Partial<Record<Phase, { to: string; label: string }>> = {
  P0: { to: '/app/quan/nguyen-lieu', label: 'Cập nhật tồn' },
  P1: { to: '/app/quan/nguyen-lieu', label: 'Xem nhu cầu nguyên liệu' },
  P2: { to: '/app/quan/nguyen-lieu', label: 'Xem kết quả gom đơn' },
  P3: { to: '/app/quan/nguyen-lieu', label: 'Xem nguyên liệu' },
  P4: { to: '/app/quan/bep', label: 'Mở kế hoạch nấu' },
  P6: { to: '/app/quan/gio-vang', label: 'Đăng giờ vàng' },
  P8: { to: '/app/quan/tong-ket', label: 'Xem tổng kết' },
};

/** Merchant "Hôm nay": one next-action card for the current phase + a compact timeline of the day. */
export function TodayPage() {
  const { clock } = useClock();
  const pickupNow = clock.phase === 'P5' || clock.phase === 'P7';

  return (
    <div className="space-y-4">
      <h1 className="sr-only">Hôm nay của quán</h1>
      <NextAction />
      {pickupNow && <PickupWidget title={clock.phase === 'P5' ? 'Lấy món · suất trưa' : 'Lấy món · giờ vàng'} />}
      <Timeline />
      <Recent />
      <div className="flex justify-center">
        <LinkButton to="/app/quan/cai-dat" variant="ghost" icon={<Settings2 className="h-4 w-4" aria-hidden />}>
          Giá & sức chứa món
        </LinkButton>
      </div>
    </div>
  );
}

function NextAction() {
  const { clock, openDecision, advanceNext, busy } = useClock();
  const info = phaseInfo(clock.phase);
  const pending = clock.pending_decision;
  const link = PHASE_LINK[clock.phase];
  const next = nextTarget(clock.phase, clock.step);
  const pickupNow = clock.phase === 'P5' || clock.phase === 'P7';

  let action: ReactNode;
  if (pending) {
    action = (
      <Button variant="inverse" className="w-full sm:w-auto" onClick={openDecision} icon={<ArrowRight className="h-4 w-4" aria-hidden />}>
        {DECISION_CTA[pending.kind]}
      </Button>
    );
  } else if (link && !pickupNow) {
    action = (
      <LinkButton to={link.to} variant="inverse" size="md" className="w-full sm:w-auto" icon={<ArrowRight className="h-4 w-4" aria-hidden />}>
        {link.label}
      </LinkButton>
    );
  } else if (next && !pickupNow) {
    action = (
      <Button variant="inverse" className="w-full sm:w-auto" loading={busy} onClick={() => void advanceNext()} icon={<ChevronRight className="h-4 w-4" aria-hidden />}>
        Sang {targetLabel(next)}
      </Button>
    );
  }

  return (
    <section aria-labelledby="next-title" className="rounded-2xl bg-gradient-to-br from-brand-600 to-brand-800 p-4 text-white shadow-sm">
      <p className="text-xs font-medium uppercase tracking-wide text-white/80">Việc lúc này · {info.hhmm}</p>
      <h2 id="next-title" className="mt-1 text-xl font-bold leading-tight">
        {pending ? DECISION_CTA[pending.kind] : info.merchantTodo}
      </h2>
      {action && <div className="mt-3">{action}</div>}
      {pickupNow && !pending && <p className="mt-1 text-sm text-white/85">Nhập mã của khách ở ô bên dưới.</p>}
    </section>
  );
}

function Timeline() {
  const { clock } = useClock();
  const pos = positionOf(clock.phase, clock.step);
  return (
    <Card title="Cả ngày">
      <p className="px-2 text-xs font-semibold uppercase tracking-wide text-ink-mute" aria-hidden>
        Thứ Tư
      </p>
      <ol className="mt-1.5 space-y-1.5">
        {PHASES.map((p) => {
          const ppos = positionOf(p.phase, p.phase === 'P7' ? 'P7a' : null);
          const done = p.phase === 'P7' ? pos > 9 : ppos < pos;
          const now = p.phase === clock.phase;
          const Icon = done ? CheckCircle2 : now ? CircleDot : Circle;
          return (
            <Fragment key={p.phase}>
            {p.phase === 'P3' && (
              <li aria-hidden className="px-2 pt-1 text-xs font-semibold uppercase tracking-wide text-ink-mute">
                Thứ Năm
              </li>
            )}
            <li
              aria-current={now ? 'step' : undefined}
              className={cx('flex items-center gap-2 rounded-lg px-2 py-1 text-sm', now && 'bg-brand-50')}
            >
              <Icon className={cx('h-4 w-4 shrink-0', done ? 'text-ok-600' : now ? 'text-brand-600' : 'text-ink-line')} aria-hidden />
              <span className="w-11 shrink-0 tabular-nums text-ink-mute">{p.hhmm}</span>
              <span className={cx('min-w-0 truncate', now ? 'font-semibold text-ink' : done ? 'text-ink-mute' : 'text-ink')}>
                {p.merchantTodo}
              </span>
              {done && <span className="sr-only">(đã xong)</span>}
            </li>
            </Fragment>
          );
        })}
      </ol>
    </Card>
  );
}

function Recent() {
  const { clock } = useClock();
  const latest = [...clock.notifications].reverse().slice(0, 5);
  if (latest.length === 0) return null;
  return (
    <Details summary={`Hệ thống vừa tự chạy (${latest.length})`}>
      <ul className="space-y-2 text-sm">
        {latest.map((n) => (
          <li key={String(n.id)} className="flex gap-2">
            <span className="w-11 shrink-0 tabular-nums text-xs leading-5 text-ink-mute">{formatClockTime(n.sim_at)}</span>
            <span className="min-w-0">{n.text}</span>
          </li>
        ))}
      </ul>
    </Details>
  );
}
