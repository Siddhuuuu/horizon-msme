import type {
  AccessRequest,
  AIChatResponse,
  AuditLogEvent,
  ConsentScope,
  DecisionEvaluateResult,
  HealthInfo,
  LanguageCode,
  LenderOffer,
  LenderWorkbenchData,
  LoanSimulation,
  OwnerDashboardData,
  ScopeId,
  VoucherDetails,
} from "./types";

export const API_BASE = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
).replace(/\/+$/, "");

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method || "GET").toUpperCase();
  const isJsonBody =
    method !== "GET" &&
    method !== "HEAD" &&
    init?.body !== undefined &&
    !(init.body instanceof FormData);

  const headers: Record<string, string> = {};
  if (isJsonBody) {
    headers["Content-Type"] = "application/json";
  }
  if (init?.headers) {
    Object.assign(headers, init.headers);
  }

  const fetchOpts: RequestInit = {
    ...init,
    method,
    cache: "no-store",
  };
  if (Object.keys(headers).length > 0) {
    fetchOpts.headers = headers;
  }

  const res = await fetch(`${API_BASE}${path}`, fetchOpts);
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`API ${res.status}: ${txt}`);
  }
  return res.json() as Promise<T>;
}

export function formatLakhs(amountInr: number, decimals = 2): string {
  const lakhs = amountInr / 100000;
  return `₹${lakhs.toFixed(decimals)}L`;
}

export function formatINR(amountInr: number): string {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(Math.round(amountInr));
}

export function formatMonthShort(ym: string): string {
  const [y, m] = ym.split("-");
  const names = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
  ];
  const idx = parseInt(m, 10) - 1;
  return `${names[idx] ?? m} '${y.slice(2)}`;
}

export const api = {
  health: () => req<HealthInfo>("/health"),

  uploadXml: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return req<{
      status: string;
      company_name: string;
      date_range: string;
      voucher_count: number;
      requested_loan_amount_inr: number;
    }>("/api/xml/upload", {
      method: "POST",
      body: fd,
    });
  },

  loadSampleXml: () =>
    req<{
      status: string;
      company_name: string;
      date_range: string;
      voucher_count: number;
    }>("/api/xml/load-sample", { method: "POST" }),

  updateLoanAsk: (loan_amount_inr: number) =>
    req<{ requested_loan_amount_inr: number }>("/api/company/loan-ask", {
      method: "PATCH",
      body: JSON.stringify({ loan_amount_inr }),
    }),

  getOwnerDashboard: () => req<OwnerDashboardData>("/api/owner/dashboard"),

  simulateLoan: (params: {
    loan_amount_inr: number;
    annual_rate_pct: number;
    tenure_months: number;
  }) =>
    req<LoanSimulation>("/api/owner/simulate-loan", {
      method: "POST",
      body: JSON.stringify(params),
    }),

  getLenderWorkbench: () => req<LenderWorkbenchData>("/api/lender/workbench"),

  evaluateDecision: (params: {
    loan_amount_inr: number;
    annual_rate_pct: number;
    tenure_months: number;
    revenue_stress_pct: number;
    respect_consent: boolean;
  }) =>
    req<DecisionEvaluateResult>("/api/lender/decision-evaluate", {
      method: "POST",
      body: JSON.stringify(params),
    }),

  sendOffer: (params: {
    loan_amount_inr: number;
    annual_rate_pct: number;
    tenure_months: number;
    revenue_stress_pct: number;
    note?: string;
  }) =>
    req<LenderOffer>("/api/lender/offer", {
      method: "POST",
      body: JSON.stringify(params),
    }),

  getOwnerOffer: () => req<{ offer: LenderOffer | null }>("/api/owner/offer"),

  getVoucher: (voucherNumber: string) => {
    const safePath = voucherNumber
      .split("/")
      .map((s) => encodeURIComponent(s))
      .join("/");
    return req<VoucherDetails>(`/api/vouchers/${safePath}`);
  },

  getAuditLog: () => req<{ events: AuditLogEvent[] }>("/api/audit-log"),

  toggleScope: (scopeId: ScopeId, shared: boolean) =>
    req<ConsentScope>(`/api/consent/scopes/${scopeId}`, {
      method: "PATCH",
      body: JSON.stringify({ shared }),
    }),

  createAccessRequest: (scopeId: ScopeId, reason: string) =>
    req<AccessRequest>("/api/consent/requests", {
      method: "POST",
      body: JSON.stringify({ scope_id: scopeId, reason, requested_by: "Ms. Iyer" }),
    }),

  resolveAccessRequest: (requestId: number, status: "approved" | "declined") =>
    req<AccessRequest>(`/api/consent/requests/${requestId}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),

  resetDemo: () =>
    req<{ status: string }>("/api/demo/reset", { method: "POST" }),

  aiChat: (params: {
    role: "owner" | "lender";
    message: string;
    language?: LanguageCode;
    history?: Array<{ role: "user" | "assistant"; content: string }>;
  }) =>
    req<AIChatResponse>("/api/ai/chat", {
      method: "POST",
      body: JSON.stringify({
        role: params.role,
        message: params.message,
        language: params.language ?? "en",
        history: params.history ?? [],
      }),
    }),

  askOwnerVoice: (
    audioBlob: Blob,
    languageHint: LanguageCode | "auto",
    filename = "owner_voice.webm"
  ) => {
    const fd = new FormData();
    fd.append("file", audioBlob, filename);
    fd.append("language_hint", languageHint);
    return req<{
      transcript: string;
      detected_language: LanguageCode;
      stt_provider: string;
      latency_ms: number;
      fallback_to_browser_stt: boolean;
      ai_response: AIChatResponse | null;
    }>("/api/voice/ask-owner", {
      method: "POST",
      body: fd,
    });
  },
};
