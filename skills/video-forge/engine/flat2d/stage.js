// Flat 2D stage. Same names and shapes as the hand runtime's stage.js, but every value comes from
// the spec (window.__FORGE__.spec); S is a view built from it with the hand runtime's keys.
//
//   import { stage, S, sv, g_, path, rect, circ, txt, clamp, sm, eo, pr, lerp } from '../runtime/stage.js';
//
//   export async function init(THREE, renderer, tl) {
//     const st = stage(tl, { chip: ['top line', ['left ', 'hi', ' right']] });
//     const L = {}, A = {};
//     { const p = st.layer(L, 'intro'); /* draw */ }
//     function anim(ev, local) { const p = eo(clamp(local / st.MOVE)); /* ... */ }
//     return st.mount(L, anim);
//   }
//
// The engine guards three traps: captions follow word times (tl.caps), the fit box is the union
// of seven states of each scene, and a scene group's transform is one attribute (fit + beat + zoom).
// mount() throws when an SVG element in a scene has a CSS transform.
import { currentSpec, hasPageSpec } from '../shared/spec.js';
import { createOverlay } from '../shared/overlay.js';
import { sv, g_ } from '../shared/svg.js';
import { applyIdle, idleItems, idleExtent, rhythmExtras, punchScale, introTime } from './motion.js';
import { firstFrameIssue, firstFrameRefuse, cutTo } from '../shared/firstframe.js';

export { sv, g_, path, rect, circ, txt } from '../shared/svg.js';
export { clamp, sm, eo, pr, lerp } from '../shared/ease.js';

// The hand runtime's S, read from a spec.
export function stageView(spec) {
  const g = spec.get;
  const t = g('/layout/knobs/title'), a = g('/layout/knobs/art'), c = g('/captions/knobs');
  return {
    W: spec.canvas.w, H: spec.canvas.h,
    chip: { x: t.x_px, y: t.y_px, w: t.w_px, h: t.h_px, r: t.r_px, bg: t.bg, fg: t.fg, hi: t.hi, size: t.size_px },
    art: { top: a.top_px, h: a.h_px, cx: a.cx_px, cy: a.cy_px, fitW: a.fit_w_px, fitH: a.fit_h_px },
    cap: { size: c.size_px, color: c.color, stroke: c.stroke_px, two: c.two_line_y_px.slice(), one: c.one_line_y_px },
    bg: g('/layout/knobs/background/colors').slice(),
    ink: g('/art/knobs/ink'), line: g('/art/knobs/line_px'),
    move: g('/rhythm/knobs/move_share'),
    beat: { dur: g('/rhythm/knobs/beat/dur_s'), amp: g('/rhythm/knobs/beat/amp_px') },
    endBeatLead: c.end_beat_lead_s,
  };
}

export const S = hasPageSpec() ? stageView(currentSpec()) : {};

// CSS background from layout.knobs.background.
export function backgroundCss(bg) {
  if (bg.kind === 'solid') return bg.colors[0];
  const stops = bg.colors.map((col, k) => {
    const s = bg.stops_share && bg.stops_share[k] != null ? bg.stops_share[k] : bg.colors.length > 1 ? k / (bg.colors.length - 1) : 0;
    return `${col} ${+(s * 100).toFixed(2)}%`;
  });
  return `linear-gradient(180deg, ${stops.join(', ')})`;
}

// Union of boxes ({x, y, width, height}); empty boxes are skipped. null when all are empty.
export function unionBox(boxes) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const b of boxes) {
    if (!b || (!b.width && !b.height)) continue;
    x0 = Math.min(x0, b.x); y0 = Math.min(y0, b.y);
    x1 = Math.max(x1, b.x + b.width); y1 = Math.max(y1, b.y + b.height);
  }
  return x0 === Infinity ? null : { x: x0, y: y0, width: x1 - x0, height: y1 - y0 };
}

// The fit transform that puts box in the middle of the art fit box (same numbers as the hand runtime).
export function fitTransform(box, art) {
  const w = box.width, h = box.height;
  const k = Math.min(art.fitH / h, art.fitW / w);
  return `translate(${(art.cx - (box.x + w / 2) * k).toFixed(1)} ${(art.cy - (box.y + h / 2) * k).toFixed(1)}) scale(${k.toFixed(4)})`;
}

export const FIT_STATES = [0, 0.15, 0.3, 0.5, 0.7, 0.85, 1];

// Fit union of one scene: run anim(u) at each state, add the box(es) measure(u) returns, then
// check(u) (it may throw). Pure apart from what the callbacks do; null when every box is empty.
export function collectFit(anim, measure, { states = FIT_STATES, check } = {}) {
  const boxes = [];
  for (const u of states) {
    anim(u);
    const b = measure(u);
    if (Array.isArray(b)) boxes.push(...b); else boxes.push(b);
    if (check) check(u);
  }
  return unionBox(boxes);
}

const MATRIX_RE = /^matrix\(([^)]*)\)$/;
const near = (a, b) => Math.abs(a - b) <= 1e-3 * Math.max(1, Math.abs(a), Math.abs(b));

// Why a computed style has a CSS transform that is not the element's transform attribute, or null (pure).
// cs: { transform, translate, rotate, scale } as getComputedStyle gives them; attr: the attribute's
// matrix [a, b, c, d, e, f] or null. The browser maps the transform attribute into the computed
// transform, so a computed matrix equal to the attribute's is fine; anything else comes from CSS.
export function cssTransformIssue(cs, attr) {
  for (const p of ['translate', 'rotate', 'scale']) {
    const v = cs[p];
    if (v && v !== 'none') return `CSS ${p}: ${v}`;
  }
  const t = cs.transform;
  if (!t || t === 'none') return null;
  const m = MATRIX_RE.exec(t);
  if (m && attr) {
    const n = m[1].split(',').map(Number);
    if (n.length === 6 && n.every((v, k) => near(v, attr[k]))) return null;
  }
  return `CSS transform: ${t}`;
}

// The transform attribute of e as one matrix [a, b, c, d, e, f], or null (does not change the element).
function attrMatrix(e) {
  const list = e.transform && e.transform.baseVal;
  if (!list || !list.numberOfItems) return null;
  let m = new DOMMatrix();
  for (let k = 0; k < list.numberOfItems; k++) {
    const t = list.getItem(k).matrix;
    m = m.multiply(new DOMMatrix([t.a, t.b, t.c, t.d, t.e, t.f]));
  }
  return [m.a, m.b, m.c, m.d, m.e, m.f];
}

// First element under root (root included) with a CSS transform: { el, why }, or null.
// Checks the computed style, so style rules, classes, the style attribute and the single
// properties translate / rotate / scale are all caught.
export function cssTransformProblem(root) {
  for (const e of [root, ...root.querySelectorAll('*')]) {
    const why = cssTransformIssue(getComputedStyle(e), attrMatrix(e));
    if (why) return { el: e, why };
  }
  return null;
}

// First element under root with a CSS transform, or null.
export function findCssTransform(root) {
  const p = cssTransformProblem(root);
  return p ? p.el : null;
}

const LEAVES = 'path, rect, circle, ellipse, line, polyline, polygon, text, image, use';

// How much picture a scene layer shows now, in layer units squared: the sum over its leaf shapes of
// (layer-space box area) x (opacity of the shape and every group up to the layer) x (drawn share of a
// self-drawing stroke: pathLength 1, dash 1, offset d shows 1 - d). Hidden shapes count 0. A measure
// for comparing states of one scene (overlaps count twice), not a coverage share.
export function inkOf(layer) {
  const ctm = layer.getScreenCTM();
  if (!ctm) return 0;
  const toLayer = ctm.inverse();
  let ink = 0;
  for (const e of layer.querySelectorAll(LEAVES)) {
    let op = 1, hidden = false;
    for (let x = e; x && x !== layer.parentNode; x = x.parentNode) {
      const cs = getComputedStyle(x);
      if (cs.display === 'none' || cs.visibility === 'hidden') { hidden = true; break; }
      op *= +cs.opacity;
    }
    if (hidden || op <= 0) continue;
    let drawn = 1;
    if (e.getAttribute('pathLength') === '1' && e.hasAttribute('stroke-dasharray')) {
      const off = +(e.getAttribute('stroke-dashoffset') || 0);
      drawn = Math.min(1, Math.max(0, 1 - Math.abs(off)));
    }
    if (drawn <= 0) continue;
    const b = e.getBBox();
    if (!b.width && !b.height) continue;
    const m = toLayer.multiply(e.getScreenCTM());
    const pts = [[b.x, b.y], [b.x + b.width, b.y], [b.x, b.y + b.height], [b.x + b.width, b.y + b.height]]
      .map(([x, y]) => new DOMPoint(x, y).matrixTransform(m));
    const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
    // a line has no area: give it its stroke width
    const sw = parseFloat(getComputedStyle(e).strokeWidth) || 0;
    const w = Math.max(Math.max(...xs) - Math.min(...xs), sw), h = Math.max(Math.max(...ys) - Math.min(...ys), sw);
    ink += w * h * op * drawn;
  }
  return ink;
}

const describe = (e) => {
  const id = e.id ? `#${e.id}` : '';
  const cls = e.getAttribute('class') ? `.${e.getAttribute('class').split(/\s+/).join('.')}` : '';
  return `<${e.tagName}${id}${cls}${e.getAttribute('style') ? ` style="${e.getAttribute('style')}"` : ''}>`;
};

// opts.chip   ['top line', ['left ', 'hi', ' right']]  title lines (else tl.chipLines)
// opts.font, opts.hide  accepted for the hand runtime's signature and ignored (the harness loads the spec font).
export function stage(tl, opts = {}) {
  const spec = currentSpec();
  const V = stageView(spec);
  const bg = spec.get('/layout/knobs/background');
  const fontFam = spec.has('/layout/knobs/font/family')
    ? `"${spec.get('/layout/knobs/font/family')}", ${spec.has('/layout/knobs/font/fallback') ? spec.get('/layout/knobs/font/fallback') : 'sans-serif'}`
    : 'sans-serif';
  const idleCfg = { ...spec.get('/rhythm/knobs/idle'), move: V.move };
  const zoom = spec.get('/rhythm/knobs/slow_zoom');
  const X = rhythmExtras(spec);          // punch at cuts, opening still (optional knobs, motion.js)

  const css = document.createElement('style');
  css.textContent = `
    html, body, #stage { background: ${V.bg[0]} !important; }
    #sg { position: absolute; left: 0; top: 0; width: ${V.W}px; height: ${V.H}px; overflow: hidden;
          background: ${backgroundCss(bg)}; font-family: ${fontFam}; }
  `;
  document.head.appendChild(css);

  const root = document.createElement('div');
  root.id = 'sg';
  document.getElementById('stage').appendChild(root);

  const svg = sv('svg', { viewBox: `0 0 ${V.W} ${V.art.h}`, width: V.W, height: V.art.h,
                          style: `position:absolute;left:0;top:${V.art.top}px` }, root);
  const overlay = createOverlay(root, spec, tl, { chip: opts.chip });
  // a title chip grown past h_px for its lines takes that room from the top of the art fit box
  const grow = overlay.titleRect ? overlay.titleRect.h - V.chip.h : 0;
  if (grow > 0) V.art = { ...V.art, cy: V.art.cy + grow / 2, fitH: Math.max(1, V.art.fitH - grow) };

  return {
    svg, root, S: V, MOVE: V.move, overlay,
    setCaption: overlay.setCaption, capAt: overlay.captionAt,
    // One scene group. Only the shown one is visible.
    layer(L, ev) { return (L[ev] = g_(svg, { style: 'display:none' })); },

    // anim(ev, local) -> { update(t, i, local) } for the harness.
    mount(L, anim, { debug = false } = {}) {
      const FIT = {}, IDLE = {};
      const all = idleItems();
      const cssCheck = (ev, when) => {
        const bad = cssTransformProblem(L[ev]);
        if (bad) throw new Error(`${when}: scene "${ev}" has a CSS transform on ${describe(bad.el)} (${bad.why}); `
          + 'put SVG transforms in the transform attribute (one attribute per group)');
      };
      // idle motion reaches further than the still picture: add its largest reach (not when idle is off)
      const reach = idleCfg.scope !== 'none' && idleCfg.amp_px > 0;
      const idleBoxes = (layer, items) => {
        const out = [];
        if (!reach) return out;
        const inv = layer.getScreenCTM && layer.getScreenCTM();
        if (!inv) return out;
        const toLayer = inv.inverse();
        for (const it of items) {
          const b = it.inner.getBBox();
          if (!b.width && !b.height) continue;
          const ext = idleExtent(it.kind, b, { amp: it.amp * idleCfg.amp_px, cx: it.cx, cy: it.cy });
          const m = toLayer.multiply(it.inner.getScreenCTM());
          const pts = [[ext.x, ext.y], [ext.x + ext.width, ext.y], [ext.x, ext.y + ext.height], [ext.x + ext.width, ext.y + ext.height]]
            .map(([x, y]) => new DOMPoint(x, y).matrixTransform(m));
          const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
          out.push({ x: Math.min(...xs), y: Math.min(...ys), width: Math.max(...xs) - Math.min(...xs), height: Math.max(...ys) - Math.min(...ys) });
        }
        return out;
      };
      const blank = [];
      for (const ev in L) {
        L[ev].style.display = '';
        IDLE[ev] = all.filter((it) => L[ev].contains(it.el));
        const inks = [];
        const box = collectFit((u) => anim(ev, u), () => [L[ev].getBBox(), ...idleBoxes(L[ev], IDLE[ev])],
                               { check: () => { cssCheck(ev, 'mount'); inks.push(inkOf(L[ev])); } });
        // only scenes the timeline cuts to (not the opening scene at 0, nor a layer the timeline never shows)
        if (cutTo(tl, ev)) {
          const issue = firstFrameIssue(ev, inks);
          if (issue) blank.push(issue);
        }
        FIT[ev] = box ? fitTransform(box, V.art) : '';
        if (FIT[ev]) L[ev].setAttribute('transform', FIT[ev]);
        L[ev].style.display = 'none';
        if (debug && box) console.log(`fit ${ev}: ${FIT[ev]}`);
      }
      if (blank.length) firstFrameRefuse(blank);
      const checked = new Set();
      let shown = null;
      return {
        update(t, i, local) {
          const sc = tl.scenes[i];
          const ev = sc.ev;
          if (!(ev in L)) throw new Error(`scene "${ev}" has no layer (st.layer(L, '${ev}'))`);
          if (ev !== shown) {
            for (const k in L) L[k].style.display = k === ev ? '' : 'none';
            shown = ev;
          }
          // end hold: the picture stops where the hold starts
          const ep = overlay.endPhase(t);
          const ti = introTime(t, X.intro_still_s, sc.start, sc.end);
          const tf = ep.active && ep.kind === 'hold' ? Math.min(ti, ep.from) : ti;
          const len = Math.max(0.001, sc.end - sc.start);
          const lf = tf === t ? local : Math.min(1, Math.max(0, (tf - sc.start) / len));
          anim(ev, lf);
          // cheap check on the first frame drawn of each scene: CSS transforms the scene adds in update
          if (!checked.has(ev)) { checked.add(ev); cssCheck(ev, 'update'); }
          applyIdle(IDLE[ev], Math.max(0, tf - sc.start), lf, len, idleCfg);
          overlay.update(t);
          const dy = t < X.intro_still_s ? 0 : overlay.beatDy(tf);
          let tr = dy ? `${FIT[ev]} translate(0 ${dy.toFixed(2)})` : FIT[ev];
          const pk = sc.start > 0 ? punchScale(tf - sc.start, X.punch) : 1;
          if (zoom.on || pk !== 1) {
            const z = (zoom.on ? 1 + zoom.rate_per_s * Math.max(0, tf - sc.start) : 1) * pk;
            tr = `translate(${V.art.cx} ${V.art.cy}) scale(${z.toFixed(5)}) translate(${-V.art.cx} ${-V.art.cy}) ${tr}`;
          }
          L[ev].setAttribute('transform', tr);
        },
      };
    },
  };
}
