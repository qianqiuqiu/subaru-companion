// @vitest-environment jsdom

import { beforeEach, describe, expect, it, vi } from "vitest";

import { createPetRendererController } from "../../src/renderer/petRendererController";
import type {
  RuntimeAudioChunkEvent,
  RuntimeAudioReadyEvent,
  RuntimeAudioStreamCancelledEvent,
  RuntimeAudioStreamFailedEvent,
  RuntimeAudioStreamFinishedEvent,
  RuntimeAudioStreamStartedEvent,
  RuntimeStateEvent
} from "../../src/shared/contracts";

describe("createPetRendererController", () => {
  beforeEach(() => {
    document.body.innerHTML = `
      <div id="pet-shell" data-state="idle">
        <div id="pet-status"></div>
        <div id="pet-hint"></div>
        <button id="record-button" type="button"></button>
        <input id="text-input" />
        <button id="send-button" type="button"></button>
        <button id="settings-button" type="button"></button>
        <section id="settings-panel" hidden></section>
        <div id="pet-clip-layer" class="pet-clip-layer"></div>
        <div class="pet-overlay-feedback"></div>
      </div>
    `;
  });

  it("maps runtime state updates to the pet shell", () => {
    const controller = createPetRendererController({
      document,
      audioPlayer: {
        playBase64Audio: vi.fn(),
        startStream: vi.fn(),
        appendStreamChunk: vi.fn(),
        finishStream: vi.fn(),
        failStream: vi.fn(),
        cancelStream: vi.fn()
      }
    });

    const event: RuntimeStateEvent = {
      type: "runtime:state-updated",
      state: "speaking",
      moodTag: "warm",
      hint: "正在陪你说话。"
    };

    controller.handleRuntimeEvent(event);

    expect(document.querySelector("#pet-shell")?.getAttribute("data-state")).toBe("speaking");
    expect(document.querySelector("#pet-status")?.textContent).toContain("speaking");
    expect(document.querySelector("#pet-hint")?.textContent).toContain("正在陪你说话");
  });

  it("plays audio without rendering hidden reply text in the DOM", () => {
    const playBase64Audio = vi.fn();
    const controller = createPetRendererController({
      document,
      audioPlayer: {
        playBase64Audio,
        startStream: vi.fn(),
        appendStreamChunk: vi.fn(),
        finishStream: vi.fn(),
        failStream: vi.fn(),
        cancelStream: vi.fn()
      }
    });

    const event: RuntimeAudioReadyEvent = {
      type: "runtime:audio-ready",
      audioBase64: Buffer.from("secret-reply", "utf8").toString("base64"),
      durationMs: 20,
      moodTag: "warm"
    };

    controller.handleRuntimeEvent(event);

    expect(playBase64Audio).toHaveBeenCalledWith(event.audioBase64);
    expect(document.body.textContent).not.toContain("secret-reply");
  });

  it("forwards streaming audio lifecycle events to the audio player", () => {
    const startStream = vi.fn();
    const appendStreamChunk = vi.fn();
    const finishStream = vi.fn();
    const controller = createPetRendererController({
      document,
      audioPlayer: {
        playBase64Audio: vi.fn(),
        startStream,
        appendStreamChunk,
        finishStream,
        failStream: vi.fn(),
        cancelStream: vi.fn()
      }
    });

    const startedEvent: RuntimeAudioStreamStartedEvent = {
      type: "runtime:audio-stream-started",
      streamId: "stream-1",
      sampleRate: 24000,
      channels: 1,
      encoding: "pcm_s16le",
      moodTag: "warm"
    };
    const chunkEvent: RuntimeAudioChunkEvent = {
      type: "runtime:audio-chunk",
      streamId: "stream-1",
      sequence: 0,
      audioBase64: "AAE="
    };
    const finishedEvent: RuntimeAudioStreamFinishedEvent = {
      type: "runtime:audio-stream-finished",
      streamId: "stream-1"
    };

    controller.handleRuntimeEvent(startedEvent);
    controller.handleRuntimeEvent(chunkEvent);
    controller.handleRuntimeEvent(finishedEvent);

    expect(startStream).toHaveBeenCalledWith({
      streamId: "stream-1",
      sampleRate: 24000,
      channels: 1,
      encoding: "pcm_s16le"
    });
    expect(appendStreamChunk).toHaveBeenCalledWith({
      streamId: "stream-1",
      sequence: 0,
      audioBase64: "AAE="
    });
    expect(finishStream).toHaveBeenCalledWith("stream-1");
  });

  it("cleans up stream state when realtime playback fails", () => {
    const failStream = vi.fn();
    const controller = createPetRendererController({
      document,
      audioPlayer: {
        playBase64Audio: vi.fn(),
        startStream: vi.fn(),
        appendStreamChunk: vi.fn(),
        finishStream: vi.fn(),
        failStream,
        cancelStream: vi.fn()
      }
    });

    const failedEvent: RuntimeAudioStreamFailedEvent = {
      type: "runtime:audio-stream-failed",
      streamId: "stream-1",
      message: "stream offline",
      recoverable: true
    };

    controller.handleRuntimeEvent(failedEvent);

    expect(failStream).toHaveBeenCalledWith("stream-1");
    expect(document.querySelector("#pet-hint")?.textContent).toContain("stream offline");
  });

  it("cancels the current stream without surfacing an error state", () => {
    const cancelStream = vi.fn();
    const controller = createPetRendererController({
      document,
      audioPlayer: {
        playBase64Audio: vi.fn(),
        startStream: vi.fn(),
        appendStreamChunk: vi.fn(),
        finishStream: vi.fn(),
        failStream: vi.fn(),
        cancelStream
      }
    });

    const cancelledEvent: RuntimeAudioStreamCancelledEvent = {
      type: "runtime:audio-stream-cancelled",
      streamId: "stream-1"
    };

    controller.handleRuntimeEvent(cancelledEvent);

    expect(cancelStream).toHaveBeenCalledWith("stream-1");
    expect(document.querySelector("#pet-shell")?.getAttribute("data-state")).not.toBe("error");
  });

  it("renders the active clip and exposes mood/base-mode datasets", () => {
    const controller = createPetRendererController({
      document,
      audioPlayer: { playBase64Audio: vi.fn(), startStream: vi.fn(), appendStreamChunk: vi.fn(), finishStream: vi.fn(), failStream: vi.fn(), cancelStream: vi.fn() }
    });

    controller.handleRuntimeEvent({
      type: "runtime:state-updated",
      state: "thinking",
      moodTag: "focused",
      hint: "在想怎么回应你。"
    });

    const shell = document.querySelector("#pet-shell");
    expect(shell?.getAttribute("data-state")).toBe("thinking");
    expect(shell?.getAttribute("data-mood")).toBe("focused");
    expect(shell?.getAttribute("data-base-mode")).toBe("thinking");
    expect(document.querySelector("[data-active-clip]")?.getAttribute("data-active-clip")).toBe("thinking_soft");
  });

  it("maps listening to attentive mode and attention clip", () => {
    const controller = createPetRendererController({
      document,
      audioPlayer: { playBase64Audio: vi.fn(), startStream: vi.fn(), appendStreamChunk: vi.fn(), finishStream: vi.fn(), failStream: vi.fn(), cancelStream: vi.fn() }
    });

    controller.handleRuntimeEvent({
      type: "runtime:state-updated",
      state: "listening",
      moodTag: "warm",
      hint: "正在听你说。"
    });

    const shell = document.querySelector("#pet-shell");
    expect(shell?.getAttribute("data-base-mode")).toBe("attentive");
    expect(document.querySelector("#pet-clip-layer")?.getAttribute("data-active-clip")).toBe("attention_ready");
  });

  it("maps cooldown state to idle base-mode visuals", () => {
    const controller = createPetRendererController({
      document,
      audioPlayer: { playBase64Audio: vi.fn(), startStream: vi.fn(), appendStreamChunk: vi.fn(), finishStream: vi.fn(), failStream: vi.fn(), cancelStream: vi.fn() }
    });

    controller.handleRuntimeEvent({
      type: "runtime:state-updated",
      state: "cooldown",
      moodTag: "calm",
      hint: "让我缓一下。"
    });

    expect(document.querySelector("#pet-shell")?.getAttribute("data-base-mode")).toBe("idle");
  });

  it("updates visual mood markers without changing the current runtime state", () => {
    const controller = createPetRendererController({
      document,
      audioPlayer: { playBase64Audio: vi.fn(), startStream: vi.fn(), appendStreamChunk: vi.fn(), finishStream: vi.fn(), failStream: vi.fn(), cancelStream: vi.fn() }
    });

    controller.handleRuntimeEvent({
      type: "runtime:state-updated",
      state: "idle",
      moodTag: "sleepy",
      hint: "我在这里。"
    });

    const shell = document.querySelector("#pet-shell") as HTMLElement;
    expect(shell?.getAttribute("data-mood")).toBe("sleepy");
    expect(shell?.style.getPropertyValue("--presence-speed")).not.toBe("");
    expect(shell?.style.getPropertyValue("--aura-opacity")).not.toBe("");
    expect(shell?.style.getPropertyValue("--aura-hue")).not.toBe("");
  });

  it("keeps the speaking clip active across realtime audio chunks until the stream finishes", () => {
    const controller = createPetRendererController({
      document,
      audioPlayer: { playBase64Audio: vi.fn(), startStream: vi.fn(), appendStreamChunk: vi.fn(), finishStream: vi.fn(), failStream: vi.fn(), cancelStream: vi.fn() }
    });

    controller.handleRuntimeEvent({
      type: "runtime:state-updated",
      state: "speaking",
      moodTag: "warm",
      hint: "正在陪你说话。"
    });

    // Start stream
    controller.handleRuntimeEvent({
      type: "runtime:audio-stream-started",
      streamId: "stream-1",
      sampleRate: 24000,
      channels: 1,
      encoding: "pcm_s16le",
      moodTag: "warm"
    });

    // Send a chunk
    controller.handleRuntimeEvent({
      type: "runtime:audio-chunk",
      streamId: "stream-1",
      sequence: 0,
      audioBase64: "AAE="
    });

    // During stream, clip should still be speaking
    const clipLayer = document.querySelector("#pet-clip-layer");
    expect(clipLayer?.getAttribute("data-active-clip")).toBe("speaking_soft_loop");

    // Finish stream
    controller.handleRuntimeEvent({
      type: "runtime:audio-stream-finished",
      streamId: "stream-1"
    });

    // Even after stream finishes, clip should still be speaking (settle window)
    expect(clipLayer?.getAttribute("data-active-clip")).toBe("speaking_soft_loop");
  });

  it("disposes speaking motion and scheduled timers when the controller is torn down", () => {
    vi.useFakeTimers();
    const controller = createPetRendererController({
      document,
      audioPlayer: { playBase64Audio: vi.fn(), startStream: vi.fn(), appendStreamChunk: vi.fn(), finishStream: vi.fn(), failStream: vi.fn(), cancelStream: vi.fn() }
    });

    // Enter idle to start scheduler
    controller.handleRuntimeEvent({
      type: "runtime:state-updated",
      state: "idle",
      moodTag: "calm",
      hint: "待机。"
    });

    // Dispose should clean up everything
    controller.dispose();

    // Advancing time should not cause any errors or callbacks
    vi.advanceTimersByTime(60000);

    // Should not throw or change DOM after dispose
    expect(document.querySelector("#pet-shell")?.getAttribute("data-state")).toBe("idle");

    vi.useRealTimers();
  });

  it("handles dispose during speaking state without errors", () => {
    const controller = createPetRendererController({
      document,
      audioPlayer: { playBase64Audio: vi.fn(), startStream: vi.fn(), appendStreamChunk: vi.fn(), finishStream: vi.fn(), failStream: vi.fn(), cancelStream: vi.fn() }
    });

    controller.handleRuntimeEvent({
      type: "runtime:state-updated",
      state: "speaking",
      moodTag: "warm",
      hint: "正在说话。"
    });

    // Dispose during speaking should not throw
    controller.dispose();
    expect(true).toBe(true);
  });

  it("starts thinking scheduler when entering thinking and cancels when leaving", () => {
    vi.useFakeTimers();
    const controller = createPetRendererController({
      document,
      audioPlayer: { playBase64Audio: vi.fn(), startStream: vi.fn(), appendStreamChunk: vi.fn(), finishStream: vi.fn(), failStream: vi.fn(), cancelStream: vi.fn() }
    });

    // Enter thinking
    controller.handleRuntimeEvent({
      type: "runtime:state-updated",
      state: "thinking",
      moodTag: "focused",
      hint: "在想。"
    });

    // Advance time so thinking scheduler fires at least one insert
    vi.advanceTimersByTime(6000);

    const clipLayer = document.querySelector("#pet-clip-layer");
    const clipId = clipLayer?.getAttribute("data-active-clip");
    // Should have been updated to a thinking clip by the scheduler
    expect(clipId).toMatch(/^thinking_/);

    // Leave thinking -> speaking
    controller.handleRuntimeEvent({
      type: "runtime:state-updated",
      state: "speaking",
      moodTag: "warm",
      hint: "正在说话。"
    });

    // After leaving thinking, no more thinking inserts should fire
    vi.advanceTimersByTime(10000);
    // Clip should be speaking_soft_loop, not a thinking clip
    expect(document.querySelector("#pet-clip-layer")?.getAttribute("data-active-clip")).toBe("speaking_soft_loop");

    vi.useRealTimers();
    controller.dispose();
  });

  it("transitions from speaking to idle after the settle window when runtime sends idle", () => {
    vi.useFakeTimers();
    const controller = createPetRendererController({
      document,
      audioPlayer: { playBase64Audio: vi.fn(), startStream: vi.fn(), appendStreamChunk: vi.fn(), finishStream: vi.fn(), failStream: vi.fn(), cancelStream: vi.fn() }
    });

    // Enter speaking
    controller.handleRuntimeEvent({
      type: "runtime:state-updated",
      state: "speaking",
      moodTag: "warm",
      hint: "正在说话。"
    });

    // Runtime sends idle (speaking done)
    controller.handleRuntimeEvent({
      type: "runtime:state-updated",
      state: "idle",
      moodTag: "calm",
      hint: "说完了。"
    });

    // Immediately after, state should be idle but clip should still be in settle (speaking clip held)
    const shell = document.querySelector("#pet-shell");
    expect(shell?.getAttribute("data-state")).toBe("idle");
    expect(document.querySelector("#pet-clip-layer")?.getAttribute("data-active-clip")).toBe("speaking_soft_loop");

    // After settle window, clip should be idle
    vi.advanceTimersByTime(600);
    expect(document.querySelector("#pet-clip-layer")?.getAttribute("data-active-clip")).toBe("idle_breathe_soft");

    vi.useRealTimers();
    controller.dispose();
  });
});
