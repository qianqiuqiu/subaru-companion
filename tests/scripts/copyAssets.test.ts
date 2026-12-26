import { execFile } from "node:child_process";
import { mkdtemp, readFile, rm, mkdir, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { promisify } from "node:util";

import { afterEach, describe, expect, it } from "vitest";

const execFileAsync = promisify(execFile);

describe("copy-assets script", () => {
  let sandboxDirectory: string | undefined;

  afterEach(async () => {
    if (sandboxDirectory) {
      await rm(sandboxDirectory, { recursive: true, force: true });
      sandboxDirectory = undefined;
    }
  });

  it("copies both main and settings renderer assets into dist", async () => {
    sandboxDirectory = await mkdtemp(join(tmpdir(), "awa-subaru-copy-assets-"));
    const rendererSourceDirectory = join(sandboxDirectory, "src", "renderer");

    await mkdir(rendererSourceDirectory, { recursive: true });
    await writeFile(join(rendererSourceDirectory, "index.html"), "<main>pet</main>", "utf8");
    await writeFile(join(rendererSourceDirectory, "region-capture.html"), "<main>region</main>", "utf8");
    await writeFile(join(rendererSourceDirectory, "styles.css"), "body { color: salmon; }", "utf8");
    await writeFile(join(rendererSourceDirectory, "settings.html"), "<main>settings</main>", "utf8");
    await writeFile(join(rendererSourceDirectory, "settingsStyles.css"), "body { color: coral; }", "utf8");

    await execFileAsync(
      "node",
      [join(process.cwd(), "scripts", "copy-assets.mjs")],
      {
        cwd: sandboxDirectory,
        encoding: "utf8"
      }
    );

    await expect(
      readFile(join(sandboxDirectory, "dist", "renderer", "renderer", "settings.html"), "utf8")
    ).resolves.toContain("settings");
    await expect(
      readFile(join(sandboxDirectory, "dist", "renderer", "renderer", "settingsStyles.css"), "utf8")
    ).resolves.toContain("coral");
  });
});
