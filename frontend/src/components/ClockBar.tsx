import { useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, ChevronRight, Clock3, FastForward, Loader2, RotateCcw } from 'lucide-react';
import { useState } from 'react';
import { api } from '../api/endpoints';
import { idempotencyKeys } from '../api/idempotency';
import type { AdvanceTarget, Alpha, Approvals } from '../api/types';
import { useClock } from '../hooks/clock';
import { decisionStopsBetween, nextTarget, phaseInfo, positionLabel, targetLabel, targetsAfter } from '../lib/clock';
import { formatSimTime } from '../lib/format';
import { Modal } from './Modal';
import { useToast } from './Toast';
import { Alert, Badge, Button, Checkbox, ErrorBox, inputCls } from './ui';

const DECISION_LABEL = {
  needs: 'Nhu cầu nguyên liệu (gom đơn)',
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

  return (
    <div className="border-t border-ink-line bg-brand-50/60">
      <div className="mx-auto max-w-3xl px-4 py-2">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <div className="flex w-full min-w-0 items-center gap-2 sm:w-auto sm:flex-1" aria-live="polite">
            <Badge tone="brand" className="text-sm">
              {positionLabel(clock.phase, clock.step)}
            </Badge>
            <div className="min-w-0 leading-tight">
              <p className="truncate text-sm font-semibold text-ink">{info.title}</p>
              <p className="flex items-center gap-1 whitespace-nowrap text-xs text-ink-mute">
                <Clock3 className="h-3 w-3" aria-hidden />
                <span>
                  <span className="sr-only">Giờ mô phỏng: </span>
                  {formatSimTime(clock.sim_now)}
                </span>
                <span className="hidden sm:inline">· giờ mô phỏng</span>
              </p>
            </div>
          </div>
          <div className="flex w-full items-center gap-1.5 sm:w-auto">
            <Button
              size="sm"
              className="flex-1 sm:flex-none"
              onClick={() => void advanceNext()}
              disabled={!next || busy}
              loading={busy}
              icon={!busy ? <ChevronRight className="h-4 w-4" aria-hidden /> : undefined}
            >
              {next ? (busy ? 'Đang tua…' : 'Sang giai đoạn tiếp') : 'Đã đóng ngày'}
            </Button>
            <Button size="sm" variant="secondary" onClick={() => setFfOpen(true)} disabled={!next || busy} aria-label="Tua nhanh đến giai đoạn sau" title="Tua nhanh">
              <FastForward className="h-4 w-4" aria-hidden />
            </Button>
            <Button size="sm" variant="secondary" onClick={() => setResetOpen(true)} disabled={busy} aria-label="Đặt lại phiên" title="Đặt lại phiên">
              <RotateCcw className="h-4 w-4" aria-hidden />
            </Button>
          </div>
        </div>

        {clock.advancing && !busy && (
          <p className="mt-1 flex items-center gap-1 text-xs text-ink-mute">
            <Loader2 className="h-3 w-3 animate-spin" aria-hidden /> Đồng hồ đang được tua ở một tab khác…
          </p>
        )}
        {pending && (
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-warn-200 bg-warn-50 px-3 py-1.5 text-sm text-warn-700">
            <span className="min-w-0 flex-1">
              <AlertTriangle className="mr-1 inline h-4 w-4 align-[-3px]" aria-hidden />
              Quán của bạn cần quyết định: <strong>{DECISION_LABEL[pending.kind]}</strong>
            </span>
            <Button size="sm" variant="secondary" onClick={openDecision}>
              Mở hộp thoại
            </Button>
          </div>
        )}
        {!pending && resumeTarget && (
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-brand-200 bg-white px-3 py-1.5 text-sm">
            <span>Đang tua nhanh đến {targetLabel(resumeTarget)}.</span>
            <Button size="sm" variant="ghost" onClick={() => void advanceTo(resumeTarget)} disabled={busy}>
              Tiếp tục tua
            </Button>
          </div>
        )}
        {advanceError ? (
          <div className="mt-2">
            <ErrorBox error={advanceError} title="Chưa tua được đồng hồ" />
          </div>
        ) : null}
      </div>
      {ffOpen && <FastForwardDialog onClose={() => setFfOpen(false)} />}
      {resetOpen && <ResetDialog onClose={() => setResetOpen(false)} />}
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
      title="Tua nhanh đồng hồ mô phỏng"
      description="Các giai đoạn ở giữa chạy lần lượt theo thời gian. Đồng hồ dừng ở P1, P4, P6 nếu quán của bạn còn quyết định chưa có."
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
            Tua đến {target}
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
          <fieldset className="space-y-3 rounded-xl border border-ink-line p-3">
            <legend className="px-1 text-sm font-medium">Ủy quyền trước (tùy chọn)</legend>
            <p className="text-xs text-ink-mute">
              Mặc định hệ thống dừng lại hỏi bạn. Chỉ chọn nếu bạn muốn quyết định trước theo đề xuất của AI; muốn sửa số thì
              để hệ thống dừng ở giai đoạn đó.
            </p>
            {stops.includes('P1') && (
              <div className="space-y-1">
                <label htmlFor="ff-p1" className="block text-sm">
                  P1 · Nhu cầu nguyên liệu
                </label>
                <select id="ff-p1" className={inputCls} value={pre.p1} onChange={(e) => setPre({ ...pre, p1: e.target.value as PreAuth['p1'] })}>
                  <option value="">Dừng lại hỏi tôi</option>
                  <option value="groupbuy">Xác nhận theo đề xuất và tham gia gom đơn</option>
                  <option value="standalone">Tự mua riêng theo đề xuất (không gom)</option>
                </select>
                {pre.p1 && (
                  <select aria-label="Mức phục vụ α" className={inputCls} value={alpha} onChange={(e) => setAlpha(Number(e.target.value) as Alpha)}>
                    <option value={0.5}>Mức phục vụ α = 0,50</option>
                    <option value={0.75}>Mức phục vụ α = 0,75 (mặc định)</option>
                    <option value={0.9}>Mức phục vụ α = 0,90</option>
                  </select>
                )}
              </div>
            )}
            {stops.includes('P4') && (
              <div className="space-y-1">
                <label htmlFor="ff-p4" className="block text-sm">
                  P4 · Kế hoạch nấu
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
                  P6 · Giờ vàng
                </label>
                <select id="ff-p6" className={inputCls} value={pre.p6} onChange={(e) => setPre({ ...pre, p6: e.target.value as PreAuth['p6'] })}>
                  <option value="">Dừng lại hỏi tôi</option>
                  <option value="accept">Đăng theo đề xuất</option>
                  <option value="none">Không mở giờ vàng hôm nay</option>
                </select>
                {pre.p6 === 'accept' && (
                  <Checkbox
                    id="ff-safety"
                    checked={safety}
                    onChange={setSafety}
                    label="Tôi xác nhận món còn đảm bảo an toàn thực phẩm đến hết khung giờ vàng."
                  />
                )}
              </div>
            )}
          </fieldset>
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
      toast.show({ tone: 'success', title: 'Đã đặt lại phiên: đồng hồ về P0 (Thứ Tư 09/12 · 18:00).' });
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
      description="Mọi dữ liệu của phiên này bị xóa và nạp lại dữ liệu khởi tạo; đồng hồ quay về P0. Đồng hồ chỉ đi tới, nên muốn làm lại thì đặt lại phiên."
      footer={
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={onClose} data-autofocus>
            Hủy
          </Button>
          <Button variant="danger" loading={loading} onClick={() => void reset()} icon={<RotateCcw className="h-4 w-4" aria-hidden />}>
            Đặt lại phiên
          </Button>
        </div>
      }
    >
      <div className="space-y-3">
        <Checkbox id="reset-random" checked={randomSeed} onChange={setRandomSeed} label="Dùng seed ngẫu nhiên (nhu cầu mô phỏng khác đi)" />
        {error ? <ErrorBox error={error} /> : null}
        <Alert tone="info">Dữ liệu là giả lập; không có quán hay người mua thật nào bị ảnh hưởng.</Alert>
      </div>
    </Modal>
  );
}
