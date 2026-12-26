import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

describe("preload runtime imports", () => {
  it("only uses type-only imports for local shared modules in the preload source", () => {
    const source = readFileSync(
      resolve(process.cwd(), "src/main/preload.ts"),
      "utf8"
    );

    expect(source).toContain("import type {");
    expect(source).toContain("DesktopCompanionApi");
    expect(source).toContain("DesktopSettings");
    expect(source).toContain("DesktopSettingsPatch");
    expect(source).toContain("RuntimeEventPayload");
    expect(source).not.toContain("import {\n  RUNTIME_EVENT_CHANNEL");
    expect(source).toContain("getInputPolicy");
    expect(source).toContain("updateInputPolicy");
    expect(source).toContain("getOnboardingState");
    expect(source).toContain("updateOnboardingState");
    expect(source).toContain("resetOnboarding");
    expect(source).toContain("onOpenOnboarding");
    expect(source).toContain("getSettings(): Promise<DesktopSettings>");
    expect(source).toContain("updateSettings(settings: DesktopSettingsPatch)");
  });
});
