import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ContextEvent, ScreenContextPayload } from "../../shared/contracts";
import { useApi } from "../hooks/useApi";
import { useRuntimeEvents } from "../hooks/useRuntimeEvents";
import { useAudioPlayer } from "../hooks/useAudioPlayer";
import { useMouthSync } from "../hooks/useMouthSync";
import { useInputPolicy } from "../hooks/useInputPolicy";
import { useOnboarding } from "../hooks/useOnboarding";
import { useVoiceRecorder } from "../hooks/useVoiceRecorder";
import { PetAvatar } from "../components/PetAvatar";
import { OnboardingOverlay } from "../components/OnboardingOverlay";
import { useEyeTracking } from "../components/useEyeTracking";

interface StagedCapture {
  payload: ScreenContextPayload;
  dataUrl: string;
}

export const App = () => {
  const api = useApi();
  const petState = useRuntimeEvents();
  const { analyserRef, isStreamActiveRef } = useAudioPlayer();
  const isSpeaking = petState.interactionState === "speaking";
  const mouthOpenness = useMouthSync(analyserRef, isSpeaking, isStreamActiveRef);
  const inputPolicy = useInputPolicy();
  const onboarding = useOnboarding();
  const voiceRecorder = useVoiceRecorder(api);
  const stageRef = useRef<HTMLDivElement>(null);
  const baseAnim = useEyeTracking(stageRef);

  // Blend audio-driven mouth openness into the animation.
  // When audio is playing (mouthOpenness > 0), override cursor-based mouth scale
  // with audio-driven values. This works even after the backend transitions away
  // from "speaking" state, as long as audio buffers are still playing.
  const anim = useMemo(() => {
    if (mouthOpenness <= 0) return baseAnim;
    const MOUTH_MIN = 0.25;
    const MOUTH_MAX = 1.0;
    return {
      ...baseAnim,
      mouthScaleY: MOUTH_MIN + mouthOpenness * (MOUTH_MAX - MOUTH_MIN),
    };
  }, [baseAnim, mouthOpenness]);

  // Click-through: transparent pixels pass mouse to desktop
  useEffect(() => {
    const onMouseMove = (e: MouseEvent) => {
      const el = document.elementFromPoint(e.clientX, e.clientY);
      const isOverContent =
        el?.classList.contains("character-layer") ||
        el?.classList.contains("input-field") ||
        el?.classList.contains("capture-dismiss") ||
        el?.classList.contains("mic-button") ||
        el?.closest(".character-stage") !== null ||
        el?.closest(".input-zone") !== null ||
        el?.closest(".hint-bubble") !== null ||
        el?.closest(".onboarding-overlay") !== null;

      api.setIgnoreMouseEvents(!isOverContent, { forward: true });
    };

    document.addEventListener("mousemove", onMouseMove);
    return () => document.removeEventListener("mousemove", onMouseMove);
  }, [api]);

  const [textValue, setTextValue] = useState("");
  const [hintOverride, setHintOverride] = useState<string | null>(null);
  const [inputVisible, setInputVisible] = useState(false);
  const [firstConvShown, setFirstConvShown] = useState(false);
  const [stagedCapture, setStagedCapture] = useState<StagedCapture | null>(null);
  const textInputRef = useRef<HTMLInputElement>(null);

  const hint = hintOverride ?? petState.hint;

  // First conversation intro
  useEffect(() => {
    if (firstConvShown) return;
    const snap = onboarding.snapshot;
    if (!snap?.onboarding.completedOnboarding) return;
    if (snap.onboarding.firstConversationShown || onboarding.visible) return;
    if (petState.interactionState !== "idle" && petState.interactionState !== "cooldown") return;

    setFirstConvShown(true);
    setHintOverride("I'm Awa Subaru. Click me to chat.");
    void api.updateOnboardingState({ firstConversationShown: true });
  }, [
    firstConvShown,
    onboarding.snapshot,
    onboarding.visible,
    petState.interactionState,
    api,
  ]);

  // Screen capture blocked
  useEffect(() => {
    const unsub = api.onScreenCaptureBlocked(({ appName }) => {
      const msg = `${appName} not on whitelist — skipping.`;
      setHintOverride(msg);
      const timer = setTimeout(() => setHintOverride((prev) => (prev === msg ? null : prev)), 4000);
      return () => clearTimeout(timer);
    });
    return unsub;
  }, [api]);

  const buildContextEvents = useCallback(
    (payload: ScreenContextPayload): ContextEvent[] => {
      const events: ContextEvent[] = [];
      if (payload.appName || payload.windowTitle) {
        events.push({
          type: "active_app_context",
          ...(payload.appName ? { appName: payload.appName } : {}),
          ...(payload.windowTitle ? { windowTitle: payload.windowTitle } : {}),
          timestamp: payload.capturedAt ?? Date.now(),
        });
      }
      events.push({
        type: "screen_snapshot",
        imageBase64: payload.imageBase64,
        mimeType: payload.mimeType,
        timestamp: payload.capturedAt ?? Date.now(),
      });
      return events;
    },
    []
  );

  // Submit text — if there's a staged capture, attach it
  const submitText = useCallback(() => {
    const text = textValue.trim();
    if (!text && !stagedCapture) return;

    const events: ContextEvent[] = [];

    if (stagedCapture) {
      events.push(...buildContextEvents(stagedCapture.payload));
      setStagedCapture(null);
    }

    if (text) {
      events.push({
        type: "user_text" as const,
        text,
        timestamp: Date.now(),
      });
    }

    api.submitContextEvents(events);
    setTextValue("");
    setHintOverride(null);
  }, [api, textValue, stagedCapture, buildContextEvents]);

  // Screen capture (triggered by main process shortcut)
  const handleScreenCapture = useCallback(() => {
    setHintOverride("Capturing screen...");
    void api.captureScreenContext().then((capture) => {
      setStagedCapture({
        payload: capture,
        dataUrl: `data:${capture.mimeType};base64,${capture.imageBase64}`,
      });
      setHintOverride("Screenshot attached. Type a message or press Enter to send.");
      setInputVisible(true);
      setTimeout(() => textInputRef.current?.focus(), 50);
    }).catch(() => {
      setHintOverride("Screen capture failed.");
    });
  }, [api]);

  // Region capture (triggered by main process shortcut)
  const handleRegionCapture = useCallback(() => {
    void api.requestRegionScreenCapture().then((result) => {
      if (!result.ok) {
        if (result.reason !== "cancelled") {
          setHintOverride("Region capture failed.");
        }
        return;
      }
      setStagedCapture({
        payload: result.payload,
        dataUrl: `data:${result.payload.mimeType};base64,${result.payload.imageBase64}`,
      });
      setHintOverride("Region captured. Type a message or press Enter to send.");
      setInputVisible(true);
      setTimeout(() => textInputRef.current?.focus(), 50);
    });
  }, [api]);

  // Listen for main-process-triggered captures via IPC
  useEffect(() => {
    const w = window as unknown as {
      desktopCompanion: {
        onTriggerScreenCapture?: (cb: () => void) => () => void;
        onTriggerRegionCapture?: (cb: () => void) => () => void;
        onTriggerVoiceInput?: (cb: () => void) => () => void;
      };
    };
    const unsubs: (() => void)[] = [];
    if (w.desktopCompanion.onTriggerScreenCapture) {
      unsubs.push(w.desktopCompanion.onTriggerScreenCapture(handleScreenCapture));
    }
    if (w.desktopCompanion.onTriggerRegionCapture) {
      unsubs.push(w.desktopCompanion.onTriggerRegionCapture(handleRegionCapture));
    }
    if (w.desktopCompanion.onTriggerVoiceInput) {
      unsubs.push(w.desktopCompanion.onTriggerVoiceInput(() => voiceRecorder.toggleRecording()));
    }
    return () => unsubs.forEach((u) => u());
  }, [handleScreenCapture, handleRegionCapture, voiceRecorder.toggleRecording]);

  // Show/clear hint when voice recording state changes
  useEffect(() => {
    if (voiceRecorder.isRecording) {
      setHintOverride("正在录音…松手或再按一次发送");
    } else {
      setHintOverride((prev) =>
        prev === "正在录音…松手或再按一次发送" ? null : prev
      );
    }
  }, [voiceRecorder.isRecording]);

  const dismissCapture = useCallback(() => {
    setStagedCapture(null);
    setHintOverride(null);
  }, []);

  // Click character to toggle input
  const handleCharacterClick = useCallback(() => {
    setInputVisible((prev) => {
      if (!prev) {
        setTimeout(() => textInputRef.current?.focus(), 50);
      }
      return !prev;
    });
  }, []);

  // Right-click character to open settings
  const handleCharacterContextMenu = useCallback((e: React.MouseEvent) => {
    e.preventDefault();
    api.openSettingsWindow();
  }, [api]);

  // Escape to dismiss input
  const handleInputKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      if (e.key === "Enter") {
        submitText();
      } else if (e.key === "Escape") {
        setInputVisible(false);
        setStagedCapture(null);
        setHintOverride(null);
      }
    },
    [submitText]
  );

  const { interactionState, moodTag } = petState;

  return (
    <div
      className="companion-shell"
      data-state={interactionState}
      data-mood={moodTag}
    >
      {/* Character */}
      <div ref={stageRef}>
        <PetAvatar
          state={interactionState}
          mood={moodTag}
          anim={anim}
          onClick={handleCharacterClick}
          onContextMenu={handleCharacterContextMenu}
          moveWindow={api.moveWindow.bind(api)}
        />
      </div>

      {/* Hint bubble — only during active states (thinking/speaking/error), not idle standby */}
      {hint && !inputVisible && interactionState !== "idle" && interactionState !== "cooldown" && (
        <div className="hint-bubble">{hint}</div>
      )}

      {/* Input zone — revealed on click */}
      {inputVisible && (
        <div className="input-zone">
          {/* Capture preview strip */}
          {stagedCapture && (
            <div className="capture-preview-strip">
              <img
                src={stagedCapture.dataUrl}
                alt="Captured"
                className="capture-thumb"
              />
              <span className="capture-label">Attached</span>
              <button
                className="capture-dismiss"
                type="button"
                onClick={dismissCapture}
                title="Remove"
              >
                &times;
              </button>
            </div>
          )}

          {/* Input container (U-shape bottom) */}
          <div className="input-container">
            <input
              ref={textInputRef}
              className="input-field"
              type="text"
              placeholder={stagedCapture ? "Describe what to look at..." : "Say something..."}
              value={textValue}
              onChange={(e) => setTextValue(e.target.value)}
              onKeyDown={handleInputKeyDown}
              disabled={!inputPolicy.policy?.textEnabled}
            />
            <button
              className={`mic-button${voiceRecorder.isRecording ? " recording" : ""}`}
              type="button"
              onClick={voiceRecorder.toggleRecording}
              title={voiceRecorder.isRecording ? "停止录音" : "语音输入"}
            >
              {voiceRecorder.isRecording ? (
                <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor"><rect x="3" y="3" width="10" height="10" rx="1.5" /></svg>
              ) : (
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                  <rect x="9" y="1" width="6" height="12" rx="3" />
                  <path d="M5 10a7 7 0 0 0 14 0" />
                  <line x1="12" y1="17" x2="12" y2="22" />
                </svg>
              )}
            </button>
          </div>
        </div>
      )}

      {/* Onboarding overlay */}
      {onboarding.visible && (
        <OnboardingOverlay
          snapshot={onboarding.snapshot}
          ttsSettings={onboarding.ttsSettings}
          currentStep={onboarding.currentStep}
          apiKeyStatus={onboarding.describeApiKeyStatus()}
          onSaveApiKey={onboarding.saveApiKey}
          onSkipApiKey={onboarding.skipApiKey}
          onSaveTts={onboarding.saveTts}
          onSkipTts={onboarding.skipTts}
          onComplete={onboarding.complete}
          onClose={onboarding.close}
        />
      )}
    </div>
  );
};
