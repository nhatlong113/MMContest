import { Bell } from 'lucide-react';
import { useState } from 'react';
import { useClock } from '../hooks/clock';
import { formatSimTime } from '../lib/format';
import { Modal } from './Modal';
import { Empty } from './ui';

const SEEN_KEY = 'smartmarket.seenNotifications';

function readSeen(): { epoch: number; ids: string[] } {
  try {
    const raw = window.localStorage.getItem(SEEN_KEY);
    if (raw) {
      const v = JSON.parse(raw) as { epoch: number; ids: string[] };
      if (typeof v.epoch === 'number' && Array.isArray(v.ids)) return v;
    }
  } catch {
    /* ignore */
  }
  return { epoch: -1, ids: [] };
}

/** Feed of automatic jobs from GET /clock `notifications[]` (newest first). */
export function NotificationsButton() {
  const { clock } = useClock();
  const [open, setOpen] = useState(false);
  const [seen, setSeen] = useState(readSeen);
  const seenIds = seen.epoch === clock.epoch ? new Set(seen.ids) : new Set<string>();
  const list = [...clock.notifications].reverse();
  const unread = list.filter((n) => !seenIds.has(String(n.id))).length;

  const openFeed = () => {
    setOpen(true);
    const v = { epoch: clock.epoch, ids: clock.notifications.map((n) => String(n.id)).slice(-200) };
    setSeen(v);
    try {
      window.localStorage.setItem(SEEN_KEY, JSON.stringify(v));
    } catch {
      /* ignore */
    }
  };

  return (
    <>
      <button
        type="button"
        onClick={openFeed}
        className="relative shrink-0 rounded-xl p-2 text-ink hover:bg-brand-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-600"
        aria-label={unread > 0 ? `Thông báo (${unread} mới)` : 'Thông báo'}
      >
        <Bell className="h-5 w-5" aria-hidden />
        {unread > 0 && (
          <span className="absolute -right-0.5 -top-0.5 min-w-[18px] rounded-full bg-brand-600 px-1 text-center text-[11px] font-semibold leading-[18px] text-white">
            {unread > 9 ? '9+' : unread}
          </span>
        )}
      </button>
      <Modal open={open} onClose={() => setOpen(false)} title="Thông báo" description="Việc hệ thống tự chạy theo đồng hồ mô phỏng (gần nhất trước).">
        {list.length === 0 ? (
          <Empty>Chưa có thông báo. Bấm “Sang giai đoạn tiếp” để đồng hồ chạy.</Empty>
        ) : (
          <ol className="space-y-2">
            {list.map((n) => (
              <li key={String(n.id)} className="rounded-xl border border-ink-line p-3 text-sm">
                <p className="text-xs text-ink-mute">{formatSimTime(n.sim_at)}</p>
                <p className="mt-0.5 text-ink">{n.text}</p>
              </li>
            ))}
          </ol>
        )}
      </Modal>
    </>
  );
}
