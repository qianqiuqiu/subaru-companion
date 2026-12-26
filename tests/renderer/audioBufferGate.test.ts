// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import {
  createBufferGate,
  type BufferGateState
} from "../../src/renderer/audioBufferGate";

describe("audioBufferGate", () => {
  it("starts in filling state", () => {
    const gate = createBufferGate();
    expect(gate.getState()).toBe("filling");
  });

  it("transitions to playing after INITIAL_BUFFER_CHUNKS enqueues", () => {
    const gate = createBufferGate();
    const result1 = gate.enqueue("chunk1");
    expect(result1.shouldDrain).toBe(false);
    const result2 = gate.enqueue("chunk2");
    expect(result2.shouldDrain).toBe(true);
    expect(result2.chunks).toEqual(["chunk1", "chunk2"]);
    expect(gate.getState()).toBe("playing");
  });

  it("drains immediately in playing state", () => {
    const gate = createBufferGate();
    gate.enqueue("a");
    gate.enqueue("b"); // -> playing
    const result = gate.enqueue("c");
    expect(result.shouldDrain).toBe(true);
    expect(result.chunks).toEqual(["c"]);
  });

  it("transitions to rebuffering when notified of buffer exhaustion", () => {
    const gate = createBufferGate();
    gate.enqueue("a");
    gate.enqueue("b"); // -> playing
    gate.notifyBufferExhausted();
    expect(gate.getState()).toBe("rebuffering");
  });

  it("recovers from rebuffering after threshold chunks", () => {
    const gate = createBufferGate();
    gate.enqueue("a");
    gate.enqueue("b"); // -> playing
    gate.notifyBufferExhausted(); // -> rebuffering
    const r1 = gate.enqueue("c");
    expect(r1.shouldDrain).toBe(false);
    const r2 = gate.enqueue("d");
    expect(r2.shouldDrain).toBe(true);
    expect(r2.chunks).toEqual(["c", "d"]);
    expect(gate.getState()).toBe("playing");
  });

  it("resets on cancel", () => {
    const gate = createBufferGate();
    gate.enqueue("a");
    gate.enqueue("b"); // -> playing
    gate.reset();
    expect(gate.getState()).toBe("filling");
  });

  it("flushes remaining chunks on finish", () => {
    const gate = createBufferGate();
    gate.enqueue("a"); // filling, only 1 chunk
    const result = gate.finish();
    expect(result.chunks).toEqual(["a"]);
    expect(gate.getState()).toBe("done");
  });
});
