# API assumptions of the frontend (for the backend to match)

Source of truth: `docs/design/SYSTEM_DESIGN.md` §9. Every type lives in `src/api/types.ts`; this file lists the
choices made where the spec is silent. Paths are relative to `/api/v1`.

## General

1. **Session cookie** (httpOnly) set by `POST /sessions`; every request is sent with `credentials: 'include'`.
   A missing/expired session must answer **401 `SESSION_NOT_FOUND`** (the UI sends the user to the landing page).
2. **Errors**: `{status, code, message, details}`. The UI shows its own Vietnamese text per `code`, plus
   `details.violations[]` = `[{code, message, ref?}]` and `details.conflicts[]` = `[{date, reason}]` verbatim.
3. **Idempotency-Key** header on every POST/PATCH/DELETE that writes (incl. `POST /sessions`, `/sessions/reset`,
   `/clock/advance`, `…/decline`, `…/cancel`, `self-pickup`). Not sent on `/buyer/intent`, `/merchant/nl/parse`,
   `…/search`, `/buyer/meal-plans/propose`. Same key is resent on retry after network error / timeout / 5xx.
4. **Times**: simulated times (`sim_now`, `sim_at`, `hold_expires_at`, `window_start/end`, `lock_at`, `cooked_at`)
   as ISO 8601; naive strings are read as Asia/Ho_Chi_Minh wall time, strings with an offset are converted. Dates `YYYY-MM-DD`.
5. **not_available_yet**: read endpoints inside their phase but before data exists answer `200 {"status":"not_available_yet"}`.
   Therefore successful read bodies must **not** carry a top-level `status` key (we use `cycle_status`, `plan_status`,
   `close_status` instead). Outside the phase → 409 `PHASE_NOT_ALLOWED` (the UI only queries inside the §9.2 phases).
6. Codes `PHASE_NOT_ALLOWED`, `STALE_RECOMMENDATION`, `LOCKED`, `PRICE_CHANGED`, `OUT_OF_STOCK`, `OFFER_CLOSED`,
   `HOLD_EXPIRED`, `PROPOSAL_*`, `NOT_FOUND`, `JOB_FAILED` make the UI refetch `/clock` and every screen.
7. `GET /ready`: 503 `SERVICE_STARTING` while models load (landing shows "Đang khởi động máy chủ"); anything else = ready.

## Session & clock

| Endpoint | Request | Response fields read |
|---|---|---|
| `POST /sessions` | `{random_seed: bool}` ("Phiên với seed ngẫu nhiên") | 2xx only (`{session_id, seed, epoch}` typed, unused) |
| `POST /sessions/reset` | `{random_seed: bool}` (may be ignored) | 2xx only |
| `GET /clock` | — | `phase, step (P7a/P7b/P7c or null), sim_now, advancing, version, epoch, pending_decision, notifications[{id, sim_at, text}]`, optional `seed` |
| `POST /clock/advance` | `{from_phase, from_step, target, approvals?}`; target ∈ P1…P8, "P7" (= P7a), "P7b", "P7c" | `status (advanced/stopped), stopped_at, phase, step, sim_now, jobs_run[{name, phase, summary}], pending_decision, notifications` |

`pending_decision.payload` must be **exactly** the body of the matching read API (`needs` → `GET /merchant/groupbuy/needs`
at the current α, `cook_plan` → `GET /merchant/cook-plan`, `golden_hour` → `GET /merchant/golden-hour/recommendations`).
`pending_decision` is non-null whenever the clock stands on P1/P4/P6 and M01 has not decided (definition of §2.2 rule 4),
not only right after a stopped advance — the dialog is derived from it (restorable after reload).
Decisions from the dialog use the business APIs (confirm needs / approve cook plan / publish or decline each pending rec),
then the UI re-sends the advance with the original target. `approvals` are only sent from the "Tua nhanh" dialog when the
judge explicitly pre-authorises.

## Merchant (judge = M01)

| Endpoint | Request | Response |
|---|---|---|
| `POST /merchant/nl/parse` | `{context, text}` | `{items[UtteranceItem], unmatched[], needs_confirmation, ai_run_id, fallback_used}`; UtteranceItem = H2 schema of `backend/app/ai/nlu/schemas.py` (`raw_name, matched_id, match_score, quantity, unit_raw, quantity_base, issue, question, suggestions`). For `afternoon_16h`/`end_of_day`, `matched_id` = `item_id`, `quantity_base` = portions |
| `GET /merchant/ingredients` | — | `{ingredients[{ingredient_id, name, base_unit, needs_cold, shelf_life_days, qty_on_hand, lots[{lot_id, qty_remaining, received_date, expiry_date, source}]}], catalog[{ingredient_id, name, base_unit, aliases}], can_adjust}` — `can_adjust` = BR-23 says the adjust is allowed now |
| `POST /merchant/ingredients/adjust` | `{items[{ingredient_id, qty_base}], ai_run_id?}` | `{adjusted[{ingredient_id, qty_before, qty_after}], needs_recomputed}` |
| `GET /merchant/items` | — | `{merchant_id, merchant_name, daily_cook_capacity, items[MerchantItem]}`; MerchantItem = item_settings fields + `name, description, category, tags, is_spicy, is_vegetarian, allergens, golden_hour_eligible, preorders_received` |
| `PATCH /merchant/items/{id}/settings` | any of `list_price_vnd, preorder_price_vnd, floor_price_vnd, preorder_capacity, golden_hour_enabled` (UI sends all five) | ItemSettings |
| `GET/PATCH /merchant/settings` | `{auto_standalone_if_unconfirmed}` | `{merchant_id, auto_standalone_if_unconfirmed}` |
| `GET /merchant/groupbuy/needs?alpha=0.75` | — | `{cycle_id, service_date, alpha, lines[{ingredient_id, name, base_unit, inv_usable, need_min, need_recommended, need_confirmed, warnings[]}], participation {choice, decided_by, sim_decided_at} \| null, warnings[], explanations[]}` |
| `POST /merchant/groupbuy/needs/confirm` | `{choice, alpha, needs?[{ingredient_id, need_confirmed}]}` (only edited lines; never with standalone) | same as GET needs |
| `GET /merchant/groupbuy/result` | — | `{cycle_id, service_date, cycle_status, solver_status, participated, decided_by, group_cost_vnd, standalone_cost_vnd, saving_vnd, delivery_fee_vnd, lines[{ingredient_id, ingredient_name, base_unit, supplier_id, supplier_name, mode, tier_no, packs, pack_size, qty_base, price_per_pack_vnd, cost_vnd}], explanations[]}` — only M01's own lines |
| `GET /merchant/cook-plan` | — | `{service_date, plan_status, solver_status, daily_cook_capacity, items[…], explanations[]}`; item = cook_plans columns + `name` + **editing bounds `lunch_min` (= L), `lunch_max` (= L + P90(W_L)), `dinner_max` (= P90(W_D))** |
| `POST /merchant/cook-plan/approve` | `{items[{item_id, lunch_qty, dinner_qty}]}` (all items) | same as GET cook-plan |
| `POST /merchant/pickups/confirm` | `{pickup_code}` | `{owner_type, order_id, buyer_label, lines[{item_name, qty}], total_vnd}` |
| `GET /merchant/stock-expected` | — (context inferred from phase: P6 → afternoon_16h, P8 → end_of_day) | `{context, items[{item_id, name, expected_on_hand, free_stock, open_preorders, open_gh, reported_on_hand}], reconciled}` — `reconciled` = day_close final (end_of_day) |
| `POST /merchant/stock-checkpoints` | `{context, items[{item_id, reported_on_hand}], source, ai_run_id?}`; end_of_day sends every M01 item | 2xx only |
| `GET /merchant/golden-hour/recommendations` | — | `{service_date, items[{item_id, name, list_price_vnd, floor_price_vnd, eligible, ineligible_reason, price_levels[{price_level, price_vnd}] (Λ, high→low), window_end, recommendation, active_offer}]}`; recommendation = `{rec_id, seq, free_stock, recommended{k, price_level, price_vnd}, options[{k, price_level, price_vnd, exp_revenue_vnd, exp_waste, exp_cannibalized}], no_release, decision, explanations[]}` (latest rec of the item) |
| `POST /merchant/golden-hour/offers` | `{rec_id, qty_total, price_vnd, safety_attested}` | GhOffer |
| `POST /merchant/golden-hour/recommendations/{rec_id}/decline` | `{}` | 2xx only |
| `POST /merchant/golden-hour/offers/{id}/cancel` | `{}` | 2xx only |
| `GET /merchant/golden-hour/offers` | — | `{offers[GhOffer]}`; GhOffer = `offer_id, rec_id, item_id, name, qty_total, qty_remaining, price_vnd, price_level, list_price_vnd, window_start, window_end, status, held_qty, picked_up_qty` |
| `GET /merchant/day-summary` | — | `{service_date, close_status, north_star{portions_saved, discarded, baseline_discarded, walk_in_lost, baseline_walk_in_lost, gross_profit_vnd, baseline_gross_profit_vnd}, totals{…day_close sums…}, items[day_close row + name], groupbuy_saving_vnd, discard_rate, channel_switch_rate, ingredient_waste_vnd, explanations[]}` (rates 0..1 or null) |

## Buyer (judge = Minh)

Every response that ran H1 carries the **IntentEnvelope**: `{intent (H1 schema incl. needs_clarification),
needs_clarification, clarification_question, fallback_used, ai_run_id, notes[]}` (`notes` = template sentences, e.g. "không giới hạn ngân sách").

| Endpoint | Request | Response |
|---|---|---|
| `POST /buyer/intent` | `{screen, text}` | IntentEnvelope (typed, not used by screens) |
| `POST /buyer/meal-plans/propose` | `{text}` or `{text, intent}` | IntentEnvelope + `proposal {proposal_id, budget_per_meal_vnd, days[{date, item_id, item_name, merchant_id, merchant_name, price_vnd, list_price_vnd, reasons[], empty_reason}], total_vnd, relaxations[]} \| null` (null when clarification needed). `EMPTY_PLAN` 422 should put `details.intent` and `details.days` |
| `POST /buyer/meal-plans` | `{proposal_id}` | `{plan_id, preorders[BuyerPreorder], total_vnd}`; `PROPOSAL_CONFLICT` with `details.conflicts` |
| `GET /buyer/preorders/{id}/alternatives` | — | `{preorder_id, service_date, alternatives[{item_id, item_name, merchant_id, merchant_name, preorder_price_vnd, list_price_vnd, remaining_capacity}]}` |
| `PATCH /buyer/preorders/{id}` | `{item_id, expected_unit_price_vnd}` | BuyerPreorder |
| `DELETE /buyer/preorders/{id}` | — | BuyerPreorder |
| `POST /buyer/same-day/search` | `{text}` | IntentEnvelope + `{service_date, results[{item_id, item_name, merchant_id, merchant_name, walk_distance_m, preorder_price_vnd, list_price_vnd, remaining_capacity, score, reasons[]}], no_match, no_match_reasons[]}` |
| `POST /buyer/preorders` | `{item_id, expected_unit_price_vnd}` | BuyerPreorder (uses `pickup_code`); `PRICE_CHANGED` may put `details.current_unit_price_vnd` |
| `POST /buyer/golden-hour/search` | `{text}` | IntentEnvelope + `{combos[{merchant_id, merchant_name, walk_distance_m, cooked_at, window_end, lines[{offer_id, item_id, item_name, qty, unit_price_vnd, list_price_vnd}], total_vnd, list_total_vnd, saving_vnd, score, reasons[]}], no_match, no_match_reasons[]}` |
| `POST /buyer/reservations` | `{lines[{offer_id, qty, expected_unit_price_vnd}]}` | BuyerReservation |
| `POST /buyer/reservations/{id}/cancel` | `{}` | 2xx only |
| `GET /buyer/orders` | — | `{preorders[BuyerPreorder], reservations[BuyerReservation]}` |
| `GET /buyer/impact` | — | `{saving_vnd, gh_portions_rescued, preorders_count, reservations_count}` |
| `POST /buyer/orders/{id}/self-pickup` | `{}`; id = preorder_id or group_id | 2xx only; `MERCHANT_CONFIRM_REQUIRED` for M01 orders |

BuyerPreorder = `preorder_id, service_date, item_id, item_name, merchant_id, merchant_name, is_judge_merchant, qty, unit_price_vnd,
list_price_vnd, source, status, pickup_code, picked_up_by, lock_at, can_modify, payment_status`.
BuyerReservation = `group_id, merchant_id, merchant_name, is_judge_merchant, status, pickup_code, hold_expires_at, total_vnd,
list_total_vnd, payment_status, picked_up_by, lines[{offer_id, item_id, item_name, qty, unit_price_vnd, list_price_vnd}]`.
