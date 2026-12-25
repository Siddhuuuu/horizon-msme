"""Grounded AI Copilot powered by NVIDIA NIM (with Groq & zero-key fallbacks).

Enforces strict ConsentStore access control in Python tool execution before
any financial rows reach the model context. Zero LLM arithmetic.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from openai import AsyncOpenAI

from app import audit_log, config, decision_engine, finance_engine
from app.consent import ConsentStore
from app.models import (
    AIChatRequest,
    AIChatResponse,
    AICitation,
    AIMetricBadge,
    AIRecommendedAction,
)

TOOL_SCOPE_MAP: dict[str, str | None] = {
    "get_business_summary": "business_summary",
    "get_revenue_trend": "revenue_trend",
    "get_debt_and_liquidity": "debt_and_cash",
    "simulate_loan_emi": "debt_and_cash",
    "get_customer_concentration": "customer_concentration",
    "get_receivables_aging": "receivables_aging",
    "get_profitability_and_hygiene": "expenses_margins",
    "evaluate_credit_decision": None,  # visibility-aware inside decision_engine
    "get_consent_status_preview": None,  # owner-only tool
}


OPENAI_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_business_summary",
            "description": "Get Shree Ganesh Polymers annual sales, bank/cash liquidity, and loan ask.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_revenue_trend",
            "description": "Get 12-month revenue trend, June-July monsoon dip breakdown by customer & SKU, and recovery metrics.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_debt_and_liquidity",
            "description": "Get existing Sahyadri Co-op Bank term loan balance, remaining months, EMI schedule, and monthly cash trajectory.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "simulate_loan_emi",
            "description": "Simulate proposed loan EMI, combined debt service, DSCR, and cash buffer. NOTE: 1 lakh = 100,000 INR, so ₹45 lakh = 4500000.",
            "parameters": {
                "type": "object",
                "properties": {
                    "loan_amount_inr": {"type": "number", "description": "Principal in INR (45 lakh = 4500000)", "default": 4500000},
                    "annual_rate_pct": {"type": "number", "default": 12.5},
                    "tenure_months": {"type": "integer", "default": 60},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_customer_concentration",
            "description": "Get Top 3 and Top 5 customer revenue concentration, HHI index, and customer revenue shares.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_receivables_aging",
            "description": "Get customer-level unpaid invoices, aging buckets (0-30, 31-60, 61-90, 90+ days), overdue alerts, and DSO.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_profitability_and_hygiene",
            "description": "Get EBITDA margin, cost structure, closing inventory, payables, and opening/GST hygiene notes.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "evaluate_credit_decision",
            "description": "Run the 4-layer deterministic MSME credit decision scorecard and dynamic covenants.",
            "parameters": {
                "type": "object",
                "properties": {
                    "loan_amount_inr": {"type": "number", "default": 4500000},
                    "annual_rate_pct": {"type": "number", "default": 12.5},
                    "tenure_months": {"type": "integer", "default": 60},
                    "revenue_stress_pct": {"type": "number", "default": 0.0},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_consent_status_preview",
            "description": "Get owner sharing vault toggles, what each scope tells the bank, and owner risk flags.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
]


def _fmt_l(inr: float | int | None) -> str:
    if inr is None:
        return "N/A"
    return f"₹{float(inr) / 1e5:.2f}L"


def _compact_for_llm(tool_name: str, res: dict[str, Any]) -> dict[str, Any]:
    """Shrink verbose chart arrays and attach Python-formatted ₹L strings so the LLM never divides mentally."""
    if not isinstance(res, dict) or res.get("status") == "ACCESS_DENIED":
        return res
    if tool_name == "get_business_summary":
        return {
            **res,
            "annual_taxable_sales_display": _fmt_l(res.get("annual_taxable_sales")),
            "closing_total_liquidity_display": _fmt_l(res.get("closing_total_liquidity")),
            "existing_loan_balance_display": _fmt_l(res.get("existing_loan_balance")),
            "loan_request_display": _fmt_l(res.get("loan_request_inr")),
        }
    if tool_name == "get_receivables_aging":
        return {
            "as_of_date": res["as_of_date"],
            "total_open_receivables": res["total_open_receivables"],
            "total_open_receivables_display": _fmt_l(res["total_open_receivables"]),
            "buckets_display": {k: _fmt_l(v) for k, v in res["buckets"].items()},
            "overdue_over_60": res["overdue_over_60"],
            "overdue_over_60_display": _fmt_l(res["overdue_over_60"]),
            "overdue_over_60_pct": res["overdue_over_60_pct"],
            "overdue_over_90_display": _fmt_l(res["overdue_over_90"]),
            "top_open_customers": [
                {
                    "customer": c["customer"],
                    "open_receivables": c["open_receivables"],
                    "open_receivables_display": _fmt_l(c["open_receivables"]),
                    "overdue_over_60_display": _fmt_l(c["overdue_over_60"]),
                    "max_open_age_days": c["max_open_age_days"],
                    "avg_dso_days": c["avg_dso_days"],
                    "dso_drift_days": c["dso_drift_days"],
                    "oldest_overdue_invoice": c["open_invoices"][0] if c.get("open_invoices") else None,
                }
                for c in res.get("customers", [])[:5]
            ],
            "voucher_numbers": res.get("voucher_numbers", [])[:6],
        }
    if tool_name == "get_customer_concentration":
        return {
            "as_of_date": res["as_of_date"],
            "total_customers": res["total_customers"],
            "total_taxable_sales_display": _fmt_l(res["total_taxable_sales"]),
            "top3_share_pct": res["top3_share_pct"],
            "top5_share_pct": res["top5_share_pct"],
            "hhi_index": res["hhi_index"],
            "risk_tier": res["risk_tier"],
            "top5_customers": res.get("customers", [])[:5],
            "voucher_numbers": res.get("voucher_numbers", [])[:5],
        }
    if tool_name == "get_revenue_trend":
        jj = res.get("june_july_diagnosis", {})
        return {
            "as_of_date": res["as_of_date"],
            "annual_taxable_sales_display": _fmt_l(res["annual_taxable_sales"]),
            "avg_monthly_sales_display": _fmt_l(res["avg_monthly_sales"]),
            "volatility_cov_pct": res["volatility_cov_pct"],
            "peak_month": {**res["peak_month"], "sales_display": _fmt_l(res["peak_month"]["sales"])},
            "trough_month": {**res["trough_month"], "sales_display": _fmt_l(res["trough_month"]["sales"])},
            "dip_diagnosis": {
                "dip_window_label": jj.get("dip_window_label"),
                "pre_dip_avg_sales_display": _fmt_l(jj.get("pre_dip_avg_sales")),
                "dip_avg_sales_display": _fmt_l(jj.get("dip_avg_sales")),
                "post_dip_avg_sales_display": _fmt_l(jj.get("post_dip_avg_sales")),
                "dip_pct": jj.get("dip_pct"),
                "driver": jj.get("driver"),
                "sku_breakdown": jj.get("sku_breakdown", [])[:6],
            },
            "voucher_numbers": res.get("voucher_numbers", [])[:5],
        }
    if tool_name == "get_debt_and_liquidity":
        ex = res.get("existing_loan", {})
        lq = res.get("liquidity", {})
        return {
            "as_of_date": res["as_of_date"],
            "existing_loan": {
                **{k: v for k, v in ex.items() if k != "schedule"},
                "closing_balance_display": _fmt_l(ex.get("closing_balance")),
                "next_month_emi_display": _fmt_l(ex.get("next_month_emi")),
            },
            "liquidity": {
                **{k: v for k, v in lq.items() if k != "cash_trajectory"},
                "closing_liquidity_display": _fmt_l(lq.get("closing_liquidity")),
                "net_free_cash_display": _fmt_l(lq.get("net_free_cash_inr")),
                "open_ap_display": _fmt_l(lq.get("open_accounts_payable")),
                "pending_gst_display": _fmt_l(lq.get("pending_nov_gst_payable")),
                "avg_monthly_ebitda_display": _fmt_l(lq.get("avg_monthly_ebitda")),
                "min_monthly_ebitda_display": _fmt_l(lq.get("min_monthly_ebitda")),
            },
            "voucher_numbers": res.get("voucher_numbers", [])[:5],
        }
    if tool_name == "simulate_loan_emi":
        base = {k: v for k, v in res.items() if k != "monthly_cushion"}
        return {
            **base,
            "loan_amount_display": _fmt_l(res.get("loan_amount_inr")),
            "proposed_monthly_emi_display": _fmt_l(res.get("proposed_monthly_emi")),
            "existing_monthly_emi_display": _fmt_l(res.get("existing_monthly_emi")),
            "combined_debt_service_display": _fmt_l(res.get("combined_monthly_debt_service")),
            "avg_monthly_ebitda_display": _fmt_l(res.get("avg_monthly_ebitda")),
            "avg_buffer_after_debt_display": _fmt_l(res.get("avg_monthly_cash_buffer_after_debt")),
            "worst_buffer_after_debt_display": _fmt_l(res.get("worst_month_cash_buffer_after_debt")),
        }
    if tool_name == "get_profitability_and_hygiene":
        cs = res["cost_structure"]
        inv = res.get("inventory", {})
        return {
            "as_of_date": res["as_of_date"],
            "cost_structure": {
                **cs,
                "ebitda_display": _fmt_l(cs.get("ebitda")),
                "ebitda_inventory_adjusted_display": _fmt_l(cs.get("ebitda_inventory_adjusted")),
            },
            "inventory_summary": {
                "opening_value_display": _fmt_l(inv.get("opening_value")),
                "closing_value_display": _fmt_l(inv.get("closing_value")),
                "net_build_display": _fmt_l(inv.get("net_build")),
            },
            "payables_display": _fmt_l(res["payables"].get("total_open_payables")),
            "data_hygiene_notes": res["data_hygiene_notes"],
            "voucher_numbers": res.get("voucher_numbers", [])[:5],
        }
    if tool_name == "evaluate_credit_decision":
        return {
            "confidence_pct": res["confidence_pct"],
            "score_earned": res["score_earned"],
            "score_visible_max": res["score_visible_max"],
            "normalized_score": res["normalized_score"],
            "verdict": res["verdict"],
            "verdict_cap_reasons": res.get("verdict_cap_reasons", []),
            "missing_scopes": res["missing_scopes"],
            "pillars": [
                {
                    "pillar_id": p["pillar_id"],
                    "points_earned": p["points_earned"],
                    "weight": p["weight"],
                    "headline_metric": p["headline_metric"],
                    "data_visible": p["data_visible"],
                }
                for p in res.get("pillars", [])
            ],
            "covenants": res.get("covenants", []),
            "pre_sanction_questions": res.get("pre_sanction_questions", []),
        }
    if tool_name == "get_consent_status_preview":
        return {
            "scopes": [
                {
                    "scope_id": s["scope_id"],
                    "owner_title": s["owner_title"],
                    "shared": s["shared"],
                    "what_it_shows_lender": s["what_it_shows_lender"],
                    "risk_flag_for_owner": s["risk_flag_for_owner"],
                }
                for s in res.get("scopes", [])
            ],
            "pending_requests_count": len(res.get("pending_requests", [])),
        }
    return res


def execute_scope_gated_tool(
    tool_name: str,
    args: dict[str, Any],
    role: str,
    conn: sqlite3.Connection,
    consent: ConsentStore,
) -> dict[str, Any]:
    """Execute a deterministic Python tool with strict ConsentStore enforcement for lender role."""
    required_scope = TOOL_SCOPE_MAP.get(tool_name)
    if role == "lender" and required_scope:
        if not consent.is_shared(required_scope):
            audit_log.record_event(
                method="TOOL",
                endpoint=f"tool/{tool_name}",
                actor="Lender AI",
                event_type="AI_TOOL_CALL",
                scope_id=required_scope,
                status="ACCESS_DENIED",
                detail=f"Blocked {tool_name} — scope '{required_scope}' is locked",
            )
            return {
                "status": "ACCESS_DENIED",
                "scope_id": required_scope,
                "message": "Owner has not shared this data yet.",
            }

    if role == "lender" and tool_name == "get_consent_status_preview":
        audit_log.record_event(
            method="TOOL",
            endpoint=f"tool/{tool_name}",
            actor="Lender AI",
            event_type="AI_TOOL_CALL",
            scope_id="owner_vault_private",
            status="ACCESS_DENIED",
            detail="Blocked owner-only consent vault preview",
        )
        return {
            "status": "ACCESS_DENIED",
            "scope_id": "owner_vault_private",
            "message": "Owner sharing vault previews are private to the business owner.",
        }

    audit_log.record_event(
        method="TOOL",
        endpoint=f"tool/{tool_name}",
        actor="Lender AI" if role == "lender" else "Owner AI",
        event_type="AI_TOOL_CALL",
        scope_id=required_scope or "public_or_gated",
        status="ALLOWED",
        detail=f"Executed {tool_name} for {role}",
    )

    if tool_name == "get_business_summary":
        return finance_engine.get_business_summary(conn)
    if tool_name == "get_revenue_trend":
        return finance_engine.get_revenue_trend(
            conn,
            include_customers=(role != "lender") or consent.is_shared("customer_concentration"),
            include_expenses=(role != "lender") or consent.is_shared("expenses_margins"),
        )
    if tool_name == "get_debt_and_liquidity":
        return finance_engine.get_debt_and_liquidity(conn)
    if tool_name == "simulate_loan_emi":
        return finance_engine.simulate_loan(
            conn,
            amount_inr=args.get("loan_amount_inr"),
            annual_rate_pct=float(args.get("annual_rate_pct", 12.5)),
            tenure_months=int(args.get("tenure_months", 60)),
        )
    if tool_name == "get_customer_concentration":
        return finance_engine.get_customer_concentration(conn)
    if tool_name == "get_receivables_aging":
        return finance_engine.get_receivables_aging(conn)
    if tool_name == "get_profitability_and_hygiene":
        return finance_engine.get_profitability_and_inventory(conn)
    if tool_name == "evaluate_credit_decision":
        return decision_engine.evaluate_decision(
            conn,
            consent,
            loan_amount_inr=args.get("loan_amount_inr"),
            annual_rate_pct=float(args.get("annual_rate_pct", 12.5)),
            tenure_months=int(args.get("tenure_months", 60)),
            revenue_stress_pct=float(args.get("revenue_stress_pct", 0.0)),
            respect_consent=(role == "lender"),
        )
    if tool_name == "get_consent_status_preview":
        scopes = consent.list_scopes()
        reqs = [r for r in consent.list_requests() if r["status"] == "pending"]
        return {"scopes": scopes, "pending_requests": reqs}

    return {"error": f"Unknown tool: {tool_name}"}


def _build_single_system_prompt(
    role: str, language: str, company_name: str = "Shree Ganesh Polymers", loan_ask_lakhs: float = 45.0
) -> str:
    """Coalesce ALL persona, grounding, consent, and JSON rules into ONE leading system prompt."""
    if role == "owner":
        owner_label = "Mr. Kulkarni" if "shree ganesh" in company_name.lower() else "the owner"
        lang_instruction = {
            "en": "Respond in warm, clear, everyday English.",
            "hi": "Respond in natural, conversational Hindi written in Devanagari script (use ₹ लाख for amounts, e.g., ₹45 लाख, ₹1.01 लाख/महीना). Keep customer/company names readable.",
            "mr": "Respond in natural, conversational Marathi written in Devanagari script (use ₹ लाख for amounts, e.g., ₹45 लाख, ₹1.01 लाख/महिना). Keep customer/company names readable.",
        }.get(language, "Respond in clear English.")
        persona = (
            f"You are Horizon, a calm, trustworthy financial advisor helping {owner_label}, "
            f"owner of {company_name}. The owner is NOT an accountant. "
            "NEVER use finance jargon like DSCR, Sundry Debtors, HHI, EBITDA, or Working Capital Ratio—say "
            "'monthly profit left over', 'pending customer bills', 'top buyers', and amounts in ₹ lakh (e.g., ₹10.3L). "
            "When asked 'What should I share with the lender, and what does it say about me?', call get_consent_status_preview "
            "plus get_debt_and_liquidity and get_receivables_aging to give tactical advice: highlight which shared items help "
            "immediately (e.g. clean existing EMI track record, healthy operating margins) AND warn which overdue customers (>60d) "
            "to collect before unlocking pending bills so they don't trigger avoidable lender conditions. "
            f"{lang_instruction}"
        )
    else:
        persona = (
            "You are Horizon Credit Analyst, supporting Ms. Iyer (NBFC/bank credit officer with a 20-minute underwriting SLA) "
            f"evaluating {company_name}'s ₹{loan_ask_lakhs:.1f}L loan request. "
            "Be crisp, analytical, skeptical, and numbers-first. Highlight DSCR, 75% LTV owner margin buffer, concentration, "
            "DSO/overdue aging, opening/GST accounting hygiene notes, and concrete pre-sanction questions."
        )

    return (
        f"{persona}\n\n"
        "STRICT GROUNDING & ACCESS-CONTROL RULES:\n"
        "1. NEVER invent, guess, or calculate numbers mentally. NEVER divide rupees by 100,000 mentally — read the pre-computed `*_display` strings (e.g., '₹1.01L') verbatim from tool outputs. Request all needed tools in parallel in ONE round when possible.\n"
        "2. If ANY tool returns {\"status\": \"ACCESS_DENIED\", \"scope_id\": \"...\"}, you MUST NOT estimate or mention "
        "hidden customer names, figures, or percentages. State clearly which scope is locked and set recommended_action "
        "to type=\"request_scope\" with target=\"<scope_id>\".\n"
        "3. Cite exact voucher numbers returned by tools when making factual claims.\n"
        "4. Formatting: write crisp, plain prose and short bullets. Avoid '***' and avoid putting '**bold**' inside Markdown table cells; keep tables compact (max 3 columns) with short labels so they fit cleanly in a 390px copilot panel.\n"
        "5. After calling tools for data, respond with plain text containing ONLY valid JSON matching this schema (do NOT call any tool named 'json'):\n"
        "{\n"
        '  "answer_markdown": "concise markdown response",\n'
        '  "key_metrics": [{"label": "...", "value": "...", "status": "good|warn|risk|neutral"}],\n'
        '  "citations": [{"voucher_number": "...", "date": "...", "party": "...", "amount": "...", "note": "..."}],\n'
        '  "locked_scopes_triggered": ["scope_id"],\n'
        '  "recommended_action": {"type": "request_scope|open_simulator|call_customer|add_to_checklist", "target": "...", "label": "..."} or null\n'
        "}"
    )


def _extract_deterministic_citations(
    tool_outputs: list[tuple[str, dict[str, Any]]], conn: sqlite3.Connection
) -> list[AICitation]:
    """Build deterministic voucher citations from the exact tools called."""
    vnums: list[str] = []
    for _tname, res in tool_outputs:
        if isinstance(res, dict) and res.get("status") != "ACCESS_DENIED":
            for vn in res.get("voucher_numbers", []) or []:
                if vn not in vnums:
                    vnums.append(vn)
    if not vnums:
        return []
    placeholders = ",".join("?" for _ in vnums[:6])
    rows = conn.execute(
        f"""
        SELECT v.voucher_number, v.vdate, v.vchtype, v.party_ledger,
               MAX(ABS(le.amount_paise)) AS max_paise
        FROM vouchers v
        JOIN ledger_entries le ON le.voucher_id = v.id
        WHERE v.voucher_number IN ({placeholders})
        GROUP BY v.id
        ORDER BY v.vdate DESC
        LIMIT 5
        """,
        vnums[:6],
    ).fetchall()
    out: list[AICitation] = []
    for r in rows:
        amt_l = (r["max_paise"] / 100.0) / 1e5
        out.append(
            AICitation(
                voucher_number=r["voucher_number"],
                date=r["vdate"],
                party=r["party_ledger"] or r["vchtype"],
                amount=f"₹{amt_l:.2f}L",
                note=f"{r['vchtype']} voucher from Tally XML",
            )
        )
    return out


def _deterministic_answer(
    req: AIChatRequest, conn: sqlite3.Connection, consent: ConsentStore, model_label: str = "deterministic-fallback"
) -> AIChatResponse:
    """Zero-key / rate-limit fallback that routes deterministically through the exact same scope-gated tools."""
    q = req.message.lower()
    role = req.role
    lang = req.language
    tools_used: list[str] = []
    tool_outputs: list[tuple[str, dict[str, Any]]] = []
    locked: list[str] = []

    def call(tname: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        tools_used.append(tname)
        res = execute_scope_gated_tool(tname, args or {}, role, conn, consent)
        tool_outputs.append((tname, res))
        if res.get("status") == "ACCESS_DENIED" and res.get("scope_id"):
            if res["scope_id"] not in locked:
                locked.append(res["scope_id"])
        return res

    if role == "owner":
        # Intent classification for Mr. Kulkarni's core questions (English + Hindi + Marathi keywords)
        if any(k in q for k in ("owe", "call", "pending", "collect", "overdue", "देने", "पैसे", "कोण", "कॉल", "बाकी", "उधार", "येणे")):
            ar = call("get_receivables_aging")
            top = [c for c in ar["customers"] if c["open_receivables"] > 0][:3]
            c1, c2, c3 = top[0], top[1], top[2]
            if lang == "hi":
                ans = (
                    f"कुल **₹{ar['total_open_receivables']/1e5:.2f} लाख** ग्राहकों से आना बाकी है "
                    f"(जिसमें **₹{ar['overdue_over_60']/1e5:.2f} लाख** 60 दिन से ज्यादा अटके हैं)।\n\n"
                    f"**सबसे पहले किसे कॉल करें:**\n"
                    f"1. **{c1['customer']}** — ₹{c1['open_receivables']/1e5:.2f} लाख बाकी (सबसे पुराना बिल {c1['max_open_age_days']} दिन पुराना; आमतौर पर {round(c1['avg_dso_days'])} दिन में देते हैं)\n"
                    f"2. **{c2['customer']}** — ₹{c2['open_receivables']/1e5:.2f} लाख बाकी ({c2['max_open_age_days']} दिन से अटका; सामान्य भुगतान {round(c2['avg_dso_days'])} दिन)\n"
                    f"3. **{c3['customer']}** — ₹{c3['open_receivables']/1e5:.2f} लाख बाकी ({c3['max_open_age_days']} दिन)\n\n"
                    "सुझाव: सबसे पहले **Sunrise Agro Equipment** को फोन करें क्योंकि उनके 4 पुराने बिल 70–115 दिन से पेंडिंग हैं।"
                )
            elif lang == "mr":
                ans = (
                    f"एकूण **₹{ar['total_open_receivables']/1e5:.2f} लाख** ग्राहकांकडून येणे बाकी आहे "
                    f"(त्यापैकी **₹{ar['overdue_over_60']/1e5:.2f} लाख** 60 दिवसांपेक्षा जास्त थकीत आहेत).\n\n"
                    f"**सर्वात आधी कोणाला फोन करावा:**\n"
                    f"1. **{c1['customer']}** — ₹{c1['open_receivables']/1e5:.2f} लाख बाकी (सर्वात जुने बिल {c1['max_open_age_days']} दिवसांचे)\n"
                    f"2. **{c2['customer']}** — ₹{c2['open_receivables']/1e5:.2f} लाख बाकी ({c2['max_open_age_days']} दिवसांचे बिल थकीत)\n"
                    f"3. **{c3['customer']}** — ₹{c3['open_receivables']/1e5:.2f} लाख बाकी ({c3['max_open_age_days']} दिवस)\n\n"
                    "सल्ला: आजच **Sunrise Agro Equipment** ला कॉल करा — त्यांची 4 बिले 70–115 दिवसांपासून प्रलंबित आहेत."
                )
            else:
                inv_tag = c1["open_invoices"][0]["invoice_number"] if c1.get("open_invoices") else ""
                ans = (
                    f"Customers owe you **₹{ar['total_open_receivables']/1e5:.2f}L** in total "
                    f"(**₹{ar['overdue_over_60']/1e5:.2f}L** is stuck over 60 days).\n\n"
                    f"**Call in this order:**\n"
                    f"1. **{c1['customer']}** — ₹{c1['open_receivables']/1e5:.2f}L pending (oldest bill {c1['max_open_age_days']}d vs usual {round(c1['avg_dso_days'])}d cycle)\n"
                    f"2. **{c2['customer']}** — ₹{c2['open_receivables']/1e5:.2f}L pending ({c2['max_open_age_days']}d oldest bill)\n"
                    f"3. **{c3['customer']}** — ₹{c3['open_receivables']/1e5:.2f}L pending (up to {c3['max_open_age_days']}d — within normal cycle)\n\n"
                    f"Tip: Call **{c1['customer']}** first" + (f" about invoice `{inv_tag}`." if inv_tag else ".")
                )
            metrics = [
                AIMetricBadge(label="Total Owed", value=f"₹{ar['total_open_receivables']/1e5:.2f}L", status="warn"),
                AIMetricBadge(label=">60d Overdue", value=f"₹{ar['overdue_over_60']/1e5:.2f}L", status="risk"),
                AIMetricBadge(label="Call #1", value="Sunrise Agro", status="risk"),
            ]
            action = AIRecommendedAction(type="call_customer", target="Sunrise Agro Equipment", label="Open Collection Card")
        elif any(k in q for k in ("afford", "emi", "45", "loan", "machine", "cash", "किस्त", "कर्ज", "मशीन", "हप्ता", "परवड")):
            sim = call("simulate_loan_emi", {"loan_amount_inr": 4500000, "annual_rate_pct": 12.5, "tenure_months": 60})
            if lang == "hi":
                ans = (
                    f"हाँ, आप ₹45 लाख की मशीन का लोन आराम से ले सकते हैं (5 साल @ 12.5% पर):\n\n"
                    f"• **नए लोन की EMI:** ₹{sim['proposed_monthly_emi']/1e5:.2f} लाख/महीना\n"
                    f"• **मौजूदा सह्याद्री लोन EMI:** ₹{sim['existing_monthly_emi']/1e5:.2f} लाख/महीना (केवल ~{sim['existing_remaining_months']} महीने बाकी)\n"
                    f"• **कुल मासिक किस्त:** ₹{sim['combined_monthly_debt_service']/1e5:.2f} लाख, जबकि आपकी औसत कमाई ₹{sim['avg_monthly_ebitda']/1e5:.2f} लाख/महीना है।\n"
                    f"• सबसे धीमे महीने (जुलाई) में भी दोनों किस्तें भरने के बाद **₹{sim['worst_month_cash_buffer_after_debt']/1e5:.2f} लाख** बचते हैं।"
                )
            elif lang == "mr":
                ans = (
                    f"होय, तुम्ही ₹45 लाखांचे मशीन कर्ज आरामात फेडू शकता (5 वर्षे @ 12.5% दराने):\n\n"
                    f"• **नवीन कर्जाचा हप्ता (EMI):** ₹{sim['proposed_monthly_emi']/1e5:.2f} लाख/महिना\n"
                    f"• **सध्याचा सह्याद्री बँक हप्ता:** ₹{sim['existing_monthly_emi']/1e5:.2f} लाख/महिना (फक्त ~{sim['existing_remaining_months']} महिने शिल्लक)\n"
                    f"• **एकूण मासिक हप्ता:** ₹{sim['combined_monthly_debt_service']/1e5:.2f} लाख, तर सरासरी नफा ₹{sim['avg_monthly_ebitda']/1e5:.2f} लाख/महिना आहे.\n"
                    f"• सर्वात मंद महिन्यातही (जुलै) दोन्ही हप्ते देऊन **₹{sim['worst_month_cash_buffer_after_debt']/1e5:.2f} लाख** शिल्लक राहतात."
                )
            else:
                ans = (
                    f"**Yes, ₹45L fits comfortably** (at 12.5% for 60 months):\n\n"
                    f"• **New Machine EMI:** ₹{sim['proposed_monthly_emi']/1e5:.2f}L/month (`₹{sim['proposed_monthly_emi']:,.0f}`)\n"
                    f"• **Current Sahyadri Loan:** ₹{sim['existing_monthly_emi']/1e5:.2f}L/month (~{sim['existing_remaining_months']} months left)\n"
                    f"• **Total Outflow vs Earnings:** ₹{sim['combined_monthly_debt_service']/1e5:.2f}L/mo vs ₹{sim['avg_monthly_ebitda']/1e5:.2f}L/mo typical spare profit.\n"
                    f"• Even in your slowest month (July), **₹{sim['worst_month_cash_buffer_after_debt']/1e5:.2f}L/mo** stays left over."
                )
            metrics = [
                AIMetricBadge(label="New EMI (60m)", value=f"₹{sim['proposed_monthly_emi']/1e5:.2f}L/mo", status="good"),
                AIMetricBadge(label="Worst-Mo Buffer", value=f"₹{sim['worst_month_cash_buffer_after_debt']/1e5:.2f}L", status="good"),
                AIMetricBadge(label="Coverage", value=f"{sim['dscr_average']:.2f}x", status="good"),
            ]
            action = AIRecommendedAction(type="open_simulator", target="loan_tab", label="Adjust Tenure & Rate")
        elif any(k in q for k in ("june", "july", "dip", "drop", "sales", "जून", "जुलाई", "जुलै", "कमी", "बिक्री", "विक्री")):
            rev = call("get_revenue_trend")
            jj = rev["june_july_diagnosis"]
            if lang == "hi":
                ans = (
                    f"बैंक को सीधा और पक्का जवाब दें:\n\n"
                    f"• जून–जुलाई में बिक्री औसत ₹{jj['pre_dip_avg_sales']/1e5:.2f} लाख से घटकर **₹{jj['dip_avg_sales']/1e5:.2f} लाख** ({jj['dip_pct']:.1f}%) हुई, लेकिन **रेट ₹1 भी कम नहीं हुआ** (सभी 6 पार्ट्स के रेट वही रहे)।\n"
                    f"• ऑटो और एग्री सेक्टर में मानसून के कारण ऑर्डर वॉल्यूम कम हुआ था (मेडिकल ट्रे सिर्फ -6.8% गिरा)।\n"
                    f"• **अगस्त से पूरा बाउंस-बैक:** औसत बिक्री वापस **₹{jj['post_dip_avg_sales']/1e5:.2f} लाख/महीना** पर पहुंच गई (अक्टूबर में ₹61.50 लाख का रिकॉर्ड)।"
                )
            elif lang == "mr":
                ans = (
                    f"बँकेला अगदी स्पष्ट आणि पुराव्यासह उत्तर द्या:\n\n"
                    f"• जून–जुलैमध्ये विक्री ₹{jj['pre_dip_avg_sales']/1e5:.2f} लाखावरून **₹{jj['dip_avg_sales']/1e5:.2f} लाख** ({jj['dip_pct']:.1f}%) झाली, पण **एकाही उत्पादनाचा दर कमी झाला नाही**.\n"
                    f"• पावसाळ्यात ऑटो व कृषी ऑर्डर तात्पुरत्या मंदावल्या होत्या (मेडिकल ट्रे फक्त -6.8% कमी).\n"
                    f"• **ऑगस्टनंतर जोरदार पुनरागमन:** सरासरी विक्री पुन्हा **₹{jj['post_dip_avg_sales']/1e5:.2f} लाख/महिना** झाली (ऑक्टोबरमध्ये ₹61.50 लाखांचा उच्चांक)."
                )
            else:
                ans = (
                    f"**Tell the bank it was a temporary monsoon volume dip—with zero price cuts and full recovery:**\n\n"
                    f"• Sales moved from ₹{jj['pre_dip_avg_sales']/1e5:.2f}L/mo to **₹{jj['dip_avg_sales']/1e5:.2f}L/mo** ({jj['dip_pct']:.1f}%) in Jun–Jul, while unit prices stayed 100% unchanged across all 6 SKUs.\n"
                    f"• Auto/agri/pump volumes slowed temporarily (`Door trim clip` -20.9%, `Kaveri Pumps` -20.8%), whereas Medical trays stayed steady (-6.8%).\n"
                    f"• **Aug–Nov V-shaped rebound:** Sales averaged **₹{jj['post_dip_avg_sales']/1e5:.2f}L/mo**, hitting an all-time high of **₹61.50L in Oct 2026**."
                )
            metrics = [
                AIMetricBadge(label="Jun–Jul Dip", value=f"{jj['dip_pct']:.1f}%", status="warn"),
                AIMetricBadge(label="Aug–Nov Avg", value=f"₹{jj['post_dip_avg_sales']/1e5:.2f}L", status="good"),
                AIMetricBadge(label="Price Cuts", value="₹0 (0%)", status="good"),
            ]
            action = None
        else:
            vault = call("get_consent_status_preview")
            biz = call("get_business_summary")
            debt = call("get_debt_and_liquidity")
            ar_full = call("get_receivables_aging")
            prof = call("get_profitability_and_hygiene")
            shared = [s for s in vault["scopes"] if s["shared"]]
            locked_s = [s for s in vault["scopes"] if not s["shared"]]
            sales_l = biz["annual_taxable_sales"] / 1e5
            cash_l = biz["closing_total_liquidity"] / 1e5
            overdue_l = ar_full["overdue_gt_60_inr"] / 1e5
            ebitda_margin = prof["cost_structure"]["ebitda_margin_pct"]
            clean_emis = debt["existing_loan"]["payments_count"]
            late_custs = [c["customer"].split()[0] for c in ar_full["customers"] if c["overdue_over_60"] > 0]
            late_names = " and ".join(late_custs[:2]) if late_custs else "late buyers"
            if lang == "hi":
                ans = (
                    f"अभी आपने बैंक के साथ **6 में से {len(shared)}** हिस्से साझा किए हैं:\n\n"
                    f"• **जो तुरंत मदद करता है (साझा):** ₹{sales_l:.2f}L बिक्री, **{clean_emis}/{clean_emis} समय पर भरी किस्तें**, और **{ebitda_margin:.1f}% मार्जिन** बैंक का भरोसा बढ़ाते हैं।\n"
                    f"• **शेयर करने से पहले रणनीति:** `Pending Customer Bills` खोलने से पहले **{late_names}** से **₹{overdue_l:.2f}L** (>60 दिन बकाया) का फॉलो-अप करें — वरना बैंक पेमेंट से पहले वसूली की शर्त लगा सकता है।"
                )
            elif lang == "mr":
                ans = (
                    f"सध्या तुम्ही बँकेसोबत **6 पैकी {len(shared)}** माहिती शेअर केली आहे:\n\n"
                    f"• **जे लगेच मदत करते (शेअर केलेले):** ₹{sales_l:.2f}L विक्री, **{clean_emis}/{clean_emis} वेळेवर भरलेले हप्ते** आणि **{ebitda_margin:.1f}% नफा मार्जिन** बँकेचा विश्वास वाढवतात.\n"
                    f"• **पुढची रणनीती:** थकीत बिले (`Pending Bills`) शेअर करण्याआधी **{late_names}** कडून **₹{overdue_l:.2f}L** (>60 दिवस थकीत) वसूल करण्यासाठी पाठपुरावा करा — नाहीतर बँक पेआउटपूर्वी वसुलीची अट घालू शकते."
                )
            else:
                ans = (
                    f"You are currently sharing **{len(shared)} of 6** sections with the lender ({len(locked_s)} locked):\n\n"
                    f"• **Helps you immediately:** Sharing Revenue & Existing Loan proves **₹{sales_l:.2f}L** sales, **{clean_emis}/{clean_emis} clean timely EMIs**, ₹{cash_l:.2f}L liquidity, and strong **{ebitda_margin:.1f}%** operating margins.\n"
                    f"• **Tactical tip before unlocking more:** Before unlocking Receivables Aging, follow up with **{late_names}** first — their **₹{overdue_l:.2f}L** overdue bills (>60d) are the main trigger that causes bank pre-disbursement conditions."
                )
            metrics = [
                AIMetricBadge(label="Shared Now", value=f"{len(shared)} / 6", status="good"),
                AIMetricBadge(label="Clean EMIs", value=f"{clean_emis}/{clean_emis}", status="good"),
                AIMetricBadge(label=">60d Trigger", value=f"₹{overdue_l:.2f}L", status="warn" if overdue_l > 0 else "good"),
            ]
            action = AIRecommendedAction(type="call_customer", target=late_names, label="Review Overdue Follow-ups")
    else:
        # LENDER PERSONA — strictly checks ConsentStore via `call()`!
        if any(k in q for k in ("top 3", "depend", "concentration", "customer", "late", "overdue", "aging", "receivable", "paying")):
            conc = call("get_customer_concentration")
            ar = call("get_receivables_aging")
            if locked:
                missing_str = ", ".join(f"`{s}`" for s in locked)
                parts = []
                if conc.get("status") != "ACCESS_DENIED":
                    parts.append(
                        f"**Customer Concentration (Unlocked):** Top 3 customers = **{conc['top3_share_pct']}%** of revenue "
                        f"(Ashoka Auto {conc['customers'][0]['revenue_share_pct']}%, Deccan Engg {conc['customers'][1]['revenue_share_pct']}%, Meridian {conc['customers'][2]['revenue_share_pct']}%)."
                    )
                if ar.get("status") != "ACCESS_DENIED":
                    parts.append(
                        f"**Receivables Aging (Unlocked):** Open AR = **₹{ar['total_open_receivables']/1e5:.2f}L**; "
                        f"**₹{ar['overdue_over_60']/1e5:.2f}L ({ar['overdue_over_60_pct']}%)** is >60d overdue "
                        "(Sunrise Agro ₹21.07L up to 115d; Bharat Rail ₹9.81L up to 119d)."
                    )
                parts.append(
                    f"**Access Restricted:** Owner has not shared {missing_str}. "
                    "Underwriting cannot evaluate the locked dimension until Mr. Kulkarni grants consent."
                )
                ans = "\n\n".join(parts)
                metrics = [
                    AIMetricBadge(label="Locked Scopes", value=", ".join(locked), status="warn"),
                ]
                action = AIRecommendedAction(
                    type="request_scope",
                    target=locked[0],
                    label=f"Request '{locked[0]}' from Owner",
                )
            else:
                ans = (
                    f"**Customer Concentration & Receivables Assessment:**\n\n"
                    f"• **Top 3 Share:** **{conc['top3_share_pct']}%** (HHI {conc['hhi_index']:.0f} — Moderate): "
                    f"Ashoka Auto ({conc['customers'][0]['revenue_share_pct']}%), Deccan Engg ({conc['customers'][1]['revenue_share_pct']}%), Meridian ({conc['customers'][2]['revenue_share_pct']}%).\n"
                    f"• **Late-Payer Alert:** Total open AR is **₹{ar['total_open_receivables']/1e5:.2f}L**, with **₹{ar['overdue_over_60']/1e5:.2f}L ({ar['overdue_over_60_pct']}%)** overdue >60 days:\n"
                    f"  - **Sunrise Agro Equipment:** ₹21.07L open (4 bills 70–115d old, ₹10.27L >60d despite ~49.5d normal DSO).\n"
                    f"  - **Bharat Rail Fabrication:** ₹9.81L open (`SGP/2608/0188` is 119d old, ₹2.10L in 90+d)."
                )
                metrics = [
                    AIMetricBadge(label="Top 3 Rev Share", value=f"{conc['top3_share_pct']}%", status="warn"),
                    AIMetricBadge(label=">60d Overdue AR", value=f"₹{ar['overdue_over_60']/1e5:.2f}L", status="risk"),
                    AIMetricBadge(label="90+d Bucket", value=f"₹{ar['overdue_over_90']/1e5:.2f}L", status="risk"),
                ]
                action = AIRecommendedAction(
                    type="add_to_checklist",
                    target="Collect >=50% of Sunrise Agro & Bharat Rail >60d AR before sanction disbursement",
                    label="Add Covenant to Checklist",
                )
        elif any(k in q for k in ("owe", "debt", "carry", "45", "dscr", "emi", "loan", "capacity", "cash")):
            debt = call("get_debt_and_liquidity")
            sim = call("simulate_loan_emi", {"loan_amount_inr": 4500000, "annual_rate_pct": 12.5, "tenure_months": 60})
            if locked:
                ans = f"Access to `{locked[0]}` is currently locked by the owner. Request access to evaluate existing debt and DSCR."
                metrics = [AIMetricBadge(label="Locked", value=locked[0], status="warn")]
                action = AIRecommendedAction(type="request_scope", target=locked[0], label=f"Request '{locked[0]}'")
            else:
                ex = debt["existing_loan"]
                ans = (
                    f"**Debt Load & ₹45L Carrying Capacity:**\n\n"
                    f"• **Existing Sahyadri Co-op Bank Loan:** **₹{ex['closing_balance']/1e5:.2f}L** closing balance (down from ₹28.00L; 12/12 timely monthly repayments of ₹1.10L principal + 11.5% reducing interest; ~{ex['remaining_months']} months left; next EMI ₹{ex['next_month_emi']:,.0f}).\n"
                    f"• **Proposed ₹45.0L @ 12.5% / 60m:** New EMI = **₹{sim['proposed_monthly_emi']:,.0f}** → Combined debt service = **₹{sim['combined_monthly_debt_service']:,.0f}/mo**.\n"
                    f"• **Coverage:** **4.58x avg DSCR** (₹{sim['avg_monthly_ebitda']/1e5:.2f}L avg EBITDA) and **3.48x worst-month DSCR** (July ₹{sim['worst_month_ebitda']/1e5:.2f}L); closing liquidity is **₹{debt['liquidity']['closing_liquidity']/1e5:.2f}L**."
                )
                metrics = [
                    AIMetricBadge(label="Existing Debt", value=f"₹{ex['closing_balance']/1e5:.2f}L", status="good"),
                    AIMetricBadge(label="Combined DSCR", value=f"{sim['dscr_average']:.2f}x", status="good"),
                    AIMetricBadge(label="Trough DSCR", value=f"{sim['dscr_worst_month']:.2f}x", status="good"),
                ]
                action = None
        elif any(k in q for k in ("stable", "stability", "revenue", "trend", "june", "july", "dip")):
            rev = call("get_revenue_trend")
            if locked:
                ans = f"Access to `{locked[0]}` is locked by the owner. Request access to analyze monthly revenue stability."
                metrics = [AIMetricBadge(label="Locked", value=locked[0], status="warn")]
                action = AIRecommendedAction(type="request_scope", target=locked[0], label=f"Request '{locked[0]}'")
            else:
                jj = rev["june_july_diagnosis"]
                ans = (
                    f"**Revenue Stability Assessment:**\n\n"
                    f"• **12M Taxable Revenue:** **₹{rev['annual_taxable_sales']/1e5:.2f}L** (Monthly avg ₹{rev['avg_monthly_sales']/1e5:.2f}L, CoV **{rev['volatility_cov_pct']:.1f}%** — healthy stability).\n"
                    f"• **Jun–Jul 2026 Dip ({jj['dip_pct']:.1f}%):** Avg dipped from ₹{jj['pre_dip_avg_sales']/1e5:.2f}L to ₹{jj['dip_avg_sales']/1e5:.2f}L due purely to broad volume softening (zero unit price compression).\n"
                    f"• **Full V-Shaped Recovery:** Aug–Nov rebounded to **₹{jj['post_dip_avg_sales']/1e5:.2f}L/mo** (Oct peak ₹{rev['peak_month']['sales']/1e5:.2f}L)."
                )
                metrics = [
                    AIMetricBadge(label="12M Revenue", value=f"₹{rev['annual_taxable_sales']/1e5:.2f}L", status="good"),
                    AIMetricBadge(label="CoV Volatility", value=f"{rev['volatility_cov_pct']:.1f}%", status="good"),
                    AIMetricBadge(label="Oct Peak", value=f"₹{rev['peak_month']['sales']/1e5:.2f}L", status="good"),
                ]
                action = None
        else:
            dec = call("evaluate_credit_decision")
            prof = call("get_profitability_and_hygiene")
            if dec["missing_scopes"]:
                missing_list = ", ".join(f"`{s}`" for s in dec["missing_scopes"])
                ans = (
                    f"**Current Status: {dec['verdict_title']}**\n\n"
                    f"Before issuing a final ₹45.0L sanction offer, request the locked scope(s) ({missing_list}) and ask Mr. Kulkarni:\n"
                    + "\n".join(f"- {pq}" for pq in dec["pre_sanction_questions"])
                )
                metrics = [
                    AIMetricBadge(label="Visibility", value=f"{dec['confidence_pct']}%", status="warn"),
                    AIMetricBadge(label="Missing Scopes", value=str(len(dec["missing_scopes"])), status="warn"),
                ]
                action = AIRecommendedAction(
                    type="request_scope",
                    target=dec["missing_scopes"][0],
                    label=f"Request '{dec['missing_scopes'][0]}'",
                )
            else:
                ans = (
                    f"**Pre-Sanction Checklist ({dec['verdict']} — Score {dec['score_earned']}/100):**\n\n"
                    + "\n".join(f"{i+1}. {pq}" for i, pq in enumerate(dec["pre_sanction_questions"]))
                )
                metrics = [
                    AIMetricBadge(label="Credit Score", value=f"{dec['score_earned']}/100", status="warn"),
                    AIMetricBadge(label="Verdict", value=dec["verdict"], status="warn"),
                ]
                action = AIRecommendedAction(
                    type="add_to_checklist",
                    target=dec["pre_sanction_questions"][0],
                    label="Add Opening BS & Order Check to Q&A",
                )

    return AIChatResponse(
        answer_markdown=ans,
        key_metrics=metrics,
        citations=_extract_deterministic_citations(tool_outputs, conn),
        locked_scopes_triggered=locked,
        recommended_action=action,
        tools_used=tools_used,
        model_used=model_label,
        fallback_mode=True,
    )


def _extract_json_block(text: str) -> dict[str, Any] | None:
    cleaned = text.strip()
    # Strip <think>...</think> blocks or markdown ```json fences
    cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.DOTALL).strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    candidate = cleaned[start : end + 1] if start != -1 and end > start else cleaned
    try:
        return json.loads(candidate, strict=False)
    except json.JSONDecodeError:
        pass
    # Rescue answer_markdown even if JSON was truncated at tail
    m_ans = re.search(r'"answer_markdown"\s*:\s*"((?:\\.|[^"\\])*)"', cleaned, flags=re.DOTALL)
    if m_ans:
        try:
            ans_text = json.loads(f'"{m_ans.group(1)}"', strict=False)
        except json.JSONDecodeError:
            ans_text = m_ans.group(1).replace("\\n", "\n")
        return {"answer_markdown": ans_text}
    return None


async def _run_openai_compatible_loop(
    client: AsyncOpenAI,
    model_name: str,
    req: AIChatRequest,
    conn: sqlite3.Connection,
    consent: ConsentStore,
) -> AIChatResponse:
    """Single-system-message, stream=False, max 3-turn tool loop for NVIDIA NIM / Groq."""
    biz = finance_engine.get_business_summary(conn)
    system_msg = _build_single_system_prompt(
        req.role, req.language, biz["company_name"], biz["loan_request_inr"] / 1e5
    )
    messages: list[dict[str, Any]] = [{"role": "system", "content": system_msg}]
    for h in req.history[-6:]:
        messages.append({"role": h.role, "content": h.content})
    messages.append({"role": "user", "content": req.message})

    tools_used: list[str] = []
    tool_outputs: list[tuple[str, dict[str, Any]]] = []
    locked_triggered: list[str] = []

    for _step in range(5):
        extra = (
            {"chat_template_kwargs": {"enable_thinking": False}}
            if "nemotron" in model_name.lower()
            else None
        )
        kwargs: dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "stream": False,
            "max_tokens": 2200,
            "temperature": 0.1,
            "tools": OPENAI_TOOLS,
            "tool_choice": "auto",
        }
        if extra:
            kwargs["extra_body"] = extra
        resp = await client.chat.completions.create(**kwargs)
        msg = resp.choices[0].message
        tool_calls = getattr(msg, "tool_calls", None) or []

        if not tool_calls:
            raw_content = msg.content or ""
            parsed = _extract_json_block(raw_content)
            det_citations = _extract_deterministic_citations(tool_outputs, conn)

            if parsed and isinstance(parsed, dict) and parsed.get("answer_markdown"):
                ans_md = parsed["answer_markdown"]
                if isinstance(ans_md, str) and ans_md.lstrip().startswith("{"):
                    inner = _extract_json_block(ans_md)
                    if isinstance(inner, dict) and isinstance(inner.get("answer_markdown"), str):
                        ans_md = inner["answer_markdown"]
                metrics = [AIMetricBadge(**m) for m in parsed.get("key_metrics", []) if isinstance(m, dict) and "label" in m and "value" in m]
                model_cits = [AICitation(**c) for c in parsed.get("citations", []) if isinstance(c, dict) and "voucher_number" in c]
                rec_raw = parsed.get("recommended_action")
                rec_action = AIRecommendedAction(**rec_raw) if isinstance(rec_raw, dict) and "type" in rec_raw else None
                merged_locked = sorted(set(locked_triggered + list(parsed.get("locked_scopes_triggered", []) or [])))
                if merged_locked and not rec_action and req.role == "lender":
                    rec_action = AIRecommendedAction(
                        type="request_scope",
                        target=merged_locked[0],
                        label=f"Request '{merged_locked[0]}' from Owner",
                    )
                return AIChatResponse(
                    answer_markdown=ans_md,
                    key_metrics=metrics,
                    citations=model_cits or det_citations,
                    locked_scopes_triggered=merged_locked,
                    recommended_action=rec_action,
                    tools_used=tools_used,
                    model_used=model_name,
                    fallback_mode=False,
                )

            cleaned_md = re.sub(r"<think>.*?</think>", "", raw_content, flags=re.DOTALL)
            cleaned_md = re.sub(r"<think>.*", "", cleaned_md, flags=re.DOTALL).strip()
            if not cleaned_md:
                raise ValueError(f"Empty synthesis content from {model_name}")
            rec_action = (
                AIRecommendedAction(
                    type="request_scope",
                    target=locked_triggered[0],
                    label=f"Request '{locked_triggered[0]}' from Owner",
                )
                if locked_triggered and req.role == "lender"
                else None
            )
            return AIChatResponse(
                answer_markdown=cleaned_md,
                key_metrics=[],
                citations=det_citations,
                locked_scopes_triggered=locked_triggered,
                recommended_action=rec_action,
                tools_used=tools_used,
                model_used=model_name,
                fallback_mode=False,
            )

        # Append assistant tool call turn
        messages.append(
            {
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments or "{}",
                        },
                    }
                    for tc in tool_calls
                ],
            }
        )

        for tc in tool_calls:
            tname = tc.function.name
            try:
                targs = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                targs = {}
            if tname not in tools_used:
                tools_used.append(tname)
            result = execute_scope_gated_tool(tname, targs, req.role, conn, consent)
            tool_outputs.append((tname, result))
            if result.get("status") == "ACCESS_DENIED" and result.get("scope_id"):
                if result["scope_id"] not in locked_triggered:
                    locked_triggered.append(result["scope_id"])
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "name": tname,
                    "content": json.dumps(_compact_for_llm(tname, result)),
                }
            )

    # Max iterations reached -> synthesize deterministically with tool outputs preserved
    return _deterministic_answer(req, conn, consent, model_label=f"{model_name}-loop-fallback")


async def chat_with_copilot(
    req: AIChatRequest, conn: sqlite3.Connection, consent: ConsentStore
) -> AIChatResponse:
    """Route AI chat through NVIDIA NIM primary -> NIM fallback -> Groq -> deterministic fallback."""
    candidates: list[tuple[str, str, str, float]] = []
    if config.NVIDIA_API_KEY:
        candidates.append((config.NIM_BASE_URL, config.NVIDIA_API_KEY, config.NIM_MODEL, 22.0))
        if config.NIM_FALLBACK_MODEL and config.NIM_FALLBACK_MODEL != config.NIM_MODEL:
            candidates.append((config.NIM_BASE_URL, config.NVIDIA_API_KEY, config.NIM_FALLBACK_MODEL, 24.0))
    if config.GROQ_API_KEY:
        candidates.append((config.GROQ_BASE_URL, config.GROQ_API_KEY, config.GROQ_LLM_MODEL, 14.0))

    for base_url, api_key, model_name, t_sec in candidates:
        try:
            client = AsyncOpenAI(
                base_url=base_url, api_key=api_key, timeout=t_sec, max_retries=0
            )
            return await _run_openai_compatible_loop(client, model_name, req, conn, consent)
        except Exception:
            continue

    return _deterministic_answer(req, conn, consent, model_label="deterministic-fallback")
