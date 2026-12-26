import { describe, expect, it } from "vitest";

import { createAwaSubaruCharacter } from "../../src/character/awaSubaru";
import { TemplatePersonaEngine } from "../../src/runtime/persona/templatePersonaEngine";
import { createInitialEmotionState } from "../../src/runtime/state/emotion";

describe("TemplatePersonaEngine", () => {
  it("captures stable user facts from the utterance", async () => {
    const engine = new TemplatePersonaEngine();

    const reply = await engine.generate({
      utterance: {
        sessionId: "session-a",
        source: "text",
        text: "以后叫我小林就好。",
        timestamp: Date.now()
      },
      contextEvents: [],
      character: createAwaSubaruCharacter(),
      memory: {
        recentTurns: [],
        summary: "",
        userFacts: {}
      },
      emotion: createInitialEmotionState()
    });

    expect(reply.memoryWrites.userFacts?.preferredName).toBe("小林");
    expect(reply.text).toContain("小林");
    expect(reply.text).not.toContain("styleGuide");
  });

  it("uses remembered user facts to make the reply feel continuous", async () => {
    const engine = new TemplatePersonaEngine();

    const reply = await engine.generate({
      utterance: {
        sessionId: "session-a",
        source: "text",
        text: "今天工作好累。",
        timestamp: Date.now()
      },
      contextEvents: [],
      character: createAwaSubaruCharacter(),
      memory: {
        recentTurns: [],
        summary: "用户最近总是熬夜。",
        userFacts: {
          preferredName: "小林"
        }
      },
      emotion: createInitialEmotionState()
    });

    expect(reply.text).toContain("小林");
    expect(reply.text).toContain("休息");
    expect(reply.affectTag).toBe("caring");
  });
});
