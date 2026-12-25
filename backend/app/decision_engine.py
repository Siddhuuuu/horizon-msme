"""Explainable 4-Layer MSME Credit Decision Engine.

XML-agnostic deterministic financial underwriting using Decimal and SQLite:
Layer 1: Hard Policy Knockouts
Layer 2: 5-Pillar Weighted Credit Scorecard (0-100, visibility-aware)
Layer 3: Visibility-Aware Verdict, Factor Waterfall & Dynamic Deal Structurer
Layer 4: Owner Counterfactual Readiness Levers
"""

from __future__ import annotations

import sqlite3
from decimal import Decimal
from typing import Any

from app import finance_engine
from app.consent import ConsentStore

ZERO = Decimal("0.00")


def _r1(val: float) -> float:
    return round(val, 1)


def _compute_stressed_ebitda_series(
    conn: sqlite3.Connection, revenue_stress_pct: float
) -> tuple[list[dict[str, float]], Decimal, Decimal]:
    """Model realistic operating leverage: contribution scales with stress, fixed opex stays sticky."""
    series, _ = finance_engine._compute_monthly_ledger_series(conn)
    stress_factor = Decimal("1") + (Decimal(str(revenue_stress_pct)) / Decimal("100"))
    stressed = []
    for r in series:
        sales = Decimal(str(r["taxable_sales"]))
        var_cost = (
            Decimal(str(r["raw_material_purchases"]))
            + Decimal(str(r["direct_expenses"]))
            + Decimal(str(r["freight_outward"]))
        )
        fixed_cost = max(
            ZERO,
            Decimal(str(r["indirect_expenses_ex_interest"])) - Decimal(str(r["freight_outward"])),
        )
        contribution = sales - var_cost
        stressed_ebitda = contribution * stress_factor - fixed_cost
        stressed.append(
            {
                "month": r["month"],
                "stressed_sales": finance_engine.f2(sales * stress_factor),
                "stressed_ebitda": finance_engine.f2(stressed_ebitda),
            }
        )
    avg_ebitda = sum((Decimal(str(x["stressed_ebitda"])) for x in stressed), ZERO) / Decimal(len(stressed) or 1)
    min_ebitda = min((Decimal(str(x["stressed_ebitda"])) for x in stressed), default=ZERO)
    return stressed, avg_ebitda, min_ebitda


def evaluate_decision(
    conn: sqlite3.Connection,
    consent: ConsentStore,
    loan_amount_inr: float | None = None,
    annual_rate_pct: float = 12.5,
    tenure_months: int = 60,
    revenue_stress_pct: float = 0.0,
    respect_consent: bool = True,
    override_collect_overdue: bool = False,
) -> dict[str, Any]:
    """Evaluate MSME credit decision strictly respecting ConsentStore when respect_consent=True."""
    scopes = {s["scope_id"]: s["shared"] for s in consent.list_scopes()}
    effective_loan = (
        loan_amount_inr if loan_amount_inr is not None else finance_engine.get_requested_loan_amount(conn)
    )

    def can_see(scope_id: str) -> bool:
        return True if not respect_consent else scopes.get(scope_id, False)

    principal = Decimal(str(effective_loan))
    rate = Decimal(str(annual_rate_pct))
    proposed_emi = finance_engine.calc_emi_decimal(principal, rate, tenure_months)

    pillars: list[dict[str, Any]] = []
    waterfall: list[dict[str, Any]] = []
    knockouts: list[dict[str, Any]] = []
    covenants: list[dict[str, Any]] = []
    pre_sanction_questions: list[str] = []

    visible_weight = 0
    earned_points_sum = 0.0

    # 1. Repayment Capacity (30 pts — requires debt_and_cash)
    if can_see("debt_and_cash"):
        visible_weight += 30
        debt = finance_engine.get_debt_and_liquidity(conn)
        existing_emi = Decimal(str(debt["existing_loan"]["next_month_emi"]))
        existing_lender = debt["existing_loan"]["lender"]
        primary_bank = debt["liquidity"]["primary_bank_name"]
        combined_ds = existing_emi + proposed_emi
        _, avg_ebitda, min_ebitda = _compute_stressed_ebitda_series(conn, revenue_stress_pct)

        avg_dscr = float(avg_ebitda / combined_ds) if combined_ds > 0 else 0.0
        min_dscr = float(min_ebitda / combined_ds) if combined_ds > 0 else 0.0
        post_tax_avg_dscr = float((avg_ebitda * Decimal("0.75")) / combined_ds) if combined_ds > 0 else 0.0
        post_tax_min_dscr = float((min_ebitda * Decimal("0.75")) / combined_ds) if combined_ds > 0 else 0.0
        avg_surplus = finance_engine.f2(avg_ebitda - combined_ds)
        worst_surplus = finance_engine.f2(min_ebitda - combined_ds)

        avg_pts = 15.0 if avg_dscr >= 3.0 else (12.0 if avg_dscr >= 2.2 else (9.0 if avg_dscr >= 1.5 else (5.0 if avg_dscr >= 1.2 else 1.0)))
        min_pts = 10.0 if min_dscr >= 2.2 else (8.0 if min_dscr >= 1.6 else (5.5 if min_dscr >= 1.25 else (3.0 if min_dscr >= 1.05 else 0.0)))
        track_pts = 4.0 if debt["existing_loan"]["clean_track_record"] else 1.0
        if avg_surplus < 200000:
            track_pts = max(1.0, track_pts - 1.5)
        pts = min(30.0, _r1(avg_pts + min_pts + track_pts))
        earned_points_sum += pts
        status = "good" if pts >= 23 else ("warn" if pts >= 16 else "risk")

        pillars.append(
            {
                "pillar_id": "repayment_capacity",
                "label": "Repayment Capacity (DSCR)",
                "required_scope": "debt_and_cash",
                "weight": 30,
                "points_earned": pts,
                "data_visible": True,
                "status": status,
                "headline_metric": f"{avg_dscr:.2f}x EBITDA DSCR ({post_tax_avg_dscr:.2f}x Post-Tax)",
                "detail": (
                    f"Combined debt service ₹{finance_engine.f2(combined_ds)/1e5:.2f}L/mo "
                    f"(Existing ₹{float(existing_emi)/1e5:.2f}L + New ₹{float(proposed_emi)/1e5:.2f}L) vs "
                    f"stressed avg EBITDA ₹{float(avg_ebitda)/1e5:.2f}L/mo (trough Post-Tax {post_tax_min_dscr:.2f}x)."
                ),
            }
        )
        waterfall.append({"label": "Repayment Capacity", "points": pts, "max_points": 30, "locked": False})

        knockouts.append(
            {
                "rule_id": "dscr_below_floor",
                "label": "DSCR Floor (>=1.05x Trough / >=1.20x Avg)",
                "triggered": bool(min_dscr < 1.05 or avg_dscr < 1.20),
                "threshold": "Worst >= 1.05x & Avg >= 1.20x",
                "observed": f"Avg {avg_dscr:.2f}x | Worst {min_dscr:.2f}x",
                "evaluated": True,
            }
        )
        closing_liq = Decimal(str(debt["liquidity"]["closing_liquidity"]))
        stressed_liq_floor = float(closing_liq) + worst_surplus
        knockouts.append(
            {
                "rule_id": "negative_cash_trough",
                "label": "Liquidity Floor (>=₹2.0L Buffer)",
                "triggered": bool(stressed_liq_floor < 200000 or worst_surplus < -200000),
                "threshold": "Stressed liquidity >= ₹2.0L",
                "observed": f"Cash ₹{float(closing_liq)/1e5:.2f}L | Free ₹{debt['liquidity']['net_free_cash_inr']/1e5:.2f}L",
                "evaluated": True,
            }
        )

        noc_note = (
            f" + {existing_lender} NOC"
            if debt["existing_loan"]["closing_balance"] > 0
            else ""
        )
        covenants.append(
            {
                "code": "COV-DEBT-01",
                "title": "NACH Escrow & Asset Hypothecation",
                "detail": f"First charge on financed equipment + NACH debit on {primary_bank}{noc_note}.",
                "severity": "standard",
            }
        )
        assumed_cost = effective_loan / 0.75
        owner_margin = assumed_cost - effective_loan
        post_margin_free = debt["liquidity"]["net_free_cash_inr"] - owner_margin
        covenants.append(
            {
                "code": "COV-LTV-01",
                "title": f"Promoter Margin Contribution (25% / ₹{owner_margin/1e5:.1f}L)",
                "detail": (
                    f"Borrower contributes 25% promoter margin (₹{owner_margin/1e5:.2f}L) on ₹{assumed_cost/1e5:.2f}L "
                    f"assumed equipment cost (75% LTV), verified against machine proforma invoice prior to payout; "
                    f"leaves ₹{post_margin_free/1e5:.2f}L Net Free Cash buffer."
                ),
                "severity": "standard",
            }
        )
        if debt["existing_loan"]["closing_balance"] > 0:
            pre_sanction_questions.append(
                f"Confirm {existing_lender} facility terms allow pari-passu / second equipment loan (₹{debt['existing_loan']['closing_balance']/1e5:.2f}L remaining)."
            )
    else:
        pillars.append(
            {
                "pillar_id": "repayment_capacity",
                "label": "Repayment Capacity (DSCR)",
                "required_scope": "debt_and_cash",
                "weight": 30,
                "points_earned": None,
                "data_visible": False,
                "status": "LOCKED",
                "headline_metric": "Locked by Owner",
                "detail": "Request access to 'debt_and_cash' to evaluate DSCR and Net Free Cash.",
            }
        )
        waterfall.append({"label": "Repayment Capacity", "points": 0, "max_points": 30, "locked": True})

    # 2. Revenue Stability (20 pts — requires revenue_trend)
    if can_see("revenue_trend"):
        visible_weight += 20
        rev = finance_engine.get_revenue_trend(conn)
        cov = rev["volatility_cov_pct"]
        jj = rev["june_july_diagnosis"]
        dip_lbl = jj["dip_window_label"]
        recovered = jj["rebounded"]
        base_pts = 15.0 if cov <= 12.0 else (12.0 if cov <= 18.0 else 8.0)
        if recovered:
            base_pts += 3.0
        stress_penalty = max(0.0, abs(min(0.0, revenue_stress_pct)) * 0.25)
        dip_penalty = 1.0 if jj["dip_pct"] <= -8.0 else 0.0
        pts = max(2.0, min(20.0, _r1(base_pts - dip_penalty - stress_penalty)))
        earned_points_sum += pts
        status = "good" if pts >= 15 else ("warn" if pts >= 10 else "risk")

        pillars.append(
            {
                "pillar_id": "revenue_stability",
                "label": "Revenue Stability & Recovery",
                "required_scope": "revenue_trend",
                "weight": 20,
                "points_earned": pts,
                "data_visible": True,
                "status": status,
                "headline_metric": f"CoV {cov:.1f}% | {dip_lbl} ({jj['dip_pct']:.1f}%)",
                "detail": jj["driver"],
            }
        )
        waterfall.append({"label": "Revenue Stability", "points": pts, "max_points": 20, "locked": False})
        pre_sanction_questions.append(
            f"Verify customer order pipeline supporting ₹{effective_loan/1e5:.1f}L capacity expansion."
        )
    else:
        pillars.append(
            {
                "pillar_id": "revenue_stability",
                "label": "Revenue Stability & Recovery",
                "required_scope": "revenue_trend",
                "weight": 20,
                "points_earned": None,
                "data_visible": False,
                "status": "LOCKED",
                "headline_metric": "Locked by Owner",
                "detail": "Request access to 'revenue_trend' to inspect revenue stability and dips.",
            }
        )
        waterfall.append({"label": "Revenue Stability", "points": 0, "max_points": 20, "locked": True})

    # 3. Receivables Quality (20 pts — requires receivables_aging)
    if can_see("receivables_aging"):
        visible_weight += 20
        ar = finance_engine.get_receivables_aging(conn)
        overdue_60_pct = ar["overdue_over_60_pct"]
        overdue_60_amt = ar["overdue_gt_60_inr"]
        if override_collect_overdue:
            overdue_60_amt = 0.0
            overdue_60_pct = 0.0

        if overdue_60_pct == 0:
            pts = 18.0
        elif overdue_60_pct <= 5.0:
            pts = 15.0
        elif overdue_60_pct <= 15.0:
            pts = 11.0
        elif overdue_60_pct <= 25.0:
            pts = 7.0
        else:
            pts = 3.0

        earned_points_sum += pts
        status = "good" if pts >= 15 else ("warn" if pts >= 10 else "risk")

        late_parties = [
            f"{c['customer']} (₹{c['open_receivables']/1e5:.2f}L, max {c['max_open_age_days']}d)"
            for c in ar["customers"]
            if c["overdue_over_60"] > 0
        ]
        late_desc = "; ".join(late_parties[:3]) if late_parties else "All open invoices within 60 days."

        pillars.append(
            {
                "pillar_id": "receivables_quality",
                "label": "Receivables Quality & Aging",
                "required_scope": "receivables_aging",
                "weight": 20,
                "points_earned": pts,
                "data_visible": True,
                "status": status,
                "headline_metric": f"₹{overdue_60_amt/1e5:.2f}L >60d ({overdue_60_pct:.1f}% of AR)",
                "detail": (
                    f"Total open AR ₹{ar['total_open_receivables']/1e5:.2f}L; "
                    + (
                        "All >60d overdue invoices cleared in counterfactual scenario."
                        if override_collect_overdue
                        else late_desc
                    )
                ),
            }
        )
        waterfall.append({"label": "Receivables Quality", "points": pts, "max_points": 20, "locked": False})

        knockouts.append(
            {
                "rule_id": "severe_ar_delinquency",
                "label": "AR Delinquency (<=25% >60d)",
                "triggered": bool(overdue_60_pct > 25.0),
                "threshold": "<= 25.0% of open AR > 60d",
                "observed": f"{overdue_60_pct:.1f}% (₹{overdue_60_amt/1e5:.2f}L)",
                "evaluated": True,
            }
        )

        if overdue_60_amt > 0:
            late_names = " & ".join(c["customer"].split()[0] for c in ar["customers"] if c["overdue_over_60"] > 0)
            covenants.append(
                {
                    "code": "COV-AR-02",
                    "title": "Overdue Receivables Recovery Before Disbursement",
                    "detail": (
                        f"Collect at least 50% (≥₹{(overdue_60_amt * 0.5)/1e5:.2f}L) of ₹{overdue_60_amt/1e5:.2f}L "
                        f">60-day overdue invoices ({late_names}) prior to tranche release."
                    ),
                    "severity": "critical",
                }
            )
            pre_sanction_questions.append(
                f"Explain why {late_names} invoices remain >60 days unpaid (₹{overdue_60_amt/1e5:.2f}L total >60d) while fresh billing continued."
            )
    else:
        pillars.append(
            {
                "pillar_id": "receivables_quality",
                "label": "Receivables Quality & Aging",
                "required_scope": "receivables_aging",
                "weight": 20,
                "points_earned": None,
                "data_visible": False,
                "status": "LOCKED",
                "headline_metric": "Locked by Owner",
                "detail": "Request access to 'receivables_aging' to inspect overdue bills and payment delays.",
            }
        )
        waterfall.append({"label": "Receivables Quality", "points": 0, "max_points": 20, "locked": True})

    # 4. Customer Concentration (15 pts — requires customer_concentration)
    if can_see("customer_concentration"):
        visible_weight += 15
        conc = finance_engine.get_customer_concentration(conn)
        top3 = conc["top3_share_pct"]
        pts = 13.0 if top3 < 35 else (10.0 if top3 < 55 else (6.5 if top3 < 70 else 3.0))
        earned_points_sum += pts
        status = "good" if pts >= 12 else ("warn" if pts >= 9 else "risk")
        top_desc = ", ".join(
            f"{c['customer']} ({c['revenue_share_pct']:.1f}%)" for c in conc["customers"][:3]
        )

        pillars.append(
            {
                "pillar_id": "customer_concentration",
                "label": "Customer Diversification",
                "required_scope": "customer_concentration",
                "weight": 15,
                "points_earned": pts,
                "data_visible": True,
                "status": status,
                "headline_metric": f"Top 3 = {top3:.1f}% (HHI {conc['hhi_index']:.0f})",
                "detail": f"{conc['total_customers']} active customers; {top_desc}.",
            }
        )
        waterfall.append({"label": "Customer Diversification", "points": pts, "max_points": 15, "locked": False})

        if top3 >= 45.0 and conc["customers"]:
            lead_cust = conc["customers"][0]
            covenants.append(
                {
                    "code": "COV-CONC-03",
                    "title": "Top-Buyer Concentration Monitoring",
                    "detail": (
                        f"Quarterly customer-wise sales & debtor aging statement; monitor top buyer "
                        f"({lead_cust['customer']} at {lead_cust['revenue_share_pct']:.1f}%)."
                    ),
                    "severity": "moderate",
                }
            )
    else:
        pillars.append(
            {
                "pillar_id": "customer_concentration",
                "label": "Customer Diversification",
                "required_scope": "customer_concentration",
                "weight": 15,
                "points_earned": None,
                "data_visible": False,
                "status": "LOCKED",
                "headline_metric": "Locked by Owner",
                "detail": "Request access to 'customer_concentration' to verify top-3 buyer dependency.",
            }
        )
        waterfall.append({"label": "Customer Diversification", "points": 0, "max_points": 15, "locked": True})

    # 5. Margins, Liquidity & Books Hygiene (15 pts — requires expenses_margins)
    if can_see("expenses_margins"):
        visible_weight += 15
        prof = finance_engine.get_profitability_and_inventory(conn)
        ebitda_mgn = prof["cost_structure"]["ebitda_margin_pct"]
        base_pts = 13.5 if ebitda_mgn >= 18.0 else (11.0 if ebitda_mgn >= 14.0 else 7.0)
        has_trial_gap = any(
            n["type"] == "OPENING_TRIAL_IMBALANCE" for n in prof["data_hygiene_notes"]
        )
        hygiene_deduction = 0.5 if has_trial_gap else 0.0
        pts = max(4.0, _r1(base_pts - hygiene_deduction))
        earned_points_sum += pts
        status = "good" if pts >= 12 else ("warn" if pts >= 9 else "risk")

        pillars.append(
            {
                "pillar_id": "margins_and_liquidity",
                "label": "Margins & Ledger Hygiene",
                "required_scope": "expenses_margins",
                "weight": 15,
                "points_earned": pts,
                "data_visible": True,
                "status": status,
                "headline_metric": f"{ebitda_mgn:.1f}% EBITDA | Stock ₹{prof['inventory']['closing_value']/1e5:.2f}L",
                "detail": (
                    f"{ebitda_mgn:.1f}% EBITDA margin & ₹{prof['inventory']['closing_value']/1e5:.2f}L closing stock; "
                    f"{len(prof['data_hygiene_notes'])} accounting hygiene note(s) logged."
                ),
            }
        )
        waterfall.append({"label": "Margins & Hygiene", "points": pts, "max_points": 15, "locked": False})

        if has_trial_gap:
            pre_sanction_questions.append(
                "Provide CA-reconciled opening balance sheet & stock schedule to bridge Tally opening trial difference."
            )
    else:
        pillars.append(
            {
                "pillar_id": "margins_and_liquidity",
                "label": "Margins & Ledger Hygiene",
                "required_scope": "expenses_margins",
                "weight": 15,
                "points_earned": None,
                "data_visible": False,
                "status": "LOCKED",
                "headline_metric": "Locked by Owner",
                "detail": "Request access to 'expenses_margins' to verify margins, inventory & audit hygiene.",
            }
        )
        waterfall.append({"label": "Margins & Hygiene", "points": 0, "max_points": 15, "locked": True})

    # Layer 3: Visibility-Aware Verdict & Deal Structurer
    confidence_pct = visible_weight
    missing_scopes = [p["required_scope"] for p in pillars if not p["data_visible"]]
    any_knockout = any(k["triggered"] for k in knockouts)
    verdict_cap_reasons: list[str] = []

    if confidence_pct < 70:
        verdict = "PROVISIONAL_NEED_DATA"
        verdict_title = f"Provisional — {len(missing_scopes)} Scope(s) Locked ({confidence_pct}% Confidence)"
        projected_score = round(earned_points_sum / confidence_pct * 100, 1) if confidence_pct > 0 else None
        recommended_offer = None
        if projected_score is not None and projected_score >= 78:
            verdict_cap_reasons.append(
                f"Provisional hold ({projected_score}/100 projected) because {len(missing_scopes)} critical scopes remain locked: {', '.join(missing_scopes)}."
            )
    else:
        if confidence_pct < 100:
            normalized_score = min(79.9, round(earned_points_sum / confidence_pct * 100, 1))
        else:
            normalized_score = round(earned_points_sum, 1)
        projected_score = normalized_score

        if any_knockout or normalized_score < 58:
            verdict = "DECLINE"
            verdict_title = "Decline Under Current Stress / Terms"
            recommended_offer = {
                "recommended_amount_inr": min(effective_loan, 2500000.0),
                "recommended_rate_pct": round(annual_rate_pct + 1.5, 2),
                "recommended_tenure_months": max(tenure_months, 60),
                "note": "Reduce ask or extend tenure to restore DSCR >= 1.20x and cash cushion.",
            }
        elif normalized_score >= 80 and not any(c["severity"] == "critical" for c in covenants):
            verdict = "APPROVE"
            verdict_title = "Approve — Standard Terms"
            recommended_offer = {
                "recommended_amount_inr": effective_loan,
                "recommended_rate_pct": round(max(11.5, annual_rate_pct - 0.5), 2),
                "recommended_tenure_months": tenure_months,
                "note": f"Full ₹{effective_loan/1e5:.1f}L term loan approved at preferred rate.",
            }
        else:
            verdict = "APPROVE_WITH_CONDITIONS"
            verdict_title = "Approve with Pre-Disbursement Conditions"
            if confidence_pct < 100:
                verdict_cap_reasons.append(
                    f"Score {projected_score}/100 capped at Conditional because {len(missing_scopes)} scope(s) remain locked ({', '.join(missing_scopes)})."
                )
            for cov in covenants:
                if cov["severity"] == "critical":
                    verdict_cap_reasons.append(f"Critical condition [{cov['code']}]: {cov['title']}.")
                elif cov["severity"] == "moderate":
                    verdict_cap_reasons.append(f"Risk monitor [{cov['code']}]: {cov['title']}.")
            rate_adj = annual_rate_pct if normalized_score >= 70 else round(annual_rate_pct + 0.75, 2)
            recommended_offer = {
                "recommended_amount_inr": effective_loan,
                "recommended_rate_pct": rate_adj,
                "recommended_tenure_months": max(tenure_months, 60) if normalized_score < 68 else tenure_months,
                "note": f"Sanction ₹{effective_loan/1e5:.1f}L term loan subject to pre-disbursement conditions.",
            }

    return {
        "inputs": {
            "loan_amount_inr": effective_loan,
            "annual_rate_pct": annual_rate_pct,
            "tenure_months": tenure_months,
            "revenue_stress_pct": revenue_stress_pct,
            "respect_consent": respect_consent,
        },
        "confidence_pct": confidence_pct,
        "score_earned": round(earned_points_sum, 1),
        "score_visible_max": visible_weight,
        "normalized_score": projected_score,
        "verdict": verdict,
        "verdict_title": verdict_title,
        "verdict_cap_reasons": verdict_cap_reasons,
        "missing_scopes": missing_scopes,
        "knockouts": knockouts,
        "pillars": pillars,
        "waterfall": waterfall,
        "structured_offer": recommended_offer,
        "covenants": covenants,
        "pre_sanction_questions": pre_sanction_questions,
        "proposed_emi_inr": finance_engine.f2(proposed_emi),
    }


def get_owner_readiness_levers(conn: sqlite3.Connection, consent: ConsentStore) -> dict[str, Any]:
    """Layer 4: Compute concrete counterfactual actions the owner can take to improve loan readiness."""
    loan_ask = finance_engine.get_requested_loan_amount(conn)
    base_full = evaluate_decision(
        conn, consent, loan_amount_inr=loan_ask, annual_rate_pct=12.5, tenure_months=60, respect_consent=False
    )
    after_ar = evaluate_decision(
        conn,
        consent,
        loan_amount_inr=loan_ask,
        annual_rate_pct=12.5,
        tenure_months=60,
        respect_consent=False,
        override_collect_overdue=True,
    )
    emi_48 = finance_engine.calc_emi_decimal(Decimal(str(loan_ask)), Decimal("12.5"), 48)
    emi_60 = finance_engine.calc_emi_decimal(Decimal(str(loan_ask)), Decimal("12.5"), 60)
    emi_72 = finance_engine.calc_emi_decimal(Decimal(str(loan_ask)), Decimal("12.5"), 72)

    lender_view = evaluate_decision(
        conn, consent, loan_amount_inr=loan_ask, annual_rate_pct=12.5, tenure_months=60, respect_consent=True
    )
    confidence_gain = 100 - lender_view["confidence_pct"]
    ar = finance_engine.get_receivables_aging(conn)
    overdue_amt = ar["overdue_gt_60_inr"]
    late_names = " & ".join(
        c["customer"].split()[0] for c in ar["customers"] if c["overdue_over_60"] > 0
    ) or "overdue buyers"

    levers = [
        {
            "lever_id": "collect_overdue_ar",
            "title": f"Follow up on {late_names} overdue bills" if overdue_amt > 0 else "Maintain timely buyer collections",
            "plain_description": (
                f"Collecting ₹{overdue_amt/1e5:.2f}L stuck >60 days across {late_names} removes your biggest bank red flag."
                if overdue_amt > 0
                else "Zero invoices overdue >60 days — keep sending timely reminders to preserve top rating."
            ),
            "score_delta": round((after_ar["score_earned"] - base_full["score_earned"]), 1) if overdue_amt > 0 else 0.0,
            "emi_impact_inr": 0,
            "target_action": "call_customer",
        },
        {
            "lever_id": "choose_60m_tenure",
            "title": "Keep 60-month (5 year) tenure instead of 48 months",
            "plain_description": f"Drops your monthly EMI from ₹{float(emi_48):,.0f} to ₹{float(emi_60):,.0f} (saves ₹{float(emi_48 - emi_60):,.0f}/mo; 72m saves another ₹{float(emi_60 - emi_72):,.0f}/mo).",
            "score_delta": 2.0,
            "emi_impact_inr": -round(float(emi_48 - emi_60)),
            "target_action": "open_simulator",
        },
        {
            "lever_id": "unlock_bank_confidence",
            "title": "Share pending scopes + confirm 25% machine margin",
            "plain_description": (
                f"Currently bank sees {lender_view['confidence_pct']}% of your score. Sharing remaining scopes boosts lender confidence +{confidence_gain}% to unlock an offer."
                if confidence_gain > 0
                else "All 6 scopes are shared (100% lender visibility). Keep machine proforma invoice ready for 25% margin verification."
            ),
            "score_delta": round(confidence_gain * 0.1, 1) if confidence_gain > 0 else 2.0,
            "emi_impact_inr": 0,
            "target_action": "open_vault",
        },
    ]

    return {
        "owner_true_score": base_full["score_earned"],
        "lender_visible_confidence_pct": lender_view["confidence_pct"],
        "lender_verdict": lender_view["verdict"],
        "potential_score": after_ar["score_earned"],
        "levers": levers,
    }
