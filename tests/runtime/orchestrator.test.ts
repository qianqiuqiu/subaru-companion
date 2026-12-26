import { describe, expect, it, vi } from "vitest";

import { createAwaSubaruCharacter } from "../../src/character/awaSubaru";
import { SqliteMemoryStore } from "../../src/runtime/memory/sqliteMemoryStore";
import { InteractionOrchestrator } from "../../src/runtime/orchestrator/interactionOrchestrator";
import type {
  ASRProvider,
  PersonaEngine,
  TTSProvider
} from "../../src/runtime/providers/interfaces";
import type { RuntimeOutboundEvent } from "../../src/shared/contracts";

class FakeAsrProvider implements ASRProvider {
  public async transcribe(): Promise<{ text: string; partials?: string[] }> {
    return { text: "晚安，今天有点累。" };
  }
}

class FakePersonaEngine implements PersonaEngine {
  public readonly calls: Array<{
    utterance: { text: string; source: string };
    contextEvents?: Array<{ type: string }>;
  }> = [];

  public async generate(input: { userText: string }) {
    this.calls.push({
      utterance: {
        text: input.utterance.text,
        source: input.utterance.source
      },
      contextEvents: input.contextEvents?.map((event) => ({ type: event.type }))
    });

    return {
      text: `收到：${input.utterance.text}`,
      affectTag: "warm" as const,
      memoryWrites: {}
    };
  }
}

class FakeTtsProvider implements TTSProvider {
  public async synthesize(input: { text: string }) {
    return {
      audioBuffer: Buffer.from(input.text, "utf8"),
      durationMs: 32
    };
  }
}

describe("InteractionOrchestrator", () => {
  it("emits state and audio events without leaking reply text to the UI", async () => {
    const emitted: RuntimeOutboundEvent[] = [];
    const orchestrator = new InteractionOrchestrator({
      sessionId: "session-a",
      character: createAwaSubaruCharacter(),
      asrProvider: new FakeAsrProvider(),
      personaEngine: new FakePersonaEngine(),
      ttsProvider: new FakeTtsProvider(),
      memoryStore: SqliteMemoryStore.inMemory(),
      emit(event) {
        emitted.push(event);
      },
      timers: {
        cooldownMs: 5,
        interactionTimeoutMs: 500
      }
    });

    await orchestrator.submitText("晚安，今天有点累。");

    const stateSequence = emitted
      .filter((event) => event.type === "runtime:state-updated")
      .map((event) => event.state);
    const audioEvent = emitted.find((event) => event.type === "runtime:audio-ready");

    expect(stateSequence).toEqual(["thinking", "speaking", "cooldown", "idle"]);
    expect(audioEvent?.type).toBe("runtime:audio-ready");
    expect("text" in (audioEvent ?? {})).toBe(false);
  });

  it("returns to idle after a provider timeout", async () => {
    const emitted: RuntimeOutboundEvent[] = [];
    const slowPersona: PersonaEngine = {
      generate: () =>
        new Promise((resolve) => {
          setTimeout(() => {
            resolve({
              text: "抱歉，让你久等了。",
              affectTag: "apologetic",
              memoryWrites: {}
            });
          }, 100);
        })
    };

    const orchestrator = new InteractionOrchestrator({
      sessionId: "session-timeout",
      character: createAwaSubaruCharacter(),
      asrProvider: new FakeAsrProvider(),
      personaEngine: slowPersona,
      ttsProvider: new FakeTtsProvider(),
      memoryStore: SqliteMemoryStore.inMemory(),
      emit(event) {
        emitted.push(event);
      },
      timers: {
        cooldownMs: 5,
        interactionTimeoutMs: 10
      }
    });

    await orchestrator.submitText("你还在吗？");

    expect(emitted.some((event) => event.type === "runtime:error-state")).toBe(true);
    expect(emitted.at(-1)).toMatchObject({
      type: "runtime:state-updated",
      state: "idle"
    });
  });

  it("accepts voice completion with a renderer transcript and skips ASR", async () => {
    const transcribeSpy = vi.spyOn(FakeAsrProvider.prototype, "transcribe");
    const emitted: RuntimeOutboundEvent[] = [];
    const personaEngine = new FakePersonaEngine();
    const orchestrator = new InteractionOrchestrator({
      sessionId: "session-voice",
      character: createAwaSubaruCharacter(),
      asrProvider: new FakeAsrProvider(),
      personaEngine,
      ttsProvider: new FakeTtsProvider(),
      memoryStore: SqliteMemoryStore.inMemory(),
      emit(event) {
        emitted.push(event);
      },
      timers: {
        cooldownMs: 5,
        interactionTimeoutMs: 500
      }
    });

    await orchestrator.beginVoiceCapture();
    await orchestrator.finishVoiceCapture({
      transcript: "今天我想早点睡。"
    });

    expect(transcribeSpy).not.toHaveBeenCalled();
    expect(emitted.some((event) => event.type === "runtime:audio-ready")).toBe(true);
    expect(personaEngine.calls.at(-1)?.contextEvents).toEqual([
      { type: "user_speech_transcript" }
    ]);
  });

  it("passes text and screen context events through to the persona engine", async () => {
    const emitted: RuntimeOutboundEvent[] = [];
    const personaEngine = new FakePersonaEngine();
    const orchestrator = new InteractionOrchestrator({
      sessionId: "session-context",
      character: createAwaSubaruCharacter(),
      asrProvider: new FakeAsrProvider(),
      personaEngine,
      ttsProvider: new FakeTtsProvider(),
      memoryStore: SqliteMemoryStore.inMemory(),
      emit(event) {
        emitted.push(event);
      },
      timers: {
        cooldownMs: 5,
        interactionTimeoutMs: 500
      }
    });

    await orchestrator.submitContextEvents([
      {
        type: "user_text",
        text: "帮我看看现在屏幕上的重点",
        timestamp: Date.now()
      },
      {
        type: "active_app_context",
        appName: "Visual Studio Code",
        windowTitle: "awa-subaru-companion",
        timestamp: Date.now()
      },
      {
        type: "screen_snapshot",
        imageBase64: "ZmFrZS1pbWFnZQ==",
        mimeType: "image/png",
        timestamp: Date.now()
      }
    ]);

    expect(personaEngine.calls.at(-1)?.contextEvents).toEqual([
      { type: "user_text" },
      { type: "active_app_context" },
      { type: "screen_snapshot" }
    ]);
    expect(emitted.some((event) => event.type === "runtime:audio-ready")).toBe(true);
  });
});
