export interface ShortcutSettings {
  screenCapture: string;
  regionCapture: string;
  showWindow: string;
  voiceInput: string;
}

export type InteractionState =
  | "idle"
  | "listening"
  | "thinking"
  | "speaking"
  | "cooldown"
  | "error";

export type InputSource = "voice" | "text" | "screen";

export type AffectTag =
  | "warm"
  | "caring"
  | "playful"
  | "calm"
  | "focused"
  | "apologetic";

export type MoodTag =
  | "calm"
  | "warm"
  | "playful"
  | "focused"
  | "concerned"
  | "sleepy";

export interface OnboardingState {
  hasSeenOnboarding: boolean;
  completedOnboarding: boolean;
  lastCompletedStep: "api_key" | "tts" | "done" | null;
  firstConversationShown: boolean;
}

export type OpenAiApiKeySource = "stored" | "env" | "none";

export interface OnboardingSnapshot {
  onboarding: OnboardingState;
  inferenceBackend: InferenceBackend;
  apiKeyConfigured: boolean;
  effectiveOpenAiApiKeySource: OpenAiApiKeySource;
}

export type InferenceBackend = "openai" | "self_hosted" | "anthropic";

export interface InferenceSettings {
  inferenceBackend: InferenceBackend;
  // OpenAI
  openaiApiKey?: string | undefined;
  openaiBaseUrl?: string | undefined;
  openaiModel?: string | undefined;
  // Anthropic
  anthropicApiKey?: string | undefined;
  anthropicModel?: string | undefined;
  // AWS Bedrock
  awsAccessKey?: string | undefined;
  awsSecretKey?: string | undefined;
  awsRegion?: string | undefined;
  // Self-hosted
  selfHostedBaseUrl: string;
  selfHostedModel: string;
  selfHostedApiKey?: string | undefined;
}

export interface UserUtterance {
  source: InputSource;
  text: string;
  timestamp: number;
  sessionId: string;
}

export interface UserTextContextEvent {
  type: "user_text";
  text: string;
  timestamp: number;
}

export interface UserSpeechTranscriptContextEvent {
  type: "user_speech_transcript";
  text: string;
  origin: "renderer" | "asr";
  timestamp: number;
}

export interface ScreenSnapshotContextEvent {
  type: "screen_snapshot";
  imageBase64: string;
  mimeType: string;
  timestamp: number;
}

export interface ActiveAppContextEvent {
  type: "active_app_context";
  appName?: string;
  windowTitle?: string;
  timestamp: number;
}

export type ContextEvent =
  | UserTextContextEvent
  | UserSpeechTranscriptContextEvent
  | ScreenSnapshotContextEvent
  | ActiveAppContextEvent;

export interface ScreenContextPayload {
  imageBase64: string;
  mimeType: string;
  appName?: string;
  windowTitle?: string;
  capturedAt?: number;
}

export interface MemoryWritePatch {
  userFacts?: Record<string, string>;
  summaryNote?: string;
}

export interface PersonaReply {
  text: string;
  affectTag: AffectTag;
  memoryWrites: MemoryWritePatch;
  debugMeta?: Record<string, string | number | boolean>;
}

export interface EmotionState {
  closeness: number;
  energy: number;
  focus: number;
  moodTag: MoodTag;
}

export interface MemoryTurn {
  userText: string;
  replyText: string;
  affectTag: AffectTag;
  createdAt: number;
}

export interface MemorySnapshot {
  recentTurns: MemoryTurn[];
  summary: string;
  userFacts: Record<string, string>;
}

export interface ProviderStatus {
  healthy: boolean;
  latencyMs: number;
  lastError?: string;
}

export interface VoiceProfile {
  preferredVoice?: string;
  rate: number;
  volume: number;
}

export interface CharacterConfig {
  id: string;
  displayName: string;
  persona: string;
  styleGuide: string[];
  rules: string[];
  loreSnippets: string[];
  voiceProfile: VoiceProfile;
}

export interface RuntimeStateEvent {
  type: "runtime:state-updated";
  state: InteractionState;
  moodTag: MoodTag;
  hint?: string;
}

export interface RuntimeAudioReadyEvent {
  type: "runtime:audio-ready";
  audioBase64: string;
  durationMs: number;
  moodTag: MoodTag;
}

export interface RuntimeAudioStreamStartedEvent {
  type: "runtime:audio-stream-started";
  streamId: string;
  sampleRate: number;
  channels: number;
  encoding: "pcm_s16le";
  moodTag: MoodTag;
}

export interface RuntimeAudioChunkEvent {
  type: "runtime:audio-chunk";
  streamId: string;
  sequence: number;
  audioBase64: string;
}

export interface RuntimeAudioStreamFinishedEvent {
  type: "runtime:audio-stream-finished";
  streamId: string;
}

export interface RuntimeAudioStreamFailedEvent {
  type: "runtime:audio-stream-failed";
  streamId: string;
  message: string;
  recoverable: boolean;
}

export interface RuntimeAudioStreamCancelledEvent {
  type: "runtime:audio-stream-cancelled";
  streamId: string;
}

export interface RuntimeErrorEvent {
  type: "runtime:error-state";
  state: "error";
  message: string;
  recoverable: boolean;
}

export interface RuntimeSettingsNeededEvent {
  type: "runtime:settings-needed";
  provider: "asr" | "persona" | "tts";
  message: string;
}

export type RuntimeOutboundEvent =
  | RuntimeStateEvent
  | RuntimeAudioReadyEvent
  | RuntimeAudioStreamStartedEvent
  | RuntimeAudioChunkEvent
  | RuntimeAudioStreamFinishedEvent
  | RuntimeAudioStreamFailedEvent
  | RuntimeAudioStreamCancelledEvent
  | RuntimeErrorEvent
  | RuntimeSettingsNeededEvent;

export interface VoiceCapturePayload {
  transcript?: string;
  audioBytes?: Uint8Array;
  audioMimeType?: string;
}

export interface CommittedTurn {
  sessionId: string;
  userText: string;
  replyText: string;
  affectTag: AffectTag;
  memoryWrites: MemoryWritePatch;
}

export interface TtsSettings {
  ttsProvider: "qwen_realtime" | "qwen_local" | "windows_fallback";
  ttsVoiceId?: string;
  ttsCloudApiKey?: string;
  ttsStreamingEnabled: boolean;
  ttsFallbackEnabled: boolean;
  ttsTargetModel: string;
  ttsLocalWsUrl: string;
  ttsLocalProfile: string;
  ttsLocalModelPath?: string;
}

export type AsrProvider = "dashscope" | "openai" | "disabled";

export interface AsrSettings {
  asrProvider: AsrProvider;
  asrModel: string;
  asrCloudApiKey?: string;
}

export interface ListModelsRequest {
  backendType: InferenceBackend;
  apiKey?: string;
  baseUrl?: string;
  awsAccessKey?: string;
  awsSecretKey?: string;
  awsRegion?: string;
}

export interface ListModelsResult {
  ok: boolean;
  models: string[];
  error?: string;
}

export interface TtsHealthCheckResult {
  connected: boolean;
  profiles: string[];
  model?: string;
  device?: string;
}

export interface TtsDependencyCheckResult {
  pythonFound: boolean;
  pythonVersion?: string;
  torchInstalled: boolean;
  torchVersion?: string;
  cudaAvailable: boolean;
  cudaVersion?: string;
  qwenTtsInstalled: boolean;
  modelPathValid: boolean;
  modelPathError?: string;
  errors: string[];
}
