"""Hard Access Control & Consent Policy Engine.

Enforces the Owner's 6 granular sharing toggles and Lender's Request Access
workflow directly in Python before SQLite/finance queries are exposed to
Lender endpoints or Lender AI tools. Previews are dynamically generated from
whichever Tally XML is currently loaded.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from app import finance_engine
from app.db import DB_LOCK, bump_consent_version


SCOPE_DEFINITIONS: list[dict[str, Any]] = [
    {
        "scope_id": "business_summary",
        "title": "Business Summary",
        "owner_title": "Basic Business Profile & Total Sales",
        "lender_title": "Applicant & Scale Snapshot",
        "what_it_shows_lender": "Shows total sales, gross cash in bank, and your loan request.",
        "risk_flag_for_owner": "Positive baseline — confirms operating scale and bank balance.",
        "impact_level": "positive",
        "default_shared": True,
        "blocked_question": "Cannot confirm business scale, entity profile, or overall cash position.",
    },
    {
        "scope_id": "revenue_trend",
        "title": "Revenue Trend & Dip Diagnosis",
        "owner_title": "Monthly Sales & Seasonality Chart",
        "lender_title": "Revenue Stability & Seasonality",
        "what_it_shows_lender": "Shows monthly sales trend, worst dip period, and recovery trajectory.",
        "risk_flag_for_owner": "Heads-up: Bank may ask about your slowest months, with price-stability proof attached.",
        "impact_level": "attention",
        "default_shared": True,
        "blocked_question": "Cannot verify whether monthly sales are stable or whether slowdowns recovered.",
    },
    {
        "scope_id": "debt_and_cash",
        "title": "Existing Loan & Repayment Cashflow",
        "owner_title": "Existing Loan Track Record & Free Cash",
        "lender_title": "Debt Service Capacity (DSCR)",
        "what_it_shows_lender": "Shows existing loan balance, repayment record, Net Free Cash, and new EMI cover.",
        "risk_flag_for_owner": "Positive signal — proves repayment discipline and debt service coverage.",
        "impact_level": "positive",
        "default_shared": True,
        "blocked_question": "Cannot assess existing EMI commitments, Net Free Cash, or combined DSCR.",
    },
    {
        "scope_id": "customer_concentration",
        "title": "Top Customer Dependency",
        "owner_title": "Which Buyers Make Up Most of Your Sales",
        "lender_title": "Customer Concentration Risk",
        "what_it_shows_lender": "Reveals top customer revenue shares and concentration index.",
        "risk_flag_for_owner": "Medium sensitivity — lenders watch if top 3 buyers generate most sales.",
        "impact_level": "attention",
        "default_shared": False,
        "blocked_question": "How dependent is the business on its top 3 customers?",
    },
    {
        "scope_id": "receivables_aging",
        "title": "Pending Customer Bills & Delays",
        "owner_title": "Who Owes You Money & Delayed Invoices",
        "lender_title": "Receivables Aging & Late Payers",
        "what_it_shows_lender": "Shows unpaid customer bills and flags invoices overdue beyond 60 days.",
        "risk_flag_for_owner": "High sensitivity — bank may ask you to collect overdue bills before disbursement.",
        "impact_level": "sensitive",
        "default_shared": False,
        "blocked_question": "Are key customers paying on time or hiding overdue receivables?",
    },
    {
        "scope_id": "expenses_margins",
        "title": "Margins, Stock & Ledger Hygiene",
        "owner_title": "Costs, Stock & Tally Account Notes",
        "lender_title": "Profitability, Inventory & Audit Hygiene",
        "what_it_shows_lender": "Reveals EBITDA margin, raw material cost %, stock value, and opening/GST hygiene notes.",
        "risk_flag_for_owner": "Detailed view — reveals full cost structure and any opening balance or GST notes.",
        "impact_level": "attention",
        "default_shared": False,
        "blocked_question": "Are margins healthy and are there opening balance or GST hygiene notes?",
    },
]

SCOPE_BY_ID = {s["scope_id"]: s for s in SCOPE_DEFINITIONS}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _build_dynamic_previews(conn: sqlite3.Connection) -> dict[str, tuple[str, str, str]]:
    """Compute exact, XML-specific plain-language previews for the Owner Vault."""
    try:
        summary = finance_engine.get_business_summary(conn)
        rev = finance_engine.get_revenue_trend(conn)
        debt = finance_engine.get_debt_and_liquidity(conn)
        conc = finance_engine.get_customer_concentration(conn)
        ar = finance_engine.get_receivables_aging(conn)
        prof = finance_engine.get_profitability_and_inventory(conn)
    except Exception:
        return {}

    ask_l = summary["loan_request_inr"] / 1e5
    sales_l = summary["annual_taxable_sales"] / 1e5
    cash_l = summary["closing_total_liquidity"] / 1e5
    jj = rev["june_july_diagnosis"]
    dip_lbl = jj["dip_window_label"]
    dip_pct = jj["dip_pct"]
    ex_loan = debt["existing_loan"]
    liq = debt["liquidity"]

    top_custs = ", ".join(
        f"{c['customer'].split()[0]} ({c['revenue_share_pct']:.1f}%)"
        for c in conc["customers"][:3]
    )
    overdue_l = ar["overdue_gt_60_inr"] / 1e5
    open_ar_l = ar["total_open_receivables"] / 1e5
    late_custs_flag = [c["customer"].split()[0] for c in ar["customers"] if c["overdue_over_60"] > 0]
    late_txt = " & ".join(late_custs_flag[:2]) if late_custs_flag else "overdue accounts"

    return {
        "business_summary": (
            f"Shows total sales (₹{sales_l:.2f}L), gross bank+cash (₹{cash_l:.2f}L), and your ₹{ask_l:.1f}L loan ask.",
            f"Positive baseline — confirms scale and ₹{cash_l:.2f}L liquidity.",
            "positive",
        ),
        "revenue_trend": (
            f"Shows monthly sales trend, the {dip_lbl} dip ({dip_pct:.1f}%), and post-dip avg ₹{jj['post_dip_avg_sales']/1e5:.2f}L/mo.",
            f"Heads-up: Bank will check {dip_lbl} slowdown; unit-price stability proof is attached.",
            "attention",
        ),
        "debt_and_cash": (
            f"Shows {ex_loan['lender']} balance (₹{ex_loan['closing_balance']/1e5:.2f}L left), Net Free Cash ₹{liq['net_free_cash_inr']/1e5:.2f}L, and {liq['ebitda_dscr_avg_45l']:.2f}x EMI cover.",
            "Positive signal — proves repayment discipline and debt service coverage.",
            "positive",
        ),
        "customer_concentration": (
            f"Reveals top buyers ({top_custs or 'none'}) — Top 3 = {conc['top3_share_pct']:.1f}% of revenue.",
            "Medium sensitivity — lenders watch closely when top 3 buyers exceed 45% of sales."
            if conc["top3_share_pct"] >= 45
            else "Positive diversification — top 3 concentration is moderate/low.",
            "attention" if conc["top3_share_pct"] >= 45 else "positive",
        ),
        "receivables_aging": (
            f"Shows ₹{open_ar_l:.2f}L unpaid bills and flags ₹{overdue_l:.2f}L overdue >60 days ({late_txt}).",
            f"High sensitivity — bank may ask you to collect overdue {late_txt} bills first."
            if overdue_l > 0
            else "Healthy collections — zero invoices overdue beyond 60 days.",
            "sensitive" if overdue_l > 0 else "positive",
        ),
        "expenses_margins": (
            f"Reveals {prof['cost_structure']['ebitda_margin_pct']:.1f}% EBITDA margin, ₹{prof['inventory']['closing_value']/1e5:.2f}L stock, and {len(prof['data_hygiene_notes'])} accounting notes.",
            "Detailed view — shares cost ratios, closing stock, opening BS bridge, and pending GST note.",
            "attention",
        ),
    }


class ConsentStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def ensure_seeded(self) -> None:
        count = self.conn.execute("SELECT COUNT(*) FROM consent_scopes").fetchone()[0]
        if count == len(SCOPE_DEFINITIONS):
            return
        with DB_LOCK:
            count = self.conn.execute("SELECT COUNT(*) FROM consent_scopes").fetchone()[0]
            if count == len(SCOPE_DEFINITIONS):
                return
            now = _now_iso()
            for s in SCOPE_DEFINITIONS:
                self.conn.execute(
                    """
                    INSERT OR IGNORE INTO consent_scopes(
                        scope_id, title, owner_title, lender_title,
                        what_it_shows_lender, risk_flag_for_owner, impact_level,
                        shared, default_shared, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        s["scope_id"],
                        s["title"],
                        s["owner_title"],
                        s["lender_title"],
                        s["what_it_shows_lender"],
                        s["risk_flag_for_owner"],
                        s["impact_level"],
                        1 if s["default_shared"] else 0,
                        1 if s["default_shared"] else 0,
                        now,
                    ),
                )
            self.conn.commit()
            bump_consent_version()

    def reset_demo(self) -> list[dict[str, Any]]:
        now = _now_iso()
        with DB_LOCK:
            self.conn.execute("DELETE FROM lender_offers")
            self.conn.execute("DELETE FROM access_requests")
            self.conn.execute("DELETE FROM consent_scopes")
            for s in SCOPE_DEFINITIONS:
                self.conn.execute(
                    """
                    INSERT INTO consent_scopes(
                        scope_id, title, owner_title, lender_title,
                        what_it_shows_lender, risk_flag_for_owner, impact_level,
                        shared, default_shared, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        s["scope_id"],
                        s["title"],
                        s["owner_title"],
                        s["lender_title"],
                        s["what_it_shows_lender"],
                        s["risk_flag_for_owner"],
                        s["impact_level"],
                        1 if s["default_shared"] else 0,
                        1 if s["default_shared"] else 0,
                        now,
                    ),
                )
            self.conn.commit()
            bump_consent_version()
        return self.list_scopes()

    def list_scopes(self) -> list[dict[str, Any]]:
        self.ensure_seeded()
        rows = self.conn.execute("SELECT * FROM consent_scopes").fetchall()
        previews = _build_dynamic_previews(self.conn)
        order = {s["scope_id"]: idx for idx, s in enumerate(SCOPE_DEFINITIONS)}
        out = []
        for r in rows:
            sid = r["scope_id"]
            dyn = previews.get(sid)
            out.append(
                {
                    "scope_id": sid,
                    "title": r["title"],
                    "owner_title": r["owner_title"],
                    "lender_title": r["lender_title"],
                    "what_it_shows_lender": dyn[0] if dyn else r["what_it_shows_lender"],
                    "risk_flag_for_owner": dyn[1] if dyn else r["risk_flag_for_owner"],
                    "impact_level": dyn[2] if dyn else r["impact_level"],
                    "shared": bool(r["shared"]),
                    "default_shared": bool(r["default_shared"]),
                    "updated_at": r["updated_at"],
                }
            )
        out.sort(key=lambda x: order.get(x["scope_id"], 99))
        return out

    def is_shared(self, scope_id: str) -> bool:
        self.ensure_seeded()
        row = self.conn.execute(
            "SELECT shared FROM consent_scopes WHERE scope_id = ?", (scope_id,)
        ).fetchone()
        return bool(row["shared"]) if row else False

    def set_scope(self, scope_id: str, shared: bool) -> dict[str, Any]:
        self.ensure_seeded()
        if scope_id not in SCOPE_BY_ID:
            raise ValueError(f"Unknown scope_id: {scope_id}")
        now = _now_iso()
        with DB_LOCK:
            self.conn.execute(
                "UPDATE consent_scopes SET shared = ?, updated_at = ? WHERE scope_id = ?",
                (1 if shared else 0, now, scope_id),
            )
            if shared:
                self.conn.execute(
                    """
                    UPDATE access_requests
                    SET status = 'approved', resolved_at = ?
                    WHERE scope_id = ? AND status = 'pending'
                    """,
                    (now, scope_id),
                )
            self.conn.commit()
            bump_consent_version()
        return next(s for s in self.list_scopes() if s["scope_id"] == scope_id)

    def list_requests(self) -> list[dict[str, Any]]:
        self.ensure_seeded()
        rows = self.conn.execute(
            """
            SELECT ar.*, cs.title AS scope_title
            FROM access_requests ar
            JOIN consent_scopes cs ON cs.scope_id = ar.scope_id
            ORDER BY ar.id DESC
            """
        ).fetchall()
        return [
            {
                "id": r["id"],
                "scope_id": r["scope_id"],
                "scope_title": r["scope_title"],
                "reason": r["reason"],
                "requested_by": r["requested_by"],
                "status": r["status"],
                "created_at": r["created_at"],
                "resolved_at": r["resolved_at"],
            }
            for r in rows
        ]

    def create_request(self, scope_id: str, reason: str, requested_by: str = "Ms. Iyer") -> dict[str, Any]:
        self.ensure_seeded()
        if scope_id not in SCOPE_BY_ID:
            raise ValueError(f"Unknown scope_id: {scope_id}")
        with DB_LOCK:
            existing = self.conn.execute(
                "SELECT id FROM access_requests WHERE scope_id = ? AND status = 'pending'",
                (scope_id,),
            ).fetchone()
            if existing:
                return next(r for r in self.list_requests() if r["id"] == existing["id"])
            now = _now_iso()
            cur = self.conn.execute(
                """
                INSERT INTO access_requests(scope_id, reason, requested_by, status, created_at)
                VALUES (?, ?, ?, 'pending', ?)
                """,
                (scope_id, reason, requested_by, now),
            )
            self.conn.commit()
            bump_consent_version()
        return next(r for r in self.list_requests() if r["id"] == cur.lastrowid)

    def resolve_request(self, request_id: int, status: str) -> dict[str, Any]:
        self.ensure_seeded()
        with DB_LOCK:
            row = self.conn.execute(
                "SELECT * FROM access_requests WHERE id = ?", (request_id,)
            ).fetchone()
            if not row:
                raise ValueError(f"Unknown request_id: {request_id}")
            now = _now_iso()
            self.conn.execute(
                "UPDATE access_requests SET status = ?, resolved_at = ? WHERE id = ?",
                (status, now, request_id),
            )
            if status == "approved":
                self.conn.execute(
                    "UPDATE consent_scopes SET shared = 1, updated_at = ? WHERE scope_id = ?",
                    (now, row["scope_id"]),
                )
            self.conn.commit()
            bump_consent_version()
        return next(r for r in self.list_requests() if r["id"] == request_id)

    def save_lender_offer(
        self,
        *,
        amount_inr: float,
        annual_rate_pct: float,
        tenure_months: int,
        decision: dict[str, Any],
        custom_note: str | None = None,
        created_by: str = "Ms. Iyer",
    ) -> dict[str, Any]:
        self.ensure_seeded()
        amt_dec = Decimal(str(amount_inr))
        emi_dec = finance_engine.calc_emi_decimal(amt_dec, Decimal(str(annual_rate_pct)), tenure_months)
        amount_paise = int(round(float(amt_dec) * 100))
        emi_paise = int(round(float(emi_dec) * 100))

        conditions = _plain_conditions_from_decision(self.conn, decision)
        note_text = (custom_note or "").strip() or (
            decision.get("structured_offer", {}) or {}
        ).get("note") or f"Sanction ₹{amount_inr/1e5:.1f}L at {annual_rate_pct:.1f}% for {tenure_months} months."

        now = _now_iso()
        with DB_LOCK:
            self.conn.execute("DELETE FROM lender_offers")
            cur = self.conn.execute(
                """
                INSERT INTO lender_offers(
                    amount_paise, annual_rate_pct, tenure_months, proposed_emi_paise,
                    verdict, verdict_title, score_earned, confidence_pct,
                    conditions_json, note, created_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    amount_paise,
                    float(annual_rate_pct),
                    int(tenure_months),
                    emi_paise,
                    str(decision["verdict"]),
                    str(decision["verdict_title"]),
                    float(decision["score_earned"]),
                    int(decision["confidence_pct"]),
                    json.dumps(conditions),
                    note_text,
                    created_by,
                    now,
                ),
            )
            self.conn.commit()
            bump_consent_version()
        return self.get_latest_offer() or {"id": cur.lastrowid}

    def get_latest_offer(self) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT * FROM lender_offers ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if not row:
            return None
        return {
            "id": row["id"],
            "amount_inr": round(row["amount_paise"] / 100.0, 2),
            "annual_rate_pct": float(row["annual_rate_pct"]),
            "tenure_months": int(row["tenure_months"]),
            "proposed_monthly_emi": round(row["proposed_emi_paise"] / 100.0, 2),
            "verdict": row["verdict"],
            "verdict_title": row["verdict_title"],
            "score_earned": float(row["score_earned"]),
            "confidence_pct": int(row["confidence_pct"]),
            "conditions": json.loads(row["conditions_json"]),
            "note": row["note"],
            "created_by": row["created_by"],
            "created_at": row["created_at"],
        }


def _plain_conditions_from_decision(
    conn: sqlite3.Connection, decision: dict[str, Any]
) -> list[str]:
    """Translate bank covenants into crisp, plain-language steps for the factory owner."""
    ar = finance_engine.get_receivables_aging(conn)
    debt = finance_engine.get_debt_and_liquidity(conn)
    late_customers = [c for c in ar["customers"] if c["overdue_over_60"] > 0]
    late_names = " & ".join(c["customer"].split()[0] for c in late_customers[:2])
    half_overdue_l = (ar["overdue_gt_60_inr"] * 0.5) / 1e5
    primary_bank = debt["liquidity"]["primary_bank_name"].split(" - ")[0]
    existing_lender = debt["existing_loan"]["lender"]

    out: list[str] = []
    for cov in decision.get("covenants", []):
        code = cov["code"]
        if code == "COV-AR-02" and ar["overdue_gt_60_inr"] > 0:
            out.append(
                f"Collect at least ₹{half_overdue_l:.2f}L of overdue bills from {late_names or 'late customers'} before payout"
            )
        elif code == "COV-LTV-01":
            margin_l = debt["liquidity"]["owner_margin_inr"] / 1e5
            cost_l = debt["liquidity"]["assumed_machine_cost_inr"] / 1e5
            out.append(
                f"Submit machine proforma invoice (₹{cost_l:.1f}L) & contribute ₹{margin_l:.1f}L owner margin (25%)"
            )
        elif code == "COV-CONC-01":
            out.append("Share active purchase orders from top buyers for the next 3 months")
        elif code == "COV-DEBT-01":
            out.append(
                f"Set up auto-EMI debit (NACH) on {primary_bank}"
                + (f" and submit {existing_lender} NOC" if debt["existing_loan"]["closing_balance"] > 0 else "")
            )
        else:
            out.append(cov["title"])
    return out[:4]


def _locked_payload(scope_id: str, pending_req: dict[str, Any] | None) -> dict[str, Any]:
    sdef = SCOPE_BY_ID[scope_id]
    return {
        "locked": True,
        "scope_id": scope_id,
        "title": sdef["lender_title"],
        "reason": "Owner has not shared this scope yet.",
        "blocked_question": sdef["blocked_question"],
        "pending_request": pending_req,
    }


def get_lender_workbench(conn: sqlite3.Connection, consent: ConsentStore) -> dict[str, Any]:
    """Assemble Lender Workbench strictly gated by ConsentStore."""
    scopes = consent.list_scopes()
    requests = consent.list_requests()
    pending_by_scope = {r["scope_id"]: r for r in requests if r["status"] == "pending"}
    shared_map = {s["scope_id"]: s["shared"] for s in scopes}
    shared_count = sum(1 for v in shared_map.values() if v)
    biz = finance_engine.get_business_summary(conn)

    def gate(scope_id: str, loader) -> dict[str, Any]:
        if not shared_map.get(scope_id, False):
            return _locked_payload(scope_id, pending_by_scope.get(scope_id))
        data = loader(conn)
        return {"locked": False, "scope_id": scope_id, "data": data}

    return {
        "applicant": {
            "company_name": biz["company_name"],
            "location": biz["location"],
            "loan_ask_inr": biz["loan_request_inr"],
            "loan_purpose": biz["loan_purpose"],
            "source_xml_type": biz["source_xml_type"],
            "period": biz["period"],
        },
        "visibility": {
            "shared_count": shared_count,
            "total_scopes": len(scopes),
            "scopes": scopes,
        },
        "pending_requests": [r for r in requests if r["status"] == "pending"],
        "sections": {
            "business_summary": gate("business_summary", finance_engine.get_business_summary),
            "revenue_trend": gate(
                "revenue_trend",
                lambda c: finance_engine.get_revenue_trend(
                    c,
                    include_customers=shared_map.get("customer_concentration", False),
                    include_expenses=shared_map.get("expenses_margins", False),
                ),
            ),
            "debt_and_cash": gate("debt_and_cash", finance_engine.get_debt_and_liquidity),
            "customer_concentration": gate(
                "customer_concentration", finance_engine.get_customer_concentration
            ),
            "receivables_aging": gate("receivables_aging", finance_engine.get_receivables_aging),
            "expenses_margins": gate(
                "expenses_margins", finance_engine.get_profitability_and_inventory
            ),
        },
    }
