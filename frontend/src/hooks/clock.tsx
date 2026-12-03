/**
 * Simulated clock state shared by every screen (§2.2, §9.1, §11):
 * - polls GET /clock every 5 s; when `version` or `epoch` changes every other query is invalidated;
 * - "Sang giai đoạn tiếp" / "Tua nhanh" call POST /clock/advance with from_phase/from_step;
 * - a stop for a decision (status "stopped" or pending_decision on GET /clock) opens the decision dialog,
 *   restorable after reload because it is derived from GET /clock; after the decision the UI re-sends the
 *   advance with the original target.
 */
import { useQuery, useQueryClient } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { qk, api } from '../api/endpoints';
import { ApiError } from '../api/errors';
import { idempotencyKeys } from '../api/idempotency';
import type { AdvanceResponse, AdvanceTarget, Approvals, ClockResponse, PendingDecision } from '../api/types';
import { nextTarget, phaseInfo, positionOf, targetLabel, targetPosition } from '../lib/clock';
import { useToast } from '../components/Toast';

export const CLOCK_POLL_MS = 5000;
const RESUME_KEY = 'smartmarket.resumeTarget';

interface StoredResume {
  epoch: number;
  target: AdvanceTarget;
}

function readResume(): StoredResume | null {
  try {
    const raw = window.localStorage.getItem(RESUME_KEY);
    if (!raw) return null;
    const v = JSON.parse(raw) as StoredResume;
    return typeof v.epoch === 'number' && typeof v.target === 'string' ? v : null;
  } catch {
    return null;
  }
}

function writeResume(v: StoredResume | null): void {
  try {
    if (v) window.localStorage.setItem(RESUME_KEY, JSON.stringify(v));
    else window.localStorage.removeItem(RESUME_KEY);
  } catch {
    /* storage unavailable: the dialog still works, only the original target is not remembered */
  }
}

export function decisionKey(epoch: number, d: PendingDecision): string {
  return `${epoch}:${d.phase}:${d.kind}`;
}

interface ClockContextValue {
  clock: ClockResponse;
  /** Advance call in flight in this tab, or another tab/agent is advancing (server flag). */
  busy: boolean;
  advanceError: unknown;
  /** Target remembered from a fast-forward interrupted by a decision stop. */
  resumeTarget: AdvanceTarget | null;
  /** "Sang giai đoạn tiếp": asks first when a decision is pending (§2.2 rule 3). */
  advanceNext: () => Promise<void>;
  advanceTo: (target: AdvanceTarget, approvals?: Approvals) => Promise<void>;
  /** Called after the judge decided in the dialog: continue to the remembered target, if any. */
  continueAfterDecision: () => Promise<void>;
  decisionOpen: boolean;
  openDecision: () => void;
  closeDecision: () => void;
}

const ClockContext = createContext<ClockContextValue | null>(null);

export function useClockQuery() {
  return useQuery({
    queryKey: qk.clock,
    queryFn: ({ signal }) => api.clock(signal),
    refetchInterval: CLOCK_POLL_MS,
    refetchIntervalInBackground: true,
    staleTime: 0,
    retry: (count, err) => !(err instanceof ApiError && err.code === 'SESSION_NOT_FOUND') && count < 30,
    retryDelay: 3000,
  });
}

export function ClockProvider({ clock, children }: { clock: ClockResponse; children: ReactNode }) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const [inFlight, setInFlight] = useState(false);
  const [advanceError, setAdvanceError] = useState<unknown>(null);
  const [stored, setStored] = useState<StoredResume | null>(() => readResume());
  const [dismissed, setDismissed] = useState<string | null>(null);
  const seen = useRef<{ version: number; epoch: number } | null>(null);

  // Version / epoch watcher: reload every screen's data when the session changed elsewhere.
  useEffect(() => {
    const prev = seen.current;
    seen.current = { version: clock.version, epoch: clock.epoch };
    if (!prev) return;
    if (prev.epoch !== clock.epoch) {
      idempotencyKeys.clear();
      writeResume(null);
    }
    if (prev.version !== clock.version || prev.epoch !== clock.epoch) {
      void queryClient.invalidateQueries({ predicate: (q) => q.queryKey[0] !== 'clock' });
    }
  }, [clock.version, clock.epoch, queryClient]);

  const position = positionOf(clock.phase, clock.step);
  const resumeTarget =
    stored && stored.epoch === clock.epoch && targetPosition(stored.target) > position ? stored.target : null;

  const remember = useCallback(
    (target: AdvanceTarget | null) => {
      const v = target ? { epoch: clock.epoch, target } : null;
      writeResume(v);
      setStored(v);
    },
    [clock.epoch],
  );

  const pending = clock.pending_decision;
  const pendingKey = pending ? decisionKey(clock.epoch, pending) : null;
  const decisionOpen = pendingKey !== null && dismissed !== pendingKey;

  const runAdvance = useCallback(
    async (target: AdvanceTarget, approvals?: Approvals) => {
      setAdvanceError(null);
      setInFlight(true);
      try {
        const res: AdvanceResponse = await api.advance({
          from_phase: clock.phase,
          from_step: clock.step,
          target,
          ...(approvals && Object.keys(approvals).length > 0 ? { approvals } : {}),
        });
        const reached = positionOf(res.phase, res.step);
        if (res.status === 'stopped') {
          remember(targetPosition(target) > reached ? target : null);
          setDismissed(null);
          toast.show({
            tone: 'info',
            title: `Đồng hồ dừng ở ${res.stopped_at ?? res.phase} · ${phaseInfo(res.stopped_at ?? res.phase).title}: quán của bạn cần quyết định`,
            lines: res.jobs_run.map((j) => j.summary),
          });
        } else {
          remember(null);
          toast.show({
            tone: 'success',
            title: `Đã sang ${targetLabel(target)}`,
            lines: res.jobs_run.map((j) => j.summary),
          });
        }
        queryClient.setQueryData<ClockResponse>(qk.clock, (old) =>
          old
            ? {
                ...old,
                phase: res.phase,
                step: res.step,
                sim_now: res.sim_now,
                pending_decision: res.pending_decision,
                notifications: res.notifications.length > 0 ? res.notifications : old.notifications,
              }
            : old,
        );
      } catch (e) {
        setAdvanceError(e);
        throw e;
      } finally {
        setInFlight(false);
        await queryClient.invalidateQueries();
      }
    },
    [clock.phase, clock.step, queryClient, remember, toast],
  );

  const advanceTo = useCallback(
    async (target: AdvanceTarget, approvals?: Approvals) => {
      try {
        await runAdvance(target, approvals);
      } catch {
        /* surfaced through advanceError */
      }
    },
    [runAdvance],
  );

  const advanceNext = useCallback(async () => {
    const target = nextTarget(clock.phase, clock.step);
    if (!target) return;
    if (pending) {
      // §2.2 rule 3: ask before leaving a decision stop; never decide on the judge's behalf.
      remember(target);
      setDismissed(null);
      return;
    }
    await advanceTo(target);
  }, [advanceTo, clock.phase, clock.step, pending, remember]);

  const continueAfterDecision = useCallback(async () => {
    setDismissed(pendingKey);
    if (resumeTarget) await advanceTo(resumeTarget);
    else await queryClient.invalidateQueries();
  }, [advanceTo, pendingKey, queryClient, resumeTarget]);

  const value = useMemo<ClockContextValue>(
    () => ({
      clock,
      busy: inFlight || clock.advancing,
      advanceError,
      resumeTarget,
      advanceNext,
      advanceTo,
      continueAfterDecision,
      decisionOpen,
      openDecision: () => setDismissed(null),
      closeDecision: () => setDismissed(pendingKey),
    }),
    [clock, inFlight, advanceError, resumeTarget, advanceNext, advanceTo, continueAfterDecision, decisionOpen, pendingKey],
  );

  return <ClockContext.Provider value={value}>{children}</ClockContext.Provider>;
}

export function useClock(): ClockContextValue {
  const ctx = useContext(ClockContext);
  if (!ctx) throw new Error('useClock outside ClockProvider');
  return ctx;
}
