import { describe, expect, it } from 'vitest';
import {
  formatClockTime,
  formatDate,
  formatMoney,
  formatPercent,
  formatQty,
  formatSimCountdown,
  formatSimTime,
  parseMoneyInput,
  simMinutesLeft,
} from './format';

describe('formatMoney', () => {
  it('formats VND with dot separators and đ suffix', () => {
    expect(formatMoney(32000)).toBe('32.000đ');
    expect(formatMoney(0)).toBe('0đ');
    expect(formatMoney(999)).toBe('999đ');
    expect(formatMoney(1000)).toBe('1.000đ');
    expect(formatMoney(1234567)).toBe('1.234.567đ');
    expect(formatMoney(-5000)).toBe('-5.000đ');
  });
  it('never shows decimals', () => {
    expect(formatMoney(32000.4)).toBe('32.000đ');
  });
});

describe('formatPercent / formatQty', () => {
  it('uses a comma as decimal separator', () => {
    expect(formatPercent(0.255)).toBe('25,5%');
    expect(formatPercent(0.1)).toBe('10%');
  });
  it('shows base units as stored', () => {
    expect(formatQty(2000, 'g')).toBe('2.000 g');
    expect(formatQty(30, 'cai')).toBe('30 cái');
  });
});

describe('simulated time', () => {
  it('formats naive Vietnam wall time', () => {
    expect(formatSimTime('2026-12-10T18:00:00')).toBe('Thứ Năm 10/12 · 18:00');
    expect(formatSimTime('2026-12-09T19:00:00')).toBe('Thứ Tư 09/12 · 19:00');
  });
  it('converts offsets to +07:00 whatever the device time zone', () => {
    expect(formatSimTime('2026-12-10T18:00:00+07:00')).toBe('Thứ Năm 10/12 · 18:00');
    expect(formatSimTime('2026-12-10T11:00:00Z')).toBe('Thứ Năm 10/12 · 18:00');
    expect(formatSimTime('2026-12-09T23:30:00-05:00')).toBe('Thứ Năm 10/12 · 11:30');
  });
  it('formats dates and clock times', () => {
    expect(formatDate('2026-12-14')).toBe('Thứ Hai 14/12');
    expect(formatClockTime('2026-12-10T16:00:00+07:00')).toBe('16:00');
  });
});

describe('hold countdown in simulated minutes', () => {
  it('counts simulated minutes between the hold expiry and sim_now', () => {
    expect(simMinutesLeft('2026-12-10T18:30:00', '2026-12-10T18:00:00')).toBe(30);
    expect(simMinutesLeft('2026-12-10T18:30:00+07:00', '2026-12-10T18:00:00')).toBe(30);
    expect(simMinutesLeft('2026-12-10T19:15:00', '2026-12-10T18:00:00')).toBe(75);
  });
  it('is zero once the simulated clock passed the expiry', () => {
    expect(simMinutesLeft('2026-12-10T18:30:00', '2026-12-10T19:00:00')).toBe(0);
  });
  it('does not depend on real time', () => {
    const a = simMinutesLeft('2026-12-10T18:30:00', '2026-12-10T18:00:00');
    const b = simMinutesLeft('2026-12-10T18:30:00', '2026-12-10T18:00:00');
    expect(a).toBe(b);
  });
  it('labels the countdown as simulated', () => {
    expect(formatSimCountdown(30)).toBe('còn 30 phút mô phỏng');
    expect(formatSimCountdown(75)).toBe('còn 1 giờ 15 phút mô phỏng');
    expect(formatSimCountdown(0)).toBe('đã hết hạn (giờ mô phỏng)');
    expect(formatSimCountdown(null)).toBe('—');
  });
  it('returns null for unparseable times', () => {
    expect(simMinutesLeft('not a date', '2026-12-10T18:00:00')).toBeNull();
  });
});

describe('parseMoneyInput', () => {
  it('understands common Vietnamese money notations', () => {
    expect(parseMoneyInput('35k')).toBe(35000);
    expect(parseMoneyInput('35.000')).toBe(35000);
    expect(parseMoneyInput('35000đ')).toBe(35000);
    expect(parseMoneyInput('2,5k')).toBe(2500);
    expect(parseMoneyInput('')).toBeNull();
    expect(parseMoneyInput('abc')).toBeNull();
  });
});
