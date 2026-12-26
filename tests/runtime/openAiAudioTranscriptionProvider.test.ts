import { describe, expect, it, vi } from "vitest";

import { OpenAiAudioTranscriptionProvider } from "../../src/runtime/providers/openAiAudioTranscriptionProvider";

describe("OpenAiAudioTranscriptionProvider", () => {
  it("uploads audio as multipart form data and returns the transcript text", async () => {
    const fetchImpl = vi.fn(async (_url: string, init?: RequestInit) => {
      const body = init?.body as FormData;

      expect(body.get("model")).toBe("gpt-4o-mini-transcribe");
      expect(body.get("language")).toBe("zh");
      expect(body.get("response_format")).toBe("json");
      expect(body.get("file")).toBeInstanceOf(File);

      return new Response(JSON.stringify({ text: "晚上好，今天辛苦了。" }), {
        status: 200,
        headers: {
          "Content-Type": "application/json"
        }
      });
    });

    const provider = new OpenAiAudioTranscriptionProvider({
      apiKey: "test-key",
      model: "gpt-4o-mini-transcribe",
      fetchImpl
    });

    const result = await provider.transcribe(Buffer.from([1, 2, 3]), {
      mimeType: "audio/webm"
    });

    expect(fetchImpl).toHaveBeenCalledOnce();
    expect(result.text).toBe("晚上好，今天辛苦了。");
  });

  it("throws a clear error when the API key is missing", async () => {
    const provider = new OpenAiAudioTranscriptionProvider({
      apiKey: ""
    });

    await expect(provider.transcribe(Buffer.from([1]))).rejects.toThrow(
      "OPENAI_API_KEY"
    );
  });
});
