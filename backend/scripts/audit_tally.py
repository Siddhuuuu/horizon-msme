"""Standalone ground-truth audit script for shree_ganesh_polymers_tally.xml.

Uses stdlib xml.etree.ElementTree and decimal.Decimal for zero-approximation
accounting verification. Outputs backend/data/audit_summary.json and prints
a comprehensive console audit report.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any


ROOT_DIR = Path(__file__).resolve().parents[2]
XML_PATH = ROOT_DIR / "shree_ganesh_polymers_tally.xml"
OUT_PATH = ROOT_DIR / "backend" / "data" / "audit_summary.json"

ZERO = Decimal("0.00")
Q2 = Decimal("0.01")


def d(val: str | int | float | Decimal | None) -> Decimal:
    if val is None:
        return ZERO
    s = str(val).strip()
    if not s:
        return ZERO
    return Decimal(s)


def q2(val: Decimal) -> Decimal:
    return val.quantize(Q2, rounding=ROUND_HALF_UP)


def f2(val: Decimal) -> float:
    return float(q2(val))


def parse_date(yyyymmdd: str) -> date:
    return datetime.strptime(yyyymmdd.strip(), "%Y%m%d").date()


def parse_qty(qty_text: str | None) -> tuple[Decimal, str]:
    if not qty_text:
        return ZERO, ""
    m = re.match(r"^\s*([-+]?\d+(?:\.\d+)?)\s*(.*)$", qty_text.strip())
    if not m:
        return ZERO, ""
    return Decimal(m.group(1)), m.group(2).strip()


def parse_rate(rate_text: str | None) -> tuple[Decimal, str]:
    if not rate_text:
        return ZERO, ""
    m = re.match(r"^\s*([-+]?\d+(?:\.\d+)?)\s*/?\s*(.*)$", rate_text.strip())
    if not m:
        return ZERO, ""
    return Decimal(m.group(1)), m.group(2).strip()


def calc_emi(principal: Decimal, annual_rate_pct: Decimal, tenure_months: int) -> Decimal:
    if tenure_months <= 0:
        return ZERO
    r = (annual_rate_pct / Decimal("100")) / Decimal("12")
    if r == ZERO:
        return principal / Decimal(tenure_months)
    one_plus_r_n = (Decimal("1") + r) ** tenure_months
    emi = principal * r * one_plus_r_n / (one_plus_r_n - Decimal("1"))
    return emi


def run_audit(xml_path: Path = XML_PATH, out_path: Path = OUT_PATH) -> dict[str, Any]:
    tree = ET.parse(xml_path)
    root = tree.getroot()

    company_el = root.find(".//STATICVARIABLES/SVCURRENTCOMPANY")
    company_name = company_el.text.strip() if company_el is not None and company_el.text else "Unknown"

    # 1. Masters: Ledgers & StockItems
    ledgers: dict[str, dict[str, Any]] = {}
    for led in root.findall(".//TALLYMESSAGE/LEDGER"):
        name = led.attrib.get("NAME", "").strip()
        parent = (led.findtext("PARENT") or "").strip()
        opening = d(led.findtext("OPENINGBALANCE"))
        ledgers[name] = {
            "name": name,
            "parent": parent,
            "opening_raw": opening,  # Tally convention: Debit < 0, Credit > 0
            "opening_type": "Debit" if opening < 0 else ("Credit" if opening > 0 else "Zero"),
            "opening_abs": abs(opening),
        }

    opening_trial_sum = sum((v["opening_raw"] for v in ledgers.values()), ZERO)

    stock_items: dict[str, dict[str, Any]] = {}
    for st in root.findall(".//TALLYMESSAGE/STOCKITEM"):
        name = st.attrib.get("NAME", "").strip()
        unit = (st.findtext("BASEUNITS") or "").strip()
        oq, _ = parse_qty(st.findtext("OPENINGBALANCE"))
        ov = abs(d(st.findtext("OPENINGVALUE")))
        cq, _ = parse_qty(st.findtext("CLOSINGBALANCE"))
        cv = abs(d(st.findtext("CLOSINGVALUE")))
        stock_items[name] = {
            "name": name,
            "unit": unit,
            "opening_qty": oq,
            "opening_value": ov,
            "closing_qty": cq,
            "closing_value": cv,
        }

    # Ledger name anomalies
    anomalies: list[dict[str, str]] = []

    # 2. Vouchers
    vouchers: list[dict[str, Any]] = []
    vch_counts: dict[str, int] = defaultdict(int)
    rounding_diffs: list[dict[str, Any]] = []

    # Tracking structures
    ledger_running: dict[str, Decimal] = {k: v["opening_raw"] for k, v in ledgers.items()}
    monthly: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))
    monthly_cash_end: dict[str, Decimal] = {}

    # Customer & SKU tracking by month
    customer_monthly_sales: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))
    customer_total_sales: dict[str, Decimal] = defaultdict(lambda: ZERO)
    customer_monthly_invoices: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    sku_monthly: dict[str, dict[str, dict[str, Any]]] = defaultdict(
        lambda: defaultdict(lambda: {"qty": ZERO, "amount": ZERO, "rates": set()})
    )

    # Bill allocations tracking
    # key = (party, bill_name)
    bills: dict[tuple[str, str], dict[str, Any]] = {}
    agst_refs: list[dict[str, Any]] = []

    # Debt tracking
    loan_payments: list[dict[str, Any]] = []

    all_dates: list[date] = []

    raw_vouchers = root.findall(".//TALLYMESSAGE/VOUCHER")
    parsed_vouchers = []
    for idx, v in enumerate(raw_vouchers):
        vdate = parse_date(v.findtext("DATE") or "")
        vtype = (v.attrib.get("VCHTYPE") or v.findtext("VOUCHERTYPENAME") or "").strip()
        vnum = (v.findtext("VOUCHERNUMBER") or "").strip()
        party = (v.findtext("PARTYLEDGERNAME") or "").strip()
        narration = (v.findtext("NARRATION") or "").strip()
        parsed_vouchers.append((vdate, idx, v, vtype, vnum, party, narration))

    # Process in chronological order for accurate cash trajectory
    parsed_vouchers.sort(key=lambda x: (x[0], x[1]))

    for vdate, _idx, v, vtype, vnum, party, narration in parsed_vouchers:
        all_dates.append(vdate)
        vch_counts[vtype] += 1
        ym = vdate.strftime("%Y-%m")

        # Parse ledger entries from BOTH ALLLEDGERENTRIES.LIST and LEDGERENTRIES.LIST
        ledger_lines: list[dict[str, Any]] = []
        for tag in ("ALLLEDGERENTRIES.LIST", "LEDGERENTRIES.LIST"):
            for le in v.findall(tag):
                lname = (le.findtext("LEDGERNAME") or "").strip()
                amt = d(le.findtext("AMOUNT"))
                is_pos = (le.findtext("ISDEEMEDPOSITIVE") or "").strip()
                bill_allocs = []
                for ba in le.findall("BILLALLOCATIONS.LIST"):
                    bill_allocs.append(
                        {
                            "name": (ba.findtext("NAME") or "").strip(),
                            "bill_type": (ba.findtext("BILLTYPE") or "").strip(),
                            "amount": d(ba.findtext("AMOUNT")),
                        }
                    )
                ledger_lines.append(
                    {
                        "ledger": lname,
                        "amount": amt,
                        "is_deemed_positive": is_pos,
                        "source": tag,
                        "bills": bill_allocs,
                    }
                )

        # Parse inventory entries and accounting allocations (Sales revenue lives here!)
        inv_lines: list[dict[str, Any]] = []
        inv_ledger_lines: list[dict[str, Any]] = []
        for ie in v.findall("ALLINVENTORYENTRIES.LIST"):
            sname = (ie.findtext("STOCKITEMNAME") or "").strip()
            rate_val, rate_unit = parse_rate(ie.findtext("RATE"))
            qty_val, qty_unit = parse_qty(ie.findtext("ACTUALQTY"))
            amt = d(ie.findtext("AMOUNT"))
            allocs = []
            for aa in ie.findall("ACCOUNTINGALLOCATIONS.LIST"):
                al_name = (aa.findtext("LEDGERNAME") or "").strip()
                al_amt = d(aa.findtext("AMOUNT"))
                allocs.append({"ledger": al_name, "amount": al_amt})
                inv_ledger_lines.append(
                    {
                        "ledger": al_name,
                        "amount": al_amt,
                        "is_deemed_positive": "No" if al_amt > 0 else "Yes",
                        "source": "ALLINVENTORYENTRIES.LIST/ACCOUNTINGALLOCATIONS.LIST",
                        "bills": [],
                    }
                )
            inv_lines.append(
                {
                    "stock_item": sname,
                    "rate": rate_val,
                    "rate_unit": rate_unit,
                    "qty": qty_val,
                    "qty_unit": qty_unit,
                    "amount": amt,
                    "allocations": allocs,
                }
            )

        # Effective double-entry lines:
        # For Sales vouchers, LEDGERENTRIES.LIST has Party + Output GST,
        # and ALLINVENTORYENTRIES.LIST -> ACCOUNTINGALLOCATIONS.LIST has Sales - Moulded Parts.
        # For Purchase vouchers, ALLLEDGERENTRIES.LIST already has Purchase - Raw Material + Party + Input GST,
        # and ALLINVENTORYENTRIES.LIST has no ACCOUNTINGALLOCATIONS.LIST.
        all_posting_lines = ledger_lines + inv_ledger_lines
        voucher_sum = sum((x["amount"] for x in all_posting_lines), ZERO)
        if voucher_sum != ZERO:
            rounding_diffs.append(
                {
                    "voucher_number": vnum,
                    "date": vdate.isoformat(),
                    "vchtype": vtype,
                    "net_sum": str(voucher_sum),
                    "narration": narration,
                }
            )

        # Update running ledger balances
        for line in all_posting_lines:
            lname = line["ledger"]
            ledger_running[lname] = ledger_running.get(lname, ZERO) + line["amount"]

        # Bill allocation matching
        for line in ledger_lines:
            lname = line["ledger"]
            parent = ledgers.get(lname, {}).get("parent", "")
            for ba in line["bills"]:
                bname = ba["name"]
                btype = ba["bill_type"]
                bamt = ba["amount"]
                if btype == "New Ref":
                    bills[(lname, bname)] = {
                        "party": lname,
                        "parent": parent,  # Sundry Debtors or Sundry Creditors
                        "bill_name": bname,
                        "voucher_number": vnum,
                        "vchtype": vtype,
                        "bill_date": vdate,
                        "original_amount": abs(bamt),
                        "signed_amount": bamt,
                        "settled_amount": ZERO,
                        "settlements": [],
                    }
                elif btype == "Agst Ref":
                    agst_refs.append(
                        {
                            "party": lname,
                            "parent": parent,
                            "bill_name": bname,
                            "payment_voucher": vnum,
                            "payment_date": vdate,
                            "vchtype": vtype,
                            "amount": abs(bamt),
                        }
                    )

        # Monthly P&L & Cash Flow aggregation
        if vtype == "Sales":
            taxable = ZERO
            out_gst = ZERO
            gross = ZERO
            for line in all_posting_lines:
                lname = line["ledger"]
                parent = ledgers.get(lname, {}).get("parent", "")
                if parent == "Sales Accounts":
                    taxable += line["amount"]  # Credit is positive
                elif "Output" in lname:
                    out_gst += line["amount"]
                elif parent == "Sundry Debtors":
                    gross += abs(line["amount"])  # Debit is negative
            monthly[ym]["taxable_sales"] += taxable
            monthly[ym]["output_gst"] += out_gst
            monthly[ym]["gross_sales"] += gross

            if party:
                customer_monthly_sales[party][ym] += taxable
                customer_total_sales[party] += taxable
                customer_monthly_invoices[party][ym] += 1
            for il in inv_lines:
                sn = il["stock_item"]
                sku_monthly[sn][ym]["qty"] += il["qty"]
                sku_monthly[sn][ym]["amount"] += abs(il["amount"])
                sku_monthly[sn][ym]["rates"].add(il["rate"])

        elif vtype == "Purchase":
            taxable = ZERO
            in_gst = ZERO
            gross = ZERO
            for line in all_posting_lines:
                lname = line["ledger"]
                parent = ledgers.get(lname, {}).get("parent", "")
                if parent == "Purchase Accounts":
                    taxable += abs(line["amount"])  # Debit is negative
                elif "Input" in lname:
                    in_gst += abs(line["amount"])
                elif parent == "Sundry Creditors":
                    gross += line["amount"]  # Credit is positive
            monthly[ym]["raw_material_purchases"] += taxable
            monthly[ym]["input_gst"] += in_gst
            monthly[ym]["gross_purchases"] += gross

        elif vtype == "Receipt":
            inflow = ZERO
            for line in all_posting_lines:
                parent = ledgers.get(line["ledger"], {}).get("parent", "")
                if parent in ("Bank Accounts", "Cash-in-Hand"):
                    inflow += abs(line["amount"])  # Bank/Cash debited (negative)
            monthly[ym]["cash_receipts"] += inflow

        elif vtype == "Payment":
            # Break down payment lines
            bank_out = ZERO
            is_loan_emi = False
            loan_prin = ZERO
            loan_int = ZERO
            for line in all_posting_lines:
                lname = line["ledger"]
                parent = ledgers.get(lname, {}).get("parent", "")
                if parent in ("Bank Accounts", "Cash-in-Hand"):
                    bank_out += line["amount"]  # Credit is positive outflow
                elif lname == "Wages - Machine Operators":
                    monthly[ym]["wages"] += abs(line["amount"])
                elif lname == "Power & Fuel":
                    monthly[ym]["power_fuel"] += abs(line["amount"])
                elif lname == "Salaries":
                    monthly[ym]["salaries"] += abs(line["amount"])
                elif lname == "Factory Rent":
                    monthly[ym]["factory_rent"] += abs(line["amount"])
                elif lname == "Freight Outward":
                    monthly[ym]["freight_outward"] += abs(line["amount"])
                elif lname == "Repairs & Maintenance":
                    monthly[ym]["repairs_maintenance"] += abs(line["amount"])
                elif lname == "Interest on Term Loan":
                    amt_abs = abs(line["amount"])
                    monthly[ym]["interest_term_loan"] += amt_abs
                    is_loan_emi = True
                    loan_int += amt_abs
                elif lname == "Term Loan - Sahyadri Co-op Bank":
                    amt_abs = abs(line["amount"])
                    monthly[ym]["loan_principal_repaid"] += amt_abs
                    is_loan_emi = True
                    loan_prin += amt_abs
                elif parent == "Sundry Creditors":
                    monthly[ym]["supplier_payments"] += abs(line["amount"])
                elif "Output" in lname:
                    monthly[ym]["gst_paid"] += abs(line["amount"])
                else:
                    monthly[ym]["other_payments"] += abs(line["amount"])

            monthly[ym]["cash_payments"] += bank_out
            if is_loan_emi:
                loan_payments.append(
                    {
                        "date": vdate.isoformat(),
                        "month": ym,
                        "voucher_number": vnum,
                        "principal": loan_prin,
                        "interest": loan_int,
                        "total_emi": loan_prin + loan_int,
                    }
                )

        # Record end-of-month Bank + Cash balance after each voucher
        bank_bal = -(ledger_running.get("Union Commerce Bank - CA 4417", ZERO))
        cash_bal = -(ledger_running.get("Cash", ZERO))
        monthly_cash_end[ym] = bank_bal + cash_bal

        vouchers.append(
            {
                "date": vdate.isoformat(),
                "month": ym,
                "vchtype": vtype,
                "voucher_number": vnum,
                "party": party,
                "narration": narration,
            }
        )

    # Match Agst Ref settlements to New Ref bills
    unmatched_agst: list[dict[str, Any]] = []
    for ag in agst_refs:
        key = (ag["party"], ag["bill_name"])
        if key not in bills:
            unmatched_agst.append(ag)
            continue
        b = bills[key]
        days_to_pay = (ag["payment_date"] - b["bill_date"]).days
        b["settled_amount"] += ag["amount"]
        b["settlements"].append(
            {
                "payment_voucher": ag["payment_voucher"],
                "payment_date": ag["payment_date"].isoformat(),
                "amount": ag["amount"],
                "days_to_pay": days_to_pay,
            }
        )

    first_date = min(all_dates)
    last_date = max(all_dates)
    as_of_date = last_date + timedelta(days=1)

    # Monthly table & totals
    months_sorted = sorted(monthly.keys())
    monthly_rows: list[dict[str, Any]] = []
    totals: dict[str, Decimal] = defaultdict(lambda: ZERO)

    opening_bank = abs(ledgers["Union Commerce Bank - CA 4417"]["opening_raw"])
    opening_cash = abs(ledgers["Cash"]["opening_raw"])
    opening_liquidity = opening_bank + opening_cash

    for ym in months_sorted:
        m = monthly[ym]
        taxable_sales = m["taxable_sales"]
        output_gst = m["output_gst"]
        gross_sales = m["gross_sales"]
        rm_purchases = m["raw_material_purchases"]
        input_gst = m["input_gst"]
        direct_exp = m["wages"] + m["power_fuel"]
        indirect_ex_interest = (
            m["salaries"] + m["factory_rent"] + m["freight_outward"] + m["repairs_maintenance"]
        )
        interest = m["interest_term_loan"]
        ebitda = taxable_sales - rm_purchases - direct_exp - indirect_ex_interest
        net_profit_before_dep = ebitda - interest
        operating_cash_surplus = m["cash_receipts"] - (
            m["cash_payments"] - m["loan_principal_repaid"] - interest
        )
        net_cash_flow = m["cash_receipts"] - m["cash_payments"]
        ending_cash = monthly_cash_end[ym]

        row = {
            "month": ym,
            "taxable_sales": f2(taxable_sales),
            "output_gst": f2(output_gst),
            "gross_sales": f2(gross_sales),
            "raw_material_purchases": f2(rm_purchases),
            "input_gst": f2(input_gst),
            "gross_purchases": f2(m["gross_purchases"]),
            "wages": f2(m["wages"]),
            "power_fuel": f2(m["power_fuel"]),
            "direct_expenses": f2(direct_exp),
            "salaries": f2(m["salaries"]),
            "factory_rent": f2(m["factory_rent"]),
            "freight_outward": f2(m["freight_outward"]),
            "repairs_maintenance": f2(m["repairs_maintenance"]),
            "indirect_expenses_ex_interest": f2(indirect_ex_interest),
            "interest_term_loan": f2(interest),
            "loan_principal_repaid": f2(m["loan_principal_repaid"]),
            "ebitda": f2(ebitda),
            "ebitda_margin_pct": f2((ebitda / taxable_sales * Decimal("100")) if taxable_sales > 0 else ZERO),
            "net_profit_before_dep": f2(net_profit_before_dep),
            "cash_receipts": f2(m["cash_receipts"]),
            "cash_payments": f2(m["cash_payments"]),
            "supplier_payments": f2(m["supplier_payments"]),
            "gst_paid": f2(m["gst_paid"]),
            "operating_cash_before_debt": f2(operating_cash_surplus),
            "net_cash_flow": f2(net_cash_flow),
            "ending_bank_plus_cash": f2(ending_cash),
        }
        monthly_rows.append(row)

        for k in (
            "taxable_sales",
            "output_gst",
            "gross_sales",
            "raw_material_purchases",
            "input_gst",
            "wages",
            "power_fuel",
            "salaries",
            "factory_rent",
            "freight_outward",
            "repairs_maintenance",
            "interest_term_loan",
            "loan_principal_repaid",
            "cash_receipts",
            "cash_payments",
            "supplier_payments",
            "gst_paid",
        ):
            totals[k] += m[k]
        totals["direct_expenses"] += direct_exp
        totals["indirect_expenses_ex_interest"] += indirect_ex_interest
        totals["ebitda"] += ebitda
        totals["net_profit_before_dep"] += net_profit_before_dep
        totals["operating_cash_before_debt"] += operating_cash_surplus
        totals["net_cash_flow"] += net_cash_flow

    # June-July Dip Deep Dive
    # Compare Baseline (Dec-May), Dip (Jun-Jul), Recovery (Aug-Nov)
    def avg_months(ms: list[str], key: str) -> Decimal:
        vals = [Decimal(str(r[key])) for r in monthly_rows if r["month"] in ms]
        return sum(vals, ZERO) / Decimal(len(vals)) if vals else ZERO

    pre_dip_months = [m for m in months_sorted if m <= "2026-05"]
    dip_months = [m for m in months_sorted if m in ("2026-06", "2026-07")]
    post_dip_months = [m for m in months_sorted if m >= "2026-08"]

    # Customer comparison: Pre-dip avg vs Jun-Jul avg vs Post-dip avg
    customer_dip_breakdown = []
    for cust in sorted(customer_total_sales.keys(), key=lambda c: customer_total_sales[c], reverse=True):
        pre_vals = [customer_monthly_sales[cust][m] for m in pre_dip_months]
        dip_vals = [customer_monthly_sales[cust][m] for m in dip_months]
        post_vals = [customer_monthly_sales[cust][m] for m in post_dip_months]
        pre_avg = sum(pre_vals, ZERO) / Decimal(len(pre_vals)) if pre_vals else ZERO
        dip_avg = sum(dip_vals, ZERO) / Decimal(len(dip_vals)) if dip_vals else ZERO
        post_avg = sum(post_vals, ZERO) / Decimal(len(post_vals)) if post_vals else ZERO
        pct_change = ((dip_avg - pre_avg) / pre_avg * Decimal("100")) if pre_avg > 0 else ZERO
        customer_dip_breakdown.append(
            {
                "customer": cust,
                "total_sales_12m": f2(customer_total_sales[cust]),
                "pre_dip_monthly_avg": f2(pre_avg),
                "jun_2026": f2(customer_monthly_sales[cust].get("2026-06", ZERO)),
                "jul_2026": f2(customer_monthly_sales[cust].get("2026-07", ZERO)),
                "jun_jul_avg": f2(dip_avg),
                "post_dip_monthly_avg": f2(post_avg),
                "dip_vs_pre_pct": f2(pct_change),
            }
        )

    # SKU comparison: volume vs unit rate across months
    sku_dip_breakdown = []
    for sn in sorted(sku_monthly.keys()):
        pre_qty = sum((sku_monthly[sn][m]["qty"] for m in pre_dip_months), ZERO) / Decimal(len(pre_dip_months))
        dip_qty = sum((sku_monthly[sn][m]["qty"] for m in dip_months), ZERO) / Decimal(len(dip_months))
        post_qty = sum((sku_monthly[sn][m]["qty"] for m in post_dip_months), ZERO) / Decimal(len(post_dip_months))
        pre_amt = sum((sku_monthly[sn][m]["amount"] for m in pre_dip_months), ZERO) / Decimal(len(pre_dip_months))
        dip_amt = sum((sku_monthly[sn][m]["amount"] for m in dip_months), ZERO) / Decimal(len(dip_months))
        all_rates = sorted({float(r) for m in months_sorted for r in sku_monthly[sn][m]["rates"]})
        qty_pct = ((dip_qty - pre_qty) / pre_qty * Decimal("100")) if pre_qty > 0 else ZERO
        sku_dip_breakdown.append(
            {
                "stock_item": sn,
                "unit_rates_observed": all_rates,
                "pre_dip_avg_qty": f2(pre_qty),
                "jun_jul_avg_qty": f2(dip_qty),
                "post_dip_avg_qty": f2(post_qty),
                "qty_change_pct": f2(qty_pct),
                "pre_dip_avg_amt": f2(pre_amt),
                "jun_jul_avg_amt": f2(dip_amt),
            }
        )

    # 5. Receivables & Payables Aging as of as_of_date
    receivables_by_cust: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "total_sales_gross": ZERO,
            "open_amount": ZERO,
            "buckets": {"0-30": ZERO, "31-60": ZERO, "61-90": ZERO, "90+": ZERO},
            "open_invoices": [],
            "paid_days": [],
            "paid_days_h1": [],  # Dec-May invoices
            "paid_days_h2": [],  # Jun-Nov invoices
            "invoice_count": 0,
            "paid_count": 0,
        }
    )
    payables_by_supp: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "total_purchases_gross": ZERO,
            "open_amount": ZERO,
            "buckets": {"0-30": ZERO, "31-60": ZERO, "61-90": ZERO, "90+": ZERO},
            "open_bills": [],
            "paid_days": [],
        }
    )

    def age_bucket(days: int) -> str:
        if days <= 30:
            return "0-30"
        if days <= 60:
            return "31-60"
        if days <= 90:
            return "61-90"
        return "90+"

    for (_party, _bname), b in sorted(bills.items(), key=lambda kv: (kv[1]["bill_date"], kv[1]["bill_name"])):
        orig = b["original_amount"]
        settled = b["settled_amount"]
        remaining = q2(orig - settled)
        age_days = (as_of_date - b["bill_date"]).days
        bkt = age_bucket(age_days)

        if b["parent"] == "Sundry Debtors":
            rec = receivables_by_cust[b["party"]]
            rec["total_sales_gross"] += orig
            rec["invoice_count"] += 1
            if b["settlements"]:
                # weighted or exact payment days
                last_pay_days = max(s["days_to_pay"] for s in b["settlements"])
                rec["paid_days"].append(last_pay_days)
                rec["paid_count"] += 1
                if b["bill_date"].strftime("%Y-%m") <= "2026-05":
                    rec["paid_days_h1"].append(last_pay_days)
                else:
                    rec["paid_days_h2"].append(last_pay_days)
            if remaining > Decimal("0.05"):
                rec["open_amount"] += remaining
                rec["buckets"][bkt] += remaining
                rec["open_invoices"].append(
                    {
                        "invoice_number": b["bill_name"],
                        "date": b["bill_date"].isoformat(),
                        "original_amount": f2(orig),
                        "settled_amount": f2(settled),
                        "open_amount": f2(remaining),
                        "age_days": age_days,
                        "bucket": bkt,
                    }
                )
        elif b["parent"] == "Sundry Creditors":
            pay = payables_by_supp[b["party"]]
            pay["total_purchases_gross"] += orig
            if b["settlements"]:
                last_pay_days = max(s["days_to_pay"] for s in b["settlements"])
                pay["paid_days"].append(last_pay_days)
            if remaining > Decimal("0.05"):
                pay["open_amount"] += remaining
                pay["buckets"][bkt] += remaining
                pay["open_bills"].append(
                    {
                        "bill_number": b["bill_name"],
                        "date": b["bill_date"].isoformat(),
                        "original_amount": f2(orig),
                        "open_amount": f2(remaining),
                        "age_days": age_days,
                        "bucket": bkt,
                    }
                )

    total_open_receivables = sum((v["open_amount"] for v in receivables_by_cust.values()), ZERO)
    total_taxable_sales_12m = totals["taxable_sales"]
    total_ar_buckets = {b: ZERO for b in ("0-30", "31-60", "61-90", "90+")}

    customer_ar_summary = []
    for cust, rec in sorted(
        receivables_by_cust.items(),
        key=lambda kv: (kv[1]["open_amount"], customer_total_sales[kv[0]]),
        reverse=True,
    ):
        for b in total_ar_buckets:
            total_ar_buckets[b] += rec["buckets"][b]
        avg_dso = sum(rec["paid_days"]) / len(rec["paid_days"]) if rec["paid_days"] else 0.0
        h1_dso = sum(rec["paid_days_h1"]) / len(rec["paid_days_h1"]) if rec["paid_days_h1"] else 0.0
        h2_dso = sum(rec["paid_days_h2"]) / len(rec["paid_days_h2"]) if rec["paid_days_h2"] else 0.0
        max_open_age = max((inv["age_days"] for inv in rec["open_invoices"]), default=0)
        rev_share = (
            (customer_total_sales[cust] / total_taxable_sales_12m * Decimal("100"))
            if total_taxable_sales_12m > 0
            else ZERO
        )
        ar_share = (
            (rec["open_amount"] / total_open_receivables * Decimal("100"))
            if total_open_receivables > 0
            else ZERO
        )
        customer_ar_summary.append(
            {
                "customer": cust,
                "taxable_sales_12m": f2(customer_total_sales[cust]),
                "revenue_share_pct": f2(rev_share),
                "open_receivables": f2(rec["open_amount"]),
                "receivables_share_pct": f2(ar_share),
                "buckets": {b: f2(rec["buckets"][b]) for b in ("0-30", "31-60", "61-90", "90+")},
                "max_open_age_days": max_open_age,
                "avg_dso_paid_days": round(avg_dso, 2),
                "h1_dso_days": round(h1_dso, 2),
                "h2_dso_days": round(h2_dso, 2),
                "dso_drift_days": round(h2_dso - h1_dso, 2),
                "open_invoice_count": len(rec["open_invoices"]),
                "open_invoices": rec["open_invoices"],
            }
        )

    # Concentration metrics (by 12M taxable revenue)
    rev_sorted = sorted(customer_ar_summary, key=lambda x: x["taxable_sales_12m"], reverse=True)
    top3_rev_share = round(sum(x["revenue_share_pct"] for x in rev_sorted[:3]), 2)
    top5_rev_share = round(sum(x["revenue_share_pct"] for x in rev_sorted[:5]), 2)
    hhi_rev = round(sum(x["revenue_share_pct"] ** 2 for x in rev_sorted), 1)
    ar_sorted = sorted(customer_ar_summary, key=lambda x: x["open_receivables"], reverse=True)
    top3_ar_share = round(sum(x["receivables_share_pct"] for x in ar_sorted[:3]), 2)

    total_open_payables = sum((v["open_amount"] for v in payables_by_supp.values()), ZERO)
    supplier_ap_summary = []
    for supp, pay in sorted(payables_by_supp.items(), key=lambda kv: kv[1]["open_amount"], reverse=True):
        avg_dpo = sum(pay["paid_days"]) / len(pay["paid_days"]) if pay["paid_days"] else 0.0
        supplier_ap_summary.append(
            {
                "supplier": supp,
                "total_purchases_gross": f2(pay["total_purchases_gross"]),
                "open_payables": f2(pay["open_amount"]),
                "buckets": {b: f2(pay["buckets"][b]) for b in ("0-30", "31-60", "61-90", "90+")},
                "avg_days_to_pay": round(avg_dpo, 2),
                "open_bills": pay["open_bills"],
            }
        )

    # Verify debtor & creditor ledger running balances vs bill totals
    debtor_ledger_sum = sum(
        (-ledger_running[k] for k, v in ledgers.items() if v["parent"] == "Sundry Debtors"), ZERO
    )
    creditor_ledger_sum = sum(
        (ledger_running[k] for k, v in ledgers.items() if v["parent"] == "Sundry Creditors"), ZERO
    )

    # 6. Existing Debt & 45L Loan Stress Test
    loan_opening = ledgers["Term Loan - Sahyadri Co-op Bank"]["opening_abs"]
    loan_closing = ledger_running["Term Loan - Sahyadri Co-op Bank"]
    total_prin_paid = sum((lp["principal"] for lp in loan_payments), ZERO)
    total_int_paid = sum((lp["interest"] for lp in loan_payments), ZERO)

    # Compute implied annual rate from first loan payment: interest / opening_balance * 12
    implied_rates = []
    running_loan_bal = loan_opening
    for lp in loan_payments:
        if running_loan_bal > 0:
            ann_rate = (lp["interest"] / running_loan_bal) * Decimal("1200")
            implied_rates.append(float(ann_rate))
        running_loan_bal -= lp["principal"]

    monthly_prin = loan_payments[-1]["principal"] if loan_payments else ZERO
    remaining_months = int((loan_closing / monthly_prin).to_integral_value(rounding=ROUND_HALF_UP)) if monthly_prin > 0 else 0
    next_month_interest = (loan_closing * Decimal("11.5") / Decimal("1200")) if loan_closing > 0 else ZERO
    current_existing_emi = monthly_prin + next_month_interest

    avg_monthly_ebitda = totals["ebitda"] / Decimal(len(months_sorted))
    min_monthly_ebitda = min(Decimal(str(r["ebitda"])) for r in monthly_rows)
    avg_monthly_op_cash = totals["operating_cash_before_debt"] / Decimal(len(months_sorted))
    min_monthly_op_cash = min(Decimal(str(r["operating_cash_before_debt"])) for r in monthly_rows)
    ending_bank = -ledger_running["Union Commerce Bank - CA 4417"]
    ending_cash = -ledger_running["Cash"]
    ending_liquidity = ending_bank + ending_cash
    nov_row = monthly[months_sorted[-1]] if months_sorted else {}
    pending_nov_gst = (nov_row.get("output_gst", ZERO) - nov_row.get("input_gst", ZERO))
    net_free_cash = ending_liquidity - total_open_payables - pending_nov_gst
    avg_monthly_cash_burn = totals["cash_payments"] / Decimal(len(months_sorted))
    post_tax_factor = Decimal("0.75")

    new_loan_principal = Decimal("4500000.00")
    stress_scenarios = []
    for rate in ("11.0", "12.0", "12.5", "13.0", "14.0"):
        r_dec = Decimal(rate)
        for tenure in (36, 48, 60):
            new_emi = calc_emi(new_loan_principal, r_dec, tenure)
            combined_ds = current_existing_emi + new_emi
            dscr_avg_ebitda = avg_monthly_ebitda / combined_ds if combined_ds > 0 else ZERO
            dscr_worst_ebitda = min_monthly_ebitda / combined_ds if combined_ds > 0 else ZERO
            dscr_post_tax_avg = (avg_monthly_ebitda * post_tax_factor) / combined_ds if combined_ds > 0 else ZERO
            dscr_post_tax_worst = (min_monthly_ebitda * post_tax_factor) / combined_ds if combined_ds > 0 else ZERO
            dscr_avg_op_cash = avg_monthly_op_cash / combined_ds if combined_ds > 0 else ZERO
            stress_scenarios.append(
                {
                    "rate_pct": float(r_dec),
                    "tenure_months": tenure,
                    "proposed_emi": f2(new_emi),
                    "existing_emi_next_month": f2(current_existing_emi),
                    "combined_monthly_debt_service": f2(combined_ds),
                    "dscr_avg_ebitda": round(float(dscr_avg_ebitda), 2),
                    "dscr_worst_ebitda": round(float(dscr_worst_ebitda), 2),
                    "post_tax_dscr_avg": round(float(dscr_post_tax_avg), 2),
                    "post_tax_dscr_worst": round(float(dscr_post_tax_worst), 2),
                    "dscr_avg_operating_cash": round(float(dscr_avg_op_cash), 2),
                    "avg_monthly_surplus_after_debt": f2(avg_monthly_ebitda - combined_ds),
                    "worst_month_surplus_after_debt": f2(min_monthly_ebitda - combined_ds),
                }
            )

    # 7. Inventory Movement
    inv_purchases_qty: dict[str, Decimal] = defaultdict(lambda: ZERO)
    inv_purchases_amt: dict[str, Decimal] = defaultdict(lambda: ZERO)
    inv_sales_qty: dict[str, Decimal] = defaultdict(lambda: ZERO)
    inv_sales_amt: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for vdate, _idx, v, vtype, _vnum, _party, _narr in parsed_vouchers:
        for ie in v.findall("ALLINVENTORYENTRIES.LIST"):
            sn = (ie.findtext("STOCKITEMNAME") or "").strip()
            qv, _ = parse_qty(ie.findtext("ACTUALQTY"))
            av = abs(d(ie.findtext("AMOUNT")))
            if vtype == "Purchase":
                inv_purchases_qty[sn] += qv
                inv_purchases_amt[sn] += av
            elif vtype == "Sales":
                inv_sales_qty[sn] += qv
                inv_sales_amt[sn] += av

    inventory_summary = []
    total_open_stock_val = ZERO
    total_close_stock_val = ZERO
    for sn, st in stock_items.items():
        total_open_stock_val += st["opening_value"]
        total_close_stock_val += st["closing_value"]
        inventory_summary.append(
            {
                "stock_item": sn,
                "unit": st["unit"],
                "opening_qty": f2(st["opening_qty"]),
                "opening_value": f2(st["opening_value"]),
                "purchased_qty": f2(inv_purchases_qty[sn]),
                "purchased_value": f2(inv_purchases_amt[sn]),
                "sold_qty": f2(inv_sales_qty[sn]),
                "sold_sales_value": f2(inv_sales_amt[sn]),
                "closing_qty": f2(st["closing_qty"]),
                "closing_value": f2(st["closing_value"]),
                "value_change": f2(st["closing_value"] - st["opening_value"]),
            }
        )

    # Closing Balance Sheet Snapshot (before depreciation)
    closing_trial_sum = sum(ledger_running.values(), ZERO)
    summary = {
        "metadata": {
            "company_name": company_name,
            "first_voucher_date": first_date.isoformat(),
            "last_voucher_date": last_date.isoformat(),
            "as_of_date": as_of_date.isoformat(),
            "months_count": len(months_sorted),
            "total_vouchers": sum(vch_counts.values()),
            "voucher_counts": dict(vch_counts),
        },
        "integrity": {
            "opening_trial_balance_sum": f2(opening_trial_sum),
            "closing_trial_balance_sum": f2(closing_trial_sum),
            "rounding_diff_vouchers_count": len(rounding_diffs),
            "rounding_diff_vouchers": rounding_diffs,
            "unmatched_agst_refs_count": len(unmatched_agst),
            "debtor_ledger_vs_bills_diff": f2(debtor_ledger_sum - total_open_receivables),
            "creditor_ledger_vs_bills_diff": f2(creditor_ledger_sum - total_open_payables),
            "anomalies": anomalies,
        },
        "masters": {
            "opening_bank": f2(opening_bank),
            "opening_cash": f2(opening_cash),
            "opening_liquidity": f2(opening_liquidity),
            "opening_term_loan": f2(loan_opening),
            "opening_capital": f2(ledgers["Capital - Rajesh Mehta"]["opening_abs"]),
            "opening_fixed_assets": f2(ledgers["Plant & Machinery"]["opening_abs"]),
            "opening_stock_value": f2(total_open_stock_val),
            "closing_bank": f2(ending_bank),
            "closing_cash": f2(ending_cash),
            "closing_liquidity": f2(ending_liquidity),
            "open_accounts_payable": f2(total_open_payables),
            "pending_nov_gst_payable": f2(pending_nov_gst),
            "net_free_cash": f2(net_free_cash),
            "avg_monthly_cash_burn": f2(avg_monthly_cash_burn),
            "closing_stock_value": f2(total_close_stock_val),
            "output_gst_ledger_balance": f2(ledger_running.get("Output CGST 9%", ZERO) + ledger_running.get("Output SGST 9%", ZERO)),
            "input_gst_ledger_balance": f2(-ledger_running.get("Input CGST 9%", ZERO) - ledger_running.get("Input SGST 9%", ZERO)),
        },
        "annual_totals": {
            "taxable_sales": f2(totals["taxable_sales"]),
            "output_gst": f2(totals["output_gst"]),
            "gross_sales": f2(totals["gross_sales"]),
            "raw_material_purchases": f2(totals["raw_material_purchases"]),
            "input_gst": f2(totals["input_gst"]),
            "direct_expenses": f2(totals["direct_expenses"]),
            "wages": f2(totals["wages"]),
            "power_fuel": f2(totals["power_fuel"]),
            "indirect_expenses_ex_interest": f2(totals["indirect_expenses_ex_interest"]),
            "salaries": f2(totals["salaries"]),
            "factory_rent": f2(totals["factory_rent"]),
            "freight_outward": f2(totals["freight_outward"]),
            "repairs_maintenance": f2(totals["repairs_maintenance"]),
            "ebitda": f2(totals["ebitda"]),
            "ebitda_purchases_basis": f2(totals["ebitda"]),
            "ebitda_inventory_adjusted": f2(totals["ebitda"] + (total_close_stock_val - total_open_stock_val)),
            "ebitda_margin_pct": f2(totals["ebitda"] / totals["taxable_sales"] * Decimal("100")),
            "interest_term_loan": f2(totals["interest_term_loan"]),
            "net_profit_before_dep": f2(totals["net_profit_before_dep"]),
            "loan_principal_repaid": f2(totals["loan_principal_repaid"]),
            "cash_receipts": f2(totals["cash_receipts"]),
            "cash_payments": f2(totals["cash_payments"]),
            "gst_paid": f2(totals["gst_paid"]),
            "avg_monthly_ebitda": f2(avg_monthly_ebitda),
            "min_monthly_ebitda": f2(min_monthly_ebitda),
            "avg_monthly_op_cash_before_debt": f2(avg_monthly_op_cash),
            "min_monthly_op_cash_before_debt": f2(min_monthly_op_cash),
        },
        "monthly_pnl_cashflow": monthly_rows,
        "june_july_dip": {
            "pre_dip_avg_taxable_sales": f2(avg_months(pre_dip_months, "taxable_sales")),
            "dip_avg_taxable_sales": f2(avg_months(dip_months, "taxable_sales")),
            "post_dip_avg_taxable_sales": f2(avg_months(post_dip_months, "taxable_sales")),
            "pre_dip_avg_ebitda": f2(avg_months(pre_dip_months, "ebitda")),
            "dip_avg_ebitda": f2(avg_months(dip_months, "ebitda")),
            "post_dip_avg_ebitda": f2(avg_months(post_dip_months, "ebitda")),
            "customer_breakdown": customer_dip_breakdown,
            "sku_breakdown": sku_dip_breakdown,
        },
        "receivables_aging": {
            "as_of_date": as_of_date.isoformat(),
            "total_open_receivables": f2(total_open_receivables),
            "buckets": {b: f2(total_ar_buckets[b]) for b in ("0-30", "31-60", "61-90", "90+")},
            "top3_revenue_share_pct": top3_rev_share,
            "top5_revenue_share_pct": top5_rev_share,
            "revenue_hhi": hhi_rev,
            "top3_receivables_share_pct": top3_ar_share,
            "customers": customer_ar_summary,
        },
        "payables_aging": {
            "total_open_payables": f2(total_open_payables),
            "suppliers": supplier_ap_summary,
        },
        "debt_and_stress_test": {
            "existing_loan_ledger": "Term Loan - Sahyadri Co-op Bank",
            "opening_balance": f2(loan_opening),
            "total_principal_repaid": f2(total_prin_paid),
            "total_interest_paid": f2(total_int_paid),
            "closing_balance": f2(loan_closing),
            "monthly_principal_repayment": f2(monthly_prin),
            "remaining_months_approx": remaining_months,
            "implied_annual_interest_rate_pct": round(sum(implied_rates) / len(implied_rates), 2) if implied_rates else 0.0,
            "current_next_month_emi": f2(current_existing_emi),
            "monthly_loan_schedule": [
                {
                    "date": lp["date"],
                    "voucher_number": lp["voucher_number"],
                    "principal": f2(lp["principal"]),
                    "interest": f2(lp["interest"]),
                    "total_emi": f2(lp["total_emi"]),
                }
                for lp in loan_payments
            ],
            "proposed_45l_scenarios": stress_scenarios,
        },
        "inventory": {
            "opening_total_value": f2(total_open_stock_val),
            "closing_total_value": f2(total_close_stock_val),
            "net_inventory_build": f2(total_close_stock_val - total_open_stock_val),
            "items": inventory_summary,
        },
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def print_report(s: dict[str, Any]) -> None:
    meta = s["metadata"]
    integ = s["integrity"]
    m = s["masters"]
    ann = s["annual_totals"]
    print("=" * 88)
    print(f"TALLY AUDIT REPORT: {meta['company_name']}")
    print(f"Period: {meta['first_voucher_date']} to {meta['last_voucher_date']} ({meta['months_count']} months) | As-of: {meta['as_of_date']}")
    print(f"Vouchers ({meta['total_vouchers']}): {meta['voucher_counts']}")
    print("=" * 88)

    print("\n[1] DOUBLE-ENTRY & MASTER INTEGRITY")
    print(f"Opening Trial Sum: ₹{integ['opening_trial_balance_sum']:,.2f} | Closing Trial Sum: ₹{integ['closing_trial_balance_sum']:,.2f}")
    print(f"Debtor Ledger vs Bills Diff: ₹{integ['debtor_ledger_vs_bills_diff']:,.2f} | Creditor Diff: ₹{integ['creditor_ledger_vs_bills_diff']:,.2f}")
    print(f"Unmatched Agst Refs: {integ['unmatched_agst_refs_count']} | Rounding-diff Vouchers: {integ['rounding_diff_vouchers_count']}")
    for rd in integ["rounding_diff_vouchers"]:
        print(f"   - {rd['date']} {rd['voucher_number']} ({rd['vchtype']}): net={rd['net_sum']} | {rd['narration']}")
    for an in integ["anomalies"]:
        print(f"   ! ANOMALY [{an['type']}]: {an['detail']}")

    print("\n[2] OPENING VS CLOSING LIQUIDITY & BALANCES")
    print(f"Opening Bank+Cash: ₹{m['opening_liquidity']:,.2f} (Bank ₹{m['opening_bank']:,.2f} + Cash ₹{m['opening_cash']:,.2f})")
    print(f"Closing Bank+Cash: ₹{m['closing_liquidity']:,.2f} (Bank ₹{m['closing_bank']:,.2f} + Cash ₹{m['closing_cash']:,.2f})")
    print(f"Open AP: ₹{m['open_accounts_payable']:,.2f} | Pending Nov GST: ₹{m['pending_nov_gst_payable']:,.2f} | Net Free Cash: ₹{m['net_free_cash']:,.2f} | Monthly Burn: ₹{m['avg_monthly_cash_burn']:,.2f}")
    print(f"Term Loan: ₹{m['opening_term_loan']:,.2f} -> ₹{s['debt_and_stress_test']['closing_balance']:,.2f}")
    print(f"Stock Value: ₹{m['opening_stock_value']:,.2f} -> ₹{m['closing_stock_value']:,.2f} (EBITDA Purch: ₹{ann['ebitda_purchases_basis']:,.2f} | Inv-Adj: ₹{ann['ebitda_inventory_adjusted']:,.2f})")
    print(f"Unpaid Output GST Bal: ₹{m['output_gst_ledger_balance']:,.2f} | Input GST Credit Bal: ₹{m['input_gst_ledger_balance']:,.2f}")

    print("\n[3] 12-MONTH P&L & CASH FLOW (Amounts in ₹ Lakh)")
    print(f"{'Month':<8} {'Sales':>8} {'RM Purch':>9} {'Direct':>8} {'Indirect':>9} {'EBITDA':>8} {'Mgn%':>6} {'Int':>6} {'EndCash':>9}")
    for r in s["monthly_pnl_cashflow"]:
        print(
            f"{r['month']:<8} "
            f"{r['taxable_sales']/1e5:8.2f} "
            f"{r['raw_material_purchases']/1e5:9.2f} "
            f"{r['direct_expenses']/1e5:8.2f} "
            f"{r['indirect_expenses_ex_interest']/1e5:9.2f} "
            f"{r['ebitda']/1e5:8.2f} "
            f"{r['ebitda_margin_pct']:6.1f} "
            f"{r['interest_term_loan']/1e5:6.2f} "
            f"{r['ending_bank_plus_cash']/1e5:9.2f}"
        )
    print(
        f"TOTAL    "
        f"{ann['taxable_sales']/1e5:8.2f} "
        f"{ann['raw_material_purchases']/1e5:9.2f} "
        f"{ann['direct_expenses']/1e5:8.2f} "
        f"{ann['indirect_expenses_ex_interest']/1e5:9.2f} "
        f"{ann['ebitda']/1e5:8.2f} "
        f"{ann['ebitda_margin_pct']:6.1f} "
        f"{ann['interest_term_loan']/1e5:6.2f} "
        f"{m['closing_liquidity']/1e5:9.2f}"
    )

    print("\n[4] JUNE-JULY DIP DIAGNOSIS (Customer & SKU)")
    jj = s["june_july_dip"]
    print(f"Avg Taxable Sales: Pre-dip ₹{jj['pre_dip_avg_taxable_sales']/1e5:.2f}L -> Jun-Jul ₹{jj['dip_avg_taxable_sales']/1e5:.2f}L -> Post-dip ₹{jj['post_dip_avg_taxable_sales']/1e5:.2f}L")
    print(f"Avg EBITDA:        Pre-dip ₹{jj['pre_dip_avg_ebitda']/1e5:.2f}L -> Jun-Jul ₹{jj['dip_avg_ebitda']/1e5:.2f}L -> Post-dip ₹{jj['post_dip_avg_ebitda']/1e5:.2f}L")
    print("Customer Dip:")
    for c in jj["customer_breakdown"]:
        print(f"  - {c['customer']:<32} Pre:{c['pre_dip_monthly_avg']/1e5:5.2f}L | Jun:{c['jun_2026']/1e5:5.2f}L Jul:{c['jul_2026']/1e5:5.2f}L | Post:{c['post_dip_monthly_avg']/1e5:5.2f}L | Dip:{c['dip_vs_pre_pct']:+6.1f}%")
    print("SKU Volume & Price:")
    for sk in jj["sku_breakdown"]:
        print(f"  - {sk['stock_item']:<25} Rates:{sk['unit_rates_observed']} | Qty Pre:{sk['pre_dip_avg_qty']:7.0f} -> Jun-Jul:{sk['jun_jul_avg_qty']:7.0f} ({sk['qty_change_pct']:+5.1f}%) -> Post:{sk['post_dip_avg_qty']:7.0f}")

    print("\n[5] RECEIVABLES AGING & DSO DRIFT (As of " + s["receivables_aging"]["as_of_date"] + ")")
    ar = s["receivables_aging"]
    print(f"Total Open AR: ₹{ar['total_open_receivables']/1e5:.2f}L | Buckets: { {k: round(v/1e5, 2) for k, v in ar['buckets'].items()} } (₹L)")
    print(f"Top 3 Rev Share: {ar['top3_revenue_share_pct']}% | Top 5 Rev Share: {ar['top5_revenue_share_pct']}% | HHI: {ar['revenue_hhi']} | Top 3 AR Share: {ar['top3_receivables_share_pct']}%")
    for c in ar["customers"]:
        print(
            f"  - {c['customer']:<32} Sales:{c['revenue_share_pct']:5.1f}% | OpenAR:₹{c['open_receivables']/1e5:5.2f}L ({c['receivables_share_pct']:5.1f}%) "
            f"| MaxAge:{c['max_open_age_days']:3d}d | DSO H1:{c['h1_dso_days']:4.1f}d -> H2:{c['h2_dso_days']:4.1f}d (Drift:{c['dso_drift_days']:+5.1f}d)"
        )

    print("\n[6] PAYABLES AGING")
    ap = s["payables_aging"]
    print(f"Total Open AP: ₹{ap['total_open_payables']/1e5:.2f}L")
    for su in ap["suppliers"]:
        print(f"  - {su['supplier']:<32} OpenAP:₹{su['open_payables']/1e5:5.2f}L | AvgPayDays:{su['avg_days_to_pay']:.1f}d | Buckets:{ {k: round(v/1e5, 2) for k, v in su['buckets'].items()} }")

    print("\n[7] DEBT SERVICE & ₹45L LOAN STRESS TEST")
    dt = s["debt_and_stress_test"]
    print(f"Existing Sahyadri Loan: Opening ₹{dt['opening_balance']/1e5:.2f}L -> Closing ₹{dt['closing_balance']/1e5:.2f}L | Implied Rate: {dt['implied_annual_interest_rate_pct']}% | Rem: ~{dt['remaining_months_approx']}m | Next EMI: ₹{dt['current_next_month_emi']:,.2f}")
    print(f"Avg Monthly EBITDA: ₹{ann['avg_monthly_ebitda']/1e5:.2f}L | Min Monthly EBITDA: ₹{ann['min_monthly_ebitda']/1e5:.2f}L")
    print(f"{'Rate':>5} {'Ten':>4} {'NewEMI':>9} {'TotDS':>9} {'DSCR(Avg)':>10} {'DSCR(Min)':>10} {'AvgSurp':>9} {'MinSurp':>9}")
    for sc in dt["proposed_45l_scenarios"]:
        print(
            f"{sc['rate_pct']:5.1f} {sc['tenure_months']:4d} "
            f"{sc['proposed_emi']:9,.0f} {sc['combined_monthly_debt_service']:9,.0f} "
            f"{sc['dscr_avg_ebitda']:10.2f} {sc['dscr_worst_ebitda']:10.2f} "
            f"{sc['avg_monthly_surplus_after_debt']/1e5:9.2f} {sc['worst_month_surplus_after_debt']/1e5:9.2f}"
        )


if __name__ == "__main__":
    summary = run_audit()
    print_report(summary)
