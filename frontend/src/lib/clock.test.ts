import { describe, expect, it } from 'vitest';
import { decisionStopsBetween, nextTarget, opensAt, positionOf, targetLabel, targetsAfter } from './clock';

describe('simulated clock helpers', () => {
  it('walks P0 → P8 with three hour steps inside P7', () => {
    expect(nextTarget('P0', null)).toBe('P1');
    expect(nextTarget('P6', null)).toBe('P7');
    expect(nextTarget('P7', 'P7a')).toBe('P7b');
    expect(nextTarget('P7', 'P7b')).toBe('P7c');
    expect(nextTarget('P7', 'P7c')).toBe('P8');
    expect(nextTarget('P8', null)).toBeNull();
  });
  it('orders positions', () => {
    expect(positionOf('P7', 'P7c')).toBeLessThan(positionOf('P8', null));
    expect(targetsAfter('P7', 'P7b')).toEqual(['P7c', 'P8']);
  });
  it('lists decision stops crossed by a fast-forward', () => {
    expect(decisionStopsBetween('P0', null, 'P8')).toEqual(['P1', 'P4', 'P6']);
    expect(decisionStopsBetween('P4', null, 'P5')).toEqual(['P4']);
    expect(decisionStopsBetween('P2', null, 'P3')).toEqual([]);
  });
  it('labels targets by time and plain names, without phase letters', () => {
    expect(targetLabel('P6')).toBe('Kiểm kho · 16:00');
    expect(targetLabel('P7b')).toBe('Giờ vàng 19:00');
    expect(opensAt('P6')).toBe('Mở lúc 16:00 Thứ Năm');
    expect(opensAt('P1')).toBe('Mở lúc 19:00');
  });
});
