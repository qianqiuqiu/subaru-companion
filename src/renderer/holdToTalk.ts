export interface SpeechRecognitionLike {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
}

export interface HoldToTalkApi {
  startRecording(): void;
  stopRecording(payload?: {
    transcript?: string;
    audioBytes?: Uint8Array;
    audioMimeType?: string;
  }): void;
}

export interface VoiceCaptureDevice {
  start(): Promise<void> | void;
  stop(): Promise<{
    transcript?: string;
    audioBytes?: Uint8Array;
    audioMimeType?: string;
  }> | {
    transcript?: string;
    audioBytes?: Uint8Array;
    audioMimeType?: string;
  };
}

interface HoldToTalkOptions {
  button: HTMLButtonElement;
  api: HoldToTalkApi;
  recognition?: SpeechRecognitionLike;
  captureDevice?: VoiceCaptureDevice;
}

const MINIMUM_RECORDING_WINDOW_MS = 180;
const RELEASE_BUFFER_MS = 320;

export const attachHoldToTalk = ({
  button,
  api,
  recognition,
  captureDevice
}: HoldToTalkOptions): void => {
  let sessionState: "idle" | "arming" | "recording" | "release_pending" | "finalizing" = "idle";
  let transcriptSubmitted = false;
  let releaseRequested = false;
  let readyAt = 0;
  let finalizeTimer: ReturnType<typeof setTimeout> | undefined;

  const markInactive = (): void => {
    sessionState = "idle";
    releaseRequested = false;
    button.dataset.active = "false";
    if (finalizeTimer) {
      clearTimeout(finalizeTimer);
      finalizeTimer = undefined;
    }
  };

  const markActive = (): void => {
    sessionState = "arming";
    transcriptSubmitted = false;
    button.dataset.active = "true";
  };

  const finishWithoutTranscript = (): void => {
    if (transcriptSubmitted) {
      markInactive();
      return;
    }

    transcriptSubmitted = true;
    api.stopRecording();
    markInactive();
  };

  const finalizeCapture = (): void => {
    if (sessionState === "idle" || sessionState === "finalizing") {
      return;
    }

    sessionState = "finalizing";
    if (recognition) {
      recognition.stop();
      return;
    }

    if (captureDevice) {
      void Promise.resolve(captureDevice.stop())
        .then((payload) => {
          if (!payload) {
            finishWithoutTranscript();
            return;
          }

          transcriptSubmitted = true;
          api.stopRecording(payload);
          markInactive();
        })
        .catch(() => {
          finishWithoutTranscript();
        });
      return;
    }

    finishWithoutTranscript();
  };

  const scheduleFinalizeCapture = (): void => {
    if (!releaseRequested) {
      return;
    }

    if (finalizeTimer) {
      clearTimeout(finalizeTimer);
    }

    const recordingElapsed = readyAt > 0 ? Date.now() - readyAt : 0;
    const remainingMinimumWindow = Math.max(0, MINIMUM_RECORDING_WINDOW_MS - recordingElapsed);
    sessionState = "release_pending";
    finalizeTimer = setTimeout(() => {
      finalizeCapture();
    }, remainingMinimumWindow + RELEASE_BUFFER_MS);
  };

  const submitTranscript = (transcript: string): void => {
    if (transcriptSubmitted) {
      markInactive();
      return;
    }

    transcriptSubmitted = true;
    api.stopRecording({ transcript });
    markInactive();
  };

  if (recognition) {
    recognition.onresult = (event) => {
      const transcript = Array.from(event.results)
        .map((result) => result[0]?.transcript ?? "")
        .join("")
        .trim();

      if (transcript) {
        submitTranscript(transcript);
        return;
      }

      finishWithoutTranscript();
    };

    recognition.onerror = () => {
      finishWithoutTranscript();
    };

    recognition.onend = () => {
      if (!transcriptSubmitted) {
        finishWithoutTranscript();
      } else {
        markInactive();
      }
    };
  }

  const startHold = (event: PointerEvent): void => {
    event.preventDefault();
    if (sessionState !== "idle") {
      return;
    }

    api.startRecording();
    markActive();
    recognition?.start();
    if (!captureDevice) {
      readyAt = Date.now();
      sessionState = "recording";
      return;
    }

    void Promise.resolve(captureDevice.start())
      .then(() => {
        readyAt = Date.now();
        sessionState = "recording";
        scheduleFinalizeCapture();
      })
      .catch(() => {
        finishWithoutTranscript();
      });
  };

  const endHold = (event: PointerEvent): void => {
    event.preventDefault();
    if (sessionState === "idle" || sessionState === "finalizing") {
      return;
    }

    if (recognition) {
      finalizeCapture();
      return;
    }

    releaseRequested = true;
    if (captureDevice) {
      scheduleFinalizeCapture();
      return;
    }

    finalizeCapture();
  };

  button.addEventListener("pointerdown", startHold);
  button.addEventListener("pointerup", endHold);
  button.addEventListener("pointercancel", endHold);
  button.addEventListener("lostpointercapture", endHold);
  button.addEventListener("pointerleave", (event) => {
    if (sessionState !== "idle" && event.buttons === 0) {
      endHold(event);
    }
  });
  button.addEventListener("click", (event) => {
    event.preventDefault();
  });
};
