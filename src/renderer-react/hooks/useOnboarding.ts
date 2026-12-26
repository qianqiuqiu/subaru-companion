import { useState, useEffect, useCallback, useRef } from "react";
import type { OnboardingSnapshot, TtsSettings } from "../../shared/contracts";
import { useApi } from "./useApi";

export type OnboardingStep = "api_key" | "tts" | "done";

const getNextStep = (snapshot: OnboardingSnapshot): OnboardingStep => {
  if (snapshot.onboarding.completedOnboarding || snapshot.onboarding.lastCompletedStep === "done") return "done";
  if (snapshot.onboarding.lastCompletedStep === "tts") return "done";
  if (snapshot.onboarding.lastCompletedStep === "api_key") return "tts";
  if (snapshot.inferenceBackend === "self_hosted" && !snapshot.apiKeyConfigured) return "tts";
  return "api_key";
};

export const useOnboarding = () => {
  const api = useApi();
  const [snapshot, setSnapshot] = useState<OnboardingSnapshot | null>(null);
  const [ttsSettings, setTtsSettings] = useState<TtsSettings | null>(null);
  const [visible, setVisible] = useState(false);
  const [currentStep, setCurrentStep] = useState<OnboardingStep>("api_key");
  const seenMarkedRef = useRef(false);

  const refresh = useCallback(async () => {
    const [snap, tts] = await Promise.all([api.getOnboardingState(), api.getTtsSettings()]);
    setSnapshot(snap);
    setTtsSettings(tts);
    seenMarkedRef.current = snap.onboarding.hasSeenOnboarding;
    setCurrentStep(getNextStep(snap));
    return snap;
  }, [api]);

  const open = useCallback(
    (step?: OnboardingStep) => {
      if (step) setCurrentStep(step);
      setVisible(true);

      if (!seenMarkedRef.current && snapshot && !snapshot.onboarding.hasSeenOnboarding) {
        seenMarkedRef.current = true;
        void api.updateOnboardingState({ hasSeenOnboarding: true }).then(setSnapshot);
      }
    },
    [api, snapshot]
  );

  const close = useCallback(() => setVisible(false), []);

  const saveApiKey = useCallback(
    async (key: string) => {
      const next = await api.updateOnboardingState({
        lastCompletedStep: "api_key",
        ...(key ? { openaiApiKey: key } : {}),
      });
      setSnapshot(next);
      setCurrentStep("tts");
      return next;
    },
    [api]
  );

  const skipApiKey = useCallback(async () => {
    const next = await api.updateOnboardingState({ lastCompletedStep: "api_key" });
    setSnapshot(next);
    setCurrentStep("tts");
  }, [api]);

  const saveTts = useCallback(
    async (provider: TtsSettings["ttsProvider"]) => {
      const [nextTts, nextSnap] = await Promise.all([
        api.updateTtsSettings({ ttsProvider: provider }),
        api.updateOnboardingState({ lastCompletedStep: "tts" }),
      ]);
      setTtsSettings(nextTts);
      setSnapshot(nextSnap);
      setCurrentStep("done");
    },
    [api]
  );

  const skipTts = useCallback(async () => {
    const next = await api.updateOnboardingState({ lastCompletedStep: "tts" });
    setSnapshot(next);
    setCurrentStep("done");
  }, [api]);

  const complete = useCallback(async () => {
    const next = await api.updateOnboardingState({
      lastCompletedStep: "done",
      completedOnboarding: true,
    });
    setSnapshot(next);
    setVisible(false);
  }, [api]);

  // Initial load + listen for "open onboarding" from main process
  useEffect(() => {
    void refresh().then((snap) => {
      if (!snap.onboarding.hasSeenOnboarding) {
        open(getNextStep(snap));
      }
    });

    const unsub = api.onOpenOnboarding(() => {
      void refresh().then(() => open());
    });
    return unsub;
  }, [api, refresh, open]);

  const describeApiKeyStatus = (): string => {
    if (snapshot?.inferenceBackend === "self_hosted") {
      switch (snapshot.effectiveOpenAiApiKeySource) {
        case "stored":
          return "Detected a stored OpenAI API Key.";
        case "env":
          return "Detected an environment variable API Key.";
        default:
          return "Self-hosted mode: API key only needed for voice input.";
      }
    }
    switch (snapshot?.effectiveOpenAiApiKeySource) {
      case "stored":
        return "Detected a stored API Key.";
      case "env":
        return "Detected an environment variable API Key.";
      default:
        return "Save your key now, or skip to try later.";
    }
  };

  return {
    snapshot,
    ttsSettings,
    visible,
    currentStep,
    open,
    close,
    saveApiKey,
    skipApiKey,
    saveTts,
    skipTts,
    complete,
    describeApiKeyStatus,
  };
};
