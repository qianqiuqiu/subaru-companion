import { BrowserWindow, ipcMain, screen } from "electron";
import { join } from "node:path";

import type {
  RegionCaptureDisplay,
  RegionCaptureOverlayConfig,
  RegionSelectionResult
} from "../shared/regionCapture";

const REGION_CAPTURE_SUBMIT_CHANNEL = "region-capture:submit";
const REGION_CAPTURE_CANCEL_CHANNEL = "region-capture:cancel";

export type RegionCaptureSelectionResult =
  | {
      ok: true;
      selection: RegionSelectionResult;
    }
  | {
      ok: false;
      reason: "cancelled" | "overlay-failed";
    };

export interface RegionCaptureOverlay {
  awaitResult(): Promise<RegionSelectionResult | null>;
  hide(): void | Promise<void>;
  dispose(): void;
}

interface RegionCaptureSessionOptions {
  createOverlay: () => Promise<RegionCaptureOverlay> | RegionCaptureOverlay;
}

interface BrowserWindowOverlayOptions {
  preloadPath: string;
  htmlPath: string;
}

export const createRegionCaptureSession = ({
  createOverlay
}: RegionCaptureSessionOptions) => {
  let activeRequest: Promise<RegionCaptureSelectionResult> | undefined;

  return {
    async requestRegion(): Promise<RegionCaptureSelectionResult> {
      if (activeRequest) {
        return {
          ok: false,
          reason: "overlay-failed"
        };
      }

      activeRequest = (async () => {
        const overlay = await createOverlay();

        try {
          const selection = await overlay.awaitResult();
          if (!selection) {
            return {
              ok: false,
              reason: "cancelled" as const
            };
          }

          return {
            ok: true as const,
            selection
          };
        } catch {
          return {
            ok: false as const,
            reason: "overlay-failed" as const
          };
        } finally {
          await Promise.resolve(overlay.hide());
          overlay.dispose();
          activeRequest = undefined;
        }
      })();

      return activeRequest;
    }
  };
};

const encodeOverlayConfig = (config: RegionCaptureOverlayConfig): string =>
  Buffer.from(JSON.stringify(config), "utf8").toString("base64");

const getOverlayDisplays = (): RegionCaptureDisplay[] =>
  screen.getAllDisplays().map((display) => ({
    id: String(display.id),
    bounds: display.bounds
  }));

export const createBrowserWindowRegionCaptureOverlay = async ({
  preloadPath,
  htmlPath
}: BrowserWindowOverlayOptions): Promise<RegionCaptureOverlay> => {
  const requestId = `region-capture-${Date.now()}-${Math.random().toString(16).slice(2)}`;
  const config = encodeOverlayConfig({
    displays: getOverlayDisplays()
  });
  const overlayWindow = new BrowserWindow({
    x: screen.getAllDisplays().reduce((min, display) => Math.min(min, display.bounds.x), 0),
    y: screen.getAllDisplays().reduce((min, display) => Math.min(min, display.bounds.y), 0),
    width: screen.getAllDisplays().reduce((max, display) => Math.max(max, display.bounds.x + display.bounds.width), 0)
      - screen.getAllDisplays().reduce((min, display) => Math.min(min, display.bounds.x), 0),
    height: screen.getAllDisplays().reduce((max, display) => Math.max(max, display.bounds.y + display.bounds.height), 0)
      - screen.getAllDisplays().reduce((min, display) => Math.min(min, display.bounds.y), 0),
    frame: false,
    transparent: true,
    fullscreenable: false,
    movable: false,
    resizable: false,
    minimizable: false,
    maximizable: false,
    closable: true,
    skipTaskbar: true,
    alwaysOnTop: true,
    focusable: true,
    webPreferences: {
      preload: preloadPath,
      contextIsolation: true,
      nodeIntegration: false,
      additionalArguments: [
        `--region-capture-config=${config}`,
        `--region-capture-request-id=${requestId}`
      ]
    }
  });

  const submitChannel = `${REGION_CAPTURE_SUBMIT_CHANNEL}:${requestId}`;
  const cancelChannel = `${REGION_CAPTURE_CANCEL_CHANNEL}:${requestId}`;
  let settled = false;

  const awaitResult = (): Promise<RegionSelectionResult | null> =>
    new Promise((resolve) => {
      const finish = (result: RegionSelectionResult | null) => {
        if (settled) {
          return;
        }

        settled = true;
        ipcMain.removeAllListeners(submitChannel);
        ipcMain.removeAllListeners(cancelChannel);
        resolve(result);
      };

      ipcMain.once(submitChannel, (_event, selection: RegionSelectionResult) => finish(selection));
      ipcMain.once(cancelChannel, () => finish(null));
      overlayWindow.once("closed", () => finish(null));
    });

  await overlayWindow.loadFile(htmlPath);
  overlayWindow.show();
  overlayWindow.focus();

  return {
    awaitResult,
    hide(): void {
      overlayWindow.hide();
    },
    dispose(): void {
      if (!overlayWindow.isDestroyed()) {
        overlayWindow.close();
      }
    }
  };
};

export const regionCaptureOverlayPaths = (baseDir: string) => ({
  preloadPath: join(baseDir, "regionCapturePreload.js"),
  htmlPath: join(baseDir, "../../renderer-react/region-capture/index.html")
});
