"use client";

import React from "react";
import { TopBar } from "@/components/TopBar";
import { LenderWorkbench } from "@/components/lender/LenderWorkbench";
import { OwnerApp } from "@/components/owner/OwnerApp";
import { useHorizonSync } from "@/lib/useHorizonSync";

export default function BridgePage() {
  const { ownerData, lenderData, auditEvents, healthInfo, connected, refresh } =
    useHorizonSync({
      loadOwner: true,
      loadLender: true,
      pollMs: 3500,
    });

  return (
    <div className="min-h-screen bg-[#FAFAF9] flex flex-col">
      <TopBar connected={connected} healthInfo={healthInfo} onReset={refresh} />

      <main className="mx-auto w-full max-w-[1520px] flex-1 px-4 sm:px-6 py-4">
        <div className="grid grid-cols-1 lg:grid-cols-[405px_minmax(0,1fr)] gap-5 items-start">
          <div className="lg:sticky lg:top-16 flex flex-col items-center">
            <div className="mb-2 flex items-center justify-between w-full max-w-[400px] px-1">
              <span className="text-[11px] font-bold uppercase tracking-wider text-[#0F766E]">
                Owner Mobile
              </span>
              <span className="text-[11px] text-slate-500">
                Toggle switches → live unlock
              </span>
            </div>
            <OwnerApp
              data={ownerData}
              healthInfo={healthInfo}
              onMutated={refresh}
              framed
            />
          </div>

          <div className="min-w-0">
            <div className="mb-2 flex items-center justify-between px-1">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-700">
                Lender Credit Workbench
              </span>
              <span className="text-[11px] text-slate-500">
                Consent-gated underwriting • 3-tab view + AI drawer
              </span>
            </div>
            <LenderWorkbench
              data={lenderData}
              auditEvents={auditEvents}
              healthInfo={healthInfo}
              onMutated={refresh}
            />
          </div>
        </div>
      </main>
    </div>
  );
}
