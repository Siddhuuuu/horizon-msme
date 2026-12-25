# Horizon

Horizon connects an Indian MSME borrower's Tally accounting records to a lender through two separate interfaces backed by one deterministic calculation engine and an owner-controlled consent gate. We built it around Shree Ganesh Polymers' ₹45.0L machinery loan request, and judges can also upload any Tally XML export to test the pipeline live. Every financial total is calculated in Python with `Decimal` arithmetic rather than by a language model.

## Live Surfaces and Demo Flow

- `/bridge`: split-screen demo placing the owner's phone view on the left and the lender workbench on the right, synced through the backend API
- `/owner`: mobile-first interface for Mr. Kulkarni with English, Hindi, and Marathi copy, voice capture, ₹ lakh figures, overdue call priorities, an EMI simulator, and a sharing vault that explains what each permission reveals
- `/lender`: desktop underwriting workbench for Ms. Iyer with three progressive-disclosure tabs, stress-test sliders, clickable voucher inspection, a slide-over AI analyst drawer, and a collapsible backend trace
- Dynamic Tally XML support: uploading any Tally XML file (`POST /api/xml/upload`) reparses ledgers, vouchers, and bill allocations into SQLite and resets sharing toggles to 3 of 6, while `POST /api/xml/load-sample` restores the Shree Ganesh Polymers dataset

## System Architecture

```mermaid
flowchart TD
    XML["Tally XML Export (Sample or Uploaded)"] --> Parser["parser.py (Python Decimal XML Parser)"]
    Parser --> DB["SQLite Ledger & Bill Graph (horizon.db)"]
    DB --> Fin["finance_engine.py (Aging, DSCR, Free Cash, Vouchers)"]
    DB --> Dec["decision_engine.py (4-Layer Credit Scorecard & Covenants)"]
    Fin --> Gate["consent.py (ConsentStore Policy Gate)"]
    Dec --> Gate
    Gate --> Rest["FastAPI REST API (main.py)"]
    Gate --> AI["ai_copilot.py (NVIDIA NIM + Groq Fallback Tools)"]
    Voice["voice_service.py (Groq Whisper + Browser Fallback)"] --> AI
    Rest --> UI["Next.js App Router (/owner, /lender, /bridge)"]
    AI --> UI
```

## Run Locally

### 1. Backend

```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend

```powershell
cd frontend
npm install
copy .env.example .env.local
npm run dev
```

Open `http://localhost:3000/bridge` in your browser. Both `NVIDIA_API_KEY` (for live tool calling) and `GROQ_API_KEY` (for LLM fallback and Marathi/Hindi/English `.webm`/`.mp4` speech transcription) are optional: if keys are omitted, the backend automatically uses deterministic tool-backed synthesis and Chrome Web Speech fallback so the full application still runs locally.

### Cloud Deployment Notes

- Render backend: set Root Directory to `backend`, build command `pip install -r requirements.txt`, and start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1` (`--workers 1` keeps one shared SQLite database and in-memory audit ring buffer across devices). Free Render instances sleep after 15 minutes of inactivity and take ~40 seconds to cold-start on `/health`.
- Vercel frontend: set Root Directory to `frontend` and configure `NEXT_PUBLIC_API_URL` before deploying.

## Verification Commands

- Tally XML ground-truth audit (`backend/data/audit_summary.json`):
  ```powershell
  python backend/scripts/audit_tally.py
  ```
- Backend unit and integration tests (18 tests covering double-entry balance, LTV math, consent boundaries, voice STT routing, offer flow, voucher provenance, and XML upload):
  ```powershell
  cd backend
  .venv\Scripts\python.exe -m pytest -v tests
  ```
- Adversarial AI grounding and prompt-injection evaluation (runs against isolated temp SQLite):
  ```powershell
  python backend/scripts/eval_ai.py
  ```
- Frontend type check and production build:
  ```powershell
  cd frontend
  npx tsc --noEmit
  npm run build
  ```

## Project Layout

```text
Loan App/
├── README.md
├── THINKING.md
├── shree_ganesh_polymers_tally.xml
├── backend/
│   ├── .env.example
│   ├── pytest.ini
│   ├── requirements.txt
│   ├── app/
│   │   ├── ai_copilot.py
│   │   ├── audit_log.py
│   │   ├── config.py
│   │   ├── consent.py
│   │   ├── db.py
│   │   ├── decision_engine.py
│   │   ├── finance_engine.py
│   │   ├── main.py
│   │   ├── models.py
│   │   ├── parser.py
│   │   └── voice_service.py
│   ├── data/
│   │   ├── audit_summary.json
│   │   ├── eval_report.json
│   │   └── shree_ganesh_polymers_tally.xml
│   ├── scripts/
│   │   ├── audit_tally.py
│   │   └── eval_ai.py
│   └── tests/
│       ├── test_ai_guardrails.py
│       ├── test_decision_engine.py
│       ├── test_finance_and_consent.py
│       ├── test_marketplace_and_provenance.py
│       ├── test_voice_service.py
│       └── test_xml_upload.py
└── frontend/
    ├── .env.example
    ├── package.json
    ├── tsconfig.json
    ├── app/
    │   ├── page.tsx
    │   ├── layout.tsx
    │   ├── globals.css
    │   ├── bridge/page.tsx
    │   ├── lender/page.tsx
    │   └── owner/page.tsx
    ├── components/
    │   ├── TopBar.tsx
    │   ├── VoucherInspectorDialog.tsx
    │   ├── lender/
    │   │   ├── DecisionModelCard.tsx
    │   │   └── LenderWorkbench.tsx
    │   ├── owner/
    │   │   ├── OwnerApp.tsx
    │   │   └── VoiceMicButton.tsx
    │   └── ui/
    └── lib/
        ├── api.ts
        ├── i18n.ts
        ├── types.ts
        ├── useHorizonSync.ts
        └── utils.ts
```
