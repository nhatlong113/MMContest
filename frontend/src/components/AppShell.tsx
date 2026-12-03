import type { LucideIcon } from 'lucide-react';
import { Carrot, ChartColumn, ChefHat, CookingPot, House, Receipt, ShoppingBag, Sunset, UtensilsCrossed } from 'lucide-react';
import { Link, NavLink, Navigate, Outlet, useLocation } from 'react-router-dom';
import type { Phase } from '../api/types';
import { ApiError } from '../api/errors';
import { ClockProvider, useClock, useClockQuery } from '../hooks/clock';
import { phaseIn } from '../lib/clock';
import { ClockBar } from './ClockBar';
import { DecisionDialog } from './DecisionDialog';
import { NotificationsButton } from './Notifications';
import { ErrorBox, LinkButton, Spinner, cx } from './ui';

export const JUDGE_MERCHANT_LABEL = 'M01 · Cơm Tấm Cô Ba';
export const JUDGE_BUYER_LABEL = 'Minh · sinh viên';

interface Tab {
  to: string;
  label: string;
  icon: LucideIcon;
  /** Phases in which the screen has something to do (shown with a dot). */
  active: readonly Phase[];
  end?: boolean;
}

const MERCHANT_TABS: readonly Tab[] = [
  { to: '/app/quan', label: 'Hôm nay', icon: House, active: [], end: true },
  { to: '/app/quan/nguyen-lieu', label: 'Nguyên liệu', icon: Carrot, active: ['P0', 'P1', 'P2'] },
  { to: '/app/quan/bep', label: 'Bếp', icon: CookingPot, active: ['P4'] },
  { to: '/app/quan/gio-vang', label: 'Giờ vàng', icon: Sunset, active: ['P6', 'P7'] },
  { to: '/app/quan/tong-ket', label: 'Tổng kết', icon: ChartColumn, active: ['P8'] },
];

const BUYER_TABS: readonly Tab[] = [
  { to: '/app/nguoi-mua', label: 'Bữa trưa', icon: UtensilsCrossed, active: ['P0', 'P2', 'P3'], end: true },
  { to: '/app/nguoi-mua/gio-vang', label: 'Giờ vàng', icon: Sunset, active: ['P7'] },
  { to: '/app/nguoi-mua/don-cua-toi', label: 'Đơn của tôi', icon: Receipt, active: ['P5', 'P7', 'P8'] },
];

export function AppShell() {
  const q = useClockQuery();
  const location = useLocation();

  if (q.error instanceof ApiError && q.error.code === 'SESSION_NOT_FOUND') {
    return <Navigate to="/" replace state={{ expired: true, from: location.pathname }} />;
  }
  if (!q.data) {
    const starting = q.error instanceof ApiError && q.error.code === 'SERVICE_STARTING';
    return (
      <div className="mx-auto max-w-md px-4 py-16">
        {q.error && !starting ? (
          <ErrorBox error={q.error} title="Không tải được trạng thái phiên" onRetry={() => void q.refetch()} />
        ) : (
          <Spinner label={starting ? 'Đang khởi động máy chủ (~30–60 giây)…' : 'Đang tải phiên dùng thử…'} />
        )}
      </div>
    );
  }
  return (
    <ClockProvider clock={q.data}>
      <Layout />
    </ClockProvider>
  );
}

function Layout() {
  const { clock } = useClock();
  const location = useLocation();
  const isMerchant = location.pathname.startsWith('/app/quan');
  const tabs = isMerchant ? MERCHANT_TABS : BUYER_TABS;
  const navLabel = isMerchant ? 'Màn hình của quán' : 'Màn hình của người mua';

  return (
    <div className="min-h-screen pb-24 sm:pb-12">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-[70] focus:rounded-lg focus:bg-white focus:px-3 focus:py-2 focus:shadow"
      >
        Bỏ qua đến nội dung chính
      </a>
      <header className="sticky top-0 z-30 border-b border-ink-line bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-3xl items-center justify-between gap-2 px-4 py-1.5">
          <Link to="/" className="flex min-w-0 items-center gap-2 rounded-lg focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-600">
            <span className="font-bold text-brand-700">SmartMarket AI</span>
            <DemoBadge />
          </Link>
          <NotificationsButton />
        </div>
        <ClockBar />
      </header>

      <main id="main" className="mx-auto max-w-3xl px-4 pt-3">
        <RoleSwitch isMerchant={isMerchant} />
        <nav aria-label={navLabel} className="mb-4 mt-3 hidden sm:block">
          <ul className="flex gap-1.5">
            {tabs.map((t) => (
              <li key={t.to}>
                <NavLink
                  to={t.to}
                  end={t.end}
                  className={({ isActive }) =>
                    cx(
                      'flex min-h-[36px] items-center gap-1.5 rounded-full border px-3 text-sm font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-600',
                      isActive ? 'border-brand-600 bg-brand-600 text-white' : 'border-ink-line bg-white text-ink hover:bg-brand-50',
                    )
                  }
                >
                  <t.icon className="h-4 w-4" aria-hidden />
                  {t.label}
                  {phaseIn(clock.phase, t.active) && <HotDot />}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <div className="mt-3 sm:mt-0">
          <Outlet key={clock.epoch} />
        </div>
      </main>

      <nav
        aria-label={navLabel}
        className="fixed inset-x-0 bottom-0 z-30 border-t border-ink-line bg-white/95 pb-[env(safe-area-inset-bottom)] backdrop-blur sm:hidden"
      >
        <ul className="mx-auto flex max-w-md">
          {tabs.map((t) => (
            <li key={t.to} className="min-w-0 flex-1">
              <NavLink
                to={t.to}
                end={t.end}
                className={({ isActive }) =>
                  cx(
                    'relative flex min-h-[56px] flex-col items-center justify-center gap-0.5 px-1 text-[11px] font-medium focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-600',
                    isActive ? 'text-brand-700' : 'text-ink-mute',
                  )
                }
              >
                {({ isActive }) => (
                  <>
                    <span className={cx('relative flex h-7 w-12 items-center justify-center rounded-full', isActive && 'bg-brand-50')}>
                      <t.icon className="h-5 w-5" aria-hidden />
                      {phaseIn(clock.phase, t.active) && (
                        <span className="absolute right-2 top-0.5">
                          <HotDot />
                        </span>
                      )}
                    </span>
                    <span className="max-w-full truncate">{t.label}</span>
                  </>
                )}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <DecisionDialog />
    </div>
  );
}

function HotDot() {
  return <span className="inline-block h-2 w-2 rounded-full bg-warn-600" role="img" aria-label="(có việc lúc này)" />;
}

/** Compact honesty label: every number in the demo is simulated. */
export function DemoBadge() {
  return (
    <span className="whitespace-nowrap rounded-full border border-ink-line bg-ink-surface px-2 py-0.5 text-[11px] font-medium text-ink-mute">
      Demo · dữ liệu giả lập
    </span>
  );
}

function RoleSwitch({ isMerchant }: { isMerchant: boolean }) {
  const cls = (on: boolean) =>
    cx(
      'flex min-h-[40px] items-center justify-center gap-2 rounded-xl text-sm font-semibold focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-600',
      on ? 'bg-white text-brand-700 shadow-sm' : 'text-ink-mute hover:text-ink',
    );
  return (
    <div role="group" aria-label="Chọn vai (giả lập)" className="grid grid-cols-2 gap-1 rounded-2xl bg-ink-line/60 p-1">
      <NavLink to="/app/quan" aria-current={isMerchant ? 'page' : undefined} className={cls(isMerchant)} title={`Quán ${JUDGE_MERCHANT_LABEL}`}>
        <ChefHat className="h-4 w-4" aria-hidden /> Quán Cô Ba
      </NavLink>
      <NavLink to="/app/nguoi-mua" aria-current={!isMerchant ? 'page' : undefined} className={cls(!isMerchant)} title={`Người mua ${JUDGE_BUYER_LABEL}`}>
        <ShoppingBag className="h-4 w-4" aria-hidden /> Người mua Minh
      </NavLink>
    </div>
  );
}

/** Jump to the merchant role (used by buyer screens for orders at M01). */
export function GoToMerchantButton({ to = '/app/quan', label = 'Sang vai Quán để nhập mã' }: { to?: string; label?: string }) {
  return (
    <LinkButton to={to} icon={<ChefHat className="h-4 w-4" aria-hidden />}>
      {label}
    </LinkButton>
  );
}
