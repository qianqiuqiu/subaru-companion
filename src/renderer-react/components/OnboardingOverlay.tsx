import { useState } from "react";
import type { OnboardingSnapshot, TtsSettings } from "../../shared/contracts";
import type { OnboardingStep } from "../hooks/useOnboarding";

interface OnboardingOverlayProps {
  snapshot: OnboardingSnapshot | null;
  ttsSettings: TtsSettings | null;
  currentStep: OnboardingStep;
  apiKeyStatus: string;
  onSaveApiKey: (key: string) => Promise<unknown>;
  onSkipApiKey: () => Promise<void>;
  onSaveTts: (provider: TtsSettings["ttsProvider"]) => Promise<void>;
  onSkipTts: () => Promise<void>;
  onComplete: () => Promise<void>;
  onClose: () => void;
}

const STEPS: OnboardingStep[] = ["api_key", "tts", "done"];
const STEP_LABELS: Record<OnboardingStep, string> = {
  api_key: "API Key",
  tts: "Voice",
  done: "Done",
};

export const OnboardingOverlay = ({
  snapshot,
  ttsSettings,
  currentStep,
  apiKeyStatus,
  onSaveApiKey,
  onSkipApiKey,
  onSaveTts,
  onSkipTts,
  onComplete,
  onClose,
}: OnboardingOverlayProps) => {
  const [apiKeyValue, setApiKeyValue] = useState("");
  const [selectedEngine, setSelectedEngine] = useState<TtsSettings["ttsProvider"]>(
    ttsSettings?.ttsProvider ?? "qwen_local"
  );
  const [saving, setSaving] = useState(false);

  const handleSaveApiKey = async () => {
    if (!apiKeyValue.trim() && !snapshot?.apiKeyConfigured) return;
    setSaving(true);
    try {
      await onSaveApiKey(apiKeyValue.trim());
      setApiKeyValue("");
    } finally {
      setSaving(false);
    }
  };

  const handleSaveTts = async () => {
    setSaving(true);
    try {
      await onSaveTts(selectedEngine);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="onboarding-overlay">
      <div className="onboarding-backdrop" />
      <div className="onboarding-panel">
        <button className="onboarding-close" type="button" onClick={onClose}>
          Later
        </button>

        {/* Progress chips */}
        <div className="onboarding-progress">
          {STEPS.map((step) => (
            <span
              key={step}
              className={`onboarding-chip ${step === currentStep ? "active" : ""}`}
            >
              {STEP_LABELS[step]}
            </span>
          ))}
        </div>

        <div className="onboarding-copy">
          <p className="onboarding-kicker">Soft Onboarding</p>
          <h2>Getting your companion ready</h2>
        </div>

        {/* API Key step */}
        {currentStep === "api_key" && (
          <div className="onboarding-step">
            <p className="onboarding-body">
              Save your OpenAI API Key to enable conversations. You can also skip and configure later.
            </p>
            <p className="onboarding-note">{apiKeyStatus}</p>
            <label className="onboarding-field">
              <span>OpenAI API Key</span>
              <input
                type="password"
                placeholder="sk-..."
                value={apiKeyValue}
                onChange={(e) => setApiKeyValue(e.target.value)}
                autoComplete="off"
              />
            </label>
            <div className="onboarding-actions">
              <button
                className="btn-secondary"
                type="button"
                onClick={onSkipApiKey}
              >
                Skip
              </button>
              <button
                className="btn-primary"
                type="button"
                onClick={handleSaveApiKey}
                disabled={saving || (!apiKeyValue.trim() && !snapshot?.apiKeyConfigured)}
              >
                Save & Continue
              </button>
            </div>
          </div>
        )}

        {/* TTS step */}
        {currentStep === "tts" && (
          <div className="onboarding-step">
            <p className="onboarding-body">
              Pick a voice engine. You can fine-tune this later in settings.
            </p>
            <div className="onboarding-engine-list">
              {([
                { value: "qwen_local" as const, label: "Local Qwen TTS", desc: "Connect to local TTS service for low-latency streaming." },
                { value: "qwen_realtime" as const, label: "Cloud Qwen TTS", desc: "Use cloud voice synthesis." },
                { value: "windows_fallback" as const, label: "System Voice", desc: "No setup needed, uses system TTS." },
              ]).map(({ value, label, desc }) => (
                <label key={value} className={`engine-option ${selectedEngine === value ? "selected" : ""}`}>
                  <input
                    type="radio"
                    name="tts-engine"
                    value={value}
                    checked={selectedEngine === value}
                    onChange={() => setSelectedEngine(value)}
                  />
                  <span>
                    <strong>{label}</strong>
                    <small>{desc}</small>
                  </span>
                </label>
              ))}
            </div>
            <div className="onboarding-actions">
              <button className="btn-secondary" type="button" onClick={onSkipTts}>
                Skip
              </button>
              <button
                className="btn-primary"
                type="button"
                onClick={handleSaveTts}
                disabled={saving}
              >
                Save & Continue
              </button>
            </div>
          </div>
        )}

        {/* Done step */}
        {currentStep === "done" && (
          <div className="onboarding-step">
            <p className="onboarding-body">
              Everything's ready. Start chatting, and adjust settings whenever you want.
            </p>
            <div className="onboarding-actions onboarding-actions-end">
              <button
                className="btn-primary"
                type="button"
                onClick={onComplete}
                disabled={saving}
              >
                Get Started
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
