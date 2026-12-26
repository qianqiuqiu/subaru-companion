import type { DesktopCompanionApi } from "../shared/ipc";
import type {
  RegionCaptureOverlayConfig,
  RegionSelectionResult,
} from "../shared/regionCapture";

declare global {
  interface Window {
    desktopCompanion: DesktopCompanionApi;
    webkitAudioContext?: typeof AudioContext;
    regionCapture: {
      config: RegionCaptureOverlayConfig;
      submit(selection: RegionSelectionResult): void;
      cancel(): void;
    };
  }
}
