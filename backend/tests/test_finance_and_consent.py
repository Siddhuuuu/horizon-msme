"""Tests for Tally XML parsing integrity, deterministic finance totals, and hard ConsentStore gating."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config, finance_engine, parser
from app.consent import ConsentStore
from app.db import get_connection
from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_horizon.db"
    monkeypatch.setattr(config, "DB_PATH", db_file)
    # Also ensure db.get_connection uses patched DB_PATH
    import app.db as db_mod
    monkeypatch.setattr(db_mod, "DB_PATH", db_file)
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        yield c


def test_double_entry_and_audit_reconciliation(tmp_path: Path):
    conn = get_connection(tmp_path / "reconcile.db")
    try:
        res = parser.ingest_tally_xml(conn, force=True)
        assert res["vouchers"] == 761

        # Every voucher must balance within ₹0.05 (5 paise) rounding tolerance
        bad = conn.execute(
            "SELECT voucher_number, net_balance_paise FROM vouchers WHERE ABS(net_balance_paise) > 5"
        ).fetchall()
        assert bad == []

        audit = json.loads(config.AUDIT_SUMMARY_PATH.read_text(encoding="utf-8"))
        summary = finance_engine.get_business_summary(conn)
        ar = finance_engine.get_receivables_aging(conn)
        conc = finance_engine.get_customer_concentration(conn)
        debt = finance_engine.get_debt_and_liquidity(conn)

        assert summary["annual_taxable_sales"] == pytest.approx(audit["annual_totals"]["taxable_sales"], abs=0.05)
        assert summary["annual_ebitda"] == pytest.approx(audit["annual_totals"]["ebitda"], abs=0.05)
        assert summary["closing_total_liquidity"] == pytest.approx(audit["masters"]["closing_liquidity"], abs=0.05)
        assert ar["total_open_receivables"] == pytest.approx(audit["receivables_aging"]["total_open_receivables"], abs=0.05)
        assert conc["top3_share_pct"] == pytest.approx(audit["receivables_aging"]["top3_revenue_share_pct"], abs=0.05)
        assert debt["existing_loan"]["closing_balance"] == pytest.approx(audit["debt_and_stress_test"]["closing_balance"], abs=0.05)
    finally:
        conn.close()


def test_loan_simulator_math(client: TestClient):
    resp = client.post(
        "/api/owner/simulate-loan",
        json={"loan_amount_inr": 4500000, "annual_rate_pct": 12.5, "tenure_months": 60},
    )
    assert resp.status_code == 200
    data = resp.json()
    # Exact EMI for 45L @ 12.5% / 60m = 101240.73
    assert data["proposed_monthly_emi"] == pytest.approx(101240.73, abs=1.0)
    assert data["dscr_average"] == pytest.approx(4.58, abs=0.02)
    assert data["dscr_worst_month"] == pytest.approx(3.48, abs=0.02)
    assert data["post_tax_dscr_average"] == pytest.approx(3.44, abs=0.03)
    assert data["post_tax_dscr_worst_month"] == pytest.approx(2.61, abs=0.03)
    assert data["verdict"] == "comfortable"

    wb = client.get("/api/lender/workbench").json()
    liq = wb["sections"]["debt_and_cash"]["data"]["liquidity"]
    assert liq["open_accounts_payable"] == pytest.approx(3512029.28, abs=1.0)
    assert liq["pending_nov_gst_payable"] == pytest.approx(486147.96, abs=1.0)
    assert liq["net_free_cash_inr"] == pytest.approx(2740517.11, abs=1.0)
    assert liq["ebitda_purchases_basis"] == pytest.approx(12392416.50, abs=1.0)
    assert liq["ebitda_inventory_adjusted"] == pytest.approx(12672006.50, abs=1.0)


def test_hard_access_control_on_lender_workbench(client: TestClient):
    resp = client.get("/api/lender/workbench")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["visibility"]["shared_count"] == 3

    sections = payload["sections"]
    assert sections["business_summary"]["locked"] is False
    assert sections["revenue_trend"]["locked"] is False
    assert sections["debt_and_cash"]["locked"] is False
    assert sections["customer_concentration"]["locked"] is True
    assert sections["receivables_aging"]["locked"] is True
    assert sections["expenses_margins"]["locked"] is True

    # Strip static scope metadata descriptions and inspect ONLY lender sections + decision
    sensitive_blob = json.dumps({"sections": sections, "decision": payload["decision"]})
    # Locked customer names & overdue values MUST NOT appear anywhere in lender data or decision
    for forbidden in (
        "Sunrise Agro",
        "Bharat Rail",
        "10577",
        "21.07",
        "SGP/2608/0186",
    ):
        assert forbidden not in sensitive_blob


def test_request_and_approve_unlocks_scope(client: TestClient):
    req_resp = client.post(
        "/api/consent/requests",
        json={"scope_id": "receivables_aging", "reason": "Need overdue aging before sanction"},
    )
    assert req_resp.status_code == 200
    req_id = req_resp.json()["id"]

    wb_before = client.get("/api/lender/workbench").json()
    assert wb_before["sections"]["receivables_aging"]["locked"] is True
    assert wb_before["sections"]["receivables_aging"]["pending_request"]["id"] == req_id

    # Owner approves request
    app_resp = client.patch(f"/api/consent/requests/{req_id}", json={"status": "approved"})
    assert app_resp.status_code == 200
    assert app_resp.json()["status"] == "approved"

    wb_after = client.get("/api/lender/workbench").json()
    assert wb_after["sections"]["receivables_aging"]["locked"] is False
    assert wb_after["sections"]["receivables_aging"]["data"]["total_open_receivables"] > 10000000
