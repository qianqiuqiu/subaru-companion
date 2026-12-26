import type { MoodTag, InteractionState } from "../shared/contracts";
import type { RuntimeEventPayload } from "../shared/ipc";
import { updatePresentationDom } from "./presentation/presentationDom";
import { PRESENTATION_CLIPS } from "./presentation/clipManifest";
import { createIdleScheduler } from "./presentation/idleScheduler";
import type { IdleScheduler } from "./presentation/idleScheduler";
import { createSpeakingMotionController } from "./presentation/speakingMotionController";
import type { SpeakingMotionController } from "./presentation/speakingMotionController";
import { createThinkingScheduler } from "./presentation/thinkingScheduler";
import type { ThinkingScheduler } from "./presentation/thinkingScheduler";

export interface Base64AudioPlayer {
  playBase64Audio(base64Audio: string): Promise<void> | void;
  startStream(options: {
    streamId: string;
    sampleRate: number;
    channels: number;
    encoding: "pcm_s16le";
  }): void;
  appendStreamChunk(chunk: {
    streamId: string;
    sequence: number;
    audioBase64: string;
  }): void;
  finishStream(streamId: string): void;
  failStream(streamId: string): void;
  cancelStream(streamId: string): void;
}

export interface PetRendererControllerOptions {
  document: Document;
  audioPlayer: Base64AudioPlayer;
}

const stateLabelMap: Record<InteractionState, string> = {
  idle: "idle · 待机",
  listening: "listening · 聆听",
  thinking: "thinking · 思考",
  speaking: "speaking · 播报",
  cooldown: "cooldown · 缓和",
  error: "error · 走神"
};

const moodLabelMap: Record<MoodTag, string> = {
  calm: "平静",
  warm: "温柔",
  playful: "俏皮",
  focused: "专注",
  concerned: "关心",
  sleepy: "困倦"
};

export const createPetRendererController = (
  options: PetRendererControllerOptions
) => {
  const root = options.document.querySelector<HTMLElement>("#pet-shell");
  const status = options.document.querySelector<HTMLElement>("#pet-status");
  const hint = options.document.querySelector<HTMLElement>("#pet-hint");
  const settingsPanel = options.document.querySelector<HTMLElement>("#settings-panel");

  if (!root || !status || !hint || !settingsPanel) {
    throw new Error("Pet shell markup is incomplete.");
  }

  let disposed = false;
  let revertTimer: ReturnType<typeof setTimeout> | null = null;
  let settleTimer: ReturnType<typeof setTimeout> | null = null;

  const speakingMotion: SpeakingMotionController = createSpeakingMotionController();

  const idleScheduler: IdleScheduler = createIdleScheduler({
    onInsert: (clipId) => {
      const clipLayer = root.querySelector<HTMLElement>("#pet-clip-layer");
      if (!clipLayer) return;

      // Show the insert clip
      clipLayer.dataset.activeClip = clipId;

      // Revert to idle_breathe_soft after the insert's estimated duration
      const durationMs = PRESENTATION_CLIPS[clipId].estimatedDurationMs ?? 1500;
      if (revertTimer !== null) clearTimeout(revertTimer);
      revertTimer = setTimeout(() => {
        revertTimer = null;
        // Only revert if still in idle state
        if (root.dataset.state === "idle" || root.dataset.state === "cooldown") {
          clipLayer.dataset.activeClip = PRESENTATION_CLIPS.idle_breathe_soft.id;
        }
      }, durationMs);
    }
  });

  const thinkingScheduler: ThinkingScheduler = createThinkingScheduler({
    onInsert: (clipId) => {
      const clipLayer = root.querySelector<HTMLElement>("#pet-clip-layer");
      if (!clipLayer) return;
      clipLayer.dataset.activeClip = clipId;
    }
  });

  const SETTLE_WINDOW_MS = 500;

  const handleRuntimeEvent = (event: RuntimeEventPayload): void => {
    if (disposed) return;

    if (event.type === "runtime:state-updated") {
      const previousState = root.dataset.state as InteractionState | undefined;
      const isSpeakingToIdle =
        previousState === "speaking" &&
        (event.state === "idle" || event.state === "cooldown");

      root.dataset.state = event.state;
      status.textContent = `${stateLabelMap[event.state]} · ${moodLabelMap[event.moodTag]}`;
      hint.textContent = event.hint ?? "我在这里。";
      updatePresentationDom(root, event.state, event.moodTag);

      if (event.state === "speaking") {
        // Entering or staying in speaking: clear any pending settle timer and
        // ensure the speaking clip is active.
        if (settleTimer !== null) {
          clearTimeout(settleTimer);
          settleTimer = null;
        }
        // Start audio-driven motion when entering speaking
        if (previousState !== "speaking") {
          speakingMotion.start();
          root.style.setProperty("--speaking-motion", String(speakingMotion.getFallbackMotion()));
        }
      } else if (previousState === "speaking") {
        // Stop motion when leaving speaking
        speakingMotion.stop();
        root.style.removeProperty("--speaking-motion");
      }

      if (event.state === "thinking") {
        thinkingScheduler.start();
      }

      if (event.state === "idle" || event.state === "cooldown") {
        if (isSpeakingToIdle) {
          // Restore the speaking clip immediately after updatePresentationDom
          // set it to idle, so we can hold it for the settle window.
          const clipLayer = root.querySelector<HTMLElement>("#pet-clip-layer");
          if (clipLayer) {
            clipLayer.dataset.activeClip = PRESENTATION_CLIPS.speaking_soft_loop.id;
          }
          // After the settle window, switch to the idle clip and start scheduling.
          settleTimer = setTimeout(() => {
            settleTimer = null;
            if (root.dataset.state === "idle" || root.dataset.state === "cooldown") {
              const cl = root.querySelector<HTMLElement>("#pet-clip-layer");
              if (cl) {
                cl.dataset.activeClip = PRESENTATION_CLIPS.idle_breathe_soft.id;
              }
              idleScheduler.start();
            }
          }, SETTLE_WINDOW_MS);
        } else if (previousState !== "idle" && previousState !== "cooldown") {
          // Start (or restart) idle scheduling when entering idle/cooldown from non-speaking/non-cooldown
          idleScheduler.start();
        }
      } else {
        // Cancel idle and thinking scheduling when leaving these states
        idleScheduler.cancel();
        thinkingScheduler.cancel();
        if (revertTimer !== null) {
          clearTimeout(revertTimer);
          revertTimer = null;
        }
      }
      return;
    }

    if (event.type === "runtime:audio-ready") {
      root.dataset.mood = event.moodTag;
      void options.audioPlayer.playBase64Audio(event.audioBase64);
      return;
    }

    if (event.type === "runtime:audio-stream-started") {
      root.dataset.mood = event.moodTag;
      options.audioPlayer.startStream({
        streamId: event.streamId,
        sampleRate: event.sampleRate,
        channels: event.channels,
        encoding: event.encoding
      });
      return;
    }

    if (event.type === "runtime:audio-chunk") {
      options.audioPlayer.appendStreamChunk({
        streamId: event.streamId,
        sequence: event.sequence,
        audioBase64: event.audioBase64
      });
      return;
    }

    if (event.type === "runtime:audio-stream-finished") {
      options.audioPlayer.finishStream(event.streamId);
      return;
    }

    if (event.type === "runtime:audio-stream-failed") {
      options.audioPlayer.failStream(event.streamId);
      hint.textContent = event.message;
      return;
    }

    if (event.type === "runtime:audio-stream-cancelled") {
      options.audioPlayer.cancelStream(event.streamId);
      return;
    }

    if (event.type === "runtime:error-state") {
      root.dataset.state = "error";
      status.textContent = stateLabelMap.error;
      hint.textContent = event.message;
      return;
    }

    settingsPanel.hidden = false;
    hint.textContent = event.message;
  };

  const dispose = (): void => {
    if (disposed) return;
    disposed = true;
    idleScheduler.dispose();
    thinkingScheduler.dispose();
    speakingMotion.dispose();
    if (revertTimer !== null) {
      clearTimeout(revertTimer);
      revertTimer = null;
    }
    if (settleTimer !== null) {
      clearTimeout(settleTimer);
      settleTimer = null;
    }
  };

  return {
    handleRuntimeEvent,
    dispose
  };
};
