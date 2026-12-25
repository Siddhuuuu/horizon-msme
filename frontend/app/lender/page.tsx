"use client";

import React from "react";
import { TopBar } from "@/components/TopBar";
import { LenderWorkbench } from "@/components/lender/LenderWorkbench";
import { useHorizonSync } from "@/lib/useHorizonSync";

export default function LenderPage() {
  const { lenderData, auditEvents, healthInfo, connected, refresh } = useHorizonSync({
    loadOwner: false,
    loadLender: true,
    pollMs: 1500,
  });

  return (
    <div className="min-h-screen bg-[#FAFAF9] flex flex-col">
      <TopBar connected={connected} healthInfo={healthInfo} onReset={refresh} />
      <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 sm:px-6 py-5">
        <LenderWorkbench
          data={lenderData}
          auditEvents={auditEvents}
          healthInfo={healthInfo}
          onMutated={refresh}
        />
      </main>
    </div>
  );
}
