import { useEffect, useRef } from "react";
import type { RuntimeOutboundEvent } from "../../shared/contracts";
import { createBufferGate } from "../../renderer/audioBufferGate";
import type { BufferGate } from "../../renderer/audioBufferGate";
import { useApi } from "./useApi";

interface AudioPlayerState {
  audioContext: AudioContext | undefined;
  analyser: AnalyserNode | undefined;
  activeStreamId: string | undefined;
  activeSampleRate: number;
  scheduledTime: number;
  activeSources: Set<AudioBufferSourceNode>;
  bufferGate: BufferGate<{ streamId: string; sequence: number; audioBase64: string }> | undefined;
  /** True after runtime:audio-stream-finished — no more chunks will arrive. */
  streamFullyReceived: boolean;
}

const decodeBase64 = (base64Audio: string): Uint8Array => {
  const binary = atob(base64Audio);
  return Uint8Array.from(binary, (c) => c.charCodeAt(0));
};

const getOrCreateAudioContext = (state: AudioPlayerState): AudioContext => {
  if (!state.audioContext) {
    const Ctor = window.AudioContext ?? window.webkitAudioContext;
    if (!Ctor) throw new Error("AudioContext unavailable");
    state.audioContext = new Ctor();
  }
  if (!state.analyser) {
    const analyser = state.audioContext.createAnalyser();
    analyser.fftSize = 256;
    analyser.smoothingTimeConstant = 0.4;
    analyser.connect(state.audioContext.destination);
    state.analyser = analyser;
  }
  return state.audioContext;
};

const stopAllSources = (state: AudioPlayerState): void => {
  for (const source of state.activeSources) {
    try { source.stop(); } catch { /* already finished */ }
  }
  state.activeSources.clear();
};

const scheduleChunk = (
  state: AudioPlayerState,
  chunk: { streamId: string; sequence: number; audioBase64: string },
  onSourceEnded?: () => void,
): void => {
  const ctx = getOrCreateAudioContext(state);
  const bytes = decodeBase64(chunk.audioBase64);
  const frameCount = Math.max(1, Math.floor(bytes.length / 2));
  const audioBuffer = ctx.createBuffer(1, frameCount, state.activeSampleRate);
  const channel = audioBuffer.getChannelData(0);

  for (let i = 0; i < frameCount; i++) {
    const low = bytes[i * 2] ?? 0;
    const high = bytes[i * 2 + 1] ?? 0;
    const sample = (high << 8) | low;
    const signed = sample >= 0x8000 ? sample - 0x10000 : sample;
    channel[i] = signed / 32768;
  }

  const source = ctx.createBufferSource();
  source.buffer = audioBuffer;
  // Route through analyser for lip-sync amplitude data
  const dest = state.analyser ?? ctx.destination;
  source.connect(dest);
  source.onended = () => {
    state.activeSources.delete(source);
    onSourceEnded?.();
  };

  const startAt = Math.max(ctx.currentTime + 0.02, state.scheduledTime);
  source.start(startAt);
  state.scheduledTime = startAt + audioBuffer.duration;
  state.activeSources.add(source);
};

export interface AudioPlayerHandle {
  /** AnalyserNode for reading audio amplitude (lip-sync). May be undefined before first playback. */
  analyserRef: React.RefObject<AnalyserNode | undefined>;
  /** True while audio chunks are being scheduled or still playing back. */
  isStreamActiveRef: React.RefObject<boolean>;
}

export const useAudioPlayer = (): AudioPlayerHandle => {
  const api = useApi();
  const stateRef = useRef<AudioPlayerState>({
    audioContext: undefined,
    analyser: undefined,
    activeStreamId: undefined,
    activeSampleRate: 24000,
    scheduledTime: 0,
    activeSources: new Set(),
    bufferGate: undefined,
    streamFullyReceived: false,
  });
  const analyserRef = useRef<AnalyserNode | undefined>(undefined);
  const isStreamActiveRef = useRef(false);

  useEffect(() => {
    const s = stateRef.current;

    /** Mark stream inactive when all chunks received AND all sources done. */
    const maybeDeactivateStream = () => {
      if (s.streamFullyReceived && s.activeSources.size === 0) {
        isStreamActiveRef.current = false;
      }
    };

    const scheduleWithTracking = (
      chunk: { streamId: string; sequence: number; audioBase64: string },
    ) => scheduleChunk(s, chunk, maybeDeactivateStream);

    const handleEvent = (event: RuntimeOutboundEvent) => {
      switch (event.type) {
        case "runtime:audio-ready": {
          const bytes = decodeBase64(event.audioBase64);
          const safeBytes = new Uint8Array(bytes.byteLength);
          safeBytes.set(bytes);
          const blob = new Blob([safeBytes.buffer], { type: "audio/wav" });
          const url = URL.createObjectURL(blob);
          const audio = new Audio(url);
          void audio.play();
          audio.onended = () => URL.revokeObjectURL(url);
          break;
        }

        case "runtime:audio-stream-started": {
          if (event.encoding !== "pcm_s16le") break;
          const ctx = getOrCreateAudioContext(s);
          void ctx.resume();
          stopAllSources(s);
          s.activeStreamId = event.streamId;
          s.activeSampleRate = event.sampleRate;
          s.scheduledTime = ctx.currentTime;
          s.bufferGate = createBufferGate();
          s.streamFullyReceived = false;
          // Expose analyser for lip-sync
          analyserRef.current = s.analyser;
          isStreamActiveRef.current = true;
          break;
        }

        case "runtime:audio-chunk": {
          if (s.activeStreamId !== event.streamId) break;
          const gate = s.bufferGate;
          if (!gate) { scheduleWithTracking(event); break; }

          const ctx = getOrCreateAudioContext(s);
          if (gate.getState() === "playing" && ctx.currentTime >= s.scheduledTime) {
            gate.notifyBufferExhausted();
          }

          const result = gate.enqueue(event);
          if (result.shouldDrain) {
            for (const c of result.chunks) scheduleWithTracking(c);
          }
          break;
        }

        case "runtime:audio-stream-finished": {
          if (s.activeStreamId !== event.streamId) break;
          if (s.bufferGate) {
            const result = s.bufferGate.finish();
            if (result.shouldDrain) {
              for (const c of result.chunks) scheduleWithTracking(c);
            }
            s.bufferGate = undefined;
          }
          s.activeStreamId = undefined;
          s.streamFullyReceived = true;
          maybeDeactivateStream();
          break;
        }

        case "runtime:audio-stream-failed":
        case "runtime:audio-stream-cancelled": {
          if (s.activeStreamId !== event.streamId) break;
          if (s.bufferGate) { s.bufferGate.reset(); s.bufferGate = undefined; }
          stopAllSources(s);
          s.activeStreamId = undefined;
          s.streamFullyReceived = true;
          isStreamActiveRef.current = false;
          s.scheduledTime = 0;
          break;
        }
      }
    };

    const unsubscribe = api.onRuntimeEvent(handleEvent);
    return unsubscribe;
  }, [api]);

  return { analyserRef, isStreamActiveRef };
};
