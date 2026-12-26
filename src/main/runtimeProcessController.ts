// Legacy Node runtime supervisor kept only as migration-era reference code.
// The active desktop companion runtime is now the Python LangGraph agent
// launched through src/main/agentProcessController.ts.
import { fork, type ChildProcess } from "node:child_process";
import { mkdirSync } from "node:fs";
import { join, resolve } from "node:path";

import type { RuntimeCommand, RuntimeEventPayload } from "../shared/ipc";

export interface RuntimeProcessControllerOptions {
  dataDirectory: string;
  onRuntimeEvent: (event: RuntimeEventPayload) => void;
}

export class RuntimeProcessController {
  private readonly workerPath: string;

  private readonly dataDirectory: string;

  private readonly onRuntimeEvent: (event: RuntimeEventPayload) => void;

  private child: ChildProcess | undefined;

  private disposed = false;

  public constructor(options: RuntimeProcessControllerOptions) {
    this.workerPath = resolve(__dirname, "../runtime/worker.js");
    this.dataDirectory = options.dataDirectory;
    this.onRuntimeEvent = options.onRuntimeEvent;
  }

  public start(): void {
    mkdirSync(this.dataDirectory, { recursive: true });
    this.disposed = false;
    this.child = fork(this.workerPath, {
      env: {
        ...process.env,
        AWA_SUBARU_DATA_DIR: this.dataDirectory
      },
      stdio: ["inherit", "inherit", "inherit", "ipc"]
    });

    this.child.on("message", (event) => {
      this.onRuntimeEvent(event as RuntimeEventPayload);
    });

    this.child.on("exit", () => {
      this.child = undefined;
      if (!this.disposed) {
        setTimeout(() => this.start(), 300);
      }
    });
  }

  public send(command: RuntimeCommand): void {
    this.child?.send(command);
  }

  public dispose(): void {
    this.disposed = true;
    this.child?.kill();
    this.child = undefined;
  }
}
