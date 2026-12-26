// @vitest-environment jsdom
import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { createIdleScheduler } from "../../../src/renderer/presentation/idleScheduler";

describe("idleScheduler", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("reports fresh phase for the first 5 seconds", () => {
    const onInsert = vi.fn();
    const scheduler = createIdleScheduler({ onInsert });
    scheduler.start();
    expect(scheduler.getPhase()).toBe("fresh");
    scheduler.dispose();
  });

  it("reports settled phase after 5 seconds", () => {
    const onInsert = vi.fn();
    const scheduler = createIdleScheduler({ onInsert });
    scheduler.start();
    vi.advanceTimersByTime(6000);
    expect(scheduler.getPhase()).toBe("settled");
    scheduler.dispose();
  });

  it("reports long phase after 60 seconds", () => {
    const onInsert = vi.fn();
    const scheduler = createIdleScheduler({ onInsert });
    scheduler.start();
    vi.advanceTimersByTime(61000);
    expect(scheduler.getPhase()).toBe("long");
    scheduler.dispose();
  });

  it("fires an insert callback during settled phase", () => {
    const onInsert = vi.fn();
    const scheduler = createIdleScheduler({ onInsert });
    scheduler.start();
    // Advance past fresh phase and through maximum settled window
    vi.advanceTimersByTime(5000 + 18000 + 100);
    expect(onInsert).toHaveBeenCalled();
    const clipId = onInsert.mock.calls[0][0];
    expect(clipId).toBe("idle_blink_glance");
    scheduler.dispose();
  });

  it("does not fire inserts during fresh phase", () => {
    const onInsert = vi.fn();
    const scheduler = createIdleScheduler({ onInsert });
    scheduler.start();
    vi.advanceTimersByTime(4000);
    expect(onInsert).not.toHaveBeenCalled();
    scheduler.dispose();
  });

  it("cleans up timers on dispose", () => {
    const onInsert = vi.fn();
    const scheduler = createIdleScheduler({ onInsert });
    scheduler.start();
    scheduler.dispose();
    vi.advanceTimersByTime(60000);
    expect(onInsert).not.toHaveBeenCalled();
  });

  it("stops scheduling on cancel", () => {
    const onInsert = vi.fn();
    const scheduler = createIdleScheduler({ onInsert });
    scheduler.start();
    vi.advanceTimersByTime(6000);
    scheduler.cancel();
    vi.advanceTimersByTime(30000);
    expect(onInsert).not.toHaveBeenCalled();
  });
});
