import type { AffectTag, EmotionState, MoodTag } from "../../shared/contracts";

export interface EmotionUpdateInput {
  userText: string;
  affectTag: AffectTag;
  providerFailed?: boolean;
}

const clamp = (value: number, minimum = 0, maximum = 1): number =>
  Math.min(maximum, Math.max(minimum, value));

export const createInitialEmotionState = (): EmotionState => ({
  closeness: 0.52,
  energy: 0.6,
  focus: 0.62,
  moodTag: "calm"
});

const detectMood = (input: EmotionUpdateInput): MoodTag => {
  if (input.providerFailed) {
    return "concerned";
  }

  if (input.affectTag === "warm") {
    return "warm";
  }

  if (input.affectTag === "caring") {
    return "focused";
  }

  if (input.userText.includes("晚安") || input.userText.includes("早点睡")) {
    return "sleepy";
  }

  if (input.affectTag === "playful") {
    return "playful";
  }

  return "calm";
};

export const deriveEmotionState = (
  current: EmotionState,
  input: EmotionUpdateInput
): EmotionState => {
  const closenessDelta =
    input.affectTag === "warm" || input.affectTag === "caring" ? 0.05 : 0.01;
  const energyDelta =
    input.affectTag === "playful" ? 0.08 : input.affectTag === "apologetic" ? -0.03 : 0.02;
  const focusDelta = input.providerFailed ? -0.12 : input.affectTag === "focused" ? 0.06 : 0.01;

  return {
    closeness: clamp(current.closeness + closenessDelta),
    energy: clamp(current.energy + energyDelta),
    focus: clamp(current.focus + focusDelta),
    moodTag: detectMood(input)
  };
};
