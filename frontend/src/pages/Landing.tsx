import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowRight, ChefHat, Clock3, Dice5, ShoppingBag, Sparkles } from 'lucide-react';
import { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { api, qk } from '../api/endpoints';
import { ApiError } from '../api/errors';
import { idempotencyKeys } from '../api/idempotency';
import { Alert, Button, ErrorBox } from '../components/ui';
import { phaseInfo, positionLabel } from '../lib/clock';
import { formatSimTime } from '../lib/format';

const STEPS = [
  {
    icon: ChefHat,
    title: 'Đóng hai vai',
    text: 'Bạn là quán “M01 · Cơm Tấm Cô Ba” và người mua “Minh · sinh viên”. Chuyển vai bằng nút trên đầu trang.',
  },
  {
    icon: Clock3,
    title: 'Tua đồng hồ mô phỏng',
    text: 'Bấm “Sang giai đoạn tiếp” để đi từ tối hôm trước (Thứ Tư 18:00) đến lúc đóng ngày (Thứ Năm 21:00). Giờ thật không ảnh hưởng.',
  },
  {
    icon: Sparkles,
    title: 'AI đề xuất, bạn quyết định',
    text: 'Ở 19:00, 10:00 và 16:00 AI đề xuất mua bao nhiêu, nấu bao nhiêu, bán phần dư thế nào; bạn duyệt hoặc sửa. Cuối ngày so với cách làm thông thường (mô phỏng).',
  },
];

const FUNNEL = [
  { tag: 'D', name: 'Đi chợ chung', when: 'T−1 19:00–20:00', q: 'Mua bao nhiêu nguyên liệu, mua của ai để rẻ nhất?' },
  { tag: 'B', name: 'Đặt trước', when: 'đến T 10:00', q: 'Hôm nay nấu bao nhiêu suất mỗi món?' },
  { tag: 'A', name: 'Giờ vàng', when: 'T 16:00–21:00', q: 'Phần dư bán cho ai, giá nào?' },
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
      <header className="mx-auto flex max-w-3xl items-center justify-between px-4 py-3 text-sm">
        <span>
          <span className="font-bold text-brand-700">SmartMarket AI</span> <span className="text-ink-mute">· bản demo (dữ liệu giả lập)</span>
        </span>
      </header>
      <main className="mx-auto max-w-3xl space-y-6 px-4 pb-16 pt-4">
        <section className="space-y-3">
          <h1 className="text-2xl font-bold leading-tight text-ink sm:text-3xl">Một ngày của quán ăn: phễu ba quyết định</h1>
          <p className="text-[15px] text-ink-mute">
            Trợ lý AI giúp quán ăn nhỏ biết mua bao nhiêu nguyên liệu, nấu bao nhiêu suất, bán phần dư cho ai và giá nào — và giúp người mua
            ăn đúng khẩu vị, đúng ngân sách chỉ bằng một câu nói tiếng Việt.
          </p>
        </section>

        {expired && <Alert tone="warn">Phiên trước không còn (hết hạn hoặc đã xóa). Hãy bắt đầu phiên mới.</Alert>}
        {starting && <Alert tone="info">Đang khởi động máy chủ (~30–60 giây)… Trang sẽ tự sẵn sàng.</Alert>}
        {unreachable && <Alert tone="error">Không kết nối được máy chủ. Kiểm tra mạng rồi tải lại trang.</Alert>}
        {error ? <ErrorBox error={error} title="Chưa tạo được phiên" /> : null}

        <section className="space-y-2 rounded-2xl border border-brand-200 bg-white p-4 shadow-sm">
          {hasSession && existing.data && (
            <Button className="w-full" onClick={() => navigate('/app/quan')} icon={<ArrowRight className="h-4 w-4" aria-hidden />}>
              Tiếp tục phiên đang dở ({positionLabel(existing.data.phase, existing.data.step)} · {phaseInfo(existing.data.phase).title} ·{' '}
              {formatSimTime(existing.data.sim_now)})
            </Button>
          )}
          <Button
            className="w-full"
            variant={hasSession ? 'secondary' : 'primary'}
            loading={creating === 'default'}
            disabled={creating !== null || starting}
            onClick={() => void start(false)}
            icon={<ArrowRight className="h-4 w-4" aria-hidden />}
          >
            {hasSession ? 'Bắt đầu phiên mới' : 'Trải nghiệm ngay'}
          </Button>
          <Button
            className="w-full"
            variant="ghost"
            loading={creating === 'random'}
            disabled={creating !== null || starting}
            onClick={() => void start(true)}
            icon={<Dice5 className="h-4 w-4" aria-hidden />}
          >
            Phiên với seed ngẫu nhiên
          </Button>
          <p className="text-center text-xs text-ink-mute">
            Mỗi phiên là một thế giới giả lập riêng (8 quán, ~40 người mua mô phỏng). Không cần đăng nhập; phiên tự xóa sau 24 giờ không dùng.
          </p>
        </section>

        <section aria-labelledby="guide-title" className="space-y-3">
          <h2 id="guide-title" className="text-lg font-semibold">
            Hướng dẫn 3 bước
          </h2>
          <ol className="grid gap-3 sm:grid-cols-3">
            {STEPS.map((s, i) => (
              <li key={s.title} className="rounded-2xl border border-ink-line bg-white p-4">
                <div className="flex items-center gap-2">
                  <span className="flex h-7 w-7 items-center justify-center rounded-full bg-brand-600 text-sm font-bold text-white">{i + 1}</span>
                  <s.icon className="h-4 w-4 text-brand-600" aria-hidden />
                  <h3 className="font-semibold">{s.title}</h3>
                </div>
                <p className="mt-2 text-sm text-ink-mute">{s.text}</p>
              </li>
            ))}
          </ol>
        </section>

        <section aria-labelledby="funnel-title" className="space-y-3">
          <h2 id="funnel-title" className="text-lg font-semibold">
            Ba quyết định, độ bất định giảm dần
          </h2>
          <ul className="grid gap-3 sm:grid-cols-3">
            {FUNNEL.map((f) => (
              <li key={f.tag} className="rounded-2xl border border-ink-line bg-white p-4">
                <p className="text-xs font-semibold uppercase tracking-wide text-brand-700">
                  {f.tag} · {f.when}
                </p>
                <p className="mt-1 font-semibold">{f.name}</p>
                <p className="mt-1 text-sm text-ink-mute">{f.q}</p>
              </li>
            ))}
          </ul>
          <p className="flex items-start gap-2 text-xs text-ink-mute">
            <ShoppingBag className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
            Mọi số liệu trong bản demo là <strong>mô phỏng</strong> trên dữ liệu giả lập, không phải kết quả thực tế. AI chạy thật với câu nói và
            thao tác mới của bạn.
          </p>
        </section>
      </main>
    </div>
  );
}
