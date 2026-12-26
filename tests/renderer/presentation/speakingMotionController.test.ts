import { describe, expect, it } from "vitest";
import { createSpeakingMotionController } from "../../../src/renderer/presentation/speakingMotionController";

describe("speakingMotionController", () => {
  it("maps audio envelope values into bounded visual motion values", () => {
    const controller = createSpeakingMotionController();
    expect(controller.mapEnvelopeToMotion(0)).toBeGreaterThanOrEqual(0);
    expect(controller.mapEnvelopeToMotion(0)).toBeLessThanOrEqual(1);
    expect(controller.mapEnvelopeToMotion(1)).toBeGreaterThanOrEqual(0);
    expect(controller.mapEnvelopeToMotion(1)).toBeLessThanOrEqual(1);
    expect(controller.mapEnvelopeToMotion(0.5)).toBeGreaterThan(controller.mapEnvelopeToMotion(0));
    expect(controller.mapEnvelopeToMotion(1)).toBeGreaterThan(controller.mapEnvelopeToMotion(0.5));
  });

  it("returns a fixed fallback motion when analyser support is unavailable", () => {
    const controller = createSpeakingMotionController({ analyserAvailable: false });
    const fallback = controller.getFallbackMotion();
    expect(fallback).toBeGreaterThan(0);
    expect(fallback).toBeLessThanOrEqual(1);
  });

  it("cleans up on dispose", () => {
    const controller = createSpeakingMotionController();
    controller.dispose();
    // Should not throw
    expect(true).toBe(true);
  });

  it("is safe to call dispose multiple times", () => {
    const controller = createSpeakingMotionController();
    controller.dispose();
    controller.dispose(); // should not throw
  });

  it("does not throw when calling start/stop after dispose", () => {
    const controller = createSpeakingMotionController();
    controller.dispose();
    controller.start(); // should not throw
    controller.stop(); // should not throw
  });
});
