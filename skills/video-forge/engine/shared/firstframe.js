// First-frame check, shared by flat2d and three3d. Scenes are hard cuts: when every part of a scene
// enters from nothing, the cut shows the bare background (and the next caption) for the frames the
// entrances take. The stages measure how much picture ("ink") a scene shows at each fit state and
// refuse a scene whose first frame shows less than FIRST_FRAME_MIN_SHARE of its fullest state.
// Pure: no DOM, no THREE.

// Engine default, not a spec knob (listed in engine/README.md).
export const FIRST_FRAME_MIN_SHARE = 0.25;

// States (scene progress) the stages measure ink at; the first is the frame the cut shows.
export const INK_STATES = [0, 0.15, 0.3, 0.5, 0.7, 0.85, 1];

// Area of box {x, y, width, height} inside view {x, y, width, height}.
export function clipArea(b, view) {
  const w = Math.min(b.x + b.width, view.x + view.width) - Math.max(b.x, view.x);
  const h = Math.min(b.y + b.height, view.y + view.height) - Math.max(b.y, view.y);
  return w > 0 && h > 0 ? w * h : 0;
}

// Share of the view (0..1) covered by the screen box of projected points [[x, y, z], ...] in
// normalized device coordinates (x, y, z in -1..1 inside the frustum). Points outside the depth range
// (behind the camera or past the far plane) are dropped; none left -> 0.
export function ndcArea(points) {
  const ok = points.filter(([, , z]) => z >= -1 && z <= 1);
  if (!ok.length) return 0;
  const xs = ok.map((p) => p[0]), ys = ok.map((p) => p[1]);
  const box = { x: Math.min(...xs), y: Math.min(...ys), width: Math.max(...xs) - Math.min(...xs), height: Math.max(...ys) - Math.min(...ys) };
  return clipArea(box, { x: -1, y: -1, width: 2, height: 2 }) / 4;
}

// inks[0] is the first frame's ink, the rest the other states. Share of the fullest state (1 when the
// scene draws nothing at all: an empty scene is not this check's business).
export function firstFrameShare(inks) {
  const most = Math.max(0, ...inks);
  return most > 0 ? Math.min(1, inks[0] / most) : 1;
}

// Whether the timeline cuts to scene ev somewhere after its start (the opening scene may build from nothing).
export function cutTo(tl, ev) {
  return (tl.scenes || []).some((s) => s.ev === ev && s.start > 0);
}

// null, or why scene ev's first frame is (nearly) empty.
export function firstFrameIssue(ev, inks, min = FIRST_FRAME_MIN_SHARE) {
  const s = firstFrameShare(inks);
  if (s >= min) return null;
  return `scene "${ev}": its first frame shows ${(s * 100).toFixed(1)} % of its picture (needs ${Math.round(min * 100)} %): `
    + 'every part enters from nothing, so the cut shows an empty stage; '
    + 'have part of the picture on screen at local 0 (start an entrance already under way, or leave a part standing)';
}

// What a stage does with the scenes the check found: throw (default), or, when the page runs with
// render.js --first-frame warn (the harness sets globalThis.__vfFirstFrame to "warn"), list them in
// globalThis.__vfFirstFrameAllowed and console.warn (never console.error: the harness counts that as a
// render error). Warn mode exists for regression runs of old hand-made scene code.
export function firstFrameRefuse(issues, g = globalThis) {
  if (g.__vfFirstFrame !== 'warn') throw new Error(`mount: ${issues.join('\n')}`);
  (g.__vfFirstFrameAllowed || (g.__vfFirstFrameAllowed = [])).push(...issues);
  console.warn(`first-frame (allowed): ${issues.join('\n')}`);
}
