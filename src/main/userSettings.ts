import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

import type {
  InferenceBackend,
  InferenceSettings,
  OnboardingSnapshot,
  OnboardingState,
  OpenAiApiKeySource,
  RuntimeSettingsNeededEvent,
  ShortcutSettings
} from "../shared/contracts";

const DEFAULT_ONBOARDING_STATE: OnboardingState = {
  hasSeenOnboarding: true,
  completedOnboarding: true,
  lastCompletedStep: "done",
  firstConversationShown: true
};

export const DEFAULT_SHORTCUT_SETTINGS: ShortcutSettings = {
  screenCapture: "CommandOrControl+Shift+S",
  regionCapture: "CommandOrControl+Shift+R",
  showWindow: "CommandOrControl+Shift+A",
  voiceInput: "CommandOrControl+Shift+V",
};

const DEFAULT_INFERENCE_SETTINGS: InferenceSettings = {
  inferenceBackend: "openai",
  selfHostedBaseUrl: "http://127.0.0.1:8001/v1",
  selfHostedModel: "qwen3-vl-8b-instruct"
};

export interface UserSettings {
  episodeIdleSplitHours: number;
  screenWhitelist: string[];
  recentForegroundApps: string[];
  onboarding: OnboardingState;
  inference: InferenceSettings;
  shortcuts: ShortcutSettings;
  openaiApiKey?: string;
}

export type UserSettingsPatch = Partial<Omit<UserSettings, "onboarding" | "inference" | "shortcuts">> & {
  onboarding?: Partial<OnboardingState>;
  inference?: Partial<InferenceSettings>;
  shortcuts?: Partial<ShortcutSettings>;
};

const DEFAULT_USER_SETTINGS: UserSettings = {
  episodeIdleSplitHours: 4,
  screenWhitelist: [],
  recentForegroundApps: [],
  onboarding: DEFAULT_ONBOARDING_STATE,
  inference: DEFAULT_INFERENCE_SETTINGS,
  shortcuts: DEFAULT_SHORTCUT_SETTINGS
};

const settingsPath = (settingsDirectory: string): string =>
  join(settingsDirectory, "settings.json");

const normalizeOnboardingStep = (
  value: unknown
): OnboardingState["lastCompletedStep"] =>
  value === "api_key" || value === "tts" || value === "done" ? value : null;

const normalizeInferenceBackend = (value: unknown): InferenceBackend =>
  value === "openai" || value === "self_hosted" || value === "anthropic" ? value : DEFAULT_INFERENCE_SETTINGS.inferenceBackend;

const normalizeStringArray = (value: unknown): string[] =>
  Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];

const normalizeOnboardingState = (value: Partial<OnboardingState> | undefined): OnboardingState => ({
  hasSeenOnboarding:
    typeof value?.hasSeenOnboarding === "boolean"
      ? value.hasSeenOnboarding
      : DEFAULT_ONBOARDING_STATE.hasSeenOnboarding,
  completedOnboarding:
    typeof value?.completedOnboarding === "boolean"
      ? value.completedOnboarding
      : DEFAULT_ONBOARDING_STATE.completedOnboarding,
  lastCompletedStep: normalizeOnboardingStep(value?.lastCompletedStep) ?? DEFAULT_ONBOARDING_STATE.lastCompletedStep,
  firstConversationShown:
    typeof value?.firstConversationShown === "boolean"
      ? value.firstConversationShown
      : DEFAULT_ONBOARDING_STATE.firstConversationShown
});

const optionalString = (value: unknown): string | undefined =>
  typeof value === "string" && value.trim().length > 0 ? value.trim() : undefined;

const normalizeInferenceSettings = (
  value: Partial<InferenceSettings> | undefined
): InferenceSettings => {
  return {
    inferenceBackend: normalizeInferenceBackend(value?.inferenceBackend),
    // OpenAI
    openaiApiKey: optionalString(value?.openaiApiKey),
    openaiBaseUrl: optionalString(value?.openaiBaseUrl),
    openaiModel: optionalString(value?.openaiModel),
    // Anthropic
    anthropicApiKey: optionalString(value?.anthropicApiKey),
    anthropicModel: optionalString(value?.anthropicModel),
    // AWS Bedrock
    awsAccessKey: optionalString(value?.awsAccessKey),
    awsSecretKey: optionalString(value?.awsSecretKey),
    awsRegion: optionalString(value?.awsRegion),
    // Self-hosted
    selfHostedBaseUrl:
      typeof value?.selfHostedBaseUrl === "string"
        ? value.selfHostedBaseUrl.trim()
        : DEFAULT_INFERENCE_SETTINGS.selfHostedBaseUrl,
    selfHostedModel:
      typeof value?.selfHostedModel === "string"
        ? value.selfHostedModel.trim()
        : DEFAULT_INFERENCE_SETTINGS.selfHostedModel,
    selfHostedApiKey: optionalString(value?.selfHostedApiKey)
  };
};

const normalizeShortcutSettings = (value: Partial<ShortcutSettings> | undefined): ShortcutSettings => ({
  screenCapture:
    typeof value?.screenCapture === "string" && value.screenCapture.trim()
      ? value.screenCapture.trim()
      : DEFAULT_SHORTCUT_SETTINGS.screenCapture,
  regionCapture:
    typeof value?.regionCapture === "string" && value.regionCapture.trim()
      ? value.regionCapture.trim()
      : DEFAULT_SHORTCUT_SETTINGS.regionCapture,
  showWindow:
    typeof value?.showWindow === "string" && value.showWindow.trim()
      ? value.showWindow.trim()
      : DEFAULT_SHORTCUT_SETTINGS.showWindow,
  voiceInput:
    typeof value?.voiceInput === "string" && value.voiceInput.trim()
      ? value.voiceInput.trim()
      : DEFAULT_SHORTCUT_SETTINGS.voiceInput,
});

const normalizeUserSettings = (payload: UserSettingsPatch | Partial<UserSettings> | undefined): UserSettings => {
  const openaiApiKey =
    typeof payload?.openaiApiKey === "string" && payload.openaiApiKey.trim().length > 0
      ? payload.openaiApiKey.trim()
      : undefined;

  return {
    episodeIdleSplitHours:
      typeof payload?.episodeIdleSplitHours === "number"
        ? payload.episodeIdleSplitHours
        : DEFAULT_USER_SETTINGS.episodeIdleSplitHours,
    screenWhitelist: normalizeStringArray(payload?.screenWhitelist),
    recentForegroundApps: normalizeStringArray(payload?.recentForegroundApps),
    onboarding: normalizeOnboardingState(payload?.onboarding),
    inference: normalizeInferenceSettings(payload?.inference),
    shortcuts: normalizeShortcutSettings(payload?.shortcuts),
    ...(openaiApiKey ? { openaiApiKey } : {})
  };
};

export const loadUserSettings = (settingsDirectory: string): UserSettings => {
  try {
    const payload = JSON.parse(
      readFileSync(settingsPath(settingsDirectory), "utf8")
    ) as Partial<UserSettings>;
    return normalizeUserSettings(payload);
  } catch {
    return normalizeUserSettings(undefined);
  }
};

export const saveUserSettings = (
  settingsDirectory: string,
  settings: UserSettingsPatch
): UserSettings => {
  const current = loadUserSettings(settingsDirectory);
  const merged = normalizeUserSettings({
    ...current,
    ...settings,
    onboarding: {
      ...current.onboarding,
      ...(settings.onboarding ?? {})
    },
    inference: {
      ...current.inference,
      ...(settings.inference ?? {})
    },
    shortcuts: {
      ...current.shortcuts,
      ...(settings.shortcuts ?? {})
    }
  });
  mkdirSync(settingsDirectory, { recursive: true });
  writeFileSync(settingsPath(settingsDirectory), JSON.stringify(merged, null, 2), "utf8");
  return merged;
};

export const resetOnboardingState = (current: UserSettings): OnboardingState => ({
  ...current.onboarding,
  hasSeenOnboarding: false,
  completedOnboarding: false,
  lastCompletedStep: null,
  firstConversationShown: false
});

export const resolveOpenAiApiKeySource = (
  settings: Pick<UserSettings, "openaiApiKey">,
  env: NodeJS.ProcessEnv
): OpenAiApiKeySource => {
  if (settings.openaiApiKey?.trim()) {
    return "stored";
  }

  if (env.OPENAI_API_KEY?.trim()) {
    return "env";
  }

  return "none";
};

export const resolveStartupSettingsNeeded = (
  settings: UserSettings,
  env: NodeJS.ProcessEnv
): Pick<RuntimeSettingsNeededEvent, "provider" | "message"> | undefined => {
  const hasOpenAiKey = resolveOpenAiApiKeySource(settings, env) !== "none";

  if (settings.inference.inferenceBackend === "openai") {
    if (!hasOpenAiKey) {
      return {
        provider: "persona",
        message: "需要配置 OPENAI_API_KEY 才能正常使用对话、语音和屏幕理解功能。请在新手引导、设置页或 .env 文件中设置后重启应用。"
      };
    }

    return undefined;
  }

  if (settings.inference.inferenceBackend === "anthropic") {
    if (!hasOpenAiKey) {
      return {
        provider: "asr",
        message: "当前使用 Anthropic 推理，文字输入和屏幕理解可用；如需语音输入，请配置 OPENAI_API_KEY。"
      };
    }
    return undefined;
  }

  if (!settings.inference.selfHostedBaseUrl || !settings.inference.selfHostedModel) {
    return {
      provider: "persona",
      message: "当前已切换到 Self-hosted 推理模式，但还缺少 Base URL 或 Model 配置。补全后可使用文字输入和屏幕理解；如需语音输入，请配置 OPENAI_API_KEY。"
    };
  }

  if (!hasOpenAiKey) {
    return {
      provider: "asr",
      message: "当前已切换到 Self-hosted 推理模式，文字输入和屏幕理解仍可使用；如需语音输入，请配置 OPENAI_API_KEY。"
    };
  }

  return undefined;
};

export const getOnboardingSnapshot = (
  settings: UserSettings,
  env: NodeJS.ProcessEnv
): OnboardingSnapshot => {
  const source = resolveOpenAiApiKeySource(settings, env);

  return {
    onboarding: settings.onboarding,
    inferenceBackend: settings.inference.inferenceBackend,
    apiKeyConfigured: source !== "none",
    effectiveOpenAiApiKeySource: source
  };
};

export interface OpenAiApiKeyPatchResult {
  shouldUpdateRuntimeKey: boolean;
  openaiApiKey?: string;
}

export const resolveOpenAiApiKeyPatch = (
  patch: { openaiApiKey?: string }
): OpenAiApiKeyPatchResult => {
  if (!Object.prototype.hasOwnProperty.call(patch, "openaiApiKey")) {
    return {
      shouldUpdateRuntimeKey: false
    };
  }

  const normalized = typeof patch.openaiApiKey === "string" ? patch.openaiApiKey.trim() : "";
  return {
    shouldUpdateRuntimeKey: true,
    ...(normalized.length > 0 ? { openaiApiKey: normalized } : { openaiApiKey: "" })
  };
};

export const touchRecentApp = (current: string[], appName: string): string[] => {
  const filtered = current.filter(a => a.toLowerCase() !== appName.toLowerCase());
  const updated = [...filtered, appName];
  return updated.length > 30 ? updated.slice(1) : updated;
};
