import { useState, useEffect, useCallback } from "react";
import type { ResolvedInputPolicy, InputPolicySettings, InputPolicyOverrides } from "../../shared/inputPolicy";
import { INPUT_POLICY_PRESETS } from "../../shared/inputPolicy";
import { useApi } from "./useApi";

const deriveOverrides = (policy: ResolvedInputPolicy): InputPolicyOverrides => {
  const presetDefaults = INPUT_POLICY_PRESETS[policy.preset];
  return Object.fromEntries(
    Object.entries(presetDefaults)
      .filter(([key, value]) => policy[key as keyof typeof presetDefaults] !== value)
      .map(([key]) => [key, policy[key as keyof ResolvedInputPolicy]])
  ) as InputPolicyOverrides;
};

export const useInputPolicy = () => {
  const api = useApi();
  const [policy, setPolicy] = useState<ResolvedInputPolicy | null>(null);
  const [settings, setSettings] = useState<InputPolicySettings | null>(null);

  useEffect(() => {
    void api.getInputPolicy().then((p) => {
      setPolicy(p);
      setSettings({ preset: p.preset, overrides: deriveOverrides(p) });
    });
  }, [api]);

  const selectPreset = useCallback(
    async (preset: ResolvedInputPolicy["preset"]) => {
      const next = await api.updateInputPolicy({ preset, overrides: {} });
      setPolicy(next);
      setSettings({ preset: next.preset, overrides: deriveOverrides(next) });
    },
    [api]
  );

  const toggleFlag = useCallback(
    async (key: keyof InputPolicyOverrides, value: boolean) => {
      const activePreset = settings?.preset ?? "work";
      const presetDefaults = INPUT_POLICY_PRESETS[activePreset];
      const nextOverrides: InputPolicyOverrides = { ...(settings?.overrides ?? {}) };

      if (value === presetDefaults[key as keyof typeof presetDefaults]) {
        delete nextOverrides[key as keyof InputPolicyOverrides];
      } else {
        (nextOverrides as Record<string, boolean>)[key] = value;
      }

      const next = await api.updateInputPolicy({ preset: activePreset, overrides: nextOverrides });
      setPolicy(next);
      setSettings({ preset: next.preset, overrides: deriveOverrides(next) });
    },
    [api, settings]
  );

  const restoreDefaults = useCallback(async () => {
    if (!policy) return;
    const next = await api.updateInputPolicy({ preset: policy.preset, overrides: {} });
    setPolicy(next);
    setSettings({ preset: next.preset, overrides: deriveOverrides(next) });
  }, [api, policy]);

  return { policy, selectPreset, toggleFlag, restoreDefaults };
};
