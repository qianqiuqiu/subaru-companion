import type { InteractionState, MoodTag } from "../../shared/contracts";
import { mapRuntimeToBaseMode, mapBaseModeToDefaultClip } from "./presentationState";

interface MoodVisual {
  presenceSpeed: number;
  auraOpacity: number;
  auraHue: number;
}

const MOOD_VISUAL_MAP: Record<MoodTag, MoodVisual> = {
  calm:      { presenceSpeed: 1,    auraOpacity: 0.8,  auraHue: 40 },
  warm:      { presenceSpeed: 0.9,  auraOpacity: 0.85, auraHue: 30 },
  playful:   { presenceSpeed: 1.1,  auraOpacity: 0.9,  auraHue: 45 },
  focused:   { presenceSpeed: 0.8,  auraOpacity: 0.75, auraHue: 50 },
  concerned: { presenceSpeed: 0.85, auraOpacity: 0.7,  auraHue: 35 },
  sleepy:    { presenceSpeed: 0.7,  auraOpacity: 0.6,  auraHue: 38 },
};

/**
 * Updates the presentation-layer DOM attributes on the pet-shell element.
 * Sets data-base-mode on the shell and data-active-clip + data-mood on the
 * clip layer element (if present). Also applies mood-driven CSS custom
 * properties for presence speed, aura opacity, and aura hue.
 */
export function updatePresentationDom(
  shell: HTMLElement,
  state: InteractionState,
  moodTag: MoodTag
): void {
  const baseMode = mapRuntimeToBaseMode(state);
  const clip = mapBaseModeToDefaultClip(baseMode);

  shell.dataset.baseMode = baseMode;
  shell.dataset.mood = moodTag;

  const visual = MOOD_VISUAL_MAP[moodTag];
  shell.style.setProperty("--presence-speed", String(visual.presenceSpeed));
  shell.style.setProperty("--aura-opacity", String(visual.auraOpacity));
  shell.style.setProperty("--aura-hue", String(visual.auraHue));

  const clipLayer = shell.querySelector<HTMLElement>("#pet-clip-layer");
  if (clipLayer) {
    clipLayer.dataset.activeClip = clip;
  }
}
