// Motion vocabulary of the flat2d family. The math is pure (no clock): every value is a function
// of time or progress, so a frame depends only on t.
//
//   entrance kinds   fade | pop | slide | draw      enter(kind, u, opts) -> { opacity, dx, dy, scale, draw }
//   idle kinds       bob | sway | pulse | spin | drift | blink
//                    idleAt(kind, t, { amp, period, phase }) -> { dx, dy, rot, scale, opacity }
//   beat             beatDy from shared/captions.js (one bump per caption change)
//   stage knobs      rhythmExtras(spec), punchScale(since, punch), introTime(t, still, start, end)
//
// idle(el, kind, opts) registers an element; the stage puts the idle transform on an inner group
// of that element every frame, so it never fights the transform the scene code gives the element.
import { clamp, sm, eo, bo, pr } from '../shared/ease.js';
import { NS } from '../shared/svg.js';
export { beatDy } from '../shared/captions.js';

export const ENTER_KINDS = ['fade', 'pop', 'slide', 'draw'];
export const IDLE_KINDS = ['bob', 'sway', 'pulse', 'spin', 'drift', 'blink'];

// Entrance state at progress u (0..1). opts.dist: slide distance in px, opts.from: 'l'|'r'|'u'|'d'.
export function enter(kind, u, { dist = 160, from = 'l' } = {}) {
  u = clamp(u);
  const s = { opacity: 1, dx: 0, dy: 0, scale: 1, draw: 1 };
  if (kind === 'fade') s.opacity = sm(u);
  else if (kind === 'pop') { s.scale = bo(u); s.opacity = clamp(u * 4); }
  else if (kind === 'slide') {
    const k = (1 - eo(u)) * dist;
    if (k) { if (from === 'l') s.dx = -k; else if (from === 'r') s.dx = k; else if (from === 'u') s.dy = -k; else s.dy = k; }
    s.opacity = clamp(u * 3);
  } else if (kind === 'draw') s.draw = eo(u);
  else throw new Error(`unknown entrance kind "${kind}" (use ${ENTER_KINDS.join('|')})`);
  return s;
}

// Transform text for an entrance state, scaled about (cx, cy).
export function enterTransform(s, cx = 0, cy = 0) {
  const parts = [];
  if (s.dx || s.dy) parts.push(`translate(${s.dx.toFixed(2)} ${s.dy.toFixed(2)})`);
  if (s.scale !== 1) parts.push(`translate(${cx} ${cy}) scale(${Math.max(0, s.scale).toFixed(4)}) translate(${-cx} ${-cy})`);
  return parts.join(' ');
}

// Repeating motion at t seconds. amp is in px for bob and drift; sway turns amp px into degrees
// (1 px ~ 1 degree), pulse into scale (1 px ~ 1 %), spin turns once per period, blink dips the opacity once a period.
export function idleAt(kind, t, { amp = 3, period = 2.4, phase = 0 } = {}) {
  const v = { dx: 0, dy: 0, rot: 0, scale: 1, opacity: 1 };
  const w = (2 * Math.PI * (t / period + phase));
  if (kind === 'bob') v.dy = -amp * Math.sin(w);
  else if (kind === 'sway') v.rot = amp * Math.sin(w);
  else if (kind === 'pulse') v.scale = 1 + 0.01 * amp * Math.sin(w);
  else if (kind === 'spin') v.rot = 360 * (t / period + phase);
  else if (kind === 'drift') { v.dx = amp * Math.sin(w); v.dy = -0.5 * amp * Math.sin(2 * w); }
  else if (kind === 'blink') {
    const f = ((t / period + phase) % 1 + 1) % 1;          // the last 12 % of each cycle is the blink
    v.opacity = f < 0.88 ? 1 : 0.35 + 0.65 * Math.abs(Math.cos(Math.PI * (f - 0.88) / 0.12));
  } else throw new Error(`unknown idle kind "${kind}" (use ${IDLE_KINDS.join('|')})`);
  return v;
}

// How strongly idle motion shows at scene progress `local` (rhythm.knobs.idle.scope):
// none -> 0; all -> 1; moving -> 1 in the moving share, easing to 0 by its end, 0 after (fully still).
export function idleWeight(scope, local, move) {
  if (scope === 'none') return 0;
  if (scope === 'all') return 1;
  if (scope === 'moving') return 1 - sm(pr(local, 0.7 * move, move));
  throw new Error(`unknown idle scope "${scope}" (use none|moving|all)`);
}

// Time for kinds that accumulate (spin): the integral of idleWeight over the scene, in seconds,
// so a spinning part slows down and stops instead of snapping back.
export function idleTime(scope, local, sceneLen, move) {
  if (scope === 'none') return 0;
  if (scope === 'all') return local * sceneLen;
  const a = 0.7 * move, b = move;
  if (local <= a) return local * sceneLen;
  const x = clamp((local - a) / (b - a));
  // integral of (1 - smoothstep) over 0..x is x - x^3 + x^4 / 2
  return (a + (b - a) * (x - x * x * x + x * x * x * x / 2)) * sceneLen;
}

// Transform text for an idle value about (cx, cy), weighted by w (0..1).
export function idleTransform(v, w = 1, cx = 0, cy = 0) {
  if (w <= 0) return '';
  const dx = v.dx * w, dy = v.dy * w, sc = 1 + (v.scale - 1) * w, rot = v.rot * w;
  const parts = [];
  if (dx || dy) parts.push(`translate(${dx.toFixed(2)} ${dy.toFixed(2)})`);
  if (rot) parts.push(`rotate(${rot.toFixed(3)} ${cx} ${cy})`);
  if (sc !== 1) parts.push(`translate(${cx} ${cy}) scale(${sc.toFixed(5)}) translate(${-cx} ${-cy})`);
  return parts.join(' ');
}

// The box an idle motion can reach at its largest amplitude, in the element's own units (pure).
// box {x, y, width, height}; amp in px (the same scale idleAt uses); cx, cy: pivot.
// The stage adds it to the fit union so idle motion stays inside the fit box (sway is sampled at -amp, 0, +amp).
export function idleExtent(kind, box, { amp = 0, cx = 0, cy = 0 } = {}) {
  const { x, y, width: w, height: h } = box;
  const corners = [[x, y], [x + w, y], [x, y + h], [x + w, y + h]];
  const around = (pts) => {
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    const x0 = Math.min(...xs), y0 = Math.min(...ys);
    return { x: x0, y: y0, width: Math.max(...xs) - x0, height: Math.max(...ys) - y0 };
  };
  const a = Math.abs(amp);
  if (kind === 'blink') return { x, y, width: w, height: h };
  if (kind === 'bob') return { x, y: y - a, width: w, height: h + 2 * a };
  if (kind === 'drift') return { x: x - a, y: y - a / 2, width: w + 2 * a, height: h + a };
  if (kind === 'pulse') {
    const pts = [];
    for (const k of [1 - 0.01 * a, 1, 1 + 0.01 * a]) for (const [px, py] of corners) pts.push([cx + (px - cx) * k, cy + (py - cy) * k]);
    return around(pts);
  }
  if (kind === 'spin') {
    const r = Math.max(...corners.map(([px, py]) => Math.hypot(px - cx, py - cy)));
    return { x: cx - r, y: cy - r, width: 2 * r, height: 2 * r };
  }
  if (kind === 'sway') {
    const pts = [];
    for (const deg of [-a, -a / 2, 0, a / 2, a]) {
      const c = Math.cos((deg * Math.PI) / 180), s = Math.sin((deg * Math.PI) / 180);
      for (const [px, py] of corners) pts.push([cx + (px - cx) * c - (py - cy) * s, cy + (px - cx) * s + (py - cy) * c]);
    }
    return around(pts);
  }
  throw new Error(`unknown idle kind "${kind}" (use ${IDLE_KINDS.join('|')})`);
}

// ---- registry (DOM) --------------------------------------------------------------------------
const REG = [];

// Register el for idle motion. A <g> gets an inner group holding its children (or the one a part
// already made, el.__idleInner); any other element is wrapped in a group in place.
// opts: { amp, period, phase } as multiples of rhythm.knobs.idle (amp 1 = amp_px, period 1 = period_s),
//       cx, cy: pivot for sway/spin/pulse in the element's own units.
export function idle(el, kind, opts = {}) {
  if (!IDLE_KINDS.includes(kind)) throw new Error(`unknown idle kind "${kind}" (use ${IDLE_KINDS.join('|')})`);
  let inner = el.__idleInner;
  if (!inner) {
    inner = document.createElementNS(NS, 'g');
    inner.setAttribute('data-idle', kind);
    if (el.tagName === 'g') {
      while (el.firstChild) inner.appendChild(el.firstChild);
      el.appendChild(inner);
    } else {
      el.parentNode.insertBefore(inner, el);
      inner.appendChild(el);
    }
    el.__idleInner = inner;
  }
  const item = { el, inner, kind, amp: opts.amp ?? 1, period: opts.period ?? 1, phase: opts.phase ?? 0,
                 cx: opts.cx ?? 0, cy: opts.cy ?? 0 };
  REG.push(item);
  return item;
}

export const idleItems = () => REG.slice();

// Put the idle transform of every item on its inner group. cfg: { amp_px, period_s, scope, move },
// tScene: seconds since the scene start, local: scene progress, sceneLen: scene length in seconds.
export function applyIdle(items, tScene, local, sceneLen, cfg) {
  const w = idleWeight(cfg.scope, local, cfg.move);
  const te = idleTime(cfg.scope, local, sceneLen, cfg.move);
  for (const it of items) {
    const p = { amp: it.amp * cfg.amp_px, period: it.period * cfg.period_s, phase: it.phase };
    const v = idleAt(it.kind, it.kind === 'spin' ? te : tScene, p);
    const tf = idleTransform(v, it.kind === 'spin' ? 1 : w, it.cx, it.cy);
    if (tf) it.inner.setAttribute('transform', tf); else it.inner.removeAttribute('transform');
    const op = it.kind === 'blink' ? 1 - (1 - v.opacity) * w : 1;
    if (op < 1) it.inner.setAttribute('opacity', op.toFixed(3)); else it.inner.removeAttribute('opacity');
  }
}

// ---- stage-level rhythm knobs (work on any scene code, the stage applies them) -------------------
// rhythm.knobs.punch {scale, dur_s}: one quick zoom of the whole art at each scene cut (not at 0):
//   the art starts at 1 + scale and settles to 1 over dur_s (ease-out). scale 0 turns it off.
// rhythm.knobs.intro_still_s: the opening holds still for its first seconds: before still_s the
//   art shows the picture it reaches at still_s (no beat, no idle), then plays on from there.
// Both keys are optional; a spec without them renders as before (EXTRA_DEFAULTS).
export const EXTRA_DEFAULTS = Object.freeze({ punch: Object.freeze({ scale: 0, dur_s: 0.4 }), intro_still_s: 0 });

// The stage-level knobs of a spec ({ has, get }), defaults filled in.
export function rhythmExtras(spec) {
  const opt = (p, d) => (spec && spec.has(p) ? spec.get(p) : d);
  const punch = { scale: opt('/rhythm/knobs/punch/scale', EXTRA_DEFAULTS.punch.scale),
                  dur_s: opt('/rhythm/knobs/punch/dur_s', EXTRA_DEFAULTS.punch.dur_s) };
  return { punch, intro_still_s: opt('/rhythm/knobs/intro_still_s', EXTRA_DEFAULTS.intro_still_s) };
}

// Scale of the cut punch `since` seconds after a cut (1 when off, before the cut or after dur_s).
export function punchScale(since, punch) {
  if (!punch || !punch.scale || !(punch.dur_s > 0) || !(since >= 0) || since >= punch.dur_s) return 1;
  return 1 + punch.scale * (1 - eo(since / punch.dur_s));
}

// Art time at real time t for a scene starting at `start` and ending at `end`: in the opening scene
// (start 0) the time before still_s is held at still_s (kept inside the scene); elsewhere t.
export function introTime(t, still, start, end) {
  if (!(still > 0) || start > 0 || t >= still) return t;
  return Math.max(t, Math.min(still, end - 1e-3));
}

// Draw-on for paths: sets stroke-dasharray/offset attributes so u = 0 hides and u = 1 shows the stroke.
export function drawOn(el, u) {
  const els = el.tagName === 'path' ? [el] : [...el.querySelectorAll('path')];
  for (const p of els) {
    const len = p.__len || (p.__len = p.getTotalLength());
    p.setAttribute('stroke-dasharray', `${len.toFixed(1)} ${len.toFixed(1)}`);
    p.setAttribute('stroke-dashoffset', (len * (1 - clamp(u))).toFixed(1));
  }
}
