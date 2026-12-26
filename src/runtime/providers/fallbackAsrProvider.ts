import type { ASRProvider } from "./interfaces";

export class FallbackAsrProvider implements ASRProvider {
  public async transcribe(audio: Buffer): Promise<{ text: string; partials?: string[] }> {
    if (audio.length === 0) {
      return { text: "" };
    }

    throw new Error("当前没有可用的语音识别 provider，请先配置 OPENAI_API_KEY。");
  }
}
