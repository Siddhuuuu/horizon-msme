"""Tests for conditional offer loop, voucher provenance details, and live audit trace."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_marketplace.db"
    monkeypatch.setattr(config, "DB_PATH", db_file)
    import app.db as db_mod
    monkeypatch.setattr(db_mod, "DB_PATH", db_file)
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        yield c


def test_lender_to_owner_offer_lifecycle_and_reset(client: TestClient):
    # At 3/6 scopes (50% visibility), sending an offer should fail
    r_block = client.post("/api/lender/offer", json={"loan_amount_inr": 4500000})
    assert r_block.status_code == 400

    # Unlock receivables_aging -> 4/6 (70% visibility -> Conditional offer enabled)
    client.patch("/api/consent/scopes/receivables_aging", json={"shared": True})
    r_send = client.post(
        "/api/lender/offer",
        json={"loan_amount_inr": 4500000, "annual_rate_pct": 12.5, "tenure_months": 60},
    )
    assert r_send.status_code == 200
    offer = r_send.json()
    assert offer["amount_inr"] == 4500000.0
    assert round(offer["proposed_monthly_emi"], 2) == 101240.72
    assert len(offer["conditions"]) >= 2

    # Owner receives offer both at /api/owner/offer and /api/owner/dashboard
    owner_offer = client.get("/api/owner/offer").json()["offer"]
    assert owner_offer["id"] == offer["id"]
    dash = client.get("/api/owner/dashboard").json()
    assert dash["offer"]["proposed_monthly_emi"] == offer["proposed_monthly_emi"]

    # Reset demo clears the sent offer
    client.post("/api/demo/reset")
    assert client.get("/api/owner/offer").json()["offer"] is None


def test_voucher_provenance_inspector_and_audit_log(client: TestClient):
    res = client.get("/api/vouchers/SGP/2608/0186")
    assert res.status_code == 200
    v = res.json()
    assert v["voucher_number"] == "SGP/2608/0186"
    assert v["voucher_type"] == "Sales"
    assert len(v["ledger_entries"]) >= 2
    assert len(v["inventory_entries"]) >= 1
    assert len(v["bill_allocations"]) >= 1

    # Trigger an ACCESS_DENIED AI tool call and check /api/audit-log records it
    client.post(
        "/api/ai/chat",
        json={"role": "lender", "message": "Top 3 customer shares?"},
    )
    logs = client.get("/api/audit-log").json()["events"]
    assert len(logs) > 0
    assert any(
        ev["event_type"] == "AI_TOOL_CALL" and ev["status"] == "ACCESS_DENIED"
        for ev in logs
    )
