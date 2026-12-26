import { randomUUID } from "node:crypto";
import { readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { execFile } from "node:child_process";
import { promisify } from "node:util";

import type { TTSProvider } from "./interfaces";
import { estimateWaveDurationMs } from "./wave";

const execFileAsync = promisify(execFile);

const escapePowerShellString = (value: string): string => value.replace(/'/g, "''");

export class PowerShellTtsProvider implements TTSProvider {
  public async synthesize(input: Parameters<TTSProvider["synthesize"]>[0]): Promise<{ audioBuffer: Buffer; durationMs: number }> {
    const targetFile = join(tmpdir(), `awa-subaru-${randomUUID()}.wav`);
    const escapedPath = escapePowerShellString(targetFile);
    const escapedText = escapePowerShellString(input.text);
    const escapedVoice = escapePowerShellString(input.voiceProfile.preferredVoice ?? "");
    const rate = Math.max(-10, Math.min(10, Math.round(input.voiceProfile.rate)));
    const volume = Math.max(0, Math.min(100, Math.round(input.voiceProfile.volume)));

    const script = [
      "Add-Type -AssemblyName System.Speech",
      "$speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer",
      `if ('${escapedVoice}'.Length -gt 0) { try { $speaker.SelectVoice('${escapedVoice}') } catch { } }`,
      `$speaker.Rate = ${rate}`,
      `$speaker.Volume = ${volume}`,
      `$speaker.SetOutputToWaveFile('${escapedPath}')`,
      `$speaker.Speak('${escapedText}')`,
      "$speaker.Dispose()"
    ].join("; ");

    await execFileAsync(
      "powershell",
      ["-NoProfile", "-Command", script],
      {
        windowsHide: true
      }
    );

    const audioBuffer = await readFile(targetFile);
    await rm(targetFile, { force: true });

    return {
      audioBuffer,
      durationMs: estimateWaveDurationMs(audioBuffer)
    };
  }
}
