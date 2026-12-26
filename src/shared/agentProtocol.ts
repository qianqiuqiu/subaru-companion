import type { ContextEvent } from "./contracts";

export interface AgentAudioInput {
  audioBase64: string;
  mimeType?: string;
}

export type AgentInputMessage =
  | {
      type: "initialize";
      sessionId: string;
      dataDirectory: string;
      episodeIdleSplitHours?: number;
      debug?: boolean;
    }
  | {
      type: "submit_context";
      sessionId: string;
      turnId: string;
      events: ContextEvent[];
      audioInput?: AgentAudioInput;
    }
  | {
      type: "cancel_turn";
      sessionId: string;
      turnId: string;
    }
  | {
      type: "update_settings";
      settings: Record<string, unknown>;
    }
  | {
      type: "health_check";
      requestId?: string;
    }
  | {
      type: "submit_tool_result";
      sessionId: string;
      turnId: string;
      toolName: "capture_screen";
      payload?: {
        imageBase64: string;
        mimeType: string;
        appName?: string;
        windowTitle?: string;
        capturedAt?: number;
      };
      error?: string;
    }
  | {
      type: "proactive_trigger";
      sessionId: string;
      triggerId: string;
      triggerKind: "idle_companionship" | "greeting" | "memory_recall";
      context?: Record<string, unknown>;
    };

export type AgentOutputMessage =
  | {
      type: "state_updated";
      state: "idle" | "listening" | "thinking" | "speaking" | "cooldown" | "error";
      moodTag: "calm" | "warm" | "playful" | "focused" | "concerned" | "sleepy";
      hint?: string;
    }
  | {
      type: "audio_ready";
      audioBase64: string;
      durationMs: number;
      moodTag: "calm" | "warm" | "playful" | "focused" | "concerned" | "sleepy";
    }
  | {
      type: "audio_stream_started";
      streamId: string;
      sampleRate: number;
      channels: number;
      encoding: "pcm_s16le";
      moodTag: "calm" | "warm" | "playful" | "focused" | "concerned" | "sleepy";
    }
  | {
      type: "audio_chunk";
      streamId: string;
      sequence: number;
      audioBase64: string;
    }
  | {
      type: "audio_stream_finished";
      streamId: string;
    }
  | {
      type: "audio_stream_failed";
      streamId: string;
      message: string;
      recoverable: boolean;
    }
  | {
      type: "audio_stream_cancelled";
      streamId: string;
    }
  | {
      type: "error_state";
      state: "error";
      message: string;
      recoverable: boolean;
    }
  | {
      type: "settings_needed";
      provider: "asr" | "persona" | "tts";
      message: string;
    }
  | {
      type: "health_status";
      healthy: boolean;
      detail?: string;
    }
  | {
      type: "debug_event";
      name: string;
      payload: Record<string, unknown>;
    }
  | {
      type: "tool_request";
      turnId: string;
      toolName: "capture_screen";
      captureMode: "full";
      implicit: boolean;
    };
