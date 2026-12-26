import type {
  AffectTag,
  CharacterConfig,
  ContextEvent,
  EmotionState,
  MemorySnapshot,
  PersonaReply,
  UserUtterance,
  VoiceProfile
} from "../../shared/contracts";

export interface ASRProvider {
  transcribe(
    audio: Buffer,
    options?: {
      mimeType?: string;
    }
  ): Promise<{ text: string; partials?: string[] }>;
}

export interface PersonaEngine {
  generate(input: {
    utterance: UserUtterance;
    contextEvents: ContextEvent[];
    character: CharacterConfig;
    memory: MemorySnapshot;
    emotion: EmotionState;
  }): Promise<PersonaReply>;
}

export interface TTSProvider {
  synthesize(input: {
    text: string;
    affectTag: AffectTag;
    voiceProfile: VoiceProfile;
  }): Promise<{ audioBuffer: Buffer; durationMs: number }>;
}

export interface MemoryStore {
  buildContext(sessionId: string): Promise<MemorySnapshot>;
  commitTurn(turn: {
    sessionId: string;
    userText: string;
    replyText: string;
    affectTag: AffectTag;
    memoryWrites: {
      userFacts?: Record<string, string>;
      summaryNote?: string;
    };
  }): Promise<void>;
}
