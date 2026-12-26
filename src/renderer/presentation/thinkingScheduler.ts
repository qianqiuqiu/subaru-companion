import { PRESENTATION_CLIPS } from "./clipManifest";
import type { PresentationClipId } from "./clipManifest";

export type ThinkingPhase = "phase1" | "phase2" | "phase3";

const PHASE2_THRESHOLD_MS = 1500;
const PHASE3_THRESHOLD_MS = 4000;

interface PhaseConfig {
  pool: PresentationClipId[];
  intervalMinMs: number;
  intervalMaxMs: number;
}

const PHASE_CONFIGS: Record<ThinkingPhase, PhaseConfig> = {
  phase1: {
    pool: ["thinking_soft", "thinking_glance"],
    intervalMinMs: 1200,
    intervalMaxMs: 1800
  },
  phase2: {
    pool: ["thinking_glance", "thinking_head_tilt"],
    intervalMinMs: 1000,
    intervalMaxMs: 1500
  },
  phase3: {
    pool: ["thinking_head_tilt", "thinking_ponder", "thinking_shift"],
    intervalMinMs: 1200,
    intervalMaxMs: 2000
  }
};

const DEFAULT_CLIP_DURATION_MS = 1500;

export interface ThinkingSchedulerOptions {
  onInsert: (clipId: PresentationClipId) => void;
  resolveClip?: (clipId: PresentationClipId) => PresentationClipId;
}

export interface ThinkingScheduler {
  start(): void;
  cancel(): void;
  dispose(): void;
  getPhase(): ThinkingPhase;
}

function randomBetween(min: number, max: number): number {
  return Math.floor(Math.random() * (max - min + 1)) + min;
}

export function createThinkingScheduler(options: ThinkingSchedulerOptions): ThinkingScheduler {
  const { onInsert, resolveClip } = options;

  let startedAt: number | null = null;
  let cancelled = false;
  let disposed = false;
  let insertTimer: ReturnType<typeof setTimeout> | null = null;

  function clearTimers(): void {
    if (insertTimer !== null) {
      clearTimeout(insertTimer);
      insertTimer = null;
    }
  }

  function getPhase(): ThinkingPhase {
    if (startedAt === null) return "phase1";
    const elapsed = Date.now() - startedAt;
    if (elapsed >= PHASE3_THRESHOLD_MS) return "phase3";
    if (elapsed >= PHASE2_THRESHOLD_MS) return "phase2";
    return "phase1";
  }

  function pickClip(phase: ThinkingPhase): PresentationClipId {
    const config = PHASE_CONFIGS[phase];
    const idx = Math.floor(Math.random() * config.pool.length);
    const candidate = config.pool[idx] ?? config.pool[0]!;

    if (resolveClip) {
      const resolved = resolveClip(candidate);
      if (resolved === "idle_breathe_soft") return "thinking_soft";
      return resolved;
    }
    return candidate;
  }

  function scheduleNext(): void {
    if (cancelled || disposed) return;

    const phase = getPhase();
    const config = PHASE_CONFIGS[phase];
    const clip = pickClip(phase);
    const clipDuration = PRESENTATION_CLIPS[clip]?.estimatedDurationMs ?? DEFAULT_CLIP_DURATION_MS;
    const additionalDelay = randomBetween(config.intervalMinMs, config.intervalMaxMs);
    const totalDelay = clipDuration + additionalDelay;

    insertTimer = setTimeout(() => {
      insertTimer = null;
      if (cancelled || disposed) return;
      onInsert(clip);
      scheduleNext();
    }, totalDelay);
  }

  function start(): void {
    clearTimers();
    cancelled = false;
    startedAt = Date.now();
    scheduleNext();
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
