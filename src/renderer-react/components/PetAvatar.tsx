import { useRef, useCallback, useEffect } from "react";
import { CHARACTER_LAYERS } from "./expressionMap";
import type { InteractionState, MoodTag } from "../../shared/contracts";
import type { CharacterAnimation } from "./useEyeTracking";

const DRAG_THRESHOLD = 3;

interface PetAvatarProps {
  state: InteractionState;
  mood: MoodTag;
  anim: CharacterAnimation;
  onClick?: () => void;
  onContextMenu?: (e: React.MouseEvent) => void;
  moveWindow?: (x: number, y: number) => void;
}

export function PetAvatar({ state, mood, anim, onClick, onContextMenu, moveWindow }: PetAvatarProps) {
  const { eyeOffset, headTiltDeg, mouthScaleY } = anim;

  const draggingRef = useRef(false);
  const didDragRef = useRef(false);
  const offsetRef = useRef({ x: 0, y: 0 });
  const startPosRef = useRef({ x: 0, y: 0 });

  const handleMouseDown = useCallback((e: React.MouseEvent) => {
    if (e.button !== 0) return; // left button only
    draggingRef.current = true;
    didDragRef.current = false;
    offsetRef.current = {
      x: e.screenX - window.screenX,
      y: e.screenY - window.screenY,
    };
    startPosRef.current = { x: e.screenX, y: e.screenY };
  }, []);

  useEffect(() => {
    const handleMouseMove = (e: MouseEvent) => {
      if (!draggingRef.current) return;
      const dx = e.screenX - startPosRef.current.x;
      const dy = e.screenY - startPosRef.current.y;
      if (!didDragRef.current && Math.abs(dx) + Math.abs(dy) < DRAG_THRESHOLD) return;
      didDragRef.current = true;
      const newX = e.screenX - offsetRef.current.x;
      const newY = e.screenY - offsetRef.current.y;
      moveWindow?.(newX, newY);
    };

    const handleMouseUp = () => {
      draggingRef.current = false;
    };

    document.addEventListener("mousemove", handleMouseMove);
    document.addEventListener("mouseup", handleMouseUp);
    return () => {
      document.removeEventListener("mousemove", handleMouseMove);
      document.removeEventListener("mouseup", handleMouseUp);
    };
  }, [moveWindow]);

  const handleClick = useCallback(() => {
    if (didDragRef.current) return; // suppress click after drag
    onClick?.();
  }, [onClick]);

  const handleKeyDown = useCallback((e: React.KeyboardEvent) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    e.preventDefault();
    onClick?.();
  }, [onClick]);

  return (
    <div
      className="character-stage"
      role="button"
      aria-label="安和昴桌宠"
      tabIndex={0}
      data-state={state}
      data-mood={mood}
      onClick={handleClick}
      onMouseDown={handleMouseDown}
      onKeyDown={handleKeyDown}
      onContextMenu={onContextMenu}
    >
      <div className="character-aura" aria-hidden="true" />
      <div className="character-shadow" aria-hidden="true" />
      <div className="character-interaction" aria-hidden="true">
        <div className="character-breath">
          <div
            className="character-pose"
            style={{
              transform: `rotate(${headTiltDeg}deg)`,
              transformOrigin: "center 40%",
            }}
          >
            <div className="character-crop">
              {CHARACTER_LAYERS.map((layer) => {
                let transform: string | undefined;
                if (layer.tracksEye) {
                  transform = `translate(${eyeOffset.x}px, ${eyeOffset.y}px)`;
                } else if (layer.id === "mouth") {
                  transform = `scaleY(${mouthScaleY})`;
                }

                return (
                  <img
                    key={layer.id}
                    className="character-layer"
                    src={layer.src}
                    alt=""
                    draggable={false}
                    style={{
                      zIndex: layer.zIndex,
                      left: `${layer.left}%`,
                      top: `${layer.top}%`,
                      width: `${layer.width}%`,
                      height: `${layer.height}%`,
                      opacity: layer.opacity,
                      transform,
                    }}
                  />
                );
              })}
            </div>
          </div>
        </div>
      </div>
      <div className={`status-dot ${state}`} />
    </div>
  );
}
