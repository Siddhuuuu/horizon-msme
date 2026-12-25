"use client";

import React, { useEffect, useState } from "react";
import { CheckCircle2, FileText, Layers, Receipt, X } from "lucide-react";
import { api, formatINR, formatLakhs } from "@/lib/api";
import type { VoucherDetails } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Badge } from "./ui/badge";

export function VoucherChip({
  voucherNumber,
  onSelect,
  tone = "neutral",
}: {
  voucherNumber: string;
  onSelect: (vnum: string) => void;
  tone?: "neutral" | "teal" | "blue";
}) {
  return (
    <button
      type="button"
      onClick={(e) => {
        e.stopPropagation();
        onSelect(voucherNumber);
      }}
      title="Click to inspect raw Tally XML voucher"
      className={cn(
        "inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 font-mono text-[10px] font-semibold transition-colors cursor-pointer",
        tone === "teal"
          ? "border-teal-200 bg-teal-50 text-[#0F766E] hover:bg-teal-100"
          : tone === "blue"
          ? "border-blue-200 bg-blue-50 text-blue-700 hover:bg-blue-100"
          : "border-[#E7E5E4] bg-white text-slate-700 hover:border-slate-400 hover:bg-stone-100"
      )}
    >
      <FileText className="h-2.5 w-2.5 shrink-0" />
      {voucherNumber}
    </button>
  );
}

export function VoucherInspectorDialog({
  voucherNumber,
  onClose,
}: {
  voucherNumber: string | null;
  onClose: () => void;
}) {
  const [voucher, setVoucher] = useState<VoucherDetails | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!voucherNumber) {
      setVoucher(null);
      setError(null);
      return;
    }
    let active = true;
    setLoading(true);
    setError(null);
    api
      .getVoucher(voucherNumber)
      .then((res) => {
        if (active) setVoucher(res);
      })
      .catch((err) => {
        if (active)
          setError(err instanceof Error ? err.message : "Voucher not found");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [voucherNumber]);

  if (!voucherNumber) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/40 backdrop-blur-xs p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-lg rounded-2xl border border-[#E7E5E4] bg-white shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="bg-slate-900 px-4 py-3 text-white flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <Receipt className="h-4 w-4 text-teal-400 shrink-0" />
            <div className="min-w-0">
              <p className="font-mono text-xs font-bold truncate">
                {voucherNumber}
              </p>
              <p className="text-[10px] text-slate-400">
                Raw Tally XML Provenance Record
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="p-4 max-h-[75vh] overflow-y-auto space-y-3 text-xs">
          {loading && (
            <p className="py-8 text-center text-slate-500">
              Loading Tally voucher from SQLite...
            </p>
          )}
          {error && (
            <p className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-rose-700">
              {error}
            </p>
          )}
          {voucher && !loading && (
            <>
              <div className="rounded-xl border border-[#E7E5E4] bg-stone-50 p-3 flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <Badge variant="outline">{voucher.voucher_type}</Badge>
                    <span className="font-mono text-[11px] text-slate-500">
                      {voucher.date}
                    </span>
                    {voucher.payment_status && (
                      <Badge
                        variant={
                          voucher.payment_status === "Paid"
                            ? "good"
                            : voucher.payment_status.startsWith("Open")
                            ? "risk"
                            : "warn"
                        }
                      >
                        {voucher.payment_status}
                      </Badge>
                    )}
                    {voucher.balanced && (
                      <span className="inline-flex items-center gap-0.5 text-[10px] text-emerald-700 font-medium">
                        <CheckCircle2 className="h-3 w-3" /> Balanced
                      </span>
                    )}
                  </div>
                  <p className="font-bold text-slate-900 mt-1 truncate">
                    {voucher.party_ledger}
                  </p>
                </div>
                <div className="text-right shrink-0">
                  <p className="text-base font-bold tabular-nums text-slate-900">
                    {formatINR(voucher.total_amount_inr)}
                  </p>
                  <p className="text-[10px] text-slate-500 tabular-nums">
                    {formatLakhs(voucher.total_amount_inr)}
                  </p>
                </div>
              </div>

              {voucher.inventory_entries.length > 0 && (
                <div className="space-y-1.5">
                  <h4 className="text-[10px] font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1">
                    <Layers className="h-3 w-3" />
                    Stock / Line Items ({voucher.inventory_entries.length})
                  </h4>
                  <div className="rounded-xl border border-[#E7E5E4] divide-y divide-[#E7E5E4]">
                    {voucher.inventory_entries.map((it, idx) => (
                      <div
                        key={idx}
                        className="px-3 py-2 flex items-center justify-between gap-2"
                      >
                        <div className="min-w-0">
                          <p className="font-medium text-slate-900 truncate">
                            {it.stock_item}
                          </p>
                          <p className="text-[10px] text-slate-500 tabular-nums">
                            {it.qty} {it.unit} × ₹{it.rate}/{it.rate_unit || it.unit}
                          </p>
                        </div>
                        <span className="font-semibold tabular-nums text-slate-900 shrink-0">
                          {formatINR(it.amount_inr)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="space-y-1.5">
                <h4 className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                  Double-Entry Ledger Postings ({voucher.ledger_entries.length})
                </h4>
                <div className="rounded-xl border border-[#E7E5E4] divide-y divide-[#E7E5E4]">
                  {voucher.ledger_entries.map((le, idx) => (
                    <div
                      key={idx}
                      className="px-3 py-1.5 flex items-center justify-between gap-2 text-[11px]"
                    >
                      <span className="text-slate-800 truncate">
                        {le.ledger_name}
                      </span>
                      <span className="flex items-center gap-2 shrink-0 tabular-nums font-mono">
                        <span
                          className={cn(
                            "rounded px-1 py-0.5 text-[9px] font-bold",
                            le.side === "Dr"
                              ? "bg-teal-50 text-[#0F766E]"
                              : "bg-slate-100 text-slate-700"
                          )}
                        >
                          {le.side}
                        </span>
                        <span className="font-semibold text-slate-900">
                          {formatINR(le.amount_inr)}
                        </span>
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              {voucher.bill_allocations.length > 0 && (
                <div className="space-y-1.5">
                  <h4 className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                    Bill Allocations &amp; Settlement Trail
                  </h4>
                  <div className="rounded-xl border border-[#E7E5E4] bg-stone-50/70 p-2.5 space-y-1 text-[11px]">
                    {voucher.bill_allocations.map((b, idx) => (
                      <div
                        key={idx}
                        className="flex items-center justify-between gap-2 font-mono"
                      >
                        <span>
                          <span className="font-semibold text-slate-700">
                            [{b.bill_type}]
                          </span>{" "}
                          {b.bill_name}
                        </span>
                        <span className="tabular-nums font-semibold">
                          {formatINR(b.amount_inr)}
                        </span>
                      </div>
                    ))}
                    {voucher.open_amount_inr !== null && (
                      <p className="pt-1 border-t border-[#E7E5E4] text-[10px] text-slate-600 tabular-nums">
                        Remaining Open Balance:{" "}
                        <span className="font-bold text-slate-900">
                          {formatINR(voucher.open_amount_inr)}
                        </span>
                        {voucher.settling_vouchers.length > 0 &&
                          ` (settled via ${voucher.settling_vouchers
                            .map((sv) => `${sv.voucher_number} on ${sv.date}`)
                            .join(", ")})`}
                      </p>
                    )}
                  </div>
                </div>
              )}

              {voucher.narration && (
                <p className="rounded-xl bg-stone-50 border border-[#E7E5E4] px-3 py-2 text-[11px] text-slate-600 italic">
                  {voucher.narration}
                </p>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
