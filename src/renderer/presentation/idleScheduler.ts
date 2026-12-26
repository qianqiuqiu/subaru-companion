import type { PresentationClipId } from "./clipManifest";

export type IdlePhase = "fresh" | "settled" | "long";

/** Thresholds (ms) for idle phase transitions */
const FRESH_THRESHOLD_MS = 5000;
const LONG_THRESHOLD_MS = 60000;

/** Random insert windows per phase (ms) */
const SETTLED_MIN_MS = 8000;
const SETTLED_MAX_MS = 18000;
const LONG_MIN_MS = 18000;
const LONG_MAX_MS = 35000;

/** The only insert clip used in v1 */
const INSERT_CLIP: PresentationClipId = "idle_blink_glance";

export interface IdleSchedulerOptions {
  onInsert: (clipId: PresentationClipId) => void;
}

export interface IdleScheduler {
  /** Begin the idle session. Resets state and schedules the fresh→settled transition. */
  start(): void;
  /** Stop all pending timers without destroying the scheduler. Can be restarted via start(). */
  cancel(): void;
  /** Cancel and permanently release all resources. */
  dispose(): void;
  /** Return the current idle phase based on elapsed time since start(). */
  getPhase(): IdlePhase;
}

function randomBetween(min: number, max: number): number {
  return Math.floor(Math.random() * (max - min + 1)) + min;
}

export function createIdleScheduler(options: IdleSchedulerOptions): IdleScheduler {
  const { onInsert } = options;

  let startedAt: number | null = null;
  let cancelled = false;
  let disposed = false;

  // Active timer handles — kept so we can clear them on cancel/dispose
  let freshTimer: ReturnType<typeof setTimeout> | null = null;
  let insertTimer: ReturnType<typeof setTimeout> | null = null;

  function clearTimers(): void {
    if (freshTimer !== null) {
      clearTimeout(freshTimer);
      freshTimer = null;
    }
    if (insertTimer !== null) {
      clearTimeout(insertTimer);
      insertTimer = null;
    }
  }

  function scheduleNextInsert(): void {
    if (cancelled || disposed) return;

    const phase = getPhase();
    let delay: number;

    if (phase === "fresh") {
      // During fresh phase we don't schedule an insert directly; the fresh
      // timer will call scheduleNextInsert once settled begins.
      return;
    } else if (phase === "settled") {
      delay = randomBetween(SETTLED_MIN_MS, SETTLED_MAX_MS);
    } else {
      // long
      delay = randomBetween(LONG_MIN_MS, LONG_MAX_MS);
    }

    insertTimer = setTimeout(() => {
      insertTimer = null;
      if (cancelled || disposed) return;
      onInsert(INSERT_CLIP);
      // After firing, schedule the next one
      scheduleNextInsert();
    }, delay);
  }

  function getPhase(): IdlePhase {
    if (startedAt === null) return "fresh";
    const elapsed = Date.now() - startedAt;
    if (elapsed < FRESH_THRESHOLD_MS) return "fresh";
    if (elapsed < LONG_THRESHOLD_MS) return "settled";
    return "long";
  }

  function start(): void {
    clearTimers();
    cancelled = false;
    startedAt = Date.now();

    // Schedule the transition out of fresh phase
    freshTimer = setTimeout(() => {
      freshTimer = null;
      if (cancelled || disposed) return;
      // Now in settled phase — begin insert scheduling
      scheduleNextInsert();
    }, FRESH_THRESHOLD_MS);
  }

  function cancel(): void {
    cancelled = true;
    clearTimers();
  }

  function dispose(): void {
    cancelled = true;
    disposed = true;
    clearTimers();
    startedAt = null;
  }

  return { start, cancel, dispose, getPhase };
}
