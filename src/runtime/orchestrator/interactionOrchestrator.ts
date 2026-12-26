/**
 * Legacy Node orchestration path kept only as reference during migration.
 *
 * New interaction orchestration runs inside the Python LangGraph runtime.
 */
import type {
  CharacterConfig,
  ContextEvent,
  EmotionState,
  InteractionState,
  RuntimeOutboundEvent,
  UserUtterance,
  VoiceCapturePayload
} from "../../shared/contracts";
import { createInitialEmotionState, deriveEmotionState } from "../state/emotion";
import type {
  ASRProvider,
  MemoryStore,
  PersonaEngine,
  TTSProvider
} from "../providers/interfaces";

interface OrchestratorOptions {
  sessionId: string;
  character: CharacterConfig;
  asrProvider: ASRProvider;
  personaEngine: PersonaEngine;
  ttsProvider: TTSProvider;
  memoryStore: MemoryStore;
  emit: (event: RuntimeOutboundEvent) => void;
  timers?: {
    cooldownMs?: number;
    errorRecoveryMs?: number;
    interactionTimeoutMs?: number;
  };
}

export class InteractionOrchestrator {
  private readonly sessionId: string;

  private readonly character: CharacterConfig;

  private readonly asrProvider: ASRProvider;

  private readonly personaEngine: PersonaEngine;

  private readonly ttsProvider: TTSProvider;

  private readonly memoryStore: MemoryStore;

  private readonly emit: (event: RuntimeOutboundEvent) => void;

  private readonly cooldownMs: number;

  private readonly errorRecoveryMs: number;

  private readonly interactionTimeoutMs: number;

  private emotionState: EmotionState;

  public constructor(options: OrchestratorOptions) {
    this.sessionId = options.sessionId;
    this.character = options.character;
    this.asrProvider = options.asrProvider;
    this.personaEngine = options.personaEngine;
    this.ttsProvider = options.ttsProvider;
    this.memoryStore = options.memoryStore;
    this.emit = options.emit;
    this.cooldownMs = options.timers?.cooldownMs ?? 160;
    this.errorRecoveryMs = options.timers?.errorRecoveryMs ?? 40;
    this.interactionTimeoutMs = options.timers?.interactionTimeoutMs ?? 8_000;
    this.emotionState = createInitialEmotionState();
  }

  public async beginVoiceCapture(): Promise<void> {
    this.emitState("listening", "正在听你说。");
  }

  public async finishVoiceCapture(payload: VoiceCapturePayload): Promise<void> {
    const transcript = payload.transcript?.trim();
    if (transcript) {
      await this.submitContextEvents([
        {
          type: "user_speech_transcript",
          text: transcript,
          origin: "renderer",
          timestamp: Date.now()
        }
      ]);
      return;
    }

    const audio = payload.audioBytes ? Buffer.from(payload.audioBytes) : Buffer.alloc(0);
    const asrResult = await this.runWithTimeout(
      () => this.asrProvider.transcribe(audio, payload.audioMimeType ? {
        mimeType: payload.audioMimeType
      } : undefined),
      "asr"
    ).catch(async (error) => {
      await this.recoverFromError(
        error instanceof Error ? error.message : "我刚刚没听清，再试一次吧。"
      );
      return undefined;
    });

    const text = asrResult?.text.trim();
    if (!text) {
      await this.recoverFromError("我刚刚没听清，再试一次吧。");
      return;
    }

    await this.submitContextEvents([
      {
        type: "user_speech_transcript",
        text,
        origin: "asr",
        timestamp: Date.now()
      }
    ]);
  }

  public async submitText(text: string): Promise<void> {
    const trimmed = text.trim();
    if (!trimmed) {
      return;
    }

    await this.submitContextEvents([
      {
        type: "user_text",
        text: trimmed,
        timestamp: Date.now()
      }
    ]);
  }

  public async submitContextEvents(events: ContextEvent[]): Promise<void> {
    if (events.length === 0) {
      return;
    }

    const utterance = this.createUtteranceFromContext(events);
    if (!utterance) {
      return;
    }

    await this.handleUtterance(utterance, events);
  }

  private async handleUtterance(
    utterance: UserUtterance,
    contextEvents: ContextEvent[]
  ): Promise<void> {
    try {
      this.emitState("thinking", "在想怎么回应你。");

      const memory = await this.runWithTimeout(
        () => this.memoryStore.buildContext(this.sessionId),
        "memory"
      );
      const reply = await this.runWithTimeout(
        () =>
          this.personaEngine.generate({
            utterance,
            contextEvents,
            character: this.character,
            memory,
            emotion: this.emotionState
          }),
        "persona"
      );
      const nextEmotion = deriveEmotionState(this.emotionState, {
        userText: utterance.text,
        affectTag: reply.affectTag
      });

      const ttsResult = await this.runWithTimeout(
        () =>
          this.ttsProvider.synthesize({
            text: reply.text,
            affectTag: reply.affectTag,
            voiceProfile: this.character.voiceProfile
          }),
        "tts"
      );

      await this.memoryStore.commitTurn({
        sessionId: this.sessionId,
        userText: utterance.text,
        replyText: reply.text,
        affectTag: reply.affectTag,
        memoryWrites: reply.memoryWrites
      });

      this.emotionState = nextEmotion;
      this.emitState("speaking", "正在陪你说话。");
      this.emit({
        type: "runtime:audio-ready",
        audioBase64: ttsResult.audioBuffer.toString("base64"),
        durationMs: ttsResult.durationMs,
        moodTag: this.emotionState.moodTag
      });

      await this.delay(ttsResult.durationMs);
      this.emitState("cooldown", "让我缓一下。");
      await this.delay(this.cooldownMs);
      this.emitState("idle", "我在这里。");
    } catch (error) {
      await this.recoverFromError(
        error instanceof Error ? error.message : "刚刚有点走神了。"
      );
    }
  }

  private async recoverFromError(message: string): Promise<void> {
    this.emotionState = deriveEmotionState(this.emotionState, {
      userText: message,
      affectTag: "apologetic",
      providerFailed: true
    });
    this.emit({
      type: "runtime:error-state",
      state: "error",
      message,
      recoverable: true
    });
    this.emitState("error", message);
    await this.delay(this.errorRecoveryMs);
    this.emitState("idle", "已经恢复啦。");
  }

  private emitState(
    state: InteractionState,
    hint?: string
  ): void {
    this.emit({
      type: "runtime:state-updated",
      state,
      moodTag: this.emotionState.moodTag,
      ...(hint ? { hint } : {})
    });
  }

  private async runWithTimeout<T>(
    taskFactory: () => Promise<T>,
    providerName: "asr" | "memory" | "persona" | "tts"
  ): Promise<T> {
    let timeoutHandle: NodeJS.Timeout | undefined;

    const timeoutPromise = new Promise<T>((_, reject) => {
      timeoutHandle = setTimeout(() => {
        reject(new Error(`${providerName} provider timed out`));
      }, this.interactionTimeoutMs);
    });

    try {
      return await Promise.race([taskFactory(), timeoutPromise]);
    } finally {
      if (timeoutHandle) {
        clearTimeout(timeoutHandle);
      }
    }
  }

  private async delay(durationMs: number): Promise<void> {
    if (durationMs <= 0) {
      return;
    }

    await new Promise<void>((resolve) => {
      setTimeout(resolve, durationMs);
    });
  }

  private createUtteranceFromContext(events: ContextEvent[]): UserUtterance | undefined {
    for (let index = events.length - 1; index >= 0; index -= 1) {
      const event = events[index];
      if (!event) {
        continue;
      }

      if (event.type === "user_text") {
        return {
          sessionId: this.sessionId,
          source: "text",
          text: event.text.trim(),
          timestamp: event.timestamp
        };
      }

      if (event.type === "user_speech_transcript") {
        return {
          sessionId: this.sessionId,
          source: "voice",
          text: event.text.trim(),
          timestamp: event.timestamp
        };
      }
    }

    const activeAppContext = events.find((event) => event.type === "active_app_context");
    const hasScreenSnapshot = events.some((event) => event.type === "screen_snapshot");
    if (!hasScreenSnapshot && !activeAppContext) {
      return undefined;
    }

    const focusLabel =
      activeAppContext?.windowTitle ?? activeAppContext?.appName ?? "当前屏幕";

    return {
      sessionId: this.sessionId,
      source: "screen",
      text: `陪我看看 ${focusLabel} 里的内容。`,
      timestamp: activeAppContext?.timestamp ?? Date.now()
    };
  }
}
