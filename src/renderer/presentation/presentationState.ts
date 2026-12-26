import type { InteractionState, MoodTag } from "../../shared/contracts";
import type { PresentationClipId } from "./clipManifest";

export type PresentationBaseMode =
  | "idle"
  | "attentive"
  | "thinking"
  | "speaking"
  | "cooldown"
  | "error";

const RUNTIME_TO_BASE_MODE: Record<InteractionState, PresentationBaseMode> = {
  idle: "idle",
  listening: "attentive",
  thinking: "thinking",
  speaking: "speaking",
  cooldown: "idle",
  error: "error"
};

const BASE_MODE_TO_DEFAULT_CLIP: Record<PresentationBaseMode, PresentationClipId> = {
  idle: "idle_breathe_soft",
  attentive: "attention_ready",
  thinking: "thinking_soft",
  speaking: "speaking_soft_loop",
  cooldown: "idle_breathe_soft",
  error: "idle_breathe_soft"
};

/** Maps a runtime InteractionState to its canonical PresentationBaseMode. */
export function mapRuntimeToBaseMode(state: InteractionState): PresentationBaseMode {
  return RUNTIME_TO_BASE_MODE[state];
}

/** Maps a PresentationBaseMode to its default PresentationClipId. */
export function mapBaseModeToDefaultClip(baseMode: PresentationBaseMode): PresentationClipId {
  return BASE_MODE_TO_DEFAULT_CLIP[baseMode];
}

export interface PresentationState {
  /** The underlying runtime interaction state */
  runtimeState: InteractionState;
  /** The high-level presentation mode derived from runtimeState */
  baseMode: PresentationBaseMode;
  /** The clip currently playing or queued */
  activeClip: PresentationClipId;
  /** Current mood tag driving visual and audio tone */
  moodTag: MoodTag;
  /** Idle sub-phase for cycling idle inserts */
  idlePhase: "fresh" | "settled" | "long";
  /** Whether the current clip can be interrupted by a new trigger */
  canInterrupt: boolean;
  /** Timestamp (ms) when the current mode was entered */
  enteredAt: number;
}
