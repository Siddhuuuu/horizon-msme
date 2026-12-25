"use client";

import React, { useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Building2,
  FileUp,
  GitCompareArrows,
  RotateCcw,
  Smartphone,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import type { HealthInfo } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Button } from "./ui/button";

export function TopBar({
  connected = true,
  healthInfo = null,
  onReset,
}: {
  connected?: boolean;
  healthInfo?: HealthInfo | null;
  onReset?: () => void;
}) {
  const pathname = usePathname();
  const [resetting, setResetting] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploading, setUploading] = useState(false);
  const fileRef = useRef<HTMLInputElement | null>(null);

  const navItems = [
    { href: "/owner", label: "Owner", icon: Smartphone },
    { href: "/lender", label: "Lender", icon: Building2 },
    { href: "/bridge", label: "Live Bridge", icon: GitCompareArrows },
  ];

  async function handleReset() {
    setResetting(true);
    try {
      await api.resetDemo();
      onReset?.();
      toast.success("Consent & requests reset to 3/6 default");
    } catch {
      toast.error("Could not reset backend state");
    } finally {
      setResetting(false);
    }
  }

  async function handleFileUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    try {
      const res = await api.uploadXml(file);
      onReset?.();
      setUploadOpen(false);
      toast.success(
        `Loaded ${res.company_name} (${res.voucher_count} vouchers)`
      );
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : "Invalid Tally XML file"
      );
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function handleLoadSample() {
    setUploading(true);
    try {
      const res = await api.loadSampleXml();
      onReset?.();
      setUploadOpen(false);
      toast.success(`Reloaded ${res.company_name} (${res.voucher_count} vouchers)`);
    } catch {
      toast.error("Failed to reload sample Tally XML");
    } finally {
      setUploading(false);
    }
  }

  const companyLabel = healthInfo?.company || "Shree Ganesh Polymers";

  return (
    <>
      <header className="sticky top-0 z-40 border-b border-[#E7E5E4] bg-white/95 backdrop-blur-md">
        <div className="mx-auto flex h-13 max-w-[1480px] items-center justify-between gap-3 px-4 sm:px-6">
          <div className="flex items-center gap-2.5 min-w-0">
            <Link href="/bridge" className="flex items-center shrink-0">
              <span className="text-base font-bold tracking-tight text-[#0F172A]">
                Horizon
              </span>
            </Link>
            <span className="hidden md:inline-block text-stone-300">/</span>
            <span className="hidden md:inline-block truncate max-w-[210px] text-xs font-medium text-slate-600">
              {companyLabel}
            </span>
          </div>

          <nav className="flex items-center rounded-xl bg-stone-100 p-0.5 border border-[#E7E5E4]">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active =
                pathname === item.href ||
                (pathname === "/" && item.href === "/bridge");
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={cn(
                    "flex items-center gap-1.5 rounded-lg px-2.5 sm:px-3 py-1 text-xs font-medium transition-all",
                    active
                      ? "bg-white text-[#0F172A] shadow-2xs"
                      : "text-slate-600 hover:text-slate-900"
                  )}
                >
                  <Icon className="h-3.5 w-3.5" />
                  <span>{item.label}</span>
                </Link>
              );
            })}
          </nav>

          <div className="flex items-center gap-2">
            <div className="hidden lg:flex items-center gap-1.5 rounded-full border border-[#E7E5E4] bg-stone-50 px-2.5 py-1 text-[11px] font-medium text-slate-600">
              <span
                className={cn(
                  "h-1.5 w-1.5 rounded-full",
                  connected ? "bg-emerald-500" : "bg-rose-500"
                )}
              />
              {connected
                ? healthInfo?.live_llm_configured
                  ? "Live NIM + Sync"
                  : "Local Sync"
                : "Offline"}
            </div>

            <Button
              variant="outline"
              size="sm"
              onClick={() => setUploadOpen(true)}
              title="Upload any Tally XML export"
            >
              <FileUp className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Upload XML</span>
            </Button>

            <Button
              variant="outline"
              size="sm"
              onClick={handleReset}
              disabled={resetting}
              title="Reset consent toggles & requests to 3/6 state"
            >
              <RotateCcw
                className={cn("h-3.5 w-3.5", resetting && "animate-spin")}
              />
              <span className="hidden sm:inline">Reset</span>
            </Button>
          </div>
        </div>
      </header>

      {/* Upload Tally XML Dialog */}
      {uploadOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/35 backdrop-blur-xs p-4">
          <div className="w-full max-w-md rounded-2xl border border-[#E7E5E4] bg-white p-5 shadow-xl space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-sm font-bold text-slate-900">
                  Load Any Tally XML Export
                </h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  Rebuilds SQLite ledgers, bill allocations, dip detection &amp; scorecard live.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setUploadOpen(false)}
                className="rounded-lg p-1 text-slate-400 hover:text-slate-700 cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <label className="flex flex-col items-center justify-center rounded-xl border-2 border-dashed border-[#E7E5E4] bg-stone-50/60 p-6 text-center hover:border-[#0F766E] transition-colors cursor-pointer">
              <FileUp className="h-6 w-6 text-[#0F766E] mb-2" />
              <span className="text-xs font-semibold text-slate-800">
                {uploading ? "Parsing XML into SQLite..." : "Choose a Tally .xml export file"}
              </span>
              <span className="text-[11px] text-slate-500 mt-1">
                Supports All Masters + Sales/Purchase/Receipt/Payment vouchers
              </span>
              <input
                ref={fileRef}
                type="file"
                accept=".xml,text/xml,application/xml"
                disabled={uploading}
                onChange={handleFileUpload}
                className="hidden"
              />
            </label>

            <div className="flex items-center justify-between pt-2 border-t border-[#E7E5E4]">
              <span className="text-[11px] text-slate-500">
                Active: <strong className="text-slate-800">{companyLabel}</strong>
              </span>
              <Button
                variant="outline"
                size="sm"
                disabled={uploading}
                onClick={handleLoadSample}
              >
                Reload Shree Ganesh Sample
              </Button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
