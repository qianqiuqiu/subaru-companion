// @vitest-environment jsdom

import { beforeEach, describe, expect, it, vi } from "vitest";

import { configureVoiceControl } from "../../src/renderer/voiceControl";
import type { ResolvedInputPolicy } from "../../src/shared/inputPolicy";

const defaultPolicy: ResolvedInputPolicy = {
  preset: "work",
  textEnabled: true,
  voiceEnabled: true,
  manualScreenEnabled: true,
  regionScreenEnabled: true,
  implicitScreenEnabled: false
};

describe("configureVoiceControl", () => {
  beforeEach(() => {
    document.body.innerHTML = `
      <button id="record-button" type="button">按住聆听</button>
      <p id="pet-hint">我已经在桌面等你了。</p>
      <section id="settings-panel" hidden></section>
    `;
  });

  it("opens a guidance message instead of starting recording when voice is unavailable", () => {
    const button = document.querySelector<HTMLButtonElement>("#record-button");
    const hint = document.querySelector<HTMLElement>("#pet-hint");
    const settingsPanel = document.querySelector<HTMLElement>("#settings-panel");
    const startRecording = vi.fn();

    if (!button || !hint || !settingsPanel) {
      throw new Error("missing markup");
    }

    configureVoiceControl({
      button,
      hint,
      settingsPanel,
      api: {
        startRecording,
        stopRecording: vi.fn()
      },
      voiceAvailable: false,
      unavailableMessage: "当前版本还没接入稳定语音识别，请先使用文字输入。"
    });

    button.dispatchEvent(new MouseEvent("pointerdown", { bubbles: true }));

    expect(startRecording).not.toHaveBeenCalled();
    expect(settingsPanel.hidden).toBe(false);
    expect(hint.textContent).toContain("当前版本还没接入稳定语音识别");
    expect(button.textContent).toContain("语音开发中");
  });

  it("disables the voice trigger when the resolved policy forbids voice input", () => {
    const button = document.querySelector<HTMLButtonElement>("#record-button");
    const hint = document.querySelector<HTMLElement>("#pet-hint");
    const settingsPanel = document.querySelector<HTMLElement>("#settings-panel");

    if (!button || !hint || !settingsPanel) {
      throw new Error("missing markup");
    }

    configureVoiceControl({
      button,
      hint,
      settingsPanel,
      api: {
        startRecording: vi.fn(),
        stopRecording: vi.fn()
      },
      voiceAvailable: true,
      unavailableMessage: "voice disabled by policy",
      policy: {
        ...defaultPolicy,
        preset: "privacy",
        voiceEnabled: false
      }
    });

    button.dispatchEvent(new MouseEvent("pointerdown", { bubbles: true }));

    expect(button.disabled).toBe(true);
    expect(button.dataset.disabled).toBe("true");
    expect(settingsPanel.hidden).toBe(false);
    expect(hint.textContent).toContain("voice disabled by policy");
  });
});
