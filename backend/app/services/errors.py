"""Domain errors with the codes / HTTP statuses of SYSTEM_DESIGN.md §9."""

from __future__ import annotations

from typing import Any

HTTP_STATUS: dict[str, int] = {
    "VALIDATION_ERROR": 422,
    "IDEMPOTENCY_KEY_REQUIRED": 422,
    "NOT_FOUND": 404,
    "SESSION_NOT_FOUND": 401,
    "SERVICE_STARTING": 503,
    "OVERLOADED": 503,
    "RATE_LIMITED": 429,
    "PHASE_NOT_ALLOWED": 409,
    "LOCKED": 409,
    "IDEMPOTENCY_CONFLICT": 409,
    "CAPACITY_EXCEEDED": 409,
    "INGREDIENT_INSUFFICIENT": 409,
    "PRICE_CHANGED": 409,
    "OUT_OF_STOCK": 409,
    "OFFER_CLOSED": 409,
    "HOLD_LIMIT": 409,
    "DUPLICATE_DAY": 409,
    "PROPOSAL_EXPIRED": 409,
    "PROPOSAL_CONFLICT": 409,
    "EMPTY_PLAN": 422,
    "STALE_RECOMMENDATION": 409,
    "OUTSIDE_PICKUP_WINDOW": 409,
    "HOLD_EXPIRED": 409,
    "INVALID_PICKUP_CODE": 404,
    "MERCHANT_CONFIRM_REQUIRED": 409,
    "INVALID_SETTINGS": 422,
    "INVALID_PRICE_LEVEL": 422,
    "QTY_EXCEEDS_STOCK": 422,
    "SAFETY_NOT_ATTESTED": 422,
    "NEED_BELOW_MIN": 422,
    "COOK_BELOW_PREORDERS": 422,
    "COOK_ABOVE_CAP": 422,
    "COUNT_BELOW_RESERVED": 422,
    "INTERNAL_INVARIANT": 500,
    "JOB_FAILED": 500,
}


class DomainError(Exception):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        if code not in HTTP_STATUS:
            raise ValueError(f"unknown error code {code}")
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}

    @property
    def http_status(self) -> int:
        return HTTP_STATUS[self.code]


def violations(code: str, items: list[str], message: str) -> DomainError:
    """Business-rule failure reporting all violations (§9.2 check order)."""
    return DomainError(code, message, {"violations": items})
