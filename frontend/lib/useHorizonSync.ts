"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import type {
  AuditLogEvent,
  HealthInfo,
  LenderWorkbenchData,
  OwnerDashboardData,
} from "./types";

export function useHorizonSync(opts?: {
  loadOwner?: boolean;
  loadLender?: boolean;
  pollMs?: number;
}) {
  const loadOwner = opts?.loadOwner ?? true;
  const loadLender = opts?.loadLender ?? true;
  const pollMs = opts?.pollMs ?? 1500;

  const [ownerData, setOwnerData] = useState<OwnerDashboardData | null>(null);
  const [lenderData, setLenderData] = useState<LenderWorkbenchData | null>(null);
  const [auditEvents, setAuditEvents] = useState<AuditLogEvent[]>([]);
  const [healthInfo, setHealthInfo] = useState<HealthInfo | null>(null);
  const [connected, setConnected] = useState<boolean>(true);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const mounted = useRef(true);

  const refresh = useCallback(async () => {
    try {
      const promises: Promise<unknown>[] = [
        api.health().then((h) => {
          if (mounted.current) setHealthInfo(h);
        }),
      ];
      if (loadOwner) {
        promises.push(
          api.getOwnerDashboard().then((d) => {
            if (mounted.current) setOwnerData(d);
          })
        );
      }
      if (loadLender) {
        promises.push(
          api.getLenderWorkbench().then((d) => {
            if (mounted.current) setLenderData(d);
          }),
          api.getAuditLog().then((res) => {
            if (mounted.current) setAuditEvents(res.events || []);
          })
        );
      }
      await Promise.all(promises);
      if (mounted.current) {
        setConnected(true);
        setError(null);
        setLoading(false);
      }
    } catch (e) {
      if (mounted.current) {
        setConnected(false);
        setError(e instanceof Error ? e.message : "Backend offline");
        setLoading(false);
      }
    }
  }, [loadOwner, loadLender]);

  useEffect(() => {
    mounted.current = true;
    refresh();
    const timer = setInterval(refresh, pollMs);
    return () => {
      mounted.current = false;
      clearInterval(timer);
    };
  }, [refresh, pollMs]);

  return {
    ownerData,
    lenderData,
    auditEvents,
    healthInfo,
    connected,
    loading,
    error,
    refresh,
  };
}
