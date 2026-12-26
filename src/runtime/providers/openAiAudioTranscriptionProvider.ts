import type { ASRProvider } from "./interfaces";

interface OpenAiAudioTranscriptionProviderOptions {
  apiKey: string;
  baseUrl?: string;
  model?: string;
  fetchImpl?: typeof fetch;
}

const inferAudioExtension = (mimeType?: string): string => {
  if (!mimeType) {
    return "webm";
  }

  if (mimeType.includes("ogg")) {
    return "ogg";
  }

  if (mimeType.includes("wav")) {
    return "wav";
  }

  if (mimeType.includes("mp3") || mimeType.includes("mpeg")) {
    return "mp3";
  }

  return "webm";
};

export class OpenAiAudioTranscriptionProvider implements ASRProvider {
  private readonly apiKey: string;

  private readonly baseUrl: string;

  private readonly model: string;

  private readonly fetchImpl: typeof fetch;

  public constructor(options: OpenAiAudioTranscriptionProviderOptions) {
    this.apiKey = options.apiKey;
    this.baseUrl = options.baseUrl ?? "https://api.openai.com/v1";
    this.model = options.model ?? "gpt-4o-mini-transcribe";
    this.fetchImpl = options.fetchImpl ?? fetch;
  }

  public async transcribe(
    audio: Buffer,
    options?: {
      mimeType?: string;
    }
  ): Promise<{ text: string; partials?: string[] }> {
    if (!this.apiKey) {
      throw new Error("语音输入需要配置 OPENAI_API_KEY。");
    }

    if (audio.length === 0) {
      return { text: "" };
    }

    const mimeType = options?.mimeType ?? "audio/webm";
    const formData = new FormData();
    formData.set("model", this.model);
    formData.set("language", "zh");
    formData.set("response_format", "json");
    formData.set(
      "file",
      new File([audio], `awa-subaru-input.${inferAudioExtension(mimeType)}`, {
        type: mimeType
      })
    );

    const response = await this.fetchImpl(`${this.baseUrl}/audio/transcriptions`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${this.apiKey}`
      },
      body: formData
    });

    if (!response.ok) {
      const errorMessage = await response.text();
      throw new Error(`语音转写失败：${errorMessage || response.statusText}`);
    }

    const data = await response.json() as {
      text?: string;
    };

    return {
      text: data.text?.trim() ?? ""
    };
  }
}
