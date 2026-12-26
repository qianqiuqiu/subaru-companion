import { existsSync } from "node:fs";
import { execFile } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);
const scriptDirectory = dirname(fileURLToPath(import.meta.url));

export const ensureElectronInstall = async ({
  electronDirectory = join(process.cwd(), "node_modules", "electron"),
  existsSync: exists = existsSync,
  runInstall
} = {}) => {
  const pathFile = join(electronDirectory, "path.txt");
  if (exists(pathFile)) {
    return;
  }

  const installRunner =
    runInstall ??
    (async () => {
      const installScript = join(electronDirectory, "install.js");
      await execFileAsync(process.execPath, [installScript], {
        cwd: dirname(scriptDirectory)
      });
    });

  await installRunner();
};

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  await ensureElectronInstall();
}
