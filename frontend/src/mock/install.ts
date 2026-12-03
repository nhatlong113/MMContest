/**
 * DEV-ONLY in-memory API (`npm run dev:mock`). Never bundled in production (guarded by `__MOCK__`).
 * Numbers here are hard-coded placeholders for checking layouts, NOT outputs of the real AI.
 * `?mock_phase=P6` (or P7b…) on any URL jumps the mock clock for quick screen checks.
 */
import type { ClockResponse, Phase, Step } from '../api/types';

const ORDER: [Phase, Step | null, string][] = [
  ['P0', null, '2026-12-09T18:00:00'],
  ['P1', null, '2026-12-09T19:00:00'],
  ['P2', null, '2026-12-09T20:00:00'],
  ['P3', null, '2026-12-10T06:00:00'],
  ['P4', null, '2026-12-10T10:00:00'],
  ['P5', null, '2026-12-10T12:00:00'],
  ['P6', null, '2026-12-10T16:00:00'],
  ['P7', 'P7a', '2026-12-10T18:00:00'],
  ['P7', 'P7b', '2026-12-10T19:00:00'],
  ['P7', 'P7c', '2026-12-10T20:00:00'],
  ['P8', null, '2026-12-10T21:00:00'],
];

interface S {
  pos: number;
  version: number;
  epoch: number;
  decided: Record<string, boolean>;
  session: boolean;
}

const KEY = 'smartmarket.mock';
function load(): S {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? 'null') as S | null;
    if (v) return v;
  } catch {
    /* ignore */
  }
  return { pos: 0, version: 1, epoch: 1, decided: {}, session: false };
}
let s = load();
const save = () => localStorage.setItem(KEY, JSON.stringify(s));

const ITEMS = [
  { item_id: 'I0101', name: 'Cơm tấm sườn', p: 35000 },
  { item_id: 'I0102', name: 'Cơm tấm bì chả', p: 32000 },
  { item_id: 'I0103', name: 'Cơm sườn trứng', p: 40000 },
  { item_id: 'I0104', name: 'Cơm gà xối mỡ', p: 38000 },
  { item_id: 'I0105', name: 'Canh chua cá', p: 30000 },
];
const fl = (x: number) => Math.floor(x / 1000) * 1000;
const phase = () => ORDER[s.pos] as [Phase, Step | null, string];

function needs() {
  return {
    cycle_id: 'c1',
    service_date: '2026-12-10',
    alpha: 0.75,
    participation: s.decided.P1 ? { choice: 'groupbuy', decided_by: 'merchant', sim_decided_at: '2026-12-09T19:00:00' } : null,
    lines: [
      { ingredient_id: 'G01', name: 'Sườn heo', base_unit: 'g', inv_usable: 2000, need_min: 3000, need_recommended: 6500, need_confirmed: null, warnings: [] },
      { ingredient_id: 'G02', name: 'Gạo tấm', base_unit: 'g', inv_usable: 5000, need_min: 0, need_recommended: 4000, need_confirmed: null, warnings: [] },
      { ingredient_id: 'G03', name: 'Trứng gà', base_unit: 'cai', inv_usable: 30, need_min: 0, need_recommended: 20, need_confirmed: null, warnings: [] },
    ],
    warnings: [],
    explanations: ['(mock) Câu giải thích mẫu do server trả về.'],
  };
}
function cookPlan() {
  return {
    service_date: '2026-12-10',
    plan_status: s.decided.P4 ? 'approved' : 'recommended',
    solver_status: 'OPTIMAL',
    daily_cook_capacity: 150,
    explanations: [],
    items: ITEMS.map((it, i) => ({
      item_id: it.item_id,
      name: it.name,
      locked_preorders: 6 + i,
      walk_p10: 8,
      walk_p50: 14,
      walk_p90: 20,
      lunch_min: 6 + i,
      lunch_max: 6 + i + 12,
      dinner_max: 8,
      recommended_lunch_qty: 14 + i,
      recommended_dinner_qty: 5,
      approved_lunch_qty: s.decided.P4 ? 14 + i : null,
      approved_dinner_qty: s.decided.P4 ? 5 : null,
      dinner_cooked_qty: null,
      expected_walk_sales: 12,
      expected_gh_sales: 2,
      expected_waste: 1,
      expected_profit_vnd: 250000,
      status: s.decided.P4 ? 'approved' : 'recommended',
      approved_by: s.decided.P4 ? 'merchant' : null,
    })),
  };
}
function ghRecs() {
  return {
    service_date: '2026-12-10',
    items: ITEMS.map((it, i) => {
      const levels = [
        { price_level: 'L80', price_vnd: fl(it.p * 0.8) },
        { price_level: 'L70', price_vnd: fl(it.p * 0.7) },
        { price_level: 'L60', price_vnd: fl(it.p * 0.6) },
      ];
      const opt = (k: number, l: (typeof levels)[number] | null) => ({
        k,
        price_level: l?.price_level ?? null,
        price_vnd: l?.price_vnd ?? null,
        exp_revenue_vnd: 60000 + k * 20000,
        exp_waste: Math.max(0, 4 - k),
        exp_cannibalized: k > 0 ? 1 : 0,
      });
      return {
        item_id: it.item_id,
        name: it.name,
        list_price_vnd: it.p,
        floor_price_vnd: fl(it.p * 0.6),
        eligible: i !== 4,
        ineligible_reason: i === 4 ? '(mock) Món đã tắt giờ vàng.' : null,
        price_levels: levels,
        window_end: '2026-12-10T21:00:00',
        recommendation:
          i === 4
            ? null
            : {
                rec_id: `r${i}`,
                seq: 1,
                free_stock: 6,
                recommended: { k: 3, price_level: 'L70', price_vnd: levels[1]?.price_vnd ?? 0 },
                options: [opt(3, levels[1] ?? null), opt(4, levels[2] ?? null), opt(2, levels[0] ?? null), opt(0, null)],
                no_release: opt(0, null),
                decision: s.decided.P6 ? 'published' : 'pending',
                explanations: [],
              },
        active_offer: null,
      };
    }),
  };
}

function clock(): ClockResponse {
  const [p, st, t] = phase();
  const pend =
    p === 'P1' && !s.decided.P1
      ? { phase: 'P1' as const, kind: 'needs' as const, payload: needs() }
      : p === 'P4' && !s.decided.P4
        ? { phase: 'P4' as const, kind: 'cook_plan' as const, payload: cookPlan() }
        : p === 'P6' && !s.decided.P6
          ? { phase: 'P6' as const, kind: 'golden_hour' as const, payload: ghRecs() }
          : null;
  return {
    phase: p,
    step: st,
    sim_now: t,
    advancing: false,
    version: s.version,
    epoch: s.epoch,
    pending_decision: pend as ClockResponse['pending_decision'],
    notifications: ORDER.slice(1, s.pos + 1).map((o, i) => ({ id: i, sim_at: o[2], text: `(mock) Đã chạy việc tự động của ${o[1] ?? o[0]}.` })),
  };
}

const orders = () => ({
  preorders: [
    {
      preorder_id: 'po1', service_date: '2026-12-10', item_id: 'I0201', item_name: 'Bún bò', merchant_id: 'M02', merchant_name: 'Bún Bò Dì Tư (giả lập)',
      is_judge_merchant: false, qty: 1, unit_price_vnd: 36000, list_price_vnd: 40000, source: 'meal_plan', status: s.pos >= 1 ? 'locked' : 'held',
      pickup_code: 'K7M2QX', picked_up_by: null, lock_at: '2026-12-09T19:00:00', can_modify: s.pos < 1, payment_status: 'simulated_paid',
    },
  ],
  reservations:
    s.pos >= 7
      ? [{
          group_id: 'g1', merchant_id: 'M01', merchant_name: 'Cơm Tấm Cô Ba (giả lập)', is_judge_merchant: true, status: 'held', pickup_code: 'P3RT9A',
          hold_expires_at: '2026-12-10T18:30:00', total_vnd: 48000, list_total_vnd: 70000, payment_status: 'simulated_paid', picked_up_by: null,
          lines: [{ offer_id: 'o1', item_id: 'I0101', item_name: 'Cơm tấm sườn', qty: 2, unit_price_vnd: 24000, list_price_vnd: 35000 }],
        }]
      : [],
});

const intentEnv = {
  intent: {
    people: 2, budget_total_vnd: 80000, budget_per_meal_vnd: 35000, days: null,
    must: { not_spicy: true, vegetarian: null, exclude_allergens: [] }, prefer: { keywords: ['cơm'], categories: [], near: true },
    avoid_keywords: [], variety: 'no_repeat_plan', missing_fields: [], clarification_question: null, needs_clarification: false,
  },
  needs_clarification: false, clarification_question: null, fallback_used: true, ai_run_id: 'ai1', notes: [],
};

function route(method: string, path: string, body: Record<string, unknown>): [number, unknown] {
  const [p] = phase();
  if (path === '/ready') return [200, { ok: true }];
  if (path === '/sessions' || path === '/sessions/reset') {
    s = { pos: 0, version: 1, epoch: s.epoch + 1, decided: {}, session: true };
    return [200, { session_id: 'mock', seed: 42, epoch: s.epoch }];
  }
  if (!s.session) return [401, { status: 401, code: 'SESSION_NOT_FOUND', message: 'no session', details: null }];
  if (path === '/clock') return [200, clock()];
  if (path === '/clock/advance') {
    const pend = clock().pending_decision;
    if (pend) return [200, { status: 'stopped', stopped_at: p, ...pick(), jobs_run: [], pending_decision: pend, notifications: [] }];
    s.pos = Math.min(s.pos + 1, ORDER.length - 1);
    s.version += 1;
    const c = clock();
    return [200, { status: c.pending_decision ? 'stopped' : 'advanced', stopped_at: c.pending_decision ? c.phase : null, ...pick(), jobs_run: [{ name: 'x', phase: c.phase, summary: '(mock) đã chạy' }], pending_decision: c.pending_decision, notifications: [] }];
  }
  if (method !== 'GET') s.version += 1;
  if (path === '/merchant/groupbuy/needs/confirm') { s.decided.P1 = true; return [200, needs()]; }
  if (path === '/merchant/cook-plan/approve') { s.decided.P4 = true; return [200, cookPlan()]; }
  if (path.startsWith('/merchant/golden-hour/offers') && method === 'POST') { s.decided.P6 = true; return [200, {}]; }
  if (path.includes('/decline')) { s.decided.P6 = true; return [200, { decision: 'declined' }]; }
  if (path.startsWith('/merchant/groupbuy/needs')) return [200, needs()];
  if (path === '/merchant/cook-plan') return [200, cookPlan()];
  if (path === '/merchant/golden-hour/recommendations') return [200, ghRecs()];
  if (path === '/merchant/golden-hour/offers') return [200, { offers: [] }];
  if (path === '/merchant/ingredients')
    return [200, {
      can_adjust: p === 'P0' || p === 'P1',
      ingredients: needs().lines.map((l) => ({ ingredient_id: l.ingredient_id, name: l.name, base_unit: l.base_unit, needs_cold: l.ingredient_id === 'G01', shelf_life_days: 2, qty_on_hand: l.inv_usable, lots: [{ lot_id: l.ingredient_id, qty_remaining: l.inv_usable, received_date: '2026-12-08', expiry_date: '2026-12-10', source: 'seed' }] })),
      catalog: needs().lines.map((l) => ({ ingredient_id: l.ingredient_id, name: l.name, base_unit: l.base_unit, aliases: [] })),
    }];
  if (path === '/merchant/nl/parse')
    return [200, { items: [{ raw_name: 'sườn', matched_id: body.context === 'ingredient_stock' ? 'G01' : 'I0101', match_score: 1, quantity: 2, unit_raw: 'ký', quantity_base: body.context === 'ingredient_stock' ? 2000 : 14, issue: null, question: null, suggestions: [] }, { raw_name: 'mắm', matched_id: null, match_score: null, quantity: 1, unit_raw: 'chai', quantity_base: null, issue: 'name_unmatched', question: null, suggestions: [] }], unmatched: ['xyz'], needs_confirmation: true, ai_run_id: 'ai2', fallback_used: false }];
  if (path === '/merchant/ingredients/adjust') return [200, { adjusted: [], needs_recomputed: p === 'P1' }];
  if (path === '/merchant/groupbuy/result')
    return [200, { cycle_id: 'c1', service_date: '2026-12-10', cycle_status: 'solved', solver_status: 'OPTIMAL', participated: true, decided_by: 'merchant', group_cost_vnd: 820000, standalone_cost_vnd: 960000, saving_vnd: 140000, delivery_fee_vnd: 20000, explanations: ['(mock) Sườn heo: gom đạt bậc 2.'], lines: [{ ingredient_id: 'G01', ingredient_name: 'Sườn heo', base_unit: 'g', supplier_id: 'S01', supplier_name: 'Đầu mối thịt (giả lập)', mode: 'group', tier_no: 2, packs: 7, pack_size: 1000, qty_base: 7000, price_per_pack_vnd: 110000, cost_vnd: 770000 }] }];
  if (path === '/merchant/items')
    return [200, { merchant_id: 'M01', merchant_name: 'Cơm Tấm Cô Ba', daily_cook_capacity: 150, items: ITEMS.map((it) => ({ item_id: it.item_id, name: it.name, description: '(mock)', category: 'com', tags: [], is_spicy: false, is_vegetarian: false, allergens: [], list_price_vnd: it.p, preorder_price_vnd: fl(it.p * 0.9), floor_price_vnd: fl(it.p * 0.6), preorder_capacity: 15, golden_hour_enabled: true, golden_hour_eligible: true, preorders_received: 4 })) }];
  if (path === '/merchant/settings') return [200, { merchant_id: 'M01', auto_standalone_if_unconfirmed: false }];
  if (path === '/merchant/stock-expected')
    return [200, { context: p === 'P8' ? 'end_of_day' : 'afternoon_16h', reconciled: false, items: ITEMS.map((it) => ({ item_id: it.item_id, name: it.name, expected_on_hand: 6, free_stock: 6, open_preorders: 0, open_gh: 0, reported_on_hand: null })) }];
  if (path === '/merchant/day-summary') {
    const row = { cooked_lunch: 20, cooked_dinner: 6, preorder_picked: 8, no_show: 1, walk_in_sold: 14, gh_sold: 3, gh_switched: 1, discarded_lunch: 1, discarded_dinner: 1, discarded: 2, revenue_preorder_vnd: 280000, revenue_walk_in_vnd: 490000, revenue_gh_vnd: 72000, ingredient_cost_vnd: 420000, gross_profit_vnd: 422000, walk_in_lost: 2, baseline_discarded: 7, baseline_gross_profit_vnd: 380000, baseline_walk_in_lost: 1, baseline_ingredient_cost_vnd: 470000 };
    return [200, { service_date: '2026-12-10', close_status: 'provisional', north_star: { portions_saved: 25, discarded: 10, baseline_discarded: 35, walk_in_lost: 10, baseline_walk_in_lost: 5, gross_profit_vnd: 2110000, baseline_gross_profit_vnd: 1900000 }, totals: row, items: ITEMS.map((it) => ({ item_id: it.item_id, name: it.name, ...row })), groupbuy_saving_vnd: 140000, discard_rate: 0.077, channel_switch_rate: 0.33, ingredient_waste_vnd: 0, explanations: [] }];
  }
  if (path === '/merchant/pickups/confirm') return [200, { owner_type: 'reservation_group', order_id: String(body.pickup_code), buyer_label: 'Minh', lines: [{ item_name: 'Cơm tấm sườn', qty: 2 }], total_vnd: 48000 }];
  if (path === '/buyer/orders') return [200, orders()];
  if (path === '/buyer/impact') return [200, { saving_vnd: 26000, gh_portions_rescued: 2, preorders_count: 1, reservations_count: 1 }];
  if (path === '/buyer/meal-plans/propose')
    return [200, { ...intentEnv, proposal: { proposal_id: 'pp1', budget_per_meal_vnd: 35000, total_vnd: 99000, relaxations: [], days: [
      { date: '2026-12-10', item_id: null, item_name: null, merchant_id: null, merchant_name: null, price_vnd: null, list_price_vnd: null, reasons: [], empty_reason: '(mock) Đã qua giờ khóa.' },
      { date: '2026-12-11', item_id: 'I0101', item_name: 'Cơm tấm sườn', merchant_id: 'M01', merchant_name: 'Cơm Tấm Cô Ba', price_vnd: 31000, list_price_vnd: 35000, reasons: ['Vừa ngân sách: 31.000đ ≤ 35.000đ/suất'], empty_reason: null },
      { date: '2026-12-14', item_id: 'I0201', item_name: 'Bún bò', merchant_id: 'M02', merchant_name: 'Bún Bò Dì Tư', price_vnd: 34000, list_price_vnd: 38000, reasons: ['Không cay (quán đã xác nhận)'], empty_reason: null },
    ] } }];
  if (path === '/buyer/meal-plans') return [200, { plan_id: 'pl1', preorders: [], total_vnd: 65000 }];
  if (path === '/buyer/same-day/search')
    return [200, { ...intentEnv, service_date: '2026-12-10', no_match: false, no_match_reasons: [], results: [{ item_id: 'I0101', item_name: 'Cơm tấm sườn', merchant_id: 'M01', merchant_name: 'Cơm Tấm Cô Ba', walk_distance_m: 200, preorder_price_vnd: 31000, list_price_vnd: 35000, remaining_capacity: 4, score: 0.8, reasons: ['Gần bạn: 200 m'] }] }];
  if (path === '/buyer/golden-hour/search')
    return [200, { ...intentEnv, no_match: false, no_match_reasons: [], combos: [{ merchant_id: 'M01', merchant_name: 'Cơm Tấm Cô Ba', walk_distance_m: 200, cooked_at: '2026-12-10T16:00:00', window_end: '2026-12-10T21:00:00', total_vnd: 48000, list_total_vnd: 70000, saving_vnd: 22000, score: 0.9, reasons: ['Tiết kiệm 22.000đ so với giá thường'], lines: [{ offer_id: 'o1', item_id: 'I0101', item_name: 'Cơm tấm sườn', qty: 2, unit_price_vnd: 24000, list_price_vnd: 35000 }] }] }];
  if (path === '/buyer/reservations') return [200, orders().reservations[0] ?? { pickup_code: 'P3RT9A', merchant_name: 'Cơm Tấm Cô Ba' }];
  return [200, {}];
}
const pick = () => {
  const [ph, st, t] = phase();
  return { phase: ph, step: st, sim_now: t };
};

export function installMock(): void {
  const jump = new URLSearchParams(window.location.search).get('mock_phase');
  if (jump) {
    const idx = ORDER.findIndex((o) => (o[1] ?? o[0]) === jump || o[0] === jump);
    if (idx >= 0) s = { ...s, pos: idx, session: true, decided: {}, version: s.version + 1 };
    save();
  }
  const real = window.fetch.bind(window);
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    const u = new URL(url, window.location.origin);
    if (!u.pathname.startsWith('/api/v1')) return real(input, init);
    const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
    const [status, data] = route(init?.method ?? 'GET', u.pathname.slice(7), body);
    save();
    await new Promise((r) => setTimeout(r, 150));
    return new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } });
  };
}
