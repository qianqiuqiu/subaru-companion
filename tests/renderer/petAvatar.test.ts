import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, test } from "vitest";

const readSource = (path: string) => readFileSync(resolve(path), "utf8");

describe("PetAvatar", () => {
  test("renders Awa Subaru as a layered desktop pet with presence elements", () => {
    const source = readSource("src/renderer-react/components/PetAvatar.tsx");
    const styles = readSource("src/renderer-react/main-window/app.css");

    expect(source).toContain('aria-label="安和昴桌宠"');
    expect(source).toContain("data-state={state}");
    expect(source).toContain("data-mood={mood}");
    expect(source).toContain('className="character-aura"');
    expect(source).toContain('className="character-shadow"');
    expect(source).toContain('className="character-interaction"');
    expect(source).toContain('className="character-breath"');
    expect(source).toContain('className="character-pose"');
    expect(source).toContain("CHARACTER_LAYERS.map");
    expect(styles).toContain(".character-shadow");
  });

  test("keeps cursor-driven head tilt separate from stage motion", () => {
    const source = readSource("src/renderer-react/components/PetAvatar.tsx");
    const stageStart = source.indexOf('className="character-stage"');
    const poseStart = source.indexOf('className="character-pose"');
    const stageBlock = source.slice(stageStart, poseStart);

    expect(stageBlock).not.toContain("transform:");
    expect(source).toContain("rotate(${headTiltDeg}deg)");
  });
});
