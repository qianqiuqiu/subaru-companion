import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

describe("renderer module imports", () => {
  it("uses browser-resolvable .js extensions in renderer entry imports", () => {
    const source = readFileSync(
      resolve(process.cwd(), "src/renderer/index.ts"),
      "utf8"
    );

    expect(source).toContain('from "./petRendererController.js"');
  });
});
