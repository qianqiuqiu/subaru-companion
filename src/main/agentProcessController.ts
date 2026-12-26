import { execFileSync, spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import { existsSync, mkdirSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { app } from "electron";

import type { AgentInputMessage, AgentOutputMessage } from "../shared/agentProtocol";
import type { RuntimeEventPayload } from "../shared/ipc";

export type SpawnedAgentProcess = Pick<
  ChildProcessWithoutNullStreams,
  "stdout" | "stderr" | "stdin" | "pid" | "kill" | "on"
>;

export interface AgentProcessControllerOptions {
  dataDirectory: string;
  episodeIdleSplitHours?: number;
  openAiApiKey?: string;
  onRuntimeEvent: (event: RuntimeEventPayload) => void;
  onToolRequest?: (message: Extract<AgentOutputMessage, { type: "tool_request" }>) => void;
  spawnProcess?: (launchSpec: AgentLaunchSpec) => SpawnedAgentProcess;
}

export interface AgentLaunchSpec {
  command: string;
  args: string[];
  cwd: string;
  env: NodeJS.ProcessEnv;
}

export interface ResolveAgentLaunchSpecOptions {
  repoRoot: string;
  dataDirectory: string;
  appPath: string;
  isPackaged: boolean;
  openAiApiKey?: string;
  pathExists?: (candidatePath: string) => boolean;
}

const resolveBundledAgentExecutablePath = (appPath: string): string => {
  // In a packaged Electron app, app.getAppPath() returns
  // <App>/Contents/Resources/app.asar (or .../app if asar is unpacked).
  // The agent executable is placed as an extraResource next to the asar at
  // <App>/Contents/Resources/agent/agent_runtime/agent_runtime[.exe].
  const resourcesRoot = dirname(appPath);
  const exeName = process.platform === "win32" ? "agent_runtime.exe" : "agent_runtime";
  return join(resourcesRoot, "agent", "agent_runtime", exeName);
};

const resolveBundledTtsExecutablePath = (appPath: string): string => {
  const resourcesRoot = dirname(appPath);
  const exeName = process.platform === "win32" ? "tts_server.exe" : "tts_server";
  return join(resourcesRoot, "tts", "tts_server", exeName);
};

export const resolveAgentLaunchSpec = (
  options: ResolveAgentLaunchSpecOptions
): AgentLaunchSpec => {
  const env: NodeJS.ProcessEnv = {
    ...process.env,
    AWA_SUBARU_DATA_DIR: options.dataDirectory,
    AWA_SUBARU_AGENT_ROOT: options.repoRoot,
    PYTHONUTF8: "1"
  };
  const openAiApiKey = options.openAiApiKey?.trim();
  const pathExists = options.pathExists ?? existsSync;

  if (openAiApiKey) {
    env.OPENAI_API_KEY = openAiApiKey;
  }

  // If a bundled tts_server exe exists, tell the agent runtime so the sidecar
  // manager can launch it directly instead of `python -m tts_server`.
  const bundledTtsPath = resolveBundledTtsExecutablePath(options.appPath);
  if (pathExists(bundledTtsPath)) {
    env.AWA_TTS_BUNDLED_EXE = bundledTtsPath;
  }

  if (options.isPackaged) {
    const bundledExecutablePath = resolveBundledAgentExecutablePath(options.appPath);
    if (pathExists(bundledExecutablePath)) {
      return {
        command: bundledExecutablePath,
        args: [],
        cwd: options.repoRoot,
        env
      };
    }

    throw new Error(
      `Bundled Python agent executable is missing: ${bundledExecutablePath}`
    );
  }

  const uvCommand = resolveUvPath(options.pathExists ?? existsSync);
  return {
    command: uvCommand,
    args: ["run", "--python", "3.12", "python", "-m", "agent_runtime.main"],
    cwd: options.repoRoot,
    env
  };
};

const resolveUvPath = (pathExists: (p: string) => boolean): string => {
  const isWindows = process.platform === "win32";
  const uvBin = isWindows ? "uv.exe" : "uv";

  // macOS/Linux GUI apps don't inherit shell PATH, so check common locations.
  // On Windows, also check the typical install directories.
  const candidates: string[] = isWindows
    ? [
        join(homedir(), ".local", "bin", uvBin),
        join(homedir(), ".cargo", "bin", uvBin),
        join(process.env.LOCALAPPDATA ?? join(homedir(), "AppData", "Local"), "uv", uvBin)
      ]
    : [
        join(homedir(), ".local", "bin", uvBin),
        join(homedir(), ".cargo", "bin", uvBin),
        "/usr/local/bin/uv",
        "/opt/homebrew/bin/uv"
      ];

  for (const candidate of candidates) {
    if (pathExists(candidate)) {
      return candidate;
    }
  }
  // Try shell lookup as last resort
  try {
    const lookupCommand = isWindows ? "where" : "which";
    const result = execFileSync(lookupCommand, ["uv"], { encoding: "utf-8" }).trim().split(/\r?\n/)[0] ?? "uv";
    return result;
  } catch {
    // Fall back to bare "uv" and let spawn handle the error
    return "uv";
  }
};

const toRuntimeEventPayload = (
  message: AgentOutputMessage
): RuntimeEventPayload | undefined => {
  if (message.type === "state_updated") {
    return {
      type: "runtime:state-updated",
      state: message.state,
      moodTag: message.moodTag,
      ...(message.hint ? { hint: message.hint } : {})
    };
  }

  if (message.type === "audio_ready") {
    return {
      type: "runtime:audio-ready",
      audioBase64: message.audioBase64,
      durationMs: message.durationMs,
      moodTag: message.moodTag
    };
  }

  if (message.type === "audio_stream_started") {
    return {
      type: "runtime:audio-stream-started",
      streamId: message.streamId,
      sampleRate: message.sampleRate,
      channels: message.channels,
      encoding: message.encoding,
      moodTag: message.moodTag
    };
  }

  if (message.type === "audio_chunk") {
    return {
      type: "runtime:audio-chunk",
      streamId: message.streamId,
      sequence: message.sequence,
      audioBase64: message.audioBase64
    };
  }

  if (message.type === "audio_stream_finished") {
    return {
      type: "runtime:audio-stream-finished",
      streamId: message.streamId
    };
  }

  if (message.type === "audio_stream_failed") {
    return {
      type: "runtime:audio-stream-failed",
      streamId: message.streamId,
      message: message.message,
      recoverable: message.recoverable
    };
  }

  if (message.type === "audio_stream_cancelled") {
    return {
      type: "runtime:audio-stream-cancelled",
      streamId: message.streamId
    };
  }

  if (message.type === "error_state") {
    return {
      type: "runtime:error-state",
      state: "error",
      message: message.message,
      recoverable: message.recoverable
    };
  }

  if (message.type === "settings_needed") {
    return {
      type: "runtime:settings-needed",
      provider: message.provider,
      message: message.message
    };
  }

  return undefined;
};

export class AgentProcessController {
  private readonly dataDirectory: string;

  private readonly episodeIdleSplitHours: number | undefined;

  private openAiApiKey: string | undefined;

  private readonly onRuntimeEvent: (event: RuntimeEventPayload) => void;

  private readonly onToolRequest: NonNullable<AgentProcessControllerOptions["onToolRequest"]>;

  private readonly spawnProcess: NonNullable<AgentProcessControllerOptions["spawnProcess"]>;

  private child: SpawnedAgentProcess | undefined;

  private readonly intentionallyExitedChildren = new Set<SpawnedAgentProcess>();

  private disposed = false;

  private readonly sessionId = "default-session";

  private activeTurnId: string | undefined;

  private activeStreamId: string | undefined;

  private pendingSettings: AgentInputMessage[] = [];

  public constructor(options: AgentProcessControllerOptions) {
    this.dataDirectory = options.dataDirectory;
    this.episodeIdleSplitHours = options.episodeIdleSplitHours;
    this.openAiApiKey = options.openAiApiKey?.trim();
    this.onRuntimeEvent = options.onRuntimeEvent;
    this.onToolRequest = options.onToolRequest ?? (() => {
      // No-op when the shell does not care about tool requests.
    });
    this.spawnProcess = options.spawnProcess ?? ((launchSpec) => {
      return spawn(launchSpec.command, launchSpec.args, {
        cwd: launchSpec.cwd,
        env: launchSpec.env,
        stdio: ["pipe", "pipe", "pipe"]
      });
    });
  }

  public start(): void {
    mkdirSync(this.dataDirectory, { recursive: true });
    this.disposed = false;
    this.child = this.spawnProcess(this.createLaunchSpec());
    this.attachChildHandlers(this.child);
    this.send({
      type: "initialize",
      sessionId: this.sessionId,
      dataDirectory: this.dataDirectory,
      ...(typeof this.episodeIdleSplitHours === "number"
        ? { episodeIdleSplitHours: this.episodeIdleSplitHours }
        : {})
    });
    // Replay previously sent settings so the new process has full configuration.
    for (const msg of this.pendingSettings) {
      this.child?.stdin.write(`${JSON.stringify(msg)}\n`);
    }
  }

  public updateOpenAiApiKey(openAiApiKey?: string): void {
    const next = openAiApiKey?.trim();
    if (this.openAiApiKey === next) {
      return;
    }

    this.openAiApiKey = next;
    this.activeTurnId = undefined;
    this.activeStreamId = undefined;
    this.restartChildProcess();
  }

  public send(message: AgentInputMessage): void {
    if (message.type === "submit_context" && this.activeTurnId) {
      if (this.activeStreamId) {
        // Audio streaming is in progress — kill the process so the user
        // doesn't hear a stale partial response while the new turn starts.
        this.interruptAndRestart();
      }
      // When no audio stream has started yet (still in the "thinking" phase),
      // we simply write the new message to stdin.  The Python process is
      // single-threaded: once the current turn finishes it will read the
      // next line from the OS buffer and process the new message normally.
      // Killing the process at this stage would silently discard the first
      // turn's output (e.g. an image+text message whose visual analysis
      // takes a long time).
    }

    this.child?.stdin.write(`${JSON.stringify(message)}\n`);
    if (message.type === "submit_context") {
      this.activeTurnId = message.turnId;
    }
    if (message.type === "update_settings") {
      // Remember settings so they can be replayed after a process restart.
      const idx = this.pendingSettings.findIndex(
        (m) => JSON.stringify(Object.keys((m as any).settings).sort()) ===
          JSON.stringify(Object.keys((message as any).settings).sort())
      );
      if (idx >= 0) {
        this.pendingSettings[idx] = message;
      } else {
        this.pendingSettings.push(message);
      }
    }
  }

  public dispose(): void {
    this.disposed = true;
    this.child?.kill();
    this.child = undefined;
  }

  private createLaunchSpec(): AgentLaunchSpec {
    // In packaged mode, __dirname is inside app.asar which cannot be used as
    // a real filesystem cwd.  Use process.resourcesPath (the real Resources/
    // directory) instead — the bundled agent exe lives there as an extraResource.
    const repoRoot = app.isPackaged
      ? process.resourcesPath
      : resolve(__dirname, "../../..");
    return resolveAgentLaunchSpec({
      repoRoot,
      dataDirectory: this.dataDirectory,
      appPath: app.getAppPath(),
      isPackaged: app.isPackaged,
      ...(this.openAiApiKey ? { openAiApiKey: this.openAiApiKey } : {})
    });
  }

  private attachChildHandlers(child: SpawnedAgentProcess): void {
    let stdoutBuffer = "";

    child.stdout.on("data", (chunk: Buffer) => {
      if (this.child !== child) {
        return;
      }

      stdoutBuffer += chunk.toString("utf8");
      const lines = stdoutBuffer.split(/\r?\n/u);
      stdoutBuffer = lines.pop() ?? "";

      lines
        .map((line) => line.trim())
        .filter((line) => line.length > 0)
        .forEach((line) => {
          let payload: AgentOutputMessage;
          try {
            payload = JSON.parse(line) as AgentOutputMessage;
          } catch {
            return;
          }
          if (payload.type === "tool_request") {
            this.onToolRequest(payload);
            return;
          }
          if (payload.type === "audio_stream_started") {
            this.activeStreamId = payload.streamId;
          }
          if (
            payload.type === "audio_stream_finished" ||
            payload.type === "audio_stream_failed" ||
            payload.type === "audio_stream_cancelled"
          ) {
            this.activeStreamId = undefined;
          }
          if (payload.type === "state_updated" && payload.state === "idle") {
            this.activeTurnId = undefined;
          }
          const runtimeEvent = toRuntimeEventPayload(payload);
          if (runtimeEvent) {
            this.onRuntimeEvent(runtimeEvent);
          }
        });
    });

    child.stderr.on("data", (chunk: Buffer) => {
      // Forward agent stderr to Electron's stderr for debugging.
      process.stderr.write(chunk);
    });
    child.on("exit", () => {
      if (this.child === child) {
        this.child = undefined;
      }
      if (this.intentionallyExitedChildren.has(child)) {
        this.intentionallyExitedChildren.delete(child);
        return;
      }
      if (!this.disposed) {
        setTimeout(() => this.start(), 300);
      }
    });
  }

  private restartChildProcess(): void {
    const child = this.child;
    if (child) {
      this.intentionallyExitedChildren.add(child);
      child.kill();
    }
    this.child = undefined;
    this.start();
  }

  private interruptAndRestart(): void {
    if (this.activeStreamId) {
      this.onRuntimeEvent({
        type: "runtime:audio-stream-cancelled",
        streamId: this.activeStreamId
      });
      this.activeStreamId = undefined;
    }

    this.activeTurnId = undefined;
    this.restartChildProcess();
  }
}
