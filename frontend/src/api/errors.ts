import type { ApiErrorDetails, ErrorCode } from './types';

/** Vietnamese message for each error code of §9. */
export const ERROR_MESSAGES: Record<ErrorCode, string> = {
  VALIDATION_ERROR: 'Dữ liệu nhập chưa hợp lệ. Vui lòng kiểm tra lại.',
  IDEMPOTENCY_KEY_REQUIRED: 'Thiếu mã chống gửi trùng. Vui lòng thử lại.',
  NOT_FOUND: 'Không tìm thấy dữ liệu này trong phiên hiện tại (có thể phiên đã được đặt lại).',
  SESSION_NOT_FOUND: 'Phiên dùng thử không còn hoặc đã hết hạn. Hãy bắt đầu phiên mới.',
  SERVICE_STARTING: 'Đang khởi động máy chủ (~30–60 giây). Vui lòng chờ một chút.',
  RATE_LIMITED: 'Bạn thao tác hơi nhanh (quá 60 yêu cầu/phút). Vui lòng chờ ít giây rồi thử lại.',
  OVERLOADED: 'Máy chủ đang quá tải, chưa tạo được phiên mới. Vui lòng thử lại sau ít phút.',
  PHASE_NOT_ALLOWED: 'Thao tác này không làm được ở giai đoạn hiện tại (hoặc đồng hồ đang tua). Đã tải lại trạng thái.',
  LOCKED: 'Mục này đã được chốt/khóa trước đó (có thể từ một tab khác). Đã tải lại dữ liệu.',
  IDEMPOTENCY_CONFLICT: 'Yêu cầu bị trùng mã nhưng khác nội dung. Vui lòng thao tác lại.',
  CAPACITY_EXCEEDED: 'Vượt sức chứa đặt trước hoặc sức nấu của quán.',
  INGREDIENT_INSUFFICIENT: 'Quán đã đủ nguyên liệu cho số suất hiện tại (không đủ nguyên liệu cho thêm).',
  PRICE_CHANGED: 'Giá vừa thay đổi. Vui lòng xem lại giá mới và xác nhận lại.',
  OUT_OF_STOCK: 'Ưu đãi không còn đủ suất.',
  PROPOSAL_EXPIRED: 'Đề xuất đã hết hạn hoặc đã được dùng. Vui lòng đề xuất lại.',
  PROPOSAL_CONFLICT: 'Một số ngày trong gói không còn đặt được. Không có gì được ghi — vui lòng đề xuất lại.',
  EMPTY_PLAN: 'Không ngày nào có món phù hợp. Thử nới ngân sách hoặc bớt ràng buộc.',
  STALE_RECOMMENDATION: 'Đề xuất đã được tính lại (số suất vừa thay đổi). Đã tải đề xuất mới nhất.',
  OUTSIDE_PICKUP_WINDOW: 'Ngoài khung giờ lấy món.',
  HOLD_EXPIRED: 'Đặt giữ đã hết hạn (tính theo giờ mô phỏng).',
  INVALID_PICKUP_CODE: 'Mã lấy món không tồn tại ở quán này.',
  MERCHANT_CONFIRM_REQUIRED:
    'Đơn này ở quán của bạn (M01): hãy chuyển sang vai Quán → "Lấy món" và nhập mã để xác nhận.',
  INVALID_SETTINGS: 'Cài đặt không hợp lệ (cần 0 < giá sàn ≤ giá niêm yết, 0 < giá đặt trước ≤ giá niêm yết, sức chứa hợp lệ).',
  INVALID_PRICE_LEVEL: 'Giá giờ vàng phải là một trong các mức cho phép (80/70/60% giá niêm yết, không thấp hơn giá sàn).',
  QTY_EXCEEDS_STOCK: 'Số suất giờ vàng vượt số suất tự do hiện có.',
  OFFER_CLOSED: 'Ưu đãi đã đóng hoặc đã bị hủy.',
  HOLD_LIMIT: 'Bạn đang giữ 2 nhóm đặt giữ — tối đa 2 nhóm cùng lúc. Hãy lấy hoặc hủy một nhóm trước.',
  DUPLICATE_DAY: 'Bạn đã có một suất bữa trưa cho ngày này.',
  SAFETY_NOT_ATTESTED: 'Cần tick xác nhận an toàn thực phẩm trước khi đăng giờ vàng.',
  NEED_BELOW_MIN: 'Số xác nhận thấp hơn nhu cầu tối thiểu (đủ cho các suất đặt trước đã khóa).',
  COOK_BELOW_PREORDERS: 'Mẻ trưa không được ít hơn số suất đặt trước đã khóa.',
  COOK_ABOVE_CAP: 'Số nấu vượt giới hạn dự báo (không nấu thêm để dành bán giờ vàng).',
  COUNT_BELOW_RESERVED: 'Số suất báo thấp hơn số suất đã giữ cho người mua. Vui lòng kiểm lại.',
  INTERNAL_INVARIANT: 'Lỗi hệ thống: không có dữ liệu nào được ghi. Vui lòng thử lại.',
  JOB_FAILED: 'Một việc tự động của đồng hồ bị lỗi; đồng hồ dừng ở giai đoạn cuối đã hoàn tất.',
};

export const CONFLICT_REASON_VI: Record<string, string> = {
  price_changed: 'giá đã đổi',
  capacity_full: 'món đã hết suất đặt trước',
  locked: 'đã qua giờ khóa (19:00 hôm trước)',
  duplicate_day: 'bạn đã có suất cho ngày này',
};

/** Codes after which the screen's data is stale: refetch /clock and every query. */
export const REFRESH_CODES: ReadonlySet<string> = new Set([
  'PHASE_NOT_ALLOWED',
  'STALE_RECOMMENDATION',
  'LOCKED',
  'PRICE_CHANGED',
  'OUT_OF_STOCK',
  'OFFER_CLOSED',
  'HOLD_EXPIRED',
  'PROPOSAL_EXPIRED',
  'PROPOSAL_CONFLICT',
  'NOT_FOUND',
  'JOB_FAILED',
]);

export type ErrorKind = 'http' | 'network' | 'timeout' | 'parse';

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: ApiErrorDetails | null;
  readonly kind: ErrorKind;
  readonly serverMessage: string | null;

  constructor(args: {
    status: number;
    code: string;
    message: string;
    details?: ApiErrorDetails | null;
    kind: ErrorKind;
    serverMessage?: string | null;
  }) {
    super(args.message);
    this.name = 'ApiError';
    this.status = args.status;
    this.code = args.code;
    this.details = args.details ?? null;
    this.kind = args.kind;
    this.serverMessage = args.serverMessage ?? null;
  }

  /** Outcome unknown: the request may or may not have been applied → retry with the same key. */
  get uncertain(): boolean {
    return this.kind === 'network' || this.kind === 'timeout' || this.status >= 500;
  }
}

export function messageForCode(code: string, fallback?: string | null): string {
  const known = (ERROR_MESSAGES as Record<string, string | undefined>)[code];
  return known ?? fallback ?? 'Đã có lỗi xảy ra. Vui lòng thử lại.';
}

export function isApiError(e: unknown): e is ApiError {
  return e instanceof ApiError;
}

export function hasCode(e: unknown, ...codes: string[]): boolean {
  return isApiError(e) && codes.includes(e.code);
}

/** Human message for any thrown value. */
export function describeError(e: unknown): string {
  if (isApiError(e)) return e.message;
  if (e instanceof Error) return e.message;
  return 'Đã có lỗi xảy ra. Vui lòng thử lại.';
}
