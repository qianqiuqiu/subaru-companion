export type PresentationClipId =
  | "idle_breathe_soft"
  | "idle_blink_glance"
  | "attention_ready"
  | "thinking_soft"
  | "thinking_glance"
  | "thinking_head_tilt"
  | "thinking_ponder"
  | "thinking_shift"
  | "speaking_soft_loop";

export type PresentationClipCategory = "idle" | "attention" | "thinking" | "speaking";

export interface PresentationClipDefinition {
  id: PresentationClipId;
  src: string;
  loop: boolean;
  category: PresentationClipCategory;
  estimatedDurationMs?: number;
}

export const PRESENTATION_CLIPS: Record<PresentationClipId, PresentationClipDefinition> = {
  idle_breathe_soft: {
    id: "idle_breathe_soft",
    src: "assets/clips/idle_breathe_soft.webm",
    loop: true,
    category: "idle",
    estimatedDurationMs: 3000
  },
  idle_blink_glance: {
    id: "idle_blink_glance",
    src: "assets/clips/idle_blink_glance.webm",
    loop: false,
    category: "idle",
    estimatedDurationMs: 1500
  },
  attention_ready: {
    id: "attention_ready",
    src: "assets/clips/attention_ready.webm",
    loop: false,
    category: "attention",
    estimatedDurationMs: 800
  },
  thinking_soft: {
    id: "thinking_soft",
    src: "assets/clips/thinking_soft.webm",
    loop: true,
    category: "thinking",
    estimatedDurationMs: 2500
  },
  thinking_glance: {
    id: "thinking_glance",
    src: "assets/clips/thinking_glance.webm",
    loop: false,
    category: "thinking",
    estimatedDurationMs: 1200
  },
  thinking_head_tilt: {
    id: "thinking_head_tilt",
    src: "assets/clips/thinking_head_tilt.webm",
    loop: false,
    category: "thinking",
    estimatedDurationMs: 1500
  },
  thinking_ponder: {
    id: "thinking_ponder",
    src: "assets/clips/thinking_ponder.webm",
    loop: false,
    category: "thinking",
    estimatedDurationMs: 2000
  },
  thinking_shift: {
    id: "thinking_shift",
    src: "assets/clips/thinking_shift.webm",
    loop: false,
    category: "thinking",
    estimatedDurationMs: 1800
  },
  speaking_soft_loop: {
    id: "speaking_soft_loop",
    src: "assets/clips/speaking_soft_loop.webm",
    loop: true,
    category: "speaking",
    estimatedDurationMs: 2000
  }
};

/** Availability map: true means the clip asset is ready to play */
export type ClipAvailabilityMap = Partial<Record<PresentationClipId, boolean>>;

const FALLBACK_CLIP: PresentationClipId = "idle_breathe_soft";

/**
 * Resolves the best clip to play given a requested clip ID and an availability map.
 * Falls back to idle_breathe_soft when the requested clip is unavailable.
 */
export function resolvePresentationClip(
  requested: PresentationClipId,
  availability: ClipAvailabilityMap
): PresentationClipId {
  if (availability[requested] !== true) {
    return FALLBACK_CLIP;
  }
  return requested;
}
