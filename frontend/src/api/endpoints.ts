/** Typed wrappers of every API v1 endpoint used by the UI (paths exactly as in SYSTEM_DESIGN.md §9). */
import { get, post, request, write } from './client';
import type {
  AdjustIngredientsRequest,
  AdjustIngredientsResponse,
  AdvanceRequest,
  AdvanceResponse,
  AlternativesData,
  Alpha,
  ApproveCookPlanRequest,
  BuyerImpactResponse,
  BuyerOrdersResponse,
  BuyerPreorder,
  BuyerReservation,
  ClockResponse,
  ConfirmMealPlanResponse,
  ConfirmNeedsRequest,
  ConfirmPickupResponse,
  CookPlanData,
  CreatePreorderRequest,
  CreateReservationRequest,
  CreateSessionRequest,
  DaySummaryData,
  DeclineResponse,
  GhOffer,
  GhOffersData,
  GhRecommendationsData,
  GhSearchResponse,
  GroupbuyResult,
  IngredientsResponse,
  IntentRequest,
  IntentResponse,
  ItemSettings,
  ItemSettingsPatch,
  MerchantItemsResponse,
  MerchantSettings,
  ModifyPreorderRequest,
  NeedsData,
  NlParseRequest,
  NlParseResponse,
  NotAvailable,
  ProposeMealPlanResponse,
  PublishOfferRequest,
  SameDaySearchResponse,
  SelfPickupResponse,
  SessionResponse,
  StockCheckpointRequest,
  StockCheckpointResponse,
  StockExpectedData,
  TextWithIntent,
} from './types';

const ADVANCE_TIMEOUT_MS = 120_000; // solvers may run while the clock advances
const AI_TIMEOUT_MS = 45_000;

const enc = encodeURIComponent;

export const api = {
  // ------------------------------------------------------------------ system / session / clock
  ready: () => request<unknown>('/ready', { method: 'GET', timeoutMs: 10_000 }),
  createSession: (body: CreateSessionRequest) =>
    write<SessionResponse>(`session.create:${body.random_seed ? 'random' : 'default'}`, 'POST', '/sessions', body),
  resetSession: (body: CreateSessionRequest) => write<SessionResponse>('session.reset', 'POST', '/sessions/reset', body),
  clock: (signal?: AbortSignal) => get<ClockResponse>('/clock', signal),
  advance: (body: AdvanceRequest) =>
    write<AdvanceResponse>('clock.advance', 'POST', '/clock/advance', body, { timeoutMs: ADVANCE_TIMEOUT_MS }),

  // ------------------------------------------------------------------ merchant
  nlParse: (body: NlParseRequest) => post<NlParseResponse>('/merchant/nl/parse', body, { timeoutMs: AI_TIMEOUT_MS }),
  ingredients: (signal?: AbortSignal) => get<IngredientsResponse>('/merchant/ingredients', signal),
  adjustIngredients: (body: AdjustIngredientsRequest) =>
    write<AdjustIngredientsResponse>('merchant.ingredients.adjust', 'POST', '/merchant/ingredients/adjust', body),
  items: (signal?: AbortSignal) => get<MerchantItemsResponse>('/merchant/items', signal),
  itemSettings: (itemId: string, signal?: AbortSignal) => get<ItemSettings>(`/merchant/items/${enc(itemId)}/settings`, signal),
  patchItemSettings: (itemId: string, body: ItemSettingsPatch) =>
    write<ItemSettings>(`merchant.item.settings:${itemId}`, 'PATCH', `/merchant/items/${enc(itemId)}/settings`, body),
  merchantSettings: (signal?: AbortSignal) => get<MerchantSettings>('/merchant/settings', signal),
  patchMerchantSettings: (body: Pick<MerchantSettings, 'auto_standalone_if_unconfirmed'>) =>
    write<MerchantSettings>('merchant.settings', 'PATCH', '/merchant/settings', body),
  needs: (alpha: Alpha, signal?: AbortSignal) =>
    get<NeedsData | NotAvailable>(`/merchant/groupbuy/needs?alpha=${alpha}`, signal),
  confirmNeeds: (body: ConfirmNeedsRequest) =>
    write<NeedsData>('merchant.needs.confirm', 'POST', '/merchant/groupbuy/needs/confirm', body),
  groupbuyResult: (signal?: AbortSignal) => get<GroupbuyResult | NotAvailable>('/merchant/groupbuy/result', signal),
  cookPlan: (signal?: AbortSignal) => get<CookPlanData | NotAvailable>('/merchant/cook-plan', signal),
  approveCookPlan: (body: ApproveCookPlanRequest) =>
    write<CookPlanData>('merchant.cookplan.approve', 'POST', '/merchant/cook-plan/approve', body),
  confirmPickup: (code: string) =>
    write<ConfirmPickupResponse>(`merchant.pickup:${code}`, 'POST', '/merchant/pickups/confirm', { pickup_code: code }),
  stockExpected: (signal?: AbortSignal) => get<StockExpectedData | NotAvailable>('/merchant/stock-expected', signal),
  stockCheckpoint: (body: StockCheckpointRequest) =>
    write<StockCheckpointResponse>(`merchant.checkpoint:${body.context}`, 'POST', '/merchant/stock-checkpoints', body),
  ghRecommendations: (signal?: AbortSignal) =>
    get<GhRecommendationsData | NotAvailable>('/merchant/golden-hour/recommendations', signal),
  publishOffer: (body: PublishOfferRequest) =>
    write<GhOffer>(`merchant.gh.publish:${body.rec_id}`, 'POST', '/merchant/golden-hour/offers', body),
  declineRecommendation: (recId: string) =>
    write<DeclineResponse>(
      `merchant.gh.decline:${recId}`,
      'POST',
      `/merchant/golden-hour/recommendations/${enc(recId)}/decline`,
      {},
    ),
  cancelOffer: (offerId: string) =>
    write<GhOffer>(`merchant.gh.cancel:${offerId}`, 'POST', `/merchant/golden-hour/offers/${enc(offerId)}/cancel`, {}),
  ghOffers: (signal?: AbortSignal) => get<GhOffersData | NotAvailable>('/merchant/golden-hour/offers', signal),
  daySummary: (signal?: AbortSignal) => get<DaySummaryData | NotAvailable>('/merchant/day-summary', signal),

  // ------------------------------------------------------------------ buyer
  intent: (body: IntentRequest) => post<IntentResponse>('/buyer/intent', body, { timeoutMs: AI_TIMEOUT_MS }),
  proposeMealPlan: (body: TextWithIntent) =>
    post<ProposeMealPlanResponse>('/buyer/meal-plans/propose', body, { timeoutMs: AI_TIMEOUT_MS }),
  confirmMealPlan: (proposalId: string) =>
    write<ConfirmMealPlanResponse>(`buyer.mealplan.confirm:${proposalId}`, 'POST', '/buyer/meal-plans', {
      proposal_id: proposalId,
    }),
  modifyPreorder: (preorderId: string, body: ModifyPreorderRequest) =>
    write<BuyerPreorder>(`buyer.preorder.modify:${preorderId}`, 'PATCH', `/buyer/preorders/${enc(preorderId)}`, body),
  cancelPreorder: (preorderId: string) =>
    write<BuyerPreorder>(`buyer.preorder.cancel:${preorderId}`, 'DELETE', `/buyer/preorders/${enc(preorderId)}`),
  alternatives: (preorderId: string, signal?: AbortSignal) =>
    get<AlternativesData>(`/buyer/preorders/${enc(preorderId)}/alternatives`, signal),
  sameDaySearch: (body: TextWithIntent) =>
    post<SameDaySearchResponse>('/buyer/same-day/search', body, { timeoutMs: AI_TIMEOUT_MS }),
  createPreorder: (body: CreatePreorderRequest) =>
    write<BuyerPreorder>(`buyer.preorder.create:${body.item_id}`, 'POST', '/buyer/preorders', body),
  ghSearch: (body: TextWithIntent) => post<GhSearchResponse>('/buyer/golden-hour/search', body, { timeoutMs: AI_TIMEOUT_MS }),
  createReservation: (body: CreateReservationRequest) =>
    write<BuyerReservation>(
      `buyer.reservation.create:${body.lines.map((l) => `${l.offer_id}x${l.qty}`).join(',')}`,
      'POST',
      '/buyer/reservations',
      body,
    ),
  cancelReservation: (groupId: string) =>
    write<BuyerReservation>(`buyer.reservation.cancel:${groupId}`, 'POST', `/buyer/reservations/${enc(groupId)}/cancel`, {}),
  orders: (signal?: AbortSignal) => get<BuyerOrdersResponse>('/buyer/orders', signal),
  impact: (signal?: AbortSignal) => get<BuyerImpactResponse>('/buyer/impact', signal),
  selfPickup: (orderId: string) =>
    write<SelfPickupResponse>(`buyer.selfpickup:${orderId}`, 'POST', `/buyer/orders/${enc(orderId)}/self-pickup`, {}),
};

/** Query keys (first element groups invalidation). */
export const qk = {
  clock: ['clock'] as const,
  items: ['merchant', 'items'] as const,
  merchantSettings: ['merchant', 'settings'] as const,
  ingredients: ['merchant', 'ingredients'] as const,
  needs: (alpha: Alpha) => ['merchant', 'needs', alpha] as const,
  groupbuyResult: ['merchant', 'groupbuy-result'] as const,
  cookPlan: ['merchant', 'cook-plan'] as const,
  stockExpected: ['merchant', 'stock-expected'] as const,
  ghRecs: ['merchant', 'gh-recommendations'] as const,
  ghOffers: ['merchant', 'gh-offers'] as const,
  daySummary: ['merchant', 'day-summary'] as const,
  orders: ['buyer', 'orders'] as const,
  impact: ['buyer', 'impact'] as const,
  alternatives: (id: string) => ['buyer', 'alternatives', id] as const,
};
