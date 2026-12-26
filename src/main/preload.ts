import { contextBridge, ipcRenderer } from "electron";

import type {
  DesktopCompanionApi,
  DesktopSettings,
  DesktopSettingsPatch,
  RuntimeEventPayload,
  OnboardingStateUpdate,
  ScreenContextCaptureResult
} from "../shared/ipc";
import type {
  ContextEvent,
  OnboardingSnapshot,
  ShortcutSettings,
  VoiceCapturePayload,
  TtsSettings,
  TtsHealthCheckResult,
  TtsDependencyCheckResult,
  AsrSettings,
  ListModelsRequest,
  ListModelsResult
} from "../shared/contracts";
import type { InputPolicySettings, ResolvedInputPolicy } from "../shared/inputPolicy";
import type { RegionCaptureRequestResult } from "../shared/regionCapture";

const UI_START_RECORDING = "ui:start-recording";
const UI_STOP_RECORDING = "ui:stop-recording";
const UI_SUBMIT_TEXT = "ui:submit-text";
const UI_SUBMIT_CONTEXT = "ui:submit-context";
const UI_CAPTURE_SCREEN_CONTEXT = "ui:capture-screen-context";
const UI_UPDATE_SETTINGS = "ui:update-settings";
const UI_GET_SETTINGS = "ui:get-settings";
const UI_UPDATE_INPUT_POLICY = "ui:update-input-policy";
const UI_GET_INPUT_POLICY = "ui:get-input-policy";
const UI_REQUEST_REGION_SCREEN_CAPTURE = "ui:request-region-screen-capture";
const RUNTIME_EVENT_CHANNEL = "runtime:event";
const UI_GET_ONBOARDING_STATE = "ui:get-onboarding-state";
const UI_UPDATE_ONBOARDING_STATE = "ui:update-onboarding-state";
const UI_RESET_ONBOARDING = "ui:reset-onboarding";
const MAIN_OPEN_ONBOARDING = "main:open-onboarding";
const UI_GET_TTS_SETTINGS = "ui:get-tts-settings";
const UI_UPDATE_TTS_SETTINGS = "ui:update-tts-settings";
const UI_TTS_HEALTH_CHECK = "ui:tts-health-check";
const UI_TTS_AUDITION = "ui:tts-audition";
const UI_TTS_DEPENDENCY_CHECK = "ui:tts-dependency-check";
const UI_OPEN_SETTINGS = "ui:open-settings";
const MAIN_SCREEN_CAPTURE_BLOCKED = "main:screen-capture-blocked";
const MAIN_TRIGGER_SCREEN_CAPTURE = "main:trigger-screen-capture";
const MAIN_TRIGGER_REGION_CAPTURE = "main:trigger-region-capture";
const MAIN_TRIGGER_VOICE_INPUT = "main:trigger-voice-input";
const UI_LIST_MODELS = "ui:list-models";
const UI_GET_SHORTCUTS = "ui:get-shortcuts";
const UI_UPDATE_SHORTCUTS = "ui:update-shortcuts";
const UI_GET_ASR_SETTINGS = "ui:get-asr-settings";
const UI_UPDATE_ASR_SETTINGS = "ui:update-asr-settings";
const UI_LIST_ASR_MODELS = "ui:list-asr-models";
const UI_SET_IGNORE_MOUSE = "ui:set-ignore-mouse";
const UI_MOVE_WINDOW = "ui:move-window";
const UI_OPEN_MEMORY_DASHBOARD = "ui:open-memory-dashboard";

const createScreenContextEvents = (payload: ScreenContextCaptureResult): ContextEvent[] => {
  const timestamp = payload.capturedAt ?? Date.now();
  const events: ContextEvent[] = [];

  if (payload.appName || payload.windowTitle) {
    events.push({
      type: "active_app_context",
      ...(payload.appName ? { appName: payload.appName } : {}),
      ...(payload.windowTitle ? { windowTitle: payload.windowTitle } : {}),
      timestamp
    });
  }

  events.push({
    type: "screen_snapshot",
    imageBase64: payload.imageBase64,
    mimeType: payload.mimeType,
    timestamp
  });

  return events;
};

const api: DesktopCompanionApi = {
  startRecording(): void {
    ipcRenderer.send(UI_START_RECORDING);
  },
  stopRecording(payload?: VoiceCapturePayload): void {
    ipcRenderer.send(UI_STOP_RECORDING, {
      transcript: payload?.transcript,
      audioBase64: payload?.audioBytes ? Buffer.from(payload.audioBytes).toString("base64") : undefined,
      audioMimeType: payload?.audioMimeType
    });
  },
  submitText(text: string): void {
    ipcRenderer.send(UI_SUBMIT_TEXT, text);
  },
  submitContextEvents(events: ContextEvent[]): void {
    ipcRenderer.send(UI_SUBMIT_CONTEXT, events);
  },
  async captureScreenContext(): Promise<ScreenContextCaptureResult> {
    return await ipcRenderer.invoke(UI_CAPTURE_SCREEN_CONTEXT) as ScreenContextCaptureResult;
  },
  async captureAndSubmitScreenContext(): Promise<void> {
    const capture = await ipcRenderer.invoke(UI_CAPTURE_SCREEN_CONTEXT) as ScreenContextCaptureResult;
    ipcRenderer.send(UI_SUBMIT_CONTEXT, createScreenContextEvents(capture));
  },
  async requestRegionScreenCapture(): Promise<RegionCaptureRequestResult> {
    return await ipcRenderer.invoke(UI_REQUEST_REGION_SCREEN_CAPTURE) as RegionCaptureRequestResult;
  },
  async getSettings(): Promise<DesktopSettings> {
    return await ipcRenderer.invoke(UI_GET_SETTINGS) as DesktopSettings;
  },
  updateSettings(settings: DesktopSettingsPatch): void {
    ipcRenderer.send(UI_UPDATE_SETTINGS, settings);
  },
  async getOnboardingState(): Promise<OnboardingSnapshot> {
    return await ipcRenderer.invoke(UI_GET_ONBOARDING_STATE) as OnboardingSnapshot;
  },
  async updateOnboardingState(patch: OnboardingStateUpdate): Promise<OnboardingSnapshot> {
    return await ipcRenderer.invoke(UI_UPDATE_ONBOARDING_STATE, patch) as OnboardingSnapshot;
  },
  async resetOnboarding(): Promise<OnboardingSnapshot> {
    return await ipcRenderer.invoke(UI_RESET_ONBOARDING) as OnboardingSnapshot;
  },
  onOpenOnboarding(listener: () => void): () => void {
    const handler = (): void => {
      listener();
    };

    ipcRenderer.on(MAIN_OPEN_ONBOARDING, handler);
    return () => {
      ipcRenderer.removeListener(MAIN_OPEN_ONBOARDING, handler);
    };
  },
  async getInputPolicy(): Promise<ResolvedInputPolicy> {
    return await ipcRenderer.invoke(UI_GET_INPUT_POLICY) as ResolvedInputPolicy;
  },
  async updateInputPolicy(settings: InputPolicySettings): Promise<ResolvedInputPolicy> {
    return await ipcRenderer.invoke(UI_UPDATE_INPUT_POLICY, settings) as ResolvedInputPolicy;
  },
  onRuntimeEvent(listener: (event: RuntimeEventPayload) => void): () => void {
    const handler = (_event: Electron.IpcRendererEvent, payload: RuntimeEventPayload): void => {
      listener(payload);
    };

    ipcRenderer.on(RUNTIME_EVENT_CHANNEL, handler);
    return () => {
      ipcRenderer.removeListener(RUNTIME_EVENT_CHANNEL, handler);
    };
  },
  async getTtsSettings(): Promise<TtsSettings> {
    return await ipcRenderer.invoke(UI_GET_TTS_SETTINGS) as TtsSettings;
  },
  async updateTtsSettings(settings: Partial<TtsSettings>): Promise<TtsSettings> {
    return await ipcRenderer.invoke(UI_UPDATE_TTS_SETTINGS, settings) as TtsSettings;
  },
  async ttsHealthCheck(): Promise<TtsHealthCheckResult> {
    return await ipcRenderer.invoke(UI_TTS_HEALTH_CHECK) as TtsHealthCheckResult;
  },
  ttsAudition(text: string, settings?: Partial<TtsSettings>): void {
    ipcRenderer.send(UI_TTS_AUDITION, text, settings);
  },
  async ttsDependencyCheck(modelPath?: string): Promise<TtsDependencyCheckResult> {
    return await ipcRenderer.invoke(UI_TTS_DEPENDENCY_CHECK, modelPath) as TtsDependencyCheckResult;
  },
  async getAsrSettings(): Promise<AsrSettings> {
    return await ipcRenderer.invoke(UI_GET_ASR_SETTINGS) as AsrSettings;
  },
  async updateAsrSettings(settings: Partial<AsrSettings>): Promise<AsrSettings> {
    return await ipcRenderer.invoke(UI_UPDATE_ASR_SETTINGS, settings) as AsrSettings;
  },
  async listAsrModels(apiKey: string): Promise<ListModelsResult> {
    return await ipcRenderer.invoke(UI_LIST_ASR_MODELS, apiKey) as ListModelsResult;
  },
  openSettingsWindow(): void {
    ipcRenderer.send(UI_OPEN_SETTINGS);
  },
  async listModels(request: ListModelsRequest): Promise<ListModelsResult> {
    return await ipcRenderer.invoke(UI_LIST_MODELS, request) as ListModelsResult;
  },
  async getShortcuts(): Promise<ShortcutSettings> {
    return await ipcRenderer.invoke(UI_GET_SHORTCUTS) as ShortcutSettings;
  },
  async updateShortcuts(shortcuts: Partial<ShortcutSettings>): Promise<ShortcutSettings> {
    return await ipcRenderer.invoke(UI_UPDATE_SHORTCUTS, shortcuts) as ShortcutSettings;
  },
  onScreenCaptureBlocked(listener: (payload: { appName: string; timestamp: number }) => void): () => void {
    const handler = (_event: Electron.IpcRendererEvent, payload: { appName: string; timestamp: number }): void => {
      listener(payload);
    };
    ipcRenderer.on(MAIN_SCREEN_CAPTURE_BLOCKED, handler);
    return () => {
      ipcRenderer.removeListener(MAIN_SCREEN_CAPTURE_BLOCKED, handler);
    };
  },
  onTriggerScreenCapture(listener: () => void): () => void {
    const handler = (): void => { listener(); };
    ipcRenderer.on(MAIN_TRIGGER_SCREEN_CAPTURE, handler);
    return () => { ipcRenderer.removeListener(MAIN_TRIGGER_SCREEN_CAPTURE, handler); };
  },
  onTriggerRegionCapture(listener: () => void): () => void {
    const handler = (): void => { listener(); };
    ipcRenderer.on(MAIN_TRIGGER_REGION_CAPTURE, handler);
    return () => { ipcRenderer.removeListener(MAIN_TRIGGER_REGION_CAPTURE, handler); };
  },
  onTriggerVoiceInput(listener: () => void): () => void {
    const handler = (): void => { listener(); };
    ipcRenderer.on(MAIN_TRIGGER_VOICE_INPUT, handler);
    return () => { ipcRenderer.removeListener(MAIN_TRIGGER_VOICE_INPUT, handler); };
  },
  setIgnoreMouseEvents(ignore: boolean, options?: { forward: boolean }): void {
    ipcRenderer.send(UI_SET_IGNORE_MOUSE, ignore, options);
  },
  moveWindow(x: number, y: number): void {
    ipcRenderer.send(UI_MOVE_WINDOW, x, y);
  },
  openMemoryDashboard(): void {
    ipcRenderer.send(UI_OPEN_MEMORY_DASHBOARD);
  }
};

contextBridge.exposeInMainWorld("desktopCompanion", api);
