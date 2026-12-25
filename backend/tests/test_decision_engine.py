"""Tests for the 4-layer Explainable MSME Credit Decision Engine."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_decision.db"
    monkeypatch.setattr(config, "DB_PATH", db_file)
    import app.db as db_mod
    monkeypatch.setattr(db_mod, "DB_PATH", db_file)
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        yield c


def test_locked_scopes_never_leak_into_decision(client: TestClient):
    resp = client.post("/api/lender/decision-evaluate", json={"respect_consent": True})
    assert resp.status_code == 200
    data = resp.json()

    assert data["confidence_pct"] == 50
    assert data["verdict"] == "PROVISIONAL_NEED_DATA"
    assert set(data["missing_scopes"]) == {
        "receivables_aging",
        "customer_concentration",
        "expenses_margins",
    }

    locked_pillars = [p for p in data["pillars"] if not p["data_visible"]]
    assert len(locked_pillars) == 3
    for p in locked_pillars:
        assert p["points_earned"] is None
        assert p["status"] == "LOCKED"

    blob = json.dumps(data)
    for secret in ("Sunrise Agro", "Bharat Rail", "Ashoka Auto", "105.77"):
        assert secret not in blob


def test_unlocking_receivables_moves_to_conditional_not_decline(client: TestClient):
    client.patch("/api/consent/scopes/receivables_aging", json={"shared": True})
    resp = client.post("/api/lender/decision-evaluate", json={"respect_consent": True})
    assert resp.status_code == 200
    data = resp.json()
    assert data["confidence_pct"] == 70
    assert data["verdict"] == "APPROVE_WITH_CONDITIONS"
    assert data["normalized_score"] >= 70.0
    assert len(data["verdict_cap_reasons"]) >= 1


def test_unlocking_all_scopes_reaches_100_confidence_and_conditional_approval(client: TestClient):
    for scope in ("customer_concentration", "receivables_aging", "expenses_margins"):
        r = client.patch(f"/api/consent/scopes/{scope}", json={"shared": True})
        assert r.status_code == 200

    resp = client.post("/api/lender/decision-evaluate", json={"respect_consent": True})
    assert resp.status_code == 200
    data = resp.json()
    assert data["confidence_pct"] == 100
    assert data["missing_scopes"] == []
    assert data["verdict"] == "APPROVE_WITH_CONDITIONS"
    assert 65.0 <= data["score_earned"] <= 85.0
    assert any(c["code"] == "COV-AR-02" for c in data["covenants"])
    assert any(c["code"] == "COV-LTV-01" for c in data["covenants"])


def test_revenue_stress_shock_deterministically_lowers_score_and_dscr(client: TestClient):
    for scope in ("customer_concentration", "receivables_aging", "expenses_margins"):
        client.patch(f"/api/consent/scopes/{scope}", json={"shared": True})

    base = client.post(
        "/api/lender/decision-evaluate",
        json={"loan_amount_inr": 4500000, "annual_rate_pct": 12.5, "tenure_months": 60, "revenue_stress_pct": 0.0},
    ).json()
    stressed = client.post(
        "/api/lender/decision-evaluate",
        json={"loan_amount_inr": 4500000, "annual_rate_pct": 14.5, "tenure_months": 36, "revenue_stress_pct": -35.0},
    ).json()

    assert stressed["score_earned"] < base["score_earned"]
    assert stressed["verdict"] == "DECLINE"
    assert any(k["triggered"] for k in stressed["knockouts"])


def test_owner_readiness_levers(client: TestClient):
    resp = client.get("/api/owner/readiness-levers")
    assert resp.status_code == 200
    data = resp.json()
    assert data["potential_score"] > data["owner_true_score"]
    assert len(data["levers"]) == 3
    assert any(l["score_delta"] > 0 for l in data["levers"])
