/**
 * Build the tts_server as a standalone PyInstaller executable (GPU-only).
 *
 * Usage:
 *   node scripts/build-tts-server.mjs
 *   node scripts/build-tts-server.mjs --output-root dist/tts
 *   node scripts/build-tts-server.mjs --dry-run
 */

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
  : resolve(repoRoot, "dist", "tts");
const pyInstallerOutputRoot = resolve(repoRoot, "build", "pyinstaller-tts");
const specPath = resolve(repoRoot, "tts_server", "packaging", "tts_server.spec");
const pyInstallerDistRoot = join(pyInstallerOutputRoot, "dist");
const builtExeName = process.platform === "win32" ? "tts_server.exe" : "tts_server";
const builtExecutablePath = join(pyInstallerDistRoot, builtExeName);
const stagedDirectory = join(outputRoot, "tts_server");
const stagedExecutablePath = join(stagedDirectory, builtExeName);

const summary = {
  specPath,
  builtExecutablePath,
  stagedExecutablePath,
};

if (dryRun) {
  process.stdout.write(`${JSON.stringify(summary)}\n`);
  process.exit(0);
}

console.log("Building tts_server with PyInstaller (GPU, minimal)...");
console.log(`  spec:   ${specPath}`);
console.log(`  output: ${stagedExecutablePath}`);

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
    specPath,
  ],
  {
    cwd: repoRoot,
    env: {
      ...process.env,
      PYTHONUTF8: "1",
    },
    maxBuffer: 50 * 1024 * 1024,
  }
);

if (!existsSync(builtExecutablePath)) {
  throw new Error(`Bundled tts_server executable was not produced at ${builtExecutablePath}.`);
}

await mkdir(stagedDirectory, { recursive: true });
await copyFile(builtExecutablePath, stagedExecutablePath);

console.log(`Done. Output: ${stagedExecutablePath}`);
process.stdout.write(`${JSON.stringify(summary)}\n`);
