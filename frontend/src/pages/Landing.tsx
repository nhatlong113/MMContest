import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowRight, Dice5, ShoppingBasket, Sunset, UtensilsCrossed } from 'lucide-react';
import { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { api, qk } from '../api/endpoints';
import { ApiError } from '../api/errors';
import { idempotencyKeys } from '../api/idempotency';
import { DemoBadge } from '../components/AppShell';
import { Alert, Button, ErrorBox } from '../components/ui';
import { phaseInfo } from '../lib/clock';
import { formatSimTime } from '../lib/format';

const FEATURES = [
  { icon: ShoppingBasket, name: 'Đi chợ chung', text: 'Gom đơn với quán gần bạn, mua rẻ hơn.' },
  { icon: UtensilsCrossed, name: 'Đặt trước', text: 'Khách đặt trước, quán nấu vừa đủ.' },
  { icon: Sunset, name: 'Giờ vàng', text: 'Món còn dư bán giảm giá buổi tối.' },
];

export function Landing() {
  const navigate = useNavigate();
  const location = useLocation();
  const queryClient = useQueryClient();
  const expired = (location.state as { expired?: boolean } | null)?.expired === true;
  const [creating, setCreating] = useState<'default' | 'random' | null>(null);
  const [error, setError] = useState<unknown>(null);

  const ready = useQuery({
    queryKey: ['ready'],
    queryFn: () => api.ready(),
    retry: false,
    refetchInterval: (q) => (q.state.error instanceof ApiError && q.state.error.code === 'SERVICE_STARTING' ? 3000 : false),
  });
  const starting = ready.error instanceof ApiError && ready.error.code === 'SERVICE_STARTING';
  const unreachable = ready.error instanceof ApiError && ready.error.kind === 'network';

  const existing = useQuery({
    queryKey: qk.clock,
    queryFn: ({ signal }) => api.clock(signal),
    retry: false,
    enabled: !starting,
  });
  const hasSession = !!existing.data && !expired;

  const start = async (random: boolean) => {
    setCreating(random ? 'random' : 'default');
    setError(null);
    try {
      await api.createSession({ random_seed: random });
      idempotencyKeys.clear();
      await queryClient.resetQueries();
      navigate('/app/quan');
    } catch (e) {
      setError(e);
    } finally {
      setCreating(null);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-b from-brand-50 to-ink-surface">
      <header className="mx-auto flex max-w-3xl items-center justify-between gap-2 px-4 py-3 text-sm">
        <span className="font-bold text-brand-700">SmartMarket AI</span>
        <DemoBadge />
      </header>
      <main className="mx-auto max-w-3xl space-y-6 px-4 pb-16 pt-6">
        <section className="space-y-2 text-center">
          <h1 className="text-3xl font-bold leading-tight text-ink sm:text-4xl">Quán ăn nấu vừa đủ, không bỏ phí</h1>
          <p className="text-[15px] text-ink-mute">AI giúp quán nhỏ mua, nấu và bán phần dư — chỉ bằng một câu nói.</p>
        </section>

        {expired && <Alert tone="warn">Phiên trước đã hết hạn. Hãy bắt đầu phiên mới.</Alert>}
        {starting && <Alert tone="info">Đang khởi động máy chủ (~30–60 giây)…</Alert>}
        {unreachable && <Alert tone="error">Không kết nối được máy chủ. Hãy tải lại trang.</Alert>}
        {error ? <ErrorBox error={error} title="Chưa tạo được phiên" /> : null}

        <section className="mx-auto max-w-sm space-y-2">
          {hasSession && existing.data && (
            <Button size="md" className="w-full" onClick={() => navigate('/app/quan')} icon={<ArrowRight className="h-4 w-4" aria-hidden />}>
              Tiếp tục · {phaseInfo(existing.data.phase).title} ({formatSimTime(existing.data.sim_now)})
            </Button>
          )}
          <Button
            className="min-h-[52px] w-full text-base"
            variant={hasSession ? 'secondary' : 'primary'}
            loading={creating === 'default'}
            disabled={creating !== null || starting}
            onClick={() => void start(false)}
            icon={<ArrowRight className="h-5 w-5" aria-hidden />}
          >
            {hasSession ? 'Bắt đầu lại' : 'Trải nghiệm ngay'}
          </Button>
          <Button
            className="w-full"
            variant="ghost"
            loading={creating === 'random'}
            disabled={creating !== null || starting}
            onClick={() => void start(true)}
            icon={<Dice5 className="h-4 w-4" aria-hidden />}
          >
            Ngày ngẫu nhiên
          </Button>
          <p className="text-center text-xs text-ink-mute">Không cần đăng nhập · bạn đóng vai quán và người mua</p>
        </section>

        <ul className="grid gap-3 sm:grid-cols-3" aria-label="Ba tính năng">
          {FEATURES.map((f) => (
            <li key={f.name} className="flex items-start gap-3 rounded-2xl border border-ink-line bg-white p-4 shadow-sm sm:flex-col">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-50 text-brand-600">
                <f.icon className="h-5 w-5" aria-hidden />
              </span>
              <div className="min-w-0">
                <h2 className="font-semibold">{f.name}</h2>
                <p className="text-sm text-ink-mute">{f.text}</p>
              </div>
            </li>
          ))}
        </ul>
      </main>
    </div>
  );
}
