export interface LayerDef {
  id: string;
  src: string;
  zIndex: number;
  tracksEye?: boolean;
  /** Position & size as percentages of the viewport (0–100) */
  left: number;
  top: number;
  width: number;
  height: number;
  /** Optional opacity (0–1). Defaults to 1. */
  opacity?: number;
}

// Neutral vector artwork for the public source snapshot.
function svg(viewBox: string, content: string): string {
  const markup = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="' + viewBox + '">' + content + '</svg>';
  return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(markup);
}

const face = svg("0 0 100 100", [
  '<path fill="#fff4df" stroke="#422d36" stroke-width="3" d="M50 11c24 0 42 15 42 36S75 81 54 81H43L23 92l3-16C15 70 8 60 8 47 8 26 26 11 50 11Z"/>',
  '<rect x="18" y="25" width="64" height="43" rx="20" fill="#422d36"/>',
  '<path stroke="#f58c69" stroke-width="3" stroke-linecap="round" d="M26 54h6m36 0h6"/>'
].join(""));
const eye = svg("0 0 7 11", '<rect width="7" height="11" rx="3.5" fill="#ffedc9"/>');
const mouth = svg("0 0 12 8", '<rect width="12" height="8" rx="4" fill="#ff996a"/>');

export const CHARACTER_LAYERS: LayerDef[] = [
  { id: "base", src: face, zIndex: 0, left: 0, top: 0, width: 100, height: 100 },
  { id: "eye-left", src: eye, zIndex: 1, left: 33, top: 37, width: 7, height: 11, tracksEye: true },
  { id: "eye-right", src: eye, zIndex: 1, left: 60, top: 37, width: 7, height: 11, tracksEye: true },
  { id: "mouth", src: mouth, zIndex: 1, left: 44, top: 52, width: 12, height: 8 }
];
