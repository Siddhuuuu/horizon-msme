"""Tests for dynamic Tally XML upload, XML-agnostic metric extraction, and sample reload."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app


SYNTHETIC_TALLY_XML = """<?xml version="1.0" encoding="UTF-8"?>
<ENVELOPE>
  <HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER>
  <BODY>
    <IMPORTDATA>
      <REQUESTDESC>
        <REPORTNAME>All Masters</REPORTNAME>
        <STATICVARIABLES><SVCURRENTCOMPANY>Apex Precision Gears Pvt Ltd</SVCURRENTCOMPANY></STATICVARIABLES>
      </REQUESTDESC>
      <REQUESTDATA>
        <TALLYMESSAGE><LEDGER NAME="HDFC Bank - CA 9012" ACTION="Create"><PARENT>Bank Accounts</PARENT><OPENINGBALANCE>-1500000.00</OPENINGBALANCE></LEDGER></TALLYMESSAGE>
        <TALLYMESSAGE><LEDGER NAME="Petty Cash" ACTION="Create"><PARENT>Cash-in-Hand</PARENT><OPENINGBALANCE>-25000.00</OPENINGBALANCE></LEDGER></TALLYMESSAGE>
        <TALLYMESSAGE><LEDGER NAME="Term Loan - Kotak Mahindra" ACTION="Create"><PARENT>Secured Loans</PARENT><OPENINGBALANCE>1200000.00</OPENINGBALANCE></LEDGER></TALLYMESSAGE>
        <TALLYMESSAGE><LEDGER NAME="Sales - Gears" ACTION="Create"><PARENT>Sales Accounts</PARENT><OPENINGBALANCE>0.00</OPENINGBALANCE></LEDGER></TALLYMESSAGE>
        <TALLYMESSAGE><LEDGER NAME="Purchase - Steel" ACTION="Create"><PARENT>Purchase Accounts</PARENT><OPENINGBALANCE>0.00</OPENINGBALANCE></LEDGER></TALLYMESSAGE>
        <TALLYMESSAGE><LEDGER NAME="Omega Motors Ltd" ACTION="Create"><PARENT>Sundry Debtors</PARENT><OPENINGBALANCE>0.00</OPENINGBALANCE></LEDGER></TALLYMESSAGE>
        <TALLYMESSAGE><LEDGER NAME="Zenith Steel Corp" ACTION="Create"><PARENT>Sundry Creditors</PARENT><OPENINGBALANCE>0.00</OPENINGBALANCE></LEDGER></TALLYMESSAGE>
        <TALLYMESSAGE><LEDGER NAME="Wages" ACTION="Create"><PARENT>Direct Expenses</PARENT><OPENINGBALANCE>0.00</OPENINGBALANCE></LEDGER></TALLYMESSAGE>
        <TALLYMESSAGE>
          <VOUCHER VCHTYPE="Sales" ACTION="Create">
            <DATE>20260615</DATE><VOUCHERTYPENAME>Sales</VOUCHERTYPENAME><VOUCHERNUMBER>APX-001</VOUCHERNUMBER>
            <PARTYLEDGERNAME>Omega Motors Ltd</PARTYLEDGERNAME>
            <LEDGERENTRIES.LIST><LEDGERNAME>Omega Motors Ltd</LEDGERNAME><ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE><AMOUNT>-2000000.00</AMOUNT><BILLALLOCATIONS.LIST><NAME>APX-001</NAME><BILLTYPE>New Ref</BILLTYPE><AMOUNT>-2000000.00</AMOUNT></BILLALLOCATIONS.LIST></LEDGERENTRIES.LIST>
            <LEDGERENTRIES.LIST><LEDGERNAME>Sales - Gears</LEDGERNAME><ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE><AMOUNT>2000000.00</AMOUNT></LEDGERENTRIES.LIST>
          </VOUCHER>
        </TALLYMESSAGE>
        <TALLYMESSAGE>
          <VOUCHER VCHTYPE="Sales" ACTION="Create">
            <DATE>20260715</DATE><VOUCHERTYPENAME>Sales</VOUCHERTYPENAME><VOUCHERNUMBER>APX-002</VOUCHERNUMBER>
            <PARTYLEDGERNAME>Omega Motors Ltd</PARTYLEDGERNAME>
            <LEDGERENTRIES.LIST><LEDGERNAME>Omega Motors Ltd</LEDGERNAME><ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE><AMOUNT>-1200000.00</AMOUNT><BILLALLOCATIONS.LIST><NAME>APX-002</NAME><BILLTYPE>New Ref</BILLTYPE><AMOUNT>-1200000.00</AMOUNT></BILLALLOCATIONS.LIST></LEDGERENTRIES.LIST>
            <LEDGERENTRIES.LIST><LEDGERNAME>Sales - Gears</LEDGERNAME><ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE><AMOUNT>1200000.00</AMOUNT></LEDGERENTRIES.LIST>
          </VOUCHER>
        </TALLYMESSAGE>
        <TALLYMESSAGE>
          <VOUCHER VCHTYPE="Sales" ACTION="Create">
            <DATE>20260815</DATE><VOUCHERTYPENAME>Sales</VOUCHERTYPENAME><VOUCHERNUMBER>APX-003</VOUCHERNUMBER>
            <PARTYLEDGERNAME>Omega Motors Ltd</PARTYLEDGERNAME>
            <LEDGERENTRIES.LIST><LEDGERNAME>Omega Motors Ltd</LEDGERNAME><ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE><AMOUNT>-2400000.00</AMOUNT><BILLALLOCATIONS.LIST><NAME>APX-003</NAME><BILLTYPE>New Ref</BILLTYPE><AMOUNT>-2400000.00</AMOUNT></BILLALLOCATIONS.LIST></LEDGERENTRIES.LIST>
            <LEDGERENTRIES.LIST><LEDGERNAME>Sales - Gears</LEDGERNAME><ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE><AMOUNT>2400000.00</AMOUNT></LEDGERENTRIES.LIST>
          </VOUCHER>
        </TALLYMESSAGE>
        <TALLYMESSAGE>
          <VOUCHER VCHTYPE="Purchase" ACTION="Create">
            <DATE>20260618</DATE><VOUCHERTYPENAME>Purchase</VOUCHERTYPENAME><VOUCHERNUMBER>PUR-01</VOUCHERNUMBER>
            <PARTYLEDGERNAME>Zenith Steel Corp</PARTYLEDGERNAME>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>Zenith Steel Corp</LEDGERNAME><ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE><AMOUNT>900000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>Purchase - Steel</LEDGERNAME><ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE><AMOUNT>-900000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
          </VOUCHER>
        </TALLYMESSAGE>
        <TALLYMESSAGE>
          <VOUCHER VCHTYPE="Receipt" ACTION="Create">
            <DATE>20260720</DATE><VOUCHERTYPENAME>Receipt</VOUCHERTYPENAME><VOUCHERNUMBER>RC-01</VOUCHERNUMBER>
            <PARTYLEDGERNAME>Omega Motors Ltd</PARTYLEDGERNAME>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>HDFC Bank - CA 9012</LEDGERNAME><ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE><AMOUNT>-2000000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>Omega Motors Ltd</LEDGERNAME><ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE><AMOUNT>2000000.00</AMOUNT><BILLALLOCATIONS.LIST><NAME>APX-001</NAME><BILLTYPE>Agst Ref</BILLTYPE><AMOUNT>2000000.00</AMOUNT></BILLALLOCATIONS.LIST></ALLLEDGERENTRIES.LIST>
          </VOUCHER>
        </TALLYMESSAGE>
      </REQUESTDATA>
    </IMPORTDATA>
  </BODY>
</ENVELOPE>
"""


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_upload.db"
    up_file = tmp_path / "uploaded_tally.xml"
    monkeypatch.setattr(config, "DB_PATH", db_file)
    monkeypatch.setattr(config, "UPLOADED_XML_PATH", up_file)
    import app.db as db_mod
    monkeypatch.setattr(db_mod, "DB_PATH", db_file)
    with TestClient(app) as c:
        yield c


def test_dynamic_xml_upload_and_sample_reload(client: TestClient):
    h0 = client.get("/health").json()
    assert h0["status"] == "ok"
    assert h0["company"] == "Shree Ganesh Polymers"
    assert "live_llm_configured" in h0
    assert "live_stt_configured" in h0

    # Upload a synthetic XML with completely different company, bank, and loan
    up = client.post(
        "/api/xml/upload",
        files={"file": ("apex.xml", SYNTHETIC_TALLY_XML.encode("utf-8"), "application/xml")},
    )
    assert up.status_code == 200
    up_data = up.json()
    assert up_data["company_name"] == "Apex Precision Gears Pvt Ltd"
    assert up_data["voucher_count"] == 5
    assert up_data["currency_stats"]["annual_taxable_sales"] == pytest.approx(5600000.0, abs=1.0)

    wb = client.get("/api/lender/workbench").json()
    assert wb["applicant"]["company_name"] == "Apex Precision Gears Pvt Ltd"
    assert wb["visibility"]["shared_count"] == 3
    debt = wb["sections"]["debt_and_cash"]["data"]
    assert debt["liquidity"]["primary_bank_name"] == "HDFC Bank - CA 9012"
    assert debt["existing_loan"]["lender"] == "Kotak Mahindra"
    assert debt["existing_loan"]["closing_balance"] == pytest.approx(1200000.0, abs=1.0)

    # Reload default sample XML
    rel = client.post("/api/xml/load-sample")
    assert rel.status_code == 200
    assert rel.json()["company_name"] == "Shree Ganesh Polymers"
    wb2 = client.get("/api/lender/workbench").json()
    assert wb2["applicant"]["company_name"] == "Shree Ganesh Polymers"
