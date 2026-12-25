"""Pydantic v2 schemas for Horizon API contracts."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class LoanAskUpdate(BaseModel):
    loan_amount_inr: float = Field(ge=100000, le=50000000)


class SimulateLoanRequest(BaseModel):
    loan_amount_inr: float | None = Field(default=None, ge=100000, le=50000000)
    annual_rate_pct: float = Field(default=12.5, ge=8.0, le=20.0)
    tenure_months: int = Field(default=60, ge=12, le=84)


class DecisionEvaluateRequest(BaseModel):
    loan_amount_inr: float | None = Field(default=None, ge=100000, le=50000000)
    annual_rate_pct: float = Field(default=12.5, ge=8.0, le=20.0)
    tenure_months: int = Field(default=60, ge=12, le=84)
    revenue_stress_pct: float = Field(default=0.0, ge=-40.0, le=20.0)
    respect_consent: bool = True


class LenderOfferCreate(BaseModel):
    loan_amount_inr: float | None = Field(default=None, ge=100000, le=50000000)
    annual_rate_pct: float = Field(default=12.5, ge=8.0, le=20.0)
    tenure_months: int = Field(default=60, ge=12, le=84)
    revenue_stress_pct: float = Field(default=0.0, ge=-40.0, le=20.0)
    note: str | None = Field(default=None, max_length=500)
    created_by: str = "Ms. Iyer"


class LenderOfferOut(BaseModel):
    id: int
    amount_inr: float
    annual_rate_pct: float
    tenure_months: int
    proposed_monthly_emi: float
    verdict: str
    verdict_title: str
    score_earned: float
    confidence_pct: int
    conditions: list[str] = Field(default_factory=list)
    note: str
    created_by: str
    created_at: str


class ConsentToggleRequest(BaseModel):
    shared: bool


class AccessRequestCreate(BaseModel):
    scope_id: str
    reason: str = Field(min_length=3, max_length=500)
    requested_by: str = "Ms. Iyer"


class AccessRequestUpdate(BaseModel):
    status: Literal["approved", "declined"]


class AIChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class AIChatRequest(BaseModel):
    role: Literal["owner", "lender"]
    message: str = Field(min_length=1, max_length=2000)
    language: Literal["en", "hi", "mr"] = "en"
    history: list[AIChatMessage] = Field(default_factory=list)


class AIMetricBadge(BaseModel):
    label: str
    value: str
    status: Literal["good", "warn", "risk", "neutral"] = "neutral"


class AICitation(BaseModel):
    voucher_number: str
    date: str
    party: str
    amount: str
    note: str


class AIRecommendedAction(BaseModel):
    type: Literal["request_scope", "open_simulator", "call_customer", "add_to_checklist"]
    target: str
    label: str


class AIChatResponse(BaseModel):
    answer_markdown: str
    key_metrics: list[AIMetricBadge] = Field(default_factory=list)
    citations: list[AICitation] = Field(default_factory=list)
    locked_scopes_triggered: list[str] = Field(default_factory=list)
    recommended_action: AIRecommendedAction | None = None
    tools_used: list[str] = Field(default_factory=list)
    model_used: str = "deterministic-fallback"
    fallback_mode: bool = False


class ConsentScopeOut(BaseModel):
    scope_id: str
    title: str
    owner_title: str
    lender_title: str
    what_it_shows_lender: str
    risk_flag_for_owner: str
    impact_level: Literal["positive", "attention", "sensitive"]
    shared: bool
    default_shared: bool
    updated_at: str


class AccessRequestOut(BaseModel):
    id: int
    scope_id: str
    scope_title: str
    reason: str
    requested_by: str
    status: Literal["pending", "approved", "declined"]
    created_at: str
    resolved_at: str | None = None


class VoiceTranscribeResponse(BaseModel):
    transcript: str = ""
    detected_language: Literal["mr", "hi", "en"] = "en"
    provider_used: str = "browser"
    latency_ms: int = 0
    fallback_to_browser_stt: bool = False
    fallback_from: str | None = None


class VoiceAskOwnerResponse(BaseModel):
    transcript: str
    detected_language: Literal["mr", "hi", "en"]
    stt_provider: str
    latency_ms: int
    fallback_to_browser_stt: bool = False
    ai_response: AIChatResponse | None = None
    raw_metadata: dict[str, Any] = Field(default_factory=dict)
