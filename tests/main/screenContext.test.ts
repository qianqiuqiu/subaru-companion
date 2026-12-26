import { describe, expect, it, vi } from "vitest";

vi.mock("electron", () => ({
  desktopCapturer: { getSources: vi.fn() },
  screen: { getAllDisplays: vi.fn(() => []) },
  nativeImage: {
    createFromBuffer: vi.fn((buf: Buffer) => ({
      toJPEG: (_quality: number) => buf
    }))
  }
}));

import {
  captureScreenContext,
  parseActiveWindowOutput,
  requestRuntimeScreenCapture
} from "../../src/main/screenContext";

describe("parseActiveWindowOutput", () => {
  it("extracts process and window title from the PowerShell response", () => {
    const result = parseActiveWindowOutput('{"processName":"Code","windowTitle":"awa-subaru-companion"}');

    expect(result).toEqual({
      appName: "Code",
      windowTitle: "awa-subaru-companion"
    });
  });

  it("falls back to an empty context when the output is invalid", () => {
    expect(parseActiveWindowOutput("not-json")).toEqual({});
  });
});

describe("requestRuntimeScreenCapture", () => {
  it("allows manual capture regardless of whitelist", async () => {
    const capture = vi.fn(async () => ({
      imageBase64: "manual-image",
      mimeType: "image/png",
      appName: "BankApp",
      windowTitle: "Account",
      capturedAt: 1
    }));

    const result = await requestRuntimeScreenCapture({
      captureKind: "manual",
      whitelist: ["Code"],
      captureScreenContext: capture
    });

    expect(result).toEqual({
      ok: true,
      payload: {
        imageBase64: "manual-image",
        mimeType: "image/png",
        appName: "BankApp",
        windowTitle: "Account",
        capturedAt: 1
      }
    });
    expect(capture).toHaveBeenCalledOnce();
  });

  it("blocks implicit capture when the foreground app is not whitelisted", async () => {
    const capture = vi.fn(async () => ({
      imageBase64: "implicit-image",
      mimeType: "image/png",
      appName: "BankApp",
      windowTitle: "Account",
      capturedAt: 1
    }));

    const result = await requestRuntimeScreenCapture({
      captureKind: "implicit",
      whitelist: ["Code"],
      captureScreenContext: capture
    });

    expect(result).toEqual({
      ok: false,
      error: "implicit-capture-blocked",
      blockedAppName: "BankApp"
    });
    expect(capture).toHaveBeenCalledOnce();
  });

  it("returns payload for implicit capture when the foreground app is whitelisted", async () => {
    const capture = vi.fn(async () => ({
      imageBase64: "implicit-image",
      mimeType: "image/png",
      appName: "Code",
      windowTitle: "main.ts",
      capturedAt: 1
    }));

    const result = await requestRuntimeScreenCapture({
      captureKind: "implicit",
      whitelist: ["Code"],
      captureScreenContext: capture
    });

    expect(result).toEqual({
      ok: true,
      payload: {
        imageBase64: "implicit-image",
        mimeType: "image/png",
        appName: "Code",
        windowTitle: "main.ts",
        capturedAt: 1
      }
    });
  });
});

describe("requestRuntimeScreenCapture with whitelistActive", () => {
  it("skips whitelist check when whitelistActive is false", async () => {
    const capture = vi.fn(async () => ({
      imageBase64: "img", mimeType: "image/png",
      appName: "BankApp", windowTitle: "Account", capturedAt: 1
    }));

    const result = await requestRuntimeScreenCapture({
      captureKind: "implicit",
      whitelistActive: false,
      whitelist: ["Code"],
      captureScreenContext: capture
    });

    expect(result).toMatchObject({ ok: true });
  });

  it("skips whitelist check when whitelistActive is true but whitelist is empty", async () => {
    const capture = vi.fn(async () => ({
      imageBase64: "img", mimeType: "image/png",
      appName: "BankApp", windowTitle: "Account", capturedAt: 1
    }));

    const result = await requestRuntimeScreenCapture({
      captureKind: "implicit",
      whitelistActive: true,
      whitelist: [],
      captureScreenContext: capture
    });

    expect(result).toMatchObject({ ok: true });
  });

  it("blocks when whitelistActive is true and app not in whitelist", async () => {
    const capture = vi.fn(async () => ({
      imageBase64: "img", mimeType: "image/png",
      appName: "BankApp", windowTitle: "Account", capturedAt: 1
    }));

    const result = await requestRuntimeScreenCapture({
      captureKind: "implicit",
      whitelistActive: true,
      whitelist: ["Code"],
      captureScreenContext: capture
    });

    expect(result).toMatchObject({ ok: false, error: "implicit-capture-blocked" });
  });

  it("returns blocked appName in result", async () => {
    const capture = vi.fn(async () => ({
      imageBase64: "img", mimeType: "image/png",
      appName: "BankApp", windowTitle: "Account", capturedAt: 1
    }));

    const result = await requestRuntimeScreenCapture({
      captureKind: "implicit",
      whitelistActive: true,
      whitelist: ["Code"],
      captureScreenContext: capture
    });

    expect(result).toEqual({
      ok: false,
      error: "implicit-capture-blocked",
      blockedAppName: "BankApp"
    });
  });

  it("allows manual capture even when whitelistActive is true", async () => {
    const capture = vi.fn(async () => ({
      imageBase64: "img", mimeType: "image/png",
      appName: "BankApp", windowTitle: "Account", capturedAt: 1
    }));

    const result = await requestRuntimeScreenCapture({
      captureKind: "manual",
      whitelistActive: true,
      whitelist: ["Code"],
      captureScreenContext: capture
    });

    expect(result).toMatchObject({ ok: true });
  });

  it("calls onAppSeen callback with captured appName", async () => {
    const onAppSeen = vi.fn();
    const capture = vi.fn(async () => ({
      imageBase64: "img", mimeType: "image/png",
      appName: "Code", windowTitle: "main.ts", capturedAt: 1
    }));

    await requestRuntimeScreenCapture({
      captureKind: "implicit",
      whitelistActive: false,
      whitelist: [],
      captureScreenContext: capture,
      onAppSeen
    });

    expect(onAppSeen).toHaveBeenCalledWith("Code");
  });
});

describe("captureScreenContext", () => {
  it("crops the selected display region before encoding the screenshot", async () => {
    const crop = vi.fn(() => ({
      toPNG: () => Buffer.from("cropped-image")
    }));
    const getSources = vi.fn(async () => ([
      {
        display_id: "display-1",
        thumbnail: {
          crop
        }
      }
    ]));

    const payload = await captureScreenContext(
      {
        mode: "region",
        region: {
          displayId: "display-1",
          x: 10,
          y: 20,
          width: 100,
          height: 80
        }
      },
      {
        getSources,
        readActiveWindowContext: async () => ({
          appName: "Code",
          windowTitle: "main.ts"
        }),
        getDisplayById: () => ({
          bounds: {
            x: 0,
            y: 0,
            width: 1280,
            height: 720
          },
          scaleFactor: 1
        })
      }
    );

    expect(crop).toHaveBeenCalledWith({
      x: 10,
      y: 20,
      width: 100,
      height: 80
    });
    expect(payload).toMatchObject({
      mimeType: "image/jpeg",
      appName: "Code",
      windowTitle: "main.ts"
    });
  });
});
