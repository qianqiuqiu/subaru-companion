import { mkdir, cp, copyFile, rm } from "node:fs/promises";
import { existsSync } from "node:fs";
import { resolve, join } from "node:path";
import { execFile } from "node:child_process";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);

const repoRoot = process.cwd();
const args = process.argv.slice(2);
const dryRun = args.includes("--dry-run");
const outputRootFlagIndex = args.indexOf("--output-root");
const outputRoot = outputRootFlagIndex >= 0 && args[outputRootFlagIndex + 1]
  ? resolve(args[outputRootFlagIndex + 1])
  : resolve(repoRoot, "dist", "agent");
const pyInstallerOutputRoot = resolve(repoRoot, "build", "pyinstaller");
const specPath = resolve(repoRoot, "agent_runtime", "packaging", "agent_runtime.spec");
const pyInstallerDistRoot = join(pyInstallerOutputRoot, "dist");
const exeName = process.platform === "win32" ? "agent_runtime.exe" : "agent_runtime";
const builtAgentDirectory = join(pyInstallerDistRoot, "agent_runtime");
const builtAgentExecutablePath = join(pyInstallerDistRoot, exeName);
const stagedAgentDirectory = join(outputRoot, "agent_runtime");
const stagedExecutablePath = join(stagedAgentDirectory, exeName);

const summary = {
  specPath,
  builtAgentExecutablePath,
  stagedExecutablePath
};

if (dryRun) {
  process.stdout.write(`${JSON.stringify(summary)}\n`);
  process.exit(0);
}

await rm(outputRoot, { recursive: true, force: true });
await rm(pyInstallerOutputRoot, { recursive: true, force: true });
await mkdir(outputRoot, { recursive: true });

await execFileAsync(
  "uv",
  [
    "run",
    "--python",
    "3.12",
    "pyinstaller",
    "--noconfirm",
    "--distpath",
    pyInstallerDistRoot,
    "--workpath",
    join(pyInstallerOutputRoot, "work"),
    specPath
  ],
  {
    cwd: repoRoot,
    env: {
      ...process.env,
      PYTHONUTF8: "1"
    }
  }
);

if (!existsSync(builtAgentExecutablePath) && !existsSync(join(builtAgentDirectory, exeName))) {
  throw new Error(`Bundled agent executable was not produced in ${pyInstallerDistRoot}.`);
}

await mkdir(stagedAgentDirectory, { recursive: true });

if (existsSync(join(builtAgentDirectory, exeName))) {
  await cp(builtAgentDirectory, stagedAgentDirectory, {
    recursive: true,
    force: true
  });
} else {
  await copyFile(builtAgentExecutablePath, stagedExecutablePath);
}

process.stdout.write(`${JSON.stringify(summary)}\n`);
