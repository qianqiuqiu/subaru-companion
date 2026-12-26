import { cpSync, existsSync, mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";

const assetPairs = [
  ["src/renderer/index.html", "dist/renderer/renderer/index.html"],
  ["src/renderer/region-capture.html", "dist/renderer/renderer/region-capture.html"],
  ["src/renderer/settings.html", "dist/renderer/renderer/settings.html"],
  ["src/renderer/styles.css", "dist/renderer/renderer/styles.css"],
  ["src/renderer/settingsStyles.css", "dist/renderer/renderer/settingsStyles.css"]
];

for (const [sourceRelative, targetRelative] of assetPairs) {
  const source = resolve(process.cwd(), sourceRelative);
  const target = resolve(process.cwd(), targetRelative);
  if (!existsSync(source)) {
    continue;
  }

  mkdirSync(dirname(target), { recursive: true });
  cpSync(source, target);
}
