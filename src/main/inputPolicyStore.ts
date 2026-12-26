import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

import type { InputPolicySettings, ResolvedInputPolicy } from "../shared/inputPolicy";
import { resolveInputPolicy } from "../shared/inputPolicy";

const DEFAULT_INPUT_POLICY_SETTINGS: InputPolicySettings = {
  preset: "work",
  overrides: {}
};

const inputPolicyPath = (settingsDirectory: string): string =>
  join(settingsDirectory, "input-policy.json");

const normalizeSettings = (settings: Partial<InputPolicySettings> | undefined): InputPolicySettings => {
  const preset = settings?.preset;

  return {
    preset:
      preset === "open" || preset === "work" || preset === "privacy"
        ? preset
        : DEFAULT_INPUT_POLICY_SETTINGS.preset,
    overrides: settings?.overrides ?? {}
  };
};

export const loadInputPolicySettings = (settingsDirectory: string): InputPolicySettings => {
  try {
    const payload = JSON.parse(
      readFileSync(inputPolicyPath(settingsDirectory), "utf8")
    ) as Partial<InputPolicySettings>;

    return normalizeSettings(payload);
  } catch {
    return {
      ...DEFAULT_INPUT_POLICY_SETTINGS,
      overrides: { ...DEFAULT_INPUT_POLICY_SETTINGS.overrides }
    };
  }
};

export const saveInputPolicySettings = (
  settingsDirectory: string,
  settings: InputPolicySettings
): InputPolicySettings => {
  const normalized = normalizeSettings(settings);
  mkdirSync(settingsDirectory, { recursive: true });
  writeFileSync(inputPolicyPath(settingsDirectory), JSON.stringify(normalized, null, 2), "utf8");
  return normalized;
};

export interface InputPolicyStore {
  getSettings(): InputPolicySettings;
  getResolvedPolicy(): ResolvedInputPolicy;
  replaceSettings(settings: InputPolicySettings): Promise<ResolvedInputPolicy>;
}

export const createInputPolicyStore = (settingsDirectory: string): InputPolicyStore => ({
  getSettings(): InputPolicySettings {
    return loadInputPolicySettings(settingsDirectory);
  },
  getResolvedPolicy(): ResolvedInputPolicy {
    return resolveInputPolicy(loadInputPolicySettings(settingsDirectory));
  },
  async replaceSettings(settings: InputPolicySettings): Promise<ResolvedInputPolicy> {
    const saved = saveInputPolicySettings(settingsDirectory, settings);
    return resolveInputPolicy(saved);
  }
});
