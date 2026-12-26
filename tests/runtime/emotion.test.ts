import { describe, expect, it } from "vitest";

import {
  createInitialEmotionState,
  deriveEmotionState
} from "../../src/runtime/state/emotion";

describe("deriveEmotionState", () => {
  it("warms closeness and energy after a positive interaction", () => {
    const initial = createInitialEmotionState();

    const next = deriveEmotionState(initial, {
      userText: "今天辛苦了，陪我聊聊吧。",
      affectTag: "warm"
    });

    expect(next.closeness).toBeGreaterThan(initial.closeness);
    expect(next.energy).toBeGreaterThan(initial.energy - 0.01);
    expect(next.moodTag).toBe("warm");
  });

  it("drops focus and switches mood when the turn indicates frustration", () => {
    const initial = createInitialEmotionState();

    const next = deriveEmotionState(initial, {
      userText: "你怎么突然没反应了？",
      affectTag: "apologetic",
      providerFailed: true
    });

    expect(next.focus).toBeLessThan(initial.focus);
    expect(next.moodTag).toBe("concerned");
  });
});
