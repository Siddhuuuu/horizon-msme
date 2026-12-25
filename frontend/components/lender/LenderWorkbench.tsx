"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertCircle,
  CheckSquare,
  ChevronDown,
  ChevronUp,
  FileText,
  Lock,
  Plus,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  Unlock,
  X,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
  XAxis,
  YAxis,
} from "recharts";
import { toast } from "sonner";
import { api, formatLakhs, formatMonthShort } from "@/lib/api";
import type {
  AIChatResponse,
  AuditLogEvent,
  HealthInfo,
  LenderWorkbenchData,
  LockedSection,
  ScopeId,
} from "@/lib/types";
import { cn } from "@/lib/utils";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../ui/card";
import { MarkdownMessage } from "../MarkdownMessage";
import { VoucherChip, VoucherInspectorDialog } from "../VoucherInspectorDialog";
import { DecisionModelCard } from "./DecisionModelCard";

type LenderTab = "signals" | "decision" | "qa";

const LENDER_PROMPTS = [
  "Is revenue stable?",
  "How much does it already owe, and can it carry the loan?",
  "How dependent is it on its top 3 customers? Are any paying late?",
  "What should I ask the owner for before I make an offer?",
];

interface LenderChatEntry {
  id: string;
  role: "user" | "assistant";
  content: string;
  sharedAtSend?: number;
  ai?: AIChatResponse;
}

function LockedScopeCard({
  section,
  onRequest,
}: {
  section: LockedSection;
  onRequest: (scopeId: ScopeId, reason: string) => void;
}) {
  const [reason, setReason] = useState(
    `Need ${section.title.toLowerCase()} to complete underwriting`
  );
  const [openForm, setOpenForm] = useState(false);

  return (
    <Card className="border-dashed border-slate-300 bg-stone-50/70">
      <CardContent className="p-5 flex flex-col justify-between min-h-[220px]">
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <Badge variant="outline" className="bg-white">
              <Lock className="h-3 w-3 text-slate-500" />
              LOCKED
            </Badge>
            <span className="font-mono text-[10px] text-slate-400">
              {section.scope_id}
            </span>
          </div>
          <h3 className="text-sm font-bold text-slate-900">{section.title}</h3>
          <p className="text-xs text-slate-600">{section.blocked_question}</p>
        </div>

        <div className="pt-4">
          {section.pending_request ? (
            <div className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] text-amber-900">
              Access requested — waiting for owner approval.
            </div>
          ) : openForm ? (
            <div className="space-y-2">
              <input
                type="text"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                className="w-full rounded-xl border border-[#E7E5E4] bg-white px-2.5 py-1.5 text-xs outline-none focus:border-blue-600"
              />
              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  onClick={() => {
                    onRequest(section.scope_id, reason);
                    setOpenForm(false);
                  }}
                >
                  Send Request
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setOpenForm(false)}
                >
                  Cancel
                </Button>
              </div>
            </div>
          ) : (
            <Button
              size="sm"
              className="w-full"
              onClick={() => setOpenForm(true)}
            >
              <Unlock className="h-3.5 w-3.5" />
              Request Access
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

export function LenderWorkbench({
  data,
  auditEvents = [],
  healthInfo = null,
  onMutated,
}: {
  data: LenderWorkbenchData | null;
  auditEvents?: AuditLogEvent[];
  healthInfo?: HealthInfo | null;
  onMutated: () => void;
}) {
  const [activeTab, setActiveTab] = useState<LenderTab>("signals");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [traceOpen, setTraceOpen] = useState(false);
  const [selectedVoucher, setSelectedVoucher] = useState<string | null>(null);
  const [expandedAnalysis, setExpandedAnalysis] = useState<Record<string, boolean>>({});
  const [checkedQuestions, setCheckedQuestions] = useState<Record<string, boolean>>({});
  const [savedQuestions, setSavedQuestions] = useState<string[]>([]);
  const [newlyUnlocked, setNewlyUnlocked] = useState<Record<string, boolean>>({});
  const prevSharedRef = useRef<Record<string, boolean>>({});

  // Docked AI Side Panel state
  const [aiInput, setAiInput] = useState("");
  const [aiLoading, setAiLoading] = useState(false);
  const [aiMessages, setAiMessages] = useState<LenderChatEntry[]>([]);
  const [promptsOpen, setPromptsOpen] = useState(false);
  const [openSources, setOpenSources] = useState<Record<string, boolean>>({});
  const [lastChatSharedCount, setLastChatSharedCount] = useState<number | null>(null);

  useEffect(() => {
    if (!data) return;
    const prev = prevSharedRef.current;
    const nextMap: Record<string, boolean> = {};
    const unlockedNow: Record<string, boolean> = {};
    for (const sc of data.visibility.scopes) {
      nextMap[sc.scope_id] = sc.shared;
      if (prev[sc.scope_id] === false && sc.shared === true) {
        unlockedNow[sc.scope_id] = true;
      }
    }
    prevSharedRef.current = nextMap;
    if (Object.keys(unlockedNow).length > 0) {
      setNewlyUnlocked((p) => ({ ...p, ...unlockedNow }));
      const t = setTimeout(() => setNewlyUnlocked({}), 3000);
      return () => clearTimeout(t);
    }
  }, [data]);

  if (!data) {
    return (
      <div className="flex h-[620px] items-center justify-center rounded-2xl border border-[#E7E5E4] bg-white p-6 text-sm text-slate-500">
        Loading Lender Credit Workbench...
      </div>
    );
  }

  const { applicant, visibility, pending_requests, sections, decision } = data;
  const pendingScopeSet = new Set<ScopeId>(
    pending_requests.map((r) => r.scope_id)
  );

  const bizSec = sections.business_summary;
  const revSec = sections.revenue_trend;
  const debtSec = sections.debt_and_cash;
  const concSec = sections.customer_concentration;
  const arSec = sections.receivables_aging;
  const expSec = sections.expenses_margins;

  async function requestScope(scopeId: ScopeId, reason: string) {
    try {
      await api.createAccessRequest(scopeId, reason);
      onMutated();
      toast.success(`Access request sent for '${scopeId}'`);
    } catch {
      toast.error("Failed to send access request");
    }
  }

  function addQuestion(q: string) {
    if (!savedQuestions.includes(q)) {
      setSavedQuestions((prev) => [...prev, q]);
      toast.success("Added to Pre-Sanction Q&A");
    }
  }

  async function askLenderAI(prompt: string) {
    const trimmed = prompt.trim();
    if (!trimmed) return;
    const currentShared = visibility.shared_count;
    setAiMessages((prev) => [
      ...prev,
      {
        id: `lu-${Date.now()}`,
        role: "user",
        content: trimmed,
        sharedAtSend: currentShared,
      },
    ]);
    setLastChatSharedCount(currentShared);
    setAiInput("");
    setAiLoading(true);
    try {
      const resp = await api.aiChat({ role: "lender", message: trimmed });
      setAiMessages((prev) => [
        ...prev,
        {
          id: `la-${Date.now()}`,
          role: "assistant",
          content: resp.answer_markdown,
          sharedAtSend: currentShared,
          ai: resp,
        },
      ]);
    } catch {
      toast.error("Credit Analyst AI unavailable");
    } finally {
      setAiLoading(false);
    }
  }

  const allChecklist = Array.from(
    new Set([...decision.pre_sanction_questions, ...savedQuestions])
  );

  const verdictPill = (() => {
    switch (decision.verdict) {
      case "APPROVE":
        return { variant: "good" as const, text: "Approve" };
      case "APPROVE_WITH_CONDITIONS":
        return { variant: "warn" as const, text: "Conditional" };
      case "DECLINE":
        return { variant: "risk" as const, text: "Decline" };
      default:
        return { variant: "outline" as const, text: "Provisional" };
    }
  })();

  const providerBadge = healthInfo?.ai_providers.nim_configured
    ? "NVIDIA NIM"
    : healthInfo?.ai_providers.groq_configured
    ? "Groq"
    : "Local Fallback";

  const staleChat =
    lastChatSharedCount !== null &&
    lastChatSharedCount !== visibility.shared_count &&
    aiMessages.length > 0;

  return (
    <div className="flex w-full items-start gap-4">
      <div className="flex-1 min-w-0 transition-all duration-200 space-y-4">
        {/* Slim 1-Row Sticky Underwriting Header */}
        <div className="rounded-2xl border border-[#E7E5E4] bg-white px-4 py-3 shadow-2xs flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 flex-wrap min-w-0">
            <h2 className="text-sm font-bold tracking-tight text-slate-900 truncate">
              {applicant.company_name}
            </h2>
            <Badge variant="teal" className="tabular-nums">
              Ask {formatLakhs(applicant.loan_ask_inr, 1)}
            </Badge>
            <Badge
              variant={visibility.shared_count === 6 ? "good" : "warn"}
              className="tabular-nums"
            >
              {visibility.shared_count} / {visibility.total_scopes} Scopes
            </Badge>
            <Badge variant={verdictPill.variant} className="tabular-nums">
              {decision.score_earned}/{decision.score_visible_max} • {verdictPill.text}
            </Badge>
          </div>

          <div className="flex items-center gap-2">
            <div className="flex items-center rounded-xl bg-stone-100 p-0.5 border border-[#E7E5E4]">
              {(
                [
                  { id: "signals", label: "Signals & Financials" },
                  { id: "decision", label: "Decision & Stress" },
                  { id: "qa", label: `Q&A (${allChecklist.length})` },
                ] as const
              ).map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setActiveTab(t.id)}
                  className={cn(
                    "rounded-lg px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer",
                    activeTab === t.id
                      ? "bg-white text-slate-900 shadow-2xs"
                      : "text-slate-600 hover:text-slate-900"
                  )}
                >
                  {t.label}
                </button>
              ))}
            </div>

            <Button
              size="sm"
              variant={drawerOpen ? "outline" : "primary"}
              onClick={() => setDrawerOpen((prev) => !prev)}
            >
              <Sparkles className="h-3.5 w-3.5" />
              {drawerOpen ? "Hide AI" : "Credit AI"}
            </Button>
          </div>
        </div>

      {/* TAB 1: SIGNALS & FINANCIALS (DEFAULT) */}
      {activeTab === "signals" && (
        <div className="space-y-4">
          {/* 4 Crisp KPI Stat Cards */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            {/* KPI 1: 12M Revenue */}
            <Card>
              <CardContent className="p-4">
                <p className="text-[11px] font-medium text-slate-500">
                  12M Revenue
                </p>
                {bizSec.locked ? (
                  <div className="mt-2 flex items-center justify-between">
                    <Badge variant="outline">
                      <Lock className="h-3 w-3" /> Locked
                    </Badge>
                    <button
                      type="button"
                      onClick={() =>
                        requestScope("business_summary", "Need annual revenue scale")
                      }
                      className="text-[11px] font-semibold text-blue-600 hover:underline cursor-pointer"
                    >
                      Request
                    </button>
                  </div>
                ) : (
                  <>
                    <p className="mt-1 text-xl font-bold tabular-nums text-slate-900">
                      {formatLakhs(bizSec.data.annual_taxable_sales)}
                    </p>
                    <Badge variant="good" className="mt-1.5">
                      {bizSec.data.voucher_count} vouchers
                    </Badge>
                  </>
                )}
              </CardContent>
            </Card>

            {/* KPI 2: Net Free Cash */}
            <Card>
              <CardContent className="p-4">
                <p className="text-[11px] font-medium text-slate-500">
                  Net Free Cash
                </p>
                {debtSec.locked ? (
                  <div className="mt-2 flex items-center justify-between">
                    <Badge variant="outline">
                      <Lock className="h-3 w-3" /> Locked
                    </Badge>
                    <button
                      type="button"
                      onClick={() =>
                        requestScope("debt_and_cash", "Need Net Free Cash & DSCR")
                      }
                      className="text-[11px] font-semibold text-blue-600 hover:underline cursor-pointer"
                    >
                      Request
                    </button>
                  </div>
                ) : (
                  <>
                    <p className="mt-1 text-xl font-bold tabular-nums text-[#0F766E]">
                      {formatLakhs(debtSec.data.liquidity.net_free_cash_inr)}
                    </p>
                    <Badge variant="outline" className="mt-1.5 tabular-nums">
                      Gross {formatLakhs(debtSec.data.liquidity.closing_liquidity)}
                    </Badge>
                  </>
                )}
              </CardContent>
            </Card>

            {/* KPI 3: Post-Tax DSCR */}
            <Card>
              <CardContent className="p-4">
                <p className="text-[11px] font-medium text-slate-500">
                  Post-Tax DSCR
                </p>
                {debtSec.locked ? (
                  <div className="mt-2 flex items-center justify-between">
                    <Badge variant="outline">
                      <Lock className="h-3 w-3" /> Locked
                    </Badge>
                    <button
                      type="button"
                      onClick={() =>
                        requestScope("debt_and_cash", "Need DSCR repayment check")
                      }
                      className="text-[11px] font-semibold text-blue-600 hover:underline cursor-pointer"
                    >
                      Request
                    </button>
                  </div>
                ) : (
                  <>
                    <p className="mt-1 text-xl font-bold tabular-nums text-slate-900">
                      {debtSec.data.liquidity.post_tax_dscr_avg_45l.toFixed(2)}x
                    </p>
                    <Badge variant="good" className="mt-1.5 tabular-nums">
                      {debtSec.data.liquidity.ebitda_dscr_avg_45l.toFixed(2)}x EBITDA
                    </Badge>
                  </>
                )}
              </CardContent>
            </Card>

            {/* KPI 4: Overdue >60d */}
            <Card>
              <CardContent className="p-4">
                <p className="text-[11px] font-medium text-slate-500">
                  Overdue &gt;60d
                </p>
                {arSec.locked ? (
                  <div className="mt-2 flex items-center justify-between">
                    <Badge variant="outline">
                      <Lock className="h-3 w-3" /> Locked
                    </Badge>
                    <button
                      type="button"
                      disabled={pendingScopeSet.has("receivables_aging")}
                      onClick={() =>
                        requestScope(
                          "receivables_aging",
                          "Need >60d overdue receivables check"
                        )
                      }
                      className="text-[11px] font-semibold text-blue-600 hover:underline disabled:text-amber-700 cursor-pointer"
                    >
                      {pendingScopeSet.has("receivables_aging")
                        ? "Requested"
                        : "Request"}
                    </button>
                  </div>
                ) : (
                  <>
                    <p className="mt-1 text-xl font-bold tabular-nums text-rose-600">
                      {formatLakhs(arSec.data.overdue_gt_60_inr)}
                    </p>
                    <Badge variant="risk" className="mt-1.5 tabular-nums">
                      {arSec.data.overdue_over_60_pct}% of open AR
                    </Badge>
                  </>
                )}
              </CardContent>
            </Card>
          </div>

          {/* 2x2 Visual Bento Grid */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* 1. Revenue Trend */}
            <AnimatePresence mode="wait">
              {revSec.locked ? (
                <LockedScopeCard key="rev-l" section={revSec} onRequest={requestScope} />
              ) : (
                <motion.div
                  key="rev-u"
                  initial={{ opacity: 0.5 }}
                  animate={{ opacity: 1 }}
                >
                  <Card
                    className={cn(
                      newlyUnlocked["revenue_trend"] && "ring-2 ring-emerald-400"
                    )}
                  >
                    <CardHeader className="pb-2 flex-row items-center justify-between">
                      <CardTitle>Revenue Trajectory</CardTitle>
                      <Badge variant="good" className="tabular-nums">
                        CoV {revSec.data.volatility_cov_pct}%
                      </Badge>
                    </CardHeader>
                    <CardContent className="space-y-2.5">
                      <div className="h-44 w-full">
                        <ResponsiveContainer width="100%" height="100%">
                          <AreaChart
                            data={revSec.data.monthly_series.map((m) => ({
                              month: formatMonthShort(m.month),
                              salesL: Number((m.taxable_sales / 100000).toFixed(2)),
                            }))}
                          >
                            <CartesianGrid strokeDasharray="3 3" stroke="#E7E5E4" />
                            <XAxis dataKey="month" tick={{ fontSize: 10 }} interval={2} />
                            <YAxis tick={{ fontSize: 10 }} width={32} />
                            <RechartsTooltip
                              formatter={(v) => [`₹${Number(v ?? 0).toFixed(2)}L`, "Sales"]}
                            />
                            <Area
                              type="monotone"
                              dataKey="salesL"
                              stroke="#2563EB"
                              fill="#DBEAFE"
                              strokeWidth={2}
                            />
                          </AreaChart>
                        </ResponsiveContainer>
                      </div>
                      <p className="text-xs text-slate-600 truncate">
                        {revSec.data.june_july_diagnosis.dip_window_label} dip (
                        {revSec.data.june_july_diagnosis.dip_pct}%) • Post-dip{" "}
                        {formatLakhs(revSec.data.june_july_diagnosis.post_dip_avg_sales)}/mo
                      </p>
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedAnalysis((p) => ({ ...p, rev: !p.rev }))
                        }
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-blue-700 hover:underline cursor-pointer"
                      >
                        Show credit analysis
                        {expandedAnalysis.rev ? (
                          <ChevronUp className="h-3 w-3" />
                        ) : (
                          <ChevronDown className="h-3 w-3" />
                        )}
                      </button>
                      {expandedAnalysis.rev && (
                        <p className="rounded-xl bg-stone-50 border border-[#E7E5E4] p-2.5 text-[11px] text-slate-600">
                          {revSec.data.june_july_diagnosis.driver} Peak:{" "}
                          {revSec.data.peak_month.month} (
                          {formatLakhs(revSec.data.peak_month.sales)}).
                        </p>
                      )}
                    </CardContent>
                  </Card>
                </motion.div>
              )}
            </AnimatePresence>

            {/* 2. Debt & Cash */}
            <AnimatePresence mode="wait">
              {debtSec.locked ? (
                <LockedScopeCard key="debt-l" section={debtSec} onRequest={requestScope} />
              ) : (
                <motion.div
                  key="debt-u"
                  initial={{ opacity: 0.5 }}
                  animate={{ opacity: 1 }}
                >
                  <Card
                    className={cn(
                      newlyUnlocked["debt_and_cash"] && "ring-2 ring-emerald-400"
                    )}
                  >
                    <CardHeader className="pb-2 flex-row items-center justify-between">
                      <CardTitle>Liquidity &amp; Debt Service</CardTitle>
                      <Badge variant="good" className="tabular-nums">
                        {debtSec.data.existing_loan.lender}
                      </Badge>
                    </CardHeader>
                    <CardContent className="space-y-2.5">
                      <div className="h-44 w-full">
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart
                            data={debtSec.data.liquidity.cash_trajectory.map((m) => ({
                              month: formatMonthShort(m.month),
                              cashL: Number((m.ending_liquidity / 100000).toFixed(2)),
                            }))}
                          >
                            <CartesianGrid strokeDasharray="3 3" stroke="#E7E5E4" />
                            <XAxis dataKey="month" tick={{ fontSize: 10 }} interval={2} />
                            <YAxis tick={{ fontSize: 10 }} width={32} />
                            <RechartsTooltip
                              formatter={(v) => [`₹${Number(v ?? 0).toFixed(2)}L`, "Cash"]}
                            />
                            <Bar dataKey="cashL" fill="#0F766E" radius={[4, 4, 0, 0]} />
                          </BarChart>
                        </ResponsiveContainer>
                      </div>
                      <p className="text-xs text-slate-600 truncate tabular-nums">
                        Free {formatLakhs(debtSec.data.liquidity.net_free_cash_inr)} •{" "}
                        {formatLakhs(debtSec.data.liquidity.post_margin_free_cash_inr)} post-
                        {formatLakhs(debtSec.data.liquidity.owner_margin_inr, 0)} margin (
                        {debtSec.data.liquidity.ltv_pct}% LTV)
                      </p>
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedAnalysis((p) => ({ ...p, debt: !p.debt }))
                        }
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-blue-700 hover:underline cursor-pointer"
                      >
                        Show credit analysis
                        {expandedAnalysis.debt ? (
                          <ChevronUp className="h-3 w-3" />
                        ) : (
                          <ChevronDown className="h-3 w-3" />
                        )}
                      </button>
                      {expandedAnalysis.debt && (
                        <p className="rounded-xl bg-stone-50 border border-[#E7E5E4] p-2.5 text-[11px] text-slate-600">
                          {debtSec.data.liquidity.cash_vs_loan_note}
                        </p>
                      )}
                    </CardContent>
                  </Card>
                </motion.div>
              )}
            </AnimatePresence>

            {/* 3. Customer Concentration */}
            <AnimatePresence mode="wait">
              {concSec.locked ? (
                <LockedScopeCard key="conc-l" section={concSec} onRequest={requestScope} />
              ) : (
                <motion.div
                  key="conc-u"
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                >
                  <Card
                    className={cn(
                      newlyUnlocked["customer_concentration"] &&
                        "ring-2 ring-emerald-400"
                    )}
                  >
                    <CardHeader className="pb-2 flex-row items-center justify-between">
                      <CardTitle>Customer Concentration</CardTitle>
                      <Badge variant="warn" className="tabular-nums">
                        Top 3 = {concSec.data.top3_share_pct}%
                      </Badge>
                    </CardHeader>
                    <CardContent className="space-y-2.5">
                      {concSec.data.customers.slice(0, 5).map((c, idx) => (
                        <div key={c.customer} className="space-y-1">
                          <div className="flex justify-between text-[11px]">
                            <span className="font-medium text-slate-800 truncate pr-2">
                              {idx + 1}. {c.customer}
                            </span>
                            <span className="font-mono font-semibold tabular-nums text-slate-900">
                              {c.revenue_share_pct.toFixed(1)}%
                            </span>
                          </div>
                          <div className="h-1.5 w-full rounded-full bg-stone-100 overflow-hidden">
                            <div
                              className={cn(
                                "h-full rounded-full",
                                idx === 0 ? "bg-amber-500" : "bg-slate-700"
                              )}
                              style={{ width: `${Math.min(100, c.revenue_share_pct * 3)}%` }}
                            />
                          </div>
                        </div>
                      ))}
                      <p className="text-[11px] text-slate-500 pt-1 tabular-nums">
                        Top 5 = {concSec.data.top5_share_pct}% • HHI {concSec.data.hhi_index} ({concSec.data.risk_tier})
                      </p>
                    </CardContent>
                  </Card>
                </motion.div>
              )}
            </AnimatePresence>

            {/* 4. Receivables Aging */}
            <AnimatePresence mode="wait">
              {arSec.locked ? (
                <LockedScopeCard key="ar-l" section={arSec} onRequest={requestScope} />
              ) : (
                <motion.div
                  key="ar-u"
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                >
                  <Card
                    className={cn(
                      newlyUnlocked["receivables_aging"] &&
                        "ring-2 ring-emerald-400"
                    )}
                  >
                    <CardHeader className="pb-2 flex-row items-center justify-between">
                      <CardTitle>Receivables Aging</CardTitle>
                      <Badge variant="risk" className="tabular-nums">
                        {formatLakhs(arSec.data.overdue_gt_60_inr)} &gt;60d
                      </Badge>
                    </CardHeader>
                    <CardContent className="space-y-2.5">
                      <div className="h-24 w-full">
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart
                            data={Object.entries(arSec.data.buckets).map(
                              ([bucket, val]) => ({
                                bucket,
                                amtL: Number((val / 100000).toFixed(2)),
                              })
                            )}
                          >
                            <XAxis dataKey="bucket" tick={{ fontSize: 10 }} />
                            <YAxis tick={{ fontSize: 10 }} width={28} />
                            <RechartsTooltip
                              formatter={(v) => [`₹${Number(v ?? 0).toFixed(2)}L`, "Open AR"]}
                            />
                            <Bar dataKey="amtL" radius={[4, 4, 0, 0]}>
                              {["0-30", "31-60", "61-90", "90+"].map((b, i) => (
                                <Cell
                                  key={b}
                                  fill={
                                    i === 0 ? "#10B981" : i === 1 ? "#F59E0B" : "#E11D48"
                                  }
                                />
                              ))}
                            </Bar>
                          </BarChart>
                        </ResponsiveContainer>
                      </div>
                      <div className="space-y-1">
                        {arSec.data.customers
                          .filter((c) => c.open_receivables > 0)
                          .slice(0, 4)
                          .map((c) => (
                            <div
                              key={c.customer}
                              className="flex items-center justify-between text-[11px] rounded-lg bg-stone-50 px-2.5 py-1 border border-[#E7E5E4] tabular-nums"
                            >
                              <span className="font-medium text-slate-800 truncate pr-2">
                                {c.customer}
                              </span>
                              <span className="flex items-center gap-2 shrink-0">
                                <span className="font-bold">
                                  {formatLakhs(c.open_receivables)}
                                </span>
                                <span
                                  className={cn(
                                    "font-mono text-[10px]",
                                    c.max_open_age_days > 60
                                      ? "text-rose-600 font-bold"
                                      : "text-slate-500"
                                  )}
                                >
                                  {c.max_open_age_days}d
                                </span>
                              </span>
                            </div>
                          ))}
                      </div>
                    </CardContent>
                  </Card>
                </motion.div>
              )}
            </AnimatePresence>
          </div>

          {/* 5. Margins & Inventory Strip */}
          {expSec.locked ? (
            <LockedScopeCard section={expSec} onRequest={requestScope} />
          ) : (
            <Card
              className={cn(
                newlyUnlocked["expenses_margins"] && "ring-2 ring-emerald-400"
              )}
            >
              <CardContent className="p-4 flex flex-wrap items-center justify-between gap-4 text-xs tabular-nums">
                <div>
                  <span className="text-slate-500">EBITDA (Purch / Inv-Adj)</span>
                  <p className="font-bold text-slate-900">
                    {formatLakhs(expSec.data.cost_structure.ebitda_purchases_basis)} /{" "}
                    {formatLakhs(expSec.data.cost_structure.ebitda_inventory_adjusted)} (
                    {expSec.data.cost_structure.ebitda_margin_pct}%)
                  </p>
                </div>
                <div>
                  <span className="text-slate-500">Raw Material %</span>
                  <p className="font-bold text-slate-900">
                    {expSec.data.cost_structure.rm_pct_of_sales}%
                  </p>
                </div>
                <div>
                  <span className="text-slate-500">Closing Stock</span>
                  <p className="font-bold text-slate-900">
                    {formatLakhs(expSec.data.inventory.closing_value)}
                  </p>
                </div>
                <div>
                  <span className="text-slate-500">Open Payables</span>
                  <p className="font-bold text-slate-900">
                    {formatLakhs(expSec.data.payables.total_open_payables)}
                  </p>
                </div>
                <Button variant="outline" size="sm" onClick={() => setActiveTab("qa")}>
                  {expSec.data.data_hygiene_notes.length} Audit Note(s) →
                </Button>
              </CardContent>
            </Card>
          )}
        </div>
      )}

      {/* TAB 2: DECISION & STRESS TEST */}
      {activeTab === "decision" && (
        <DecisionModelCard
          initialDecision={decision}
          sharedCount={visibility.shared_count}
          defaultLoanAsk={applicant.loan_ask_inr}
          onRequestScope={requestScope}
          pendingScopes={pendingScopeSet}
          onOfferSent={onMutated}
        />
      )}

      {/* TAB 3: PRE-SANCTION Q&A & AUDIT FLAGS */}
      {activeTab === "qa" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <Card>
            <CardHeader>
              <CardTitle>Pre-Sanction Owner Q&amp;A Checklist</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {allChecklist.length === 0 ? (
                <p className="text-xs text-slate-500">
                  Unlock scopes or ask Credit AI to populate pre-sanction questions.
                </p>
              ) : (
                allChecklist.map((q) => {
                  const done = !!checkedQuestions[q];
                  return (
                    <button
                      key={q}
                      type="button"
                      onClick={() =>
                        setCheckedQuestions((p) => ({ ...p, [q]: !p[q] }))
                      }
                      className="w-full text-left flex items-start gap-2.5 rounded-xl border border-[#E7E5E4] bg-stone-50/70 p-3 text-xs hover:bg-stone-100 cursor-pointer"
                    >
                      {done ? (
                        <CheckSquare className="h-4 w-4 text-[#0F766E] shrink-0 mt-0.5" />
                      ) : (
                        <Square className="h-4 w-4 text-slate-400 shrink-0 mt-0.5" />
                      )}
                      <span className={cn(done && "line-through text-slate-400")}>
                        {q}
                      </span>
                    </button>
                  );
                })
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-1.5">
                <AlertCircle className="h-4 w-4 text-amber-600" />
                Ledger &amp; GST Audit Hygiene Flags
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {expSec.locked ? (
                <LockedScopeCard section={expSec} onRequest={requestScope} />
              ) : expSec.data.data_hygiene_notes.length === 0 ? (
                <p className="text-xs text-emerald-700">
                  No opening-balance or GST anomalies flagged in this Tally export.
                </p>
              ) : (
                expSec.data.data_hygiene_notes.map((n, i) => (
                  <div
                    key={i}
                    className="rounded-xl border border-amber-200 bg-amber-50/70 p-3 text-xs"
                  >
                    <p className="font-bold text-amber-950">
                      {n.type} ({n.ledger})
                    </p>
                    <p className="text-amber-900 mt-1">{n.detail}</p>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* Collapsible Live Backend Audit & Consent Trace Footer */}
      <div className="rounded-2xl border border-[#E7E5E4] bg-white overflow-hidden">
        <button
          type="button"
          onClick={() => setTraceOpen((p) => !p)}
          className="w-full px-4 py-2.5 flex items-center justify-between text-xs hover:bg-stone-50 cursor-pointer"
        >
          <span className="flex items-center gap-2 font-semibold text-slate-700">
            <Activity className="h-3.5 w-3.5 text-emerald-600" />
            Live Backend Trace
            <Badge variant="outline" className="font-mono text-[10px] tabular-nums">
              {auditEvents.length} events
            </Badge>
            {auditEvents[0] && (
              <span className="hidden sm:inline font-mono text-[10px] text-slate-500 truncate max-w-[380px]">
                Latest: {auditEvents[0].method} {auditEvents[0].endpoint} →{" "}
                {auditEvents[0].status}
              </span>
            )}
          </span>
          {traceOpen ? (
            <ChevronUp className="h-3.5 w-3.5 text-slate-500" />
          ) : (
            <ChevronDown className="h-3.5 w-3.5 text-slate-500" />
          )}
        </button>
        {traceOpen && (
          <div className="border-t border-[#E7E5E4] bg-slate-950 text-slate-200 px-4 py-2.5 max-h-48 overflow-y-auto space-y-1 font-mono text-[11px]">
            {auditEvents.length === 0 ? (
              <p className="text-slate-400">
                Toggle a consent switch, ask Credit AI, or send an offer to watch live backend enforcement.
              </p>
            ) : (
              auditEvents.map((ev) => (
                <div
                  key={ev.id}
                  className="flex items-center justify-between gap-3 py-0.5 border-b border-slate-800/70 last:border-0"
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <span
                      className={cn(
                        "rounded px-1.5 py-0.5 text-[9px] font-bold shrink-0",
                        ev.status === "ACCESS_DENIED"
                          ? "bg-rose-500/20 text-rose-300 border border-rose-500/40"
                          : ev.status === "ALLOWED" || ev.status === "200 OK"
                          ? "bg-emerald-500/20 text-emerald-300 border border-emerald-500/40"
                          : "bg-amber-500/20 text-amber-300 border border-amber-500/40"
                      )}
                    >
                      {ev.status}
                    </span>
                    <span className="text-slate-400 shrink-0">
                      [{ev.actor}]
                    </span>
                    <span className="truncate text-slate-100">
                      {ev.method} {ev.endpoint}
                    </span>
                    <span className="hidden md:inline truncate text-slate-400">
                      — {ev.detail}
                    </span>
                  </div>
                  <span className="text-[10px] text-slate-500 shrink-0 tabular-nums">
                    {ev.timestamp.slice(11, 19)}Z
                  </span>
                </div>
              ))
            )}
          </div>
        )}
      </div>
      </div>

      {/* DOCKED NON-BLUR CREDIT ANALYST AI SIDE PANEL */}
      {drawerOpen && (
        <aside className="fixed inset-x-0 bottom-0 top-14 z-40 bg-white flex flex-col overflow-hidden lg:sticky lg:top-14 lg:z-auto lg:w-[380px] xl:w-[410px] lg:shrink-0 lg:h-[calc(100vh-4rem)] lg:rounded-2xl lg:border lg:border-stone-200 lg:shadow-sm">
          <div className="px-4 py-3 border-b border-stone-200 flex items-center justify-between gap-2 shrink-0">
            <div>
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-blue-600" />
                <h3 className="text-sm font-bold text-slate-900">
                  Credit Analyst AI
                </h3>
              </div>
              <div className="flex items-center gap-1.5 mt-1">
                <Badge variant="outline" className="text-[10px]">
                  <ShieldCheck className="h-3 w-3 text-emerald-600" />
                  {providerBadge}
                </Badge>
                <Badge variant="teal" className="text-[10px] tabular-nums">
                  {visibility.shared_count}/{visibility.total_scopes} shared
                </Badge>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setDrawerOpen(false)}
              title="Close Credit AI panel"
              className="rounded-lg p-1.5 text-slate-400 hover:bg-stone-100 hover:text-slate-800 cursor-pointer"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="px-3.5 py-2.5 border-b border-stone-200 bg-stone-50/70 shrink-0">
            {aiMessages.length > 0 && (
              <button
                type="button"
                onClick={() => setPromptsOpen((p) => !p)}
                className="w-full flex items-center justify-between text-[11px] font-medium text-slate-600 hover:text-slate-900 cursor-pointer"
              >
                <span>Quick questions ({LENDER_PROMPTS.length})</span>
                {promptsOpen ? (
                  <ChevronUp className="h-3.5 w-3.5" />
                ) : (
                  <ChevronDown className="h-3.5 w-3.5" />
                )}
              </button>
            )}
            {(aiMessages.length === 0 || promptsOpen) && (
              <div className={cn("space-y-1.5", aiMessages.length > 0 && "mt-2")}>
                {LENDER_PROMPTS.map((q) => (
                  <button
                    key={q}
                    type="button"
                    onClick={() => {
                      askLenderAI(q);
                      setPromptsOpen(false);
                    }}
                    className="w-full text-left rounded-xl border border-[#E7E5E4] bg-white px-2.5 py-1.5 text-[11px] text-slate-700 hover:bg-blue-50 hover:border-blue-200 cursor-pointer"
                  >
                    {q}
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="flex-1 overflow-y-auto p-3.5 space-y-2.5">
            {aiMessages.length === 0 && (
              <div className="rounded-xl border border-dashed border-[#E7E5E4] p-5 text-center text-xs text-slate-500">
                Ask an underwriting question or tap a prompt above. Charts and sliders stay interactive on the left.
              </div>
            )}

            {aiMessages.map((m) => (
              <div
                key={m.id}
                className={cn(
                  "rounded-xl p-3 text-xs",
                  m.role === "user"
                    ? "ml-8 bg-slate-900 text-white"
                    : "border border-[#E7E5E4] bg-white text-slate-800 space-y-2"
                )}
              >
                {m.role === "assistant" ? (
                  <MarkdownMessage content={m.content} />
                ) : (
                  <div className="whitespace-pre-wrap leading-relaxed">
                    {m.content}
                  </div>
                )}
                {m.ai && (
                  <>
                    {m.ai.key_metrics.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {m.ai.key_metrics.map((km, idx) => (
                          <Badge
                            key={idx}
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
                    {m.ai.recommended_action && (
                      <div>
                        {m.ai.recommended_action.type === "request_scope" ? (
                          <Button
                            size="sm"
                            className="w-full"
                            onClick={() =>
                              requestScope(
                                m.ai!.recommended_action!.target as ScopeId,
                                `Requested via Credit AI: "${m.ai!.recommended_action!.label}"`
                              )
                            }
                          >
                            <Unlock className="h-3.5 w-3.5" />
                            {m.ai.recommended_action.label}
                          </Button>
                        ) : (
                          <Button
                            variant="outline"
                            size="sm"
                            className="w-full"
                            onClick={() =>
                              addQuestion(m.ai!.recommended_action!.target)
                            }
                          >
                            <Plus className="h-3.5 w-3.5" />
                            {m.ai.recommended_action.label}
                          </Button>
                        )}
                      </div>
                    )}
                    <div className="flex items-center justify-between pt-1 border-t border-stone-100 text-[10px] text-slate-500">
                      {m.ai.citations.length > 0 ? (
                        <button
                          type="button"
                          onClick={() =>
                            setOpenSources((p) => ({ ...p, [m.id]: !p[m.id] }))
                          }
                          className="inline-flex items-center gap-1 font-medium text-blue-700 hover:underline cursor-pointer"
                        >
                          <FileText className="h-3 w-3" />
                          Sources ({m.ai.citations.length})
                        </button>
                      ) : (
                        <span>
                          {m.ai.locked_scopes_triggered.length > 0
                            ? "Consent Gated"
                            : "Grounded"}
                        </span>
                      )}
                      <span className="font-mono">{m.ai.model_used}</span>
                    </div>
                    {openSources[m.id] && m.ai.citations.length > 0 && (
                      <div className="rounded-lg bg-stone-50 border border-[#E7E5E4] p-2 space-y-1.5">
                        {m.ai.citations.map((c, ci) => (
                          <div
                            key={ci}
                            className="flex items-center justify-between gap-2 text-[10px] text-slate-700"
                          >
                            <div className="flex items-center gap-1.5 min-w-0">
                              <VoucherChip
                                voucherNumber={c.voucher_number}
                                onSelect={setSelectedVoucher}
                                tone="blue"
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

            {staleChat && (
              <div className="rounded-xl border border-blue-200 bg-blue-50 px-3 py-2 text-[11px] font-medium text-blue-900 text-center">
                Data updated ({visibility.shared_count}/{visibility.total_scopes} shared) — ask again to refresh
              </div>
            )}

            {aiLoading && (
              <div className="rounded-xl border border-[#E7E5E4] bg-stone-50 p-3 text-xs text-slate-500">
                Running scope-gated queries...
              </div>
            )}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              askLenderAI(aiInput);
            }}
            className="p-3.5 border-t border-stone-200 flex items-center gap-2 shrink-0"
          >
            <input
              type="text"
              value={aiInput}
              onChange={(e) => setAiInput(e.target.value)}
              placeholder="Ask underwriting question..."
              className="flex-1 rounded-xl border border-[#E7E5E4] bg-white px-3 py-2 text-xs outline-none focus:border-blue-600"
            />
            <Button type="submit" size="sm" disabled={aiLoading}>
              <Send className="h-3.5 w-3.5" />
            </Button>
          </form>
        </aside>
      )}

      <VoucherInspectorDialog
        voucherNumber={selectedVoucher}
        onClose={() => setSelectedVoucher(null)}
      />
    </div>
  );
}
