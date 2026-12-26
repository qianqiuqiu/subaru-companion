import type { DesktopCompanionApi } from "../shared/ipc";
import type {
  InputPolicyOverrides,
  InputPolicySettings,
  ResolvedInputPolicy
} from "../shared/inputPolicy";
import type { InteractionState, OnboardingSnapshot, TtsSettings } from "../shared/contracts";
import { INPUT_POLICY_PRESETS } from "../shared/inputPolicy.js";
import { createMicrophoneCaptureDevice } from "./microphoneCapture.js";
import { createPetRendererController } from "./petRendererController.js";
import { configureVoiceControl } from "./voiceControl.js";
import { createCaptureBubbleController } from "./notifications/captureBubble.js";
import { createBufferGate } from "./audioBufferGate.js";
import type { BufferGate } from "./audioBufferGate.js";

declare global {
  interface Window {
    desktopCompanion: DesktopCompanionApi;
    webkitAudioContext?: typeof AudioContext;
  }
}

const deriveOverridesFromResolvedPolicy = (policy: ResolvedInputPolicy): InputPolicyOverrides => {
  const presetDefaults = INPUT_POLICY_PRESETS[policy.preset];

  return Object.fromEntries(
    Object.entries(presetDefaults)
      .filter(([key, value]) => policy[key as keyof typeof presetDefaults] !== value)
      .map(([key]) => [key, policy[key as keyof ResolvedInputPolicy]])
  ) as InputPolicyOverrides;
};

const createAudioPlayer = () => ({
  audioContext: undefined as AudioContext | undefined,
  activeStreamId: undefined as string | undefined,
  activeSampleRate: 24000,
  scheduledTime: 0,
  activeSources: new Set<AudioBufferSourceNode>(),
  bufferGate: undefined as BufferGate<{ streamId: string; sequence: number; audioBase64: string }> | undefined,
  getAudioContext(): AudioContext {
    if (!this.audioContext) {
      const AudioContextCtor = window.AudioContext ?? window.webkitAudioContext;
      if (!AudioContextCtor) {
        throw new Error("AudioContext is unavailable in this renderer.");
      }
      this.audioContext = new AudioContextCtor();
    }
    return this.audioContext;
  },
  decodeBase64(base64Audio: string): Uint8Array {
    const binary = atob(base64Audio);
    return Uint8Array.from(binary, (character) => character.charCodeAt(0));
  },
  stopAllSources(): void {
    for (const source of this.activeSources) {
      try {
        source.stop();
      } catch {
        // Ignore already-finished nodes while tearing down a stream.
      }
    }
    this.activeSources.clear();
  },
  async playBase64Audio(base64Audio: string): Promise<void> {
    const bytes = this.decodeBase64(base64Audio);
    const safeBytes = new Uint8Array(bytes.byteLength);
    safeBytes.set(bytes);
    const blob = new Blob([safeBytes.buffer], { type: "audio/wav" });
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    await audio.play();
    audio.onended = () => {
      URL.revokeObjectURL(url);
    };
  },
  startStream(options: {
    streamId: string;
    sampleRate: number;
    channels: number;
    encoding: "pcm_s16le";
  }): void {
    if (options.encoding !== "pcm_s16le") {
      throw new Error(`Unsupported realtime audio encoding: ${options.encoding}`);
    }

    const audioContext = this.getAudioContext();
    void audioContext.resume();
    this.stopAllSources();
    this.activeStreamId = options.streamId;
    this.activeSampleRate = options.sampleRate;
    this.scheduledTime = audioContext.currentTime;
    this.bufferGate = createBufferGate();
  },
  scheduleChunk(chunk: {
    streamId: string;
    sequence: number;
    audioBase64: string;
  }): void {
    const audioContext = this.getAudioContext();
    const bytes = this.decodeBase64(chunk.audioBase64);
    const frameCount = Math.max(1, Math.floor(bytes.length / 2));
    const audioBuffer = audioContext.createBuffer(1, frameCount, this.activeSampleRate);
    const channel = audioBuffer.getChannelData(0);

    for (let index = 0; index < frameCount; index += 1) {
      const low = bytes[index * 2] ?? 0;
      const high = bytes[index * 2 + 1] ?? 0;
      const sample = (high << 8) | low;
      const signedSample = sample >= 0x8000 ? sample - 0x10000 : sample;
      channel[index] = signedSample / 32768;
    }

    const source = audioContext.createBufferSource();
    source.buffer = audioBuffer;
    source.connect(audioContext.destination);
    source.onended = () => {
      this.activeSources.delete(source);
    };
    const startAt = Math.max(audioContext.currentTime + 0.02, this.scheduledTime);
    source.start(startAt);
    this.scheduledTime = startAt + audioBuffer.duration;
    this.activeSources.add(source);
  },
  appendStreamChunk(chunk: {
    streamId: string;
    sequence: number;
    audioBase64: string;
  }): void {
    if (this.activeStreamId !== chunk.streamId) {
      return;
    }

    const gate = this.bufferGate;
    if (!gate) {
      this.scheduleChunk(chunk);
      return;
    }

    // Detect buffer exhaustion: all scheduled audio already played
    const audioContext = this.getAudioContext();
    if (gate.getState() === "playing" && audioContext.currentTime >= this.scheduledTime) {
      gate.notifyBufferExhausted();
    }

    const result = gate.enqueue(chunk);
    if (result.shouldDrain) {
      for (const c of result.chunks) {
        this.scheduleChunk(c);
      }
    }
  },
  finishStream(streamId: string): void {
    if (this.activeStreamId !== streamId) {
      return;
    }
    if (this.bufferGate) {
      const result = this.bufferGate.finish();
      if (result.shouldDrain) {
        for (const c of result.chunks) {
          this.scheduleChunk(c);
        }
      }
      this.bufferGate = undefined;
    }
    this.activeStreamId = undefined;
  },
  failStream(streamId: string): void {
    if (this.activeStreamId !== streamId) {
      return;
    }
    if (this.bufferGate) {
      this.bufferGate.reset();
      this.bufferGate = undefined;
    }
    this.stopAllSources();
    this.activeStreamId = undefined;
    this.scheduledTime = 0;
  },
  cancelStream(streamId: string): void {
    if (this.activeStreamId !== streamId) {
      return;
    }
    if (this.bufferGate) {
      this.bufferGate.reset();
      this.bufferGate = undefined;
    }
    this.stopAllSources();
    this.activeStreamId = undefined;
    this.scheduledTime = 0;
  }
});

type OnboardingStep = "api_key" | "tts" | "done";

const getNextOnboardingStep = (snapshot: OnboardingSnapshot): OnboardingStep => {
  if (snapshot.onboarding.completedOnboarding || snapshot.onboarding.lastCompletedStep === "done") {
    return "done";
  }

  if (snapshot.onboarding.lastCompletedStep === "tts") {
    return "done";
  }

  if (snapshot.onboarding.lastCompletedStep === "api_key") {
    return "tts";
  }

  if (snapshot.inferenceBackend === "self_hosted" && !snapshot.apiKeyConfigured) {
    return "tts";
  }

  return "api_key";
};

const FIRST_CONVERSATION_HINT = "我是安和昴。之后就由我来陪你一起开始吧。";

const bootstrap = (): void => {
  const api = window.desktopCompanion;
  const recordButton = document.querySelector<HTMLButtonElement>("#record-button");
  const sendButton = document.querySelector<HTMLButtonElement>("#send-button");
  const screenButton = document.querySelector<HTMLButtonElement>("#screen-button");
  const regionScreenButton = document.querySelector<HTMLButtonElement>("#region-screen-button");
  const settingsButton = document.querySelector<HTMLButtonElement>("#settings-button");
  const openSettingsWindowButton = document.querySelector<HTMLButtonElement>("#open-settings-window-button");
  const saveSettingsButton = document.querySelector<HTMLButtonElement>("#save-settings-button");
  const textInput = document.querySelector<HTMLInputElement>("#text-input");
  const settingsPanel = document.querySelector<HTMLElement>("#settings-panel");
  const episodeIdleSplitHoursInput = document.querySelector<HTMLInputElement>("#episode-idle-split-hours");
  const presetButtons = {
    open: document.querySelector<HTMLButtonElement>("#input-policy-open"),
    work: document.querySelector<HTMLButtonElement>("#input-policy-work"),
    privacy: document.querySelector<HTMLButtonElement>("#input-policy-privacy")
  };
  const restorePolicyButton = document.querySelector<HTMLButtonElement>("#restore-input-policy-button");
  const policyToggles = {
    textEnabled: document.querySelector<HTMLInputElement>("#input-policy-text-enabled"),
    voiceEnabled: document.querySelector<HTMLInputElement>("#input-policy-voice-enabled"),
    manualScreenEnabled: document.querySelector<HTMLInputElement>("#input-policy-manual-screen-enabled"),
    regionScreenEnabled: document.querySelector<HTMLInputElement>("#input-policy-region-screen-enabled"),
    implicitScreenEnabled: document.querySelector<HTMLInputElement>("#input-policy-implicit-screen-enabled")
  };
  const hintElement = document.querySelector<HTMLElement>("#pet-hint");
  const whitelistEditor = document.querySelector<HTMLElement>("#whitelist-editor");
  const whitelistStatusBadge = document.querySelector<HTMLElement>("#whitelist-status-badge");
  const whitelistHint = document.querySelector<HTMLElement>("#whitelist-hint");
  const whitelistTagsContainer = document.querySelector<HTMLElement>("#whitelist-tags");
  const whitelistInput = document.querySelector<HTMLInputElement>("#whitelist-input");
  const whitelistAddButton = document.querySelector<HTMLButtonElement>("#whitelist-add-button");
  const whitelistRecentLabel = document.querySelector<HTMLElement>("#whitelist-recent-label");
  const whitelistRecentAppsContainer = document.querySelector<HTMLElement>("#whitelist-recent-apps");
  const onboardingOverlay = document.querySelector<HTMLElement>("#onboarding-overlay");
  const onboardingCloseButton = document.querySelector<HTMLButtonElement>("#onboarding-close-button");
  const onboardingProgressChips = Array.from(
    document.querySelectorAll<HTMLElement>("[data-onboarding-progress]")
  );
  const onboardingSteps = {
    api_key: document.querySelector<HTMLElement>("[data-onboarding-step='api_key']"),
    tts: document.querySelector<HTMLElement>("[data-onboarding-step='tts']"),
    done: document.querySelector<HTMLElement>("[data-onboarding-step='done']")
  };
  const onboardingApiKeyStatus = document.querySelector<HTMLElement>("#onboarding-api-key-status");
  const onboardingApiKeyInput = document.querySelector<HTMLInputElement>("#onboarding-api-key-input");
  const onboardingApiKeySkipButton = document.querySelector<HTMLButtonElement>("#onboarding-api-key-skip");
  const onboardingApiKeyPrimaryButton = document.querySelector<HTMLButtonElement>("#onboarding-api-key-primary");
  const onboardingTtsEngineRadios = Array.from(
    document.querySelectorAll<HTMLInputElement>("input[name='onboarding-tts-engine']")
  );
  const onboardingTtsSkipButton = document.querySelector<HTMLButtonElement>("#onboarding-tts-skip");
  const onboardingTtsPrimaryButton = document.querySelector<HTMLButtonElement>("#onboarding-tts-primary");
  const onboardingDonePrimaryButton = document.querySelector<HTMLButtonElement>("#onboarding-done-primary");
  const controller = createPetRendererController({
    document,
    audioPlayer: createAudioPlayer()
  });
  const petShell = document.querySelector<HTMLElement>("#pet-shell");

  if (
    !recordButton ||
    !sendButton ||
    !screenButton ||
    !regionScreenButton ||
    !settingsButton ||
    !saveSettingsButton ||
    !textInput ||
    !settingsPanel ||
    !episodeIdleSplitHoursInput ||
    !presetButtons.open ||
    !presetButtons.work ||
    !presetButtons.privacy ||
    !restorePolicyButton ||
    !policyToggles.textEnabled ||
    !policyToggles.voiceEnabled ||
    !policyToggles.manualScreenEnabled ||
    !policyToggles.regionScreenEnabled ||
    !policyToggles.implicitScreenEnabled
  ) {
    throw new Error("Renderer controls are missing.");
  }
  const hint = hintElement ?? settingsPanel;
  const policyTextToggle = policyToggles.textEnabled;
  const policyVoiceToggle = policyToggles.voiceEnabled;
  const policyManualScreenToggle = policyToggles.manualScreenEnabled;
  const policyRegionScreenToggle = policyToggles.regionScreenEnabled;
  const policyImplicitScreenToggle = policyToggles.implicitScreenEnabled;
  const presetOpenButton = presetButtons.open;
  const presetWorkButton = presetButtons.work;
  const presetPrivacyButton = presetButtons.privacy;

  const captureDevice =
    typeof navigator !== "undefined" &&
    !!navigator.mediaDevices?.getUserMedia &&
    typeof MediaRecorder !== "undefined"
      ? createMicrophoneCaptureDevice()
      : undefined;

  let currentInputPolicy: ResolvedInputPolicy | undefined;
  let currentInputPolicySettings: InputPolicySettings | undefined;
  let currentWhitelist: string[] = [];
  let currentRecentApps: string[] = [];
  let onboardingSnapshot: OnboardingSnapshot | undefined;
  let currentTtsSettings: TtsSettings | undefined;
  let currentOnboardingStep: OnboardingStep = "api_key";
  let onboardingVisible = false;
  let onboardingSeenMarked = false;
  let firstConversationMarked = false;

  const hasOnboardingUi = Boolean(
    onboardingOverlay &&
    onboardingCloseButton &&
    onboardingSteps.api_key &&
    onboardingSteps.tts &&
    onboardingSteps.done &&
    onboardingApiKeyStatus &&
    onboardingApiKeyInput &&
    onboardingApiKeySkipButton &&
    onboardingApiKeyPrimaryButton &&
    onboardingTtsEngineRadios.length > 0 &&
    onboardingTtsSkipButton &&
    onboardingTtsPrimaryButton &&
    onboardingDonePrimaryButton
  );
  const onboardingUi = hasOnboardingUi
    ? {
        overlay: onboardingOverlay!,
        closeButton: onboardingCloseButton!,
        apiKeyStatus: onboardingApiKeyStatus!,
        apiKeyInput: onboardingApiKeyInput!,
        apiKeySkipButton: onboardingApiKeySkipButton!,
        apiKeyPrimaryButton: onboardingApiKeyPrimaryButton!,
        ttsSkipButton: onboardingTtsSkipButton!,
        ttsPrimaryButton: onboardingTtsPrimaryButton!,
        donePrimaryButton: onboardingDonePrimaryButton!
      }
    : undefined;

  const renderWhitelistTags = (): void => {
    if (!whitelistTagsContainer) return;
    whitelistTagsContainer.innerHTML = "";
    for (const app of currentWhitelist) {
      const tag = document.createElement("span");
      tag.className = "whitelist-tag";
      tag.textContent = app;
      const removeBtn = document.createElement("span");
      removeBtn.className = "whitelist-tag-remove";
      removeBtn.textContent = " x";
      removeBtn.addEventListener("click", () => {
        currentWhitelist = currentWhitelist.filter((a) => a !== app);
        api.updateSettings({ screen_whitelist: currentWhitelist });
        renderWhitelistTags();
        renderRecentApps();
        updateWhitelistHint();
      });
      tag.appendChild(removeBtn);
      whitelistTagsContainer.appendChild(tag);
    }
  };

  const renderRecentApps = (): void => {
    if (!whitelistRecentAppsContainer || !whitelistRecentLabel) return;
    const suggestions = currentRecentApps.filter(
      (app) => !currentWhitelist.some((w) => w.toLowerCase() === app.toLowerCase())
    );
    whitelistRecentLabel.hidden = suggestions.length === 0;
    whitelistRecentAppsContainer.innerHTML = "";
    for (const app of suggestions) {
      const tag = document.createElement("span");
      tag.className = "whitelist-recent-tag";
      tag.textContent = `${app} +`;
      tag.addEventListener("click", () => {
        currentWhitelist = [...currentWhitelist, app];
        api.updateSettings({ screen_whitelist: currentWhitelist });
        renderWhitelistTags();
        renderRecentApps();
        updateWhitelistHint();
      });
      whitelistRecentAppsContainer.appendChild(tag);
    }
  };

  const updateWhitelistHint = (): void => {
    if (!whitelistHint) return;
    const policy = currentInputPolicy;
    whitelistHint.hidden = !(policy?.whitelistActive && currentWhitelist.length === 0);
  };

  const describeApiKeyStatus = (): string => {
    if (onboardingSnapshot?.inferenceBackend === "self_hosted") {
      switch (onboardingSnapshot.effectiveOpenAiApiKeySource) {
        case "stored":
          return "已经检测到已保存的 OpenAI API Key；之后如果想开语音输入，可以直接继续。";
        case "env":
          return "已经检测到环境变量里的 OpenAI API Key；之后如果想开语音输入，可以直接继续。";
        default:
          return "你已经在用自托管大脑模式了；OpenAI API Key 这一步只会影响语音输入，想以后再配也可以。";
      }
    }

    switch (onboardingSnapshot?.effectiveOpenAiApiKeySource) {
      case "stored":
        return "已经检测到已保存的 API Key，这一步可以直接继续。";
      case "env":
        return "已经检测到环境变量里的 API Key，后面想改也可以随时再配。";
      default:
        return "现在保存会更顺手；如果你想先试试桌宠，也可以先跳过。";
    }
  };

  const applyOnboardingTtsSelection = (settings: TtsSettings): void => {
    currentTtsSettings = settings;
    onboardingTtsEngineRadios.forEach((radio) => {
      radio.checked = radio.value === settings.ttsProvider;
    });
  };

  const renderOnboarding = (): void => {
    if (!onboardingUi) {
      return;
    }

    onboardingUi.overlay.hidden = !onboardingVisible;
    onboardingProgressChips.forEach((chip) => {
      chip.dataset.active = chip.dataset.onboardingProgress === currentOnboardingStep ? "true" : "false";
    });

    (Object.entries(onboardingSteps) as [OnboardingStep, HTMLElement | null][])
      .forEach(([step, element]) => {
        if (element) {
          element.hidden = step !== currentOnboardingStep;
        }
      });

    onboardingUi.apiKeyStatus.textContent = describeApiKeyStatus();
    onboardingUi.apiKeyPrimaryButton.disabled = !(
      onboardingSnapshot?.apiKeyConfigured ||
      onboardingUi.apiKeyInput.value.trim().length > 0
    );
  };

  const closeOnboarding = (): void => {
    onboardingVisible = false;
    renderOnboarding();
    maybeShowFirstConversationIntro();
  };

  const isRuntimeSafeForFirstConversation = (): boolean => {
    const state = petShell?.dataset.state as InteractionState | undefined;
    return state === "idle" || state === "cooldown";
  };

  const maybeShowFirstConversationIntro = (): void => {
    if (firstConversationMarked) {
      return;
    }

    if (!onboardingSnapshot?.onboarding.completedOnboarding) {
      return;
    }

    if (onboardingSnapshot.onboarding.firstConversationShown || onboardingVisible) {
      return;
    }

    if (!isRuntimeSafeForFirstConversation()) {
      return;
    }

    firstConversationMarked = true;
    hint.textContent = FIRST_CONVERSATION_HINT;
    void api.updateOnboardingState({
      firstConversationShown: true
    }).then((nextSnapshot) => {
      onboardingSnapshot = nextSnapshot;
      firstConversationMarked = nextSnapshot.onboarding.firstConversationShown;
      onboardingSeenMarked = nextSnapshot.onboarding.hasSeenOnboarding;
      renderOnboarding();
    });
  };

  const markOnboardingSeen = (): void => {
    if (!onboardingSnapshot || onboardingSnapshot.onboarding.hasSeenOnboarding || onboardingSeenMarked) {
      return;
    }

    onboardingSeenMarked = true;
    void api.updateOnboardingState({
      hasSeenOnboarding: true
    }).then((nextSnapshot) => {
      onboardingSnapshot = nextSnapshot;
      onboardingSeenMarked = nextSnapshot.onboarding.hasSeenOnboarding;
      renderOnboarding();
    });
  };

  const openOnboarding = (step = currentOnboardingStep): void => {
    currentOnboardingStep = step;
    onboardingVisible = true;
    // Mark that the overlay has been opened at least once so that the
    // CSS close-animation rule (.has-been-open[hidden]) is activated.
    // Without this guard the initial [hidden] state would trigger the
    // fade-out keyframe on page load before the user ever sees the overlay.
    if (onboardingUi) {
      onboardingUi.overlay.classList.add("has-been-open");
    }
    renderOnboarding();
    markOnboardingSeen();
  };

  const refreshOnboardingSnapshot = async (): Promise<void> => {
    onboardingSnapshot = await api.getOnboardingState();
    onboardingSeenMarked = onboardingSnapshot.onboarding.hasSeenOnboarding;
    currentOnboardingStep = getNextOnboardingStep(onboardingSnapshot);
    renderOnboarding();
    maybeShowFirstConversationIntro();
  };

  const refreshOnboardingTtsSettings = async (): Promise<void> => {
    const settings = await api.getTtsSettings();
    applyOnboardingTtsSelection(settings);
    renderOnboarding();
  };

  const applyInputPolicyToUi = (policy: ResolvedInputPolicy): void => {
    currentInputPolicy = policy;
    currentInputPolicySettings = {
      preset: policy.preset,
      overrides: deriveOverridesFromResolvedPolicy(policy)
    };

    textInput.disabled = !policy.textEnabled;
    sendButton.disabled = !policy.textEnabled;
    screenButton.disabled = !policy.manualScreenEnabled;
    regionScreenButton.disabled = !policy.regionScreenEnabled;

    policyTextToggle.checked = policy.textEnabled;
    policyVoiceToggle.checked = policy.voiceEnabled;
    policyManualScreenToggle.checked = policy.manualScreenEnabled;
    policyRegionScreenToggle.checked = policy.regionScreenEnabled;
    policyImplicitScreenToggle.checked = policy.implicitScreenEnabled;

    Object.entries({
      open: presetOpenButton,
      work: presetWorkButton,
      privacy: presetPrivacyButton
    }).forEach(([preset, button]) => {
      button.dataset.active = preset === policy.preset ? "true" : "false";
    });

    configureVoiceControl({
      button: recordButton,
      hint,
      settingsPanel,
      api,
      ...(captureDevice ? { captureDevice } : {}),
      voiceAvailable: Boolean(captureDevice),
      unavailableMessage: policy.voiceEnabled
        ? "当前环境暂时不能访问麦克风，请先使用文字输入。"
        : "当前模式已关闭语音输入，可在设置中重新开启。",
      policy
    });

    if (whitelistEditor) {
      whitelistEditor.hidden = !policy.implicitScreenEnabled;
    }
    if (whitelistStatusBadge) {
      if (policy.whitelistActive && policy.implicitScreenEnabled) {
        whitelistStatusBadge.textContent = "生效中";
        whitelistStatusBadge.className = "whitelist-badge active";
      } else {
        whitelistStatusBadge.textContent = "未启用";
        whitelistStatusBadge.className = "whitelist-badge";
      }
    }
    updateWhitelistHint();
  };

  const syncInputPolicy = async (settings: InputPolicySettings): Promise<void> => {
    const nextPolicy = await api.updateInputPolicy(settings);
    applyInputPolicyToUi(nextPolicy);
  };

  const submitText = () => {
    const text = textInput.value.trim();
    if (!text) {
      return;
    }

    api.submitText(text);
    textInput.value = "";
  };

  sendButton.addEventListener("click", submitText);
  textInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      submitText();
    }
  });
  screenButton.addEventListener("click", () => {
    void api.captureAndSubmitScreenContext();
  });
  regionScreenButton.addEventListener("click", () => {
    void api.requestRegionScreenCapture().then((result) => {
      if (!result.ok) {
        if (result.reason !== "cancelled") {
          hint.textContent = "这次选区截图没有成功，请稍后再试。";
        }
        return;
      }

      api.submitContextEvents([
        ...((result.payload.appName || result.payload.windowTitle)
          ? [{
              type: "active_app_context" as const,
              ...(result.payload.appName ? { appName: result.payload.appName } : {}),
              ...(result.payload.windowTitle ? { windowTitle: result.payload.windowTitle } : {}),
              timestamp: result.payload.capturedAt ?? Date.now()
            }]
          : []),
        {
          type: "screen_snapshot" as const,
          imageBase64: result.payload.imageBase64,
          mimeType: result.payload.mimeType,
          timestamp: result.payload.capturedAt ?? Date.now()
        }
      ]);
    });
  });

  settingsButton.addEventListener("click", () => {
    settingsPanel.hidden = !settingsPanel.hidden;
  });

  openSettingsWindowButton?.addEventListener("click", () => {
    api.openSettingsWindow();
  });

  void api.getSettings().then((settings) => {
    const persistedIdleSplitHours = settings["episode_idle_split_hours"];
    if (typeof persistedIdleSplitHours === "number" && Number.isFinite(persistedIdleSplitHours)) {
      episodeIdleSplitHoursInput.value = String(persistedIdleSplitHours);
    }
    const persistedWhitelist = settings["screen_whitelist"];
    if (Array.isArray(persistedWhitelist)) {
      currentWhitelist = persistedWhitelist.filter((s): s is string => typeof s === "string");
      renderWhitelistTags();
    }
    const persistedRecentApps = settings["recent_foreground_apps"];
    if (Array.isArray(persistedRecentApps)) {
      currentRecentApps = persistedRecentApps.filter((s): s is string => typeof s === "string");
      renderRecentApps();
    }
    updateWhitelistHint();
  });

  saveSettingsButton.addEventListener("click", () => {
    const configuredHours = Number.parseFloat(episodeIdleSplitHoursInput.value);
    if (!Number.isFinite(configuredHours) || configuredHours < 0.5 || configuredHours > 24) {
      hint.textContent = "空闲切段阈值请设置在 0.5 到 24 小时之间。";
      settingsPanel.hidden = false;
      return;
    }

    api.updateSettings({
      episode_idle_split_hours: configuredHours
    });
    hint.textContent = `已将空闲切段阈值设置为 ${configuredHours} 小时。`;
  });

  if (whitelistAddButton && whitelistInput) {
    whitelistAddButton.addEventListener("click", () => {
      const name = whitelistInput.value.trim();
      if (!name) return;
      if (currentWhitelist.some((w) => w.toLowerCase() === name.toLowerCase())) return;
      currentWhitelist = [...currentWhitelist, name];
      whitelistInput.value = "";
      api.updateSettings({ screen_whitelist: currentWhitelist });
      renderWhitelistTags();
      renderRecentApps();
      updateWhitelistHint();
    });
  }

  if (onboardingUi) {
    onboardingUi.apiKeyInput.addEventListener("input", () => {
      renderOnboarding();
    });

    onboardingUi.apiKeyPrimaryButton.addEventListener("click", () => {
      const openaiApiKey = onboardingUi.apiKeyInput.value.trim();
      if (!openaiApiKey && !onboardingSnapshot?.apiKeyConfigured) {
        renderOnboarding();
        return;
      }

      onboardingUi.apiKeyPrimaryButton.disabled = true;
      void api.updateOnboardingState({
        lastCompletedStep: "api_key",
        ...(openaiApiKey ? { openaiApiKey } : {})
      }).then((nextSnapshot) => {
        onboardingSnapshot = nextSnapshot;
        onboardingUi.apiKeyInput.value = "";
        openOnboarding("tts");
      }).finally(() => {
        renderOnboarding();
      });
    });

    onboardingUi.apiKeySkipButton.addEventListener("click", () => {
      void api.updateOnboardingState({
        lastCompletedStep: "api_key"
      }).then((nextSnapshot) => {
        onboardingSnapshot = nextSnapshot;
        openOnboarding("tts");
      });
    });

    onboardingUi.ttsPrimaryButton.addEventListener("click", () => {
      const selectedEngine = onboardingTtsEngineRadios.find((radio) => radio.checked)?.value ??
        currentTtsSettings?.ttsProvider ??
        "qwen_local";

      onboardingUi.ttsPrimaryButton.disabled = true;
      void Promise.all([
        api.updateTtsSettings({
          ttsProvider: selectedEngine as TtsSettings["ttsProvider"]
        }),
        api.updateOnboardingState({
          lastCompletedStep: "tts"
        })
      ]).then(([nextTtsSettings, nextSnapshot]) => {
        applyOnboardingTtsSelection(nextTtsSettings);
        onboardingSnapshot = nextSnapshot;
        openOnboarding("done");
      }).finally(() => {
        onboardingUi.ttsPrimaryButton.disabled = false;
        renderOnboarding();
      });
    });

    onboardingUi.ttsSkipButton.addEventListener("click", () => {
      void api.updateOnboardingState({
        lastCompletedStep: "tts"
      }).then((nextSnapshot) => {
        onboardingSnapshot = nextSnapshot;
        openOnboarding("done");
      });
    });

    onboardingUi.donePrimaryButton.addEventListener("click", () => {
      onboardingUi.donePrimaryButton.disabled = true;
      void api.updateOnboardingState({
        lastCompletedStep: "done",
        completedOnboarding: true
      }).then((nextSnapshot) => {
        onboardingSnapshot = nextSnapshot;
        closeOnboarding();
      }).finally(() => {
        onboardingUi.donePrimaryButton.disabled = false;
      });
    });

    onboardingUi.closeButton.addEventListener("click", () => {
      closeOnboarding();
    });
  }

  Object.entries({
    open: presetOpenButton,
    work: presetWorkButton,
    privacy: presetPrivacyButton
  }).forEach(([preset, button]) => {
    button.addEventListener("click", () => {
      void syncInputPolicy({
        preset: preset as ResolvedInputPolicy["preset"],
        overrides: {}
      });
    });
  });

  restorePolicyButton.addEventListener("click", () => {
    if (!currentInputPolicy) {
      return;
    }

    void syncInputPolicy({
      preset: currentInputPolicy.preset,
      overrides: {}
    });
  });

  Object.entries({
    textEnabled: policyTextToggle,
    voiceEnabled: policyVoiceToggle,
    manualScreenEnabled: policyManualScreenToggle,
    regionScreenEnabled: policyRegionScreenToggle,
    implicitScreenEnabled: policyImplicitScreenToggle
  }).forEach(([key, input]) => {
    input.addEventListener("change", () => {
      const activePreset = currentInputPolicySettings?.preset ?? "work";
      const presetDefaults = INPUT_POLICY_PRESETS[activePreset];
      const nextValue = input.checked;
      const nextOverrides: InputPolicyOverrides = {
        ...(currentInputPolicySettings?.overrides ?? {})
      };

      if (nextValue === presetDefaults[key as keyof typeof presetDefaults]) {
        delete nextOverrides[key as keyof InputPolicyOverrides];
      } else {
        nextOverrides[key as keyof InputPolicyOverrides] = nextValue;
      }

      void syncInputPolicy({
        preset: activePreset,
        overrides: nextOverrides
      });
    });
  });

  void api.getInputPolicy().then((policy) => {
    applyInputPolicyToUi(policy);
  });

  let unsubscribeOpenOnboarding = (): void => undefined;
  if (onboardingUi) {
    unsubscribeOpenOnboarding = api.onOpenOnboarding(() => {
      void Promise.all([
        refreshOnboardingSnapshot(),
        refreshOnboardingTtsSettings()
      ]).then(() => {
        openOnboarding(currentOnboardingStep);
      });
    });

    void Promise.all([
      refreshOnboardingSnapshot(),
      refreshOnboardingTtsSettings()
    ]).then(() => {
      if (!onboardingSnapshot?.onboarding.hasSeenOnboarding) {
        openOnboarding(currentOnboardingStep);
      }
    });
  }

  const unsubscribe = api.onRuntimeEvent((event) => {
    controller.handleRuntimeEvent(event);
    maybeShowFirstConversationIntro();
  });

  const bubbleController = createCaptureBubbleController();
  const unsubscribeBlocked = api.onScreenCaptureBlocked((payload) => {
    const message = bubbleController.handleBlocked(payload);
    if (message) {
      hint.textContent = message;
      setTimeout(() => {
        if (hint.textContent === message) {
          hint.textContent = "";
        }
      }, 4000);
    }
  });

  window.addEventListener("beforeunload", () => {
    unsubscribe();
    unsubscribeBlocked();
    unsubscribeOpenOnboarding();
  });
};

window.addEventListener("DOMContentLoaded", bootstrap);
