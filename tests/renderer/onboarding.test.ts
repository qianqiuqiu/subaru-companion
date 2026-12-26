// @vitest-environment jsdom

import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../src/renderer/microphoneCapture.js", () => ({
  createMicrophoneCaptureDevice: vi.fn(() => undefined)
}));

vi.mock("../../src/renderer/petRendererController.js", () => ({
  createPetRendererController: vi.fn(() => ({
    handleRuntimeEvent: vi.fn((event) => {
      if (event.type !== "runtime:state-updated") {
        return;
      }

      const shell = document.querySelector<HTMLElement>("#pet-shell");
      const hint = document.querySelector<HTMLElement>("#pet-hint");
      if (shell) {
        shell.dataset.state = event.state;
        shell.dataset.mood = event.moodTag;
      }
      if (hint) {
        hint.textContent = event.hint ?? "我在这里。";
      }
    })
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

type OnboardingSnapshot = {
  onboarding: {
    hasSeenOnboarding: boolean;
    completedOnboarding: boolean;
    lastCompletedStep: "api_key" | "tts" | "done" | null;
    firstConversationShown: boolean;
  };
  inferenceBackend: "openai" | "self_hosted";
  apiKeyConfigured: boolean;
  effectiveOpenAiApiKeySource: "stored" | "env" | "none";
};

const defaultSnapshot = (): OnboardingSnapshot => ({
  onboarding: {
    hasSeenOnboarding: false,
    completedOnboarding: false,
    lastCompletedStep: null,
    firstConversationShown: false
  },
  inferenceBackend: "openai",
  apiKeyConfigured: false,
  effectiveOpenAiApiKeySource: "none"
});

const defaultTtsSettings = {
  ttsProvider: "qwen_local" as const,
  ttsStreamingEnabled: true,
  ttsFallbackEnabled: true,
  ttsTargetModel: "qwen3",
  ttsLocalWsUrl: "ws://127.0.0.1:9100",
  ttsLocalProfile: "default"
};

const renderShell = (): void => {
  document.body.innerHTML = `
    <main id="pet-shell" class="pet-shell" data-state="idle" data-mood="calm">
      <section class="pet-stage">
        <div class="pet-card">
          <span id="pet-status">idle · 待机</span>
          <p id="pet-hint">我已经在桌面等你了。</p>
          <button id="record-button" type="button">按住聆听</button>
          <div class="text-row">
            <input id="text-input" type="text" />
            <button id="send-button" type="button">送出</button>
          </div>
          <div class="toolbar">
            <button id="screen-button" type="button">看看屏幕</button>
            <button id="region-screen-button" type="button">选区截图</button>
            <button id="settings-button" type="button">设置</button>
            <button id="open-settings-window-button" type="button">⚙</button>
          </div>
          <section id="settings-panel" hidden>
            <button id="input-policy-open" type="button">开放</button>
            <button id="input-policy-work" type="button">工作</button>
            <button id="input-policy-privacy" type="button">隐私</button>
            <button id="restore-input-policy-button" type="button">恢复默认</button>
            <input id="input-policy-text-enabled" type="checkbox" />
            <input id="input-policy-voice-enabled" type="checkbox" />
            <input id="input-policy-manual-screen-enabled" type="checkbox" />
            <input id="input-policy-region-screen-enabled" type="checkbox" />
            <input id="input-policy-implicit-screen-enabled" type="checkbox" />
            <div id="whitelist-editor" hidden>
              <span id="whitelist-status-badge"></span>
              <div id="whitelist-hint" hidden></div>
              <div id="whitelist-tags"></div>
              <input id="whitelist-input" type="text" />
              <button id="whitelist-add-button" type="button">添加</button>
              <div id="whitelist-recent-label" hidden></div>
              <div id="whitelist-recent-apps"></div>
            </div>
            <input id="episode-idle-split-hours" type="number" value="4" />
            <button id="save-settings-button" type="button">保存</button>
          </section>

          <section id="onboarding-overlay" class="onboarding-overlay" hidden aria-live="polite">
            <div class="onboarding-backdrop"></div>
            <div class="onboarding-panel" role="dialog" aria-modal="true">
              <button id="onboarding-close-button" class="onboarding-close-button" type="button" aria-label="关闭新手引导">
                稍后
              </button>

              <div class="onboarding-mascot" aria-hidden="true">
                <div class="onboarding-mascot-figure">
                  <div class="onboarding-mascot-face">
                    <span class="onboarding-mascot-eye left"></span>
                    <span class="onboarding-mascot-eye right"></span>
                    <span class="onboarding-mascot-mouth"></span>
                  </div>
                </div>
              </div>

              <div class="onboarding-progress" aria-hidden="true">
                <span class="onboarding-progress-chip" data-onboarding-progress="api_key">API Key</span>
                <span class="onboarding-progress-chip" data-onboarding-progress="tts">语音</span>
                <span class="onboarding-progress-chip" data-onboarding-progress="done">完成</span>
              </div>

              <div data-onboarding-step="api_key">
                <span id="onboarding-api-key-status"></span>
                <input id="onboarding-api-key-input" type="password" />
                <button id="onboarding-api-key-skip" type="button">跳过</button>
                <button id="onboarding-api-key-primary" type="button">继续</button>
              </div>
              <div data-onboarding-step="tts" hidden>
                <input id="onboarding-tts-engine-local" type="radio" name="onboarding-tts-engine" value="qwen_local" />
                <input id="onboarding-tts-engine-cloud" type="radio" name="onboarding-tts-engine" value="qwen_realtime" />
                <input id="onboarding-tts-engine-system" type="radio" name="onboarding-tts-engine" value="windows_fallback" />
                <button id="onboarding-tts-skip" type="button">稍后</button>
                <button id="onboarding-tts-primary" type="button">继续</button>
              </div>
              <div data-onboarding-step="done" hidden>
                <button id="onboarding-done-primary" type="button">开始使用</button>
              </div>
            </div>
          </section>
        </div>
      </section>
    </main>
  `;
};

const flush = async (): Promise<void> => {
  await Promise.resolve();
  await Promise.resolve();
  await Promise.resolve();
};

const buildApi = (snapshot: OnboardingSnapshot = defaultSnapshot()) => {
  let runtimeListener: ((event: Parameters<NonNullable<typeof buildApi.lastRuntimeListener>>[0]) => void) | undefined;
  const onOpenOnboarding = vi.fn((listener: () => void) => {
    buildApi.lastOpenListener = listener;
    return () => undefined;
  });
  const updateOnboardingState = vi.fn(async (patch: Record<string, unknown>) => ({
    ...snapshot,
    onboarding: {
      ...snapshot.onboarding,
      ...patch
    }
  }));
  const api = {
    startRecording: vi.fn(),
    stopRecording: vi.fn(),
    submitText: vi.fn(),
    submitContextEvents: vi.fn(),
    captureAndSubmitScreenContext: vi.fn(async () => undefined),
    requestRegionScreenCapture: vi.fn(async () => ({ ok: false as const, reason: "cancelled" as const })),
    getSettings: vi.fn(async () => ({
      episode_idle_split_hours: 4,
      screen_whitelist: [],
      recent_foreground_apps: []
    })),
    updateSettings: vi.fn(),
    getOnboardingState: vi.fn(async () => snapshot),
    updateOnboardingState,
    resetOnboarding: vi.fn(async () => snapshot),
    onOpenOnboarding,
    getInputPolicy: vi.fn(async () => ({
      preset: "work" as const,
      textEnabled: true,
      voiceEnabled: true,
      manualScreenEnabled: true,
      regionScreenEnabled: true,
      implicitScreenEnabled: false,
      whitelistActive: false
    })),
    updateInputPolicy: vi.fn(async () => ({
      preset: "work" as const,
      textEnabled: true,
      voiceEnabled: true,
      manualScreenEnabled: true,
      regionScreenEnabled: true,
      implicitScreenEnabled: false,
      whitelistActive: false
    })),
    onRuntimeEvent: vi.fn((listener: typeof runtimeListener) => {
      runtimeListener = listener;
      buildApi.lastRuntimeListener = listener;
      return () => undefined;
    }),
    getTtsSettings: vi.fn(async () => defaultTtsSettings),
    updateTtsSettings: vi.fn(async () => defaultTtsSettings),
    ttsHealthCheck: vi.fn(async () => ({
      connected: true,
      profiles: [],
      model: "qwen3"
    })),
    ttsAudition: vi.fn(),
    openSettingsWindow: vi.fn(),
    onScreenCaptureBlocked: vi.fn(() => () => undefined)
  };

  return {
    api,
    updateOnboardingState,
    emitRuntimeEvent: (event: Parameters<NonNullable<typeof runtimeListener>>[0]) => runtimeListener?.(event)
  };
};

buildApi.lastOpenListener = undefined as (() => void) | undefined;
buildApi.lastRuntimeListener = undefined as ((event: unknown) => void) | undefined;

describe("renderer onboarding overlay", () => {
  beforeEach(() => {
    vi.resetModules();
    buildApi.lastOpenListener = undefined;
    renderShell();
  });

  it("auto-opens onboarding when it has not been seen and marks it seen", async () => {
    const { api, updateOnboardingState } = buildApi();
    window.desktopCompanion = api as unknown as typeof window.desktopCompanion;

    await import("../../src/renderer/index.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));
    await flush();

    expect(document.querySelector<HTMLElement>("#onboarding-overlay")?.hidden).toBe(false);
    expect(document.querySelector<HTMLElement>("[data-onboarding-step='api_key']")?.hidden).toBe(false);
    expect(updateOnboardingState).toHaveBeenCalledWith({
      hasSeenOnboarding: true
    });
  });

  it("starts from the tts step in self-hosted mode when OpenAI is only optional", async () => {
    const { api } = buildApi({
      ...defaultSnapshot(),
      inferenceBackend: "self_hosted"
    });
    window.desktopCompanion = api as unknown as typeof window.desktopCompanion;

    await import("../../src/renderer/index.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));
    await flush();

    expect(document.querySelector<HTMLElement>("#onboarding-overlay")?.hidden).toBe(false);
    expect(document.querySelector<HTMLElement>("[data-onboarding-step='api_key']")?.hidden).toBe(true);
    expect(document.querySelector<HTMLElement>("[data-onboarding-step='tts']")?.hidden).toBe(false);
  });

  it("does not auto-open onboarding after it has already been seen", async () => {
    const { api, updateOnboardingState } = buildApi({
      ...defaultSnapshot(),
      onboarding: {
        hasSeenOnboarding: true,
        completedOnboarding: false,
        lastCompletedStep: null,
        firstConversationShown: false
      }
    });
    window.desktopCompanion = api as unknown as typeof window.desktopCompanion;

    await import("../../src/renderer/index.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));
    await flush();

    expect(document.querySelector<HTMLElement>("#onboarding-overlay")?.hidden).toBe(true);
    expect(updateOnboardingState).not.toHaveBeenCalled();
  });

  it("shows the Subaru introduction once after onboarding is completed", async () => {
    const { api, updateOnboardingState } = buildApi({
      ...defaultSnapshot(),
      onboarding: {
        hasSeenOnboarding: true,
        completedOnboarding: true,
        lastCompletedStep: "done",
        firstConversationShown: false
      }
    });
    window.desktopCompanion = api as unknown as typeof window.desktopCompanion;

    await import("../../src/renderer/index.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));
    await flush();

    expect(document.querySelector<HTMLElement>("#pet-hint")?.textContent).toContain("我是安和昴");
    expect(updateOnboardingState).toHaveBeenCalledWith({
      firstConversationShown: true
    });

    const callsAfterFirstShow = updateOnboardingState.mock.calls.length;
    buildApi.lastRuntimeListener?.({
      type: "runtime:state-updated",
      state: "idle",
      moodTag: "calm"
    });
    await flush();

    expect(updateOnboardingState.mock.calls.length).toBe(callsAfterFirstShow);
  });

  it("defers the Subaru introduction until the runtime reaches a safe state", async () => {
    document.body.innerHTML = document.body.innerHTML.replace(
      "data-state=\"idle\"",
      "data-state=\"listening\""
    );
    const { api, updateOnboardingState, emitRuntimeEvent } = buildApi({
      ...defaultSnapshot(),
      onboarding: {
        hasSeenOnboarding: true,
        completedOnboarding: true,
        lastCompletedStep: "done",
        firstConversationShown: false
      }
    });
    window.desktopCompanion = api as unknown as typeof window.desktopCompanion;

    await import("../../src/renderer/index.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));
    await flush();

    expect(document.querySelector<HTMLElement>("#pet-hint")?.textContent).toBe("我已经在桌面等你了。");
    expect(updateOnboardingState).not.toHaveBeenCalledWith({
      firstConversationShown: true
    });

    emitRuntimeEvent({
      type: "runtime:state-updated",
      state: "thinking",
      moodTag: "focused"
    });
    await flush();

    expect(document.querySelector<HTMLElement>("#pet-hint")?.textContent).toBe("我在这里。");

    emitRuntimeEvent({
      type: "runtime:state-updated",
      state: "idle",
      moodTag: "calm"
    });
    await flush();

    expect(document.querySelector<HTMLElement>("#pet-hint")?.textContent).toContain("我是安和昴");
    expect(updateOnboardingState).toHaveBeenCalledWith({
      firstConversationShown: true
    });
  });

  it("advances from api key to tts to done while persisting the chosen values", async () => {
    const { api, updateOnboardingState } = buildApi();
    window.desktopCompanion = api as unknown as typeof window.desktopCompanion;

    await import("../../src/renderer/index.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));
    await flush();

    const apiKeyInput = document.querySelector<HTMLInputElement>("#onboarding-api-key-input");
    const apiPrimary = document.querySelector<HTMLButtonElement>("#onboarding-api-key-primary");
    if (!apiKeyInput || !apiPrimary) {
      throw new Error("api onboarding controls missing");
    }

    apiKeyInput.value = "  sk-test-123  ";
    apiKeyInput.dispatchEvent(new Event("input", { bubbles: true }));
    apiPrimary.click();
    await flush();

    expect(updateOnboardingState).toHaveBeenCalledWith({
      lastCompletedStep: "api_key",
      openaiApiKey: "sk-test-123"
    });
    expect(document.querySelector<HTMLElement>("[data-onboarding-step='tts']")?.hidden).toBe(false);

    const windowsRadio = document.querySelector<HTMLInputElement>("#onboarding-tts-engine-system");
    const ttsPrimary = document.querySelector<HTMLButtonElement>("#onboarding-tts-primary");
    if (!windowsRadio || !ttsPrimary) {
      throw new Error("tts onboarding controls missing");
    }

    windowsRadio.checked = true;
    ttsPrimary.click();
    await flush();

    expect(api.updateTtsSettings).toHaveBeenCalledWith({
      ttsProvider: "windows_fallback"
    });
    expect(updateOnboardingState).toHaveBeenCalledWith({
      lastCompletedStep: "tts"
    });
    expect(document.querySelector<HTMLElement>("[data-onboarding-step='done']")?.hidden).toBe(false);

    const donePrimary = document.querySelector<HTMLButtonElement>("#onboarding-done-primary");
    if (!donePrimary) {
      throw new Error("done onboarding control missing");
    }

    donePrimary.click();
    await flush();

    expect(updateOnboardingState).toHaveBeenCalledWith({
      lastCompletedStep: "done",
      completedOnboarding: true
    });
    expect(document.querySelector<HTMLElement>("#onboarding-overlay")?.hidden).toBe(true);
  });

  it("supports skipping a step and closing the overlay without blocking the app", async () => {
    const { api, updateOnboardingState } = buildApi();
    window.desktopCompanion = api as unknown as typeof window.desktopCompanion;

    await import("../../src/renderer/index.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));
    await flush();

    const skipButton = document.querySelector<HTMLButtonElement>("#onboarding-api-key-skip");
    if (!skipButton) {
      throw new Error("api skip button missing");
    }

    skipButton.click();
    await flush();

    expect(updateOnboardingState).toHaveBeenCalledWith({
      lastCompletedStep: "api_key"
    });
    expect(document.querySelector<HTMLElement>("[data-onboarding-step='tts']")?.hidden).toBe(false);

    const closeButton = document.querySelector<HTMLButtonElement>("#onboarding-close-button");
    if (!closeButton) {
      throw new Error("onboarding close button missing");
    }

    closeButton.click();
    await flush();

    expect(document.querySelector<HTMLElement>("#onboarding-overlay")?.hidden).toBe(true);
    expect(updateOnboardingState).not.toHaveBeenCalledWith({
      lastCompletedStep: "done",
      completedOnboarding: true
    });
  });

  it("has a visible backdrop element inside the overlay when opened", async () => {
    const { api } = buildApi();
    window.desktopCompanion = api as unknown as typeof window.desktopCompanion;

    await import("../../src/renderer/index.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));
    await flush();

    const overlay = document.querySelector<HTMLElement>("#onboarding-overlay");
    expect(overlay?.hidden).toBe(false);

    const backdrop = overlay?.querySelector(".onboarding-backdrop");
    expect(backdrop).not.toBeNull();
  });

  it("updates progress chip active state correctly as steps advance", async () => {
    const { api } = buildApi();
    window.desktopCompanion = api as unknown as typeof window.desktopCompanion;

    await import("../../src/renderer/index.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));
    await flush();

    const apiKeyChip = document.querySelector<HTMLElement>("[data-onboarding-progress='api_key']");
    const ttsChip = document.querySelector<HTMLElement>("[data-onboarding-progress='tts']");
    const doneChip = document.querySelector<HTMLElement>("[data-onboarding-progress='done']");

    // Initially on the api_key step
    expect(apiKeyChip?.dataset.active).toBe("true");
    expect(ttsChip?.dataset.active).toBe("false");
    expect(doneChip?.dataset.active).toBe("false");

    // Advance to tts step via skip
    const skipButton = document.querySelector<HTMLButtonElement>("#onboarding-api-key-skip");
    if (!skipButton) {
      throw new Error("api key skip button missing");
    }

    skipButton.click();
    await flush();

    expect(apiKeyChip?.dataset.active).toBe("false");
    expect(ttsChip?.dataset.active).toBe("true");
    expect(doneChip?.dataset.active).toBe("false");
  });

  it("renders the close button inside the onboarding panel", async () => {
    const { api } = buildApi();
    window.desktopCompanion = api as unknown as typeof window.desktopCompanion;

    await import("../../src/renderer/index.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));
    await flush();

    const overlay = document.querySelector<HTMLElement>("#onboarding-overlay");
    expect(overlay?.hidden).toBe(false);

    const panel = overlay?.querySelector(".onboarding-panel");
    expect(panel).not.toBeNull();

    // Close button must be a descendant of the panel, not only of the overlay
    const closeButtonInsidePanel = panel?.querySelector("#onboarding-close-button");
    expect(closeButtonInsidePanel).not.toBeNull();
  });

  it("disables the api key primary button when the input is empty and no key is pre-configured", async () => {
    const { api } = buildApi();
    window.desktopCompanion = api as unknown as typeof window.desktopCompanion;

    await import("../../src/renderer/index.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));
    await flush();

    const primaryButton = document.querySelector<HTMLButtonElement>("#onboarding-api-key-primary");
    const apiKeyInput = document.querySelector<HTMLInputElement>("#onboarding-api-key-input");
    if (!primaryButton || !apiKeyInput) {
      throw new Error("api key controls missing");
    }

    // Input is empty and no key is pre-configured — button must be disabled
    expect(apiKeyInput.value).toBe("");
    expect(primaryButton.disabled).toBe(true);

    // Typing a value enables the button
    apiKeyInput.value = "sk-test-key";
    apiKeyInput.dispatchEvent(new Event("input", { bubbles: true }));
    expect(primaryButton.disabled).toBe(false);

    // Clearing the input disables the button again
    apiKeyInput.value = "";
    apiKeyInput.dispatchEvent(new Event("input", { bubbles: true }));
    expect(primaryButton.disabled).toBe(true);
  });

  it("includes the onboarding mascot element within the overlay panel", async () => {
    const { api } = buildApi();
    window.desktopCompanion = api as unknown as typeof window.desktopCompanion;

    await import("../../src/renderer/index.ts");
    window.dispatchEvent(new Event("DOMContentLoaded"));
    await flush();

    const overlay = document.querySelector<HTMLElement>("#onboarding-overlay");
    expect(overlay?.hidden).toBe(false);

    const mascot = overlay?.querySelector(".onboarding-mascot");
    expect(mascot).not.toBeNull();
  });
});
