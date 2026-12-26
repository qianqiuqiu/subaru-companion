import { describe, expect, it } from "vitest";
import {
  PRESENTATION_CLIPS,
  resolvePresentationClip
} from "../../../src/renderer/presentation/clipManifest";

describe("clip manifest", () => {
  it("declares the five v1 clips with loop metadata", () => {
    expect(PRESENTATION_CLIPS.idle_breathe_soft.loop).toBe(true);
    expect(PRESENTATION_CLIPS.speaking_soft_loop.category).toBe("speaking");
  });

  it("falls back to a safe clip when a requested clip is unavailable", () => {
    expect(resolvePresentationClip("idle_blink_glance", { idle_blink_glance: false })).toBe("idle_breathe_soft");
  });

  it("falls back when clip is absent from availability map", () => {
    expect(resolvePresentationClip("attention_ready", {})).toBe("idle_breathe_soft");
  });

  it("falls back for each non-default clip when unavailable", () => {
    expect(resolvePresentationClip("speaking_soft_loop", { speaking_soft_loop: false })).toBe("idle_breathe_soft");
    expect(resolvePresentationClip("thinking_soft", { thinking_soft: false })).toBe("idle_breathe_soft");
    expect(resolvePresentationClip("attention_ready", { attention_ready: false })).toBe("idle_breathe_soft");
  });
});
