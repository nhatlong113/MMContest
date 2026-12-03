import { ChefHat, ShoppingBag } from 'lucide-react';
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
  /** Phases in which the screen has something to do (shown with a dot). */
  active: readonly Phase[];
  end?: boolean;
}

const MERCHANT_TABS: readonly Tab[] = [
  { to: '/app/quan', label: 'Hôm nay', active: [], end: true },
  { to: '/app/quan/nguyen-lieu', label: 'Nguyên liệu & Gom đơn', active: ['P0', 'P1', 'P2'] },
  { to: '/app/quan/ke-hoach-nau', label: 'Kế hoạch nấu', active: ['P4'] },
  { to: '/app/quan/gio-vang', label: 'Giờ vàng', active: ['P6', 'P7'] },
  { to: '/app/quan/lay-mon', label: 'Lấy món', active: ['P5', 'P7'] },
  { to: '/app/quan/tong-ket', label: 'Tổng kết', active: ['P8'] },
  { to: '/app/quan/cai-dat', label: 'Cài đặt món', active: ['P0'] },
];

const BUYER_TABS: readonly Tab[] = [
  { to: '/app/nguoi-mua', label: 'Gói bữa trưa', active: ['P0'], end: true },
  { to: '/app/nguoi-mua/dat-trong-ngay', label: 'Đặt trong ngày', active: ['P2', 'P3'] },
  { to: '/app/nguoi-mua/gio-vang', label: 'Giờ vàng', active: ['P7'] },
  { to: '/app/nguoi-mua/don-cua-toi', label: 'Đơn của tôi', active: ['P5', 'P7', 'P8'] },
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

  return (
    <div className="min-h-screen pb-24">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-[70] focus:rounded-lg focus:bg-white focus:px-3 focus:py-2 focus:shadow"
      >
        Bỏ qua đến nội dung chính
      </a>
      <header className="sticky top-0 z-30 border-b border-ink-line bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-3xl items-center justify-between gap-2 px-4 py-2">
          <Link to="/" className="min-w-0 rounded-lg text-sm leading-tight focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-600">
            <span className="font-bold text-brand-700">SmartMarket AI</span>{' '}
            <span className="text-ink-mute">· bản demo (dữ liệu giả lập)</span>
          </Link>
          <NotificationsButton />
        </div>
        <ClockBar />
      </header>

      <main id="main" className="mx-auto max-w-3xl px-4 pt-4">
        <RoleSwitch isMerchant={isMerchant} />
        <nav aria-label={isMerchant ? 'Màn hình của quán' : 'Màn hình của người mua'} className="-mx-4 mb-4 mt-3">
          <ul className="scrollbar-none flex gap-1.5 overflow-x-auto px-4 pb-1">
            {tabs.map((t) => {
              const hot = phaseIn(clock.phase, t.active);
              return (
                <li key={t.to} className="shrink-0">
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
                    {t.label}
                    {hot && (
                      <span className="inline-block h-2 w-2 rounded-full bg-warn-600" aria-label="(có việc ở giai đoạn này)" />
                    )}
                  </NavLink>
                </li>
              );
            })}
          </ul>
        </nav>
        <Outlet key={clock.epoch} />
      </main>
      <DecisionDialog />
    </div>
  );
}

function RoleSwitch({ isMerchant }: { isMerchant: boolean }) {
  return (
    <div>
      <div role="group" aria-label="Chọn vai" className="grid grid-cols-2 gap-1 rounded-2xl border border-ink-line bg-white p-1">
        <NavLink
          to="/app/quan"
          aria-current={isMerchant ? 'page' : undefined}
          className={cx(
            'flex min-h-[44px] items-center justify-center gap-2 rounded-xl text-sm font-semibold focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-600',
            isMerchant ? 'bg-brand-600 text-white' : 'text-ink hover:bg-brand-50',
          )}
        >
          <ChefHat className="h-4 w-4" aria-hidden /> Quán
        </NavLink>
        <NavLink
          to="/app/nguoi-mua"
          aria-current={!isMerchant ? 'page' : undefined}
          className={cx(
            'flex min-h-[44px] items-center justify-center gap-2 rounded-xl text-sm font-semibold focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-600',
            !isMerchant ? 'bg-brand-600 text-white' : 'text-ink hover:bg-brand-50',
          )}
        >
          <ShoppingBag className="h-4 w-4" aria-hidden /> Người mua
        </NavLink>
      </div>
      <p className="mt-2 text-center text-xs text-ink-mute">
        Bạn đang đóng vai{' '}
        <strong className="text-ink">{isMerchant ? `quán ${JUDGE_MERCHANT_LABEL}` : `người mua ${JUDGE_BUYER_LABEL}`}</strong>{' '}
        (giả lập). Các quán và người mua khác là tác nhân mô phỏng.
      </p>
    </div>
  );
}

/** Jump to the merchant role (used by buyer screens for orders at M01). */
export function GoToMerchantButton({ to = '/app/quan/lay-mon', label = 'Chuyển sang vai Quán → Lấy món' }: { to?: string; label?: string }) {
  return (
    <LinkButton to={to} icon={<ChefHat className="h-4 w-4" aria-hidden />}>
      {label}
    </LinkButton>
  );
}
