// @vitest-environment jsdom

import { describe, expect, it, vi } from "vitest";

import { createMicrophoneCaptureDevice } from "../../src/renderer/microphoneCapture";

class FakeTrack {
  public stop = vi.fn();
}

class FakeRecorder extends EventTarget {
  public state: "inactive" | "recording" = "inactive";

  public readonly mimeType = "audio/webm";

  public start = vi.fn(() => {
    this.state = "recording";
  });

  public stop = vi.fn(() => {
    this.state = "inactive";
    const dataEvent = new Event("dataavailable") as Event & { data: Uint8Array };
    dataEvent.data = Uint8Array.from([1, 2, 3]);
    this.dispatchEvent(dataEvent);
    this.dispatchEvent(new Event("stop"));
  });
}

describe("createMicrophoneCaptureDevice", () => {
  it("returns encoded audio bytes after the recorder stops", async () => {
    const track = new FakeTrack();
    const recorder = new FakeRecorder();
    const getUserMedia = vi.fn(async () => ({
      getTracks: () => [track]
    }));

    const device = createMicrophoneCaptureDevice({
      getUserMedia,
      createMediaRecorder: () => recorder
    });

    await device.start();
    const result = await device.stop();

    expect(getUserMedia).toHaveBeenCalledOnce();
    expect(recorder.start).toHaveBeenCalledOnce();
    expect(result).toMatchObject({
      audioBytes: Uint8Array.from([1, 2, 3]),
      audioMimeType: "audio/webm"
    });
    expect(track.stop).toHaveBeenCalled();
  });

  it("returns an empty payload when stop is called after finalization", async () => {
    const track = new FakeTrack();
    const recorder = new FakeRecorder();
    const device = createMicrophoneCaptureDevice({
      getUserMedia: vi.fn(async () => ({
        getTracks: () => [track]
      })),
      createMediaRecorder: () => recorder
    });

    await device.start();
    const first = await device.stop();
    const second = await device.stop();

    expect(first.audioBytes).toEqual(Uint8Array.from([1, 2, 3]));
    expect(second).toEqual({});
    expect(track.stop).toHaveBeenCalledTimes(1);
  });
});
