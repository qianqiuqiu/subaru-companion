import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  INPUT_POLICY_PRESETS,
  resolveInputPolicy
} from "../../src/shared/inputPolicy";
import {
  createInputPolicyStore,
  loadInputPolicySettings
} from "../../src/main/inputPolicyStore";

describe("inputPolicy presets", () => {
  it("defines privacy mode with voice disabled by default", () => {
    expect(INPUT_POLICY_PRESETS.privacy).toMatchObject({
      textEnabled: true,
      voiceEnabled: false,
      manualScreenEnabled: false,
      regionScreenEnabled: false,
      implicitScreenEnabled: false
    });
  });
});

describe("resolveInputPolicy", () => {
  it("returns the preset defaults when overrides are empty", () => {
    expect(resolveInputPolicy({
      preset: "privacy",
      overrides: {}
    })).toMatchObject({
      preset: "privacy",
      textEnabled: true,
      voiceEnabled: false,
      manualScreenEnabled: false,
      regionScreenEnabled: false,
      implicitScreenEnabled: false
    });
  });

  it("applies item-level overrides on top of the preset", () => {
    expect(resolveInputPolicy({
      preset: "privacy",
      overrides: {
        voiceEnabled: true,
        regionScreenEnabled: true
      }
    })).toMatchObject({
      preset: "privacy",
      textEnabled: true,
      voiceEnabled: true,
      manualScreenEnabled: false,
      regionScreenEnabled: true,
      implicitScreenEnabled: false
    });
  });
});

describe("whitelistActive preset derivation", () => {
  it("derives whitelistActive=false for open preset", () => {
    expect(resolveInputPolicy({
      preset: "open",
      overrides: {}
    })).toMatchObject({ whitelistActive: false });
  });

  it("derives whitelistActive=true for work preset", () => {
    expect(resolveInputPolicy({
      preset: "work",
      overrides: {}
    })).toMatchObject({ whitelistActive: true });
  });

  it("derives whitelistActive=false for privacy preset", () => {
    expect(resolveInputPolicy({
      preset: "privacy",
      overrides: {}
    })).toMatchObject({ whitelistActive: false });
  });

  it("allows overriding whitelistActive", () => {
    expect(resolveInputPolicy({
      preset: "work",
      overrides: { whitelistActive: false }
    })).toMatchObject({ whitelistActive: false });
  });
});

describe("work preset implicitScreenEnabled change", () => {
  it("enables implicit screen capture by default in work mode", () => {
    expect(INPUT_POLICY_PRESETS.work.implicitScreenEnabled).toBe(true);
  });
});

describe("inputPolicyStore", () => {
  it("persists the full settings blob and returns the resolved policy", async () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-input-policy-"));
    const store = createInputPolicyStore(settingsDir);

    const resolved = await store.replaceSettings({
      preset: "work",
      overrides: {
        implicitScreenEnabled: true
      }
    });

    expect(resolved).toMatchObject({
      preset: "work",
      implicitScreenEnabled: true
    });
    expect(loadInputPolicySettings(settingsDir)).toEqual({
      preset: "work",
      overrides: {
        implicitScreenEnabled: true
      }
    });
  });

  it("clears old overrides when switching presets with an empty override object", async () => {
    const settingsDir = mkdtempSync(join(tmpdir(), "awa-subaru-input-policy-"));
    const store = createInputPolicyStore(settingsDir);

    await store.replaceSettings({
      preset: "privacy",
      overrides: {
        implicitScreenEnabled: true
      }
    });

    const resolved = await store.replaceSettings({
      preset: "work",
      overrides: {}
    });

    expect(resolved).toMatchObject({
      preset: "work",
      implicitScreenEnabled: true
    });
    expect(loadInputPolicySettings(settingsDir)).toEqual({
      preset: "work",
      overrides: {}
    });
  });
});
