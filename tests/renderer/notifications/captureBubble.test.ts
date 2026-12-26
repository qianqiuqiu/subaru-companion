import { beforeEach, describe, expect, it, vi } from "vitest";

import { createCaptureBubbleController } from "../../../src/renderer/notifications/captureBubble";

describe("captureBubbleController", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  it("returns bubble text for a new app", () => {
    const controller = createCaptureBubbleController();
    const result = controller.handleBlocked({ appName: "BankApp", timestamp: Date.now() });
    expect(result).toBe("BankApp 不在白名单里，就不偷看了~");
  });

  it("suppresses duplicate app within 5 minutes", () => {
    const controller = createCaptureBubbleController();
    controller.handleBlocked({ appName: "BankApp", timestamp: Date.now() });

    vi.advanceTimersByTime(2 * 60 * 1000);
    const result = controller.handleBlocked({ appName: "BankApp", timestamp: Date.now() });
    expect(result).toBeNull();
  });

  it("shows bubble again after 5 minutes", () => {
    const controller = createCaptureBubbleController();
    controller.handleBlocked({ appName: "BankApp", timestamp: Date.now() });

    vi.advanceTimersByTime(5 * 60 * 1000 + 1);
    const result = controller.handleBlocked({ appName: "BankApp", timestamp: Date.now() });
    expect(result).toBe("BankApp 不在白名单里，就不偷看了~");
  });

  it("does not suppress different apps", () => {
    const controller = createCaptureBubbleController();
    controller.handleBlocked({ appName: "BankApp", timestamp: Date.now() });
    const result = controller.handleBlocked({ appName: "SecretApp", timestamp: Date.now() });
    expect(result).toBe("SecretApp 不在白名单里，就不偷看了~");
  });
});
