import { EventEmitter } from "node:events";
import { join, resolve } from "node:path";
import { tmpdir } from "node:os";

import { describe, expect, it, vi } from "vitest";

vi.mock("node:child_process", async (importOriginal) => {
  const actual = await importOriginal<typeof import("node:child_process")>();
  return {
    ...actual,
    execFileSync: vi.fn(() => { throw new Error("not found"); })
  };
});

const testRoot = resolve(tmpdir(), "awa-test");

import type { RuntimeEventPayload } from "../../src/shared/ipc";
import {
  AgentProcessController,
  resolveAgentLaunchSpec
} from "../../src/main/agentProcessController";

class FakeWritable extends EventEmitter {
  public chunks: string[] = [];

  public write(chunk: string): boolean {
    this.chunks.push(chunk);
    this.emit("write", chunk);
    return true;
  }

  public end(): void {
    this.emit("end");
  }
}

class FakeReadable extends EventEmitter {
  public push(chunk: string): void {
    this.emit("data", Buffer.from(chunk, "utf8"));
  }
}

class FakeChildProcess extends EventEmitter {
  public readonly stdout = new FakeReadable();

  public readonly stderr = new FakeReadable();

  public readonly stdin = new FakeWritable();

  public constructor(public readonly pid: number, private readonly killFn = vi.fn()) {
    super();
  }

  public kill(): boolean {
    this.killFn();
    return true;
  }
}

describe("AgentProcessController", () => {
  it("uses uv-based python launch in development when no bundled agent is available", () => {
    const launchSpec = resolveAgentLaunchSpec({
      repoRoot: join(testRoot, "repo/ai486"),
      dataDirectory: join(testRoot, "repo/ai486/.awa-subaru"),
      appPath: join(testRoot, "repo/ai486/dist/app/main/main.js"),
      isPackaged: false,
      pathExists: () => false
    });

    expect(launchSpec.command).toBe("uv");
    expect(launchSpec.args).toEqual([
      "run",
      "--python",
      "3.12",
      "python",
      "-m",
      "agent_runtime.main"
    ]);
  });

  it("prefers the bundled agent executable in packaged mode", () => {
    // app.getAppPath() returns the asar path in packaged Electron apps
    const packagedRoot = join(testRoot, "AwaSubaru/resources/app.asar");
    const exeName = process.platform === "win32" ? "agent_runtime.exe" : "agent_runtime";
    const bundledExecutable = join(
      testRoot, "AwaSubaru/resources",
      "agent",
      "agent_runtime",
      exeName
    );
    const launchSpec = resolveAgentLaunchSpec({
      repoRoot: join(testRoot, "repo/ai486"),
      dataDirectory: join(testRoot, "repo/ai486/.awa-subaru"),
      appPath: packagedRoot,
      isPackaged: true,
      pathExists: (candidatePath) => candidatePath === bundledExecutable
    });

    expect(launchSpec.command).toBe(bundledExecutable);
    expect(launchSpec.args).toEqual([]);
  });

  it("fails fast in packaged mode when the bundled agent is missing", () => {
    expect(() =>
      resolveAgentLaunchSpec({
        repoRoot: join(testRoot, "repo/ai486"),
        dataDirectory: join(testRoot, "repo/ai486/.awa-subaru"),
        appPath: join(testRoot, "AwaSubaru/resources/app.asar"),
        isPackaged: true,
        pathExists: () => false
      })
    ).toThrow(/bundled python agent/i);
  });

  it("passes an explicit OpenAI key into the launch environment", () => {
    const launchSpec = resolveAgentLaunchSpec({
      repoRoot: join(testRoot, "repo/ai486"),
      dataDirectory: join(testRoot, "repo/ai486/.awa-subaru"),
      appPath: join(testRoot, "repo/ai486/dist/app/main/main.js"),
      isPackaged: false,
      pathExists: () => false,
      openAiApiKey: "sk-from-settings"
    });

    expect(launchSpec.env.OPENAI_API_KEY).toBe("sk-from-settings");
  });

  it("restarts with the updated key state when onboarding changes the stored key", () => {
    const previousEnvKey = process.env.OPENAI_API_KEY;
    delete process.env.OPENAI_API_KEY;

    try {
      const stdout1 = new FakeReadable();
      const stderr1 = new FakeReadable();
      const stdin1 = new FakeWritable();
      const kill1 = vi.fn();
      const stdout2 = new FakeReadable();
      const stderr2 = new FakeReadable();
      const stdin2 = new FakeWritable();
      const kill2 = vi.fn();
      const stdout3 = new FakeReadable();
      const stderr3 = new FakeReadable();
      const stdin3 = new FakeWritable();
      const kill3 = vi.fn();
      const launchSpecs: Array<{ env: NodeJS.ProcessEnv }> = [];

      const spawnProcess = vi
        .fn()
        .mockImplementationOnce((launchSpec) => {
          launchSpecs.push(launchSpec);
          return {
            stdout: stdout1,
            stderr: stderr1,
            stdin: stdin1,
            pid: 123,
            kill: kill1,
            on: vi.fn()
          };
        })
        .mockImplementationOnce((launchSpec) => {
          launchSpecs.push(launchSpec);
          return {
            stdout: stdout2,
            stderr: stderr2,
            stdin: stdin2,
            pid: 456,
            kill: kill2,
            on: vi.fn()
          };
        })
        .mockImplementationOnce((launchSpec) => {
          launchSpecs.push(launchSpec);
          return {
            stdout: stdout3,
            stderr: stderr3,
            stdin: stdin3,
            pid: 789,
            kill: kill3,
            on: vi.fn()
          };
        });

      const controller = new AgentProcessController({
        dataDirectory: join(testRoot, "awa-subaru"),
        openAiApiKey: "sk-old",
        onRuntimeEvent: vi.fn(),
        spawnProcess
      });

      controller.start();
      controller.updateOpenAiApiKey("sk-new");
      controller.updateOpenAiApiKey("");

      expect(spawnProcess).toHaveBeenCalledTimes(3);
      expect(launchSpecs[0].env.OPENAI_API_KEY).toBe("sk-old");
      expect(launchSpecs[1].env.OPENAI_API_KEY).toBe("sk-new");
      expect(launchSpecs[2].env.OPENAI_API_KEY).toBeUndefined();
      expect(kill1).toHaveBeenCalledTimes(1);
      expect(kill2).toHaveBeenCalledTimes(1);
      expect(kill3).not.toHaveBeenCalled();
    } finally {
      if (previousEnvKey === undefined) {
        delete process.env.OPENAI_API_KEY;
      } else {
        process.env.OPENAI_API_KEY = previousEnvKey;
      }
    }
  });

  it("ignores stdout from an old child after restart", () => {
    const firstChild = new FakeChildProcess(123);
    const secondChild = new FakeChildProcess(456);
    const onRuntimeEvent = vi.fn();
    const spawnProcess = vi
      .fn()
      .mockReturnValueOnce(firstChild)
      .mockReturnValueOnce(secondChild);

    const controller = new AgentProcessController({
      dataDirectory: join(testRoot, "awa-subaru"),
      openAiApiKey: "sk-old",
      onRuntimeEvent,
      spawnProcess
    });

    controller.start();
    controller.updateOpenAiApiKey("sk-new");

    firstChild.stdout.push('{"type":"state_updated","state":"idle","moodTag":"calm"}\n');
    secondChild.stdout.push('{"type":"state_updated","state":"idle","moodTag":"warm"}\n');

    expect(onRuntimeEvent).toHaveBeenCalledTimes(1);
    expect(onRuntimeEvent).toHaveBeenCalledWith({
      type: "runtime:state-updated",
      state: "idle",
      moodTag: "warm"
    } satisfies RuntimeEventPayload);
  });

  it("restarts again when a replacement child exits before the intentionally killed old child", async () => {
    vi.useFakeTimers();

    try {
      const firstChild = new FakeChildProcess(123);
      const secondChild = new FakeChildProcess(456);
      const thirdChild = new FakeChildProcess(789);
      const spawnProcess = vi
        .fn()
        .mockReturnValueOnce(firstChild)
        .mockReturnValueOnce(secondChild)
        .mockReturnValueOnce(thirdChild);

      const controller = new AgentProcessController({
        dataDirectory: join(testRoot, "awa-subaru"),
        openAiApiKey: "sk-old",
        onRuntimeEvent: vi.fn(),
        spawnProcess
      });

      controller.start();
      controller.updateOpenAiApiKey("sk-new");

      expect(spawnProcess).toHaveBeenCalledTimes(2);

      secondChild.emit("exit");
      await vi.advanceTimersByTimeAsync(300);

      expect(spawnProcess).toHaveBeenCalledTimes(3);

      firstChild.emit("exit");
      await vi.advanceTimersByTimeAsync(300);

      expect(spawnProcess).toHaveBeenCalledTimes(3);
    } finally {
      vi.useRealTimers();
    }
  });

  it("clears active turn and stream state before restarting for a key update", () => {
    const firstChild = new FakeChildProcess(123);
    const secondChild = new FakeChildProcess(456);
    const onRuntimeEvent = vi.fn();
    const spawnProcess = vi
      .fn()
      .mockReturnValueOnce(firstChild)
      .mockReturnValueOnce(secondChild);

    const controller = new AgentProcessController({
      dataDirectory: join(testRoot, "awa-subaru"),
      openAiApiKey: "sk-old",
      onRuntimeEvent,
      spawnProcess
    });

    controller.start();
    controller.send({
      type: "submit_context",
      sessionId: "default-session",
      turnId: "turn-1",
      events: [
        {
          type: "user_text",
          text: "第一句",
          timestamp: 1
        }
      ]
    });
    firstChild.stdout.push('{"type":"audio_stream_started","streamId":"stream-1","sampleRate":24000,"channels":1,"encoding":"pcm_s16le","moodTag":"warm"}\n');

    controller.updateOpenAiApiKey("sk-new");
    controller.send({
      type: "submit_context",
      sessionId: "default-session",
      turnId: "turn-2",
      events: [
        {
          type: "user_text",
          text: "第二句",
          timestamp: 2
        }
      ]
    });

    expect(spawnProcess).toHaveBeenCalledTimes(2);
    expect(onRuntimeEvent).not.toHaveBeenCalledWith({
      type: "runtime:audio-stream-cancelled",
      streamId: "stream-1"
    });
    expect(secondChild.stdin.chunks.join("")).toContain('"type":"submit_context"');
    expect(secondChild.stdin.chunks.join("")).toContain('"turnId":"turn-2"');
  });

  it("parses newline-delimited JSON events from the Python agent stdout", async () => {
    const stdout = new FakeReadable();
    const stderr = new FakeReadable();
    const stdin = new FakeWritable();
    const onRuntimeEvent = vi.fn();

    const controller = new AgentProcessController({
      dataDirectory: join(testRoot, "awa-subaru"),
      onRuntimeEvent,
      spawnProcess: vi.fn(() => ({
        stdout,
        stderr,
        stdin,
        pid: 123,
        kill: vi.fn(),
        on: vi.fn()
      }))
    });

    controller.start();
    stdout.push('{"type":"state_updated","state":"idle","moodTag":"calm"}\n');

    expect(onRuntimeEvent).toHaveBeenCalledWith({
      type: "runtime:state-updated",
      state: "idle",
      moodTag: "calm"
    } satisfies RuntimeEventPayload);
  });

  it("skips malformed stdout lines without crashing", () => {
    const stdout = new FakeReadable();
    const stderr = new FakeReadable();
    const stdin = new FakeWritable();
    const onRuntimeEvent = vi.fn();

    const controller = new AgentProcessController({
      dataDirectory: join(testRoot, "awa-subaru"),
      onRuntimeEvent,
      spawnProcess: vi.fn(() => ({
        stdout,
        stderr,
        stdin,
        pid: 123,
        kill: vi.fn(),
        on: vi.fn()
      }))
    });

    controller.start();

    expect(() => {
      stdout.push("this is not json\n");
      stdout.push('{"type":"state_updated","state":"idle","moodTag":"calm"}\n');
    }).not.toThrow();
    expect(onRuntimeEvent).toHaveBeenCalledWith({
      type: "runtime:state-updated",
      state: "idle",
      moodTag: "calm"
    } satisfies RuntimeEventPayload);
  });

  it("maps streaming audio events from the Python agent stdout", () => {
    const stdout = new FakeReadable();
    const stderr = new FakeReadable();
    const stdin = new FakeWritable();
    const onRuntimeEvent = vi.fn();

    const controller = new AgentProcessController({
      dataDirectory: join(testRoot, "awa-subaru"),
      onRuntimeEvent,
      spawnProcess: vi.fn(() => ({
        stdout,
        stderr,
        stdin,
        pid: 123,
        kill: vi.fn(),
        on: vi.fn()
      }))
    });

    controller.start();
    stdout.push('{"type":"audio_stream_started","streamId":"stream-1","sampleRate":24000,"channels":1,"encoding":"pcm_s16le","moodTag":"warm"}\n');
    stdout.push('{"type":"audio_chunk","streamId":"stream-1","sequence":0,"audioBase64":"AAE="}\n');
    stdout.push('{"type":"audio_stream_finished","streamId":"stream-1"}\n');

    expect(onRuntimeEvent).toHaveBeenNthCalledWith(1, {
      type: "runtime:audio-stream-started",
      streamId: "stream-1",
      sampleRate: 24000,
      channels: 1,
      encoding: "pcm_s16le",
      moodTag: "warm"
    } satisfies RuntimeEventPayload);
    expect(onRuntimeEvent).toHaveBeenNthCalledWith(2, {
      type: "runtime:audio-chunk",
      streamId: "stream-1",
      sequence: 0,
      audioBase64: "AAE="
    } satisfies RuntimeEventPayload);
    expect(onRuntimeEvent).toHaveBeenNthCalledWith(3, {
      type: "runtime:audio-stream-finished",
      streamId: "stream-1"
    } satisfies RuntimeEventPayload);
  });

  it("forwards tool requests from the Python agent stdout", () => {
    const stdout = new FakeReadable();
    const stderr = new FakeReadable();
    const stdin = new FakeWritable();
    const onToolRequest = vi.fn();

    const controller = new AgentProcessController({
      dataDirectory: join(testRoot, "awa-subaru"),
      onRuntimeEvent: vi.fn(),
      onToolRequest,
      spawnProcess: vi.fn(() => ({
        stdout,
        stderr,
        stdin,
        pid: 123,
        kill: vi.fn(),
        on: vi.fn()
      }))
    });

    controller.start();
    stdout.push('{"type":"tool_request","turnId":"turn-2","toolName":"capture_screen","captureMode":"full","implicit":true}\n');

    expect(onToolRequest).toHaveBeenCalledWith({
      type: "tool_request",
      turnId: "turn-2",
      toolName: "capture_screen",
      captureMode: "full",
      implicit: true
    });
  });

  it("writes submit_context messages as newline-delimited JSON to stdin", () => {
    const stdout = new FakeReadable();
    const stderr = new FakeReadable();
    const stdin = new FakeWritable();

    const controller = new AgentProcessController({
      dataDirectory: join(testRoot, "awa-subaru"),
      onRuntimeEvent: vi.fn(),
      spawnProcess: vi.fn(() => ({
        stdout,
        stderr,
        stdin,
        pid: 123,
        kill: vi.fn(),
        on: vi.fn()
      }))
    });

    controller.start();
    controller.send({
      type: "submit_context",
      sessionId: "default-session",
      turnId: "turn-1",
      events: [
        {
          type: "user_text",
          text: "晚上好",
          timestamp: 1
        }
      ]
    });

    expect(stdin.chunks.join("")).toContain('"type":"submit_context"');
    expect(stdin.chunks.join("")).toContain('"text":"晚上好"');
  });

  it("includes episodeIdleSplitHours in the initialize message when configured", () => {
    const stdout = new FakeReadable();
    const stderr = new FakeReadable();
    const stdin = new FakeWritable();

    const controller = new AgentProcessController({
      dataDirectory: join(testRoot, "awa-subaru"),
      episodeIdleSplitHours: 1.5,
      onRuntimeEvent: vi.fn(),
      spawnProcess: vi.fn(() => ({
        stdout,
        stderr,
        stdin,
        pid: 123,
        kill: vi.fn(),
        on: vi.fn()
      }))
    });

    controller.start();

    expect(stdin.chunks[0]).toContain('"type":"initialize"');
    expect(stdin.chunks[0]).toContain('"episodeIdleSplitHours":1.5');
  });

  it("writes submit_tool_result messages as newline-delimited JSON to stdin", () => {
    const stdout = new FakeReadable();
    const stderr = new FakeReadable();
    const stdin = new FakeWritable();

    const controller = new AgentProcessController({
      dataDirectory: join(testRoot, "awa-subaru"),
      onRuntimeEvent: vi.fn(),
      spawnProcess: vi.fn(() => ({
        stdout,
        stderr,
        stdin,
        pid: 123,
        kill: vi.fn(),
        on: vi.fn()
      }))
    });

    controller.start();
    controller.send({
      type: "submit_tool_result",
      sessionId: "default-session",
      turnId: "turn-2",
      toolName: "capture_screen",
      payload: {
        imageBase64: "screen-image",
        mimeType: "image/png",
        appName: "Code",
        windowTitle: "main.ts",
        capturedAt: 2
      }
    });

    expect(stdin.chunks.join("")).toContain('"type":"submit_tool_result"');
    expect(stdin.chunks.join("")).toContain('"toolName":"capture_screen"');
    expect(stdin.chunks.join("")).toContain('"imageBase64":"screen-image"');
  });

  it("interrupts the current stream and restarts the agent before sending a new turn", () => {
    const firstStdout = new FakeReadable();
    const firstStderr = new FakeReadable();
    const firstStdin = new FakeWritable();
    const firstKill = vi.fn();
    const secondStdout = new FakeReadable();
    const secondStderr = new FakeReadable();
    const secondStdin = new FakeWritable();
    const secondKill = vi.fn();
    const onRuntimeEvent = vi.fn();
    const spawnProcess = vi
      .fn()
      .mockReturnValueOnce({
        stdout: firstStdout,
        stderr: firstStderr,
        stdin: firstStdin,
        pid: 123,
        kill: firstKill,
        on: vi.fn()
      })
      .mockReturnValueOnce({
        stdout: secondStdout,
        stderr: secondStderr,
        stdin: secondStdin,
        pid: 456,
        kill: secondKill,
        on: vi.fn()
      });

    const controller = new AgentProcessController({
      dataDirectory: join(testRoot, "awa-subaru"),
      onRuntimeEvent,
      spawnProcess
    });

    controller.start();
    controller.send({
      type: "submit_context",
      sessionId: "default-session",
      turnId: "turn-1",
      events: [
        {
          type: "user_text",
          text: "第一句",
          timestamp: 1
        }
      ]
    });
    firstStdout.push('{"type":"audio_stream_started","streamId":"stream-1","sampleRate":24000,"channels":1,"encoding":"pcm_s16le","moodTag":"warm"}\n');

    controller.send({
      type: "submit_context",
      sessionId: "default-session",
      turnId: "turn-2",
      events: [
        {
          type: "user_text",
          text: "第二句",
          timestamp: 2
        }
      ]
    });

    expect(firstKill).toHaveBeenCalledTimes(1);
    expect(spawnProcess).toHaveBeenCalledTimes(2);
    expect(onRuntimeEvent).toHaveBeenCalledWith({
      type: "runtime:audio-stream-cancelled",
      streamId: "stream-1"
    } satisfies RuntimeEventPayload);
    expect(secondStdin.chunks.join("")).toContain('"type":"initialize"');
    expect(secondStdin.chunks.join("")).toContain('"turnId":"turn-2"');
  });
});
