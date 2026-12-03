/**
 * Display rule of the North Star card (SYSTEM_DESIGN.md §1.4, §10.6, §11).
 * "Giảm lãng phí" is announced only when BOTH guard metrics hold: walk-in customers lost are not higher
 * and gross profit is not lower than the usual way. Only compares numbers returned by the server.
 */
import type { NorthStar } from '../api/types';

export type NorthStarVerdict =
  | { kind: 'reduced'; label: string }
  | { kind: 'undercooked'; label: string }
  | { kind: 'profit_lower'; label: string }
  | { kind: 'not_reduced'; label: string };

export const UNDERCOOK_WARNING = 'giảm lãng phí do nấu ít, làm mất khách';

export function northStarVerdict(ns: NorthStar): NorthStarVerdict {
  const lostMore = ns.walk_in_lost > ns.baseline_walk_in_lost;
  const profitLower = ns.gross_profit_vnd < ns.baseline_gross_profit_vnd;
  if (lostMore) {
    return ns.portions_saved > 0
      ? { kind: 'undercooked', label: `Cảnh báo: ${UNDERCOOK_WARNING}` }
      : { kind: 'undercooked', label: 'Cảnh báo: số khách vãng lai bị lỡ cao hơn cách làm thông thường' };
  }
  if (profitLower) {
    return {
      kind: 'profit_lower',
      label: 'Chưa công bố "giảm lãng phí": lãi gộp thấp hơn cách làm thông thường',
    };
  }
  if (ns.portions_saved > 0) return { kind: 'reduced', label: 'Giảm lãng phí (mô phỏng)' };
  return { kind: 'not_reduced', label: 'Chưa giảm được lãng phí so với cách làm thông thường' };
}
