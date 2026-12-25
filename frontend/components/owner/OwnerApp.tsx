"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  Bell,
  Calculator,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  FileText,
  Home,
  MessageSquare,
  PhoneCall,
  Send,
  Shield,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
  XAxis,
  YAxis,
} from "recharts";
import { toast } from "sonner";
import { api, formatINR, formatLakhs, formatMonthShort } from "@/lib/api";
import { OWNER_COPY } from "@/lib/i18n";
import type {
  AIChatResponse,
  HealthInfo,
  LanguageCode,
  LoanSimulation,
  OwnerDashboardData,
  ScopeId,
} from "@/lib/types";
import { cn } from "@/lib/utils";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Slider } from "../ui/slider";
import { Switch } from "../ui/switch";
import { MarkdownMessage } from "../MarkdownMessage";
import { VoucherChip, VoucherInspectorDialog } from "../VoucherInspectorDialog";
import { SpeakAnswerIcon, VoiceMicButton } from "./VoiceMicButton";

type OwnerTab = "home" | "loan" | "vault" | "ai";

interface ChatEntry {
  id: string;
  role: "user" | "assistant";
  content: string;
  sttProvider?: string;
  ai?: AIChatResponse;
}

export function OwnerApp({
  data,
  healthInfo = null,
  onMutated,
  framed = false,
}: {
  data: OwnerDashboardData | null;
  healthInfo?: HealthInfo | null;
  onMutated: () => void;
  framed?: boolean;
}) {
  const [tab, setTab] = useState<OwnerTab>("home");
  const [lang, setLang] = useState<LanguageCode>("en");
  const [expandedPreview, setExpandedPreview] = useState<Record<string, boolean>>({});
  const [whatsappCustomer, setWhatsappCustomer] = useState<string | null>(null);
  const [selectedVoucher, setSelectedVoucher] = useState<string | null>(null);

  const [loanAmt, setLoanAmt] = useState<number>(4500000);
  const [ratePct, setRatePct] = useState<number>(12.5);
  const [tenure, setTenure] = useState<number>(60);
  const [sim, setSim] = useState<LoanSimulation | null>(null);

  const [inputMsg, setInputMsg] = useState<string>("");
  const [sendingAi, setSendingAi] = useState<boolean>(false);
  const [messages, setMessages] = useState<ChatEntry[]>([]);
  const [openProof, setOpenProof] = useState<Record<string, boolean>>({});

  const copy = OWNER_COPY[lang];
  const defaultLoanReq = data?.summary.loan_request_inr;
  const defaultSim = data?.summary.default_loan_simulation;
  const defaultSimRef = useRef(defaultSim);
  defaultSimRef.current = defaultSim;

  useEffect(() => {
    if (defaultLoanReq === undefined || !defaultSimRef.current) return;
    setLoanAmt(defaultLoanReq);
    setSim(defaultSimRef.current);
  }, [data?.summary.company_name, defaultLoanReq]);

  useEffect(() => {
    if (defaultLoanReq === undefined || !defaultSimRef.current) return;
    if (loanAmt === defaultLoanReq && ratePct === 12.5 && tenure === 60) {
      setSim(defaultSimRef.current);
      return;
    }
    const t = setTimeout(async () => {
      try {
        const res = await api.simulateLoan({
          loan_amount_inr: loanAmt,
          annual_rate_pct: ratePct,
          tenure_months: tenure,
        });
        setSim(res);
      } catch {
        // ignore transient errors
      }
    }, 220);
    return () => clearTimeout(t);
  }, [loanAmt, ratePct, tenure, defaultLoanReq]);

  if (!data) {
    return (
      <div className="flex h-[640px] items-center justify-center rounded-3xl border border-[#E7E5E4] bg-white p-6 text-sm text-slate-500">
        Loading owner summary...
      </div>
    );
  }

  const { summary, scopes, pending_requests, readiness_levers, offer } = data;
  const sharedCount = scopes.filter((s) => s.shared).length;
  const isSampleCompany = summary.company_name
    .toLowerCase()
    .includes("shree ganesh");

  const greetingText = isSampleCompany
    ? copy.greeting
    : lang === "hi"
    ? "नमस्ते, बिज़नेस ओनर"
    : lang === "mr"
    ? "नमस्कार, व्यवसाय मालक"
    : "Namaste, Owner";

  const providerBadge = healthInfo?.ai_providers.nim_configured
    ? "NVIDIA NIM"
    : healthInfo?.ai_providers.groq_configured
    ? "Groq"
    : "Local";

  async function handleToggleScope(scopeId: ScopeId, nextVal: boolean) {
    try {
      await api.toggleScope(scopeId, nextVal);
      onMutated();
      toast.success(
        nextVal
          ? "Shared with bank — lender screen updated"
          : "Locked — hidden from lender"
      );
    } catch {
      toast.error("Failed to update sharing preference");
    }
  }

  async function handleRequestAction(
    reqId: number,
    status: "approved" | "declined"
  ) {
    try {
      await api.resolveAccessRequest(reqId, status);
      onMutated();
      toast.success(
        status === "approved"
          ? "Approved! Data unlocked for lender"
          : "Declined — data stays private"
      );
    } catch {
      toast.error("Failed to resolve request");
    }
  }

  async function askAI(text: string, overrideLang?: LanguageCode) {
    const trimmed = text.trim();
    if (!trimmed) return;
    const activeLang = overrideLang || lang;
    setMessages((prev) => [
      ...prev,
      { id: `u-${Date.now()}`, role: "user", content: trimmed },
    ]);
    setInputMsg("");
    setSendingAi(true);
    try {
      const resp = await api.aiChat({
        role: "owner",
        message: trimmed,
        language: activeLang,
      });
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          content: resp.answer_markdown,
          ai: resp,
        },
      ]);
    } catch {
      toast.error("AI assistant temporarily unreachable");
    } finally {
      setSendingAi(false);
    }
  }

  const loanAskShort = formatLakhs(summary.loan_request_inr, 0);

  return (
    <div
      className={cn(
        "flex flex-col bg-[#FAFAF9] text-[#0F172A] overflow-hidden",
        framed
          ? "w-full max-w-[400px] h-[770px] rounded-[2.25rem] border-[7px] border-slate-900 shadow-2xl"
          : "w-full max-w-[410px] min-h-[750px] rounded-3xl border border-[#E7E5E4] shadow-md"
      )}
    >
      {/* Mobile Header */}
      <div className="bg-[#0F766E] px-4 pt-4 pb-3.5 text-white shrink-0">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="text-[11px] font-medium text-teal-100/90 truncate">
              {summary.company_name}
            </p>
            <h2 className="text-base font-bold tracking-tight mt-0.5 truncate">
              {greetingText}
            </h2>
          </div>
          <div className="flex items-center rounded-lg bg-teal-900/50 p-0.5 border border-teal-500/30 shrink-0">
            {(
              [
                { id: "en", label: "EN" },
                { id: "hi", label: "हिंदी" },
                { id: "mr", label: "मराठी" },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setLang(opt.id)}
                className={cn(
                  "px-2 py-1 text-[11px] font-semibold rounded-md transition-colors cursor-pointer",
                  lang === opt.id
                    ? "bg-white text-[#0F766E]"
                    : "text-teal-100 hover:text-white"
                )}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        {/* Pending Lender Request Banner */}
        <AnimatePresence>
          {pending_requests.length > 0 && (
            <motion.div
              initial={{ opacity: 0, y: -8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              className="mt-3 rounded-xl bg-amber-50 border border-amber-200 p-2.5 text-slate-900"
            >
              <div className="flex items-start gap-2">
                <Bell className="h-4 w-4 text-amber-600 shrink-0 mt-0.5 animate-pulse" />
                <div className="flex-1 min-w-0">
                  <p className="text-[11px] font-bold text-amber-900 truncate">
                    Bank requested: {pending_requests[0].scope_title}
                  </p>
                  <div className="mt-1.5 flex items-center gap-1.5 flex-wrap">
                    <button
                      type="button"
                      onClick={() => {
                        setTab("vault");
                        setExpandedPreview((p) => ({
                          ...p,
                          [pending_requests[0].scope_id]: true,
                        }));
                      }}
                      className="rounded-lg bg-white border border-amber-300 px-2 py-1 text-[10px] font-semibold text-amber-900 hover:bg-amber-100 cursor-pointer"
                    >
                      See Preview
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        handleRequestAction(pending_requests[0].id, "approved")
                      }
                      className="rounded-lg bg-[#0F766E] px-2.5 py-1 text-[10px] font-semibold text-white hover:bg-teal-800 cursor-pointer"
                    >
                      Approve
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        handleRequestAction(pending_requests[0].id, "declined")
                      }
                      className="rounded-lg px-2 py-1 text-[10px] font-medium text-slate-600 hover:bg-stone-200 cursor-pointer"
                    >
                      Not Now
                    </button>
                  </div>
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      {/* Scrollable Body */}
      <div className="flex-1 overflow-y-auto p-4 space-y-3">
        {tab === "home" && (
          <>
            {/* Live Bank Offer Received Card (Marketplace Loop) */}
            <AnimatePresence>
              {offer && (
                <motion.div
                  initial={{ opacity: 0, y: -8, scale: 0.98 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, y: -8 }}
                  className="rounded-xl border border-emerald-300 bg-gradient-to-br from-emerald-50 to-indigo-50/70 p-3.5 shadow-2xs space-y-2"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-emerald-700">
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        {copy.offerReceived}
                      </span>
                      <p className="text-sm font-bold text-slate-900 tabular-nums mt-0.5">
                        {formatLakhs(offer.amount_inr, 1)} @ {offer.annual_rate_pct}% ({offer.tenure_months}m)
                      </p>
                    </div>
                    <Badge variant="good" className="tabular-nums shrink-0">
                      EMI {formatLakhs(offer.proposed_monthly_emi)}/mo
                    </Badge>
                  </div>
                  {offer.conditions.length > 0 && (
                    <div className="rounded-lg bg-white/85 border border-emerald-200 p-2.5 space-y-1">
                      <p className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                        Next steps before payout
                      </p>
                      {offer.conditions.map((cond, idx) => (
                        <p key={idx} className="text-[11px] text-slate-700 leading-snug">
                          • {cond}
                        </p>
                      ))}
                    </div>
                  )}
                </motion.div>
              )}
            </AnimatePresence>

            {/* 2 Clean Hero Cards */}
            <div className="grid grid-cols-2 gap-3">
              <div className="rounded-xl border border-[#E7E5E4] bg-white p-3.5">
                <p className="text-[11px] font-medium text-slate-500 truncate">
                  {copy.cashInBank}
                </p>
                <p className="mt-1 text-xl font-bold tracking-tight tabular-nums text-[#0F766E]">
                  {formatLakhs(summary.cash_in_bank_and_hand)}
                </p>
                <span className="mt-1.5 inline-flex rounded-full bg-teal-50 border border-teal-200 px-2 py-0.5 text-[10px] font-medium text-[#0F766E] tabular-nums">
                  Free {formatLakhs(summary.net_free_cash_inr, 1)}
                </span>
              </div>

              <div className="rounded-xl border border-[#E7E5E4] bg-white p-3.5">
                <p className="text-[11px] font-medium text-slate-500 truncate">
                  {copy.moneyOwed}
                </p>
                <p className="mt-1 text-xl font-bold tracking-tight tabular-nums text-slate-900">
                  {formatLakhs(summary.money_owed_to_you)}
                </p>
                <span
                  className={cn(
                    "mt-1.5 inline-flex rounded-full border px-2 py-0.5 text-[10px] font-medium tabular-nums",
                    summary.overdue_gt_60_inr > 0
                      ? "bg-rose-50 border-rose-200 text-rose-700"
                      : "bg-emerald-50 border-emerald-200 text-emerald-700"
                  )}
                >
                  {formatLakhs(summary.overdue_gt_60_inr)} &gt;60d
                </span>
              </div>
            </div>

            {/* Who to Call First — Crisp 2-Line Rows */}
            <div className="rounded-xl border border-[#E7E5E4] bg-white p-3.5 space-y-2.5">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-bold text-slate-900 flex items-center gap-1.5">
                  <PhoneCall className="h-3.5 w-3.5 text-rose-600" />
                  {copy.whoToCallFirst}
                </h3>
                <Badge variant="risk">Priority</Badge>
              </div>

              {summary.who_to_call_first.length === 0 ? (
                <p className="text-xs text-slate-500">No open customer bills.</p>
              ) : (
                <div className="space-y-2">
                  {summary.who_to_call_first.slice(0, 3).map((cust) => (
                    <div
                      key={cust.customer}
                      className="rounded-xl border border-[#E7E5E4] bg-stone-50/70 p-2.5"
                    >
                      {/* Row 1: Customer Name + Age Pill */}
                      <div className="flex items-center justify-between gap-2">
                        <p className="text-xs font-semibold text-slate-900 truncate">
                          {cust.customer}
                        </p>
                        <Badge
                          variant={
                            cust.max_open_age_days > 60
                              ? "risk"
                              : cust.max_open_age_days > 30
                              ? "warn"
                              : "good"
                          }
                          className="shrink-0 tabular-nums"
                        >
                          {cust.max_open_age_days}d {cust.max_open_age_days > 60 ? "late" : "open"}
                        </Badge>
                      </div>

                      {/* Row 2: Pending Amount + Oldest Voucher + Remind Button */}
                      <div className="mt-1.5 flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="text-xs font-bold tabular-nums text-slate-800">
                            {formatLakhs(cust.open_receivables)}
                          </span>
                          {cust.oldest_invoice && (
                            <VoucherChip
                              voucherNumber={cust.oldest_invoice.invoice_number}
                              onSelect={setSelectedVoucher}
                              tone="teal"
                            />
                          )}
                        </div>
                        <button
                          type="button"
                          onClick={() =>
                            setWhatsappCustomer(
                              whatsappCustomer === cust.customer
                                ? null
                                : cust.customer
                            )
                          }
                          className="rounded-lg bg-white border border-[#E7E5E4] px-2.5 py-1 text-[11px] font-medium text-[#0F766E] hover:bg-teal-50 cursor-pointer"
                        >
                          Remind
                        </button>
                      </div>

                      {whatsappCustomer === cust.customer &&
                        cust.oldest_invoice && (
                          <p className="mt-2 rounded-lg bg-emerald-50 border border-emerald-200 p-2 text-[11px] text-emerald-950 italic">
                            &ldquo;Namaste {cust.customer.split(" ")[0]} team, gentle
                            reminder for bill {cust.oldest_invoice.invoice_number} (
                            {formatLakhs(cust.oldest_invoice.open_amount)},{" "}
                            {cust.oldest_invoice.age_days}d old) out of{" "}
                            {formatLakhs(cust.open_receivables)} pending.&rdquo;
                          </p>
                        )}
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Sleek 1-Row Dip Explainer Tap Banner */}
            <button
              type="button"
              onClick={() => {
                setTab("ai");
                askAI(copy.quickChips[2]);
              }}
              className="w-full rounded-xl border border-teal-200 bg-teal-50/70 px-3.5 py-3 flex items-center justify-between gap-2 text-left hover:bg-teal-50 transition-colors cursor-pointer"
            >
              <span className="text-xs font-semibold text-[#0F766E] flex items-center gap-1.5 truncate">
                <TrendingUp className="h-3.5 w-3.5 shrink-0" />
                {summary.june_july_explainer.dip_window_label} dip? Tap for bank answer
              </span>
              <ArrowRight className="h-3.5 w-3.5 text-[#0F766E] shrink-0" />
            </button>

            {/* Quick Loan CTA */}
            <div className="rounded-xl border border-[#E7E5E4] bg-white px-3.5 py-3 flex items-center justify-between gap-2">
              <div className="min-w-0">
                <p className="text-xs font-semibold text-slate-900 truncate">
                  {loanAskShort} Loan Check
                </p>
                <p className="text-[11px] text-slate-500 tabular-nums truncate">
                  EMI{" "}
                  {formatLakhs(
                    summary.default_loan_simulation.proposed_monthly_emi
                  )}
                  /mo • {summary.default_loan_simulation.verdict_label}
                </p>
              </div>
              <Button variant="outline" size="sm" onClick={() => setTab("loan")}>
                Simulate
              </Button>
            </div>
          </>
        )}

        {tab === "loan" && sim && (
          <>
            <div className="rounded-xl border border-[#E7E5E4] bg-white p-3.5 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-sm font-bold text-slate-900 truncate">
                  {loanAskShort} Loan Check
                </h3>
                <Badge
                  variant={
                    sim.verdict === "comfortable"
                      ? "good"
                      : sim.verdict === "tight"
                      ? "warn"
                      : "risk"
                  }
                >
                  {sim.verdict_label}
                </Badge>
              </div>

              <div className="space-y-2.5 pt-1">
                <div>
                  <div className="flex justify-between text-xs mb-1">
                    <span className="text-slate-600">{copy.loanAmount}</span>
                    <span className="font-bold tabular-nums">
                      {formatLakhs(loanAmt, 1)}
                    </span>
                  </div>
                  <Slider
                    min={500000}
                    max={6000000}
                    step={250000}
                    value={loanAmt}
                    onChange={setLoanAmt}
                    ariaLabel="Loan amount"
                  />
                </div>
                <div>
                  <div className="flex justify-between text-xs mb-1">
                    <span className="text-slate-600">{copy.interestRate}</span>
                    <span className="font-bold tabular-nums">
                      {ratePct.toFixed(1)}% p.a.
                    </span>
                  </div>
                  <Slider
                    min={10}
                    max={14.5}
                    step={0.5}
                    value={ratePct}
                    onChange={setRatePct}
                    ariaLabel="Interest rate"
                  />
                </div>
                <div>
                  <div className="flex justify-between text-xs mb-1">
                    <span className="text-slate-600">{copy.tenure}</span>
                    <span className="font-bold tabular-nums">
                      {tenure} months
                    </span>
                  </div>
                  <Slider
                    min={36}
                    max={84}
                    step={12}
                    value={tenure}
                    onChange={setTenure}
                    ariaLabel="Tenure months"
                  />
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2">
                <div className="rounded-xl bg-stone-50 border border-[#E7E5E4] p-2">
                  <p className="text-[10px] text-slate-500 truncate">New EMI</p>
                  <p className="text-xs font-bold tabular-nums text-slate-900 mt-0.5">
                    {formatLakhs(sim.proposed_monthly_emi)}
                  </p>
                  <p className="text-[10px] text-slate-500 tabular-nums">
                    {formatINR(sim.proposed_monthly_emi)}
                  </p>
                </div>
                <div className="rounded-xl bg-stone-50 border border-[#E7E5E4] p-2">
                  <p className="text-[10px] text-slate-500 truncate">
                    Existing EMI
                  </p>
                  <p className="text-xs font-bold tabular-nums text-slate-900 mt-0.5">
                    {formatLakhs(sim.existing_monthly_emi)}
                  </p>
                  <p className="text-[10px] text-slate-500 tabular-nums">
                    ~{sim.existing_remaining_months}m left
                  </p>
                </div>
                <div className="rounded-xl bg-emerald-50 border border-emerald-200 p-2">
                  <p className="text-[10px] text-emerald-800 truncate">
                    Spare / Mo
                  </p>
                  <p className="text-xs font-bold tabular-nums text-emerald-700 mt-0.5">
                    {formatLakhs(sim.avg_monthly_cash_buffer_after_debt)}
                  </p>
                  <p className="text-[10px] text-emerald-700 tabular-nums">
                    Min {formatLakhs(sim.worst_month_cash_buffer_after_debt)}
                  </p>
                </div>
              </div>

              <div className="rounded-xl border border-teal-200 bg-teal-50/60 px-3 py-2 text-[11px] text-slate-700 tabular-nums">
                <span className="font-semibold text-[#0F766E]">
                  Est. Machine Cost {formatLakhs(sim.assumed_machine_cost_inr, 1)}
                </span>{" "}
                ({sim.ltv_pct}% LTV) = {formatLakhs(sim.loan_amount_inr, 1)} Loan +{" "}
                <span className="font-semibold">
                  {formatLakhs(sim.owner_margin_inr, 1)} Your Margin
                </span>{" "}
                (leaves{" "}
                <span className="font-semibold text-slate-900">
                  {formatLakhs(sim.post_margin_free_cash_inr)}
                </span>{" "}
                free cash)
              </div>

              <div className="h-32 w-full pt-1">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={sim.monthly_cushion.map((m) => ({
                      month: formatMonthShort(m.month),
                      bufferL: Number((m.post_debt_cushion / 100000).toFixed(2)),
                    }))}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#E7E5E4" />
                    <XAxis dataKey="month" tick={{ fontSize: 9 }} interval={2} />
                    <YAxis tick={{ fontSize: 9 }} width={28} />
                    <RechartsTooltip
                      formatter={(v) => [
                        `₹${Number(v ?? 0).toFixed(2)}L`,
                        "Spare Cash",
                      ]}
                    />
                    <Bar dataKey="bufferL" fill="#0F766E" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="rounded-xl border border-[#E7E5E4] bg-white p-3.5 space-y-2">
              <div className="flex items-center justify-between">
                <p className="text-xs font-bold text-slate-900">
                  Improve Your Loan Score
                </p>
                <span className="text-[11px] font-bold text-[#0F766E] tabular-nums">
                  {readiness_levers.owner_true_score} →{" "}
                  {readiness_levers.potential_score}/100
                </span>
              </div>
              {readiness_levers.levers.map((lv) => (
                <div
                  key={lv.lever_id}
                  className="rounded-xl border border-[#E7E5E4] bg-stone-50/70 p-2.5 flex items-start justify-between gap-2"
                >
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-slate-900">
                      {lv.title}
                    </p>
                    <p className="text-[11px] text-slate-600 mt-0.5">
                      {lv.plain_description}
                    </p>
                  </div>
                  <Badge variant="good" className="shrink-0 tabular-nums">
                    +{lv.score_delta}
                  </Badge>
                </div>
              ))}
            </div>
          </>
        )}

        {tab === "vault" && (
          <div className="space-y-2.5">
            <div className="rounded-xl border border-[#E7E5E4] bg-white p-3.5 flex items-center justify-between">
              <div>
                <h3 className="text-sm font-bold text-slate-900">
                  {copy.vaultTitle}
                </h3>
                <p className="text-[11px] text-slate-500">
                  Control what the bank can view
                </p>
              </div>
              <Badge variant="teal" className="tabular-nums">
                {sharedCount} / {scopes.length} Shared
              </Badge>
            </div>

            {scopes.map((sc) => {
              const isOpen = !!expandedPreview[sc.scope_id];
              const isPending = pending_requests.some(
                (r) => r.scope_id === sc.scope_id
              );
              return (
                <div
                  key={sc.scope_id}
                  className={cn(
                    "rounded-xl border bg-white p-3 transition-colors",
                    isPending
                      ? "border-amber-300 ring-1 ring-amber-200"
                      : "border-[#E7E5E4]"
                  )}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <p className="text-xs font-bold text-slate-900">
                          {sc.owner_title}
                        </p>
                        {isPending && (
                          <Badge variant="warn">Bank Requested</Badge>
                        )}
                      </div>
                      <p className="text-[11px] text-slate-500 mt-0.5">
                        {sc.shared ? "Shared with lender" : "Locked (Private)"}
                      </p>
                    </div>
                    <Switch
                      checked={sc.shared}
                      onCheckedChange={(v) => handleToggleScope(sc.scope_id, v)}
                      ariaLabel={`Share ${sc.title}`}
                    />
                  </div>

                  <button
                    type="button"
                    onClick={() =>
                      setExpandedPreview((prev) => ({
                        ...prev,
                        [sc.scope_id]: !prev[sc.scope_id],
                      }))
                    }
                    className="mt-2 inline-flex items-center gap-1 text-[11px] font-medium text-[#0F766E] hover:underline cursor-pointer"
                  >
                    {copy.whatBankSees}
                    {isOpen ? (
                      <ChevronUp className="h-3 w-3" />
                    ) : (
                      <ChevronDown className="h-3 w-3" />
                    )}
                  </button>

                  {isOpen && (
                    <div className="mt-2 space-y-1.5 rounded-xl bg-stone-50 border border-[#E7E5E4] p-2.5 text-[11px]">
                      <p className="text-slate-700">{sc.what_it_shows_lender}</p>
                      <p
                        className={cn(
                          "font-medium",
                          sc.impact_level === "positive"
                            ? "text-emerald-700"
                            : sc.impact_level === "attention"
                            ? "text-amber-700"
                            : "text-rose-700"
                        )}
                      >
                        {sc.risk_flag_for_owner}
                      </p>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {tab === "ai" && (
          <div className="space-y-3">
            <div className="rounded-xl border border-[#E7E5E4] bg-white p-3 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-xs font-bold text-slate-900 flex items-center gap-1.5 truncate">
                  <Sparkles className="h-3.5 w-3.5 text-[#0F766E] shrink-0" />
                  {copy.aiTitle}
                </h3>
                <div className="flex items-center gap-1 shrink-0">
                  <Badge variant="outline" className="text-[10px]">
                    {providerBadge}
                  </Badge>
                  <Badge variant="teal" className="text-[10px] tabular-nums">
                    {sharedCount}/6
                  </Badge>
                </div>
              </div>

              <VoiceMicButton
                language={lang}
                onTranscript={(txt, detLang) => {
                  const targetLang = detLang || lang;
                  setLang(targetLang);
                  askAI(txt, targetLang);
                }}
                onVoiceResult={(transcript, aiResp, provider, detLang) => {
                  setLang(detLang);
                  setMessages((prev) => [
                    ...prev,
                    { id: `u-${Date.now()}`, role: "user", content: transcript },
                    {
                      id: `a-${Date.now() + 1}`,
                      role: "assistant",
                      content: aiResp.answer_markdown,
                      sttProvider: provider,
                      ai: aiResp,
                    },
                  ]);
                }}
              />

              <div className="flex flex-col gap-1.5">
                {copy.quickChips.map((chip) => (
                  <button
                    key={chip}
                    type="button"
                    onClick={() => askAI(chip)}
                    className="text-left rounded-xl border border-[#E7E5E4] bg-stone-50 px-2.5 py-1.5 text-[11px] text-slate-700 hover:bg-teal-50 hover:border-teal-200 hover:text-[#0F766E] transition-colors cursor-pointer break-words"
                  >
                    {chip}
                  </button>
                ))}
              </div>
            </div>

            {messages.map((m) => (
              <div
                key={m.id}
                className={cn(
                  "rounded-xl p-3 text-xs break-words",
                  m.role === "user"
                    ? "ml-8 bg-[#0F766E] text-white"
                    : "mr-1 border border-[#E7E5E4] bg-white text-slate-800 space-y-2"
                )}
              >
                <div className="leading-relaxed">
                  {m.role === "assistant" ? (
                    <MarkdownMessage content={m.content} />
                  ) : (
                    <div className="whitespace-pre-wrap">{m.content}</div>
                  )}
                </div>

                {m.ai && (
                  <>
                    {m.ai.key_metrics.length > 0 && (
                      <div className="flex flex-wrap gap-1 pt-1">
                        {m.ai.key_metrics.map((km, i) => (
                          <Badge
                            key={i}
                            variant={
                              km.status === "good"
                                ? "good"
                                : km.status === "warn"
                                ? "warn"
                                : km.status === "risk"
                                ? "risk"
                                : "default"
                            }
                            className="tabular-nums"
                          >
                            {km.label}: {km.value}
                          </Badge>
                        ))}
                      </div>
                    )}

                    <div className="flex items-center justify-between gap-2 pt-1 border-t border-stone-100">
                      <div className="flex items-center gap-2">
                        <SpeakAnswerIcon text={m.content} language={lang} />
                        {m.ai.citations.length > 0 && (
                          <button
                            type="button"
                            onClick={() =>
                              setOpenProof((p) => ({ ...p, [m.id]: !p[m.id] }))
                            }
                            className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-600 hover:text-[#0F766E] cursor-pointer"
                          >
                            <FileText className="h-3 w-3" />
                            Proof ({m.ai.citations.length})
                          </button>
                        )}
                      </div>
                      <span className="text-[10px] text-slate-400 font-mono truncate max-w-[120px]">
                        {m.ai.model_used}
                      </span>
                    </div>

                    {openProof[m.id] && m.ai.citations.length > 0 && (
                      <div className="rounded-xl bg-stone-50 border border-[#E7E5E4] p-2 space-y-1.5">
                        {m.ai.citations.map((c, idx) => (
                          <div
                            key={idx}
                            className="flex items-center justify-between gap-2 text-[10px] text-slate-600"
                          >
                            <div className="flex items-center gap-1.5 min-w-0">
                              <VoucherChip
                                voucherNumber={c.voucher_number}
                                onSelect={setSelectedVoucher}
                                tone="teal"
                              />
                              <span className="font-mono text-slate-400 truncate">
                                {c.date}
                              </span>
                            </div>
                            <span className="font-semibold font-mono tabular-nums shrink-0">
                              {c.amount}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </>
                )}
              </div>
            ))}

            {sendingAi && (
              <div className="rounded-xl border border-[#E7E5E4] bg-white p-3 text-xs text-slate-500">
                Checking your Tally books...
              </div>
            )}

            <form
              onSubmit={(e) => {
                e.preventDefault();
                askAI(inputMsg);
              }}
              className="flex items-center gap-2 pt-1"
            >
              <input
                type="text"
                value={inputMsg}
                onChange={(e) => setInputMsg(e.target.value)}
                placeholder={copy.aiPlaceholder}
                className="flex-1 rounded-xl border border-[#E7E5E4] bg-white px-3 py-2 text-xs outline-none focus:border-[#0F766E]"
              />
              <Button type="submit" variant="teal" size="sm" disabled={sendingAi}>
                <Send className="h-3.5 w-3.5" />
              </Button>
            </form>
          </div>
        )}
      </div>

      {/* Bottom Mobile Nav */}
      <nav className="grid grid-cols-4 border-t border-[#E7E5E4] bg-white px-2 py-1.5 shrink-0">
        {(
          [
            { id: "home", label: copy.tabs.home, icon: Home },
            { id: "loan", label: copy.tabs.loan, icon: Calculator },
            {
              id: "vault",
              label: copy.tabs.vault,
              icon: Shield,
              badge: pending_requests.length || undefined,
            },
            { id: "ai", label: copy.tabs.ai, icon: MessageSquare },
          ] as const
        ).map((item) => {
          const Icon = item.icon;
          const active = tab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id)}
              className={cn(
                "relative flex flex-col items-center justify-center gap-0.5 rounded-xl py-1.5 text-[10px] font-semibold transition-colors cursor-pointer",
                active
                  ? "text-[#0F766E] bg-teal-50/70"
                  : "text-slate-500 hover:text-slate-900"
              )}
            >
              <Icon className="h-4 w-4" />
              <span className="truncate max-w-full px-1">{item.label}</span>
              {"badge" in item && item.badge ? (
                <span className="absolute top-1 right-3 flex h-3.5 w-3.5 items-center justify-center rounded-full bg-amber-500 text-[9px] font-bold text-white">
                  {item.badge}
                </span>
              ) : null}
            </button>
          );
        })}
      </nav>

      <VoucherInspectorDialog
        voucherNumber={selectedVoucher}
        onClose={() => setSelectedVoucher(null)}
      />
    </div>
  );
}
