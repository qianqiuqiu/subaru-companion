import { describe, expect, it, vi } from "vitest";

import { createAwaSubaruCharacter } from "../../src/character/awaSubaru";
import { OpenAiResponsesPersonaEngine } from "../../src/runtime/persona/openAiResponsesPersonaEngine";
import { createInitialEmotionState } from "../../src/runtime/state/emotion";

describe("OpenAiResponsesPersonaEngine", () => {
  it("sends text and image context to the Responses API and returns the generated reply", async () => {
    const fetchImpl = vi.fn(async (_url: string, init?: RequestInit) => {
      const body = JSON.parse(String(init?.body)) as {
        model: string;
        input: Array<{ role: string; content: Array<Record<string, string>> }>;
      };

      expect(body.model).toBe("gpt-4.1-mini");
      expect(body.input[0]?.role).toBe("developer");
      expect(body.input[1]?.content).toContainEqual({
        type: "input_image",
        image_url: "data:image/png;base64,ZmFrZS1zbmFwc2hvdA==",
        detail: "low"
      });

      return new Response(JSON.stringify({ output_text: "我也在陪你一起看着这个界面。" }), {
        status: 200,
        headers: {
          "Content-Type": "application/json"
        }
      });
    });

    const engine = new OpenAiResponsesPersonaEngine({
      apiKey: "test-key",
      model: "gpt-4.1-mini",
      fetchImpl
    });

    const reply = await engine.generate({
      utterance: {
        sessionId: "session-a",
        source: "text",
        text: "帮我看下现在屏幕上的重点",
        timestamp: Date.now()
      },
      contextEvents: [
        {
          type: "user_text",
          text: "帮我看下现在屏幕上的重点",
          timestamp: Date.now()
        },
        {
          type: "active_app_context",
          appName: "Code",
          windowTitle: "awa-subaru-companion",
          timestamp: Date.now()
        },
        {
          type: "screen_snapshot",
          imageBase64: "ZmFrZS1zbmFwc2hvdA==",
          mimeType: "image/png",
          timestamp: Date.now()
        }
      ],
      character: createAwaSubaruCharacter(),
      memory: {
        recentTurns: [],
        summary: "用户最近在做桌宠项目。",
        userFacts: {
          preferredName: "小林"
        }
      },
      emotion: createInitialEmotionState()
    });

    expect(fetchImpl).toHaveBeenCalledOnce();
    expect(reply.text).toContain("陪你一起看");
    expect(reply.debugMeta?.engine).toBe("openai-responses");
  });
});
