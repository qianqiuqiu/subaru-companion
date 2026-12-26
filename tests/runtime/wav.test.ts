import { describe, expect, it } from "vitest";

import { estimateWaveDurationMs } from "../../src/runtime/providers/wave";

const createWaveBuffer = (durationMs: number): Buffer => {
  const sampleRate = 16_000;
  const channelCount = 1;
  const bitsPerSample = 16;
  const byteRate = sampleRate * channelCount * (bitsPerSample / 8);
  const dataSize = Math.floor((byteRate * durationMs) / 1_000);
  const buffer = Buffer.alloc(44 + dataSize);

  buffer.write("RIFF", 0, "ascii");
  buffer.writeUInt32LE(36 + dataSize, 4);
  buffer.write("WAVE", 8, "ascii");
  buffer.write("fmt ", 12, "ascii");
  buffer.writeUInt32LE(16, 16);
  buffer.writeUInt16LE(1, 20);
  buffer.writeUInt16LE(channelCount, 22);
  buffer.writeUInt32LE(sampleRate, 24);
  buffer.writeUInt32LE(byteRate, 28);
  buffer.writeUInt16LE(channelCount * (bitsPerSample / 8), 32);
  buffer.writeUInt16LE(bitsPerSample, 34);
  buffer.write("data", 36, "ascii");
  buffer.writeUInt32LE(dataSize, 40);

  return buffer;
};

describe("estimateWaveDurationMs", () => {
  it("reads PCM wave duration from the header", () => {
    const wave = createWaveBuffer(1_250);

    expect(estimateWaveDurationMs(wave)).toBe(1_250);
  });

  it("finds the data chunk even when metadata chunks appear first", () => {
    const sampleRate = 16_000;
    const channelCount = 1;
    const bitsPerSample = 16;
    const byteRate = sampleRate * channelCount * (bitsPerSample / 8);
    const dataSize = byteRate;
    const factChunkSize = 4;
    const buffer = Buffer.alloc(56 + dataSize);

    buffer.write("RIFF", 0, "ascii");
    buffer.writeUInt32LE(48 + dataSize, 4);
    buffer.write("WAVE", 8, "ascii");
    buffer.write("fmt ", 12, "ascii");
    buffer.writeUInt32LE(16, 16);
    buffer.writeUInt16LE(1, 20);
    buffer.writeUInt16LE(channelCount, 22);
    buffer.writeUInt32LE(sampleRate, 24);
    buffer.writeUInt32LE(byteRate, 28);
    buffer.writeUInt16LE(channelCount * (bitsPerSample / 8), 32);
    buffer.writeUInt16LE(bitsPerSample, 34);
    buffer.write("fact", 36, "ascii");
    buffer.writeUInt32LE(factChunkSize, 40);
    buffer.writeUInt32LE(0, 44);
    buffer.write("data", 48, "ascii");
    buffer.writeUInt32LE(dataSize, 52);

    expect(estimateWaveDurationMs(buffer)).toBe(1_000);
  });

  it("handles wave files whose fmt chunk is longer than 16 bytes", () => {
    const sampleRate = 22_050;
    const channelCount = 1;
    const bitsPerSample = 16;
    const byteRate = sampleRate * channelCount * (bitsPerSample / 8);
    const dataSize = byteRate * 2;
    const fmtChunkSize = 18;
    const buffer = Buffer.alloc(46 + dataSize);

    buffer.write("RIFF", 0, "ascii");
    buffer.writeUInt32LE(38 + dataSize, 4);
    buffer.write("WAVE", 8, "ascii");
    buffer.write("fmt ", 12, "ascii");
    buffer.writeUInt32LE(fmtChunkSize, 16);
    buffer.writeUInt16LE(1, 20);
    buffer.writeUInt16LE(channelCount, 22);
    buffer.writeUInt32LE(sampleRate, 24);
    buffer.writeUInt32LE(byteRate, 28);
    buffer.writeUInt16LE(channelCount * (bitsPerSample / 8), 32);
    buffer.writeUInt16LE(bitsPerSample, 34);
    buffer.writeUInt16LE(0, 36);
    buffer.write("data", 38, "ascii");
    buffer.writeUInt32LE(dataSize, 42);

    expect(estimateWaveDurationMs(buffer)).toBe(2_000);
  });
});
