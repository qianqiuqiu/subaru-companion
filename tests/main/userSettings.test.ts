import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  getOnboardingSnapshot,
  loadUserSettings,
  resetOnboardingState,
  resolveStartupSettingsNeeded,
  resolveOpenAiApiKeyPatch,
  saveUserSettings,
  touchRecentApp
} from "../../src/main/userSettings";

describe("userSettings", () => {
  it("returns defaults when no settings file exists", () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-settings-"));

    const settings = loadUserSettings(settingsDir);

    expect(settings.episodeIdleSplitHours).toBe(4);
    expect(settings.onboarding).toEqual({
      hasSeenOnboarding: true,
      completedOnboarding: true,
      lastCompletedStep: "done",
      firstConversationShown: true
    });
    expect(settings.inference.inferenceBackend).toBe("openai");
    expect(settings.inference.selfHostedBaseUrl).toBe("http://127.0.0.1:8001/v1");
    expect(settings.inference.selfHostedModel).toBe("qwen3-vl-8b-instruct");
    expect(settings.openaiApiKey).toBeUndefined();
  });

  it("persists episode idle split hours to disk", () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-settings-"));

    saveUserSettings(settingsDir, {
      episodeIdleSplitHours: 1.5
    });

    const saved = JSON.parse(readFileSync(join(settingsDir, "settings.json"), "utf8")) as {
      episodeIdleSplitHours: number;
    };
    expect(saved.episodeIdleSplitHours).toBe(1.5);
    expect(loadUserSettings(settingsDir).episodeIdleSplitHours).toBe(1.5);
  });

  it("round-trips onboarding state and an optional stored OpenAI API key", () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-settings-"));

    const saved = saveUserSettings(settingsDir, {
      onboarding: {
        hasSeenOnboarding: true,
        completedOnboarding: false,
        lastCompletedStep: "tts",
        firstConversationShown: false
      },
      openaiApiKey: "sk-test"
    });

    expect(saved.onboarding).toEqual({
      hasSeenOnboarding: true,
      completedOnboarding: false,
      lastCompletedStep: "tts",
      firstConversationShown: false
    });
    expect(loadUserSettings(settingsDir).openaiApiKey).toBe("sk-test");
  });

  it("clears a stored OpenAI API key when saved as an empty string", () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-settings-"));

    saveUserSettings(settingsDir, {
      openaiApiKey: "sk-test"
    });
    saveUserSettings(settingsDir, {
      openaiApiKey: ""
    });

    expect(loadUserSettings(settingsDir).openaiApiKey).toBeUndefined();
  });

  it("persists self-hosted inference settings", () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-settings-"));

    const saved = saveUserSettings(settingsDir, {
      inference: {
        inferenceBackend: "self_hosted",
        selfHostedBaseUrl: " http://127.0.0.1:8001/v1 ",
        selfHostedModel: " qwen3-vl-8b-instruct ",
        selfHostedApiKey: " self-hosted-secret "
      }
    });

    expect(saved.inference).toEqual({
      inferenceBackend: "self_hosted",
      selfHostedBaseUrl: "http://127.0.0.1:8001/v1",
      selfHostedModel: "qwen3-vl-8b-instruct",
      selfHostedApiKey: "self-hosted-secret"
    });
    expect(loadUserSettings(settingsDir).inference).toEqual(saved.inference);
  });
});

describe("screenWhitelist", () => {
  it("defaults to empty array when no settings file exists", () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-settings-"));
    const settings = loadUserSettings(settingsDir);
    expect(settings.screenWhitelist).toEqual([]);
  });

  it("persists and loads screenWhitelist", () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-settings-"));
    saveUserSettings(settingsDir, { screenWhitelist: ["Code", "Chrome"] });
    expect(loadUserSettings(settingsDir).screenWhitelist).toEqual(["Code", "Chrome"]);
  });
});

describe("recentForegroundApps", () => {
  it("defaults to empty array", () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-settings-"));
    expect(loadUserSettings(settingsDir).recentForegroundApps).toEqual([]);
  });

  it("persists recentForegroundApps", () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-settings-"));
    saveUserSettings(settingsDir, { recentForegroundApps: ["Code", "Chrome"] });
    expect(loadUserSettings(settingsDir).recentForegroundApps).toEqual(["Code", "Chrome"]);
  });
});

describe("touchRecentApp", () => {
  it("adds a new app to the list", () => {
    expect(touchRecentApp([], "Code")).toEqual(["Code"]);
  });

  it("moves an existing app to the end", () => {
    expect(touchRecentApp(["Chrome", "Code", "Slack"], "Chrome")).toEqual(["Code", "Slack", "Chrome"]);
  });

  it("deduplicates case-insensitively", () => {
    expect(touchRecentApp(["code"], "Code")).toEqual(["Code"]);
  });

  it("caps at 30 entries, evicting oldest", () => {
    const apps = Array.from({ length: 30 }, (_, i) => `App${i}`);
    const result = touchRecentApp(apps, "NewApp");
    expect(result).toHaveLength(30);
    expect(result[0]).toBe("App1");
    expect(result[29]).toBe("NewApp");
  });
});

describe("malformed settings", () => {
  it("sanitizes array fields when loading and keeps touchRecentApp safe", () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-settings-"));
    writeFileSync(
      join(settingsDir, "settings.json"),
      JSON.stringify(
        {
          episodeIdleSplitHours: 2,
          screenWhitelist: ["Code", 42, null, { name: "Chrome" }],
          recentForegroundApps: [true, "Slack", 7],
          onboarding: {
            hasSeenOnboarding: true,
            completedOnboarding: false,
            lastCompletedStep: "api_key",
            firstConversationShown: false
          }
        },
        null,
        2
      ),
      "utf8"
    );

    const settings = loadUserSettings(settingsDir);

    expect(settings.screenWhitelist).toEqual(["Code"]);
    expect(settings.recentForegroundApps).toEqual(["Slack"]);
    expect(touchRecentApp(settings.recentForegroundApps, "Chrome")).toEqual(["Slack", "Chrome"]);
  });

  it("normalizes malformed inference settings to safe defaults", () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-settings-"));
    writeFileSync(
      join(settingsDir, "settings.json"),
      JSON.stringify(
        {
          inference: {
            inferenceBackend: "totally_custom",
            selfHostedBaseUrl: 42,
            selfHostedModel: null,
            selfHostedApiKey: false
          }
        },
        null,
        2
      ),
      "utf8"
    );

    expect(loadUserSettings(settingsDir).inference).toMatchObject({
      inferenceBackend: "openai",
      selfHostedBaseUrl: "http://127.0.0.1:8001/v1",
      selfHostedModel: "qwen3-vl-8b-instruct"
    });
  });
});

describe("onboarding snapshot", () => {
  it("reports stored API key metadata when the key is saved locally", () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-settings-"));
    saveUserSettings(settingsDir, {
      openaiApiKey: "sk-test"
    });

    expect(
      getOnboardingSnapshot(loadUserSettings(settingsDir), { OPENAI_API_KEY: "" })
    ).toEqual({
      onboarding: {
        hasSeenOnboarding: true,
        completedOnboarding: true,
        lastCompletedStep: "done",
        firstConversationShown: true
      },
      inferenceBackend: "openai",
      apiKeyConfigured: true,
      effectiveOpenAiApiKeySource: "stored"
    });
  });

  it("reports env API key metadata when only the process env has a key", () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-settings-"));

    expect(
      getOnboardingSnapshot(loadUserSettings(settingsDir), { OPENAI_API_KEY: "sk-env" })
    ).toEqual({
      onboarding: {
        hasSeenOnboarding: true,
        completedOnboarding: true,
        lastCompletedStep: "done",
        firstConversationShown: true
      },
      inferenceBackend: "openai",
      apiKeyConfigured: true,
      effectiveOpenAiApiKeySource: "env"
    });
  });

  it("reports no API key metadata when neither source is configured", () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-settings-"));

    expect(
      getOnboardingSnapshot(loadUserSettings(settingsDir), { OPENAI_API_KEY: "" })
    ).toEqual({
      onboarding: {
        hasSeenOnboarding: true,
        completedOnboarding: true,
        lastCompletedStep: "done",
        firstConversationShown: true
      },
      inferenceBackend: "openai",
      apiKeyConfigured: false,
      effectiveOpenAiApiKeySource: "none"
    });
  });

  it("includes the current inference backend so onboarding can adapt to self-hosted mode", () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-settings-"));
    const settings = saveUserSettings(settingsDir, {
      inference: {
        inferenceBackend: "self_hosted",
        selfHostedBaseUrl: "http://127.0.0.1:8001/v1",
        selfHostedModel: "qwen3-vl-8b-instruct"
      }
    });

    expect(getOnboardingSnapshot(settings, { OPENAI_API_KEY: "" })).toEqual({
      onboarding: {
        hasSeenOnboarding: true,
        completedOnboarding: true,
        lastCompletedStep: "done",
        firstConversationShown: true
      },
      inferenceBackend: "self_hosted",
      apiKeyConfigured: false,
      effectiveOpenAiApiKeySource: "none"
    });
  });
});

describe("openai api key onboarding patch", () => {
  it("treats an omitted key as no runtime update", () => {
    expect(resolveOpenAiApiKeyPatch({})).toEqual({
      shouldUpdateRuntimeKey: false
    });
  });

  it("treats an explicit empty key as a clear operation", () => {
    expect(resolveOpenAiApiKeyPatch({ openaiApiKey: "" })).toEqual({
      shouldUpdateRuntimeKey: true,
      openaiApiKey: ""
    });
  });
});

describe("startup settings-needed copy", () => {
  it("marks persona as unavailable in default openai mode without an OpenAI key", () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-settings-"));

    expect(resolveStartupSettingsNeeded(loadUserSettings(settingsDir), { OPENAI_API_KEY: "" })).toEqual({
      provider: "persona",
      message: "需要配置 OPENAI_API_KEY 才能正常使用对话、语音和屏幕理解功能。请在新手引导、设置页或 .env 文件中设置后重启应用。"
    });
  });

  it("marks voice input as unavailable in self-hosted mode without an OpenAI key", () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-settings-"));
    const settings = saveUserSettings(settingsDir, {
      inference: {
        inferenceBackend: "self_hosted"
      }
    });

    expect(resolveStartupSettingsNeeded(settings, { OPENAI_API_KEY: "" })).toEqual({
      provider: "asr",
      message: "当前已切换到 Self-hosted 推理模式，文字输入和屏幕理解仍可使用；如需语音输入，请配置 OPENAI_API_KEY。"
    });
  });
});

describe("resetOnboardingState", () => {
  it("resets onboarding flags without changing other persisted values", () => {
    const current = loadUserSettings(mkdtempSync(join(tmpdir(), "awa-subaru-settings-")));
    const next = resetOnboardingState({
      ...current,
      onboarding: {
        hasSeenOnboarding: true,
        completedOnboarding: true,
        lastCompletedStep: "done",
        firstConversationShown: true
      },
      openaiApiKey: "sk-test"
    });

    expect(next).toEqual({
      hasSeenOnboarding: false,
      completedOnboarding: false,
      lastCompletedStep: null,
      firstConversationShown: false
    });
  });
});
