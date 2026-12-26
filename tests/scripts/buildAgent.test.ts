import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { execFile } from "node:child_process";
import { promisify } from "node:util";

import { afterEach, describe, expect, it } from "vitest";

const execFileAsync = promisify(execFile);

describe("build-agent script", () => {
  let sandboxDirectory: string | undefined;

  afterEach(async () => {
    if (sandboxDirectory) {
      await rm(sandboxDirectory, { recursive: true, force: true });
      sandboxDirectory = undefined;
    }
  });

  it("prints the staged executable path in dry-run mode", async () => {
    sandboxDirectory = await mkdtemp(join(tmpdir(), "awa-subaru-build-agent-"));
    const { stdout } = await execFileAsync(
      "node",
      ["scripts/build-agent.mjs", "--dry-run", "--output-root", sandboxDirectory],
      {
        cwd: process.cwd(),
        encoding: "utf8"
      }
    );

    const summary = JSON.parse(stdout) as {
      stagedExecutablePath: string;
      specPath: string;
    };

    const expectedExeName = process.platform === "win32" ? "agent_runtime.exe" : "agent_runtime";
    expect(summary.stagedExecutablePath).toContain(expectedExeName);
    expect(summary.specPath).toContain("agent_runtime.spec");
  });
});
