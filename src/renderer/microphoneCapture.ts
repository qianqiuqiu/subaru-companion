import type { VoiceCaptureDevice } from "./holdToTalk.js";

interface MediaStreamLike {
  getTracks(): Array<{
    stop(): void;
  }>;
}

interface MediaRecorderLike extends EventTarget {
  readonly mimeType: string;
  state: "inactive" | "recording" | "paused";
  start(timeslice?: number): void;
  stop(): void;
}

interface MicrophoneCaptureOptions {
  getUserMedia?: (constraints: MediaStreamConstraints) => Promise<MediaStreamLike>;
  createMediaRecorder?: (
    stream: MediaStreamLike,
    options?: {
      mimeType?: string;
    }
  ) => MediaRecorderLike;
  mimeTypeCandidates?: string[];
}

const defaultMimeTypeCandidates = [
  "audio/webm;codecs=opus",
  "audio/webm",
  "audio/ogg;codecs=opus"
];

const selectMimeType = (candidates: string[]): string | undefined => {
  const mediaRecorderConstructor = globalThis.MediaRecorder as
    | (typeof MediaRecorder & {
        isTypeSupported?: (mimeType: string) => boolean;
      })
    | undefined;

  if (!mediaRecorderConstructor?.isTypeSupported) {
    return candidates[0];
  }

  return candidates.find((candidate) => mediaRecorderConstructor.isTypeSupported?.(candidate));
};

export const createMicrophoneCaptureDevice = ({
  getUserMedia = (constraints) => navigator.mediaDevices.getUserMedia(constraints) as Promise<MediaStreamLike>,
  createMediaRecorder = (stream, options) => new MediaRecorder(stream as MediaStream, options),
  mimeTypeCandidates = defaultMimeTypeCandidates
}: MicrophoneCaptureOptions = {}): VoiceCaptureDevice => {
  let stream: MediaStreamLike | undefined;
  let recorder: MediaRecorderLike | undefined;
  let chunks: Uint8Array[] = [];
  let chunkTasks: Array<Promise<void>> = [];
  let stopPromise: Promise<{ audioBytes?: Uint8Array; audioMimeType?: string }> | undefined;

  const cleanup = (): void => {
    stream?.getTracks().forEach((track) => {
      track.stop();
    });
    stream = undefined;
    recorder = undefined;
    chunks = [];
    chunkTasks = [];
    stopPromise = undefined;
  };

  return {
    async start(): Promise<void> {
      stream = await getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true
        }
      });

      const selectedMimeType = selectMimeType(mimeTypeCandidates);
      recorder = createMediaRecorder(
        stream,
        selectedMimeType ? { mimeType: selectedMimeType } : undefined
      );
      chunks = [];
      chunkTasks = [];

      recorder.addEventListener("dataavailable", (event: Event) => {
        const data = (event as Event & {
          data?: Blob | Uint8Array | ArrayBuffer;
        }).data;
        if (!data) {
          return;
        }

        if (data instanceof Uint8Array) {
          chunks.push(data);
          return;
        }

        if (data instanceof ArrayBuffer) {
          chunks.push(new Uint8Array(data));
          return;
        }

        if (data.size > 0) {
          chunkTasks.push(
            new Response(data).arrayBuffer().then((arrayBuffer) => {
              chunks.push(new Uint8Array(arrayBuffer));
            })
          );
        }
      });

      stopPromise = new Promise((resolve) => {
        recorder?.addEventListener("stop", async () => {
          const mimeType = recorder?.mimeType || selectedMimeType || "audio/webm";
          await Promise.all(chunkTasks);
          const totalLength = chunks.reduce((sum, chunk) => sum + chunk.length, 0);
          const audioBytes = new Uint8Array(totalLength);
          let offset = 0;

          chunks.forEach((chunk) => {
            audioBytes.set(chunk, offset);
            offset += chunk.length;
          });

          cleanup();
          resolve({
            audioBytes,
            audioMimeType: mimeType
          });
        });
      });

      recorder.start(120);
    },
    async stop(): Promise<{ audioBytes?: Uint8Array; audioMimeType?: string }> {
      if (!recorder || recorder.state === "inactive") {
        cleanup();
        return {};
      }

      recorder.stop();
      return stopPromise ?? {};
    }
  };
};
