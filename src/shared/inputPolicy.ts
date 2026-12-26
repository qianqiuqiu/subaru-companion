export type InputModePreset = "open" | "work" | "privacy";

export interface InputPolicyOverrides {
  textEnabled?: boolean;
  voiceEnabled?: boolean;
  manualScreenEnabled?: boolean;
  regionScreenEnabled?: boolean;
  implicitScreenEnabled?: boolean;
  whitelistActive?: boolean;
}

export interface InputPolicySettings {
  preset: InputModePreset;
  overrides: InputPolicyOverrides;
}

export interface ResolvedInputPolicy {
  preset: InputModePreset;
  textEnabled: boolean;
  voiceEnabled: boolean;
  manualScreenEnabled: boolean;
  regionScreenEnabled: boolean;
  implicitScreenEnabled: boolean;
  whitelistActive: boolean;
}

export const INPUT_POLICY_PRESETS: Record<
  InputModePreset,
  Omit<ResolvedInputPolicy, "preset">
> = {
  open: {
    textEnabled: true,
    voiceEnabled: true,
    manualScreenEnabled: true,
    regionScreenEnabled: true,
    implicitScreenEnabled: true,
    whitelistActive: false
  },
  work: {
    textEnabled: true,
    voiceEnabled: true,
    manualScreenEnabled: true,
    regionScreenEnabled: true,
    implicitScreenEnabled: true,
    whitelistActive: true
  },
  privacy: {
    textEnabled: true,
    voiceEnabled: false,
    manualScreenEnabled: false,
    regionScreenEnabled: false,
    implicitScreenEnabled: false,
    whitelistActive: false
  }
};

export function resolveInputPolicy(settings: InputPolicySettings): ResolvedInputPolicy {
  return {
    preset: settings.preset,
    ...INPUT_POLICY_PRESETS[settings.preset],
    ...settings.overrides
  };
}
