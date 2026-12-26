const COOLDOWN_MS = 5 * 60 * 1000;

export interface CaptureBlockedPayload {
  appName: string;
  timestamp: number;
}

export interface CaptureBubbleController {
  handleBlocked(payload: CaptureBlockedPayload): string | null;
}

export const createCaptureBubbleController = (): CaptureBubbleController => {
  const lastShown = new Map<string, number>();

  return {
    handleBlocked(payload) {
      const key = payload.appName.toLowerCase();
      const now = Date.now();
      const previous = lastShown.get(key);

      if (previous !== undefined && now - previous < COOLDOWN_MS) {
        return null;
      }

      lastShown.set(key, now);
      return `${payload.appName} 不在白名单里，就不偷看了~`;
    }
  };
};
