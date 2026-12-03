import type { BuyerIntent, IntentEnvelope } from '../api/types';
import { formatMoney } from '../lib/format';
import { Alert, Badge, FallbackTag } from './ui';

const DAY_VI: Record<string, string> = { mon: 'Thứ 2', tue: 'Thứ 3', wed: 'Thứ 4', thu: 'Thứ 5', fri: 'Thứ 6' };
const ALLERGEN_VI: Record<string, string> = {
  dau_phong: 'đậu phộng',
  hai_san: 'hải sản',
  sua: 'sữa',
  trung: 'trứng',
  gluten: 'gluten',
  dau_nanh: 'đậu nành',
};

export function intentChips(i: BuyerIntent): string[] {
  const out: string[] = [];
  if (i.people !== null) out.push(`${i.people} người`);
  if (i.budget_total_vnd !== null) out.push(`Ngân sách tổng ${formatMoney(i.budget_total_vnd)}`);
  if (i.budget_per_meal_vnd !== null) out.push(`${formatMoney(i.budget_per_meal_vnd)}/bữa`);
  if (i.days) out.push(`Ngày: ${i.days.map((d) => DAY_VI[d] ?? d).join(', ')}`);
  if (i.must.not_spicy) out.push('Không cay');
  if (i.must.vegetarian) out.push('Món chay');
  if (i.must.exclude_allergens.length) out.push(`Tránh dị ứng: ${i.must.exclude_allergens.map((a) => ALLERGEN_VI[a] ?? a).join(', ')}`);
  if (i.prefer.keywords.length) out.push(`Thích: ${i.prefer.keywords.join(', ')}`);
  if (i.prefer.categories.length) out.push(`Loại: ${i.prefer.categories.join(', ')}`);
  if (i.prefer.near) out.push('Gần (≤ 300 m)');
  if (i.avoid_keywords.length) out.push(`Tránh: ${i.avoid_keywords.join(', ')}`);
  if (i.variety === 'no_repeat_plan') out.push('Không lặp món');
  return out;
}

/** "Hệ thống hiểu": the structured intent returned by H1, shown as chips + clarification question. */
export function IntentView({ env }: { env: IntentEnvelope }) {
  const chips = intentChips(env.intent);
  return (
    <div className="space-y-2" aria-live="polite">
      <div className="flex flex-wrap items-center gap-1">
        <span className="text-sm font-medium">Hệ thống hiểu:</span>
        {chips.length === 0 ? <span className="text-sm text-ink-mute">(chưa có tiêu chí)</span> : chips.map((c) => <Badge key={c} tone="brand">{c}</Badge>)}
        <FallbackTag show={env.fallback_used} />
      </div>
      {env.notes.length > 0 && (
        <ul className="list-disc pl-5 text-xs text-ink-mute">
          {env.notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      )}
      {env.needs_clarification && env.clarification_question && <Alert tone="warn" title="Cần bạn nói rõ thêm">{env.clarification_question}</Alert>}
    </div>
  );
}
