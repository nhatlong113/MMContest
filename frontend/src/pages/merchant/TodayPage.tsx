import { ArrowRight, CheckCircle2, Circle, CircleDot } from 'lucide-react';
import { Card, LinkButton, PageTitle, cx } from '../../components/ui';
import { useClock } from '../../hooks/clock';
import { PHASES, positionOf } from '../../lib/clock';
import { formatSimTime } from '../../lib/format';
import type { Phase } from '../../api/types';

const PHASE_LINKS: Partial<Record<Phase, { to: string; label: string }[]>> = {
  P0: [
    { to: '/app/quan/nguyen-lieu', label: 'Cập nhật tồn nguyên liệu' },
    { to: '/app/quan/cai-dat', label: 'Cài đặt món & giá' },
  ],
  P1: [{ to: '/app/quan/nguyen-lieu', label: 'Xem nhu cầu nguyên liệu' }],
  P2: [{ to: '/app/quan/nguyen-lieu', label: 'Xem kết quả gom đơn' }],
  P3: [{ to: '/app/quan/nguyen-lieu', label: 'Xem nguyên liệu đã nhận' }],
  P4: [{ to: '/app/quan/ke-hoach-nau', label: 'Duyệt kế hoạch nấu' }],
  P5: [{ to: '/app/quan/lay-mon', label: 'Xác nhận lấy món' }],
  P6: [{ to: '/app/quan/gio-vang', label: 'Báo số suất & đăng giờ vàng' }],
  P7: [
    { to: '/app/quan/gio-vang', label: 'Theo dõi ưu đãi' },
    { to: '/app/quan/lay-mon', label: 'Xác nhận lấy món' },
  ],
  P8: [{ to: '/app/quan/tong-ket', label: 'Đối soát & tổng kết ngày' }],
};

/** Merchant "Hôm nay": timeline of the day and what to do in the current phase (static guidance, no numbers). */
export function TodayPage() {
  const { clock } = useClock();
  const pos = positionOf(clock.phase, clock.step);
  const current = PHASES.find((p) => p.phase === clock.phase);
  const links = PHASE_LINKS[clock.phase] ?? [];
  const latest = [...clock.notifications].reverse().slice(0, 4);

  return (
    <div className="space-y-4">
      <PageTitle title="Hôm nay của quán" description="Cơm Tấm Cô Ba (giả lập) · ngày phục vụ Thứ Năm 10/12/2026" />

      {current && (
        <Card tone="brand" title={`Việc cần làm lúc này · ${current.phase} ${current.title}`} subtitle={formatSimTime(clock.sim_now)}>
          <p className="text-sm">{current.merchantTodo}</p>
          {links.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-2">
              {links.map((l) => (
                <LinkButton key={l.to + l.label} to={l.to} variant="primary" icon={<ArrowRight className="h-4 w-4" aria-hidden />}>
                  {l.label}
                </LinkButton>
              ))}
            </div>
          )}
          <p className="mt-3 text-xs text-ink-mute">Người mua lúc này: {current.buyerTodo}</p>
        </Card>
      )}

      <Card title="Dòng thời gian trong ngày" subtitle="Ba quyết định: D đi chợ chung (19:00–20:00) → B đặt trước & nấu (10:00) → A giờ vàng (16:00–21:00)">
        <ol className="relative space-y-3 border-l-2 border-ink-line pl-5">
          {PHASES.map((p) => {
            const ppos = positionOf(p.phase, p.phase === 'P7' ? 'P7a' : null);
            const done = p.phase === 'P7' ? pos > 9 : ppos < pos;
            const now = p.phase === clock.phase;
            const Icon = done ? CheckCircle2 : now ? CircleDot : Circle;
            return (
              <li key={p.phase} className="relative" aria-current={now ? 'step' : undefined}>
                <Icon
                  className={cx('absolute -left-[31px] top-0.5 h-5 w-5 bg-white', done ? 'text-ok-600' : now ? 'text-brand-600' : 'text-ink-line')}
                  aria-hidden
                />
                <p className={cx('text-sm', now ? 'font-semibold text-ink' : done ? 'text-ink-mute' : 'text-ink')}>
                  {p.phase} · {p.title} <span className="font-normal text-ink-mute">— {p.time}</span>
                </p>
                <p className="text-xs text-ink-mute">{p.merchantTodo}</p>
              </li>
            );
          })}
        </ol>
      </Card>

      <Card title="Hệ thống vừa tự chạy">
        {latest.length === 0 ? (
          <p className="text-sm text-ink-mute">Chưa có việc tự động nào. Bấm “Sang giai đoạn tiếp” trên thanh đồng hồ.</p>
        ) : (
          <ul className="space-y-2 text-sm">
            {latest.map((n) => (
              <li key={String(n.id)}>
                <span className="text-xs text-ink-mute">{formatSimTime(n.sim_at)}</span>
                <p>{n.text}</p>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
