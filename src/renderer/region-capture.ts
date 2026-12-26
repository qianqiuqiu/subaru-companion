import type {
  RegionCaptureOverlayConfig,
  RegionSelectionResult
} from "../shared/regionCapture.js";

declare global {
  interface Window {
    regionCapture: {
      config: RegionCaptureOverlayConfig;
      submit(selection: RegionSelectionResult): void;
      cancel(): void;
    };
  }
}

const clampToDisplay = (
  selection: RegionSelectionResult,
  display: RegionCaptureOverlayConfig["displays"][number]
): RegionSelectionResult => {
  const left = Math.max(selection.x, display.bounds.x);
  const top = Math.max(selection.y, display.bounds.y);
  const right = Math.min(selection.x + selection.width, display.bounds.x + display.bounds.width);
  const bottom = Math.min(selection.y + selection.height, display.bounds.y + display.bounds.height);

  return {
    displayId: selection.displayId,
    x: left,
    y: top,
    width: Math.max(1, right - left),
    height: Math.max(1, bottom - top)
  };
};

window.addEventListener("DOMContentLoaded", () => {
  const selectionElement = document.querySelector<HTMLElement>("#selection");
  const displays = window.regionCapture.config.displays;
  let anchorPoint: {
    x: number;
    y: number;
    displayId: string;
  } | undefined;

  if (!selectionElement) {
    return;
  }

  const findDisplay = (x: number, y: number) =>
    displays.find((display) =>
      x >= display.bounds.x &&
      y >= display.bounds.y &&
      x < display.bounds.x + display.bounds.width &&
      y < display.bounds.y + display.bounds.height
    );

  const updateSelectionBox = (selection: RegionSelectionResult): void => {
    selectionElement.style.display = "block";
    selectionElement.style.left = `${selection.x}px`;
    selectionElement.style.top = `${selection.y}px`;
    selectionElement.style.width = `${selection.width}px`;
    selectionElement.style.height = `${selection.height}px`;
  };

  window.addEventListener("pointerdown", (event) => {
    const display = findDisplay(event.screenX, event.screenY);
    if (!display) {
      return;
    }

    anchorPoint = {
      x: event.screenX,
      y: event.screenY,
      displayId: display.id
    };
    updateSelectionBox({
      displayId: display.id,
      x: event.screenX,
      y: event.screenY,
      width: 1,
      height: 1
    });
  });

  window.addEventListener("pointermove", (event) => {
    if (!anchorPoint) {
      return;
    }
    const activeAnchor = anchorPoint;
    const activeDisplay = displays.find((display) => display.id === activeAnchor.displayId);
    if (!activeDisplay) {
      return;
    }

    const selection = clampToDisplay({
      displayId: activeAnchor.displayId,
      x: Math.min(activeAnchor.x, event.screenX),
      y: Math.min(activeAnchor.y, event.screenY),
      width: Math.abs(event.screenX - activeAnchor.x),
      height: Math.abs(event.screenY - activeAnchor.y)
    }, activeDisplay);

    updateSelectionBox(selection);
  });

  window.addEventListener("pointerup", (event) => {
    if (!anchorPoint) {
      return;
    }
    const activeAnchor = anchorPoint;

    const display = displays.find((item) => item.id === activeAnchor.displayId);
    if (!display) {
      window.regionCapture.cancel();
      return;
    }

    const selection = clampToDisplay({
      displayId: activeAnchor.displayId,
      x: Math.min(activeAnchor.x, event.screenX),
      y: Math.min(activeAnchor.y, event.screenY),
      width: Math.abs(event.screenX - activeAnchor.x),
      height: Math.abs(event.screenY - activeAnchor.y)
    }, display);

    anchorPoint = undefined;
    if (selection.width < 4 || selection.height < 4) {
      window.regionCapture.cancel();
      return;
    }

    window.regionCapture.submit(selection);
  });

  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      window.regionCapture.cancel();
    }
  });
});
