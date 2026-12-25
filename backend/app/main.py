"""FastAPI application entrypoint for Horizon."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from app import ai_copilot, audit_log, config, decision_engine, finance_engine, parser, voice_service
from app.consent import ConsentStore
from app.db import (
    DB_LOCK,
    bump_data_version,
    cache_get,
    cache_set,
    clear_read_cache,
    get_connection,
)
from app.models import (
    AccessRequestCreate,
    AccessRequestOut,
    AccessRequestUpdate,
    AIChatRequest,
    AIChatResponse,
    ConsentScopeOut,
    ConsentToggleRequest,
    DecisionEvaluateRequest,
    LenderOfferCreate,
    LoanAskUpdate,
    SimulateLoanRequest,
    VoiceAskOwnerResponse,
    VoiceTranscribeResponse,
)


def _get_store():
    conn = get_connection()
    return conn, ConsentStore(conn)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    clear_read_cache()
    conn = get_connection()
    try:
        parser.ingest_tally_xml(conn, source_label="sample")
        ConsentStore(conn).ensure_seeded()
    finally:
        conn.close()
    yield


app = FastAPI(
    title="Horizon MSME Credit & Consent Bridge API",
    version="1.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_credentials=False if "*" in config.ALLOWED_ORIGINS else True,
    allow_methods=["*"],
    allow_headers=["*"],
    max_age=3600,
)


@app.get("/")
def root() -> dict[str, str]:
    return {"status": "ok", "service": "Horizon Credit API"}


def _build_health_payload() -> dict[str, Any]:
    cached = cache_get("health")
    if cached is not None:
        return cached
    conn, consent = _get_store()
    try:
        meta = finance_engine._get_meta(conn)
        live_llm = bool(config.NVIDIA_API_KEY or config.GROQ_API_KEY)
        live_stt = bool(config.GROQ_API_KEY or config.SARVAM_API_KEY or config.NVIDIA_API_KEY)
        payload = {
            "status": "ok",
            "company": meta.get("company_name"),
            "source_xml_type": meta.get("source_xml_type", "sample"),
            "vouchers": int(meta.get("voucher_count", "0")),
            "as_of_date": meta.get("as_of_date"),
            "shared_scopes": sum(1 for s in consent.list_scopes() if s["shared"]),
            "live_llm_configured": live_llm,
            "live_stt_configured": live_stt,
            "ai_providers": {
                "nim_configured": bool(config.NVIDIA_API_KEY),
                "nim_model": config.NIM_MODEL,
                "groq_configured": bool(config.GROQ_API_KEY),
                "groq_model": config.GROQ_LLM_MODEL,
                "sarvam_configured": bool(config.SARVAM_API_KEY),
            },
        }
        cache_set("health", payload)
        return payload
    finally:
        conn.close()


@app.get("/health")
@app.get("/api/health")
def health() -> dict[str, Any]:
    return _build_health_payload()


# ---------------- DYNAMIC TALLY XML UPLOAD & SAMPLE SWITCH ----------------

@app.post("/api/xml/upload")
async def upload_tally_xml(file: UploadFile = File(...)) -> dict[str, Any]:
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded XML file is empty.")
    config.UPLOADED_XML_PATH.parent.mkdir(parents=True, exist_ok=True)
    config.UPLOADED_XML_PATH.write_bytes(raw_bytes)

    conn, consent = _get_store()
    try:
        info = parser.ingest_tally_xml(
            conn, xml_path=config.UPLOADED_XML_PATH, force=True, source_label="uploaded"
        )
        consent.reset_demo()
        audit_log.record_event(
            method="POST",
            endpoint="/api/xml/upload",
            actor="User",
            event_type="XML_UPLOAD",
            status="200 OK",
            detail=f"Parsed {info['company_name']} ({info['vouchers']} vouchers); consent reset to 3/6",
        )
        biz = finance_engine.get_business_summary(conn)
        return {
            "status": "uploaded",
            "filename": file.filename or "uploaded_tally.xml",
            "company_name": info["company_name"],
            "date_range": info["date_range"],
            "voucher_count": info["vouchers"],
            "requested_loan_amount_inr": info["requested_loan_amount_inr"],
            "currency_stats": {
                "annual_taxable_sales": biz["annual_taxable_sales"],
                "closing_total_liquidity": biz["closing_total_liquidity"],
                "existing_loan_balance": biz["existing_loan_balance"],
            },
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@app.post("/api/xml/load-sample")
def load_sample_xml() -> dict[str, Any]:
    conn, consent = _get_store()
    try:
        info = parser.ingest_tally_xml(
            conn, xml_path=config.XML_PATH, force=True, source_label="sample"
        )
        consent.reset_demo()
        audit_log.record_event(
            method="POST",
            endpoint="/api/xml/load-sample",
            actor="User",
            event_type="XML_RESET",
            status="200 OK",
            detail=f"Loaded sample {info['company_name']} ({info['vouchers']} vouchers)",
        )
        biz = finance_engine.get_business_summary(conn)
        return {
            "status": "sample_loaded",
            "company_name": info["company_name"],
            "date_range": info["date_range"],
            "voucher_count": info["vouchers"],
            "requested_loan_amount_inr": info["requested_loan_amount_inr"],
            "currency_stats": {
                "annual_taxable_sales": biz["annual_taxable_sales"],
                "closing_total_liquidity": biz["closing_total_liquidity"],
                "existing_loan_balance": biz["existing_loan_balance"],
            },
        }
    finally:
        conn.close()


@app.patch("/api/company/loan-ask")
def update_loan_ask(body: LoanAskUpdate) -> dict[str, Any]:
    conn, _ = _get_store()
    try:
        with DB_LOCK:
            conn.execute(
                "INSERT OR REPLACE INTO ingestion_meta(key, value) VALUES ('requested_loan_amount_inr', ?)",
                (str(int(round(body.loan_amount_inr))),),
            )
            conn.commit()
            bump_data_version()
        return {"requested_loan_amount_inr": finance_engine.get_requested_loan_amount(conn)}
    finally:
        conn.close()


# ---------------- OWNER ENDPOINTS ----------------

@app.get("/api/owner/dashboard")
def owner_dashboard() -> dict[str, Any]:
    cached = cache_get("owner_dashboard")
    if cached is not None:
        return cached
    conn, consent = _get_store()
    try:
        summary = finance_engine.get_owner_summary(conn)
        levers = decision_engine.get_owner_readiness_levers(conn, consent)
        scopes = consent.list_scopes()
        requests = consent.list_requests()
        offer = consent.get_latest_offer()
        payload = {
            "summary": summary,
            "readiness_levers": levers,
            "scopes": scopes,
            "pending_requests": [r for r in requests if r["status"] == "pending"],
            "offer": offer,
        }
        cache_set("owner_dashboard", payload)
        return payload
    finally:
        conn.close()


@app.get("/api/owner/offer")
def owner_offer() -> dict[str, Any]:
    conn, consent = _get_store()
    try:
        return {"offer": consent.get_latest_offer()}
    finally:
        conn.close()


@app.post("/api/owner/simulate-loan")
def owner_simulate_loan(req: SimulateLoanRequest) -> dict[str, Any]:
    conn, _ = _get_store()
    try:
        return finance_engine.simulate_loan(
            conn,
            amount_inr=req.loan_amount_inr,
            annual_rate_pct=req.annual_rate_pct,
            tenure_months=req.tenure_months,
        )
    finally:
        conn.close()


@app.get("/api/owner/readiness-levers")
def owner_readiness_levers() -> dict[str, Any]:
    conn, consent = _get_store()
    try:
        return decision_engine.get_owner_readiness_levers(conn, consent)
    finally:
        conn.close()


# ---------------- CONSENT VAULT ENDPOINTS ----------------

@app.get("/api/consent/scopes", response_model=list[ConsentScopeOut])
def list_consent_scopes() -> list[dict[str, Any]]:
    conn, consent = _get_store()
    try:
        return consent.list_scopes()
    finally:
        conn.close()


@app.patch("/api/consent/scopes/{scope_id}", response_model=ConsentScopeOut)
def update_consent_scope(scope_id: str, body: ConsentToggleRequest) -> dict[str, Any]:
    conn, consent = _get_store()
    try:
        updated = consent.set_scope(scope_id, body.shared)
        audit_log.record_event(
            method="PATCH",
            endpoint=f"/api/consent/scopes/{scope_id}",
            actor="Owner",
            event_type="CONSENT_TOGGLE",
            scope_id=scope_id,
            status="200 OK",
            detail=f"Owner {'SHARED' if body.shared else 'LOCKED'} scope '{scope_id}'",
        )
        return updated
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        conn.close()


@app.get("/api/consent/requests", response_model=list[AccessRequestOut])
def list_access_requests() -> list[dict[str, Any]]:
    conn, consent = _get_store()
    try:
        return consent.list_requests()
    finally:
        conn.close()


@app.post("/api/consent/requests", response_model=AccessRequestOut)
def create_access_request(body: AccessRequestCreate) -> dict[str, Any]:
    conn, consent = _get_store()
    try:
        created = consent.create_request(body.scope_id, body.reason, body.requested_by)
        audit_log.record_event(
            method="POST",
            endpoint="/api/consent/requests",
            actor=body.requested_by,
            event_type="ACCESS_REQUEST",
            scope_id=body.scope_id,
            status="200 OK",
            detail=f"Requested access to '{body.scope_id}': {body.reason[:60]}",
        )
        return created
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        conn.close()


@app.patch("/api/consent/requests/{request_id}", response_model=AccessRequestOut)
def resolve_access_request(request_id: int, body: AccessRequestUpdate) -> dict[str, Any]:
    conn, consent = _get_store()
    try:
        resolved = consent.resolve_request(request_id, body.status)
        audit_log.record_event(
            method="PATCH",
            endpoint=f"/api/consent/requests/{request_id}",
            actor="Owner",
            event_type="REQUEST_RESOLVED",
            scope_id=resolved["scope_id"],
            status="200 OK",
            detail=f"Owner {body.status.upper()} access request for '{resolved['scope_id']}'",
        )
        return resolved
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        conn.close()


@app.post("/api/demo/reset")
def reset_demo() -> dict[str, Any]:
    conn, consent = _get_store()
    try:
        scopes = consent.reset_demo()
        audit_log.record_event(
            method="POST",
            endpoint="/api/demo/reset",
            actor="Demo",
            event_type="DEMO_RESET",
            status="200 OK",
            detail="Reset consent vault to 3/6 default & cleared sent offers",
        )
        return {"status": "reset", "scopes": scopes}
    finally:
        conn.close()


# ---------------- LENDER ENDPOINTS (HARD CONSENT GATED) ----------------

@app.get("/api/lender/workbench")
def lender_workbench() -> dict[str, Any]:
    cached = cache_get("lender_workbench")
    if cached is not None:
        return cached
    conn, consent = _get_store()
    try:
        from app.consent import get_lender_workbench

        workbench = get_lender_workbench(conn, consent)
        workbench["decision"] = decision_engine.evaluate_decision(
            conn, consent, respect_consent=True
        )
        cache_set("lender_workbench", workbench)
        return workbench
    finally:
        conn.close()


@app.post("/api/lender/decision-evaluate")
def lender_decision_evaluate(body: DecisionEvaluateRequest) -> dict[str, Any]:
    conn, consent = _get_store()
    try:
        return decision_engine.evaluate_decision(
            conn,
            consent,
            loan_amount_inr=body.loan_amount_inr,
            annual_rate_pct=body.annual_rate_pct,
            tenure_months=body.tenure_months,
            revenue_stress_pct=body.revenue_stress_pct,
            respect_consent=body.respect_consent,
        )
    finally:
        conn.close()


@app.post("/api/lender/offer")
def send_lender_offer(body: LenderOfferCreate) -> dict[str, Any]:
    conn, consent = _get_store()
    try:
        decision = decision_engine.evaluate_decision(
            conn,
            consent,
            loan_amount_inr=body.loan_amount_inr,
            annual_rate_pct=body.annual_rate_pct,
            tenure_months=body.tenure_months,
            revenue_stress_pct=body.revenue_stress_pct,
            respect_consent=True,
        )
        if decision["confidence_pct"] < 70:
            raise HTTPException(
                status_code=400,
                detail="Need >= 70% data visibility (unlock at least 4/6 scopes) before sending an offer.",
            )
        if decision["verdict"] == "DECLINE":
            raise HTTPException(
                status_code=400,
                detail="Cannot issue sanction offer while verdict is DECLINE under current stress/terms.",
            )
        effective_amt = body.loan_amount_inr if body.loan_amount_inr is not None else finance_engine.get_requested_loan_amount(conn)
        offer = consent.save_lender_offer(
            amount_inr=effective_amt,
            annual_rate_pct=body.annual_rate_pct,
            tenure_months=body.tenure_months,
            decision=decision,
            custom_note=body.note,
            created_by=body.created_by,
        )
        audit_log.record_event(
            method="POST",
            endpoint="/api/lender/offer",
            actor=body.created_by,
            event_type="OFFER_SENT",
            status="200 OK",
            detail=f"Sent ₹{effective_amt/1e5:.1f}L @ {body.annual_rate_pct:.1f}% ({body.tenure_months}m) {decision['verdict']}",
        )
        return offer
    finally:
        conn.close()


# ---------------- PROVENANCE & LIVE AUDIT TRACE ENDPOINTS ----------------

@app.get("/api/vouchers/{voucher_number:path}")
def get_voucher_provenance(voucher_number: str) -> dict[str, Any]:
    conn, _ = _get_store()
    try:
        details = finance_engine.get_voucher_details(conn, voucher_number)
        if not details:
            raise HTTPException(status_code=404, detail=f"Voucher '{voucher_number}' not found.")
        return details
    finally:
        conn.close()


@app.get("/api/audit-log")
def get_live_audit_log() -> dict[str, Any]:
    return {"events": audit_log.get_events(limit=25)}


# ---------------- AI COPILOT & VOICE STT ENDPOINTS ----------------

@app.post("/api/ai/chat", response_model=AIChatResponse)
async def ai_chat(body: AIChatRequest) -> AIChatResponse:
    conn, consent = _get_store()
    try:
        resp = await ai_copilot.chat_with_copilot(body, conn, consent)
        audit_log.record_event(
            method="POST",
            endpoint="/api/ai/chat",
            actor="Owner" if body.role == "owner" else "Lender",
            event_type="AI_CHAT",
            status="GATED" if resp.locked_scopes_triggered else "200 OK",
            detail=f"model={resp.model_used} tools={len(resp.tools_used)} locked={resp.locked_scopes_triggered}",
        )
        return resp
    finally:
        conn.close()


@app.post("/api/voice/transcribe", response_model=VoiceTranscribeResponse)
async def voice_transcribe(
    file: UploadFile = File(...),
    language_hint: str = Form(default="auto"),
    provider: str = Form(default="auto"),
) -> dict[str, Any]:
    audio_bytes = await file.read()
    return await voice_service.transcribe_audio(
        audio_bytes=audio_bytes,
        filename=file.filename or "recording.webm",
        content_type=file.content_type or "audio/webm",
        language_hint=language_hint,
        provider=provider,
    )


@app.post("/api/voice/ask-owner", response_model=VoiceAskOwnerResponse)
async def voice_ask_owner(
    file: UploadFile = File(...),
    language_hint: str = Form(default="auto"),
    provider: str = Form(default="auto"),
) -> dict[str, Any]:
    audio_bytes = await file.read()
    stt = await voice_service.transcribe_audio(
        audio_bytes=audio_bytes,
        filename=file.filename or "recording.webm",
        content_type=file.content_type or "audio/webm",
        language_hint=language_hint,
        provider=provider,
    )
    if stt["fallback_to_browser_stt"] or not stt["transcript"]:
        return {
            "transcript": stt["transcript"],
            "detected_language": stt["detected_language"],
            "stt_provider": stt["provider_used"],
            "latency_ms": stt["latency_ms"],
            "fallback_to_browser_stt": stt["fallback_to_browser_stt"],
            "ai_response": None,
            "raw_metadata": stt,
        }

    conn, consent = _get_store()
    try:
        lang = stt["detected_language"]
        ai_resp = await ai_copilot.chat_with_copilot(
            AIChatRequest(role="owner", message=stt["transcript"], language=lang),
            conn,
            consent,
        )
        return {
            "transcript": stt["transcript"],
            "detected_language": lang,
            "stt_provider": stt["provider_used"],
            "latency_ms": stt["latency_ms"],
            "fallback_to_browser_stt": False,
            "ai_response": ai_resp,
            "raw_metadata": stt,
        }
    finally:
        conn.close()
