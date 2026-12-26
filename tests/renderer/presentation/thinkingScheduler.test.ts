// @vitest-environment jsdom
import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { createThinkingScheduler } from "../../../src/renderer/presentation/thinkingScheduler";

describe("thinkingScheduler", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("reports phase1 immediately after start", () => {
    const onInsert = vi.fn();
    const scheduler = createThinkingScheduler({ onInsert });
    scheduler.start();
    expect(scheduler.getPhase()).toBe("phase1");
    scheduler.dispose();
  });

  it("reports phase2 after 1.5 seconds", () => {
    const onInsert = vi.fn();
    const scheduler = createThinkingScheduler({ onInsert });
    scheduler.start();
    vi.advanceTimersByTime(1600);
    expect(scheduler.getPhase()).toBe("phase2");
    scheduler.dispose();
  });

  it("reports phase3 after 4 seconds", () => {
    const onInsert = vi.fn();
    const scheduler = createThinkingScheduler({ onInsert });
    scheduler.start();
    vi.advanceTimersByTime(4100);
    expect(scheduler.getPhase()).toBe("phase3");
    scheduler.dispose();
  });

  it("fires an insert callback with a thinking clip ID", () => {
    const onInsert = vi.fn();
    const scheduler = createThinkingScheduler({ onInsert });
    scheduler.start();
    vi.advanceTimersByTime(5000);
    expect(onInsert).toHaveBeenCalled();
    const clipId = onInsert.mock.calls[0][0] as string;
    expect(clipId).toMatch(/^thinking_/);
    scheduler.dispose();
  });

  it("does not fire inserts after cancel", () => {
    const onInsert = vi.fn();
    const scheduler = createThinkingScheduler({ onInsert });
    scheduler.start();
    scheduler.cancel();
    vi.advanceTimersByTime(10000);
    expect(onInsert).not.toHaveBeenCalled();
    scheduler.dispose();
  });

  it("cleans up timers on dispose", () => {
    const onInsert = vi.fn();
    const scheduler = createThinkingScheduler({ onInsert });
    scheduler.start();
    scheduler.dispose();
    vi.advanceTimersByTime(10000);
    expect(onInsert).not.toHaveBeenCalled();
  });

  it("can restart after cancel", () => {
    const onInsert = vi.fn();
    const scheduler = createThinkingScheduler({ onInsert });
    scheduler.start();
    scheduler.cancel();
    scheduler.start();
    expect(scheduler.getPhase()).toBe("phase1");
    vi.advanceTimersByTime(5000);
    expect(onInsert).toHaveBeenCalled();
    scheduler.dispose();
  });

  it("falls back to thinking_soft when resolved clip is idle_breathe_soft", () => {
    const onInsert = vi.fn();
    const scheduler = createThinkingScheduler({
      onInsert,
      resolveClip: () => "idle_breathe_soft"
    });
    scheduler.start();
    vi.advanceTimersByTime(5000);
    expect(onInsert).toHaveBeenCalled();
    const clipId = onInsert.mock.calls[0][0] as string;
    expect(clipId).toBe("thinking_soft");
  });
});
