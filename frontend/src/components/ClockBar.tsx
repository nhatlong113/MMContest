import { useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, ChevronRight, Clock3, EllipsisVertical, FastForward, Loader2, RotateCcw } from 'lucide-react';
import type { ReactNode } from 'react';
import { useEffect, useId, useRef, useState } from 'react';
import { api } from '../api/endpoints';
import { idempotencyKeys } from '../api/idempotency';
import type { AdvanceTarget, Alpha, Approvals } from '../api/types';
import { useClock } from '../hooks/clock';
import { decisionStopsBetween, nextTarget, phaseInfo, positionLabel, positionOf, targetLabel, targetsAfter } from '../lib/clock';
import { formatSimTime } from '../lib/format';
import { Modal } from './Modal';
import { useToast } from './Toast';
import { Button, Checkbox, Details, ErrorBox, inputCls } from './ui';

const DECISION_LABEL = {
  needs: 'Gom đơn nguyên liệu',
  cook_plan: 'Kế hoạch nấu',
  golden_hour: 'Giờ vàng',
} as const;

export function ClockBar() {
  const { clock, busy, advanceNext, advanceTo, advanceError, resumeTarget, openDecision } = useClock();
  const [ffOpen, setFfOpen] = useState(false);
  const [resetOpen, setResetOpen] = useState(false);
  const next = nextTarget(clock.phase, clock.step);
  const info = phaseInfo(clock.phase);
  const pending = clock.pending_decision;
  const stepNo = positionOf(clock.phase, clock.step);

  return (
    <div className="border-t border-ink-line bg-brand-50/60">
      <div className="mx-auto max-w-3xl px-4 py-1.5">
        <div className="flex items-center gap-2">
          <div className="flex min-w-0 flex-1 items-center gap-2" aria-live="polite">
            <Clock3 className="h-4 w-4 shrink-0 text-brand-600" aria-hidden />
            <div className="min-w-0 leading-tight">
              <p className="truncate text-sm font-semibold text-ink">
                {clock.phase === 'P7' && clock.step ? targetLabel(clock.step === 'P7a' ? 'P7' : clock.step) : info.title}
                <span className="sr-only">
                  {' '}
                  (bước {stepNo + 1}/11, {positionLabel(clock.phase, clock.step)})
                </span>
              </p>
              <p className="truncate text-xs text-ink-mute">
                <span className="sr-only">Giờ mô phỏng: </span>
                {formatSimTime(clock.sim_now)}
              </p>
            </div>
          </div>
          <Button
            size="sm"
            className="shrink-0"
            onClick={() => void advanceNext()}
            disabled={!next || busy}
            loading={busy}
            title={next ? `Sang: ${targetLabel(next)}` : undefined}
          >
            {next ? (busy ? 'Đang tua…' : 'Tiếp tục') : 'Hết ngày'}
            {next && !busy && <ChevronRight className="-mr-1 h-4 w-4" aria-hidden />}
          </Button>
          <OverflowMenu
            items={[
              { label: 'Tua nhanh…', icon: <FastForward className="h-4 w-4" aria-hidden />, onSelect: () => setFfOpen(true), disabled: !next || busy },
              { label: 'Đặt lại phiên', icon: <RotateCcw className="h-4 w-4" aria-hidden />, onSelect: () => setResetOpen(true), disabled: busy },
            ]}
          />
        </div>

        {clock.advancing && !busy && (
          <p className="mt-1 flex items-center gap-1 text-xs text-ink-mute">
            <Loader2 className="h-3 w-3 animate-spin" aria-hidden /> Đang tua ở tab khác…
          </p>
        )}
        {pending && (
          <div className="mt-1.5 flex items-center justify-between gap-2 rounded-xl border border-warn-200 bg-warn-50 py-1 pl-3 pr-1 text-sm text-warn-700">
            <span className="min-w-0 truncate">
              <AlertTriangle className="mr-1 inline h-4 w-4 align-[-3px]" aria-hidden />
              Cần bạn chọn: <strong>{DECISION_LABEL[pending.kind]}</strong>
            </span>
            <Button size="sm" variant="secondary" className="shrink-0" onClick={openDecision}>
              Mở
            </Button>
          </div>
        )}
        {!pending && resumeTarget && (
          <div className="mt-1.5 flex items-center justify-between gap-2 rounded-xl border border-brand-200 bg-white py-1 pl-3 pr-1 text-sm">
            <span className="min-w-0 truncate">Đang tua đến {targetLabel(resumeTarget)}</span>
            <Button size="sm" variant="ghost" className="shrink-0" onClick={() => void advanceTo(resumeTarget)} disabled={busy}>
              Tua tiếp
            </Button>
          </div>
        )}
        {advanceError ? (
          <div className="mt-1.5">
            <ErrorBox error={advanceError} title="Chưa tua được đồng hồ" />
          </div>
        ) : null}
      </div>
      {ffOpen && <FastForwardDialog onClose={() => setFfOpen(false)} />}
      {resetOpen && <ResetDialog onClose={() => setResetOpen(false)} />}
    </div>
  );
}

interface MenuItem {
  label: string;
  icon: ReactNode;
  onSelect: () => void;
  disabled?: boolean;
}

/** "⋯" menu: menu-button pattern, closes on outside click, Escape (focus back to the button) or selection. */
function OverflowMenu({ items }: { items: MenuItem[] }) {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLDivElement>(null);
  const btnRef = useRef<HTMLButtonElement>(null);
  const menuId = useId();

  useEffect(() => {
    if (!open) return undefined;
    const first = wrapRef.current?.querySelector<HTMLElement>('[role="menuitem"]:not([disabled])');
    first?.focus();
    const onDown = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false);
        btnRef.current?.focus();
        return;
      }
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        const nodes = Array.from(wrapRef.current?.querySelectorAll<HTMLElement>('[role="menuitem"]:not([disabled])') ?? []);
        const i = nodes.indexOf(document.activeElement as HTMLElement);
        const nextNode = nodes[(i + (e.key === 'ArrowDown' ? 1 : nodes.length - 1)) % nodes.length];
        nextNode?.focus();
      }
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  return (
    <div ref={wrapRef} className="relative shrink-0">
      <button
        ref={btnRef}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-label="Tùy chọn đồng hồ"
        onClick={() => setOpen((v) => !v)}
        className="flex h-9 w-9 items-center justify-center rounded-xl text-ink hover:bg-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-600"
      >
        <EllipsisVertical className="h-5 w-5" aria-hidden />
      </button>
      {open && (
        <div id={menuId} role="menu" className="absolute right-0 top-full z-40 mt-1 w-48 rounded-xl border border-ink-line bg-white p-1 shadow-lg">
          {items.map((it) => (
            <button
              key={it.label}
              type="button"
              role="menuitem"
              disabled={it.disabled}
              onClick={() => {
                setOpen(false);
                it.onSelect();
              }}
              className="flex min-h-[40px] w-full items-center gap-2 rounded-lg px-3 text-left text-sm text-ink hover:bg-ink-surface focus-visible:bg-ink-surface focus-visible:outline-none disabled:text-ink-mute"
            >
              {it.icon}
              {it.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

type PreAuth = { p1: '' | 'groupbuy' | 'standalone'; p4: '' | 'accept'; p6: '' | 'accept' | 'none' };

function FastForwardDialog({ onClose }: { onClose: () => void }) {
  const { clock, advanceTo, busy } = useClock();
  const targets = targetsAfter(clock.phase, clock.step);
  const [target, setTarget] = useState<AdvanceTarget>(targets[targets.length - 1] ?? 'P8');
  const [pre, setPre] = useState<PreAuth>({ p1: '', p4: '', p6: '' });
  const [alpha, setAlpha] = useState<Alpha>(0.75);
  const [safety, setSafety] = useState(false);
  const stops = decisionStopsBetween(clock.phase, clock.step, target);

  const approvals: Approvals = {};
  if (stops.includes('P1') && pre.p1) approvals.p1 = { choice: pre.p1, alpha };
  if (stops.includes('P4') && pre.p4) approvals.p4 = { choice: 'accept_recommendation' };
  if (stops.includes('P6') && pre.p6 === 'accept') approvals.p6 = { choice: 'accept_recommendation', safety_attested: true };
  if (stops.includes('P6') && pre.p6 === 'none') approvals.p6 = { choice: 'no_golden_hour' };
  const needsSafety = stops.includes('P6') && pre.p6 === 'accept';

  return (
    <Modal
      open
      onClose={onClose}
      title="Tua nhanh"
      description="Đồng hồ dừng lại khi cần bạn quyết định."
      footer={
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Hủy
          </Button>
          <Button
            loading={busy}
            disabled={needsSafety && !safety}
            onClick={() => {
              onClose();
              void advanceTo(target, approvals);
            }}
            icon={<FastForward className="h-4 w-4" aria-hidden />}
          >
            Tua
          </Button>
        </div>
      }
    >
      <div className="space-y-4">
        <div className="space-y-1">
          <label htmlFor="ff-target" className="block text-sm font-medium">
            Tua đến
          </label>
          <select id="ff-target" className={inputCls} value={target} onChange={(e) => setTarget(e.target.value as AdvanceTarget)}>
            {targets.map((t) => (
              <option key={t} value={t}>
                {targetLabel(t)}
              </option>
            ))}
          </select>
        </div>

        {stops.length > 0 && (
          <Details summary="Quyết định trước (tùy chọn)">
            <div className="space-y-3">
              {stops.includes('P1') && (
                <div className="space-y-1">
                  <label htmlFor="ff-p1" className="block text-sm">
                    Gom đơn (19:00)
                  </label>
                  <select id="ff-p1" className={inputCls} value={pre.p1} onChange={(e) => setPre({ ...pre, p1: e.target.value as PreAuth['p1'] })}>
                    <option value="">Dừng lại hỏi tôi</option>
                    <option value="groupbuy">Gom đơn theo đề xuất</option>
                    <option value="standalone">Tự mua riêng theo đề xuất</option>
                  </select>
                  {pre.p1 && (
                    <select aria-label="Mức đủ hàng" className={inputCls} value={alpha} onChange={(e) => setAlpha(Number(e.target.value) as Alpha)}>
                      <option value={0.5}>Mức đủ hàng 50%</option>
                      <option value={0.75}>Mức đủ hàng 75% (mặc định)</option>
                      <option value={0.9}>Mức đủ hàng 90%</option>
                    </select>
                  )}
                </div>
              )}
              {stops.includes('P4') && (
                <div className="space-y-1">
                  <label htmlFor="ff-p4" className="block text-sm">
                    Kế hoạch nấu (10:00)
                  </label>
                  <select id="ff-p4" className={inputCls} value={pre.p4} onChange={(e) => setPre({ ...pre, p4: e.target.value as PreAuth['p4'] })}>
                    <option value="">Dừng lại hỏi tôi</option>
                    <option value="accept">Duyệt theo đề xuất</option>
                  </select>
                </div>
              )}
              {stops.includes('P6') && (
                <div className="space-y-2">
                  <label htmlFor="ff-p6" className="block text-sm">
                    Giờ vàng (16:00)
                  </label>
                  <select id="ff-p6" className={inputCls} value={pre.p6} onChange={(e) => setPre({ ...pre, p6: e.target.value as PreAuth['p6'] })}>
                    <option value="">Dừng lại hỏi tôi</option>
                    <option value="accept">Đăng theo đề xuất</option>
                    <option value="none">Không mở giờ vàng</option>
                  </select>
                  {pre.p6 === 'accept' && (
                    <Checkbox id="ff-safety" checked={safety} onChange={setSafety} label="Món còn đảm bảo an toàn thực phẩm đến hết giờ vàng." />
                  )}
                </div>
              )}
            </div>
          </Details>
        )}
      </div>
    </Modal>
  );
}

function ResetDialog({ onClose }: { onClose: () => void }) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const [randomSeed, setRandomSeed] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);

  const reset = async () => {
    setLoading(true);
    setError(null);
    try {
      await api.resetSession({ random_seed: randomSeed });
      idempotencyKeys.clear();
      await queryClient.invalidateQueries();
      toast.show({ tone: 'success', title: 'Đã đặt lại phiên · Thứ Tư 18:00' });
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  };

  return (
    <Modal
      open
      onClose={onClose}
      title="Đặt lại phiên?"
      description="Xóa dữ liệu phiên này, quay về 18:00 Thứ Tư."
      footer={
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={onClose} data-autofocus>
            Hủy
          </Button>
          <Button variant="danger" loading={loading} onClick={() => void reset()} icon={<RotateCcw className="h-4 w-4" aria-hidden />}>
            Đặt lại
          </Button>
        </div>
      }
    >
      <div className="space-y-3">
        <Checkbox id="reset-random" checked={randomSeed} onChange={setRandomSeed} label="Ngày ngẫu nhiên (nhu cầu khác đi)" />
        {error ? <ErrorBox error={error} /> : null}
      </div>
    </Modal>
  );
}
