/**
 * Legacy Node runtime entrypoint.
 *
 * The active desktop runtime now lives in the bundled Python LangGraph agent
 * launched through src/main/agentProcessController.ts. This file remains only
 * as migration-era reference code and should not be reconnected to main flow.
 */
import { mkdirSync } from "node:fs";
import { join } from "node:path";

import { createAwaSubaruCharacter } from "../character/awaSubaru";
import type { RuntimeCommand } from "../shared/ipc";
import type { RuntimeOutboundEvent } from "../shared/contracts";
import { SqliteMemoryStore } from "./memory/sqliteMemoryStore";
import { InteractionOrchestrator } from "./orchestrator/interactionOrchestrator";
import { OpenAiResponsesPersonaEngine } from "./persona/openAiResponsesPersonaEngine";
import { TemplatePersonaEngine } from "./persona/templatePersonaEngine";
import { FallbackAsrProvider } from "./providers/fallbackAsrProvider";
import { OpenAiAudioTranscriptionProvider } from "./providers/openAiAudioTranscriptionProvider";
import { PowerShellTtsProvider } from "./providers/powershellTtsProvider";

const dataRoot = process.env.AWA_SUBARU_DATA_DIR ?? join(process.cwd(), ".awa-subaru");
mkdirSync(dataRoot, { recursive: true });

const emit = (event: RuntimeOutboundEvent): void => {
  process.send?.(event);
};

const openAiApiKey = process.env.OPENAI_API_KEY ?? "";
const asrProvider = openAiApiKey
  ? new OpenAiAudioTranscriptionProvider({
      apiKey: openAiApiKey,
      model: process.env.OPENAI_ASR_MODEL ?? "gpt-4o-mini-transcribe"
    })
  : new FallbackAsrProvider();
const personaEngine = openAiApiKey
  ? new OpenAiResponsesPersonaEngine({
      apiKey: openAiApiKey,
      model: process.env.OPENAI_PERSONA_MODEL ?? "gpt-4.1-mini"
    })
  : new TemplatePersonaEngine();

const orchestrator = new InteractionOrchestrator({
  sessionId: "default-session",
  character: createAwaSubaruCharacter(),
  asrProvider,
  personaEngine,
  ttsProvider: new PowerShellTtsProvider(),
  memoryStore: new SqliteMemoryStore(join(dataRoot, "memory.sqlite")),
  emit
});

emit({
  type: "runtime:state-updated",
  state: "idle",
  moodTag: "calm",
  hint: "我已经在桌面等你了。"
});

process.on("message", async (message) => {
  const command = message as RuntimeCommand;

  try {
    if (command.type === "ui:start-recording") {
      await orchestrator.beginVoiceCapture();
      return;
    }

    if (command.type === "ui:stop-recording") {
      const payload = {
        ...(command.payload?.transcript ? { transcript: command.payload.transcript } : {}),
        ...(command.payload?.audioBase64
          ? { audioBytes: Uint8Array.from(Buffer.from(command.payload.audioBase64, "base64")) }
          : {})
        ,
        ...(command.payload?.audioMimeType
          ? { audioMimeType: command.payload.audioMimeType }
          : {})
      };
      await orchestrator.finishVoiceCapture({
        ...payload
      });
      return;
    }

    if (command.type === "ui:submit-text") {
      await orchestrator.submitText(command.text);
      return;
    }

    if (command.type === "ui:submit-context") {
      await orchestrator.submitContextEvents(command.events);
    }
  } catch (error) {
    emit({
      type: "runtime:error-state",
      state: "error",
      message: error instanceof Error ? error.message : "Runtime worker failed.",
      recoverable: true
    });
  }
});
