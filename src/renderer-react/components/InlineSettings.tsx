import { useState, useEffect, useCallback } from "react";
import type { ResolvedInputPolicy, InputPolicyOverrides } from "../../shared/inputPolicy";
import { useApi } from "../hooks/useApi";

interface InlineSettingsProps {
  policy: ResolvedInputPolicy;
  onSelectPreset: (preset: ResolvedInputPolicy["preset"]) => Promise<void>;
  onToggleFlag: (key: keyof InputPolicyOverrides, value: boolean) => Promise<void>;
  onRestoreDefaults: () => Promise<void>;
}

const PRESETS = [
  { key: "open" as const, label: "Open" },
  { key: "work" as const, label: "Work" },
  { key: "privacy" as const, label: "Privacy" },
];

const FLAGS: { key: keyof InputPolicyOverrides; label: string }[] = [
  { key: "textEnabled", label: "Text Input" },
  { key: "voiceEnabled", label: "Voice Input" },
  { key: "manualScreenEnabled", label: "Full Screen Capture" },
  { key: "regionScreenEnabled", label: "Region Capture" },
  { key: "implicitScreenEnabled", label: "Implicit Screen" },
];

export const InlineSettings = ({
  policy,
  onSelectPreset,
  onToggleFlag,
  onRestoreDefaults,
}: InlineSettingsProps) => {
  const api = useApi();
  const [idleHours, setIdleHours] = useState("4");
  const [whitelist, setWhitelist] = useState<string[]>([]);
  const [newApp, setNewApp] = useState("");
  const [recentApps, setRecentApps] = useState<string[]>([]);
  const [feedbackMessage, setFeedbackMessage] = useState<string | null>(null);

  useEffect(() => {
    void api.getSettings().then((settings) => {
      const hours = settings["episode_idle_split_hours"];
      if (typeof hours === "number" && Number.isFinite(hours)) {
        setIdleHours(String(hours));
      }
      const wl = settings["screen_whitelist"];
      if (Array.isArray(wl)) {
        setWhitelist(wl.filter((s): s is string => typeof s === "string"));
      }
      const recent = settings["recent_foreground_apps"];
      if (Array.isArray(recent)) {
        setRecentApps(recent.filter((s): s is string => typeof s === "string"));
      }
    });
  }, [api]);

  const saveIdleHours = useCallback(() => {
    const hours = Number.parseFloat(idleHours);
    if (!Number.isFinite(hours) || hours < 0.5 || hours > 24) {
      setFeedbackMessage("Idle split must be between 0.5 and 24 hours.");
      return;
    }
    api.updateSettings({ episode_idle_split_hours: hours });
    setFeedbackMessage(`Idle split set to ${hours}h.`);
    setTimeout(() => setFeedbackMessage(null), 2000);
  }, [api, idleHours]);

  const addToWhitelist = useCallback(
    (name: string) => {
      if (!name.trim()) return;
      if (whitelist.some((w) => w.toLowerCase() === name.toLowerCase())) return;
      const next = [...whitelist, name.trim()];
      setWhitelist(next);
      setNewApp("");
      api.updateSettings({ screen_whitelist: next });
    },
    [api, whitelist]
  );

  const removeFromWhitelist = useCallback(
    (name: string) => {
      const next = whitelist.filter((w) => w !== name);
      setWhitelist(next);
      api.updateSettings({ screen_whitelist: next });
    },
    [api, whitelist]
  );

  const suggestions = recentApps.filter(
    (app) => !whitelist.some((w) => w.toLowerCase() === app.toLowerCase())
  );

  return (
    <section className="inline-settings">
      <h3>Settings</h3>

      {/* Preset selector */}
      <div className="settings-group">
        <span className="settings-label">Input Mode</span>
        <div className="preset-row">
          {PRESETS.map(({ key, label }) => (
            <button
              key={key}
              className={`preset-btn ${policy.preset === key ? "active" : ""}`}
              type="button"
              onClick={() => onSelectPreset(key)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {/* Toggle flags */}
      {FLAGS.map(({ key, label }) => (
        <label key={key} className="settings-toggle">
          <span>{label}</span>
          <input
            type="checkbox"
            checked={!!policy[key as keyof ResolvedInputPolicy]}
            onChange={(e) => onToggleFlag(key, e.target.checked)}
          />
        </label>
      ))}

      {/* Whitelist editor (only when implicit screen enabled) */}
      {policy.implicitScreenEnabled && (
        <div className="settings-group whitelist-section">
          <div className="whitelist-header">
            <span className="settings-label">App Whitelist</span>
            <span className={`whitelist-badge ${policy.whitelistActive ? "active" : ""}`}>
              {policy.whitelistActive ? "Active" : "Inactive"}
            </span>
          </div>

          <div className="whitelist-tags">
            {whitelist.map((app) => (
              <span key={app} className="whitelist-tag">
                {app}
                <button type="button" onClick={() => removeFromWhitelist(app)}>&times;</button>
              </span>
            ))}
          </div>

          <div className="whitelist-input-row">
            <input
              type="text"
              placeholder="Add app..."
              value={newApp}
              onChange={(e) => setNewApp(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && addToWhitelist(newApp)}
            />
            <button className="btn-small" type="button" onClick={() => addToWhitelist(newApp)}>
              Add
            </button>
          </div>

          {suggestions.length > 0 && (
            <div className="whitelist-suggestions">
              <span className="settings-label">Recent:</span>
              <div className="suggestion-tags">
                {suggestions.map((app) => (
                  <button
                    key={app}
                    className="suggestion-tag"
                    type="button"
                    onClick={() => addToWhitelist(app)}
                  >
                    {app} +
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Idle hours */}
      <label className="settings-toggle">
        <span>Idle Split (hours)</span>
        <input
          type="number"
          min="0.5"
          max="24"
          step="0.5"
          value={idleHours}
          onChange={(e) => setIdleHours(e.target.value)}
          className="number-input"
        />
      </label>

      {/* Actions */}
      <div className="settings-actions">
        <button className="btn-small" type="button" onClick={onRestoreDefaults}>
          Restore Defaults
        </button>
        <button className="btn-small btn-accent" type="button" onClick={saveIdleHours}>
          Save
        </button>
      </div>

      {feedbackMessage && <p className="settings-feedback">{feedbackMessage}</p>}
    </section>
  );
};
