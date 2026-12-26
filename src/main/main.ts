import { app, BrowserWindow, globalShortcut, ipcMain, Menu, Tray, nativeImage } from "electron";
import { join } from "node:path";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";

import { AgentProcessController } from "./agentProcessController";
import { ProactiveScheduler } from "./proactiveScheduler";

import { createInputPolicyStore } from "./inputPolicyStore";
import {
  createBrowserWindowRegionCaptureOverlay,
  createRegionCaptureSession,
  regionCaptureOverlayPaths
} from "./regionCaptureSession";
import { captureScreenContext, requestRuntimeScreenCapture } from "./screenContext";
import {
  getOnboardingSnapshot,
  DEFAULT_SHORTCUT_SETTINGS,
  loadUserSettings,
  resetOnboardingState,
  resolveOpenAiApiKeyPatch,
  resolveStartupSettingsNeeded,
  saveUserSettings,
  touchRecentApp,
  type UserSettingsPatch
} from "./userSettings";
import type { UserSettings } from "./userSettings";
import {
  MAIN_OPEN_ONBOARDING,
  RUNTIME_EVENT_CHANNEL,
  UI_CAPTURE_SCREEN_CONTEXT,
  UI_GET_INPUT_POLICY,
  UI_GET_ONBOARDING_STATE,
  UI_GET_SETTINGS,
  UI_REQUEST_REGION_SCREEN_CAPTURE,
  UI_RESET_ONBOARDING,
  UI_UPDATE_INPUT_POLICY,
  UI_UPDATE_ONBOARDING_STATE,
  UI_UPDATE_SETTINGS,
  UI_SUBMIT_CONTEXT,
  UI_START_RECORDING,
  UI_STOP_RECORDING,
  UI_SUBMIT_TEXT,
  UI_GET_TTS_SETTINGS,
  UI_UPDATE_TTS_SETTINGS,
  UI_TTS_HEALTH_CHECK,
  UI_TTS_AUDITION,
  UI_OPEN_SETTINGS,
  UI_LIST_MODELS,
  UI_GET_SHORTCUTS,
  UI_UPDATE_SHORTCUTS,
  UI_GET_ASR_SETTINGS,
  UI_UPDATE_ASR_SETTINGS,
  UI_LIST_ASR_MODELS,
  UI_SET_IGNORE_MOUSE,
  UI_MOVE_WINDOW,
  MAIN_SCREEN_CAPTURE_BLOCKED,
  MAIN_TRIGGER_SCREEN_CAPTURE,
  MAIN_TRIGGER_REGION_CAPTURE,
  MAIN_TRIGGER_VOICE_INPUT,
  UI_TTS_DEPENDENCY_CHECK,
  UI_OPEN_MEMORY_DASHBOARD,
  type DesktopSettings,
  type DesktopSettingsPatch,
  type OnboardingStateUpdate,
  type RuntimeEventPayload
} from "../shared/ipc";
import type { AgentInputMessage, AgentOutputMessage } from "../shared/agentProtocol";
import type { ContextEvent, OnboardingSnapshot, ShortcutSettings, TtsSettings, TtsHealthCheckResult, TtsDependencyCheckResult, AsrSettings, ListModelsRequest, ListModelsResult } from "../shared/contracts";
import type { RegionCaptureRequestResult } from "../shared/regionCapture";

const isTestMode = process.argv.includes("--test-mode");
// Default to false in packaged mode (user has no way to set env vars).
// In dev mode, LOCAL_TTS_ENABLED defaults to true unless explicitly set to "false".
const isLocalTtsEnabled = app.isPackaged
  ? process.env.LOCAL_TTS_ENABLED === "true"
  : process.env.LOCAL_TTS_ENABLED !== "false";

if (isTestMode) {
  app.commandLine.appendSwitch("remote-debugging-port", "9229");
}

// In packaged mode, use a distinct app name so userData lives at
// "~/Library/Application Support/Awa Subaru/" instead of sharing the
// dev-mode "awa-subaru-companion" directory.  This ensures new installs
// start with a clean slate and never pick up developer settings.
if (app.isPackaged) {
  app.name = "Awa Subaru";
}

let mainWindow: BrowserWindow | undefined;
let settingsWindow: BrowserWindow | undefined;
let tray: Tray | undefined;
let runtimeController: AgentProcessController | undefined;
let proactiveScheduler: ProactiveScheduler | undefined;
let isQuitting = false;
let turnCounter = 0;
const runtimeDataDirectory = join(app.getPath("userData"), "runtime-data");
let persistedSettings = loadUserSettings(runtimeDataDirectory);
const inputPolicyStore = createInputPolicyStore(runtimeDataDirectory);

const DEFAULT_TTS_SETTINGS: TtsSettings = {
  ttsProvider: isLocalTtsEnabled ? "qwen_local" : "qwen_realtime",
  ttsStreamingEnabled: true,
  ttsFallbackEnabled: false,
  ttsTargetModel: "qwen3-tts-12hz-1.7b",
  ttsLocalWsUrl: "ws://127.0.0.1:9100",
  ttsLocalProfile: "base_cn16",
  ttsLocalModelPath: ""
};

const ttsSettingsPath = (): string => join(runtimeDataDirectory, "tts-settings.json");

const loadTtsSettings = (): TtsSettings => {
  try {
    const raw = JSON.parse(readFileSync(ttsSettingsPath(), "utf8")) as Partial<TtsSettings>;
    return { ...DEFAULT_TTS_SETTINGS, ...raw };
  } catch {
    return { ...DEFAULT_TTS_SETTINGS };
  }
};

const saveTtsSettings = (patch: Partial<TtsSettings>): TtsSettings => {
  const merged: TtsSettings = { ...loadTtsSettings(), ...patch };
  mkdirSync(runtimeDataDirectory, { recursive: true });
  writeFileSync(ttsSettingsPath(), JSON.stringify(merged, null, 2), "utf8");
  return merged;
};

const DEFAULT_ASR_SETTINGS: AsrSettings = {
  asrProvider: "dashscope",
  asrModel: "paraformer-realtime-v2",
};

const asrSettingsPath = (): string => join(runtimeDataDirectory, "asr-settings.json");

const loadAsrSettings = (): AsrSettings => {
  try {
    const raw = JSON.parse(readFileSync(asrSettingsPath(), "utf8")) as Partial<AsrSettings>;
    return { ...DEFAULT_ASR_SETTINGS, ...raw };
  } catch {
    return { ...DEFAULT_ASR_SETTINGS };
  }
};

const saveAsrSettings = (patch: Partial<AsrSettings>): AsrSettings => {
  const merged: AsrSettings = { ...loadAsrSettings(), ...patch };
  mkdirSync(runtimeDataDirectory, { recursive: true });
  writeFileSync(asrSettingsPath(), JSON.stringify(merged, null, 2), "utf8");
  return merged;
};

const resolveEffectiveOpenAiApiKey = (settings: UserSettings, env: NodeJS.ProcessEnv): string | undefined =>
  settings.openaiApiKey?.trim() || env.OPENAI_API_KEY?.trim();

async function fetchAvailableModels(req: ListModelsRequest): Promise<ListModelsResult> {
  const { net } = await import("electron");
  const timeout = 15_000;

  const jsonGet = (url: string, headers: Record<string, string>): Promise<unknown> =>
    new Promise((resolve, reject) => {
      const request = net.request({ url, method: "GET" });
      for (const [k, v] of Object.entries(headers)) request.setHeader(k, v);
      let body = "";
      const timer = setTimeout(() => { request.abort(); reject(new Error("timeout")); }, timeout);
      request.on("response", (res) => {
        res.on("data", (chunk) => { body += chunk.toString(); });
        res.on("end", () => {
          clearTimeout(timer);
          try { resolve(JSON.parse(body)); } catch { reject(new Error("Invalid JSON")); }
        });
      });
      request.on("error", (err) => { clearTimeout(timer); reject(err); });
      request.end();
    });

  try {
    if (req.backendType === "anthropic") {
      if (req.awsAccessKey && req.awsSecretKey) {
        // Bedrock — use the ListFoundationModels API via AWS SigV4
        // This is complex to sign manually; instead, list well-known Anthropic Bedrock model IDs
        return {
          ok: true,
          models: [
            "us.anthropic.claude-opus-4-0-20250514-v1:0",
            "us.anthropic.claude-sonnet-4-6-20250514-v1:0",
            "us.anthropic.claude-sonnet-4-20250514-v1:0",
            "us.anthropic.claude-haiku-4-5-20251001-v1:0",
            "anthropic.claude-3-5-sonnet-20241022-v2:0",
            "anthropic.claude-3-5-haiku-20241022-v1:0",
          ],
        };
      }
      // Direct Anthropic API
      const key = req.apiKey;
      if (!key) return { ok: false, models: [], error: "缺少 API Key" };
      const data = await jsonGet("https://api.anthropic.com/v1/models?limit=100", {
        "x-api-key": key,
        "anthropic-version": "2023-06-01",
      }) as { data?: { id: string }[] };
      const models = (data.data ?? []).map((m) => m.id).sort();
      return { ok: true, models };
    }

    if (req.backendType === "self_hosted" || req.backendType === "openai") {
      const baseUrl = (req.baseUrl || "https://api.openai.com/v1").replace(/\/+$/, "");
      const key = req.apiKey ?? "";
      const headers: Record<string, string> = {};
      if (key) headers["Authorization"] = `Bearer ${key}`;
      const data = await jsonGet(`${baseUrl}/models`, headers) as { data?: { id: string }[] };
      const models = (data.data ?? []).map((m) => m.id).sort();
      if (models.length === 0) return { ok: false, models: [], error: "未获取到模型列表" };
      return { ok: true, models };
    }

    return { ok: false, models: [], error: `不支持的后端类型: ${req.backendType}` };
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    return { ok: false, models: [], error: msg };
  }
}

const toDesktopSettings = (settings: UserSettings): DesktopSettings => ({
  episode_idle_split_hours: settings.episodeIdleSplitHours,
  screen_whitelist: settings.screenWhitelist,
  recent_foreground_apps: settings.recentForegroundApps,
  inference_backend: settings.inference.inferenceBackend,
  openai_api_key: settings.inference.openaiApiKey ?? settings.openaiApiKey ?? "",
  openai_base_url: settings.inference.openaiBaseUrl ?? "",
  openai_model: settings.inference.openaiModel ?? "",
  anthropic_api_key: settings.inference.anthropicApiKey ?? "",
  anthropic_model: settings.inference.anthropicModel ?? "",
  aws_access_key: settings.inference.awsAccessKey ?? "",
  aws_secret_key: settings.inference.awsSecretKey ?? "",
  aws_region: settings.inference.awsRegion ?? "",
  self_hosted_base_url: settings.inference.selfHostedBaseUrl,
  self_hosted_model: settings.inference.selfHostedModel,
  self_hosted_api_key: settings.inference.selfHostedApiKey ?? "",
  shortcuts: settings.shortcuts
});

const defaultEpisodeIdleSplitHours = Number.parseFloat(
  process.env.AWA_SUBARU_EPISODE_IDLE_SPLIT_HOURS ?? `${persistedSettings.episodeIdleSplitHours}`
);

if (
  !persistedSettings.screenWhitelist.length &&
  process.env.AWA_SUBARU_SCREEN_CAPTURE_WHITELIST
) {
  const seeded = (process.env.AWA_SUBARU_SCREEN_CAPTURE_WHITELIST)
    .split(",").map((s) => s.trim()).filter((s) => s.length > 0);
  if (seeded.length > 0) {
    persistedSettings = saveUserSettings(runtimeDataDirectory, {
      screenWhitelist: seeded
    });
  }
}
const regionCaptureSession = createRegionCaptureSession({
  createOverlay: () => createBrowserWindowRegionCaptureOverlay(regionCaptureOverlayPaths(__dirname))
});

const createTrayIcon = () => {
  // Small speech-meter glyph in Electron's BGRA bitmap format.
  const pixels = Buffer.alloc(32 * 32 * 4);
  [10, 20, 14, 24, 10].forEach((height, bar) => {
    for (let y = 16 - height / 2; y < 16 + height / 2; y++) {
      for (let x = 2 + bar * 6; x < 6 + bar * 6; x++) {
        pixels.writeUInt32LE(0xffe97950, (y * 32 + x) * 4);
      }
    }
  });
  const img = nativeImage.createFromBitmap(pixels, { width: 32, height: 32 });
  return process.platform === "darwin" ? img.resize({ width: 18, height: 18 }) : img;
};

const createWindow = async (): Promise<BrowserWindow> => {
  const window = new BrowserWindow({
    width: isTestMode ? 800 : 200,
    height: isTestMode ? 600 : 245,
    transparent: !isTestMode,
    frame: isTestMode,
    hasShadow: isTestMode,
    resizable: isTestMode,
    alwaysOnTop: !isTestMode,
    skipTaskbar: false,
    backgroundColor: isTestMode ? "#ffffff" : "#00000000",
    webPreferences: {
      preload: join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false
    }
  });

  window.setMenuBarVisibility(false);
  window.setAlwaysOnTop(true, "floating");
  if (!isTestMode) {
    window.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
  }
  await window.loadFile(join(__dirname, "../../renderer-react/main-window/index.html"));
  window.on("close", (event) => {
    if (!isQuitting) {
      event.preventDefault();
      window.hide();
    }
  });

  return window;
};

const createSettingsWindow = async (): Promise<BrowserWindow> => {
  const window = new BrowserWindow({
    width: 680,
    height: 480,
    minWidth: 560,
    minHeight: 380,
    transparent: false,
    frame: true,
    resizable: true,
    alwaysOnTop: false,
    skipTaskbar: false,
    title: "设置 · Awa Subaru Companion",
    webPreferences: {
      preload: join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false
    }
  });

  window.setMenuBarVisibility(false);
  await window.loadFile(join(__dirname, "../../renderer-react/settings-window/index.html"));
  window.on("closed", () => {
    settingsWindow = undefined;
  });

  return window;
};

const openOrFocusSettingsWindow = (): void => {
  if (settingsWindow && !settingsWindow.isDestroyed()) {
    settingsWindow.show();
    settingsWindow.focus();
  } else {
    void createSettingsWindow().then((win) => {
      settingsWindow = win;
    });
  }
};

const forwardRuntimeEvent = (event: RuntimeEventPayload): void => {
  mainWindow?.webContents.send(RUNTIME_EVENT_CHANNEL, event);
};

const sendRuntimeCommand = (command: AgentInputMessage): void => {
  runtimeController?.send(command);
};

const handleToolRequest = async (
  request: Extract<AgentOutputMessage, { type: "tool_request" }>
): Promise<void> => {
  if (request.toolName !== "capture_screen") {
    return;
  }

  const policy = inputPolicyStore.getResolvedPolicy();
  const result = await requestRuntimeScreenCapture({
    captureKind: request.implicit ? "implicit" : "manual",
    whitelistActive: policy.whitelistActive,
    whitelist: persistedSettings.screenWhitelist,
    onAppSeen: (appName) => {
      persistedSettings = saveUserSettings(runtimeDataDirectory, {
        recentForegroundApps: touchRecentApp(persistedSettings.recentForegroundApps, appName)
      });
    }
  });

  if (!result.ok && result.error === "implicit-capture-blocked" && result.blockedAppName) {
    mainWindow?.webContents.send(MAIN_SCREEN_CAPTURE_BLOCKED, {
      appName: result.blockedAppName,
      timestamp: Date.now()
    });
  }

  sendRuntimeCommand(
    result.ok
      ? {
          type: "submit_tool_result",
          sessionId: "default-session",
          turnId: request.turnId,
          toolName: "capture_screen",
          payload: result.payload
        }
      : {
          type: "submit_tool_result",
          sessionId: "default-session",
          turnId: request.turnId,
          toolName: "capture_screen",
          error: result.error
        }
  );
};

const createTurnId = (): string => {
  turnCounter += 1;
  return `turn-${Date.now()}-${turnCounter}`;
};

const createSubmitContextCommand = (events: ContextEvent[], audioInput?: {
  audioBase64: string;
  mimeType?: string;
}): AgentInputMessage => ({
  type: "submit_context",
  sessionId: "default-session",
  turnId: createTurnId(),
  events,
  ...(audioInput ? { audioInput } : {})
});

const setupIpc = (): void => {
  ipcMain.on(UI_START_RECORDING, () => {
    forwardRuntimeEvent({
      type: "runtime:state-updated",
      state: "listening",
      moodTag: "calm",
      hint: "正在听你说。"
    });
  });

  ipcMain.on(UI_STOP_RECORDING, (_event, payload: {
    transcript?: string;
    audioBase64?: string;
    audioMimeType?: string;
  }) => {
    const events: ContextEvent[] = payload.transcript
      ? [
          {
            type: "user_speech_transcript",
            text: payload.transcript,
            origin: "renderer",
            timestamp: Date.now()
          }
        ]
      : [];

    sendRuntimeCommand(
      createSubmitContextCommand(events, payload.audioBase64
        ? {
            audioBase64: payload.audioBase64,
            ...(payload.audioMimeType ? { mimeType: payload.audioMimeType } : {})
          }
        : undefined)
    );
  });

  ipcMain.on(UI_SUBMIT_TEXT, (_event, text: string) => {
    sendRuntimeCommand(
      createSubmitContextCommand([
        {
          type: "user_text",
          text,
          timestamp: Date.now()
        }
      ])
    );
  });

  ipcMain.on(UI_SUBMIT_CONTEXT, (_event, events) => {
    sendRuntimeCommand(createSubmitContextCommand(events));
  });

  ipcMain.handle(UI_GET_ONBOARDING_STATE, async (): Promise<OnboardingSnapshot> =>
    getOnboardingSnapshot(persistedSettings, process.env)
  );

  ipcMain.handle(UI_UPDATE_ONBOARDING_STATE, async (_event, patch: OnboardingStateUpdate): Promise<OnboardingSnapshot> => {
    const { openaiApiKey: _openaiApiKey, ...onboardingPatch } = patch;
    const openAiApiKeyPatch = resolveOpenAiApiKeyPatch(patch);

    persistedSettings = saveUserSettings(runtimeDataDirectory, {
      onboarding: {
        ...persistedSettings.onboarding,
        ...onboardingPatch
      },
      ...(openAiApiKeyPatch.shouldUpdateRuntimeKey
        ? { openaiApiKey: openAiApiKeyPatch.openaiApiKey }
        : {})
    });

    if (openAiApiKeyPatch.shouldUpdateRuntimeKey) {
      runtimeController?.updateOpenAiApiKey(openAiApiKeyPatch.openaiApiKey);
    }

    return getOnboardingSnapshot(persistedSettings, process.env);
  });

  ipcMain.handle(UI_RESET_ONBOARDING, async (): Promise<OnboardingSnapshot> => {
    persistedSettings = saveUserSettings(runtimeDataDirectory, {
      onboarding: resetOnboardingState(persistedSettings)
    });
    mainWindow?.webContents.send(MAIN_OPEN_ONBOARDING);
    return getOnboardingSnapshot(persistedSettings, process.env);
  });

  ipcMain.on(UI_UPDATE_SETTINGS, (_event, settings: DesktopSettingsPatch) => {
    const patch: UserSettingsPatch = {};
    if (typeof settings?.episode_idle_split_hours === "number") {
      patch.episodeIdleSplitHours = settings.episode_idle_split_hours;
    }
    if (Array.isArray(settings?.screen_whitelist)) {
      patch.screenWhitelist = settings.screen_whitelist.filter((s: unknown) => typeof s === "string");
    }

    const inferencePatch: Partial<UserSettings["inference"]> = {};
    const ib = settings?.inference_backend;
    if (ib === "openai" || ib === "self_hosted" || ib === "anthropic") {
      inferencePatch.inferenceBackend = ib;
    }
    // OpenAI fields
    if (typeof settings?.openai_api_key === "string") {
      inferencePatch.openaiApiKey = settings.openai_api_key;
    }
    if (typeof settings?.openai_base_url === "string") {
      inferencePatch.openaiBaseUrl = settings.openai_base_url;
    }
    if (typeof settings?.openai_model === "string") {
      inferencePatch.openaiModel = settings.openai_model;
    }
    // Anthropic fields
    if (typeof settings?.anthropic_api_key === "string") {
      inferencePatch.anthropicApiKey = settings.anthropic_api_key;
    }
    if (typeof settings?.anthropic_model === "string") {
      inferencePatch.anthropicModel = settings.anthropic_model;
    }
    // AWS Bedrock fields
    if (typeof settings?.aws_access_key === "string") {
      inferencePatch.awsAccessKey = settings.aws_access_key;
    }
    if (typeof settings?.aws_secret_key === "string") {
      inferencePatch.awsSecretKey = settings.aws_secret_key;
    }
    if (typeof settings?.aws_region === "string") {
      inferencePatch.awsRegion = settings.aws_region;
    }
    // Self-hosted fields
    if (typeof settings?.self_hosted_base_url === "string") {
      inferencePatch.selfHostedBaseUrl = settings.self_hosted_base_url;
    }
    if (typeof settings?.self_hosted_model === "string") {
      inferencePatch.selfHostedModel = settings.self_hosted_model;
    }
    if (typeof settings?.self_hosted_api_key === "string") {
      inferencePatch.selfHostedApiKey = settings.self_hosted_api_key;
    }

    if (Object.keys(inferencePatch).length > 0) {
      patch.inference = inferencePatch;
    }
    // Also keep top-level openaiApiKey in sync for backward compatibility
    if (typeof settings?.openai_api_key === "string") {
      patch.openaiApiKey = settings.openai_api_key;
    }
    if (Object.keys(patch).length > 0) {
      persistedSettings = saveUserSettings(runtimeDataDirectory, patch);
    }

    sendRuntimeCommand({ type: "update_settings", settings: settings as unknown as Record<string, unknown> });
  });

  ipcMain.handle(UI_GET_SETTINGS, async (): Promise<DesktopSettings> => toDesktopSettings(persistedSettings));
  ipcMain.handle(UI_GET_INPUT_POLICY, async () => inputPolicyStore.getResolvedPolicy());
  ipcMain.handle(UI_UPDATE_INPUT_POLICY, async (_event, settings) => inputPolicyStore.replaceSettings(settings));
  ipcMain.handle(UI_REQUEST_REGION_SCREEN_CAPTURE, async (): Promise<RegionCaptureRequestResult> => {
    const policy = inputPolicyStore.getResolvedPolicy();
    if (!policy.regionScreenEnabled) {
      return {
        ok: false,
        reason: "forbidden"
      };
    }

    // Hide the companion window so it doesn't appear in the region capture
    const wasVisible = mainWindow?.isVisible() ?? false;
    if (wasVisible) {
      mainWindow?.hide();
      await new Promise((r) => setTimeout(r, 200));
    }

    const selectionResult = await regionCaptureSession.requestRegion();
    if (!selectionResult.ok) {
      if (wasVisible) {
        mainWindow?.showInactive();
      }
      return selectionResult;
    }

    try {
      const payload = await captureScreenContext({
        mode: "region",
        region: selectionResult.selection
      });
      return {
        ok: true,
        payload
      };
    } catch {
      return {
        ok: false,
        reason: "capture-failed"
      };
    } finally {
      if (wasVisible) {
        mainWindow?.showInactive();
      }
    }
  });

  ipcMain.handle(UI_CAPTURE_SCREEN_CONTEXT, async () => {
    // Hide the companion window so it doesn't appear in the screenshot
    const wasVisible = mainWindow?.isVisible() ?? false;
    if (wasVisible) {
      mainWindow?.hide();
      // Small delay to let the OS finish the hide animation
      await new Promise((r) => setTimeout(r, 200));
    }
    try {
      return await captureScreenContext();
    } finally {
      if (wasVisible) {
        mainWindow?.showInactive();
      }
    }
  });

  ipcMain.handle(UI_GET_TTS_SETTINGS, async (): Promise<TtsSettings> => loadTtsSettings());

  ipcMain.handle(UI_UPDATE_TTS_SETTINGS, async (_event, patch: Partial<TtsSettings>): Promise<TtsSettings> => {
    const updated = saveTtsSettings(patch);
    sendRuntimeCommand({
      type: "update_settings",
      settings: {
        tts_provider: updated.ttsProvider,
        tts_voice_id: updated.ttsVoiceId,
        tts_cloud_api_key: updated.ttsCloudApiKey ?? "",
        tts_streaming_enabled: updated.ttsStreamingEnabled,
        tts_fallback_enabled: updated.ttsFallbackEnabled,
        tts_target_model: updated.ttsTargetModel,
        tts_local_ws_url: updated.ttsLocalWsUrl,
        tts_local_profile: updated.ttsLocalProfile,
        tts_local_model_path: updated.ttsLocalModelPath ?? ""
      }
    });
    return updated;
  });

  ipcMain.handle(UI_TTS_HEALTH_CHECK, async (): Promise<TtsHealthCheckResult> => {
    const tts = loadTtsSettings();
    if (tts.ttsProvider !== "qwen_local") {
      return { connected: false, profiles: [], model: tts.ttsTargetModel };
    }
    try {
      const WebSocket = (await import("ws")).default;
      const result = await new Promise<TtsHealthCheckResult>((resolve) => {
        const ws = new WebSocket(tts.ttsLocalWsUrl);
        const timeout = setTimeout(() => {
          ws.close();
          resolve({ connected: false, profiles: [] });
        }, 5000);
        ws.on("open", () => ws.send(JSON.stringify({ type: "ping" })));
        ws.on("message", (data: Buffer) => {
          clearTimeout(timeout);
          try {
            const msg = JSON.parse(data.toString());
            if (msg.type === "pong") {
              resolve({
                connected: true,
                profiles: Array.isArray(msg.profiles) ? msg.profiles : [],
                model: msg.model,
                device: msg.device,
              });
            } else {
              resolve({ connected: false, profiles: [] });
            }
          } catch {
            resolve({ connected: false, profiles: [] });
          }
          ws.close();
        });
        ws.on("error", () => {
          clearTimeout(timeout);
          resolve({ connected: false, profiles: [] });
        });
      });
      return result;
    } catch {
      return { connected: false, profiles: [] };
    }
  });

  ipcMain.handle(UI_TTS_DEPENDENCY_CHECK, async (_event, modelPath?: string): Promise<TtsDependencyCheckResult> => {
    if (!isLocalTtsEnabled) {
      return { pythonFound: false, torchInstalled: false, cudaAvailable: false,
               qwenTtsInstalled: false, modelPathValid: false, errors: ["Local TTS not enabled in this build"] };
    }

    const tts = loadTtsSettings();
    const effectiveModelPath = modelPath ?? tts.ttsLocalModelPath ?? "";
    const pythonPath = process.env.AWA_TTS_PYTHON ?? "python3";

    const script = [
      "import json, sys, os",
      "r = {'pythonFound': True, 'pythonVersion': sys.version.split()[0],",
      "     'torchInstalled': False, 'cudaAvailable': False,",
      "     'qwenTtsInstalled': False, 'modelPathValid': False, 'errors': []}",
      "try:",
      "    import torch; r['torchInstalled'] = True; r['torchVersion'] = torch.__version__",
      "    r['cudaAvailable'] = torch.cuda.is_available()",
      "    if r['cudaAvailable']: r['cudaVersion'] = torch.version.cuda",
      "except ImportError: r['errors'].append('torch not installed')",
      "try:",
      "    import qwen_tts; r['qwenTtsInstalled'] = True",
      "except ImportError: r['errors'].append('qwen_tts not installed')",
      `mp = ${JSON.stringify(effectiveModelPath)}`,
      "if mp:",
      "    if os.path.isdir(mp):",
      "        missing = [f for f in ['config.json'] if not os.path.exists(os.path.join(mp, f))]",
      "        r['modelPathValid'] = len(missing) == 0",
      "        if missing: r['modelPathError'] = 'Missing: ' + ', '.join(missing)",
      "    else: r['modelPathError'] = 'Directory does not exist'",
      "print(json.dumps(r))",
    ].join("\n");

    try {
      const { execFile } = await import("node:child_process");
      const { promisify } = await import("node:util");
      const execFileAsync = promisify(execFile);
      const { stdout } = await execFileAsync(pythonPath, ["-c", script], { timeout: 15000 });
      return JSON.parse(stdout.trim()) as TtsDependencyCheckResult;
    } catch {
      return { pythonFound: false, torchInstalled: false, cudaAvailable: false,
               qwenTtsInstalled: false, modelPathValid: false,
               errors: [`Cannot run Python at "${pythonPath}". Set AWA_TTS_PYTHON to a valid interpreter.`] };
    }
  });

  ipcMain.on(UI_TTS_AUDITION, (_event, text: string, ttsOverrides?: Partial<TtsSettings>) => {
    const settingsPayload: Record<string, unknown> = { tts_audition_text: text };
    if (ttsOverrides) {
      if (ttsOverrides.ttsProvider !== undefined) settingsPayload.tts_provider = ttsOverrides.ttsProvider;
      if (ttsOverrides.ttsVoiceId !== undefined) settingsPayload.tts_voice_id = ttsOverrides.ttsVoiceId;
      if (ttsOverrides.ttsCloudApiKey !== undefined) settingsPayload.tts_cloud_api_key = ttsOverrides.ttsCloudApiKey;
      if (ttsOverrides.ttsStreamingEnabled !== undefined) settingsPayload.tts_streaming_enabled = ttsOverrides.ttsStreamingEnabled;
      if (ttsOverrides.ttsFallbackEnabled !== undefined) settingsPayload.tts_fallback_enabled = ttsOverrides.ttsFallbackEnabled;
      if (ttsOverrides.ttsTargetModel !== undefined) settingsPayload.tts_target_model = ttsOverrides.ttsTargetModel;
      if (ttsOverrides.ttsLocalWsUrl !== undefined) settingsPayload.tts_local_ws_url = ttsOverrides.ttsLocalWsUrl;
      if (ttsOverrides.ttsLocalProfile !== undefined) settingsPayload.tts_local_profile = ttsOverrides.ttsLocalProfile;
    }
    sendRuntimeCommand({
      type: "update_settings",
      settings: settingsPayload
    });
  });

  ipcMain.handle(UI_GET_ASR_SETTINGS, async (): Promise<AsrSettings> => loadAsrSettings());

  ipcMain.handle(UI_UPDATE_ASR_SETTINGS, async (_event, patch: Partial<AsrSettings>): Promise<AsrSettings> => {
    const updated = saveAsrSettings(patch);
    sendRuntimeCommand({
      type: "update_settings",
      settings: {
        asr_provider: updated.asrProvider,
        asr_model: updated.asrModel,
        asr_cloud_api_key: updated.asrCloudApiKey ?? "",
      },
    });
    return updated;
  });

  ipcMain.handle(UI_LIST_ASR_MODELS, async (_event, apiKey: string): Promise<ListModelsResult> => {
    // DashScope's /compatible-mode/v1/models only lists LLM models, not ASR models.
    // Validate the API key with a lightweight call, then return known ASR models.
    const knownAsrModels = [
      "paraformer-realtime-v2",
      "paraformer-realtime-v1",
      "paraformer-realtime-8k-v2",
      "paraformer-realtime-8k-v1",
      "paraformer-v2",
      "paraformer-v1",
      "sensevoice-v1",
    ];

    try {
      // Validate key by making a lightweight models list call
      const { net } = await import("electron");
      const url = "https://dashscope.aliyuncs.com/compatible-mode/v1/models?limit=1";
      const body = await new Promise<string>((resolve, reject) => {
        const request = net.request({ url, method: "GET" });
        request.setHeader("Authorization", `Bearer ${apiKey}`);
        let data = "";
        const timer = setTimeout(() => { request.abort(); reject(new Error("timeout")); }, 10_000);
        request.on("response", (res) => {
          res.on("data", (chunk) => { data += chunk.toString(); });
          res.on("end", () => { clearTimeout(timer); resolve(data); });
        });
        request.on("error", (err) => { clearTimeout(timer); reject(err); });
        request.end();
      });
      const parsed = JSON.parse(body) as { data?: unknown[]; code?: string; message?: string };
      if (parsed.code || parsed.message) {
        return { ok: false, models: [], error: parsed.message ?? `API 错误: ${parsed.code}` };
      }
      return { ok: true, models: knownAsrModels };
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      return { ok: false, models: [], error: msg };
    }
  });

  ipcMain.on(UI_OPEN_SETTINGS, () => {
    openOrFocusSettingsWindow();
  });

  ipcMain.on(UI_OPEN_MEMORY_DASHBOARD, () => {
    const { shell } = require("electron") as typeof import("electron");
    const port = process.env.AWA_DEBUG_PORT ?? "19815";
    shell.openExternal(`http://127.0.0.1:${port}`);
  });

  ipcMain.handle(UI_LIST_MODELS, async (_event, req: ListModelsRequest): Promise<ListModelsResult> => {
    return fetchAvailableModels(req);
  });

  ipcMain.handle(UI_GET_SHORTCUTS, async (): Promise<ShortcutSettings> =>
    persistedSettings.shortcuts ?? DEFAULT_SHORTCUT_SETTINGS
  );

  ipcMain.handle(UI_UPDATE_SHORTCUTS, async (_event, patch: Partial<ShortcutSettings>): Promise<ShortcutSettings> => {
    persistedSettings = saveUserSettings(runtimeDataDirectory, { shortcuts: patch });
    registerShortcuts(persistedSettings.shortcuts);
    return persistedSettings.shortcuts;
  });

  ipcMain.on(UI_SET_IGNORE_MOUSE, (_event, ignore: boolean, options?: { forward: boolean }) => {
    mainWindow?.setIgnoreMouseEvents(ignore, options);
  });

  ipcMain.on(UI_MOVE_WINDOW, (_event, x: number, y: number) => {
    mainWindow?.setPosition(Math.round(x), Math.round(y));
  });
};

const setupTray = (): void => {
  tray = new Tray(createTrayIcon());
  const menu = Menu.buildFromTemplate([
    {
      label: "Show Awa Subaru",
      click: () => {
        mainWindow?.show();
        mainWindow?.focus();
      }
    },
    {
      label: "Hide",
      click: () => {
        mainWindow?.hide();
      }
    },
    {
      type: "separator"
    },
    {
      label: "Quit",
      click: () => {
        isQuitting = true;
        app.quit();
      }
    }
  ]);

  tray.setToolTip("Awa Subaru Companion");
  tray.setContextMenu(menu);
  tray.on("click", () => {
    if (!mainWindow) {
      return;
    }

    if (mainWindow.isVisible()) {
      mainWindow.hide();
    } else {
      mainWindow.show();
      mainWindow.focus();
    }
  });
};

const registerShortcuts = (shortcuts?: ShortcutSettings): void => {
  globalShortcut.unregisterAll();

  const s = shortcuts ?? persistedSettings.shortcuts ?? DEFAULT_SHORTCUT_SETTINGS;

  const tryRegister = (accelerator: string, callback: () => void): void => {
    try {
      if (accelerator) globalShortcut.register(accelerator, callback);
    } catch { /* invalid accelerator — skip silently */ }
  };

  tryRegister(s.showWindow, () => {
    if (!mainWindow) return;
    mainWindow.show();
    mainWindow.focus();
  });

  tryRegister(s.screenCapture, () => {
    if (!mainWindow) return;
    mainWindow.show();
    mainWindow.webContents.send(MAIN_TRIGGER_SCREEN_CAPTURE);
  });

  tryRegister(s.regionCapture, () => {
    if (!mainWindow) return;
    mainWindow.show();
    mainWindow.webContents.send(MAIN_TRIGGER_REGION_CAPTURE);
  });

  tryRegister(s.voiceInput, () => {
    if (!mainWindow) return;
    mainWindow.show();
    mainWindow.webContents.send(MAIN_TRIGGER_VOICE_INPUT);
  });
};

const bootstrap = async (): Promise<void> => {
  await app.whenReady();
  app.setAppUserModelId("awa-subaru-companion");

  const effectiveOpenAiApiKey = resolveEffectiveOpenAiApiKey(persistedSettings, process.env);

  mainWindow = await createWindow();
  runtimeController = new AgentProcessController({
    dataDirectory: join(app.getPath("userData"), "runtime-data"),
    episodeIdleSplitHours: Number.isFinite(defaultEpisodeIdleSplitHours)
      ? defaultEpisodeIdleSplitHours
      : 4,
    ...(effectiveOpenAiApiKey ? { openAiApiKey: effectiveOpenAiApiKey } : {}),
    onRuntimeEvent: forwardRuntimeEvent,
    onToolRequest: (request) => {
      void handleToolRequest(request);
    }
  });

  try {
    runtimeController.start();
  } catch (err) {
    console.error("Agent runtime failed to start:", err);
  }

  proactiveScheduler = new ProactiveScheduler({
    sendCommand: sendRuntimeCommand,
  });
  proactiveScheduler.start();

  sendRuntimeCommand({
    type: "update_settings",
    settings: toDesktopSettings(persistedSettings) as unknown as Record<string, unknown>
  });
  const initialTtsSettings = loadTtsSettings();
  sendRuntimeCommand({
    type: "update_settings",
    settings: {
      tts_provider: initialTtsSettings.ttsProvider,
      tts_voice_id: initialTtsSettings.ttsVoiceId,
      tts_cloud_api_key: initialTtsSettings.ttsCloudApiKey ?? "",
      tts_streaming_enabled: initialTtsSettings.ttsStreamingEnabled,
      tts_fallback_enabled: initialTtsSettings.ttsFallbackEnabled,
      tts_target_model: initialTtsSettings.ttsTargetModel,
      tts_local_ws_url: initialTtsSettings.ttsLocalWsUrl,
      tts_local_profile: initialTtsSettings.ttsLocalProfile
    }
  });
  const initialAsrSettings = loadAsrSettings();
  sendRuntimeCommand({
    type: "update_settings",
    settings: {
      asr_provider: initialAsrSettings.asrProvider,
      asr_model: initialAsrSettings.asrModel,
      asr_cloud_api_key: initialAsrSettings.asrCloudApiKey ?? "",
    }
  });
  setupIpc();
  setupTray();
  registerShortcuts();

  const startupSettingsNeeded = resolveStartupSettingsNeeded(persistedSettings, process.env);
  if (startupSettingsNeeded) {
    forwardRuntimeEvent({
      type: "runtime:settings-needed",
      provider: startupSettingsNeeded.provider,
      message: startupSettingsNeeded.message
    });
  }
};

app.on("before-quit", () => {
  isQuitting = true;
  proactiveScheduler?.dispose();
  runtimeController?.dispose();
  globalShortcut.unregisterAll();
});

app.on("window-all-closed", () => {
  // Keep the tray process alive even when every window is hidden.
});

void bootstrap();
