import { describe, expect, it, vi } from "vitest";

import { ensureElectronInstall } from "../../scripts/ensure-electron.mjs";

describe("ensureElectronInstall", () => {
  it("runs the electron installer when path.txt is missing", async () => {
    const runInstall = vi.fn().mockResolvedValue(undefined);

    await ensureElectronInstall({
      electronDirectory: "D:/repo/node_modules/electron",
      existsSync(filePath) {
        return !filePath.endsWith("path.txt");
      },
      runInstall
    });

    expect(runInstall).toHaveBeenCalledOnce();
  });

  it("skips reinstall when electron path.txt already exists", async () => {
    const runInstall = vi.fn().mockResolvedValue(undefined);

    await ensureElectronInstall({
      electronDirectory: "D:/repo/node_modules/electron",
      existsSync() {
        return true;
      },
      runInstall
    });

    expect(runInstall).not.toHaveBeenCalled();
  });
});
