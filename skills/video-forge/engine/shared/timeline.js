// Pure timeline and frame math. Imported by the page (host.js) and by Node (render.js, tests).

// Index of the scene that shows at time t: the first scene with t < end; past the end, the last one.
// With fps, the cut lands on the frame nearest the scene end: a scene whose end is less than half a
// frame after t is over (scene times are rounded to 4 decimals, so 24.6667 sits a hair after frame
// 740 = 24.66666.. at 30 fps, which would otherwise still show the old scene).
export function sceneIndex(scenes, t, fps = 0) {
  if (!scenes || !scenes.length) return -1;
  const tol = fps > 0 ? 0.5 / fps : 0;
  const i = scenes.findIndex((s) => s.end - t > tol);
  return i < 0 ? scenes.length - 1 : i;
}

// Progress 0..1 through a scene.
export function localProgress(scene, t) {
  if (!scene) return 0;
  const u = (t - scene.start) / Math.max(0.001, scene.end - scene.start);
  return Math.min(1, Math.max(0, u));
}

// Timeline length in seconds: tl.duration, else the end of the last scene.
export function timelineDuration(tl) {
  if (tl && typeof tl.duration === 'number') return tl.duration;
  const s = (tl && tl.scenes) || [];
  return s.length ? s[s.length - 1].end : 0;
}

// Frame numbers [first, last) to render for --from/--to (seconds) on a timeline of `duration`.
export function frameRange(duration, fps, from = null, to = null) {
  const total = Math.round(duration * fps);
  const f0 = from == null ? 0 : Math.max(0, Math.min(total, Math.round(from * fps)));
  const f1 = to == null ? total : Math.max(f0, Math.min(total, Math.round(to * fps)));
  return [f0, f1];
}

// "1080x1920@30" -> { w: 1080, h: 1920, fps: 30 }; null when malformed.
export function parseCanvas(s) {
  const m = /^(\d+)x(\d+)@(\d+(?:\.\d+)?)$/.exec(String(s || '').trim());
  if (!m) return null;
  const c = { w: Number(m[1]), h: Number(m[2]), fps: Number(m[3]) };
  return c.w > 0 && c.h > 0 && c.fps > 0 ? c : null;
}

// "1,3.5,5" -> [1, 3.5, 5]; null when any item is not a non-negative number.
export function parseTimes(s) {
  const parts = String(s || '').split(',').map((x) => x.trim()).filter(Boolean);
  if (!parts.length) return null;
  const out = parts.map(Number);
  return out.every((x) => Number.isFinite(x) && x >= 0) ? out : null;
}

// Small seeded generator (mulberry32) for the page's Math.random.
export function seededRandom(seed) {
  let a = seed >>> 0;
  return function random() {
    a = (a + 0x6D2B79F5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// chip lines: the scene code's opts.chip, else the timeline's chipLines, else its title (array, or 'a|b'), else blank
export function chipLines(tl = {}, opts = {}) {
  let c = opts.chip || tl.chipLines || tl.title;
  if (typeof c === 'string') c = c.split(/\||\n/);
  if (!Array.isArray(c)) c = [];
  return [c[0] || '', c[1] || ''];
}
