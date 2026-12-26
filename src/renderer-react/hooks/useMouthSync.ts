import { useEffect, useRef, useState } from "react";

/**
 * Reads RMS amplitude from an AnalyserNode and returns a smoothed
 * mouth-openness value in the 0–1 range, suitable for driving
 * the mouth layer's scaleY transform during speech.
 *
 * The RAF loop starts when isSpeaking becomes true, and keeps running
 * as long as isSpeaking is true OR audio buffers are still playing
 * (isStreamActiveRef). This ensures mouth animation continues even
 * after the backend transitions away from "speaking" while audio
 * is still being played back.
 */
export function useMouthSync(
  analyserRef: React.RefObject<AnalyserNode | undefined>,
  isSpeaking: boolean,
  isStreamActiveRef: React.RefObject<boolean>,
): number {
  const [openness, setOpenness] = useState(0);
  const smoothedRef = useRef(0);
  const rafRef = useRef(0);
  const dataRef = useRef<Uint8Array<ArrayBuffer> | null>(null);
  const lastActiveRef = useRef(0);
  const isSpeakingRef = useRef(false);
  /** Whether a RAF loop is currently running. */
  const loopRunningRef = useRef(false);
  isSpeakingRef.current = isSpeaking;

  useEffect(() => {
    // Start the loop when isSpeaking becomes true.
    // If a loop is already running (from a previous cycle that's still
    // tailing out for stream playback), don't start a second one.
    if (!isSpeaking || loopRunningRef.current) return;

    const stop = () => {
      loopRunningRef.current = false;
      smoothedRef.current = 0;
      setOpenness(0);
      lastActiveRef.current = 0;
    };

    const tick = () => {
      const analyser = analyserRef.current;
      const speaking = isSpeakingRef.current;
      const streamActive = isStreamActiveRef.current;
      const shouldContinue = speaking || streamActive;

      if (!analyser) {
        if (shouldContinue) {
          rafRef.current = requestAnimationFrame(tick);
        } else {
          stop();
        }
        return;
      }

      const bufLen = analyser.frequencyBinCount;
      if (!dataRef.current || dataRef.current.length !== bufLen) {
        dataRef.current = new Uint8Array(new ArrayBuffer(bufLen));
      }

      analyser.getByteTimeDomainData(dataRef.current);

      const data = dataRef.current;
      let sumSq = 0;
      for (let i = 0; i < bufLen; i++) {
        const sample = (data[i]! - 128) / 128;
        sumSq += sample * sample;
      }
      const rms = Math.sqrt(sumSq / bufLen);

      const SILENCE_THRESHOLD = 0.015;
      let raw = rms < SILENCE_THRESHOLD
        ? 0
        : Math.min(1, Math.pow((rms - SILENCE_THRESHOLD) / 0.35, 0.6));

      const now = performance.now();
      if (raw > 0) {
        lastActiveRef.current = now;
      }

      const HOLD_MS = 600;
      if (raw === 0 && lastActiveRef.current > 0) {
        const elapsed = now - lastActiveRef.current;
        if (elapsed < HOLD_MS) {
          raw = 0.18 * (1 - elapsed / HOLD_MS);
        }
      }

      const prev = smoothedRef.current;
      const alpha = raw > prev ? 0.45 : 0.18;
      const smoothed = prev + alpha * (raw - prev);
      smoothedRef.current = smoothed;
      setOpenness(smoothed);

      if (shouldContinue || smoothed > 0.01) {
        rafRef.current = requestAnimationFrame(tick);
      } else {
        stop();
      }
    };

    loopRunningRef.current = true;
    rafRef.current = requestAnimationFrame(tick);

    // Cleanup on unmount only — do NOT cancel RAF when isSpeaking flips
    // to false, because the loop should keep running if stream is active.
    // The tick function itself handles termination.
  }, [isSpeaking, analyserRef, isStreamActiveRef]);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      cancelAnimationFrame(rafRef.current);
      loopRunningRef.current = false;
    };
  }, []);

  return openness;
}
