import { useEffect, useRef, useState } from "react";

export interface CharacterAnimation {
  /** Iris offset in px for eye layers */
  eyeOffset: { x: number; y: number };
  /** Head tilt in degrees (Z-rotation based on cursor X) */
  headTiltDeg: number;
  /** Mouth Y-scale factor (opens wider when cursor is closer) */
  mouthScaleY: number;
}

const DEFAULT: CharacterAnimation = {
  eyeOffset: { x: 0, y: 0 },
  headTiltDeg: 0,
  mouthScaleY: 0.25,
};

// --- Eye tracking (from WE script: distanceScale=0.1, maxDistance=50) ---
// Scaled down for our ~280px viewport vs 2560px WE canvas
const EYE_MAX_OFFSET = 4;
const EYE_INFLUENCE = 0.08;

// --- Head tilt (from WE script: (cursorX - w/2) / w * 5) ---
const HEAD_TILT_MAX_DEG = 2;

// --- Mouth scale (from WE script: minY=0.25, maxY=1, ratio=0.075) ---
const MOUTH_MIN_Y = 0.25;
const MOUTH_MAX_Y = 1.0;
const MOUTH_RATIO = 0.003;

export function useEyeTracking(
  stageRef: React.RefObject<HTMLElement | null>,
): CharacterAnimation {
  const [anim, setAnim] = useState<CharacterAnimation>(DEFAULT);
  const rafId = useRef(0);

  useEffect(() => {
    const onMouseMove = (e: MouseEvent) => {
      cancelAnimationFrame(rafId.current);
      rafId.current = requestAnimationFrame(() => {
        const stage = stageRef.current;
        if (!stage) return;

        const rect = stage.getBoundingClientRect();
        const centerX = rect.left + rect.width / 2;
        // Eyes are roughly at 60% from top of the viewport
        const eyeCenterY = rect.top + rect.height * 0.6;

        // Use clientX/Y (window-relative) to match getBoundingClientRect
        const mx = e.clientX;
        const my = e.clientY;

        // --- Eye offset ---
        const edx = (mx - centerX) * EYE_INFLUENCE;
        const edy = (my - eyeCenterY) * EYE_INFLUENCE;
        const eDist = Math.sqrt(edx * edx + edy * edy);
        let eyeOffset = { x: 0, y: 0 };
        if (eDist > 0.3) {
          const clamped = Math.min(EYE_MAX_OFFSET, eDist);
          eyeOffset = {
            x: (edx / eDist) * clamped,
            y: (edy / eDist) * clamped,
          };
        }

        // --- Head tilt ---
        const windowW = window.innerWidth || 300;
        const headTiltDeg = ((mx - centerX) / windowW) * HEAD_TILT_MAX_DEG * 2;
        const clampedTilt = Math.max(-HEAD_TILT_MAX_DEG, Math.min(HEAD_TILT_MAX_DEG, headTiltDeg));

        // --- Mouth scale ---
        // Mouth is roughly at 83% from top
        const mouthCenterY = rect.top + rect.height * 0.83;
        const mdx = mx - centerX;
        const mdy = my - mouthCenterY;
        const mDist = Math.sqrt(mdx * mdx + mdy * mdy);
        const mouthScaleY = MOUTH_MIN_Y + Math.min(mDist * MOUTH_RATIO, MOUTH_MAX_Y);

        setAnim({ eyeOffset, headTiltDeg: clampedTilt, mouthScaleY });
      });
    };

    document.addEventListener("mousemove", onMouseMove);
    return () => {
      document.removeEventListener("mousemove", onMouseMove);
      cancelAnimationFrame(rafId.current);
    };
  }, [stageRef]);

  return anim;
}
