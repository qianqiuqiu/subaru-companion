export type BufferGateState = "filling" | "playing" | "rebuffering" | "done";

const INITIAL_BUFFER_CHUNKS = 2;
const REBUFFER_CHUNKS = 2;

export interface DrainResult<T> {
  shouldDrain: boolean;
  chunks: T[];
}

export interface BufferGate<T> {
  enqueue(chunk: T): DrainResult<T>;
  notifyBufferExhausted(): void;
  finish(): DrainResult<T>;
  reset(): void;
  getState(): BufferGateState;
}

export function createBufferGate<T>(): BufferGate<T> {
  let state: BufferGateState = "filling";
  let queue: T[] = [];

  function enqueue(chunk: T): DrainResult<T> {
    if (state === "done") {
      return { shouldDrain: false, chunks: [] };
    }

    queue.push(chunk);

    if (state === "filling") {
      if (queue.length >= INITIAL_BUFFER_CHUNKS) {
        state = "playing";
        const drained = queue.splice(0);
        return { shouldDrain: true, chunks: drained };
      }
      return { shouldDrain: false, chunks: [] };
    }

    if (state === "rebuffering") {
      if (queue.length >= REBUFFER_CHUNKS) {
        state = "playing";
        const drained = queue.splice(0);
        return { shouldDrain: true, chunks: drained };
      }
      return { shouldDrain: false, chunks: [] };
    }

    // state === "playing": drain immediately
    const drained = queue.splice(0);
    return { shouldDrain: true, chunks: drained };
  }

  function notifyBufferExhausted(): void {
    if (state === "playing") {
      state = "rebuffering";
    }
  }

  function finish(): DrainResult<T> {
    const remaining = queue.splice(0);
    state = "done";
    return { shouldDrain: remaining.length > 0, chunks: remaining };
  }

  function reset(): void {
    state = "filling";
    queue = [];
  }

  function getState(): BufferGateState {
    return state;
  }

  return { enqueue, notifyBufferExhausted, finish, reset, getState };
}
