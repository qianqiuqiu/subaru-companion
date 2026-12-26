import type { ScreenContextPayload } from "./contracts";

export interface RegionSelectionResult {
  displayId: string;
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface RegionCaptureDisplay {
  id: string;
  bounds: {
    x: number;
    y: number;
    width: number;
    height: number;
  };
}

export interface RegionCaptureOverlayConfig {
  displays: RegionCaptureDisplay[];
}

export type RegionCaptureRequestResult =
  | {
      ok: true;
      payload: ScreenContextPayload;
    }
  | {
      ok: false;
      reason: "cancelled" | "forbidden" | "overlay-failed" | "capture-failed";
    };
