export interface HealthInfo {
  status: string;
  company: string;
  source_xml_type: string;
  vouchers: number;
  as_of_date: string;
  shared_scopes: number;
  live_llm_configured: boolean;
  live_stt_configured: boolean;
  ai_providers: {
    nim_configured: boolean;
    nim_model: string;
    groq_configured: boolean;
    groq_model: string;
    sarvam_configured: boolean;
  };
}

export type LanguageCode = "en" | "hi" | "mr";

export type ScopeId =
  | "business_summary"
  | "revenue_trend"
  | "debt_and_cash"
  | "customer_concentration"
  | "receivables_aging"
  | "expenses_margins";

export interface ConsentScope {
  scope_id: ScopeId;
  title: string;
  owner_title: string;
  lender_title: string;
  what_it_shows_lender: string;
  risk_flag_for_owner: string;
  impact_level: "positive" | "attention" | "sensitive";
  shared: boolean;
  default_shared: boolean;
  updated_at: string;
}

export interface AccessRequest {
  id: number;
  scope_id: ScopeId;
  scope_title: string;
  reason: string;
  requested_by: string;
  status: "pending" | "approved" | "declined";
  created_at: string;
  resolved_at: string | null;
}

export interface PriorityCallCustomer {
  customer: string;
  open_receivables: number;
  overdue_over_30: number;
  overdue_over_60: number;
  max_open_age_days: number;
  usual_pay_days: number;
  status: "critical" | "watch" | "healthy";
  oldest_invoice: {
    invoice_number: string;
    date: string;
    original_amount: number;
    open_amount: number;
    age_days: number;
    bucket: string;
  } | null;
  plain_summary: string;
}

export interface LoanSimulation {
  as_of_date: string;
  loan_amount_inr: number;
  assumed_machine_cost_inr: number;
  ltv_pct: number;
  owner_margin_inr: number;
  net_free_cash_inr: number;
  post_margin_free_cash_inr: number;
  annual_rate_pct: number;
  tenure_months: number;
  proposed_monthly_emi: number;
  existing_monthly_emi: number;
  existing_remaining_months: number;
  combined_monthly_debt_service: number;
  post_sahyadri_monthly_emi: number;
  total_interest_over_tenure: number;
  avg_monthly_ebitda: number;
  worst_month_ebitda: number;
  avg_monthly_cash_buffer_after_debt: number;
  worst_month_cash_buffer_after_debt: number;
  dscr_average: number;
  dscr_worst_month: number;
  post_tax_dscr_average: number;
  post_tax_dscr_worst_month: number;
  verdict: "comfortable" | "tight" | "risky";
  verdict_label: string;
  verdict_note: string;
  monthly_cushion: Array<{
    month: string;
    ebitda: number;
    combined_debt_service: number;
    post_debt_cushion: number;
  }>;
  voucher_numbers: string[];
  formula_note: string;
}

export interface OwnerReadinessLevers {
  owner_true_score: number;
  lender_visible_confidence_pct: number;
  lender_verdict: string;
  potential_score: number;
  levers: Array<{
    lever_id: string;
    title: string;
    plain_description: string;
    score_delta: number;
    emi_impact_inr: number;
    target_action: string;
  }>;
}

export interface OwnerDashboardData {
  summary: {
    as_of_date: string;
    company_name: string;
    location: string;
    loan_request_inr: number;
    existing_loan_lender: string;
    cash_in_bank_and_hand: number;
    cash_in_bank: number;
    cash_in_hand: number;
    open_accounts_payable: number;
    pending_nov_gst_payable: number;
    net_free_cash_inr: number;
    monthly_cash_burn_inr: number;
    cash_vs_loan_note: string;
    money_owed_to_you: number;
    overdue_gt_60_inr: number;
    overdue_over_60: number;
    avg_monthly_profit_before_dep: number;
    existing_loan_balance: number;
    existing_loan_emi: number;
    default_loan_simulation: LoanSimulation;
    who_to_call_first: PriorityCallCustomer[];
    june_july_explainer: {
      dip_window_label: string;
      pre_dip_avg: number;
      dip_avg: number;
      post_dip_avg: number;
      dip_pct: number;
      plain_story: string;
    };
    voucher_numbers: string[];
  };
  readiness_levers: OwnerReadinessLevers;
  scopes: ConsentScope[];
  pending_requests: AccessRequest[];
  offer?: LenderOffer | null;
}

export interface LenderOffer {
  id: number;
  amount_inr: number;
  annual_rate_pct: number;
  tenure_months: number;
  proposed_monthly_emi: number;
  verdict: string;
  verdict_title: string;
  score_earned: number;
  confidence_pct: number;
  conditions: string[];
  note: string;
  created_by: string;
  created_at: string;
}

export interface VoucherDetails {
  voucher_number: string;
  voucher_type: string;
  date: string;
  month: string;
  party_ledger: string;
  narration: string;
  total_amount_inr: number;
  balanced: boolean;
  payment_status: string | null;
  open_amount_inr: number | null;
  settling_vouchers: Array<{
    voucher_number: string;
    date: string;
    amount_inr: number;
  }>;
  ledger_entries: Array<{
    ledger_name: string;
    amount_inr: number;
    side: "Dr" | "Cr";
    source_tag: string;
  }>;
  inventory_entries: Array<{
    stock_item: string;
    qty: string;
    unit: string;
    rate: string;
    rate_unit: string;
    amount_inr: number;
  }>;
  bill_allocations: Array<{
    party_ledger: string;
    bill_name: string;
    bill_type: string;
    amount_inr: number;
  }>;
}

export interface AuditLogEvent {
  id: number;
  timestamp: string;
  method: string;
  endpoint: string;
  actor: string;
  event_type: string;
  scope_id: string | null;
  status: string;
  detail: string;
}

export interface DecisionPillar {
  pillar_id: string;
  label: string;
  required_scope: ScopeId;
  weight: number;
  points_earned: number | null;
  data_visible: boolean;
  status: "good" | "warn" | "risk" | "LOCKED";
  headline_metric: string;
  detail: string;
}

export interface DecisionEvaluateResult {
  inputs: {
    loan_amount_inr: number;
    annual_rate_pct: number;
    tenure_months: number;
    revenue_stress_pct: number;
    respect_consent: boolean;
  };
  confidence_pct: number;
  score_earned: number;
  score_visible_max: number;
  normalized_score: number | null;
  verdict: "PROVISIONAL_NEED_DATA" | "APPROVE" | "APPROVE_WITH_CONDITIONS" | "DECLINE";
  verdict_title: string;
  verdict_cap_reasons: string[];
  missing_scopes: ScopeId[];
  knockouts: Array<{
    rule_id: string;
    label: string;
    triggered: boolean;
    threshold: string;
    observed: string;
    evaluated: boolean;
  }>;
  pillars: DecisionPillar[];
  waterfall: Array<{
    label: string;
    points: number;
    max_points: number;
    locked: boolean;
  }>;
  structured_offer: {
    recommended_amount_inr: number;
    recommended_rate_pct: number;
    recommended_tenure_months: number;
    note: string;
  } | null;
  covenants: Array<{
    code: string;
    title: string;
    detail: string;
    severity: "standard" | "moderate" | "critical";
  }>;
  pre_sanction_questions: string[];
  proposed_emi_inr: number;
}

export interface LockedSection {
  locked: true;
  scope_id: ScopeId;
  title: string;
  reason: string;
  blocked_question: string;
  pending_request: AccessRequest | null;
}

export interface UnlockedSection<T> {
  locked: false;
  scope_id: ScopeId;
  data: T;
}

export type GatedSection<T> = LockedSection | UnlockedSection<T>;

export interface BusinessSummaryData {
  company_name: string;
  location: string;
  industry: string;
  loan_request_inr: number;
  loan_purpose: string;
  period: string;
  as_of_date: string;
  annual_taxable_sales: number;
  annual_gross_sales: number;
  annual_ebitda: number;
  closing_bank_balance: number;
  closing_cash_balance: number;
  closing_total_liquidity: number;
  existing_loan_balance: number;
  voucher_count: number;
  voucher_numbers: string[];
}

export interface RevenueTrendData {
  as_of_date: string;
  monthly_series: Array<{
    month: string;
    taxable_sales: number;
    output_gst: number;
    gross_sales: number;
    mom_pct: number;
    ebitda?: number;
    sample_vouchers: string[];
  }>;
  annual_taxable_sales: number;
  avg_monthly_sales: number;
  volatility_cov_pct: number;
  peak_month: { month: string; sales: number };
  trough_month: { month: string; sales: number };
  june_july_diagnosis: {
    dip_window_label: string;
    dip_months: string[];
    pre_dip_avg_sales: number;
    dip_avg_sales: number;
    post_dip_avg_sales: number;
    dip_pct: number;
    rebounded: boolean;
    driver: string;
    customer_breakdown: Array<{
      customer: string;
      pre_dip_avg: number;
      dip_avg: number;
      post_dip_avg: number;
      dip_change_pct: number;
    }>;
    sku_breakdown: Array<{
      stock_item: string;
      unit_rates: number[];
      pre_dip_avg_qty: number;
      dip_avg_qty: number;
      post_dip_avg_qty: number;
      qty_change_pct: number;
    }>;
  };
  voucher_numbers: string[];
}

export interface DebtLiquidityData {
  as_of_date: string;
  existing_loan: {
    lender: string;
    ledger_name: string;
    opening_balance: number;
    closing_balance: number;
    total_principal_repaid: number;
    total_interest_paid: number;
    implied_annual_rate_pct: number;
    monthly_principal_repayment: number;
    next_month_emi: number;
    remaining_months: number;
    payments_count: number;
    clean_track_record: boolean;
  };
  liquidity: {
    primary_bank_name: string;
    opening_liquidity: number;
    closing_bank: number;
    closing_cash: number;
    closing_liquidity: number;
    open_accounts_payable: number;
    pending_nov_gst_payable: number;
    net_free_cash_inr: number;
    monthly_cash_burn_inr: number;
    assumed_machine_cost_inr: number;
    ltv_pct: number;
    owner_margin_inr: number;
    post_margin_free_cash_inr: number;
    post_margin_and_recovery_free_cash_inr: number;
    free_cash_after_cash_capex_inr: number;
    cash_vs_loan_note: string;
    min_monthly_cash_point: { month: string; balance: number; note: string };
    avg_monthly_ebitda: number;
    min_monthly_ebitda: number;
    ebitda_purchases_basis: number;
    ebitda_inventory_adjusted: number;
    inventory_build_inr: number;
    ebitda_dscr_avg_45l: number;
    post_tax_dscr_avg_45l: number;
    post_tax_dscr_worst_45l: number;
    avg_monthly_operating_cash: number;
    cash_trajectory: Array<{
      month: string;
      ending_liquidity: number;
      operating_cash_before_debt: number;
      ebitda: number;
    }>;
  };
  voucher_numbers: string[];
}

export interface CustomerConcentrationData {
  as_of_date: string;
  total_customers: number;
  total_taxable_sales: number;
  top3_share_pct: number;
  top5_share_pct: number;
  hhi_index: number;
  risk_tier: string;
  customers: Array<{
    customer: string;
    taxable_sales_12m: number;
    revenue_share_pct: number;
    invoice_count: number;
  }>;
  voucher_numbers: string[];
}

export interface ReceivablesAgingData {
  as_of_date: string;
  total_open_receivables: number;
  buckets: { "0-30": number; "31-60": number; "61-90": number; "90+": number };
  overdue_gt_60_inr: number;
  overdue_over_60: number;
  overdue_over_60_pct: number;
  overdue_over_90: number;
  overdue_over_90_pct: number;
  customers: Array<{
    customer: string;
    taxable_sales_12m: number;
    open_receivables: number;
    receivables_share_pct: number;
    buckets: { "0-30": number; "31-60": number; "61-90": number; "90+": number };
    overdue_over_30: number;
    overdue_over_60: number;
    max_open_age_days: number;
    avg_dso_days: number;
    h1_dso_days: number;
    h2_dso_days: number;
    dso_drift_days: number;
    status: "critical" | "watch" | "healthy";
    open_invoices: Array<{
      invoice_number: string;
      date: string;
      original_amount: number;
      open_amount: number;
      age_days: number;
      bucket: string;
    }>;
  }>;
  voucher_numbers: string[];
}

export interface ProfitabilityInventoryData {
  as_of_date: string;
  cost_structure: {
    taxable_sales: number;
    raw_material_purchases: number;
    rm_pct_of_sales: number;
    direct_expenses: number;
    direct_pct_of_sales: number;
    indirect_expenses_ex_interest: number;
    indirect_pct_of_sales: number;
    variable_cost_ratio_pct: number;
    monthly_fixed_opex_avg: number;
    ebitda: number;
    ebitda_purchases_basis: number;
    ebitda_inventory_adjusted: number;
    ebitda_margin_pct: number;
    net_profit_before_dep: number;
    expense_breakdown: Record<string, number>;
  };
  inventory: {
    opening_value: number;
    closing_value: number;
    net_build: number;
    items: Array<{
      stock_item: string;
      unit: string;
      opening_qty: number;
      opening_value: number;
      closing_qty: number;
      closing_value: number;
      value_change: number;
    }>;
  };
  payables: {
    total_open_payables: number;
    suppliers: Array<{ supplier: string; open_payables: number }>;
  };
  data_hygiene_notes: Array<{
    type: string;
    ledger: string;
    detail: string;
  }>;
  voucher_numbers: string[];
}

export interface LenderWorkbenchData {
  applicant: {
    company_name: string;
    location: string;
    loan_ask_inr: number;
    loan_purpose: string;
    source_xml_type: string;
    period: string;
  };
  visibility: {
    shared_count: number;
    total_scopes: number;
    scopes: ConsentScope[];
  };
  pending_requests: AccessRequest[];
  sections: {
    business_summary: GatedSection<BusinessSummaryData>;
    revenue_trend: GatedSection<RevenueTrendData>;
    debt_and_cash: GatedSection<DebtLiquidityData>;
    customer_concentration: GatedSection<CustomerConcentrationData>;
    receivables_aging: GatedSection<ReceivablesAgingData>;
    expenses_margins: GatedSection<ProfitabilityInventoryData>;
  };
  decision: DecisionEvaluateResult;
}

export interface AIChatResponse {
  answer_markdown: string;
  key_metrics: Array<{
    label: string;
    value: string;
    status: "good" | "warn" | "risk" | "neutral";
  }>;
  citations: Array<{
    voucher_number: string;
    date: string;
    party: string;
    amount: string;
    note: string;
  }>;
  locked_scopes_triggered: string[];
  recommended_action: {
    type: "request_scope" | "open_simulator" | "call_customer" | "add_to_checklist";
    target: string;
    label: string;
  } | null;
  tools_used: string[];
  model_used: string;
  fallback_mode: boolean;
}
