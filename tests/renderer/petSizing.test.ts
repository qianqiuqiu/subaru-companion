import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, test } from "vitest";

describe("desktop pet sizing", () => {
  test("main window defaults are reduced for a smaller desktop pet", () => {
    const source = readFileSync(resolve("src/main/main.ts"), "utf8");

    expect(source).toContain("width: isTestMode ? 800 : 200");
    expect(source).toContain("height: isTestMode ? 600 : 245");
  });

  test("character stage is scaled down to roughly half the previous area", () => {
    const source = readFileSync(resolve("src/renderer-react/main-window/app.css"), "utf8");

    expect(source).toContain("width: 198px;");
    expect(source).toContain("height: 199px;");
    expect(source).toContain("width: 128px;");
    expect(source).toContain("height: 128px;");
  });
});
