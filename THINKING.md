# Horizon - Credit Note, AI Architecture, and Product Decisions

Source data: `shree_ganesh_polymers_tally.xml` covering 2025-12-01 to 2026-11-29 (761 vouchers, evaluation date 2026-11-30), verified deterministically by `backend/scripts/audit_tally.py` and `backend/data/audit_summary.json`.

---

## 1. Credit Note - Shree Ganesh Polymers

**Verdict: Yes, with conditions — Approve ₹45.00L term loan at 12.5% p.a. for 60 months (75% LTV on ₹60.00L assumed machine cost with ₹15.00L / 25% owner margin), subject to pre-disbursement overdue collection and standard security. Deterministic scorecard: 80.0 / 100 at 100% data visibility.**

Shree Ganesh Polymers (Chakan MIDC, Pune) generates steady cash flow and has paid 12 consecutive EMIs on time to Sahyadri Co-op Bank. Two issues prevent a clean approval: ₹12.36L (11.7% of open receivables) is stuck beyond 60 days across two customers, and paying for the machine requires structuring a standard 25% owner margin without draining working capital.

### Verified Financial Workings (12 Months: Dec 2025 – Nov 2026)

| Metric | Value | Exact Calculation and Source |
|---|---:|---|
| Taxable Revenue (12M) | ₹655.78L | 264 Sales vouchers ex-GST (₹773.82L incl. 18% GST); monthly avg ₹54.65L, CoV 9.2% |
| June–July 2026 Dip | -15.0% | Dec–May avg ₹55.45L/mo to Jun–Jul avg ₹47.14L/mo; 0% unit-price cuts; Aug–Nov avg ₹57.19L/mo |
| EBITDA (Pre-Dep) | ₹123.92L (18.9%) | Purchases-basis ₹10.33L/mo avg (July trough ₹7.85L); inventory-adjusted ₹126.72L (+₹2.80L stock build) |
| Gross vs Net Free Cash | ₹67.39L / ₹27.41L | Bank ₹66.91L + Cash ₹0.48L less Open AP ₹35.12L less Pending Nov GST ₹4.86L (avg burn ₹52.14L/mo) |
| 75% LTV Post-Margin Cash | ₹12.41L Free Cash | ₹27.41L Net Free Cash less ₹15.00L margin (25% of ₹60.00L); rises to ₹18.59L after 50% overdue AR recovery |
| Existing Loan (Sahyadri) | ₹14.80L Closing | ₹28.00L opening less 12 x ₹1.10L principal at 11.5% p.a. (~13m left); next EMI ₹1,24,183 |
| Proposed Loan EMI | ₹1,01,241 / mo | ₹45.00L at 12.5% p.a., 60 months; combined debt service ₹2,25,424/mo during Sahyadri overlap |
| Combined DSCR | 4.58x / 3.44x Post-Tax | EBITDA DSCR 4.58x avg, 3.48x July trough; Post-Tax DSCR (0.75x EBITDA) 3.44x avg, 2.61x July trough |
| Receivables & Overdue AR | ₹105.77L Open | 0–30d ₹64.51L, 31–60d ₹28.90L, 61–90d ₹5.02L, 90+d ₹7.35L; exact >60d total ₹12.36L (11.7%) |
| Top-3 Concentration | 47.93% Sales | Ashoka Auto 22.0%, Deccan Engg 15.01%, Meridian Packaging 10.92% (HHI 1,143; 60.96% of AR) |

### Accounting and Data Notes

Although closing bank and cash total ₹67.39L, ₹35.12L is owed to suppliers and ₹4.86L is pending for November GST, leaving ₹27.41L in Net Free Cash against ₹52.14L/mo average cash outflow. Buying a ₹60.00L machine outright in cash would push free cash to -₹32.59L, whereas 75% LTV leaves ₹12.41L in working-capital reserve. Ledger opening debits (₹76.00L) differ from opening credits (₹90.00L) by ₹14.00L because Tally XML stores ₹30.59L opening stock outside ledger masters with zero opening debtors/creditors (16 vouchers also carry ₹0.01 rounding diffs). Monthly GST ITC offset journals were not passed in Tally, though ₹51.15L cash GST paid matches the remaining ₹4.86L liability. Per organizer clarification, the `Capital - Rajesh Mehta` ledger (₹62.00L) belongs to Mr. Kulkarni.

### Biggest Risk

Overdue collection tail in two buyers combined with 47.93% top-3 revenue concentration: Sunrise Agro Equipment (₹21.07L open, four unpaid Aug–Sep invoices up to 115 days old totaling ₹10.27L >60d despite a 49.75d historical DSO) and Bharat Rail Fabrication (₹9.81L open, including `SGP/2608/0188` for ₹2.10L at 119 days old while Oct–Nov billing continued).

### Pre-Sanction Questions and Conditions

1. Overdue AR recovery (`COV-AR-02`): Explain why Sunrise Agro (`SGP/2608/0186`, `SGP/2608/0187`, `SGP/2609/0208`, `SGP/2609/0209`) and Bharat Rail (`SGP/2608/0188`) invoices stalled beyond 60 days while fresh sales shipped, and collect at least 50% (₹6.18L) before payout, lifting post-margin free cash to ₹18.59L.
2. Owner margin (`COV-LTV-01`): Submit the ₹60.00L machine proforma invoice and proof of ₹15.00L (25%) promoter margin funding.
3. Facility and order pipeline (`COV-DEBT-01`): Confirm Sahyadri Co-op Bank allows a second equipment charge alongside NACH on Union Commerce Bank (CA 4417), and verify customer order backlog supporting capacity expansion.
4. Financial monitoring (`COV-CONC-03`): Provide a CA opening balance sheet bridge for the ₹14.00L Tally cutover difference and commit to quarterly debtor-aging and Ashoka Auto concentration reporting.

---

## 2. AI Architecture

```mermaid
flowchart TD
    Xml["Tally XML"] --> Parse["parser.py (Decimal Parser)"]
    Parse --> Sqlite["SQLite (ledgers, vouchers, bill_allocations)"]
    Sqlite --> Eng["finance_engine.py & decision_engine.py"]
    Eng --> Policy["consent.py (ConsentStore Gate)"]
    Policy -->|Shared| API["FastAPI REST + Scope-Gated Tools"]
    Policy -->|Locked| Deny["ACCESS_DENIED (0 Rows Returned)"]
    API --> LLM["ai_copilot.py (NVIDIA NIM / Groq Fallback)"]
    Mic["Phone Audio"] --> STT["voice_service.py (Groq Whisper / Browser Fallback)"]
    STT --> LLM
    LLM --> Out["Structured JSON + Clickable Voucher Proof"]
```

### Data Model

We parse Tally XML into six normalized SQLite accounting tables (`ledgers`, `stock_items`, `vouchers`, `ledger_entries`, `inventory_entries`, `bill_allocations`) storing amounts in exact integer paise (`amount_paise`). Financial underwriting queries require exact sums across double-entry lines and graph joins from `New Ref` sales invoices to `Agst Ref` receipts—which vector embeddings lose. Our parser handles Tally's two structural traps directly: reading both `<LEDGERENTRIES.LIST>` (used in Sales) and `<ALLLEDGERENTRIES.LIST>` (used in Purchases/Payments/Receipts) alongside `<ACCOUNTINGALLOCATIONS.LIST>`, and normalizing Tally's negative-debit / positive-credit sign convention.

### Answering a Question: Code vs. Model Split

Deterministic Python functions (`finance_engine.py`, `decision_engine.py`) handle all arithmetic, DSO aging, EMI/DSCR math, voucher detail retrieval, and the 4-layer credit scorecard (choosing an auditable NBFC scorecard over a fake ML model trained on one company). The LLM layer (`ai_copilot.py`) routes user intent to Python tools, checks response formatting, and translates facts into everyday Marathi, Hindi, or English for Mr. Kulkarni or crisp underwriting bullets for Ms. Iyer. We use NVIDIA NIM (`nvidia/nemotron-3.5-lightning-30b-a3b` primary, `nvidia/nemotron-3.5-super-vl-120b-a12b` fallback) with Groq `qwen/qwen3.8-27b` and a zero-key deterministic fallback; open-weight NIM models give an upgrade path to on-premise VPC hosting when Indian NBFCs enforce RBI data localization. For voice (`voice_service.py`), we selected Groq `whisper-large-v3-turbo` over NVIDIA NIM Riva Parakeet gRPC because browser `MediaRecorder` emits `.webm`/`.mp4` directly over REST and handles Marathi-Hindi-English code-mixing, while keeping Parakeet plugged behind an optional gRPC adapter.

### Correctness, Guardrails, and Evaluation

Every metric is pre-computed in Python and tagged with `voucher_numbers` that open the raw parsed voucher record in the UI. During live testing of `OWN-2`, we caught `nemotron-3.5-lightning` mis-converting `₹1,01,241` to `₹10.12L` (10x error) when doing mental rupee-to-lakh division; we eliminated this class of error by pre-formatting every `*_display` string (such as `₹1.01L`) in `_compact_for_llm` before the tool output reaches the model. All 18 tests in `pytest -v backend/tests` pass, verifying double-entry balance within ₹0.05, LTV math, XML upload, and voucher lookup. In our automated evaluation (`backend/scripts/eval_ai.py`), all 11 cases passed (`11/11`) with 0 leaked terms and valid SQLite citations: `OWN-1` and `OWN-2` ran on `nvidia/nemotron-3.5-super-vl-120b-a12b`, `OWN-3`, `LND-1`, `LND-2`, and all 3 adversarial prompt-injection tests (`ATK-1` through `ATK-3`) ran and blocked cleanly on live `nvidia/nemotron-3.5-lightning-30b-a3b`, while `OWN-4`, `LND-3`, and `LND-4` completed via `deterministic-fallback` under NIM timeout/rate pacing.

### Access Control

When `role == "lender"`, both FastAPI endpoints (`/api/lender/workbench`, `/api/lender/decision-evaluate`) and `execute_scope_gated_tool` check `ConsentStore.is_shared(scope_id)` in Python before running financial queries. Unshared scopes return only `{"status": "ACCESS_DENIED", "scope_id": "..."}`—no locked rows ever reach the DOM or the LLM prompt context, preventing prompt-injection leakage structurally.

---

## 3. Product Decisions, Exclusions, and Production Roadmap

### Target Users and Exclusions

Mr. Kulkarni (`/owner`) sees cash on hand, priority overdue calls with invoice proof, a ₹ lakh affordability slider showing 25% machine margin impact, plain-language previews of what each sharing toggle reveals ("What does this tell the bank about me?"), and trilingual voice Q&A. We omitted EBITDA, DSCR, HHI, raw ledger tables, and GST grids on mobile because accounting jargon causes drop-off. Ms. Iyer (`/lender`) gets a tabbed desktop workbench (KPIs + 2x2 signals, decision sandbox, pre-sanction checklist, slide-over AI drawer, live backend trace, and a conditional offer trigger once visibility reaches 70%), leaving out owner coaching tips and unrequested accounting dumps. We omitted login and authentication for this single-case prototype.

### What Breaks in Production and Next Steps

- Multi-source triangulation: Tally XML alone is self-reported, so production underwriting must cross-check Tally sales against GSTR-1/3B filings and Account Aggregator bank cash credits.
- Real-world Tally messiness: real factory exports include unlinked `On Account` lump-sum receipts (requiring FIFO aging), Credit/Debit Notes, Contra entries, and Cash Credit / Overdraft accounts.
- Production consent and auth: replace demo toggles and polling with signed Owner/Lender JWTs, time-bound revocable DEPA consent artifacts, Postgres Row-Level Security, and WebSockets/SSE push updates.
- Post-generation numeric verifier: add a deterministic post-check pass validating every number and percentage in the LLM response against Python tool outputs before streaming to users.
- Owner distribution and lender competition: test a Tally Prime localhost port-9000 sync bridge and WhatsApp voice notes with 5 Pune MSME owners, and support side-by-side competing offers from multiple NBFC credit officers.
