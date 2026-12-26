import { execFile } from "node:child_process";
import { promisify } from "node:util";

import { desktopCapturer, nativeImage, screen } from "electron";

import type { ScreenContextPayload } from "../shared/contracts";

const execFileAsync = promisify(execFile);

export interface RuntimeScreenCaptureRequest {
  captureKind: "manual" | "implicit";
  whitelistActive?: boolean;
  whitelist?: string[];
  captureScreenContext?: (options?: ScreenCaptureOptions) => Promise<ScreenContextPayload>;
  onAppSeen?: (appName: string) => void;
}

export type RuntimeScreenCaptureResult =
  | {
      ok: true;
      payload: ScreenContextPayload;
    }
  | {
      ok: false;
      error: "implicit-capture-blocked" | "screen-capture-failed";
      blockedAppName?: string;
    };

export interface ScreenCaptureRegion {
  displayId: string;
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface ScreenCaptureOptions {
  mode?: "full" | "region";
  region?: ScreenCaptureRegion;
}

interface ScreenCaptureSource {
  display_id?: string;
  thumbnail: {
    crop: (bounds: {
      x: number;
      y: number;
      width: number;
      height: number;
    }) => {
      toPNG: () => Buffer;
    };
    toPNG: () => Buffer;
  };
}

interface ScreenContextDependencies {
  getSources?: typeof desktopCapturer.getSources;
  readActiveWindowContext?: () => Promise<Pick<ScreenContextPayload, "appName" | "windowTitle">>;
  getDisplayById?: (displayId: string) => {
    bounds: {
      x: number;
      y: number;
      width: number;
      height: number;
    };
    scaleFactor: number;
  } | undefined;
}

export const parseActiveWindowOutput = (
  output: string
): Pick<ScreenContextPayload, "appName" | "windowTitle"> => {
  try {
    const parsed = JSON.parse(output.trim()) as {
      processName?: string;
      windowTitle?: string;
    };

    return {
      ...(parsed.processName ? { appName: parsed.processName } : {}),
      ...(parsed.windowTitle ? { windowTitle: parsed.windowTitle } : {})
    };
  } catch {
    return {};
  }
};

const readActiveWindowContext = async (): Promise<Pick<ScreenContextPayload, "appName" | "windowTitle">> => {
  if (process.platform !== "win32") {
    return {};
  }

  const script = `
Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class Win32 {
  [DllImport("user32.dll")]
  public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll", CharSet = CharSet.Unicode)]
  public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);
  [DllImport("user32.dll")]
  public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
}
"@;
$hwnd = [Win32]::GetForegroundWindow();
$builder = New-Object System.Text.StringBuilder 1024;
[void][Win32]::GetWindowText($hwnd, $builder, $builder.Capacity);
$pid = 0;
[void][Win32]::GetWindowThreadProcessId($hwnd, [ref]$pid);
$processName = "";
if ($pid -ne 0) {
  try {
    $processName = (Get-Process -Id $pid).ProcessName;
  } catch {}
}
@{
  processName = $processName;
  windowTitle = $builder.ToString()
} | ConvertTo-Json -Compress
`;

  const { stdout } = await execFileAsync("powershell.exe", [
    "-NoProfile",
    "-Command",
    script
  ]);

  return parseActiveWindowOutput(stdout);
};

const defaultGetDisplayById = (displayId: string) =>
  screen.getAllDisplays().find((display) => String(display.id) === displayId);

const normalizeRegionBounds = (
  region: ScreenCaptureRegion,
  display: {
    bounds: { x: number; y: number; width: number; height: number };
    scaleFactor: number;
  }
) => {
  const left = Math.max(region.x, display.bounds.x);
  const top = Math.max(region.y, display.bounds.y);
  const right = Math.min(region.x + region.width, display.bounds.x + display.bounds.width);
  const bottom = Math.min(region.y + region.height, display.bounds.y + display.bounds.height);

  return {
    x: Math.max(0, Math.round((left - display.bounds.x) * display.scaleFactor)),
    y: Math.max(0, Math.round((top - display.bounds.y) * display.scaleFactor)),
    width: Math.max(1, Math.round((right - left) * display.scaleFactor)),
    height: Math.max(1, Math.round((bottom - top) * display.scaleFactor))
  };
};

export const captureScreenContext = async (
  options: ScreenCaptureOptions = {},
  {
    getSources = desktopCapturer.getSources.bind(desktopCapturer),
    readActiveWindowContext: readContext = readActiveWindowContext,
    getDisplayById = defaultGetDisplayById
  }: ScreenContextDependencies = {}
): Promise<ScreenContextPayload> => {
  const sources = await getSources({
    types: ["screen"],
    fetchWindowIcons: false,
    thumbnailSize: {
      width: 1920,
      height: 1080
    }
  }) as ScreenCaptureSource[];

  const captureMode = options.mode ?? "full";
  const region = options.region;
  const source = captureMode === "region" && region
    ? sources.find((item) => item.display_id === region.displayId)
    : sources[0];
  if (!source) {
    throw new Error("当前没有可用的屏幕源。");
  }

  const activeWindowContext = await readContext().catch(() => ({}));
  const rawPng = captureMode === "region" && region
    ? source.thumbnail.crop(
        normalizeRegionBounds(
          region,
          getDisplayById(region.displayId) ?? {
            bounds: {
              x: 0,
              y: 0,
              width: region.width,
              height: region.height
            },
            scaleFactor: 1
          }
        )
      ).toPNG()
    : source.thumbnail.toPNG();

  // Convert to JPEG at 80% quality to reduce size for VL models
  const image = nativeImage.createFromBuffer(rawPng);
  const imageBuffer = image.toJPEG(80);

  return {
    imageBase64: imageBuffer.toString("base64"),
    mimeType: "image/jpeg",
    capturedAt: Date.now(),
    ...activeWindowContext
  };
};

const isWhitelistedForegroundApp = (
  appName: string | undefined,
  whitelist: string[]
): boolean => whitelist.some((item) => item.trim().toLowerCase() === (appName ?? "").trim().toLowerCase());

export const requestRuntimeScreenCapture = async ({
  captureKind,
  whitelistActive,
  whitelist = [],
  captureScreenContext: capture = captureScreenContext,
  onAppSeen
}: RuntimeScreenCaptureRequest): Promise<RuntimeScreenCaptureResult> => {
  try {
    const payload = await capture();
    if (payload.appName) {
      onAppSeen?.(payload.appName);
    }
    if (
      captureKind === "implicit" &&
      whitelistActive !== false &&
      whitelist.length > 0 &&
      !isWhitelistedForegroundApp(payload.appName, whitelist)
    ) {
      return {
        ok: false,
        error: "implicit-capture-blocked",
        blockedAppName: payload.appName ?? "unknown"
      };
    }

    return {
      ok: true,
      payload
    };
  } catch {
    return {
      ok: false,
      error: "screen-capture-failed"
    };
  }
};
