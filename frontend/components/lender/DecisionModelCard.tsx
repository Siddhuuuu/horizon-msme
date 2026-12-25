"use client";

import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ClipboardCopy,
  Lock,
  Send,
  ShieldAlert,
  SlidersHorizontal,
} from "lucide-react";
import { motion } from "motion/react";
import { toast } from "sonner";
import { api, formatINR, formatLakhs } from "@/lib/api";
import type { DecisionEvaluateResult, ScopeId } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Card, CardContent } from "../ui/card";
import { Slider } from "../ui/slider";

export function DecisionModelCard({
  initialDecision,
  sharedCount,
  defaultLoanAsk,
  onRequestScope,
  pendingScopes,
  onOfferSent,
}: {
  initialDecision: DecisionEvaluateResult;
  sharedCount: number;
  defaultLoanAsk: number;
  onRequestScope: (scopeId: ScopeId, reason: string) => void;
  pendingScopes: Set<ScopeId>;
  onOfferSent?: () => void;
}) {
  const [loanAmt, setLoanAmt] = useState(defaultLoanAsk);
  const [ratePct, setRatePct] = useState(12.5);
  const [tenure, setTenure] = useState(60);
  const [stressPct, setStressPct] = useState(0);
  const [decision, setDecision] = useState<DecisionEvaluateResult>(initialDecision);
  const [openCov, setOpenCov] = useState<Record<string, boolean>>({});
  const [sendingOffer, setSendingOffer] = useState(false);
  const [offerJustSent, setOfferJustSent] = useState(false);

  useEffect(() => {
    setLoanAmt(defaultLoanAsk);
  }, [defaultLoanAsk]);

  useEffect(() => {
    let active = true;
    const t = setTimeout(async () => {
      try {
        const res = await api.evaluateDecision({
          loan_amount_inr: loanAmt,
          annual_rate_pct: ratePct,
          tenure_months: tenure,
          revenue_stress_pct: stressPct,
          respect_consent: true,
        });
        if (active) setDecision(res);
      } catch {
        // ignore transient errors
      }
    }, 150);
    const canSendOffer =
    decision.confidence_pct >= 70 && decision.verdict !== "DECLINE";

  async function handleSendOffer() {
    if (!canSendOffer || sendingOffer) return;
    setSendingOffer(true);
    try {
      await api.sendOffer({
        loan_amount_inr: loanAmt,
        annual_rate_pct: ratePct,
        tenure_months: tenure,
        revenue_stress_pct: stressPct,
      });
      setOfferJustSent(true);
      onOfferSent?.();
      toast.success("Conditional offer sent to Owner's phone!");
      setTimeout(() => setOfferJustSent(false), 3000);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Unable to send offer");
    } finally {
      setSendingOffer(false);
    }
  }

  return () => {
      active = false;
      clearTimeout(t);
    };
  }, [loanAmt, ratePct, tenure, stressPct, sharedCount]);

  const verdictBadge = (() => {
    switch (decision.verdict) {
      case "APPROVE":
        return { variant: "good" as const, label: "APPROVE" };
      case "APPROVE_WITH_CONDITIONS":
        return { variant: "warn" as const, label: "APPROVE WITH CONDITIONS" };
      case "DECLINE":
        return { variant: "risk" as const, label: "DECLINE" };
      default:
        return { variant: "outline" as const, label: "PROVISIONAL — NEED DATA" };
    }
  })();

  function copyCreditSummary() {
    const lines = [
      `HORIZON CREDIT EVALUATION`,
      `Verdict: ${decision.verdict_title} | Score: ${decision.score_earned}/${decision.score_visible_max} (${decision.confidence_pct}% Visibility)`,
      `Terms: ${formatLakhs(loanAmt)} @ ${ratePct}% / ${tenure}m (EMI ${formatINR(decision.proposed_emi_inr)}) | Stress: ${stressPct}%`,
      ...decision.pillars.map(
        (p) =>
          `- ${p.label}: ${p.data_visible ? `${p.points_earned}/${p.weight} (${p.headline_metric})` : "LOCKED"}`
      ),
      ...decision.covenants.map((c) => `- [${c.code}] ${c.title}: ${c.detail}`),
    ];
    navigator.clipboard?.writeText(lines.join("\n"));
    toast.success("Credit note summary copied");
  }

  const canSendOffer =
    decision.confidence_pct >= 70 && decision.verdict !== "DECLINE";

  async function handleSendOffer() {
    if (!canSendOffer || sendingOffer) return;
    setSendingOffer(true);
    try {
      await api.sendOffer({
        loan_amount_inr: loanAmt,
        annual_rate_pct: ratePct,
        tenure_months: tenure,
        revenue_stress_pct: stressPct,
      });
      setOfferJustSent(true);
      onOfferSent?.();
      toast.success("Conditional offer sent to Owner's phone!");
      setTimeout(() => setOfferJustSent(false), 3000);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Unable to send offer");
    } finally {
      setSendingOffer(false);
    }
  }

  return (
    <div className="space-y-4">
      {/* Top Banner: Score + Confidence + Verdict + Cap Reasons */}
      <Card className="overflow-hidden">
        <div className="bg-slate-900 px-5 py-4 text-white">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-4 flex-wrap">
              <div>
                <p className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
                  Credit Score
                </p>
                <div className="flex items-baseline gap-1.5 mt-0.5">
                  <motion.span
                    key={decision.score_earned}
                    initial={{ opacity: 0.5, y: -3 }}
                    animate={{ opacity: 1, y: 0 }}
                    className="text-2xl font-bold tabular-nums"
                  >
                    {decision.score_earned.toFixed(1)}
                  </motion.span>
                  <span className="text-xs text-slate-400 tabular-nums">
                    / {decision.score_visible_max} visible
                  </span>
                  {decision.normalized_score !== null &&
                    decision.confidence_pct < 100 && (
                      <span className="rounded bg-slate-800 border border-slate-700 px-1.5 py-0.5 text-[10px] font-medium text-amber-300 tabular-nums">
                        {decision.normalized_score}/100 norm
                      </span>
                    )}
                </div>
              </div>

              <div className="h-8 w-px bg-slate-700 hidden sm:block" />

              <div className="min-w-[160px]">
                <div className="flex justify-between text-[10px] text-slate-400">
                  <span>Data Visibility</span>
                  <span className="font-semibold text-white tabular-nums">
                    {decision.confidence_pct}%
                  </span>
                </div>
                <div className="mt-1.5 h-1.5 w-full rounded-full bg-slate-700 overflow-hidden">
                  <motion.div
                    className={cn(
                      "h-full rounded-full",
                      decision.confidence_pct >= 85
                        ? "bg-emerald-400"
                        : decision.confidence_pct >= 70
                        ? "bg-amber-400"
                        : "bg-sky-400"
                    )}
                    animate={{ width: `${decision.confidence_pct}%` }}
                  />
                </div>
              </div>

              <div className="h-8 w-px bg-slate-700 hidden sm:block" />

              <div>
                <p className="text-[10px] text-slate-400 uppercase tracking-wider">
                  Proposed EMI
                </p>
                <p className="text-sm font-bold tabular-nums mt-0.5">
                  {formatINR(decision.proposed_emi_inr)}/mo
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2 flex-wrap">
              <Badge variant={verdictBadge.variant} className="px-3 py-1 text-xs font-semibold">
                {verdictBadge.label}
              </Badge>
              <Button
                size="sm"
                disabled={!canSendOffer || sendingOffer}
                onClick={handleSendOffer}
                title={
                  canSendOffer
                    ? "Send this evaluated offer & plain-language conditions to Owner"
                    : "Unlock >=70% visibility (at least 4/6 scopes) to send offer"
                }
                className={cn(
                  canSendOffer
                    ? "bg-emerald-500 text-slate-950 hover:bg-emerald-400 font-semibold"
                    : "bg-slate-800 text-slate-400 border border-slate-700"
                )}
              >
                {offerJustSent ? (
                  <>
                    <Check className="h-3.5 w-3.5" />
                    Offer Sent
                  </>
                ) : (
                  <>
                    <Send className="h-3.5 w-3.5" />
                    Send Conditional Offer
                  </>
                )}
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={copyCreditSummary}
                className="bg-slate-800 border-slate-700 text-slate-200 hover:bg-slate-700 hover:text-white"
              >
                <ClipboardCopy className="h-3.5 w-3.5" />
                Copy
              </Button>
            </div>
          </div>
        </div>

        {/* Compact 1-line Cap / Override Reason Alert */}
        {decision.verdict_cap_reasons?.length > 0 && (
          <div className="border-t border-amber-200 bg-amber-50 px-5 py-2 flex items-center gap-2 text-[11px] text-amber-900">
            <AlertTriangle className="h-3.5 w-3.5 text-amber-600 shrink-0" />
            <span className="truncate">
              {decision.verdict_cap_reasons[0]}
              {decision.verdict_cap_reasons.length > 1
                ? ` (+${decision.verdict_cap_reasons.length - 1} more condition)`
                : ""}
            </span>
          </div>
        )}

        {/* Single Horizontal Hard Knockouts Strip */}
        {decision.knockouts.length > 0 && (
          <div className="border-t border-[#E7E5E4] bg-stone-50 px-5 py-2.5 flex flex-wrap items-center gap-2">
            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500 mr-1">
              Policy Knockouts:
            </span>
            {decision.knockouts.map((k) => (
              <span
                key={k.rule_id}
                className={cn(
                  "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium tabular-nums",
                  k.triggered
                    ? "bg-rose-50 border-rose-200 text-rose-700"
                    : "bg-emerald-50 border-emerald-200 text-emerald-700"
                )}
              >
                {k.triggered ? (
                  <ShieldAlert className="h-3 w-3" />
                ) : (
                  <CheckCircle2 className="h-3 w-3" />
                )}
                {k.label.split("(")[0].trim()}: {k.triggered ? "FAIL" : "PASS"}
              </span>
            ))}
          </div>
        )}
      </Card>

      {/* 2-Column Split: 5-Pillar Scorecard (Left) + Live Sandbox & Covenants (Right) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <Card className="lg:col-span-7">
          <CardContent className="p-5 space-y-3">
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
              5-Pillar Weighted Scorecard
            </h4>
            <div className="space-y-2.5">
              {decision.pillars.map((p) => {
                const pct =
                  p.data_visible && p.points_earned !== null
                    ? Math.round((p.points_earned / p.weight) * 100)
                    : 0;
                const isPending = pendingScopes.has(p.required_scope);
                const canSendOffer =
    decision.confidence_pct >= 70 && decision.verdict !== "DECLINE";

  async function handleSendOffer() {
    if (!canSendOffer || sendingOffer) return;
    setSendingOffer(true);
    try {
      await api.sendOffer({
        loan_amount_inr: loanAmt,
        annual_rate_pct: ratePct,
        tenure_months: tenure,
        revenue_stress_pct: stressPct,
      });
      setOfferJustSent(true);
      onOfferSent?.();
      toast.success("Conditional offer sent to Owner's phone!");
      setTimeout(() => setOfferJustSent(false), 3000);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Unable to send offer");
    } finally {
      setSendingOffer(false);
    }
  }

  return (
                  <div
                    key={p.pillar_id}
                    className={cn(
                      "rounded-xl border p-3",
                      p.data_visible
                        ? "border-[#E7E5E4] bg-white"
                        : "border-dashed border-slate-300 bg-stone-50/70"
                    )}
                  >
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <div className="flex items-center gap-1.5 min-w-0">
                        {!p.data_visible && (
                          <Lock className="h-3.5 w-3.5 text-slate-400 shrink-0" />
                        )}
                        <span className="font-semibold text-slate-900 truncate">
                          {p.label}
                        </span>
                      </div>
                      {p.data_visible && p.points_earned !== null ? (
                        <span className="font-mono font-bold tabular-nums text-slate-900">
                          {p.points_earned} / {p.weight}
                        </span>
                      ) : (
                        <button
                          type="button"
                          disabled={isPending}
                          onClick={() =>
                            onRequestScope(
                              p.required_scope,
                              `Need ${p.label} (${p.weight}% weight) to score credit model`
                            )
                          }
                          className="rounded-lg bg-slate-900 px-2.5 py-1 text-[10px] font-semibold text-white hover:bg-slate-800 disabled:bg-amber-100 disabled:text-amber-800 cursor-pointer"
                        >
                          {isPending ? "Requested" : "Request"}
                        </button>
                      )}
                    </div>

                    {p.data_visible ? (
                      <>
                        <div className="mt-1.5 h-1.5 w-full rounded-full bg-stone-100 overflow-hidden">
                          <motion.div
                            animate={{ width: `${pct}%` }}
                            className={cn(
                              "h-full rounded-full",
                              p.status === "good"
                                ? "bg-emerald-500"
                                : p.status === "warn"
                                ? "bg-amber-500"
                                : "bg-rose-500"
                            )}
                          />
                        </div>
                        <p className="mt-1 text-[11px] text-slate-600 truncate tabular-nums">
                          {p.headline_metric}
                        </p>
                      </>
                    ) : (
                      <p className="mt-1 text-[11px] text-slate-500 truncate">
                        {p.detail}
                      </p>
                    )}
                  </div>
                );
              })}
            </div>
          </CardContent>
        </Card>

        <div className="lg:col-span-5 space-y-4">
          <Card>
            <CardContent className="p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h4 className="text-xs font-bold uppercase tracking-wider text-slate-600 flex items-center gap-1.5">
                  <SlidersHorizontal className="h-3.5 w-3.5 text-blue-600" />
                  What-If Stress Sandbox
                </h4>
                <button
                  type="button"
                  onClick={() => {
                    setLoanAmt(defaultLoanAsk);
                    setRatePct(12.5);
                    setTenure(60);
                    setStressPct(0);
                  }}
                  className="text-[11px] font-medium text-blue-600 hover:underline cursor-pointer"
                >
                  Reset
                </button>
              </div>

              <div className="space-y-2.5">
                <div>
                  <div className="flex justify-between text-xs mb-1">
                    <span className="text-slate-600">Sanction Amount</span>
                    <span className="font-bold tabular-nums">
                      {formatLakhs(loanAmt, 1)}
                    </span>
                  </div>
                  <Slider
                    min={500000}
                    max={Math.max(5000000, defaultLoanAsk)}
                    step={250000}
                    value={loanAmt}
                    onChange={setLoanAmt}
                    accentClass="accent-blue-600"
                    ariaLabel="Sanction amount"
                  />
                </div>
                <div>
                  <div className="flex justify-between text-xs mb-1">
                    <span className="text-slate-600">Interest Rate</span>
                    <span className="font-bold tabular-nums">
                      {ratePct.toFixed(1)}%
                    </span>
                  </div>
                  <Slider
                    min={10.5}
                    max={15.0}
                    step={0.5}
                    value={ratePct}
                    onChange={setRatePct}
                    accentClass="accent-blue-600"
                    ariaLabel="Interest rate"
                  />
                </div>
                <div>
                  <div className="flex justify-between text-xs mb-1">
                    <span className="text-slate-600">Tenure</span>
                    <span className="font-bold tabular-nums">{tenure} months</span>
                  </div>
                  <Slider
                    min={36}
                    max={72}
                    step={12}
                    value={tenure}
                    onChange={setTenure}
                    accentClass="accent-blue-600"
                    ariaLabel="Tenure"
                  />
                </div>
                <div>
                  <div className="flex justify-between text-xs mb-1">
                    <span className="text-slate-600">Revenue Stress Shock</span>
                    <span
                      className={cn(
                        "font-bold tabular-nums",
                        stressPct < -15 ? "text-rose-600" : "text-slate-900"
                      )}
                    >
                      {stressPct}%
                    </span>
                  </div>
                  <Slider
                    min={-35}
                    max={0}
                    step={5}
                    value={stressPct}
                    onChange={setStressPct}
                    accentClass="accent-rose-600"
                    ariaLabel="Revenue stress shock"
                  />
                </div>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="p-5 space-y-2">
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-600">
                Auto-Generated Covenants ({decision.covenants.length})
              </h4>
              {decision.covenants.length === 0 ? (
                <p className="text-xs text-slate-500">
                  Unlock scopes to generate risk-linked sanction covenants.
                </p>
              ) : (
                <div className="space-y-1.5">
                  {decision.covenants.map((cov) => {
                    const isOpen = !!openCov[cov.code];
                    const canSendOffer =
    decision.confidence_pct >= 70 && decision.verdict !== "DECLINE";

  async function handleSendOffer() {
    if (!canSendOffer || sendingOffer) return;
    setSendingOffer(true);
    try {
      await api.sendOffer({
        loan_amount_inr: loanAmt,
        annual_rate_pct: ratePct,
        tenure_months: tenure,
        revenue_stress_pct: stressPct,
      });
      setOfferJustSent(true);
      onOfferSent?.();
      toast.success("Conditional offer sent to Owner's phone!");
      setTimeout(() => setOfferJustSent(false), 3000);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Unable to send offer");
    } finally {
      setSendingOffer(false);
    }
  }

  return (
                      <button
                        key={cov.code}
                        type="button"
                        onClick={() =>
                          setOpenCov((p) => ({ ...p, [cov.code]: !p[cov.code] }))
                        }
                        className={cn(
                          "w-full text-left rounded-xl border px-3 py-2 text-xs transition-colors cursor-pointer",
                          cov.severity === "critical"
                            ? "border-rose-200 bg-rose-50/70"
                            : cov.severity === "moderate"
                            ? "border-amber-200 bg-amber-50/70"
                            : "border-[#E7E5E4] bg-stone-50"
                        )}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-slate-900">
                            {cov.title}
                          </span>
                          <Badge
                            variant={
                              cov.severity === "critical"
                                ? "risk"
                                : cov.severity === "moderate"
                                ? "warn"
                                : "outline"
                            }
                          >
                            {cov.code}
                          </Badge>
                        </div>
                        {isOpen && (
                          <p className="mt-1 text-[11px] text-slate-600 leading-relaxed">
                            {cov.detail}
                          </p>
                        )}
                      </button>
                    );
                  })}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
