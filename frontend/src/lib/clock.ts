/** Simulated clock model (SYSTEM_DESIGN.md §2.2): P0…P8 with hour steps P7a/b/c. Pure helpers. */
import type { AdvanceTarget, Phase, Step } from '../api/types';

export interface PhaseInfo {
  phase: Phase;
  title: string;
  time: string;
  /** "18:00" — clock time of the phase start. */
  hhmm: string;
  /** One short line: what the merchant does now. */
  merchantTodo: string;
  /** One short line: what the buyer does now. */
  buyerTodo: string;
}

export const PHASES: readonly PhaseInfo[] = [
  { phase: 'P0', title: 'Tối hôm trước', time: 'Thứ Tư 09/12 · 18:00', hhmm: '18:00', merchantTodo: 'Cập nhật tồn nguyên liệu', buyerTodo: 'Lập gói bữa trưa' },
  { phase: 'P1', title: 'Khóa đặt trước', time: 'Thứ Tư 09/12 · 19:00', hhmm: '19:00', merchantTodo: 'Chọn gom đơn hay mua riêng', buyerTodo: 'Suất Thứ Năm đã khóa' },
  { phase: 'P2', title: 'Chốt gom đơn', time: 'Thứ Tư 09/12 · 20:00', hhmm: '20:00', merchantTodo: 'Xem tiền tiết kiệm gom đơn', buyerTodo: 'Đặt bữa trưa trong ngày' },
  { phase: 'P3', title: 'Nhận hàng', time: 'Thứ Năm 10/12 · 06:00', hhmm: '06:00', merchantTodo: 'Nguyên liệu đã giao', buyerTodo: 'Đặt trong ngày đến 10:00' },
  { phase: 'P4', title: 'Kế hoạch nấu', time: 'Thứ Năm 10/12 · 10:00', hhmm: '10:00', merchantTodo: 'Duyệt kế hoạch nấu', buyerTodo: 'Xem mã lấy món' },
  { phase: 'P5', title: 'Giờ trưa', time: 'Thứ Năm 10/12 · 12:00', hhmm: '12:00', merchantTodo: 'Xác nhận lấy món bằng mã', buyerTodo: 'Đến lấy suất trưa' },
  { phase: 'P6', title: 'Kiểm kho', time: 'Thứ Năm 10/12 · 16:00', hhmm: '16:00', merchantTodo: 'Đếm suất, đăng giờ vàng', buyerTodo: 'Giờ vàng mở lúc 18:00' },
  { phase: 'P7', title: 'Giờ vàng', time: 'Thứ Năm 10/12 · 18:00–20:00', hhmm: '18:00', merchantTodo: 'Xác nhận lấy món giờ vàng', buyerTodo: 'Tìm và giữ combo giờ vàng' },
  { phase: 'P8', title: 'Đóng ngày', time: 'Thứ Năm 10/12 · 21:00', hhmm: '21:00', merchantTodo: 'Đối soát, xem tổng kết', buyerTodo: 'Xem tiền tiết kiệm' },
];

export function phaseInfo(phase: Phase): PhaseInfo {
  return PHASES.find((p) => p.phase === phase) ?? (PHASES[0] as PhaseInfo);
}

/** Linear position on the clock: P0=0 … P6=6, P7a=7, P7b=8, P7c=9, P8=10. */
export function positionOf(phase: Phase, step: Step | null): number {
  const n = Number(phase.slice(1));
  if (phase === 'P7') return step === 'P7b' ? 8 : step === 'P7c' ? 9 : 7;
  return n <= 6 ? n : 10;
}

export function targetPosition(target: AdvanceTarget): number {
  if (target === 'P7') return 7;
  if (target === 'P7b') return 8;
  if (target === 'P7c') return 9;
  return positionOf(target, null);
}

const ORDERED_TARGETS: readonly AdvanceTarget[] = ['P1', 'P2', 'P3', 'P4', 'P5', 'P6', 'P7', 'P7b', 'P7c', 'P8'];

/** "Sang giai đoạn tiếp": the next phase, or the next hour step inside P7. null at P8 (end of day). */
export function nextTarget(phase: Phase, step: Step | null): AdvanceTarget | null {
  const pos = positionOf(phase, step);
  return ORDERED_TARGETS.find((t) => targetPosition(t) === pos + 1) ?? null;
}

/** Every target strictly after the current position (for "Tua nhanh đến…"). */
export function targetsAfter(phase: Phase, step: Step | null): AdvanceTarget[] {
  const pos = positionOf(phase, step);
  return ORDERED_TARGETS.filter((t) => targetPosition(t) > pos);
}

export function targetLabel(target: AdvanceTarget): string {
  switch (target) {
    case 'P7':
      return 'Giờ vàng 18:00';
    case 'P7b':
      return 'Giờ vàng 19:00';
    case 'P7c':
      return 'Giờ vàng 20:00';
    default: {
      const info = phaseInfo(target);
      return `${info.title} · ${info.hhmm}`;
    }
  }
}

/** "Mở lúc 16:00" style hint for something that becomes available at `phase` (day added when it is Thursday). */
export function opensAt(phase: Phase): string {
  const info = phaseInfo(phase);
  const thursday = info.time.startsWith('Thứ Năm');
  return `Mở lúc ${info.hhmm}${thursday ? ' Thứ Năm' : ''}`;
}

/** "P7" + "P7b" → "P7b"; other phases → phase. */
export function positionLabel(phase: Phase, step: Step | null): string {
  return phase === 'P7' && step ? step : phase;
}

/** True when the current phase is one of `phases`. */
export function phaseIn(phase: Phase | undefined, phases: readonly Phase[]): boolean {
  return phase !== undefined && phases.includes(phase);
}

/** Decision stops of §2.2 rule 3/4 that a target crosses (P1, P4, P6 strictly ahead or at the target). */
export function decisionStopsBetween(phase: Phase, step: Step | null, target: AdvanceTarget): Phase[] {
  const from = positionOf(phase, step);
  const to = targetPosition(target);
  return (['P1', 'P4', 'P6'] as const).filter((p) => {
    const pos = positionOf(p, null);
    return pos >= from && pos <= to;
  });
}
