import { describe, expect, it } from 'vitest';
import type { NorthStar } from '../api/types';
import { UNDERCOOK_WARNING, northStarVerdict } from './northStar';

const base: NorthStar = {
  portions_saved: 12,
  discarded: 3,
  baseline_discarded: 15,
  walk_in_lost: 2,
  baseline_walk_in_lost: 2,
  gross_profit_vnd: 1_000_000,
  baseline_gross_profit_vnd: 900_000,
};

describe('northStarVerdict', () => {
  it('announces reduced waste only when both guards hold', () => {
    expect(northStarVerdict(base).kind).toBe('reduced');
  });
  it('replaces the badge with the §11 warning when more walk-ins are lost', () => {
    const v = northStarVerdict({ ...base, walk_in_lost: 5 });
    expect(v.kind).toBe('undercooked');
    expect(v.label).toContain(UNDERCOOK_WARNING);
  });
  it('does not announce reduced waste when gross profit is lower', () => {
    expect(northStarVerdict({ ...base, gross_profit_vnd: 800_000 }).kind).toBe('profit_lower');
  });
  it('reports no reduction when nothing was saved', () => {
    expect(northStarVerdict({ ...base, portions_saved: 0 }).kind).toBe('not_reduced');
  });
});
