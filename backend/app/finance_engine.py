"""Deterministic financial calculation engine backed by SQLite + Decimal.

XML-agnostic: computes all metrics dynamically for whichever Tally XML is loaded
into SQLite, with explicit voucher_numbers provenance and single canonical
overdue_gt_60_inr rounding across all surfaces.
"""

from __future__ import annotations

import json
import math
import sqlite3
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

ZERO = Decimal("0.00")
Q2 = Decimal("0.01")


def dec_from_paise(paise: int) -> Decimal:
    return Decimal(paise) / Decimal("100")


def f2(val: Decimal) -> float:
    return float(val.quantize(Q2, rounding=ROUND_HALF_UP))


def calc_emi_decimal(principal: Decimal, annual_rate_pct: Decimal, tenure_months: int) -> Decimal:
    if tenure_months <= 0 or principal <= 0:
        return ZERO
    r = (annual_rate_pct / Decimal("100")) / Decimal("12")
    if r == ZERO:
        return principal / Decimal(tenure_months)
    factor = (Decimal("1") + r) ** tenure_months
    return principal * r * factor / (factor - Decimal("1"))


def _get_meta(conn: sqlite3.Connection) -> dict[str, Any]:
    rows = conn.execute("SELECT key, value FROM ingestion_meta").fetchall()
    meta = {r["key"]: r["value"] for r in rows}
    meta["rounding_diff_vouchers"] = json.loads(meta.get("rounding_diff_vouchers", "[]"))
    meta["anomalies"] = json.loads(meta.get("anomalies", "[]"))
    return meta


def _get_ledgers(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    rows = conn.execute("SELECT name, parent, opening_paise FROM ledgers").fetchall()
    return {
        r["name"]: {
            "name": r["name"],
            "parent": r["parent"],
            "opening": dec_from_paise(r["opening_paise"]),
        }
        for r in rows
    }


def _short_month_label(ym: str) -> str:
    names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    try:
        m = int(ym.split("-")[1])
        return names[m - 1]
    except Exception:
        return ym


def _compute_monthly_ledger_series(conn: sqlite3.Connection) -> tuple[list[dict[str, Any]], dict[str, Decimal]]:
    ledgers = _get_ledgers(conn)
    rows = conn.execute(
        """
        SELECT v.id, v.voucher_number, v.vchtype, v.vdate, v.month, v.party_ledger,
               le.ledger_name, le.amount_paise
        FROM vouchers v
        JOIN ledger_entries le ON le.voucher_id = v.id
        ORDER BY v.vdate ASC, v.id ASC
        """
    ).fetchall()

    bank_ledger_names = {
        k for k, v in ledgers.items() if v["parent"] in ("Bank Accounts", "Bank OD A/c")
    }
    cash_ledger_names = {k for k, v in ledgers.items() if v["parent"] == "Cash-in-Hand"}
    liquid_ledger_names = bank_ledger_names | cash_ledger_names
    loan_ledger_names = {
        k for k, v in ledgers.items() if v["parent"] in ("Secured Loans", "Unsecured Loans")
    }

    running: dict[str, Decimal] = {k: v["opening"] for k, v in ledgers.items()}
    monthly: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))
    monthly_cash_end: dict[str, Decimal] = {}
    monthly_sales_vouchers: dict[str, list[str]] = defaultdict(list)

    by_voucher: dict[int, list[sqlite3.Row]] = defaultdict(list)
    voucher_order: list[int] = []
    for r in rows:
        vid = r["id"]
        if vid not in by_voucher:
            voucher_order.append(vid)
        by_voucher[vid].append(r)

    for vid in voucher_order:
        vrows = by_voucher[vid]
        vtype = vrows[0]["vchtype"]
        ym = vrows[0]["month"]
        vnum = vrows[0]["voucher_number"]

        for r in vrows:
            lname = r["ledger_name"]
            amt = dec_from_paise(r["amount_paise"])
            running[lname] = running.get(lname, ZERO) + amt
            parent = ledgers.get(lname, {}).get("parent", "")
            lname_lower = lname.lower()

            if vtype == "Sales":
                if parent == "Sales Accounts" or "sales" in lname_lower:
                    monthly[ym]["taxable_sales"] += amt
                elif "output" in lname_lower or (parent == "Duties & Taxes" and amt > 0):
                    monthly[ym]["output_gst"] += amt
                elif parent == "Sundry Debtors":
                    monthly[ym]["gross_sales"] += abs(amt)
            elif vtype == "Purchase":
                if parent == "Purchase Accounts" or "purchase" in lname_lower:
                    monthly[ym]["raw_material_purchases"] += abs(amt)
                elif "input" in lname_lower or (parent == "Duties & Taxes" and amt < 0):
                    monthly[ym]["input_gst"] += abs(amt)
                elif parent == "Sundry Creditors":
                    monthly[ym]["gross_purchases"] += amt
            elif vtype == "Receipt":
                if lname in liquid_ledger_names:
                    monthly[ym]["cash_receipts"] += abs(amt)
            elif vtype == "Payment":
                if lname in liquid_ledger_names:
                    monthly[ym]["cash_payments"] += amt
                elif lname in loan_ledger_names:
                    monthly[ym]["loan_principal_repaid"] += abs(amt)
                elif "interest" in lname_lower and parent in ("Indirect Expenses", "Direct Expenses", ""):
                    monthly[ym]["interest_term_loan"] += abs(amt)
                elif parent == "Direct Expenses":
                    monthly[ym]["direct_expenses"] += abs(amt)
                    if "wage" in lname_lower:
                        monthly[ym]["wages"] += abs(amt)
                    elif "power" in lname_lower or "fuel" in lname_lower:
                        monthly[ym]["power_fuel"] += abs(amt)
                elif parent == "Indirect Expenses":
                    monthly[ym]["indirect_expenses_ex_interest"] += abs(amt)
                    if "freight" in lname_lower:
                        monthly[ym]["freight_outward"] += abs(amt)
                    elif "salar" in lname_lower:
                        monthly[ym]["salaries"] += abs(amt)
                    elif "rent" in lname_lower:
                        monthly[ym]["factory_rent"] += abs(amt)
                    elif "repair" in lname_lower:
                        monthly[ym]["repairs_maintenance"] += abs(amt)
                elif parent == "Sundry Creditors":
                    monthly[ym]["supplier_payments"] += abs(amt)
                elif "output" in lname_lower or "gst" in lname_lower or parent == "Duties & Taxes":
                    monthly[ym]["gst_paid"] += abs(amt)

        if vtype == "Sales":
            monthly_sales_vouchers[ym].append(vnum)

        liq_bal = sum((-running.get(n, ZERO) for n in liquid_ledger_names), ZERO)
        monthly_cash_end[ym] = liq_bal

    series = []
    for ym in sorted(monthly.keys()):
        m = monthly[ym]
        taxable_sales = m["taxable_sales"]
        rm = m["raw_material_purchases"]
        direct = m["direct_expenses"]
        indirect = m["indirect_expenses_ex_interest"]
        interest = m["interest_term_loan"]
        ebitda = taxable_sales - rm - direct - indirect
        net_profit_before_dep = ebitda - interest
        op_cash_before_debt = m["cash_receipts"] - (
            m["cash_payments"] - m["loan_principal_repaid"] - interest
        )
        ebitda_margin = (ebitda / taxable_sales * Decimal("100")) if taxable_sales > 0 else ZERO

        series.append(
            {
                "month": ym,
                "taxable_sales": f2(taxable_sales),
                "output_gst": f2(m["output_gst"]),
                "gross_sales": f2(m["gross_sales"]),
                "raw_material_purchases": f2(rm),
                "input_gst": f2(m["input_gst"]),
                "wages": f2(m["wages"]),
                "power_fuel": f2(m["power_fuel"]),
                "direct_expenses": f2(direct),
                "salaries": f2(m["salaries"]),
                "factory_rent": f2(m["factory_rent"]),
                "freight_outward": f2(m["freight_outward"]),
                "repairs_maintenance": f2(m["repairs_maintenance"]),
                "indirect_expenses_ex_interest": f2(indirect),
                "ebitda": f2(ebitda),
                "ebitda_margin_pct": f2(ebitda_margin),
                "interest_term_loan": f2(interest),
                "loan_principal_repaid": f2(m["loan_principal_repaid"]),
                "net_profit_before_dep": f2(net_profit_before_dep),
                "cash_receipts": f2(m["cash_receipts"]),
                "cash_payments": f2(m["cash_payments"]),
                "gst_paid": f2(m["gst_paid"]),
                "operating_cash_before_debt": f2(op_cash_before_debt),
                "ending_bank_plus_cash": f2(monthly_cash_end[ym]),
                "sample_vouchers": monthly_sales_vouchers[ym][:4],
            }
        )

    return series, running


def get_requested_loan_amount(conn: sqlite3.Connection) -> float:
    meta = _get_meta(conn)
    return float(meta.get("requested_loan_amount_inr", "4500000"))


def get_business_summary(conn: sqlite3.Connection) -> dict[str, Any]:
    meta = _get_meta(conn)
    ledgers = _get_ledgers(conn)
    series, running = _compute_monthly_ledger_series(conn)
    total_sales = sum((Decimal(str(r["taxable_sales"])) for r in series), ZERO)
    total_gross = sum((Decimal(str(r["gross_sales"])) for r in series), ZERO)
    total_ebitda = sum((Decimal(str(r["ebitda"])) for r in series), ZERO)

    bank_bal = sum(
        (-running.get(k, ZERO) for k, v in ledgers.items() if v["parent"] in ("Bank Accounts", "Bank OD A/c")),
        ZERO,
    )
    cash_bal = sum(
        (-running.get(k, ZERO) for k, v in ledgers.items() if v["parent"] == "Cash-in-Hand"),
        ZERO,
    )
    existing_loan = sum(
        (running.get(k, ZERO) for k, v in ledgers.items() if v["parent"] in ("Secured Loans", "Unsecured Loans")),
        ZERO,
    )

    sample_vouchers = [
        r["voucher_number"]
        for r in conn.execute(
            "SELECT voucher_number FROM vouchers ORDER BY vdate DESC, id DESC LIMIT 6"
        ).fetchall()
    ]
    return {
        "company_name": meta.get("company_name", "Business"),
        "location": meta.get("company_location", "India"),
        "primary_bank_name": meta.get("primary_bank_name", "Primary Bank Account"),
        "existing_loan_lender": meta.get("existing_loan_lender", "None"),
        "source_xml_type": meta.get("source_xml_type", "sample"),
        "loan_request_inr": get_requested_loan_amount(conn),
        "loan_purpose": meta.get("loan_purpose", "Machinery / Working Capital Loan"),
        "period": f"{meta.get('first_voucher_date', '')} to {meta.get('last_voucher_date', '')}",
        "as_of_date": meta.get("as_of_date", ""),
        "months_count": len(series),
        "annual_taxable_sales": f2(total_sales),
        "annual_gross_sales": f2(total_gross),
        "annual_ebitda": f2(total_ebitda),
        "closing_bank_balance": f2(bank_bal),
        "closing_cash_balance": f2(cash_bal),
        "closing_total_liquidity": f2(bank_bal + cash_bal),
        "existing_loan_balance": f2(existing_loan),
        "voucher_count": int(meta.get("voucher_count", "0")),
        "voucher_numbers": sample_vouchers,
        "formula_note": "Sum of Sales Accounts (ex-GST) & closing Bank+Cash balances from loaded Tally XML.",
    }


def get_revenue_trend(
    conn: sqlite3.Connection,
    include_customers: bool = True,
    include_expenses: bool = True,
) -> dict[str, Any]:
    meta = _get_meta(conn)
    raw_series, _ = _compute_monthly_ledger_series(conn)
    if include_expenses:
        series = raw_series
    else:
        series = [
            {
                "month": r["month"],
                "taxable_sales": r["taxable_sales"],
                "output_gst": r["output_gst"],
                "gross_sales": r["gross_sales"],
                "sample_vouchers": r["sample_vouchers"],
            }
            for r in raw_series
        ]

    sales_vals = [Decimal(str(r["taxable_sales"])) for r in series]
    n = Decimal(len(series)) if series else Decimal("1")
    mean_sales = sum(sales_vals, ZERO) / n
    variance = sum(((x - mean_sales) ** 2 for x in sales_vals), ZERO) / n
    cov_pct = (Decimal(str(math.sqrt(float(variance)))) / mean_sales * Decimal("100")) if mean_sales > 0 else ZERO

    # Auto-detect the worst consecutive 2-month revenue dip in the XML
    if len(series) >= 3:
        best_idx = 0
        lowest_two_avg = Decimal("1e18")
        for idx in range(len(series) - 1):
            pair_avg = (Decimal(str(series[idx]["taxable_sales"])) + Decimal(str(series[idx + 1]["taxable_sales"]))) / Decimal("2")
            if pair_avg < lowest_two_avg:
                lowest_two_avg = pair_avg
                best_idx = idx
        dip_months = {series[best_idx]["month"], series[best_idx + 1]["month"]}
        pre = series[:best_idx]
        dip = series[best_idx : best_idx + 2]
        post = series[best_idx + 2 :]
        dip_window_label = f"{_short_month_label(series[best_idx]['month'])}–{_short_month_label(series[best_idx + 1]['month'])}"
    elif len(series) >= 1:
        trough_idx = min(range(len(series)), key=lambda i: series[i]["taxable_sales"])
        dip_months = {series[trough_idx]["month"]}
        pre = series[:trough_idx]
        dip = [series[trough_idx]]
        post = series[trough_idx + 1 :]
        dip_window_label = _short_month_label(series[trough_idx]["month"])
    else:
        dip_months = set()
        pre, dip, post = [], [], []
        dip_window_label = "N/A"

    non_dip = [r for r in series if r["month"] not in dip_months]
    pre_ref = pre if pre else non_dip
    post_ref = post if post else dip

    pre_avg = sum((Decimal(str(r["taxable_sales"])) for r in pre_ref), ZERO) / Decimal(len(pre_ref) or 1)
    dip_avg = sum((Decimal(str(r["taxable_sales"])) for r in dip), ZERO) / Decimal(len(dip) or 1)
    post_avg = sum((Decimal(str(r["taxable_sales"])) for r in post_ref), ZERO) / Decimal(len(post_ref) or 1)
    dip_pct = ((dip_avg - pre_avg) / pre_avg * Decimal("100")) if pre_avg > 0 else ZERO

    for idx, row in enumerate(series):
        if idx == 0:
            row["mom_pct"] = 0.0
        else:
            prev = Decimal(str(series[idx - 1]["taxable_sales"]))
            cur = Decimal(str(row["taxable_sales"]))
            row["mom_pct"] = f2(((cur - prev) / prev * Decimal("100")) if prev > 0 else ZERO)

    pre_months_set = {r["month"] for r in pre_ref}
    post_months_set = {r["month"] for r in post_ref}

    customer_dip = []
    if include_customers and series:
        cust_rows = conn.execute(
            """
            SELECT v.party_ledger, v.month, SUM(le.amount_paise) AS sales_paise
            FROM vouchers v
            JOIN ledger_entries le ON le.voucher_id = v.id
            JOIN ledgers l ON l.name = le.ledger_name
            WHERE v.vchtype = 'Sales' AND l.parent = 'Sales Accounts'
            GROUP BY v.party_ledger, v.month
            """
        ).fetchall()
        cust_map: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))
        for cr in cust_rows:
            cust_map[cr["party_ledger"]][cr["month"]] += dec_from_paise(cr["sales_paise"])

        for cust, mmap in sorted(cust_map.items(), key=lambda kv: sum(kv[1].values(), ZERO), reverse=True):
            c_pre = sum((mmap[m] for m in pre_months_set), ZERO) / Decimal(len(pre_months_set) or 1)
            c_dip = sum((mmap[m] for m in dip_months), ZERO) / Decimal(len(dip_months) or 1)
            c_post = sum((mmap[m] for m in post_months_set), ZERO) / Decimal(len(post_months_set) or 1)
            c_chg = ((c_dip - c_pre) / c_pre * Decimal("100")) if c_pre > 0 else ZERO
            customer_dip.append(
                {
                    "customer": cust,
                    "pre_dip_avg": f2(c_pre),
                    "dip_avg": f2(c_dip),
                    "post_dip_avg": f2(c_post),
                    "dip_change_pct": f2(c_chg),
                }
            )

    sku_rows = conn.execute(
        """
        SELECT ie.stock_item, v.month, ie.rate_str, ie.qty_str, ie.amount_paise
        FROM inventory_entries ie
        JOIN vouchers v ON v.id = ie.voucher_id
        WHERE v.vchtype = 'Sales'
        """
    ).fetchall()
    sku_map: dict[str, dict[str, dict[str, Any]]] = defaultdict(
        lambda: defaultdict(lambda: {"qty": ZERO, "amt": ZERO, "rates": set()})
    )
    for sr in sku_rows:
        sm = sku_map[sr["stock_item"]][sr["month"]]
        sm["qty"] += Decimal(sr["qty_str"])
        sm["amt"] += abs(dec_from_paise(sr["amount_paise"]))
        if sr["rate_str"]:
            sm["rates"].add(float(sr["rate_str"]))

    sku_dip = []
    for sname in sorted(sku_map.keys()):
        mmap = sku_map[sname]
        q_pre = sum((mmap[m]["qty"] for m in pre_months_set), ZERO) / Decimal(len(pre_months_set) or 1)
        q_dip = sum((mmap[m]["qty"] for m in dip_months), ZERO) / Decimal(len(dip_months) or 1)
        q_post = sum((mmap[m]["qty"] for m in post_months_set), ZERO) / Decimal(len(post_months_set) or 1)
        q_chg = ((q_dip - q_pre) / q_pre * Decimal("100")) if q_pre > 0 else ZERO
        rates = sorted({r for m in mmap.values() for r in m["rates"]})
        sku_dip.append(
            {
                "stock_item": sname,
                "unit_rates": rates,
                "pre_dip_avg_qty": f2(q_pre),
                "dip_avg_qty": f2(q_dip),
                "post_dip_avg_qty": f2(q_post),
                "qty_change_pct": f2(q_chg),
            }
        )

    rate_changes = any(len(sk["unit_rates"]) > 1 for sk in sku_dip)
    if dip_months:
        placeholders = ",".join("?" for _ in dip_months)
        dip_vouchers = [
            r["voucher_number"]
            for r in conn.execute(
                f"SELECT voucher_number FROM vouchers WHERE vchtype = 'Sales' AND month IN ({placeholders}) ORDER BY vdate LIMIT 6",
                tuple(dip_months),
            ).fetchall()
        ]
    else:
        dip_vouchers = []

    peak_month = max(series, key=lambda x: x["taxable_sales"]) if series else {"month": "", "taxable_sales": 0.0}
    trough_month = min(series, key=lambda x: x["taxable_sales"]) if series else {"month": "", "taxable_sales": 0.0}
    rebounded = post_avg >= pre_avg * Decimal("0.98")
    driver_note = (
        f"{dip_window_label} slowdown ({f2(dip_pct):.1f}%) driven by order volume "
        f"({'flat' if not rate_changes else 'mixed'} SKU unit prices)"
        + ("; full recovery afterward." if rebounded else ".")
    )

    return {
        "as_of_date": meta.get("as_of_date", ""),
        "monthly_series": series,
        "annual_taxable_sales": f2(sum(sales_vals, ZERO)),
        "avg_monthly_sales": f2(mean_sales),
        "volatility_cov_pct": f2(cov_pct),
        "peak_month": {"month": peak_month["month"], "sales": peak_month["taxable_sales"]},
        "trough_month": {"month": trough_month["month"], "sales": trough_month["taxable_sales"]},
        "june_july_diagnosis": {
            "dip_window_label": dip_window_label,
            "dip_months": sorted(dip_months),
            "pre_dip_avg_sales": f2(pre_avg),
            "dip_avg_sales": f2(dip_avg),
            "post_dip_avg_sales": f2(post_avg),
            "dip_pct": f2(dip_pct),
            "rebounded": rebounded,
            "price_erosion": rate_changes,
            "driver": driver_note,
            "customer_breakdown": customer_dip,
            "sku_breakdown": sku_dip,
        },
        "voucher_numbers": dip_vouchers,
        "formula_note": "Monthly taxable sales from Sales Accounts; dip window auto-detected as lowest 2-month consecutive average.",
    }


def get_receivables_aging(conn: sqlite3.Connection) -> dict[str, Any]:
    meta = _get_meta(conn)
    as_of = datetime.strptime(meta["as_of_date"], "%Y-%m-%d").date()

    new_refs = conn.execute(
        """
        SELECT ba.party_ledger, ba.bill_name, ba.amount_paise, v.vdate, v.voucher_number, l.parent
        FROM bill_allocations ba
        JOIN vouchers v ON v.id = ba.voucher_id
        JOIN ledgers l ON l.name = ba.party_ledger
        WHERE ba.bill_type = 'New Ref' AND l.parent = 'Sundry Debtors'
        ORDER BY v.vdate ASC, v.id ASC
        """
    ).fetchall()

    agst_refs = conn.execute(
        """
        SELECT ba.party_ledger, ba.bill_name, ba.amount_paise, v.vdate, v.voucher_number
        FROM bill_allocations ba
        JOIN vouchers v ON v.id = ba.voucher_id
        JOIN ledgers l ON l.name = ba.party_ledger
        WHERE ba.bill_type = 'Agst Ref' AND l.parent = 'Sundry Debtors'
        ORDER BY v.vdate ASC, v.id ASC
        """
    ).fetchall()

    bills: dict[tuple[str, str], dict[str, Any]] = {}
    for nr in new_refs:
        bills[(nr["party_ledger"], nr["bill_name"])] = {
            "party": nr["party_ledger"],
            "bill_name": nr["bill_name"],
            "bill_date": datetime.strptime(nr["vdate"], "%Y-%m-%d").date(),
            "orig": abs(dec_from_paise(nr["amount_paise"])),
            "settled": ZERO,
            "settlements": [],
        }

    for ag in agst_refs:
        key = (ag["party_ledger"], ag["bill_name"])
        if key not in bills:
            continue
        b = bills[key]
        pay_date = datetime.strptime(ag["vdate"], "%Y-%m-%d").date()
        days = (pay_date - b["bill_date"]).days
        b["settled"] += abs(dec_from_paise(ag["amount_paise"]))
        b["settlements"].append(days)

    sales_rows = conn.execute(
        """
        SELECT v.party_ledger, SUM(le.amount_paise) AS s_paise
        FROM vouchers v
        JOIN ledger_entries le ON le.voucher_id = v.id
        JOIN ledgers l ON l.name = le.ledger_name
        WHERE v.vchtype = 'Sales' AND l.parent = 'Sales Accounts'
        GROUP BY v.party_ledger
        """
    ).fetchall()
    cust_taxable = {r["party_ledger"]: dec_from_paise(r["s_paise"]) for r in sales_rows}

    def bucket_name(days: int) -> str:
        if days <= 30:
            return "0-30"
        if days <= 60:
            return "31-60"
        if days <= 90:
            return "61-90"
        return "90+"

    by_cust: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "open_amount": ZERO,
            "buckets": {"0-30": ZERO, "31-60": ZERO, "61-90": ZERO, "90+": ZERO},
            "open_invoices": [],
            "paid_days": [],
            "paid_h1": [],
            "paid_h2": [],
        }
    )

    first_date = datetime.strptime(meta["first_voucher_date"], "%Y-%m-%d").date()
    last_date = datetime.strptime(meta["last_voucher_date"], "%Y-%m-%d").date()
    midpoint_date = first_date + (last_date - first_date) / 2

    for b in bills.values():
        rem = (b["orig"] - b["settled"]).quantize(Q2, rounding=ROUND_HALF_UP)
        age = (as_of - b["bill_date"]).days
        c = by_cust[b["party"]]
        if b["settlements"]:
            d_paid = max(b["settlements"])
            c["paid_days"].append(d_paid)
            if b["bill_date"] <= midpoint_date:
                c["paid_h1"].append(d_paid)
            else:
                c["paid_h2"].append(d_paid)
        if rem > Decimal("0.05"):
            bkt = bucket_name(age)
            c["open_amount"] += rem
            c["buckets"][bkt] += rem
            c["open_invoices"].append(
                {
                    "invoice_number": b["bill_name"],
                    "date": b["bill_date"].isoformat(),
                    "original_amount": f2(b["orig"]),
                    "open_amount": f2(rem),
                    "age_days": age,
                    "bucket": bkt,
                }
            )

    total_open = sum((v["open_amount"] for v in by_cust.values()), ZERO)
    total_buckets = {k: ZERO for k in ("0-30", "31-60", "61-90", "90+")}
    customers_out = []

    for party, c in sorted(
        by_cust.items(),
        key=lambda kv: (kv[1]["open_amount"], cust_taxable.get(kv[0], ZERO)),
        reverse=True,
    ):
        for k in total_buckets:
            total_buckets[k] += c["buckets"][k]
        avg_dso = round(sum(c["paid_days"]) / len(c["paid_days"]), 1) if c["paid_days"] else 0.0
        h1_dso = round(sum(c["paid_h1"]) / len(c["paid_h1"]), 1) if c["paid_h1"] else 0.0
        h2_dso = round(sum(c["paid_h2"]) / len(c["paid_h2"]), 1) if c["paid_h2"] else 0.0
        max_age = max((i["age_days"] for i in c["open_invoices"]), default=0)
        overdue_60_dec = c["buckets"]["61-90"] + c["buckets"]["90+"]
        overdue_30_dec = c["buckets"]["31-60"] + overdue_60_dec
        priority_score = float(overdue_60_dec * Decimal("2") + c["buckets"]["31-60"]) * max(max_age, 1) / 100000.0
        status = "critical" if overdue_60_dec > 0 else ("watch" if c["buckets"]["31-60"] > 0 else "healthy")

        customers_out.append(
            {
                "customer": party,
                "taxable_sales_12m": f2(cust_taxable.get(party, ZERO)),
                "open_receivables": f2(c["open_amount"]),
                "receivables_share_pct": f2((c["open_amount"] / total_open * Decimal("100")) if total_open > 0 else ZERO),
                "buckets": {k: f2(c["buckets"][k]) for k in ("0-30", "31-60", "61-90", "90+")},
                "overdue_over_30": f2(overdue_30_dec),
                "overdue_over_60": f2(overdue_60_dec),
                "max_open_age_days": max_age,
                "avg_dso_days": avg_dso,
                "h1_dso_days": h1_dso,
                "h2_dso_days": h2_dso,
                "dso_drift_days": round(h2_dso - h1_dso, 1),
                "priority_score": round(priority_score, 1),
                "status": status,
                "open_invoices": sorted(c["open_invoices"], key=lambda x: x["age_days"], reverse=True),
            }
        )

    # Canonical single Decimal sum for >60d overdue across the entire backend & UI
    overdue_60_total_dec = total_buckets["61-90"] + total_buckets["90+"]
    overdue_60_total = f2(overdue_60_total_dec)
    overdue_90_total = f2(total_buckets["90+"])
    overdue_vouchers = [
        inv["invoice_number"]
        for c in customers_out
        for inv in c["open_invoices"]
        if inv["age_days"] > 60
    ]

    return {
        "as_of_date": meta["as_of_date"],
        "total_open_receivables": f2(total_open),
        "buckets": {k: f2(total_buckets[k]) for k in ("0-30", "31-60", "61-90", "90+")},
        "overdue_gt_60_inr": overdue_60_total,
        "overdue_over_60": overdue_60_total,
        "overdue_over_60_pct": f2((overdue_60_total_dec / total_open * Decimal("100")) if total_open > 0 else ZERO),
        "overdue_over_90": overdue_90_total,
        "overdue_over_90_pct": f2((total_buckets["90+"] / total_open * Decimal("100")) if total_open > 0 else ZERO),
        "customers": customers_out,
        "voucher_numbers": overdue_vouchers[:10],
        "formula_note": f"Canonical invoice-level <BILLALLOCATIONS.LIST> New Ref minus Agst Ref settlements as of {meta['as_of_date']}.",
    }


def get_customer_concentration(conn: sqlite3.Connection) -> dict[str, Any]:
    meta = _get_meta(conn)
    sales_rows = conn.execute(
        """
        SELECT v.party_ledger, COUNT(DISTINCT v.id) AS inv_count, SUM(le.amount_paise) AS s_paise
        FROM vouchers v
        JOIN ledger_entries le ON le.voucher_id = v.id
        JOIN ledgers l ON l.name = le.ledger_name
        WHERE v.vchtype = 'Sales' AND l.parent = 'Sales Accounts'
        GROUP BY v.party_ledger
        ORDER BY s_paise DESC
        """
    ).fetchall()

    total_sales = sum((dec_from_paise(r["s_paise"]) for r in sales_rows), ZERO)
    customers = []
    hhi = Decimal("0")
    for r in sales_rows:
        amt = dec_from_paise(r["s_paise"])
        share = (amt / total_sales * Decimal("100")) if total_sales > 0 else ZERO
        hhi += share * share
        customers.append(
            {
                "customer": r["party_ledger"],
                "taxable_sales_12m": f2(amt),
                "revenue_share_pct": f2(share),
                "invoice_count": r["inv_count"],
            }
        )

    top3 = round(sum(c["revenue_share_pct"] for c in customers[:3]), 2)
    top5 = round(sum(c["revenue_share_pct"] for c in customers[:5]), 2)
    hhi_val = round(float(hhi), 1)
    risk_tier = "High" if top3 >= 60 else ("Moderate" if top3 >= 40 else "Low")

    top_vouchers = [
        r["voucher_number"]
        for r in conn.execute(
            "SELECT voucher_number FROM vouchers WHERE vchtype = 'Sales' AND party_ledger = ? ORDER BY vdate DESC LIMIT 5",
            (customers[0]["customer"],),
        ).fetchall()
    ] if customers else []

    return {
        "as_of_date": meta["as_of_date"],
        "total_customers": len(customers),
        "total_taxable_sales": f2(total_sales),
        "top3_share_pct": top3,
        "top5_share_pct": top5,
        "hhi_index": hhi_val,
        "risk_tier": risk_tier,
        "customers": customers,
        "voucher_numbers": top_vouchers,
        "formula_note": "12M taxable sales share by customer party_ledger; HHI = sum((share_pct)^2).",
    }


def get_debt_and_liquidity(conn: sqlite3.Connection) -> dict[str, Any]:
    meta = _get_meta(conn)
    ledgers = _get_ledgers(conn)
    series, running = _compute_monthly_ledger_series(conn)

    loan_ledger = meta.get("existing_loan_ledger", "")
    lender_name = meta.get("existing_loan_lender", "None")
    primary_bank = meta.get("primary_bank_name", "Primary Bank Account")
    loan_ask = Decimal(str(get_requested_loan_amount(conn)))

    loan_ledger_names = {
        k for k, v in ledgers.items() if v["parent"] in ("Secured Loans", "Unsecured Loans")
    }

    schedule_map: dict[str, dict[str, Any]] = {}
    if loan_ledger_names:
        placeholders = ",".join("?" for _ in loan_ledger_names)
        loan_rows = conn.execute(
            f"""
            SELECT v.vdate, v.voucher_number, le.ledger_name, le.amount_paise
            FROM vouchers v
            JOIN ledger_entries le ON le.voucher_id = v.id
            WHERE v.vchtype = 'Payment'
              AND (le.ledger_name IN ({placeholders}) OR LOWER(le.ledger_name) LIKE '%interest%')
            ORDER BY v.vdate ASC, v.id ASC
            """,
            tuple(loan_ledger_names),
        ).fetchall()

        for lr in loan_rows:
            vn = lr["voucher_number"]
            entry = schedule_map.setdefault(
                vn,
                {"date": lr["vdate"], "voucher_number": vn, "principal": ZERO, "interest": ZERO},
            )
            amt = abs(dec_from_paise(lr["amount_paise"]))
            if lr["ledger_name"] in loan_ledger_names:
                entry["principal"] += amt
            else:
                entry["interest"] += amt

    schedule = []
    for vn in sorted(schedule_map.keys(), key=lambda k: schedule_map[k]["date"]):
        item = schedule_map[vn]
        if item["principal"] > 0 or item["interest"] > 0:
            schedule.append(
                {
                    "date": item["date"],
                    "voucher_number": vn,
                    "principal": f2(item["principal"]),
                    "interest": f2(item["interest"]),
                    "total_emi": f2(item["principal"] + item["interest"]),
                }
            )

    loan_opening = sum((abs(ledgers[n]["opening"]) for n in loan_ledger_names), ZERO)
    loan_closing = sum((running.get(n, ZERO) for n in loan_ledger_names), ZERO)
    monthly_principal = Decimal(str(schedule[-1]["principal"])) if schedule else ZERO

    # Compute implied annual interest rate dynamically from first repayment against opening balance
    if schedule and loan_opening > 0 and schedule[0]["interest"] > 0:
        implied_rate = (Decimal(str(schedule[0]["interest"])) / loan_opening * Decimal("1200")).quantize(
            Decimal("0.1"), rounding=ROUND_HALF_UP
        )
    else:
        implied_rate = Decimal("11.5") if loan_closing > 0 else ZERO

    next_month_interest = (loan_closing * implied_rate / Decimal("1200")) if loan_closing > 0 else ZERO
    next_existing_emi = (monthly_principal + next_month_interest) if loan_closing > 0 else ZERO
    rem_months = (
        int((loan_closing / monthly_principal).to_integral_value(rounding=ROUND_HALF_UP))
        if monthly_principal > 0 and loan_closing > 0
        else 0
    )

    avg_ebitda = sum((Decimal(str(r["ebitda"])) for r in series), ZERO) / Decimal(len(series) or 1)
    min_ebitda = min((Decimal(str(r["ebitda"])) for r in series), default=ZERO)
    avg_op_cash = sum((Decimal(str(r["operating_cash_before_debt"])) for r in series), ZERO) / Decimal(len(series) or 1)

    bank_names = [k for k, v in ledgers.items() if v["parent"] in ("Bank Accounts", "Bank OD A/c")]
    cash_names = [k for k, v in ledgers.items() if v["parent"] == "Cash-in-Hand"]
    opening_liq = sum((abs(ledgers[n]["opening"]) for n in bank_names + cash_names), ZERO)
    closing_bank = sum((-running.get(n, ZERO) for n in bank_names), ZERO)
    closing_cash = sum((-running.get(n, ZERO) for n in cash_names), ZERO)
    closing_liq = closing_bank + closing_cash
    min_cash_row = min(series, key=lambda r: r["ending_bank_plus_cash"]) if series else {"month": "", "ending_bank_plus_cash": 0.0}

    open_ap = sum(
        (running.get(lname, ZERO) for lname, linfo in ledgers.items() if linfo["parent"] == "Sundry Creditors"),
        ZERO,
    )
    last_month_row = series[-1] if series else None
    pending_nov_gst = (
        max(ZERO, Decimal(str(last_month_row["output_gst"])) - Decimal(str(last_month_row["input_gst"])))
        if last_month_row
        else ZERO
    )
    net_free_cash = closing_liq - open_ap - pending_nov_gst
    avg_monthly_cash_burn = sum(
        (Decimal(str(r["cash_payments"])) for r in series), ZERO
    ) / Decimal(len(series) or 1)
    ltv_pct = Decimal("75.0")
    assumed_machine_cost = (loan_ask / Decimal("0.75")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    owner_margin = assumed_machine_cost - loan_ask
    post_margin_free_cash = net_free_cash - owner_margin
    half_ar_recovery = (Decimal(str(abs(get_receivables_aging(conn)["overdue_gt_60_inr"]))) * Decimal("0.5"))
    post_margin_and_recovery = post_margin_free_cash + half_ar_recovery
    free_cash_after_capex = net_free_cash - loan_ask

    total_ebitda_purch = sum((Decimal(str(r["ebitda"])) for r in series), ZERO)
    stock_agg = conn.execute(
        "SELECT COALESCE(SUM(opening_value_paise), 0) AS ov, COALESCE(SUM(closing_value_paise), 0) AS cv FROM stock_items"
    ).fetchone()
    inv_build = dec_from_paise((stock_agg["cv"] or 0) - (stock_agg["ov"] or 0))
    total_ebitda_inv_adj = total_ebitda_purch + inv_build

    base_new_emi = calc_emi_decimal(loan_ask, Decimal("12.5"), 60)
    base_combined_ds = next_existing_emi + base_new_emi
    post_tax_factor = Decimal("0.75")
    base_ebitda_dscr_avg = round(float(avg_ebitda / base_combined_ds), 2) if base_combined_ds > 0 else 0.0
    base_post_tax_dscr_avg = round(float((avg_ebitda * post_tax_factor) / base_combined_ds), 2) if base_combined_ds > 0 else 0.0
    base_post_tax_dscr_worst = round(float((min_ebitda * post_tax_factor) / base_combined_ds), 2) if base_combined_ds > 0 else 0.0

    return {
        "as_of_date": meta.get("as_of_date", ""),
        "existing_loan": {
            "lender": lender_name,
            "ledger_name": loan_ledger or "None",
            "opening_balance": f2(loan_opening),
            "closing_balance": f2(loan_closing),
            "total_principal_repaid": f2(max(ZERO, loan_opening - loan_closing)),
            "total_interest_paid": f2(sum((Decimal(str(s["interest"])) for s in schedule), ZERO)),
            "implied_annual_rate_pct": float(implied_rate),
            "monthly_principal_repayment": f2(monthly_principal),
            "next_month_emi": f2(next_existing_emi),
            "remaining_months": rem_months,
            "payments_count": len(schedule),
            "clean_track_record": len(schedule) >= len(series) and len(series) > 0 if loan_opening > 0 else True,
            "schedule": schedule,
        },
        "liquidity": {
            "primary_bank_name": primary_bank,
            "opening_liquidity": f2(opening_liq),
            "closing_bank": f2(closing_bank),
            "closing_cash": f2(closing_cash),
            "closing_liquidity": f2(closing_liq),
            "open_accounts_payable": f2(open_ap),
            "pending_nov_gst_payable": f2(pending_nov_gst),
            "net_free_cash_inr": f2(net_free_cash),
            "monthly_cash_burn_inr": f2(avg_monthly_cash_burn),
            "assumed_machine_cost_inr": f2(assumed_machine_cost),
            "ltv_pct": float(ltv_pct),
            "owner_margin_inr": f2(owner_margin),
            "post_margin_free_cash_inr": f2(post_margin_free_cash),
            "post_margin_and_recovery_free_cash_inr": f2(post_margin_and_recovery),
            "free_cash_after_cash_capex_inr": f2(free_cash_after_capex),
            "cash_vs_loan_note": (
                f"Gross liquidity ₹{f2(closing_liq)/1e5:.2f}L less ₹{f2(open_ap)/1e5:.2f}L open supplier bills "
                f"and ₹{f2(pending_nov_gst)/1e5:.2f}L pending GST leaves ₹{f2(net_free_cash)/1e5:.2f}L Net Free Cash. "
                f"At 75% LTV on a ₹{f2(assumed_machine_cost)/1e5:.2f}L machine (₹{f2(loan_ask)/1e5:.2f}L loan + ₹{f2(owner_margin)/1e5:.2f}L owner margin), "
                f"free working-capital buffer remains ₹{f2(post_margin_free_cash)/1e5:.2f}L "
                f"(rising to ₹{f2(post_margin_and_recovery)/1e5:.2f}L once 50% / ₹{f2(half_ar_recovery)/1e5:.2f}L of >60d AR is collected)."
            ),
            "min_monthly_cash_point": {
                "month": min_cash_row["month"],
                "balance": min_cash_row["ending_bank_plus_cash"],
                "note": f"Lowest cash point in {min_cash_row['month']} (reflects opening-cutover collection timing).",
            },
            "avg_monthly_ebitda": f2(avg_ebitda),
            "min_monthly_ebitda": f2(min_ebitda),
            "ebitda_purchases_basis": f2(total_ebitda_purch),
            "ebitda_inventory_adjusted": f2(total_ebitda_inv_adj),
            "inventory_build_inr": f2(inv_build),
            "ebitda_dscr_avg_45l": base_ebitda_dscr_avg,
            "post_tax_dscr_avg_45l": base_post_tax_dscr_avg,
            "post_tax_dscr_worst_45l": base_post_tax_dscr_worst,
            "avg_monthly_operating_cash": f2(avg_op_cash),
            "cash_trajectory": [
                {
                    "month": r["month"],
                    "ending_liquidity": r["ending_bank_plus_cash"],
                    "operating_cash_before_debt": r["operating_cash_before_debt"],
                    "ebitda": r["ebitda"],
                }
                for r in series
            ],
        },
        "voucher_numbers": [s["voucher_number"] for s in schedule[-4:]] or [
            r["voucher_number"]
            for r in conn.execute("SELECT voucher_number FROM vouchers ORDER BY vdate DESC LIMIT 4").fetchall()
        ],
        "formula_note": (
            f"Net Free Cash = Gross Bank ({primary_bank})+Cash - Open AP - Pending GST; "
            "Post-Tax DSCR = (Monthly EBITDA * 0.75) / (Existing EMI + Proposed EMI)."
        ),
    }


def get_profitability_and_inventory(conn: sqlite3.Connection) -> dict[str, Any]:
    meta = _get_meta(conn)
    series, _ = _compute_monthly_ledger_series(conn)

    totals = defaultdict(lambda: ZERO)
    for r in series:
        for k in (
            "taxable_sales",
            "raw_material_purchases",
            "wages",
            "power_fuel",
            "direct_expenses",
            "salaries",
            "factory_rent",
            "freight_outward",
            "repairs_maintenance",
            "indirect_expenses_ex_interest",
            "ebitda",
            "interest_term_loan",
            "net_profit_before_dep",
            "output_gst",
            "input_gst",
            "gst_paid",
        ):
            totals[k] += Decimal(str(r[k]))

    sales = totals["taxable_sales"] or Decimal("1")
    stock_rows = conn.execute("SELECT * FROM stock_items ORDER BY closing_value_paise DESC").fetchall()
    inv_items = []
    open_stock_val = ZERO
    close_stock_val = ZERO
    for sr in stock_rows:
        ov = dec_from_paise(sr["opening_value_paise"])
        cv = dec_from_paise(sr["closing_value_paise"])
        open_stock_val += ov
        close_stock_val += cv
        inv_items.append(
            {
                "stock_item": sr["name"],
                "unit": sr["unit"],
                "opening_qty": float(Decimal(sr["opening_qty_str"])),
                "opening_value": f2(ov),
                "closing_qty": float(Decimal(sr["closing_qty_str"])),
                "closing_value": f2(cv),
                "value_change": f2(cv - ov),
            }
        )

    ap_rows = conn.execute(
        """
        SELECT l.name, (l.opening_paise + COALESCE(SUM(le.amount_paise), 0)) AS bal_paise
        FROM ledgers l
        LEFT JOIN ledger_entries le ON le.ledger_name = l.name
        WHERE l.parent = 'Sundry Creditors'
        GROUP BY l.name
        ORDER BY bal_paise DESC
        """
    ).fetchall()
    payables = [
        {"supplier": r["name"], "open_payables": f2(dec_from_paise(r["bal_paise"] or 0))}
        for r in ap_rows
    ]
    total_ap = sum((Decimal(str(p["open_payables"])) for p in payables), ZERO)

    variable_costs = totals["raw_material_purchases"] + totals["direct_expenses"] + totals["freight_outward"]
    fixed_opex = max(ZERO, totals["indirect_expenses_ex_interest"] - totals["freight_outward"])

    sample_vouchers = [
        r["voucher_number"]
        for r in conn.execute(
            "SELECT voucher_number FROM vouchers WHERE vchtype IN ('Purchase','Payment') ORDER BY vdate DESC LIMIT 6"
        ).fetchall()
    ]

    hygiene_notes = list(meta["anomalies"])
    if totals["output_gst"] > 0 and totals["input_gst"] > 0:
        net_gst_rem = totals["output_gst"] - totals["input_gst"] - totals["gst_paid"]
        hygiene_notes.append(
            {
                "type": "GST_OFFSET_UNPASSED",
                "ledger": "Duties & Taxes (Output/Input GST)",
                "detail": (
                    f"Output GST (₹{f2(totals['output_gst'])/1e5:.2f}L) minus Input GST (₹{f2(totals['input_gst'])/1e5:.2f}L) "
                    f"minus Cash GST Paid (₹{f2(totals['gst_paid'])/1e5:.2f}L) = ₹{f2(net_gst_rem)/1e5:.2f}L net GST pending."
                ),
            }
        )

    return {
        "as_of_date": meta["as_of_date"],
        "cost_structure": {
            "taxable_sales": f2(sales),
            "raw_material_purchases": f2(totals["raw_material_purchases"]),
            "rm_pct_of_sales": f2(totals["raw_material_purchases"] / sales * Decimal("100")),
            "direct_expenses": f2(totals["direct_expenses"]),
            "direct_pct_of_sales": f2(totals["direct_expenses"] / sales * Decimal("100")),
            "indirect_expenses_ex_interest": f2(totals["indirect_expenses_ex_interest"]),
            "indirect_pct_of_sales": f2(totals["indirect_expenses_ex_interest"] / sales * Decimal("100")),
            "variable_cost_ratio_pct": f2(variable_costs / sales * Decimal("100")),
            "monthly_fixed_opex_avg": f2(fixed_opex / Decimal(len(series) or 1)),
            "ebitda": f2(totals["ebitda"]),
            "ebitda_purchases_basis": f2(totals["ebitda"]),
            "ebitda_inventory_adjusted": f2(totals["ebitda"] + (close_stock_val - open_stock_val)),
            "ebitda_margin_pct": f2(totals["ebitda"] / sales * Decimal("100")),
            "net_profit_before_dep": f2(totals["net_profit_before_dep"]),
            "expense_breakdown": {
                "Raw Material Purchases": f2(totals["raw_material_purchases"]),
                "Direct Expenses": f2(totals["direct_expenses"]),
                "Indirect Expenses (ex-Interest)": f2(totals["indirect_expenses_ex_interest"]),
                "Interest on Term Loan": f2(totals["interest_term_loan"]),
            },
        },
        "inventory": {
            "opening_value": f2(open_stock_val),
            "closing_value": f2(close_stock_val),
            "net_build": f2(close_stock_val - open_stock_val),
            "items": inv_items,
        },
        "payables": {
            "total_open_payables": f2(total_ap),
            "suppliers": payables,
        },
        "data_hygiene_notes": hygiene_notes,
        "voucher_numbers": sample_vouchers,
        "formula_note": "Accrual P&L ex-GST + StockItem valuation from XML masters + Sundry Creditors balances.",
    }


def simulate_loan(
    conn: sqlite3.Connection,
    amount_inr: float | None = None,
    annual_rate_pct: float = 12.5,
    tenure_months: int = 60,
) -> dict[str, Any]:
    debt_info = get_debt_and_liquidity(conn)
    rev_info = get_revenue_trend(conn)
    series = rev_info["monthly_series"]

    effective_amt = amount_inr if amount_inr is not None else get_requested_loan_amount(conn)
    principal = Decimal(str(effective_amt))
    rate = Decimal(str(annual_rate_pct))
    new_emi = calc_emi_decimal(principal, rate, tenure_months)
    existing_emi = Decimal(str(debt_info["existing_loan"]["next_month_emi"]))
    combined_ds = existing_emi + new_emi

    avg_ebitda = Decimal(str(debt_info["liquidity"]["avg_monthly_ebitda"]))
    min_ebitda = Decimal(str(debt_info["liquidity"]["min_monthly_ebitda"]))
    net_free_cash_dec = Decimal(str(debt_info["liquidity"]["net_free_cash_inr"]))
    assumed_machine_cost_dec = (principal / Decimal("0.75")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    owner_margin_dec = assumed_machine_cost_dec - principal
    post_margin_free_cash_dec = net_free_cash_dec - owner_margin_dec

    dscr_avg = (avg_ebitda / combined_ds) if combined_ds > 0 else ZERO
    dscr_worst = (min_ebitda / combined_ds) if combined_ds > 0 else ZERO
    post_tax_factor = Decimal("0.75")
    post_tax_dscr_avg = (avg_ebitda * post_tax_factor / combined_ds) if combined_ds > 0 else ZERO
    post_tax_dscr_worst = (min_ebitda * post_tax_factor / combined_ds) if combined_ds > 0 else ZERO
    avg_surplus = avg_ebitda - combined_ds
    worst_surplus = min_ebitda - combined_ds
    total_interest_payable = new_emi * Decimal(tenure_months) - principal

    if dscr_worst >= Decimal("2.0") and worst_surplus >= Decimal("200000"):
        verdict = "comfortable"
        verdict_label = "Comfortable"
        verdict_note = (
            f"Even in your slowest month, operating profit covers both EMIs {f2(dscr_worst):.2f}x "
            f"with ₹{f2(worst_surplus)/1e5:.2f}L left over."
        )
    elif dscr_worst >= Decimal("1.35") and worst_surplus >= Decimal("50000"):
        verdict = "tight"
        verdict_label = "Manageable, watch slow months"
        verdict_note = (
            f"Monthly EMI fits average earnings ({f2(dscr_avg):.2f}x cover), "
            f"but buffer narrows to ₹{f2(worst_surplus)/1e5:.2f}L in slow months."
        )
    else:
        verdict = "risky"
        verdict_label = "Tight — extend tenure or collect overdue bills"
        verdict_note = (
            f"Combined EMIs strain slow-month profits (worst-month cover {f2(dscr_worst):.2f}x)."
        )

    monthly_cushion = [
        {
            "month": r["month"],
            "ebitda": r["ebitda"],
            "combined_debt_service": f2(combined_ds),
            "post_debt_cushion": f2(Decimal(str(r["ebitda"])) - combined_ds),
        }
        for r in series
    ]

    return {
        "as_of_date": debt_info["as_of_date"],
        "loan_amount_inr": f2(principal),
        "assumed_machine_cost_inr": f2(assumed_machine_cost_dec),
        "ltv_pct": 75.0,
        "owner_margin_inr": f2(owner_margin_dec),
        "net_free_cash_inr": f2(net_free_cash_dec),
        "post_margin_free_cash_inr": f2(post_margin_free_cash_dec),
        "annual_rate_pct": float(rate),
        "tenure_months": tenure_months,
        "proposed_monthly_emi": f2(new_emi),
        "existing_monthly_emi": f2(existing_emi),
        "existing_loan_lender": debt_info["existing_loan"]["lender"],
        "existing_remaining_months": debt_info["existing_loan"]["remaining_months"],
        "combined_monthly_debt_service": f2(combined_ds),
        "post_sahyadri_monthly_emi": f2(new_emi),
        "total_interest_over_tenure": f2(total_interest_payable),
        "avg_monthly_ebitda": f2(avg_ebitda),
        "worst_month_ebitda": f2(min_ebitda),
        "avg_monthly_cash_buffer_after_debt": f2(avg_surplus),
        "worst_month_cash_buffer_after_debt": f2(worst_surplus),
        "dscr_average": round(float(dscr_avg), 2),
        "dscr_worst_month": round(float(dscr_worst), 2),
        "post_tax_dscr_average": round(float(post_tax_dscr_avg), 2),
        "post_tax_dscr_worst_month": round(float(post_tax_dscr_worst), 2),
        "verdict": verdict,
        "verdict_label": verdict_label,
        "verdict_note": verdict_note,
        "monthly_cushion": monthly_cushion,
        "voucher_numbers": debt_info["voucher_numbers"],
        "formula_note": "Standard reducing-balance EMI formula; DSCR = Monthly EBITDA / (Existing EMI + Proposed EMI).",
    }


def get_owner_summary(conn: sqlite3.Connection) -> dict[str, Any]:
    summary = get_business_summary(conn)
    ar = get_receivables_aging(conn)
    debt = get_debt_and_liquidity(conn)
    rev = get_revenue_trend(conn)
    loan_ask = get_requested_loan_amount(conn)
    sim = simulate_loan(conn, loan_ask, 12.5, 60)

    priority_calls = []
    for c in sorted(
        ar["customers"],
        key=lambda x: (x["overdue_over_60"], x["overdue_over_30"], x["open_receivables"]),
        reverse=True,
    ):
        if c["open_receivables"] <= 0:
            continue
        oldest = c["open_invoices"][0] if c["open_invoices"] else None
        priority_calls.append(
            {
                "customer": c["customer"],
                "open_receivables": c["open_receivables"],
                "overdue_over_30": c["overdue_over_30"],
                "overdue_over_60": c["overdue_over_60"],
                "max_open_age_days": c["max_open_age_days"],
                "usual_pay_days": round(c["avg_dso_days"]),
                "status": c["status"],
                "oldest_invoice": oldest,
                "plain_summary": (
                    f"₹{c['open_receivables']/1e5:.2f}L pending (oldest bill {c['max_open_age_days']}d; usual {round(c['avg_dso_days'])}d)"
                ),
            }
        )

    jj = rev["june_july_diagnosis"]
    return {
        "as_of_date": summary["as_of_date"],
        "company_name": summary["company_name"],
        "location": summary["location"],
        "loan_request_inr": loan_ask,
        "existing_loan_lender": debt["existing_loan"]["lender"],
        "cash_in_bank_and_hand": summary["closing_total_liquidity"],
        "cash_in_bank": summary["closing_bank_balance"],
        "cash_in_hand": summary["closing_cash_balance"],
        "open_accounts_payable": debt["liquidity"]["open_accounts_payable"],
        "pending_nov_gst_payable": debt["liquidity"]["pending_nov_gst_payable"],
        "net_free_cash_inr": debt["liquidity"]["net_free_cash_inr"],
        "monthly_cash_burn_inr": debt["liquidity"]["monthly_cash_burn_inr"],
        "cash_vs_loan_note": debt["liquidity"]["cash_vs_loan_note"],
        "money_owed_to_you": ar["total_open_receivables"],
        "overdue_gt_60_inr": ar["overdue_gt_60_inr"],
        "overdue_over_60": ar["overdue_gt_60_inr"],
        "avg_monthly_profit_before_dep": debt["liquidity"]["avg_monthly_ebitda"],
        "existing_loan_balance": debt["existing_loan"]["closing_balance"],
        "existing_loan_emi": debt["existing_loan"]["next_month_emi"],
        "default_loan_simulation": sim,
        "who_to_call_first": priority_calls[:5],
        "june_july_explainer": {
            "dip_window_label": jj["dip_window_label"],
            "pre_dip_avg": jj["pre_dip_avg_sales"],
            "dip_avg": jj["dip_avg_sales"],
            "post_dip_avg": jj["post_dip_avg_sales"],
            "dip_pct": jj["dip_pct"],
            "plain_story": jj["driver"],
        },
        "voucher_numbers": ar["voucher_numbers"],
    }


def get_voucher_details(conn: sqlite3.Connection, voucher_number: str) -> dict[str, Any] | None:
    """Return full parsed Tally voucher line items, taxes, bill refs, and payment status."""
    target = voucher_number.strip()
    row = conn.execute(
        "SELECT * FROM vouchers WHERE voucher_number = ? LIMIT 1",
        (target,),
    ).fetchone()
    if not row:
        row = conn.execute(
            "SELECT * FROM vouchers WHERE LOWER(voucher_number) = LOWER(?) LIMIT 1",
            (target,),
        ).fetchone()
    if not row:
        return None

    vid = row["id"]
    ledger_rows = conn.execute(
        "SELECT ledger_name, amount_paise, is_deemed_positive, source_tag FROM ledger_entries WHERE voucher_id = ? ORDER BY id ASC",
        (vid,),
    ).fetchall()
    inv_rows = conn.execute(
        "SELECT stock_item, rate_str, rate_unit, qty_str, qty_unit, amount_paise FROM inventory_entries WHERE voucher_id = ? ORDER BY id ASC",
        (vid,),
    ).fetchall()
    bill_rows = conn.execute(
        "SELECT party_ledger, bill_name, bill_type, amount_paise FROM bill_allocations WHERE voucher_id = ? ORDER BY id ASC",
        (vid,),
    ).fetchall()

    # Determine primary voucher amount (max debit/credit side = total invoice/payment value)
    max_side_paise = max((abs(r["amount_paise"]) for r in ledger_rows), default=0)

    ledger_entries = [
        {
            "ledger_name": r["ledger_name"],
            "amount_inr": f2(abs(dec_from_paise(r["amount_paise"]))),
            "side": "Dr" if r["amount_paise"] < 0 else "Cr",
            "source_tag": r["source_tag"],
        }
        for r in ledger_rows
    ]
    inventory_entries = [
        {
            "stock_item": r["stock_item"],
            "qty": r["qty_str"],
            "unit": r["qty_unit"],
            "rate": r["rate_str"],
            "rate_unit": r["rate_unit"],
            "amount_inr": f2(abs(dec_from_paise(r["amount_paise"]))),
        }
        for r in inv_rows
    ]
    bill_allocations = [
        {
            "party_ledger": r["party_ledger"],
            "bill_name": r["bill_name"],
            "bill_type": r["bill_type"],
            "amount_inr": f2(abs(dec_from_paise(r["amount_paise"]))),
        }
        for r in bill_rows
    ]

    # Compute exact settlement status for any New Ref bills
    meta = _get_meta(conn)
    as_of_str = meta.get("as_of_date", row["vdate"])
    as_of_date = datetime.strptime(as_of_str, "%Y-%m-%d").date()
    vdate_obj = datetime.strptime(row["vdate"], "%Y-%m-%d").date()
    age_days = max(0, (as_of_date - vdate_obj).days)

    payment_status: str | None = None
    open_amount_inr: float | None = None
    settling_vouchers: list[dict[str, Any]] = []

    new_bills = [r for r in bill_rows if r["bill_type"] == "New Ref"]
    if new_bills:
        total_orig = ZERO
        total_settled = ZERO
        for nb in new_bills:
            total_orig += abs(dec_from_paise(nb["amount_paise"]))
            ag_rows = conn.execute(
                """
                SELECT ba.amount_paise, v.voucher_number, v.vdate
                FROM bill_allocations ba
                JOIN vouchers v ON v.id = ba.voucher_id
                WHERE ba.bill_type = 'Agst Ref' AND ba.party_ledger = ? AND ba.bill_name = ?
                ORDER BY v.vdate ASC
                """,
                (nb["party_ledger"], nb["bill_name"]),
            ).fetchall()
            for ag in ag_rows:
                amt = abs(dec_from_paise(ag["amount_paise"]))
                total_settled += amt
                settling_vouchers.append(
                    {
                        "voucher_number": ag["voucher_number"],
                        "date": ag["vdate"],
                        "amount_inr": f2(amt),
                    }
                )
        remaining = max(ZERO, total_orig - total_settled)
        open_amount_inr = f2(remaining)
        if remaining <= Decimal("1.00"):
            payment_status = "Paid"
        elif total_settled > ZERO:
            payment_status = f"Partial ({age_days}d open)"
        else:
            payment_status = f"Open ({age_days}d)"
    elif any(r["bill_type"] == "Agst Ref" for r in bill_rows):
        payment_status = "Settlement"

    return {
        "voucher_number": row["voucher_number"],
        "voucher_type": row["vchtype"],
        "date": row["vdate"],
        "month": row["month"],
        "party_ledger": row["party_ledger"] or row["vchtype"],
        "narration": row["narration"],
        "total_amount_inr": f2(dec_from_paise(max_side_paise)),
        "balanced": abs(row["net_balance_paise"]) <= 5,
        "payment_status": payment_status,
        "open_amount_inr": open_amount_inr,
        "settling_vouchers": settling_vouchers,
        "ledger_entries": ledger_entries,
        "inventory_entries": inventory_entries,
        "bill_allocations": bill_allocations,
    }
