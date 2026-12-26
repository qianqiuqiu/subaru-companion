import {
  attachHoldToTalk,
  type HoldToTalkApi,
  type SpeechRecognitionLike,
  type VoiceCaptureDevice
} from "./holdToTalk.js";
import type { ResolvedInputPolicy } from "../shared/inputPolicy.js";

interface VoiceControlOptions {
  button: HTMLButtonElement;
  hint: HTMLElement;
  settingsPanel: HTMLElement;
  api: HoldToTalkApi;
  recognition?: SpeechRecognitionLike;
  captureDevice?: VoiceCaptureDevice;
  voiceAvailable: boolean;
  unavailableMessage: string;
  policy?: ResolvedInputPolicy;
}

export const configureVoiceControl = ({
  button,
  hint,
  settingsPanel,
  api,
  recognition,
  captureDevice,
  voiceAvailable,
  unavailableMessage,
  policy
}: VoiceControlOptions): void => {
  const showUnavailableState = (event: Event): void => {
    event.preventDefault();
    hint.textContent = unavailableMessage;
    settingsPanel.hidden = false;
  };

  if (policy && !policy.voiceEnabled) {
    button.disabled = true;
    button.dataset.disabled = "true";
    button.textContent = "语音已关闭";
    button.addEventListener("pointerdown", showUnavailableState);
    button.addEventListener("click", showUnavailableState);
    return;
  }

  if (voiceAvailable) {
    button.disabled = false;
    delete button.dataset.disabled;
    attachHoldToTalk({
      button,
      api,
      ...(recognition ? { recognition } : {}),
      ...(captureDevice ? { captureDevice } : {})
    });
    return;
  }

  button.textContent = "语音开发中";
  button.dataset.disabled = "true";
  button.disabled = true;

  button.addEventListener("pointerdown", showUnavailableState);
  button.addEventListener("click", showUnavailableState);
};
