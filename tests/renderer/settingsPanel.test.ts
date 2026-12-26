// @vitest-environment jsdom

import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../src/renderer/microphoneCapture.js", () => ({
  createMicrophoneCaptureDevice: vi.fn(() => undefined)
}));

vi.mock("../../src/renderer/petRendererController.js", () => ({
  createPetRendererController: vi.fn(() => ({
    handleRuntimeEvent: vi.fn()
  }))
}));

vi.mock("../../src/renderer/voiceControl.js", () => ({
  configureVoiceControl: vi.fn()
}));

vi.mock("../../src/renderer/notifications/captureBubble.js", () => ({
  createCaptureBubbleController: vi.fn(() => ({
    handleBlocked: vi.fn(() => null)
  }))
}));

const petShellMarkup = `
  <main id="pet-shell" class="pet-shell" data-state="idle" data-mood="calm">
    <p id="pet-hint">我已经在桌面等你了。</p>
    <button id="record-button" type="button">按住聆听</button>
    <input id="text-input" type="text" />
    <button id="send-button" type="button">送出</button>
    <button id="screen-button" type="button">看看屏幕</button>
    <button id="region-screen-button" type="button">选区截图</button>
    <button id="settings-button" type="button">设置</button>
    <section id="settings-panel" hidden>
      <div>
        <button id="input-policy-open" type="button">开放</button>
        <button id="input-policy-work" type="button">工作</button>
        <button id="input-policy-privacy" type="button">隐私</button>
        <button id="restore-input-policy-button" type="button">恢复默认</button>
      </div>
      <button id="replay-onboarding-button" type="button">重新体验新手引导</button>
      <label><input id="input-policy-text-enabled" type="checkbox" /></label>
      <label><input id="input-policy-voice-enabled" type="checkbox" /></label>
      <label><input id="input-policy-manual-screen-enabled" type="checkbox" /></label>
      <label><input id="input-policy-region-screen-enabled" type="checkbox" /></label>
      <label><input id="input-policy-implicit-screen-enabled" type="checkbox" /></label>
      <div id="whitelist-editor" class="settings-field whitelist-editor" hidden>
        <div class="whitelist-header">
          <span>应用白名单</span>
          <span id="whitelist-status-badge" class="whitelist-badge">未启用</span>
        </div>
        <div id="whitelist-hint" class="whitelist-hint" hidden>白名单为空，隐式截图不受限制。添加应用以限制范围。</div>
        <div id="whitelist-tags" class="whitelist-tags"></div>
        <div class="whitelist-input-row">
          <input id="whitelist-input" type="text" placeholder="添加应用名..." />
          <button id="whitelist-add-button" type="button">添加</button>
        </div>
        <div id="whitelist-recent-label" class="whitelist-recent-label" hidden>最近使用:</div>
        <div id="whitelist-recent-apps" class="whitelist-recent-apps"></div>
      </div>
      <input id="episode-idle-split-hours" type="number" value="4" />
      <button id="save-settings-button" type="button">保存</button>
    </section>
  </main>
`;

const settingsWindowMarkup = `
  <div class="settings-layout">
    <nav class="settings-sidebar">
      <button class="sidebar-item active" data-category="general" type="button">通用</button>
      <button class="sidebar-item" data-category="voice" type="button">语音</button>
    </nav>
    <main class="settings-content">
      <section id="section-general" class="settings-section active">
        <label><input type="radio" name="inference-backend" value="openai" /></label>
        <label><input type="radio" name="inference-backend" value="self_hosted" /></label>
        <div id="self-hosted-settings" hidden>
          <input id="self-hosted-base-url" type="url" />
          <input id="self-hosted-model" type="text" />
          <input id="self-hosted-api-key" type="text" />
        </div>
        <button id="replay-onboarding-button" type="button">重新体验新手引导</button>
        <button id="save-general-settings-button" type="button">保存通用设置</button>
      </section>
      <section id="section-voice" class="settings-section">
        <input type="radio" name="tts-engine" value="qwen_local" checked />
        <div id="engine-local-section"></div>
        <div id="engine-cloud-section"></div>
        <div id="engine-system-section"></div>
        <input id="local-ws-url" type="url" />
        <select id="local-profile"><option value="default">default</option></select>
        <input id="cloud-voice-id" type="text" />
        <input id="cloud-api-key" type="text" />
        <span id="status-dot"></span>
        <span id="status-text"></span>
        <button id="health-check-button" type="button">检测连接</button>
        <button id="save-button" type="button">保存设置</button>
        <button id="audition-button" type="button">试听效果</button>
      </section>
    </main>
  </div>
`;

describe("renderer settings panel", () => {
  beforeEach(() => {
    vi.resetModules();
    document.body.innerHTML = petShellMarkup;
  });

  it("submits episode idle split hours through updateSettings", async () => {
    const updateSettings = vi.fn();
    const onRuntimeEvent = vi.fn(() => () => undefined);
    window.desktopCompanion = {
      startRecording: vi.fn(),
      stopRecording: vi.fn(),
      submitText: vi.fn(),
      submitContextEvents: vi.fn(),
      captureAndSubmitScreenContext: vi.fn(async () => undefined),
      getSettings: vi.fn(async () => ({
        episode_idle_split_hours: 4,
        screen_whitelist: [],
        recent_foreground_apps: []
      })),
      updateSettings,
      getInputPolicy: vi.fn(async () => ({
        preset: "work",
        textEnabled: true,
        voiceEnabled: true,
        manualScreenEnabled: true,
        regionScreenEnabled: true,
        implicitScreenEnabled: true,
        whitelistActive: true
      })),
      updateInputPolicy: vi.fn(async () => ({
        preset: "work",
        textEnabled: true,
        voiceEnabled: true,
        manualScreenEnabled: true,
        regionScreenEnabled: true,
        implicitScreenEnabled: true,
        whitelistActive: true
      })),
      onRuntimeEvent,
      onScreenCaptureBlocked: vi.fn(() => () => undefined),
      requestRegionScreenCapture: vi.fn(async () => ({ ok: false, reason: "cancelled" }))
    };

    await import("../../src/renderer/index.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));

    const input = document.querySelector<HTMLInputElement>("#episode-idle-split-hours");
    const saveButton = document.querySelector<HTMLButtonElement>("#save-settings-button");
    if (!input || !saveButton) {
      throw new Error("settings controls missing");
    }

    input.value = "1.5";
    saveButton.click();

    expect(updateSettings).toHaveBeenCalledWith({
      episode_idle_split_hours: 1.5
    });
  });

  it("hydrates the saved idle split hours into the settings input", async () => {
    window.desktopCompanion = {
      startRecording: vi.fn(),
      stopRecording: vi.fn(),
      submitText: vi.fn(),
      submitContextEvents: vi.fn(),
      captureAndSubmitScreenContext: vi.fn(async () => undefined),
      getSettings: vi.fn(async () => ({
        episode_idle_split_hours: 2.5,
        screen_whitelist: [],
        recent_foreground_apps: []
      })),
      updateSettings: vi.fn(),
      getInputPolicy: vi.fn(async () => ({
        preset: "privacy",
        textEnabled: true,
        voiceEnabled: false,
        manualScreenEnabled: false,
        regionScreenEnabled: false,
        implicitScreenEnabled: false,
        whitelistActive: false
      })),
      updateInputPolicy: vi.fn(async () => ({
        preset: "privacy",
        textEnabled: true,
        voiceEnabled: false,
        manualScreenEnabled: false,
        regionScreenEnabled: false,
        implicitScreenEnabled: false,
        whitelistActive: false
      })),
      onRuntimeEvent: vi.fn(() => () => undefined),
      onScreenCaptureBlocked: vi.fn(() => () => undefined),
      requestRegionScreenCapture: vi.fn(async () => ({ ok: false, reason: "cancelled" }))
    };

    await import("../../src/renderer/index.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));
    await Promise.resolve();

    const input = document.querySelector<HTMLInputElement>("#episode-idle-split-hours");
    expect(input?.value).toBe("2.5");
  });

  it("hydrates the resolved input policy and disables disallowed controls", async () => {
    window.desktopCompanion = {
      startRecording: vi.fn(),
      stopRecording: vi.fn(),
      submitText: vi.fn(),
      submitContextEvents: vi.fn(),
      captureAndSubmitScreenContext: vi.fn(async () => undefined),
      getSettings: vi.fn(async () => ({
        episode_idle_split_hours: 4,
        screen_whitelist: [],
        recent_foreground_apps: []
      })),
      updateSettings: vi.fn(),
      getInputPolicy: vi.fn(async () => ({
        preset: "privacy",
        textEnabled: true,
        voiceEnabled: false,
        manualScreenEnabled: false,
        regionScreenEnabled: false,
        implicitScreenEnabled: false,
        whitelistActive: false
      })),
      updateInputPolicy: vi.fn(async () => ({
        preset: "privacy",
        textEnabled: true,
        voiceEnabled: false,
        manualScreenEnabled: false,
        regionScreenEnabled: false,
        implicitScreenEnabled: false,
        whitelistActive: false
      })),
      onRuntimeEvent: vi.fn(() => () => undefined),
      onScreenCaptureBlocked: vi.fn(() => () => undefined),
      requestRegionScreenCapture: vi.fn(async () => ({ ok: false, reason: "cancelled" }))
    };

    await import("../../src/renderer/index.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));
    await Promise.resolve();

    expect(document.querySelector<HTMLButtonElement>("#screen-button")?.disabled).toBe(true);
    expect(document.querySelector<HTMLButtonElement>("#region-screen-button")?.disabled).toBe(true);
    expect(document.querySelector<HTMLInputElement>("#input-policy-voice-enabled")?.checked).toBe(false);
  });

  it("sends an empty override object when the user switches presets", async () => {
    const updateInputPolicy = vi.fn(async () => ({
      preset: "privacy",
      textEnabled: true,
      voiceEnabled: false,
      manualScreenEnabled: false,
      regionScreenEnabled: false,
      implicitScreenEnabled: false,
      whitelistActive: false
    }));

    window.desktopCompanion = {
      startRecording: vi.fn(),
      stopRecording: vi.fn(),
      submitText: vi.fn(),
      submitContextEvents: vi.fn(),
      captureAndSubmitScreenContext: vi.fn(async () => undefined),
      getSettings: vi.fn(async () => ({
        episode_idle_split_hours: 4,
        screen_whitelist: [],
        recent_foreground_apps: []
      })),
      updateSettings: vi.fn(),
      getInputPolicy: vi.fn(async () => ({
        preset: "work",
        textEnabled: true,
        voiceEnabled: true,
        manualScreenEnabled: true,
        regionScreenEnabled: true,
        implicitScreenEnabled: true,
        whitelistActive: true
      })),
      updateInputPolicy,
      onRuntimeEvent: vi.fn(() => () => undefined),
      onScreenCaptureBlocked: vi.fn(() => () => undefined),
      requestRegionScreenCapture: vi.fn(async () => ({ ok: false, reason: "cancelled" }))
    };

    await import("../../src/renderer/index.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));
    await Promise.resolve();

    const privacyButton = document.querySelector<HTMLButtonElement>("#input-policy-privacy");
    privacyButton?.click();

    expect(updateInputPolicy).toHaveBeenCalledWith({
      preset: "privacy",
      overrides: {}
    });
  });

  it("shows whitelist editor when implicit screen is enabled with whitelistActive", async () => {
    window.desktopCompanion = {
      startRecording: vi.fn(),
      stopRecording: vi.fn(),
      submitText: vi.fn(),
      submitContextEvents: vi.fn(),
      captureAndSubmitScreenContext: vi.fn(async () => undefined),
      getSettings: vi.fn(async () => ({
        episode_idle_split_hours: 4,
        screen_whitelist: ["Code"],
        recent_foreground_apps: ["Slack", "Code"]
      })),
      updateSettings: vi.fn(),
      getInputPolicy: vi.fn(async () => ({
        preset: "work",
        textEnabled: true,
        voiceEnabled: true,
        manualScreenEnabled: true,
        regionScreenEnabled: true,
        implicitScreenEnabled: true,
        whitelistActive: true
      })),
      updateInputPolicy: vi.fn(async () => ({
        preset: "work",
        textEnabled: true,
        voiceEnabled: true,
        manualScreenEnabled: true,
        regionScreenEnabled: true,
        implicitScreenEnabled: true,
        whitelistActive: true
      })),
      onRuntimeEvent: vi.fn(() => () => undefined),
      onScreenCaptureBlocked: vi.fn(() => () => undefined),
      requestRegionScreenCapture: vi.fn(async () => ({ ok: false as const, reason: "cancelled" as const }))
    };

    await import("../../src/renderer/index.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));
    await Promise.resolve();

    const editor = document.querySelector<HTMLElement>("#whitelist-editor");
    expect(editor?.hidden).toBe(false);

    const badge = document.querySelector<HTMLElement>("#whitelist-status-badge");
    expect(badge?.textContent).toBe("生效中");

    const tags = document.querySelector<HTMLElement>("#whitelist-tags");
    expect(tags?.textContent).toContain("Code");

    const recentApps = document.querySelector<HTMLElement>("#whitelist-recent-apps");
    expect(recentApps?.textContent).toContain("Slack");
    expect(recentApps?.textContent).not.toContain("Code");
  });

  it("replays onboarding from the general settings card", async () => {
    const resetOnboarding = vi.fn(async () => ({
      onboarding_completed: false,
      onboarding_step: "welcome"
    }));

    window.desktopCompanion = {
      startRecording: vi.fn(),
      stopRecording: vi.fn(),
      submitText: vi.fn(),
      submitContextEvents: vi.fn(),
      captureAndSubmitScreenContext: vi.fn(async () => undefined),
      getSettings: vi.fn(async () => ({
        episode_idle_split_hours: 4,
        screen_whitelist: [],
        recent_foreground_apps: []
      })),
      updateSettings: vi.fn(),
      getInputPolicy: vi.fn(async () => ({
        preset: "work",
        textEnabled: true,
        voiceEnabled: true,
        manualScreenEnabled: true,
        regionScreenEnabled: true,
        implicitScreenEnabled: true,
        whitelistActive: true
      })),
      updateInputPolicy: vi.fn(async () => ({
        preset: "work",
        textEnabled: true,
        voiceEnabled: true,
        manualScreenEnabled: true,
        regionScreenEnabled: true,
        implicitScreenEnabled: true,
        whitelistActive: true
      })),
      onRuntimeEvent: vi.fn(() => () => undefined),
      onScreenCaptureBlocked: vi.fn(() => () => undefined),
      requestRegionScreenCapture: vi.fn(async () => ({ ok: false, reason: "cancelled" })),
      getTtsSettings: vi.fn(async () => ({
        ttsProvider: "qwen_local",
        ttsStreamingEnabled: true,
        ttsFallbackEnabled: true,
        ttsTargetModel: "qwen3",
        ttsLocalWsUrl: "ws://127.0.0.1:9100",
        ttsLocalProfile: "default"
      })),
      updateTtsSettings: vi.fn(),
      ttsHealthCheck: vi.fn(),
      ttsAudition: vi.fn(),
      openSettingsWindow: vi.fn(),
      getOnboardingState: vi.fn(),
      updateOnboardingState: vi.fn(),
      resetOnboarding
    } as unknown as typeof window.desktopCompanion;

    await import("../../src/renderer/index.ts");
    await import("../../src/renderer/settingsPanel.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));

    const replayButton = document.querySelector<HTMLButtonElement>("#replay-onboarding-button");
    if (!replayButton) {
      throw new Error("replay onboarding button missing");
    }

    replayButton.click();
    await Promise.resolve();

    expect(resetOnboarding).toHaveBeenCalledTimes(1);
    expect(replayButton.textContent).toBe("已重置引导 ✓");
    expect(replayButton.disabled).toBe(true);
  });

  it("shows self-hosted fields when the backend switches away from openai", async () => {
    document.body.innerHTML = `${petShellMarkup}${settingsWindowMarkup}`;

    window.desktopCompanion = {
      getSettings: vi.fn(async () => ({
        episode_idle_split_hours: 4,
        screen_whitelist: [],
        recent_foreground_apps: [],
        inference_backend: "openai",
        self_hosted_base_url: "http://127.0.0.1:8001/v1",
        self_hosted_model: "qwen3-vl-8b-instruct",
        self_hosted_api_key: ""
      })),
      getTtsSettings: vi.fn(async () => ({
        ttsProvider: "qwen_local",
        ttsStreamingEnabled: true,
        ttsFallbackEnabled: true,
        ttsTargetModel: "qwen3",
        ttsLocalWsUrl: "ws://127.0.0.1:9100",
        ttsLocalProfile: "default"
      })),
      updateSettings: vi.fn(),
      updateTtsSettings: vi.fn(),
      ttsHealthCheck: vi.fn(async () => ({ connected: false, profiles: [] })),
      ttsAudition: vi.fn(),
      resetOnboarding: vi.fn(async () => ({
        onboarding: {
          hasSeenOnboarding: true,
          completedOnboarding: false,
          lastCompletedStep: null,
          firstConversationShown: false
        },
        apiKeyConfigured: false,
        effectiveOpenAiApiKeySource: "none"
      })),
      startRecording: vi.fn(),
      stopRecording: vi.fn(),
      submitText: vi.fn(),
      submitContextEvents: vi.fn(),
      captureAndSubmitScreenContext: vi.fn(async () => undefined),
      requestRegionScreenCapture: vi.fn(async () => ({ ok: false, reason: "cancelled" })),
      getOnboardingState: vi.fn(),
      updateOnboardingState: vi.fn(),
      onOpenOnboarding: vi.fn(() => () => undefined),
      getInputPolicy: vi.fn(async () => ({
        preset: "work",
        textEnabled: true,
        voiceEnabled: true,
        manualScreenEnabled: true,
        regionScreenEnabled: true,
        implicitScreenEnabled: true,
        whitelistActive: true
      })),
      updateInputPolicy: vi.fn(async () => ({
        preset: "work",
        textEnabled: true,
        voiceEnabled: true,
        manualScreenEnabled: true,
        regionScreenEnabled: true,
        implicitScreenEnabled: true,
        whitelistActive: true
      })),
      onRuntimeEvent: vi.fn(() => () => undefined),
      openSettingsWindow: vi.fn(),
      onScreenCaptureBlocked: vi.fn(() => () => undefined)
    } as unknown as typeof window.desktopCompanion;

    await import("../../src/renderer/settingsPanel.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));
    await Promise.resolve();

    const container = document.querySelector<HTMLElement>("#self-hosted-settings");
    const selfHostedRadio = document.querySelector<HTMLInputElement>("input[value='self_hosted']");
    if (!container || !selfHostedRadio) {
      throw new Error("self-hosted controls missing");
    }

    expect(container.hidden).toBe(true);

    selfHostedRadio.checked = true;
    selfHostedRadio.dispatchEvent(new Event("change"));

    expect(container.hidden).toBe(false);
  });

  it("saves backend selection and self-hosted fields through updateSettings", async () => {
    document.body.innerHTML = `${petShellMarkup}${settingsWindowMarkup}`;

    const updateSettings = vi.fn();
    window.desktopCompanion = {
      getSettings: vi.fn(async () => ({
        episode_idle_split_hours: 4,
        screen_whitelist: [],
        recent_foreground_apps: [],
        inference_backend: "openai",
        self_hosted_base_url: "http://127.0.0.1:8001/v1",
        self_hosted_model: "qwen3-vl-8b-instruct",
        self_hosted_api_key: ""
      })),
      getTtsSettings: vi.fn(async () => ({
        ttsProvider: "qwen_local",
        ttsStreamingEnabled: true,
        ttsFallbackEnabled: true,
        ttsTargetModel: "qwen3",
        ttsLocalWsUrl: "ws://127.0.0.1:9100",
        ttsLocalProfile: "default"
      })),
      updateSettings,
      updateTtsSettings: vi.fn(),
      ttsHealthCheck: vi.fn(async () => ({ connected: false, profiles: [] })),
      ttsAudition: vi.fn(),
      resetOnboarding: vi.fn(async () => ({
        onboarding: {
          hasSeenOnboarding: true,
          completedOnboarding: false,
          lastCompletedStep: null,
          firstConversationShown: false
        },
        apiKeyConfigured: false,
        effectiveOpenAiApiKeySource: "none"
      })),
      startRecording: vi.fn(),
      stopRecording: vi.fn(),
      submitText: vi.fn(),
      submitContextEvents: vi.fn(),
      captureAndSubmitScreenContext: vi.fn(async () => undefined),
      requestRegionScreenCapture: vi.fn(async () => ({ ok: false, reason: "cancelled" })),
      getOnboardingState: vi.fn(),
      updateOnboardingState: vi.fn(),
      onOpenOnboarding: vi.fn(() => () => undefined),
      getInputPolicy: vi.fn(async () => ({
        preset: "work",
        textEnabled: true,
        voiceEnabled: true,
        manualScreenEnabled: true,
        regionScreenEnabled: true,
        implicitScreenEnabled: true,
        whitelistActive: true
      })),
      updateInputPolicy: vi.fn(async () => ({
        preset: "work",
        textEnabled: true,
        voiceEnabled: true,
        manualScreenEnabled: true,
        regionScreenEnabled: true,
        implicitScreenEnabled: true,
        whitelistActive: true
      })),
      onRuntimeEvent: vi.fn(() => () => undefined),
      openSettingsWindow: vi.fn(),
      onScreenCaptureBlocked: vi.fn(() => () => undefined)
    } as unknown as typeof window.desktopCompanion;

    await import("../../src/renderer/settingsPanel.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));
    await Promise.resolve();

    const selfHostedRadio = document.querySelector<HTMLInputElement>("input[value='self_hosted']");
    const baseUrlInput = document.querySelector<HTMLInputElement>("#self-hosted-base-url");
    const modelInput = document.querySelector<HTMLInputElement>("#self-hosted-model");
    const apiKeyInput = document.querySelector<HTMLInputElement>("#self-hosted-api-key");
    const saveButton = document.querySelector<HTMLButtonElement>("#save-general-settings-button");
    if (!selfHostedRadio || !baseUrlInput || !modelInput || !apiKeyInput || !saveButton) {
      throw new Error("general backend controls missing");
    }

    selfHostedRadio.checked = true;
    selfHostedRadio.dispatchEvent(new Event("change"));
    baseUrlInput.value = " http://127.0.0.1:8001/v1 ";
    modelInput.value = " qwen3-vl-8b-instruct ";
    apiKeyInput.value = " local-secret ";

    saveButton.click();

    expect(updateSettings).toHaveBeenCalledWith({
      inference_backend: "self_hosted",
      self_hosted_base_url: "http://127.0.0.1:8001/v1",
      self_hosted_model: "qwen3-vl-8b-instruct",
      self_hosted_api_key: "local-secret"
    });
  });
});
