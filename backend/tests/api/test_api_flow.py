"""API smoke test through FastAPI's TestClient: session, clock stops, decisions, day summary."""

from __future__ import annotations

import time
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _key() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


@pytest.fixture()
def client(tmp_path) -> TestClient:  # type: ignore[no-untyped-def]
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'api.db'}", llm_mode="off"))
    with TestClient(app) as c:
        for _ in range(600):
            if c.get("/ready").status_code == 200:
                break
            time.sleep(0.1)
        yield c


def _clock(c: TestClient) -> dict[str, Any]:
    r = c.get("/api/v1/clock")
    assert r.status_code == 200, r.text
    return r.json()


def _advance(c: TestClient, target: str, approvals: dict[str, Any] | None = None) -> dict[str, Any]:
    ck = _clock(c)
    r = c.post(
        "/api/v1/clock/advance",
        json={
            "from_phase": ck["phase"],
            "from_step": ck["step"],
            "target": target,
            "approvals": approvals or {},
        },
        headers=_key(),
    )
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.slow
def test_api_full_flow(client: TestClient) -> None:
    c = client
    assert c.get("/api/v1/clock").json()["code"] == "SESSION_NOT_FOUND"
    r = c.post("/api/v1/sessions", headers=_key())
    assert r.status_code == 201
    # P0: settings + idempotency replay
    items = c.get("/api/v1/merchant/items").json()["items"]
    iid = items[0]["item_id"]
    k = _key()
    r1 = c.patch(f"/api/v1/merchant/items/{iid}/settings", json={"golden_hour_enabled": True}, headers=k)
    r2 = c.patch(f"/api/v1/merchant/items/{iid}/settings", json={"golden_hour_enabled": True}, headers=k)
    assert r1.status_code == r2.status_code == 200 and r1.json() == r2.json()
    assert (
        c.patch(
            f"/api/v1/merchant/items/{iid}/settings", json={"golden_hour_enabled": False}, headers=k
        ).json()["code"]
        == "IDEMPOTENCY_CONFLICT"
    )
    assert (
        c.patch(
            f"/api/v1/merchant/items/{iid}/settings", json={"floor_price_vnd": 999999999}, headers=_key()
        ).status_code
        == 422
    )
    # stop at P1 for the needs decision
    out = _advance(c, "P3")
    assert out["status"] == "stopped" and out["stopped_at"] == "P1"
    assert out["pending_decision"]["kind"] == "needs"
    needs = c.get("/api/v1/merchant/groupbuy/needs").json()
    assert needs["lines"]
    r = c.post(
        "/api/v1/merchant/groupbuy/needs/confirm", json={"choice": "groupbuy", "alpha": 0.75}, headers=_key()
    )
    assert r.status_code == 200, r.text
    out = _advance(c, "P4")
    assert out["phase"] == "P4" and out["pending_decision"]["kind"] == "cook_plan"
    res = c.get("/api/v1/merchant/groupbuy/result").json()
    assert res["saving_vnd"] >= 0
    plan = c.get("/api/v1/merchant/cook-plan").json()
    body = {
        "items": [
            {
                "item_id": i["item_id"],
                "lunch_qty": i["recommended_lunch_qty"],
                "dinner_qty": i["recommended_dinner_qty"],
            }
            for i in plan["items"]
        ]
    }
    bad = {"items": [{**body["items"][0], "lunch_qty": 0}] + body["items"][1:]}
    err = c.post("/api/v1/merchant/cook-plan/approve", json=bad, headers=_key()).json()
    assert err["code"] in ("COOK_BELOW_PREORDERS", "VALIDATION_ERROR")
    assert c.post("/api/v1/merchant/cook-plan/approve", json=body, headers=_key()).status_code == 200
    out = _advance(c, "P6")
    assert out["phase"] == "P6"
    recs = c.get("/api/v1/merchant/golden-hour/recommendations").json()
    assert recs["items"]
    out = _advance(c, "P8", {"p6": {"choice": "accept_recommendation", "safety_attested": True}})
    assert out["phase"] == "P8", out
    summary = c.get("/api/v1/merchant/day-summary").json()
    assert summary["close_status"] == "provisional" and "north_star" in summary
    exp = c.get("/api/v1/merchant/stock-expected", params={"context": "end_of_day"}).json()
    counts = [{"item_id": i["item_id"], "reported_on_hand": i["expected_on_hand"]} for i in exp["items"]]
    r = c.post(
        "/api/v1/merchant/stock-checkpoints",
        json={"context": "end_of_day", "items": counts, "source": "merchant_form"},
        headers=_key(),
    )
    assert r.status_code == 200, r.text
    assert c.get("/api/v1/merchant/day-summary").json()["close_status"] == "final"
    assert (
        c.post(
            "/api/v1/clock/advance",
            json={"from_phase": "P8", "from_step": None, "target": "P8"},
            headers=_key(),
        ).json()["code"]
        == "PHASE_NOT_ALLOWED"
    )
