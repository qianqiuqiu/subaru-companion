import { useCallback, useEffect, useRef, useState } from "react";
import type { DesktopCompanionApi } from "../../shared/ipc";

export interface VoiceRecorderState {
  isRecording: boolean;
  toggleRecording: () => void;
}

/**
 * Encode an AudioBuffer as a 16-bit mono WAV at the given sample rate.
 * This runs entirely in the renderer (Web Audio API) so no ffmpeg binary is
 * needed — which avoids macOS code-signing issues with bundled native binaries.
 */
function audioBufferToWav(buffer: AudioBuffer, targetSampleRate = 16000): ArrayBuffer {
  // Mix down to mono
  const numberOfChannels = buffer.numberOfChannels;
  const length = buffer.length;
  const mono = new Float32Array(length);
  for (let ch = 0; ch < numberOfChannels; ch++) {
    const channelData = buffer.getChannelData(ch);
    for (let i = 0; i < length; i++) {
      mono[i] += channelData[i] / numberOfChannels;
    }
  }

  // Resample to target rate using simple linear interpolation
  const srcRate = buffer.sampleRate;
  const ratio = srcRate / targetSampleRate;
  const outLength = Math.round(length / ratio);
  const resampled = new Int16Array(outLength);
  for (let i = 0; i < outLength; i++) {
    const srcIdx = i * ratio;
    const idx = Math.floor(srcIdx);
    const frac = srcIdx - idx;
    const s0 = mono[idx] ?? 0;
    const s1 = mono[Math.min(idx + 1, length - 1)] ?? 0;
    const sample = s0 + frac * (s1 - s0);
    resampled[i] = Math.max(-32768, Math.min(32767, Math.round(sample * 32767)));
  }

  // Build WAV file
  const wavDataBytes = resampled.length * 2;
  const wav = new ArrayBuffer(44 + wavDataBytes);
  const view = new DataView(wav);

  const writeString = (offset: number, str: string) => {
    for (let i = 0; i < str.length; i++) {
      view.setUint8(offset + i, str.charCodeAt(i));
    }
  };

  writeString(0, "RIFF");
  view.setUint32(4, 36 + wavDataBytes, true);
  writeString(8, "WAVE");
  writeString(12, "fmt ");
  view.setUint32(16, 16, true);           // PCM chunk size
  view.setUint16(20, 1, true);            // PCM format
  view.setUint16(22, 1, true);            // mono
  view.setUint32(24, targetSampleRate, true);
  view.setUint32(28, targetSampleRate * 2, true); // byte rate
  view.setUint16(32, 2, true);            // block align
  view.setUint16(34, 16, true);           // bits per sample
  writeString(36, "data");
  view.setUint32(40, wavDataBytes, true);

  const output = new Int16Array(wav, 44);
  output.set(resampled);

  return wav;
}

export function useVoiceRecorder(api: DesktopCompanionApi): VoiceRecorderState {
  const [isRecording, setIsRecording] = useState(false);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);

  // Clean up on unmount
  useEffect(() => {
    return () => {
      if (recorderRef.current && recorderRef.current.state !== "inactive") {
        recorderRef.current.stop();
      }
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((t) => t.stop());
      }
    };
  }, []);

  const toggleRecording = useCallback(() => {
    if (recorderRef.current && recorderRef.current.state === "recording") {
      // Stop recording — dataavailable handler will send audio
      recorderRef.current.stop();
      setIsRecording(false);
      return;
    }

    // Start recording
    navigator.mediaDevices
      .getUserMedia({ audio: true })
      .then((stream) => {
        streamRef.current = stream;
        chunksRef.current = [];

        const mimeType = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
          ? "audio/webm;codecs=opus"
          : "audio/webm";

        const recorder = new MediaRecorder(stream, { mimeType });
        recorderRef.current = recorder;

        recorder.ondataavailable = (e) => {
          if (e.data.size > 0) {
            chunksRef.current.push(e.data);
          }
        };

        recorder.onstop = () => {
          // Stop all tracks to release mic
          stream.getTracks().forEach((t) => t.stop());
          streamRef.current = null;

          const blob = new Blob(chunksRef.current, { type: mimeType });
          chunksRef.current = [];

          // Decode WebM → PCM via AudioContext, then encode as WAV.
          // This avoids needing an ffmpeg binary in the packaged app.
          blob
            .arrayBuffer()
            .then((buf) => {
              const ctx = new AudioContext({ sampleRate: 48000 });
              return ctx.decodeAudioData(buf).then((audioBuffer) => {
                ctx.close();
                const wavBuf = audioBufferToWav(audioBuffer, 16000);
                api.stopRecording({
                  audioBytes: new Uint8Array(wavBuf),
                  audioMimeType: "audio/wav",
                });
              });
            })
            .catch((err) => {
              console.error("[useVoiceRecorder] Failed to convert audio:", err);
              // Fallback: send raw WebM if WAV conversion fails
              blob
                .arrayBuffer()
                .then((buf) => {
                  api.stopRecording({
                    audioBytes: new Uint8Array(buf),
                    audioMimeType: "audio/webm",
                  });
                })
                .catch((e) =>
                  console.error("[useVoiceRecorder] Fallback also failed:", e)
                );
            });
        };

        recorder.start();
        setIsRecording(true);
        api.startRecording(); // Notify main process → "listening" state
      })
      .catch((err) => {
        console.error("[useVoiceRecorder] Failed to get microphone access:", err);
      });
  }, [api]);

  return { isRecording, toggleRecording };
}
