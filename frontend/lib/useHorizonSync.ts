"use client";

import { useCallback, useEffect, useId, useState } from "react";
import { api } from "./api";
import type {
  AuditLogEvent,
  HealthInfo,
  LenderWorkbenchData,
  OwnerDashboardData,
} from "./types";

interface SyncSnapshot {
  ownerData: OwnerDashboardData | null;
  lenderData: LenderWorkbenchData | null;
  auditEvents: AuditLogEvent[];
  healthInfo: HealthInfo | null;
  connected: boolean;
  loading: boolean;
  error: string | null;
}

interface Subscriber {
  loadOwner: boolean;
  loadLender: boolean;
  pollMs: number;
  listener: (snap: SyncSnapshot) => void;
}

let snapshot: SyncSnapshot = {
  ownerData: null,
  lenderData: null,
  auditEvents: [],
  healthInfo: null,
  connected: true,
  loading: true,
  error: null,
};

const subscribers = new Map<string, Subscriber>();
let timerId: ReturnType<typeof setTimeout> | null = null;
let inFlightPromise: Promise<void> | null = null;
let queuedImmediate = false;
let visibilityAttached = false;

function emit() {
  for (const sub of subscribers.values()) {
    sub.listener(snapshot);
  }
}

function getEffectiveConfig() {
  let needOwner = false;
  let needLender = false;
  let minPoll = 3500;
  for (const sub of subscribers.values()) {
    if (sub.loadOwner) needOwner = true;
    if (sub.loadLender) needLender = true;
    if (sub.pollMs >= 3500 && sub.pollMs < minPoll) minPoll = sub.pollMs;
  }
  return { needOwner, needLender, pollMs: minPoll };
}

function clearTimer() {
  if (timerId !== null) {
    clearTimeout(timerId);
    timerId = null;
  }
}

function scheduleNext() {
  clearTimer();
  if (subscribers.size === 0) return;
  if (typeof document !== "undefined" && document.hidden) return;
  const { pollMs } = getEffectiveConfig();
  timerId = setTimeout(() => {
    void runCycle(false);
  }, pollMs);
}

async function runCycle(immediate = false): Promise<void> {
  if (subscribers.size === 0) return;
  if (!immediate && typeof document !== "undefined" && document.hidden) {
    return;
  }
  if (inFlightPromise) {
    if (immediate) queuedImmediate = true;
    return inFlightPromise;
  }

  clearTimer();
  const { needOwner, needLender } = getEffectiveConfig();

  inFlightPromise = (async () => {
    try {
      const next: Partial<SyncSnapshot> = {};
      const tasks: Promise<void>[] = [
        api.health().then((h) => {
          next.healthInfo = h;
        }),
      ];
      if (needOwner) {
        tasks.push(
          api.getOwnerDashboard().then((d) => {
            next.ownerData = d;
          })
        );
      }
      if (needLender) {
        tasks.push(
          api.getLenderWorkbench().then((d) => {
            next.lenderData = d;
          }),
          api.getAuditLog().then((res) => {
            next.auditEvents = res.events || [];
          })
        );
      }
      await Promise.all(tasks);
      snapshot = {
        ...snapshot,
        ...next,
        connected: true,
        error: null,
        loading: false,
      };
    } catch (e) {
      snapshot = {
        ...snapshot,
        connected: false,
        error: e instanceof Error ? e.message : "Backend offline",
        loading: false,
      };
    } finally {
      emit();
      inFlightPromise = null;
      if (queuedImmediate) {
        queuedImmediate = false;
        void runCycle(true);
      } else {
        scheduleNext();
      }
    }
  })();

  return inFlightPromise;
}

function handleVisibilityChange() {
  if (typeof document === "undefined") return;
  if (document.hidden) {
    clearTimer();
  } else if (subscribers.size > 0) {
    void runCycle(true);
  }
}

export function useHorizonSync(opts?: {
  loadOwner?: boolean;
  loadLender?: boolean;
  pollMs?: number;
}) {
  const id = useId();
  const loadOwner = opts?.loadOwner ?? true;
  const loadLender = opts?.loadLender ?? true;
  const pollMs = Math.max(3500, opts?.pollMs ?? 3500);

  const [state, setState] = useState<SyncSnapshot>(() => snapshot);

  useEffect(() => {
    const isFirstSubscriber = subscribers.size === 0;
    subscribers.set(id, {
      loadOwner,
      loadLender,
      pollMs,
      listener: setState,
    });

    if (typeof document !== "undefined" && !visibilityAttached) {
      document.addEventListener("visibilitychange", handleVisibilityChange);
      visibilityAttached = true;
    }

    if (isFirstSubscriber || (loadOwner && !snapshot.ownerData) || (loadLender && !snapshot.lenderData)) {
      void runCycle(true);
    } else {
      scheduleNext();
    }

    return () => {
      subscribers.delete(id);
      if (subscribers.size === 0) {
        clearTimer();
        if (typeof document !== "undefined" && visibilityAttached) {
          document.removeEventListener("visibilitychange", handleVisibilityChange);
          visibilityAttached = false;
        }
      }
    };
  }, [id, loadOwner, loadLender, pollMs]);

  const refresh = useCallback(async () => {
    await runCycle(true);
  }, []);

  return {
    ownerData: state.ownerData,
    lenderData: state.lenderData,
    auditEvents: state.auditEvents,
    healthInfo: state.healthInfo,
    connected: state.connected,
    loading: state.loading,
    error: state.error,
    refresh,
  };
}
