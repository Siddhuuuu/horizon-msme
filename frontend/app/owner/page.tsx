"use client";

import React from "react";
import { TopBar } from "@/components/TopBar";
import { OwnerApp } from "@/components/owner/OwnerApp";
import { useHorizonSync } from "@/lib/useHorizonSync";

export default function OwnerPage() {
  const { ownerData, healthInfo, connected, refresh } = useHorizonSync({
    loadOwner: true,
    loadLender: false,
    pollMs: 3500,
  });

  return (
    <div className="min-h-screen bg-[#FAFAF9] flex flex-col">
      <TopBar connected={connected} healthInfo={healthInfo} onReset={refresh} />
      <main className="flex-1 flex flex-col items-center justify-center px-3 py-5">
        <OwnerApp
          data={ownerData}
          healthInfo={healthInfo}
          onMutated={refresh}
          framed
        />
      </main>
    </div>
  );
}
