/** Simulated clock model (SYSTEM_DESIGN.md §2.2): P0…P8 with hour steps P7a/b/c. Pure helpers. */
import type { AdvanceTarget, Phase, Step } from '../api/types';

export interface PhaseInfo {
  phase: Phase;
  title: string;
  time: string;
  /** What the judge can do in this phase. */
  merchantTodo: string;
  buyerTodo: string;
}

export const PHASES: readonly PhaseInfo[] = [
  {
    phase: 'P0',
    title: 'Tối hôm trước',
    time: 'Thứ Tư 09/12 · 18:00',
    merchantTodo: 'Cập nhật tồn nguyên liệu bằng câu nói; có thể sửa giá và sức chứa đặt trước của món (chỉ ở P0).',
    buyerTodo: 'Lập gói bữa trưa cho tuần bằng một câu nói.',
  },
  {
    phase: 'P1',
    title: 'Khóa đặt trước',
    time: 'Thứ Tư 09/12 · 19:00',
    merchantTodo: 'Xem nhu cầu nguyên liệu cho ngày mai, chọn tham gia gom đơn hoặc tự mua riêng.',
    buyerTodo: 'Suất của Thứ Năm đã khóa; vẫn lập gói được cho các ngày sau.',
  },
  {
    phase: 'P2',
    title: 'Chốt gom đơn',
    time: 'Thứ Tư 09/12 · 20:00',
    merchantTodo: 'Xem kết quả gom đơn và tiền tiết kiệm so với mua riêng.',
    buyerTodo: 'Đặt trước bữa trưa trong ngày (mở đến 10:00 sáng mai).',
  },
  {
    phase: 'P3',
    title: 'Nhận hàng',
    time: 'Thứ Năm 10/12 · 06:00',
    merchantTodo: 'Nhà cung cấp đã giao nguyên liệu (mô phỏng).',
    buyerTodo: 'Vẫn đặt trước trong ngày được đến 10:00.',
  },
  {
    phase: 'P4',
    title: 'Kế hoạch nấu',
    time: 'Thứ Năm 10/12 · 10:00',
    merchantTodo: 'Duyệt kế hoạch nấu hai mẻ (mẻ trưa 10:00, mẻ chiều 16:00).',
    buyerTodo: 'Đặt trong ngày đã đóng. Xem đơn và mã lấy món.',
  },
  {
    phase: 'P5',
    title: 'Giờ trưa',
    time: 'Thứ Năm 10/12 · 12:00',
    merchantTodo: 'Xác nhận người mua lấy suất bằng mã lấy món (11:00–13:30).',
    buyerTodo: 'Đến lấy suất đặt trước (mã lấy món trong "Đơn của tôi").',
  },
  {
    phase: 'P6',
    title: 'Kiểm kho',
    time: 'Thứ Năm 10/12 · 16:00',
    merchantTodo: 'Báo số suất mẻ chiều bằng câu nói; duyệt và đăng giờ vàng (tick an toàn thực phẩm).',
    buyerTodo: 'Giờ vàng mở lúc 18:00.',
  },
  {
    phase: 'P7',
    title: 'Giờ vàng',
    time: 'Thứ Năm 10/12 · 18:00–20:00',
    merchantTodo: 'Theo dõi ưu đãi, xác nhận người mua lấy món bằng mã.',
    buyerTodo: 'Tìm món giờ vàng bằng câu nói, đặt giữ combo, đến lấy.',
  },
  {
    phase: 'P8',
    title: 'Đóng ngày',
    time: 'Thứ Năm 10/12 · 21:00',
    merchantTodo: 'Xác nhận số dư cuối ngày, xem tổng kết và so sánh với cách làm thông thường (mô phỏng).',
    buyerTodo: 'Xem tiền tiết kiệm và số suất giờ vàng đã cứu.',
  },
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
      return 'P7 · Giờ vàng 18:00';
    case 'P7b':
      return 'P7 · Giờ vàng 19:00';
    case 'P7c':
      return 'P7 · Giờ vàng 20:00';
    default: {
      const info = phaseInfo(target);
      return `${target} · ${info.title} (${info.time.split('· ')[1] ?? ''})`;
    }
  }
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
