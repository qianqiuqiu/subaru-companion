import type { DesktopCompanionApi, DesktopSettings, DesktopSettingsPatch } from "../shared/ipc";
import type { InferenceBackend, TtsSettings } from "../shared/contracts";

declare global {
  interface Window {
    desktopCompanion: DesktopCompanionApi;
  }
}

const bootstrap = (): void => {
  const api = window.desktopCompanion;

  // ── Category navigation ──────────────────────────────────────────────

  const sidebarItems = document.querySelectorAll<HTMLButtonElement>(".sidebar-item");
  const settingsSections = document.querySelectorAll<HTMLElement>(".settings-section");

  const activateCategory = (target: string): void => {
    sidebarItems.forEach((item) => {
      item.classList.toggle("active", item.dataset.category === target);
    });
    settingsSections.forEach((section) => {
      section.classList.toggle("active", section.id === `section-${target}`);
    });
  };

  sidebarItems.forEach((item) => {
    item.addEventListener("click", () => {
      const category = item.dataset.category;
      if (category) {
        activateCategory(category);
      }
    });
  });

  // ── Voice engine radio buttons ───────────────────────────────────────

  const engineRadios = document.querySelectorAll<HTMLInputElement>("input[name='tts-engine']");
  const localSection = document.querySelector<HTMLElement>("#engine-local-section");
  const cloudSection = document.querySelector<HTMLElement>("#engine-cloud-section");
  const systemSection = document.querySelector<HTMLElement>("#engine-system-section");
  const backendRadios = document.querySelectorAll<HTMLInputElement>("input[name='inference-backend']");
  const selfHostedSettings = document.querySelector<HTMLElement>("#self-hosted-settings");

  const applyEngineVisibility = (engine: TtsSettings["ttsProvider"]): void => {
    localSection?.classList.toggle("visible", engine === "qwen_local");
    cloudSection?.classList.toggle("visible", engine === "qwen_realtime");
    systemSection?.classList.toggle("visible", engine === "windows_fallback");
  };

  const applyInferenceVisibility = (backend: InferenceBackend): void => {
    if (selfHostedSettings) {
      selfHostedSettings.hidden = backend !== "self_hosted";
    }
  };

  engineRadios.forEach((radio) => {
    radio.addEventListener("change", () => {
      if (radio.checked) {
        applyEngineVisibility(radio.value as TtsSettings["ttsProvider"]);
      }
    });
  });
  backendRadios.forEach((radio) => {
    radio.addEventListener("change", () => {
      if (radio.checked) {
        applyInferenceVisibility(radio.value as InferenceBackend);
      }
    });
  });

  // ── Form elements ─────────────────────────────────────────────────────

  const localUrlInput = document.querySelector<HTMLInputElement>("#local-ws-url");
  const localProfileSelect = document.querySelector<HTMLSelectElement>("#local-profile");
  const cloudVoiceIdInput = document.querySelector<HTMLInputElement>("#cloud-voice-id");
  const cloudApiKeyInput = document.querySelector<HTMLInputElement>("#cloud-api-key");
  const selfHostedBaseUrlInput = document.querySelector<HTMLInputElement>("#self-hosted-base-url");
  const selfHostedModelInput = document.querySelector<HTMLInputElement>("#self-hosted-model");
  const selfHostedApiKeyInput = document.querySelector<HTMLInputElement>("#self-hosted-api-key");
  const statusDot = document.querySelector<HTMLElement>("#status-dot");
  const statusText = document.querySelector<HTMLElement>("#status-text");
  const healthCheckButton = document.querySelector<HTMLButtonElement>("#health-check-button");
  const replayOnboardingButton = document.querySelector<HTMLButtonElement>("#replay-onboarding-button");
  const saveGeneralSettingsButton = document.querySelector<HTMLButtonElement>("#save-general-settings-button");
  const saveButton = document.querySelector<HTMLButtonElement>("#save-button");
  const auditionButton = document.querySelector<HTMLButtonElement>("#audition-button");

  // ── Populate form from TTS settings ──────────────────────────────────

  const populateForm = (settings: TtsSettings): void => {
    const engine = settings.ttsProvider;

    engineRadios.forEach((radio) => {
      radio.checked = radio.value === engine;
    });

    applyEngineVisibility(engine);

    if (localUrlInput) {
      localUrlInput.value = settings.ttsLocalWsUrl ?? "ws://127.0.0.1:9100";
    }

    if (localProfileSelect && settings.ttsLocalProfile) {
      // Add a default option if none exist
      if (localProfileSelect.options.length === 0) {
        const opt = document.createElement("option");
        opt.value = settings.ttsLocalProfile;
        opt.textContent = settings.ttsLocalProfile;
        localProfileSelect.appendChild(opt);
      }
      localProfileSelect.value = settings.ttsLocalProfile;
    }

    if (cloudVoiceIdInput && settings.ttsVoiceId) {
      cloudVoiceIdInput.value = settings.ttsVoiceId;
    }
  };

  const populateGeneralSettings = (settings: DesktopSettings): void => {
    backendRadios.forEach((radio) => {
      radio.checked = radio.value === settings.inference_backend;
    });
    applyInferenceVisibility(settings.inference_backend);

    if (selfHostedBaseUrlInput) {
      selfHostedBaseUrlInput.value = settings.self_hosted_base_url;
    }
    if (selfHostedModelInput) {
      selfHostedModelInput.value = settings.self_hosted_model;
    }
    if (selfHostedApiKeyInput) {
      selfHostedApiKeyInput.value = settings.self_hosted_api_key;
    }
  };

  void api.getTtsSettings().then((settings) => {
    populateForm(settings);
  });
  void api.getSettings().then((settings) => {
    populateGeneralSettings(settings);
  });

  // ── Health check ──────────────────────────────────────────────────────

  const setStatus = (connected: boolean, message: string): void => {
    if (statusDot) {
      statusDot.classList.toggle("connected", connected);
      statusDot.classList.toggle("disconnected", !connected);
    }
    if (statusText) {
      statusText.textContent = message;
    }
  };

  const populateProfiles = (profiles: string[], currentProfile: string): void => {
    if (!localProfileSelect) {
      return;
    }
    localProfileSelect.innerHTML = "";
    if (profiles.length === 0) {
      const opt = document.createElement("option");
      opt.value = currentProfile;
      opt.textContent = currentProfile;
      localProfileSelect.appendChild(opt);
    } else {
      profiles.forEach((profile) => {
        const opt = document.createElement("option");
        opt.value = profile;
        opt.textContent = profile;
        localProfileSelect.appendChild(opt);
      });
    }
    localProfileSelect.value = currentProfile;
  };

  healthCheckButton?.addEventListener("click", () => {
    setStatus(false, "检测中…");
    void api.ttsHealthCheck().then((result) => {
      if (result.connected) {
        const modelInfo = result.model ? ` · ${result.model}` : "";
        const deviceInfo = result.device ? ` · ${result.device}` : "";
        setStatus(true, `已连接${modelInfo}${deviceInfo}`);
        void api.getTtsSettings().then((settings) => {
          populateProfiles(result.profiles, settings.ttsLocalProfile);
        });
      } else {
        setStatus(false, "无法连接到本地 TTS 服务");
      }
    });
  });

  // ── Replay onboarding ────────────────────────────────────────────────

  replayOnboardingButton?.addEventListener("click", () => {
    const originalText = replayOnboardingButton.textContent;
    void api.resetOnboarding().then(() => {
      replayOnboardingButton.textContent = "已重置引导 ✓";
      replayOnboardingButton.disabled = true;
      setTimeout(() => {
        replayOnboardingButton.textContent = originalText;
        replayOnboardingButton.disabled = false;
      }, 1800);
    });
  });

  saveGeneralSettingsButton?.addEventListener("click", () => {
    const selectedBackendRadio = Array.from(backendRadios).find((radio) => radio.checked);
    const patch: DesktopSettingsPatch = {
      inference_backend: (selectedBackendRadio?.value ?? "openai") as InferenceBackend,
      self_hosted_base_url: selfHostedBaseUrlInput?.value.trim() ?? "",
      self_hosted_model: selfHostedModelInput?.value.trim() ?? "",
      self_hosted_api_key: selfHostedApiKeyInput?.value.trim() ?? ""
    };

    api.updateSettings(patch);

    const originalText = saveGeneralSettingsButton.textContent;
    saveGeneralSettingsButton.textContent = "已保存 ✓";
    saveGeneralSettingsButton.disabled = true;
    setTimeout(() => {
      saveGeneralSettingsButton.textContent = originalText;
      saveGeneralSettingsButton.disabled = false;
    }, 1800);
  });

  // ── Save settings ─────────────────────────────────────────────────────

  saveButton?.addEventListener("click", () => {
    const selectedEngineRadio = Array.from(engineRadios).find((r) => r.checked);
    const engine = (selectedEngineRadio?.value ?? "qwen_local") as TtsSettings["ttsProvider"];

    const patch: Partial<TtsSettings> = {
      ttsProvider: engine
    };

    if (engine === "qwen_local") {
      patch.ttsLocalWsUrl = localUrlInput?.value ?? "ws://127.0.0.1:9100";
      patch.ttsLocalProfile = localProfileSelect?.value ?? "default";
    } else if (engine === "qwen_realtime") {
      if (cloudVoiceIdInput?.value) {
        patch.ttsVoiceId = cloudVoiceIdInput.value;
      }
    }

    void api.updateTtsSettings(patch).then(() => {
      const originalText = saveButton.textContent;
      saveButton.textContent = "已保存 ✓";
      saveButton.disabled = true;
      setTimeout(() => {
        saveButton.textContent = originalText;
        saveButton.disabled = false;
      }, 1800);
    });
  });

  // ── Audition ──────────────────────────────────────────────────────────

  auditionButton?.addEventListener("click", () => {
    api.ttsAudition("晚上好，我来陪你了。");
    const originalText = auditionButton.textContent;
    auditionButton.textContent = "播放中…";
    auditionButton.disabled = true;
    setTimeout(() => {
      auditionButton.textContent = originalText;
      auditionButton.disabled = false;
    }, 3000);
  });

  // ── Activate default category ─────────────────────────────────────────

  activateCategory("voice");
};

window.addEventListener("DOMContentLoaded", bootstrap);
