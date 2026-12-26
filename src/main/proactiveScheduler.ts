import type { AgentInputMessage } from "../shared/agentProtocol";

export interface ProactiveSchedulerOptions {
  sendCommand: (message: AgentInputMessage) => void;
  /** Minimum idle time before proactive trigger (ms). Default 5 min. */
  minIdleMs?: number;
  /** Minimum gap between two proactive messages (ms). Default 15 min. */
  minCooldownMs?: number;
  /** Quiet hours — no triggers during this window. Default 1:00–6:00. */
  quietHoursStart?: number;
  quietHoursEnd?: number;
  /** Check interval (ms). Default 60s. */
  tickIntervalMs?: number;
}

let triggerCounter = 0;

export class ProactiveScheduler {
  private readonly sendCommand: (message: AgentInputMessage) => void;
  private readonly minIdleMs: number;
  private readonly minCooldownMs: number;
  private readonly quietHoursStart: number;
  private readonly quietHoursEnd: number;
  private readonly tickIntervalMs: number;

  private lastUserInteraction: number = Date.now();
  private lastProactiveAt = 0;
  private intervalId: ReturnType<typeof setInterval> | null = null;

  constructor(options: ProactiveSchedulerOptions) {
    this.sendCommand = options.sendCommand;
    this.minIdleMs = options.minIdleMs ?? 5 * 60_000;
    this.minCooldownMs = options.minCooldownMs ?? 15 * 60_000;
    this.quietHoursStart = options.quietHoursStart ?? 1;
    this.quietHoursEnd = options.quietHoursEnd ?? 6;
    this.tickIntervalMs = options.tickIntervalMs ?? 60_000;
  }

  /** Start the periodic check. */
  start(): void {
    if (this.intervalId !== null) return;
    this.intervalId = setInterval(() => this.tick(), this.tickIntervalMs);
  }

  /** Call this on every user interaction to reset the idle timer. */
  notifyUserActivity(): void {
    this.lastUserInteraction = Date.now();
  }

  /** Clean up. */
  dispose(): void {
    if (this.intervalId !== null) {
      clearInterval(this.intervalId);
      this.intervalId = null;
    }
  }

  // ── internal ───────────────────────────────────────────

  private tick(): void {
    const now = Date.now();
    const hour = new Date().getHours();

    // Quiet hours
    if (this.isQuietHour(hour)) return;

    // Idle check
    const idleMs = now - this.lastUserInteraction;
    if (idleMs < this.minIdleMs) return;

    // Cooldown check
    const cooldownMs = now - this.lastProactiveAt;
    if (cooldownMs < this.minCooldownMs) return;

    // Pick trigger kind
    const triggerKind = this.pickTriggerKind(hour);

    this.lastProactiveAt = now;
    triggerCounter += 1;

    this.sendCommand({
      type: "proactive_trigger",
      sessionId: "default-session",
      triggerId: `proactive-${now}-${triggerCounter}`,
      triggerKind,
      context: {
        idleDurationMs: idleMs,
        currentHour: hour,
      },
    });
  }

  private isQuietHour(hour: number): boolean {
    if (this.quietHoursStart <= this.quietHoursEnd) {
      return hour >= this.quietHoursStart && hour < this.quietHoursEnd;
    }
    // Wraps midnight (e.g., 23:00–6:00)
    return hour >= this.quietHoursStart || hour < this.quietHoursEnd;
  }

  private pickTriggerKind(hour: number): "idle_companionship" | "greeting" | "memory_recall" {
    if (hour >= 5 && hour < 10) return "greeting";
    return "idle_companionship";
  }
}
