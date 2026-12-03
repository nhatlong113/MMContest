/**
 * All request/response types of API v1 used by the frontend (SYSTEM_DESIGN.md §9).
 *
 * Conventions (see API_ASSUMPTIONS.md for every field the spec leaves open):
 * - Money: integer VND (`*_vnd`). Quantities: integers.
 * - Simulated times (`sim_*`, `hold_expires_at`, `window_*`, `expires_at` of holds) are ISO 8601 strings in
 *   Asia/Ho_Chi_Minh wall time, either naive ("2026-12-10T18:00:00") or with an offset ("…+07:00").
 * - Dates are "YYYY-MM-DD".
 * - Read endpoints called inside their allowed phase but before the data exists answer
 *   200 `{ "status": "not_available_yet" }` (§9.2). Success bodies of read endpoints never carry a
 *   top-level `status` field otherwise.
 */

// ---------------------------------------------------------------------------------------------- common
export type Phase = 'P0' | 'P1' | 'P2' | 'P3' | 'P4' | 'P5' | 'P6' | 'P7' | 'P8';
export type Step = 'P7a' | 'P7b' | 'P7c';
/** Target of POST /clock/advance: a phase (P1…P8; "P7" = P7a) or an hour step of P7. */
export type AdvanceTarget = Exclude<Phase, 'P0'> | 'P7b' | 'P7c';
export type IsoDateTime = string;
export type IsoDate = string;
export type Alpha = 0.5 | 0.75 | 0.9;
export type PriceLevel = 'L80' | 'L70' | 'L60';

export interface NotAvailable {
  status: 'not_available_yet';
  message?: string | null;
}

/** Error body of every non-2xx answer (§9). */
export interface ApiErrorBody {
  status: number;
  code: ErrorCode | string;
  message: string;
  details?: ApiErrorDetails | null;
}

export interface ApiErrorDetails {
  /** Business-rule violations, all of them (§9.2 "kiểm tra tất cả"). */
  violations?: Violation[];
  /** PROPOSAL_CONFLICT */
  conflicts?: ProposalConflict[];
  /** JOB_FAILED */
  phase_reached?: Phase;
  step_reached?: Step | null;
  /** EMPTY_PLAN: what the AI understood and why every day is empty. */
  intent?: BuyerIntent;
  days?: MealPlanDay[];
  /** PRICE_CHANGED: the current price. */
  current_unit_price_vnd?: number;
  [key: string]: unknown;
}

export interface Violation {
  code: string;
  message: string;
  /** item_id / ingredient_id / field name the violation is about, when relevant. */
  ref?: string | null;
}

export type ErrorCode =
  | 'VALIDATION_ERROR'
  | 'IDEMPOTENCY_KEY_REQUIRED'
  | 'NOT_FOUND'
  | 'SESSION_NOT_FOUND'
  | 'SERVICE_STARTING'
  | 'RATE_LIMITED'
  | 'OVERLOADED'
  | 'PHASE_NOT_ALLOWED'
  | 'LOCKED'
  | 'IDEMPOTENCY_CONFLICT'
  | 'CAPACITY_EXCEEDED'
  | 'INGREDIENT_INSUFFICIENT'
  | 'PRICE_CHANGED'
  | 'OUT_OF_STOCK'
  | 'PROPOSAL_EXPIRED'
  | 'PROPOSAL_CONFLICT'
  | 'EMPTY_PLAN'
  | 'STALE_RECOMMENDATION'
  | 'OUTSIDE_PICKUP_WINDOW'
  | 'HOLD_EXPIRED'
  | 'INVALID_PICKUP_CODE'
  | 'MERCHANT_CONFIRM_REQUIRED'
  | 'INVALID_SETTINGS'
  | 'INVALID_PRICE_LEVEL'
  | 'QTY_EXCEEDS_STOCK'
  | 'OFFER_CLOSED'
  | 'HOLD_LIMIT'
  | 'DUPLICATE_DAY'
  | 'SAFETY_NOT_ATTESTED'
  | 'NEED_BELOW_MIN'
  | 'COOK_BELOW_PREORDERS'
  | 'COOK_ABOVE_CAP'
  | 'COUNT_BELOW_RESERVED'
  | 'INTERNAL_INVARIANT'
  | 'JOB_FAILED';

// ---------------------------------------------------------------------------------------------- session
/** POST /sessions and POST /sessions/reset body. `random_seed` = "Phiên với seed ngẫu nhiên". */
export interface CreateSessionRequest {
  random_seed: boolean;
}

export interface SessionResponse {
  session_id: string;
  seed: number;
  epoch: number;
}

// ---------------------------------------------------------------------------------------------- clock (§9.1)
export interface ClockNotification {
  id: string | number;
  sim_at: IsoDateTime;
  text: string;
}

export type PendingDecision =
  | { phase: 'P1'; kind: 'needs'; payload: NeedsResponse }
  | { phase: 'P4'; kind: 'cook_plan'; payload: CookPlanResponse }
  | { phase: 'P6'; kind: 'golden_hour'; payload: GhRecommendationsResponse };

export interface ClockResponse {
  phase: Phase;
  step: Step | null;
  sim_now: IsoDateTime;
  advancing: boolean;
  version: number;
  epoch: number;
  pending_decision: PendingDecision | null;
  notifications: ClockNotification[];
  /** Optional extras (displayed when present). */
  seed?: number | null;
}

export interface Approvals {
  p1?: { choice: 'groupbuy' | 'standalone'; alpha: Alpha };
  p4?: { choice: 'accept_recommendation' };
  p6?: { choice: 'accept_recommendation'; safety_attested: true } | { choice: 'no_golden_hour' };
}

export interface AdvanceRequest {
  from_phase: Phase;
  from_step: Step | null;
  target: AdvanceTarget;
  approvals?: Approvals;
}

export interface JobRun {
  name: string;
  phase: Phase;
  step?: Step | null;
  summary: string;
}

export interface AdvanceResponse {
  status: 'advanced' | 'stopped';
  stopped_at: Phase | null;
  phase: Phase;
  step: Step | null;
  sim_now: IsoDateTime;
  jobs_run: JobRun[];
  pending_decision: PendingDecision | null;
  notifications: ClockNotification[];
}

// ---------------------------------------------------------------------------------------------- merchant: items & settings (UC-M02)
export interface ItemSettings {
  item_id: string;
  list_price_vnd: number;
  preorder_price_vnd: number;
  floor_price_vnd: number;
  preorder_capacity: number;
  golden_hour_enabled: boolean;
}

export type ItemSettingsPatch = Partial<Omit<ItemSettings, 'item_id'>>;

export interface MerchantItem extends ItemSettings {
  name: string;
  description: string;
  category: string;
  tags: string[];
  is_spicy: boolean | null;
  is_vegetarian: boolean | null;
  allergens: string[] | null;
  /** BR-04, computed by the server from settings + hold_policy. */
  golden_hour_eligible: boolean;
  /** Pre-orders already received for the service day (lower bound of cap_pre, BR-07). */
  preorders_received: number;
}

export interface MerchantItemsResponse {
  merchant_id: string;
  merchant_name: string;
  daily_cook_capacity: number;
  items: MerchantItem[];
}

export interface MerchantSettings {
  merchant_id: string;
  auto_standalone_if_unconfirmed: boolean;
}

// ---------------------------------------------------------------------------------------------- merchant: natural language (H2)
export type MerchantNlContext = 'ingredient_stock' | 'afternoon_16h' | 'end_of_day';

export type UtteranceIssue =
  | 'name_unmatched'
  | 'name_ambiguous'
  | 'quantity_missing'
  | 'quantity_negative'
  | 'quantity_not_integer'
  | 'quantity_too_large'
  | 'unit_missing'
  | 'unit_mismatch'
  | 'unit_needs_size'
  | 'unit_unknown';

export interface UtteranceItem {
  raw_name: string;
  /** ingredient_id (ingredient_stock) or item_id (afternoon_16h / end_of_day). */
  matched_id: string | null;
  match_score: number | null;
  quantity: number | null;
  unit_raw: string | null;
  quantity_base: number | null;
  issue: UtteranceIssue | null;
  question: string | null;
  suggestions: string[];
}

export interface NlParseRequest {
  context: MerchantNlContext;
  text: string;
}

export interface NlParseResponse {
  items: UtteranceItem[];
  unmatched: string[];
  needs_confirmation: true;
  ai_run_id: string | null;
  fallback_used: boolean;
}

// ---------------------------------------------------------------------------------------------- merchant: ingredients (UC-M01)
export interface IngredientLot {
  lot_id: string;
  qty_remaining: number;
  received_date: IsoDate;
  expiry_date: IsoDate;
  source: 'seed' | 'groupbuy' | 'standalone' | 'manual_adjust';
}

export interface IngredientStock {
  ingredient_id: string;
  name: string;
  base_unit: 'g' | 'ml' | 'cai';
  needs_cold: boolean;
  shelf_life_days: number;
  /** Usable on-hand quantity (sum of unexpired lots), base units. */
  qty_on_hand: number;
  lots: IngredientLot[];
}

export interface IngredientRef {
  ingredient_id: string;
  name: string;
  base_unit: 'g' | 'ml' | 'cai';
  aliases: string[];
}

export interface IngredientsResponse {
  /** Ingredients used by the judge's merchant (M01), including those at 0. */
  ingredients: IngredientStock[];
  /** Picker catalogue for unmatched names. */
  catalog: IngredientRef[];
  /** Whether POST /merchant/ingredients/adjust is allowed right now (BR-23). */
  can_adjust: boolean;
}

export interface AdjustIngredientsRequest {
  items: { ingredient_id: string; qty_base: number }[];
  ai_run_id?: string | null;
}

export interface AdjustIngredientsResponse {
  adjusted: { ingredient_id: string; qty_before: number; qty_after: number }[];
  /** True at P1: needs recomputed and the previous confirmation cleared (BR-23). */
  needs_recomputed: boolean;
}

// ---------------------------------------------------------------------------------------------- merchant: group-buy (UC-M03, UC-M04)
export interface NeedLine {
  ingredient_id: string;
  name: string;
  base_unit: 'g' | 'ml' | 'cai';
  inv_usable: number;
  need_min: number;
  need_recommended: number;
  need_confirmed: number | null;
  warnings: string[];
}

export interface Participation {
  choice: 'groupbuy' | 'standalone';
  decided_by: 'merchant' | 'auto_agent' | 'auto_setting' | 'auto_obligation';
  sim_decided_at: IsoDateTime;
}

export interface NeedsData {
  cycle_id: string;
  service_date: IsoDate;
  alpha: Alpha;
  lines: NeedLine[];
  participation: Participation | null;
  /** Merchant-level non-blocking warnings (cold storage / budget), template sentences. */
  warnings: string[];
  explanations: string[];
}

export type NeedsResponse = NeedsData;

export interface ConfirmNeedsRequest {
  choice: 'groupbuy' | 'standalone';
  alpha: Alpha;
  needs?: { ingredient_id: string; need_confirmed: number }[];
}

export interface GroupbuyLine {
  ingredient_id: string;
  ingredient_name: string;
  base_unit: 'g' | 'ml' | 'cai';
  supplier_id: string;
  supplier_name: string;
  mode: 'group' | 'standalone';
  tier_no: number;
  packs: number;
  pack_size: number;
  qty_base: number;
  price_per_pack_vnd: number;
  cost_vnd: number;
}

export interface GroupbuyResult {
  cycle_id: string;
  service_date: IsoDate;
  cycle_status: 'collecting' | 'solved' | 'fallback_standalone' | 'ordered' | 'delivered';
  solver_status: string | null;
  participated: boolean;
  decided_by: Participation['decided_by'] | null;
  group_cost_vnd: number;
  standalone_cost_vnd: number;
  saving_vnd: number;
  delivery_fee_vnd: number;
  lines: GroupbuyLine[];
  explanations: string[];
}

// ---------------------------------------------------------------------------------------------- merchant: cook plan (UC-M05)
export interface CookPlanItem {
  item_id: string;
  name: string;
  locked_preorders: number;
  walk_p10: number;
  walk_p50: number;
  walk_p90: number;
  /** Editing bounds (BR-06): lunch ∈ [lunch_min, lunch_max], dinner ∈ [0, dinner_max]. */
  lunch_min: number;
  lunch_max: number;
  dinner_max: number;
  recommended_lunch_qty: number;
  recommended_dinner_qty: number;
  approved_lunch_qty: number | null;
  approved_dinner_qty: number | null;
  dinner_cooked_qty: number | null;
  expected_walk_sales: number;
  expected_gh_sales: number;
  expected_waste: number;
  expected_profit_vnd: number;
  status: 'recommended' | 'approved';
  approved_by: 'merchant' | 'auto_agent' | null;
}

export interface CookPlanData {
  service_date: IsoDate;
  plan_status: 'recommended' | 'approved';
  solver_status: string | null;
  daily_cook_capacity: number;
  items: CookPlanItem[];
  explanations: string[];
}

export type CookPlanResponse = CookPlanData;

export interface ApproveCookPlanRequest {
  items: { item_id: string; lunch_qty: number; dinner_qty: number }[];
}

// ---------------------------------------------------------------------------------------------- merchant: pickups (UC-M06)
export interface ConfirmPickupRequest {
  pickup_code: string;
}

export interface ConfirmPickupResponse {
  owner_type: 'preorder' | 'reservation_group';
  order_id: string;
  buyer_label: string;
  lines: { item_name: string; qty: number }[];
  total_vnd: number;
}

// ---------------------------------------------------------------------------------------------- merchant: stock checkpoints (UC-M07, UC-M09)
export type CheckpointContext = 'afternoon_16h' | 'end_of_day';

export interface StockExpectedItem {
  item_id: string;
  name: string;
  expected_on_hand: number;
  free_stock: number;
  open_preorders: number;
  open_gh: number;
  /** Latest report for this context, if any. */
  reported_on_hand: number | null;
}

export interface StockExpectedData {
  context: CheckpointContext;
  items: StockExpectedItem[];
  /** end_of_day: true once the day is reconciled (day_close final). */
  reconciled: boolean;
}

export interface StockCheckpointRequest {
  context: CheckpointContext;
  items: { item_id: string; reported_on_hand: number }[];
  source: 'merchant_nl' | 'merchant_form';
  ai_run_id?: string | null;
}

export interface StockCheckpointResponse {
  context: CheckpointContext;
  items: { item_id: string; expected_on_hand: number; reported_on_hand: number }[];
}

// ---------------------------------------------------------------------------------------------- merchant: golden hour (UC-M08)
export interface GhOption {
  k: number;
  price_level: PriceLevel | null;
  price_vnd: number | null;
  exp_revenue_vnd: number;
  exp_waste: number;
  exp_cannibalized: number;
}

export interface GhRecommendation {
  rec_id: string;
  seq: number;
  free_stock: number;
  recommended: { k: number; price_level: PriceLevel | null; price_vnd: number | null };
  /** Best first; includes the k = 0 option. */
  options: GhOption[];
  no_release: GhOption;
  decision: 'pending' | 'published' | 'declined' | 'superseded';
  explanations: string[];
}

export interface GhOffer {
  offer_id: string;
  rec_id: string;
  item_id: string;
  name: string;
  qty_total: number;
  qty_remaining: number;
  price_vnd: number;
  price_level: PriceLevel;
  list_price_vnd: number;
  window_start: IsoDateTime;
  window_end: IsoDateTime;
  status: 'published' | 'sold_out' | 'cancelled' | 'closed';
  held_qty: number;
  picked_up_qty: number;
}

export interface GhRecItem {
  item_id: string;
  name: string;
  list_price_vnd: number;
  floor_price_vnd: number;
  eligible: boolean;
  /** Template sentence when not eligible (BR-04), e.g. "Món đã tắt giờ vàng". */
  ineligible_reason: string | null;
  /** Allowed prices Λ (BR-02), highest first. */
  price_levels: { price_level: PriceLevel; price_vnd: number }[];
  window_end: IsoDateTime | null;
  recommendation: GhRecommendation | null;
  active_offer: GhOffer | null;
}

export interface GhRecommendationsData {
  service_date: IsoDate;
  items: GhRecItem[];
}

export type GhRecommendationsResponse = GhRecommendationsData;

export interface PublishOfferRequest {
  rec_id: string;
  qty_total: number;
  price_vnd: number;
  safety_attested: boolean;
}

export interface DeclineResponse {
  rec_id: string;
  decision: 'declined';
}

export interface GhOffersData {
  offers: GhOffer[];
}

// ---------------------------------------------------------------------------------------------- merchant: day summary (UC-M09, §10.6)
export interface DaySummaryItem {
  item_id: string;
  name: string;
  cooked_lunch: number;
  cooked_dinner: number;
  preorder_picked: number;
  no_show: number;
  walk_in_sold: number;
  gh_sold: number;
  gh_switched: number;
  discarded_lunch: number;
  discarded_dinner: number;
  discarded: number;
  revenue_preorder_vnd: number;
  revenue_walk_in_vnd: number;
  revenue_gh_vnd: number;
  ingredient_cost_vnd: number;
  gross_profit_vnd: number;
  walk_in_lost: number;
  baseline_discarded: number;
  baseline_gross_profit_vnd: number;
  baseline_walk_in_lost: number;
  baseline_ingredient_cost_vnd: number;
}

export interface NorthStar {
  /** baseline_discarded − discarded (one simulated day). */
  portions_saved: number;
  discarded: number;
  baseline_discarded: number;
  walk_in_lost: number;
  baseline_walk_in_lost: number;
  gross_profit_vnd: number;
  baseline_gross_profit_vnd: number;
}

export interface DaySummaryData {
  service_date: IsoDate;
  close_status: 'provisional' | 'final';
  north_star: NorthStar;
  totals: Omit<DaySummaryItem, 'item_id' | 'name'>;
  items: DaySummaryItem[];
  groupbuy_saving_vnd: number;
  /** discarded / cooked, 0..1, null when nothing cooked. */
  discard_rate: number | null;
  /** gh_switched / gh_sold, 0..1, null when no golden-hour sale. */
  channel_switch_rate: number | null;
  ingredient_waste_vnd: number;
  explanations: string[];
}

// ---------------------------------------------------------------------------------------------- buyer: intent (H1)
export type BuyerScreen = 'meal_plan' | 'same_day' | 'golden_hour';
export type Weekday = 'mon' | 'tue' | 'wed' | 'thu' | 'fri';
export type AllergenId = 'dau_phong' | 'hai_san' | 'sua' | 'trung' | 'gluten' | 'dau_nanh';

export interface BuyerIntent {
  people: number | null;
  budget_total_vnd: number | null;
  budget_per_meal_vnd: number | null;
  days: Weekday[] | null;
  must: { not_spicy: boolean | null; vegetarian: boolean | null; exclude_allergens: AllergenId[] };
  prefer: { keywords: string[]; categories: string[]; near: boolean };
  avoid_keywords: string[];
  variety: 'no_repeat_plan' | null;
  missing_fields: string[];
  clarification_question: string | null;
  needs_clarification: boolean;
}

/** Shared head of every response that ran H1. */
export interface IntentEnvelope {
  intent: BuyerIntent;
  needs_clarification: boolean;
  clarification_question: string | null;
  fallback_used: boolean;
  ai_run_id: string | null;
  /** Template notes such as "Không giới hạn ngân sách vì bạn chưa nói". */
  notes: string[];
}

export interface IntentRequest {
  screen: BuyerScreen;
  text: string;
}

export type IntentResponse = IntentEnvelope;

/** Body of the AI search/propose endpoints: `{text}` or `{text, intent}` when the judge edited the intent. */
export interface TextWithIntent {
  text: string;
  intent?: BuyerIntent;
}

// ---------------------------------------------------------------------------------------------- buyer: meal plan (UC-B01, UC-B02)
export interface MealPlanDay {
  date: IsoDate;
  item_id: string | null;
  item_name: string | null;
  merchant_id: string | null;
  merchant_name: string | null;
  price_vnd: number | null;
  list_price_vnd: number | null;
  reasons: string[];
  empty_reason: string | null;
}

export interface MealPlanProposal {
  proposal_id: string;
  budget_per_meal_vnd: number;
  days: MealPlanDay[];
  total_vnd: number;
  relaxations: string[];
}

export interface ProposeMealPlanResponse extends IntentEnvelope {
  /** null when clarification is needed. */
  proposal: MealPlanProposal | null;
}

export interface ConfirmMealPlanRequest {
  proposal_id: string;
}

export interface ProposalConflict {
  date: IsoDate;
  reason: 'price_changed' | 'capacity_full' | 'locked' | 'duplicate_day';
}

export interface ConfirmMealPlanResponse {
  plan_id: string;
  preorders: BuyerPreorder[];
  total_vnd: number;
}

export interface ModifyPreorderRequest {
  item_id: string;
  expected_unit_price_vnd: number;
}

export interface PreorderAlternative {
  item_id: string;
  item_name: string;
  merchant_id: string;
  merchant_name: string;
  preorder_price_vnd: number;
  list_price_vnd: number;
  remaining_capacity: number;
}

export interface AlternativesData {
  preorder_id: string;
  service_date: IsoDate;
  alternatives: PreorderAlternative[];
}

// ---------------------------------------------------------------------------------------------- buyer: same day (UC-B03)
export interface SameDayResult {
  item_id: string;
  item_name: string;
  merchant_id: string;
  merchant_name: string;
  walk_distance_m: number;
  preorder_price_vnd: number;
  list_price_vnd: number;
  remaining_capacity: number;
  score: number;
  reasons: string[];
}

export interface SameDaySearchResponse extends IntentEnvelope {
  service_date: IsoDate;
  results: SameDayResult[];
  no_match: boolean;
  /** Template sentences: which constraint excluded everything and how to relax it. */
  no_match_reasons: string[];
}

export interface CreatePreorderRequest {
  item_id: string;
  expected_unit_price_vnd: number;
}

// ---------------------------------------------------------------------------------------------- buyer: golden hour (UC-B04, UC-B05)
export interface ComboLine {
  offer_id: string;
  item_id: string;
  item_name: string;
  qty: number;
  unit_price_vnd: number;
  list_price_vnd: number;
}

export interface GhCombo {
  merchant_id: string;
  merchant_name: string;
  walk_distance_m: number;
  /** Cooking time of the dinner batch, shown as "nấu lúc 16:00". */
  cooked_at: IsoDateTime;
  window_end: IsoDateTime;
  lines: ComboLine[];
  total_vnd: number;
  list_total_vnd: number;
  saving_vnd: number;
  score: number;
  reasons: string[];
}

export interface GhSearchResponse extends IntentEnvelope {
  combos: GhCombo[];
  no_match: boolean;
  no_match_reasons: string[];
}

export interface CreateReservationRequest {
  lines: { offer_id: string; qty: number; expected_unit_price_vnd: number }[];
}

// ---------------------------------------------------------------------------------------------- buyer: orders (UC-B06)
export type PreorderStatus = 'held' | 'locked' | 'picked_up' | 'no_show' | 'cancelled';
export type ReservationStatus = 'held' | 'picked_up' | 'expired' | 'cancelled';

export interface BuyerPreorder {
  preorder_id: string;
  service_date: IsoDate;
  item_id: string;
  item_name: string;
  merchant_id: string;
  merchant_name: string;
  /** True when the order is at the judge's own merchant (M01): pickup must be confirmed in the merchant role. */
  is_judge_merchant: boolean;
  qty: number;
  unit_price_vnd: number;
  list_price_vnd: number;
  source: 'meal_plan' | 'same_day' | 'seed';
  status: PreorderStatus;
  pickup_code: string;
  picked_up_by: 'merchant' | 'auto_agent' | null;
  /** Simulated time at which the pre-order locks (service_date − 1 day, 19:00). */
  lock_at: IsoDateTime;
  /** sim_now < lock_at and status = held (UC-B02). */
  can_modify: boolean;
  payment_status: 'simulated_paid';
}

export interface ReservationLine {
  offer_id: string;
  item_id: string;
  item_name: string;
  qty: number;
  unit_price_vnd: number;
  list_price_vnd: number;
}

export interface BuyerReservation {
  group_id: string;
  merchant_id: string;
  merchant_name: string;
  is_judge_merchant: boolean;
  status: ReservationStatus;
  pickup_code: string;
  hold_expires_at: IsoDateTime;
  total_vnd: number;
  list_total_vnd: number;
  payment_status: 'simulated_paid' | 'simulated_refunded';
  picked_up_by: 'merchant' | 'auto_agent' | null;
  lines: ReservationLine[];
}

export interface BuyerOrdersResponse {
  preorders: BuyerPreorder[];
  reservations: BuyerReservation[];
}

export interface BuyerImpactResponse {
  /** Σ (list price − paid) × qty over picked-up / active orders (simulated payments). */
  saving_vnd: number;
  /** Golden-hour portions bought and picked up ("đã cứu"). */
  gh_portions_rescued: number;
  preorders_count: number;
  reservations_count: number;
}

export interface SelfPickupResponse {
  order_id: string;
  owner_type: 'preorder' | 'reservation_group';
  picked_up_by: 'auto_agent';
}
