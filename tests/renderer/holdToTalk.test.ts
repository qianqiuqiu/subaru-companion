// @vitest-environment jsdom

import { beforeEach, describe, expect, it, vi } from "vitest";

import { attachHoldToTalk } from "../../src/renderer/holdToTalk";

class FakeRecognition {
  public continuous = false;

  public interimResults = false;

  public lang = "";

  public onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null =
    null;

  public onerror: ((event: { error: string }) => void) | null = null;

  public onend: (() => void) | null = null;

  public start = vi.fn();

  public stop = vi.fn();
}

describe("attachHoldToTalk", () => {
  const createPointerLikeEvent = (type: string): Event =>
    new MouseEvent(type, { bubbles: true });

  beforeEach(() => {
    document.body.innerHTML = `<button id="record-button" type="button">按住聆听</button>`;
  });

  it("starts listening on pointerdown and finishes on pointerup", () => {
    const button = document.querySelector<HTMLButtonElement>("#record-button");
    const api = {
      startRecording: vi.fn(),
      stopRecording: vi.fn()
    };

    if (!button) {
      throw new Error("button missing");
    }

    attachHoldToTalk({
      button,
      api
    });

    button.dispatchEvent(createPointerLikeEvent("pointerdown"));
    expect(api.startRecording).toHaveBeenCalledOnce();
    expect(button.dataset.active).toBe("true");

    button.dispatchEvent(createPointerLikeEvent("pointerup"));
    expect(api.stopRecording).toHaveBeenCalledOnce();
    expect(button.dataset.active).toBe("false");
  });

  it("stops speech recognition on release and submits transcript only once", () => {
    const button = document.querySelector<HTMLButtonElement>("#record-button");
    const recognition = new FakeRecognition();
    const api = {
      startRecording: vi.fn(),
      stopRecording: vi.fn()
    };

    if (!button) {
      throw new Error("button missing");
    }

    attachHoldToTalk({
      button,
      api,
      recognition
    });

    button.dispatchEvent(createPointerLikeEvent("pointerdown"));
    button.dispatchEvent(createPointerLikeEvent("pointerup"));

    expect(recognition.start).toHaveBeenCalledOnce();
    expect(recognition.stop).toHaveBeenCalledOnce();
    expect(api.stopRecording).not.toHaveBeenCalled();

    recognition.onresult?.({
      results: [[{ transcript: "晚上好" }]]
    });
    recognition.onend?.();

    expect(api.stopRecording).toHaveBeenCalledTimes(1);
    expect(api.stopRecording).toHaveBeenCalledWith({ transcript: "晚上好" });
    expect(button.dataset.active).toBe("false");
  });

  it("submits captured audio bytes when a microphone recorder is attached", async () => {
    vi.useFakeTimers();
    const button = document.querySelector<HTMLButtonElement>("#record-button");
    const api = {
      startRecording: vi.fn(),
      stopRecording: vi.fn()
    };
    const captureDevice = {
      start: vi.fn(async () => undefined),
      stop: vi.fn(async () => ({
        audioBytes: Uint8Array.from([1, 2, 3]),
        audioMimeType: "audio/webm"
      }))
    };

    if (!button) {
      throw new Error("button missing");
    }

    attachHoldToTalk({
      button,
      api,
      captureDevice
    });

    button.dispatchEvent(createPointerLikeEvent("pointerdown"));
    await Promise.resolve();
    button.dispatchEvent(createPointerLikeEvent("pointerup"));
    vi.advanceTimersByTime(600);
    await Promise.resolve();

    expect(captureDevice.start).toHaveBeenCalledOnce();
    expect(captureDevice.stop).toHaveBeenCalledOnce();
    expect(api.stopRecording).toHaveBeenCalledWith({
      audioBytes: Uint8Array.from([1, 2, 3]),
      audioMimeType: "audio/webm"
    });
    vi.useRealTimers();
  });

  it("waits for the capture device to become ready before finalizing a quick release", async () => {
    vi.useFakeTimers();
    const button = document.querySelector<HTMLButtonElement>("#record-button");
    const api = {
      startRecording: vi.fn(),
      stopRecording: vi.fn()
    };
    let resolveStart: (() => void) | undefined;
    const captureDevice = {
      start: vi.fn(() => new Promise<void>((resolve) => {
        resolveStart = resolve;
      })),
      stop: vi.fn(async () => ({
        audioBytes: Uint8Array.from([4, 5, 6]),
        audioMimeType: "audio/webm"
      }))
    };

    if (!button) {
      throw new Error("button missing");
    }

    attachHoldToTalk({
      button,
      api,
      captureDevice
    });

    button.dispatchEvent(createPointerLikeEvent("pointerdown"));
    button.dispatchEvent(createPointerLikeEvent("pointerup"));
    expect(captureDevice.stop).not.toHaveBeenCalled();

    resolveStart?.();
    await Promise.resolve();
    vi.advanceTimersByTime(600);
    await Promise.resolve();

    expect(captureDevice.stop).toHaveBeenCalledOnce();
    expect(api.stopRecording).toHaveBeenCalledWith({
      audioBytes: Uint8Array.from([4, 5, 6]),
      audioMimeType: "audio/webm"
    });
    vi.useRealTimers();
  });

  it("keeps a short release buffer before stopping the capture device", async () => {
    vi.useFakeTimers();
    const button = document.querySelector<HTMLButtonElement>("#record-button");
    const api = {
      startRecording: vi.fn(),
      stopRecording: vi.fn()
    };
    const captureDevice = {
      start: vi.fn(async () => undefined),
      stop: vi.fn(async () => ({
        audioBytes: Uint8Array.from([7, 8, 9]),
        audioMimeType: "audio/webm"
      }))
    };

    if (!button) {
      throw new Error("button missing");
    }

    attachHoldToTalk({
      button,
      api,
      captureDevice
    });

    button.dispatchEvent(createPointerLikeEvent("pointerdown"));
    await Promise.resolve();
    button.dispatchEvent(createPointerLikeEvent("pointerup"));

    vi.advanceTimersByTime(200);
    expect(captureDevice.stop).not.toHaveBeenCalled();

    vi.advanceTimersByTime(400);
    await Promise.resolve();
    expect(captureDevice.stop).toHaveBeenCalledOnce();
    vi.useRealTimers();
  });
});
