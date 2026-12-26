import { contextBridge, ipcRenderer } from "electron";

import type {
  RegionCaptureOverlayConfig,
  RegionSelectionResult
} from "../shared/regionCapture";

const readOverlayConfig = (): RegionCaptureOverlayConfig => {
  const encoded = process.argv.find((item) => item.startsWith("--region-capture-config="))
    ?.slice("--region-capture-config=".length);

  if (!encoded) {
    return {
      displays: []
    };
  }

  try {
    return JSON.parse(Buffer.from(encoded, "base64").toString("utf8")) as RegionCaptureOverlayConfig;
  } catch {
    return {
      displays: []
    };
  }
};

const requestId = process.argv.find((item) => item.startsWith("--region-capture-request-id="))
  ?.slice("--region-capture-request-id=".length);

contextBridge.exposeInMainWorld("regionCapture", {
  config: readOverlayConfig(),
  submit(selection: RegionSelectionResult): void {
    if (!requestId) {
      return;
    }

    ipcRenderer.send(`region-capture:submit:${requestId}`, selection);
  },
  cancel(): void {
    if (!requestId) {
      return;
    }

    ipcRenderer.send(`region-capture:cancel:${requestId}`);
  }
});
