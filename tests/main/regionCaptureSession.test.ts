import { describe, expect, it, vi } from "vitest";

import {
  createRegionCaptureSession,
  type RegionCaptureOverlay,
  type RegionSelectionResult
} from "../../src/main/regionCaptureSession";

const createOverlay = (
  selection: Promise<RegionSelectionResult | null>
): RegionCaptureOverlay => ({
  awaitResult: vi.fn(() => selection),
  hide: vi.fn(),
  dispose: vi.fn()
});

describe("createRegionCaptureSession", () => {
  it("returns a cancelled result when the overlay resolves without a selection", async () => {
    const session = createRegionCaptureSession({
      createOverlay: async () => createOverlay(Promise.resolve(null))
    });

    await expect(session.requestRegion()).resolves.toEqual({
      ok: false,
      reason: "cancelled"
    });
  });

  it("prevents multiple active region capture overlays", async () => {
    let resolveSelection: ((value: RegionSelectionResult | null) => void) | undefined;
    const selection = new Promise<RegionSelectionResult | null>((resolve) => {
      resolveSelection = resolve;
    });

    const session = createRegionCaptureSession({
      createOverlay: async () => createOverlay(selection)
    });

    const firstRequest = session.requestRegion();
    await expect(session.requestRegion()).resolves.toEqual({
      ok: false,
      reason: "overlay-failed"
    });

    resolveSelection?.({
      displayId: "display-1",
      x: 10,
      y: 20,
      width: 100,
      height: 80
    });

    await expect(firstRequest).resolves.toEqual({
      ok: true,
      selection: {
        displayId: "display-1",
        x: 10,
        y: 20,
        width: 100,
        height: 80
      }
    });
  });
});
