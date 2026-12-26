export const estimateWaveDurationMs = (waveBuffer: Buffer): number => {
  if (waveBuffer.length < 44) {
    return 0;
  }

  const riffHeader = waveBuffer.subarray(0, 4).toString("ascii");
  const waveHeader = waveBuffer.subarray(8, 12).toString("ascii");
  if (riffHeader !== "RIFF" || waveHeader !== "WAVE") {
    return 0;
  }

  let byteRate = 0;
  let offset = 36;
  let dataSize = 0;

  for (let chunkOffset = 12; chunkOffset + 8 <= waveBuffer.length; ) {
    const chunkId = waveBuffer.subarray(chunkOffset, chunkOffset + 4).toString("ascii");
    const chunkSize = waveBuffer.readUInt32LE(chunkOffset + 4);
    const chunkDataOffset = chunkOffset + 8;

    if (chunkId === "fmt " && chunkDataOffset + 12 <= waveBuffer.length) {
      byteRate = waveBuffer.readUInt32LE(chunkDataOffset + 8);
    }

    const paddedChunkSize = chunkSize + (chunkSize % 2);
    chunkOffset += 8 + paddedChunkSize;
    if (byteRate > 0) {
      offset = chunkOffset;
      break;
    }
  }

  while (offset + 8 <= waveBuffer.length) {
    const chunkId = waveBuffer.subarray(offset, offset + 4).toString("ascii");
    const chunkSize = waveBuffer.readUInt32LE(offset + 4);
    if (chunkId === "data") {
      dataSize = chunkSize;
      break;
    }

    offset += 8 + chunkSize + (chunkSize % 2);
  }

  if (byteRate <= 0 || dataSize <= 0) {
    return 0;
  }

  return Math.round((dataSize / byteRate) * 1000);
};
