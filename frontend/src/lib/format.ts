/**
 * Pure formatting helpers. Deterministic (no Intl / no browser time zone): every simulated time is
 * shown as Asia/Ho_Chi_Minh wall time, whatever the device's zone.
 */

const VN_OFFSET_MIN = 7 * 60;
const WEEKDAYS_VI = ['Chủ Nhật', 'Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy'] as const;

/** 32000 → "32.000đ"; -5000 → "-5.000đ". Integers only (VND has no decimals). */
export function formatMoney(vnd: number): string {
  if (!Number.isFinite(vnd)) return '—';
  const rounded = Math.round(vnd);
  const sign = rounded < 0 ? '-' : '';
  return `${sign}${groupThousands(Math.abs(rounded))}đ`;
}

/** 12500 → "12.500" (thousands separated by dots, Vietnamese convention). */
export function formatNumber(n: number): string {
  if (!Number.isFinite(n)) return '—';
  const rounded = Math.round(n);
  const sign = rounded < 0 ? '-' : '';
  return sign + groupThousands(Math.abs(rounded));
}

function groupThousands(n: number): string {
  const digits = String(n);
  let out = '';
  for (let i = 0; i < digits.length; i += 1) {
    const fromEnd = digits.length - i;
    out += digits[i];
    if (fromEnd > 1 && fromEnd % 3 === 1) out += '.';
  }
  return out;
}

/** 0.255 → "25,5%" (one decimal, comma as decimal separator). */
export function formatPercent(ratio: number): string {
  if (!Number.isFinite(ratio)) return '—';
  const tenths = Math.round(ratio * 1000);
  const whole = Math.trunc(tenths / 10);
  const frac = Math.abs(tenths % 10);
  return frac === 0 ? `${whole}%` : `${whole},${frac}%`;
}

const BASE_UNIT_LABEL: Record<string, string> = { g: 'g', ml: 'ml', cai: 'cái' };

/** 2000, "g" → "2.000 g" (base units are shown as stored, never converted). */
export function formatQty(qty: number, baseUnit: string): string {
  return `${formatNumber(qty)} ${BASE_UNIT_LABEL[baseUnit] ?? baseUnit}`;
}

export interface WallTime {
  year: number;
  month: number; // 1-12
  day: number;
  hour: number;
  minute: number;
  weekday: number; // 0 = Sunday
  /** Minutes since epoch, in wall-clock terms (comparable between two WallTimes). */
  totalMinutes: number;
}

const ISO_RE =
  /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?)?\s*(Z|[+-]\d{2}(?::?\d{2})?)?$/;

/**
 * Parse an ISO 8601 date/time into Asia/Ho_Chi_Minh wall time.
 * Naive strings are taken as already being Vietnam wall time (backend convention for sim_* columns);
 * strings with an offset are converted to +07:00.
 */
export function parseWallTime(iso: string): WallTime | null {
  const m = ISO_RE.exec(iso.trim());
  if (!m) return null;
  const [, y, mo, d, h = '0', mi = '0', s = '0', tz] = m;
  let ms = Date.UTC(Number(y), Number(mo) - 1, Number(d), Number(h), Number(mi), Number(s));
  if (tz) {
    let offsetMin = 0;
    if (tz !== 'Z') {
      const sign = tz.startsWith('-') ? -1 : 1;
      const body = tz.slice(1).replace(':', '');
      offsetMin = sign * (Number(body.slice(0, 2)) * 60 + Number(body.slice(2, 4) || '0'));
    }
    ms = ms - offsetMin * 60_000 + VN_OFFSET_MIN * 60_000;
  }
  const dt = new Date(ms);
  return {
    year: dt.getUTCFullYear(),
    month: dt.getUTCMonth() + 1,
    day: dt.getUTCDate(),
    hour: dt.getUTCHours(),
    minute: dt.getUTCMinutes(),
    weekday: dt.getUTCDay(),
    totalMinutes: Math.floor(ms / 60_000),
  };
}

const pad2 = (n: number) => String(n).padStart(2, '0');

/** "2026-12-10T18:00:00+07:00" → "Thứ Năm 10/12 · 18:00". */
export function formatSimTime(iso: string): string {
  const w = parseWallTime(iso);
  if (!w) return iso;
  return `${WEEKDAYS_VI[w.weekday]} ${pad2(w.day)}/${pad2(w.month)} · ${pad2(w.hour)}:${pad2(w.minute)}`;
}

/** "…18:30…" → "18:30". */
export function formatClockTime(iso: string): string {
  const w = parseWallTime(iso);
  return w ? `${pad2(w.hour)}:${pad2(w.minute)}` : iso;
}

/** "2026-12-10" → "Thứ Năm 10/12". */
export function formatDate(isoDate: string): string {
  const w = parseWallTime(isoDate);
  if (!w) return isoDate;
  return `${WEEKDAYS_VI[w.weekday]} ${pad2(w.day)}/${pad2(w.month)}`;
}

/**
 * Simulated minutes left until `expiresAt`, measured on the simulated clock `simNow` (§2.2 rule 6).
 * Never uses real time. Returns 0 when already expired, null when a time cannot be parsed.
 */
export function simMinutesLeft(expiresAt: string, simNow: string): number | null {
  const e = parseWallTime(expiresAt);
  const n = parseWallTime(simNow);
  if (!e || !n) return null;
  return Math.max(0, e.totalMinutes - n.totalMinutes);
}

/** 45 → "45 phút mô phỏng"; 0 → "đã hết hạn". */
export function formatSimCountdown(minutes: number | null): string {
  if (minutes === null) return '—';
  if (minutes <= 0) return 'đã hết hạn (giờ mô phỏng)';
  if (minutes < 60) return `còn ${minutes} phút mô phỏng`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m === 0 ? `còn ${h} giờ mô phỏng` : `còn ${h} giờ ${m} phút mô phỏng`;
}

/** Parse a user-typed VND amount: "35k" → 35000, "35.000" → 35000, "35000đ" → 35000. */
export function parseMoneyInput(raw: string): number | null {
  const s = raw.trim().toLowerCase().replace(/\s+/g, '').replace(/đ|vnd|vnđ/g, '');
  if (s === '') return null;
  const k = /^(\d+(?:[.,]\d+)?)k$/.exec(s);
  if (k?.[1]) return Math.round(Number(k[1].replace(',', '.')) * 1000);
  const digits = s.replace(/[.,]/g, '');
  if (!/^\d+$/.test(digits)) return null;
  return Number(digits);
}
