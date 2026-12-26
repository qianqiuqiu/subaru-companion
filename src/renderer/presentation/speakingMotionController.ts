export interface SpeakingMotionControllerOptions {
  analyserAvailable?: boolean;
}

export interface SpeakingMotionController {
  mapEnvelopeToMotion(envelope: number): number;
  getFallbackMotion(): number;
  start(): void;
  stop(): void;
  dispose(): void;
}

export const createSpeakingMotionController = (
  options?: SpeakingMotionControllerOptions
): SpeakingMotionController => {
  // analyserAvailable is reserved for future Web Audio analyser integration
  const _analyserAvailable = options?.analyserAvailable ?? true;
  let _disposed = false;

  return {
    mapEnvelopeToMotion(envelope: number): number {
      // Clamp to [0, 1], apply slight easing curve.
      // Add a small base motion (0.15) so speaking always has some visual life.
      // Max is 1.0 (0.15 + 0.85). Curve is monotonically increasing with volume.
      const clamped = Math.max(0, Math.min(1, envelope));
      return 0.15 + clamped * 0.85;
    },
    getFallbackMotion(): number {
      // Fixed moderate motion when no analyser is available
      return 0.4;
    },
    start(): void {
      // No-op after dispose; placeholder for RAF-based audio polling (future integration)
      if (_disposed) return;
    },
    stop(): void {
      // No-op after dispose; stop polling (future: cancel animation frame)
      if (_disposed) return;
    },
    dispose(): void {
      _disposed = true;
    }
  };
};
