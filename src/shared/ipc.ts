import type {
  ContextEvent,
  RuntimeOutboundEvent,
  InferenceBackend,
  OnboardingState,
  OnboardingSnapshot,
  ScreenContextPayload,
  ShortcutSettings,
  VoiceCapturePayload,
  TtsSettings,
  TtsHealthCheckResult,
  TtsDependencyCheckResult,
  AsrSettings,
  ListModelsRequest,
  ListModelsResult
} from "./contracts";
import type { InputPolicySettings, ResolvedInputPolicy } from "./inputPolicy";
import type { RegionCaptureRequestResult } from "./regionCapture";

export const UI_START_RECORDING = "ui:start-recording";
export const UI_STOP_RECORDING = "ui:stop-recording";
export const UI_SUBMIT_TEXT = "ui:submit-text";
export const UI_SUBMIT_CONTEXT = "ui:submit-context";
export const UI_CAPTURE_SCREEN_CONTEXT = "ui:capture-screen-context";
export const UI_UPDATE_SETTINGS = "ui:update-settings";
export const UI_GET_SETTINGS = "ui:get-settings";
export const UI_UPDATE_INPUT_POLICY = "ui:update-input-policy";
export const UI_GET_INPUT_POLICY = "ui:get-input-policy";
export const UI_REQUEST_REGION_SCREEN_CAPTURE = "ui:request-region-screen-capture";
export const RUNTIME_EVENT_CHANNEL = "runtime:event";
export const UI_GET_ONBOARDING_STATE = "ui:get-onboarding-state";
export const UI_UPDATE_ONBOARDING_STATE = "ui:update-onboarding-state";
export const UI_RESET_ONBOARDING = "ui:reset-onboarding";
export const MAIN_OPEN_ONBOARDING = "main:open-onboarding";
export const UI_GET_TTS_SETTINGS = "ui:get-tts-settings";
export const UI_UPDATE_TTS_SETTINGS = "ui:update-tts-settings";
export const UI_TTS_HEALTH_CHECK = "ui:tts-health-check";
export const UI_TTS_AUDITION = "ui:tts-audition";
export const UI_TTS_DEPENDENCY_CHECK = "ui:tts-dependency-check";
export const UI_OPEN_SETTINGS = "ui:open-settings";
export const MAIN_SCREEN_CAPTURE_BLOCKED = "main:screen-capture-blocked";
export const MAIN_TRIGGER_SCREEN_CAPTURE = "main:trigger-screen-capture";
export const MAIN_TRIGGER_REGION_CAPTURE = "main:trigger-region-capture";
export const MAIN_TRIGGER_VOICE_INPUT = "main:trigger-voice-input";
export const UI_LIST_MODELS = "ui:list-models";
export const UI_GET_SHORTCUTS = "ui:get-shortcuts";
export const UI_UPDATE_SHORTCUTS = "ui:update-shortcuts";
export const UI_GET_ASR_SETTINGS = "ui:get-asr-settings";
export const UI_UPDATE_ASR_SETTINGS = "ui:update-asr-settings";
export const UI_LIST_ASR_MODELS = "ui:list-asr-models";
export const UI_SET_IGNORE_MOUSE = "ui:set-ignore-mouse";
export const UI_MOVE_WINDOW = "ui:move-window";
export const UI_OPEN_MEMORY_DASHBOARD = "ui:open-memory-dashboard";

export interface DesktopSettings {
  episode_idle_split_hours: number;
  screen_whitelist: string[];
  recent_foreground_apps: string[];
  inference_backend: InferenceBackend;
  // OpenAI
  openai_api_key: string;
  openai_base_url: string;
  openai_model: string;
  // Anthropic
  anthropic_api_key: string;
  anthropic_model: string;
  // AWS Bedrock
  aws_access_key: string;
  aws_secret_key: string;
  aws_region: string;
  // Self-hosted
  self_hosted_base_url: string;
  self_hosted_model: string;
  self_hosted_api_key: string;
  // Shortcuts
  shortcuts: ShortcutSettings;
}

export interface DesktopSettingsPatch {
  episode_idle_split_hours?: number;
  screen_whitelist?: string[];
  inference_backend?: InferenceBackend;
  openai_api_key?: string;
  openai_base_url?: string;
  openai_model?: string;
  anthropic_api_key?: string;
  anthropic_model?: string;
  aws_access_key?: string;
  aws_secret_key?: string;
  aws_region?: string;
  self_hosted_base_url?: string;
  self_hosted_model?: string;
  self_hosted_api_key?: string;
}

export type OnboardingStateUpdate = Partial<OnboardingState> & {
  openaiApiKey?: string;
};

export type RuntimeCommand =
  | { type: typeof UI_START_RECORDING }
  | {
      type: typeof UI_STOP_RECORDING;
      payload?: {
        transcript?: string;
        audioBase64?: string;
        audioMimeType?: string;
      };
    }
  | { type: typeof UI_SUBMIT_TEXT; text: string }
  | { type: typeof UI_SUBMIT_CONTEXT; events: ContextEvent[] }
  | { type: typeof UI_UPDATE_SETTINGS; settings: DesktopSettingsPatch }
  | { type: typeof UI_UPDATE_INPUT_POLICY; settings: InputPolicySettings };

export type RuntimeEventPayload = RuntimeOutboundEvent;

export interface DesktopCompanionApi {
  startRecording(): void;
  stopRecording(payload?: VoiceCapturePayload): void;
  submitText(text: string): void;
  submitContextEvents(events: ContextEvent[]): void;
  captureScreenContext(): Promise<ScreenContextCaptureResult>;
  captureAndSubmitScreenContext(): Promise<void>;
  requestRegionScreenCapture(): Promise<RegionCaptureRequestResult>;
  getSettings(): Promise<DesktopSettings>;
  updateSettings(settings: DesktopSettingsPatch): void;
  getOnboardingState(): Promise<OnboardingSnapshot>;
  updateOnboardingState(patch: OnboardingStateUpdate): Promise<OnboardingSnapshot>;
  resetOnboarding(): Promise<OnboardingSnapshot>;
  onOpenOnboarding(listener: () => void): () => void;
  getInputPolicy(): Promise<ResolvedInputPolicy>;
  updateInputPolicy(settings: InputPolicySettings): Promise<ResolvedInputPolicy>;
  onRuntimeEvent(listener: (event: RuntimeEventPayload) => void): () => void;
  getTtsSettings(): Promise<TtsSettings>;
  updateTtsSettings(settings: Partial<TtsSettings>): Promise<TtsSettings>;
  ttsHealthCheck(): Promise<TtsHealthCheckResult>;
  ttsAudition(text: string, settings?: Partial<TtsSettings>): void;
  ttsDependencyCheck(modelPath?: string): Promise<TtsDependencyCheckResult>;
  openSettingsWindow(): void;
  listModels(request: ListModelsRequest): Promise<ListModelsResult>;
  getAsrSettings(): Promise<AsrSettings>;
  updateAsrSettings(settings: Partial<AsrSettings>): Promise<AsrSettings>;
  listAsrModels(apiKey: string): Promise<ListModelsResult>;
  getShortcuts(): Promise<ShortcutSettings>;
  updateShortcuts(shortcuts: Partial<ShortcutSettings>): Promise<ShortcutSettings>;
  onScreenCaptureBlocked(listener: (payload: { appName: string; timestamp: number }) => void): () => void;
  onTriggerScreenCapture(listener: () => void): () => void;
  onTriggerRegionCapture(listener: () => void): () => void;
  onTriggerVoiceInput?: (listener: () => void) => () => void;
  setIgnoreMouseEvents(ignore: boolean, options?: { forward: boolean }): void;
  moveWindow(x: number, y: number): void;
  openMemoryDashboard(): void;
}

export interface ScreenContextCaptureResult extends ScreenContextPayload {}
