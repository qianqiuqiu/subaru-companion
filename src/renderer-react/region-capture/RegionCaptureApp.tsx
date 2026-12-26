import React, { useCallback, useEffect, useRef, useState } from "react";

interface Display {
  id: string;
  bounds: { x: number; y: number; width: number; height: number };
}

interface Selection {
  x: number;
  y: number;
  width: number;
  height: number;
}

declare global {
  interface Window {
    regionCapture: {
      config: { displays: Display[] };
      submit(selection: { displayId: string; x: number; y: number; width: number; height: number }): void;
      cancel(): void;
    };
  }
}

function findDisplay(px: number, py: number, displays: Display[]): Display | null {
  for (const d of displays) {
    const { x, y, width, height } = d.bounds;
    if (px >= x && px < x + width && py >= y && py < y + height) {
      return d;
    }
  }
  return null;
}

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, value));
}

export const RegionCaptureApp: React.FC = () => {
  const [selection, setSelection] = useState<Selection | null>(null);
  const dragging = useRef(false);
  const anchorRef = useRef<{ x: number; y: number }>({ x: 0, y: 0 });
  const displayRef = useRef<Display | null>(null);

  const api = window.regionCapture;

  const handlePointerDown = useCallback(
    (e: React.PointerEvent) => {
      const display = findDisplay(e.screenX, e.screenY, api.config.displays);
      if (!display) return;

      displayRef.current = display;
      anchorRef.current = { x: e.clientX, y: e.clientY };
      dragging.current = true;
      setSelection({ x: e.clientX, y: e.clientY, width: 0, height: 0 });

      (e.target as HTMLElement).setPointerCapture(e.pointerId);
    },
    [api],
  );

  const handlePointerMove = useCallback(
    (e: React.PointerEvent) => {
      if (!dragging.current || !displayRef.current) return;

      const display = displayRef.current;
      const anchor = anchorRef.current;

      // Clamp current pointer position to the display bounds (in client/window coords).
      // The overlay window covers all displays; client coords map 1-1 to screen coords
      // offset by the window's own screen position. For a full-screen transparent overlay
      // that spans all monitors the simplest correct approach is to clamp in screen space
      // then convert back.
      const clampedScreenX = clamp(e.screenX, display.bounds.x, display.bounds.x + display.bounds.width);
      const clampedScreenY = clamp(e.screenY, display.bounds.y, display.bounds.y + display.bounds.height);

      // Delta between clamped screen position and the raw screen position tells us the
      // correction; apply same correction to clientX/Y.
      const cx = e.clientX + (clampedScreenX - e.screenX);
      const cy = e.clientY + (clampedScreenY - e.screenY);

      const x = Math.min(anchor.x, cx);
      const y = Math.min(anchor.y, cy);
      const width = Math.abs(cx - anchor.x);
      const height = Math.abs(cy - anchor.y);

      setSelection({ x, y, width, height });
    },
    [],
  );

  const handlePointerUp = useCallback(
    (_e: React.PointerEvent) => {
      if (!dragging.current) return;
      dragging.current = false;

      const sel = selection;
      const display = displayRef.current;
      if (!sel || !display || sel.width <= 4 || sel.height <= 4) {
        api.cancel();
        return;
      }

      // Convert client coords to screen coords for submission.
      // For the full-screen overlay window, window.screenX/Y give the offset.
      api.submit({
        displayId: display.id,
        x: Math.round(sel.x + window.screenX),
        y: Math.round(sel.y + window.screenY),
        width: Math.round(sel.width),
        height: Math.round(sel.height),
      });
    },
    [selection, api],
  );

  // Escape to cancel
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        api.cancel();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [api]);

  return (
    <div
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      style={{
        position: "fixed",
        inset: 0,
        background: "rgba(18, 20, 28, 0.25)",
        cursor: "crosshair",
        overflow: "hidden",
        userSelect: "none",
        WebkitUserSelect: "none",
      }}
    >
      {selection && selection.width > 0 && selection.height > 0 && (
        <div
          style={{
            position: "fixed",
            left: selection.x,
            top: selection.y,
            width: selection.width,
            height: selection.height,
            border: "2px solid rgba(255, 255, 255, 0.95)",
            background: "rgba(255, 255, 255, 0.16)",
            pointerEvents: "none",
            boxSizing: "border-box",
          }}
        />
      )}
    </div>
  );
};
