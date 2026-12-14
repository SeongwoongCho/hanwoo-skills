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
import { applyIdle, idleItems } from './motion.js';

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

// First SVG element under root (root included) that has a CSS transform, or null.
export function findCssTransform(root) {
  const all = [root, ...root.querySelectorAll('*')];
  for (const e of all) {
    // the transform attribute is mapped to CSS in the computed style, so only inline style is checked
    const inline = e.style && e.style.transform;
    if (inline && inline !== 'none') return e;
  }
  return null;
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

  return {
    svg, root, S: V, MOVE: V.move, overlay,
    setCaption: overlay.setCaption, capAt: overlay.captionAt,
    // One scene group. Only the shown one is visible.
    layer(L, ev) { return (L[ev] = g_(svg, { style: 'display:none' })); },

    // anim(ev, local) -> { update(t, i, local) } for the harness.
    mount(L, anim, { debug = false } = {}) {
      const FIT = {}, IDLE = {};
      const all = idleItems();
      for (const ev in L) {
        L[ev].style.display = '';
        const boxes = [];
        for (const u of FIT_STATES) {
          anim(ev, u);
          boxes.push(L[ev].getBBox());
          const bad = findCssTransform(L[ev]);
          if (bad) throw new Error(`mount: scene "${ev}" has a CSS transform on ${describe(bad)}; `
            + 'put SVG transforms in the transform attribute (one attribute per group)');
        }
        const box = unionBox(boxes);
        FIT[ev] = box ? fitTransform(box, V.art) : '';
        if (FIT[ev]) L[ev].setAttribute('transform', FIT[ev]);
        L[ev].style.display = 'none';
        IDLE[ev] = all.filter((it) => L[ev].contains(it.el));
        if (debug && box) console.log(`fit ${ev}: ${FIT[ev]}`);
      }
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
          const tf = ep.active && ep.kind === 'hold' ? Math.min(t, ep.from) : t;
          const len = Math.max(0.001, sc.end - sc.start);
          const lf = tf === t ? local : Math.min(1, Math.max(0, (tf - sc.start) / len));
          anim(ev, lf);
          applyIdle(IDLE[ev], Math.max(0, tf - sc.start), lf, len, idleCfg);
          overlay.update(t);
          const dy = overlay.beatDy(tf);
          let tr = dy ? `${FIT[ev]} translate(0 ${dy.toFixed(2)})` : FIT[ev];
          if (zoom.on) {
            const z = 1 + zoom.rate_per_s * Math.max(0, tf - sc.start);
            tr = `translate(${V.art.cx} ${V.art.cy}) scale(${z.toFixed(5)}) translate(${-V.art.cx} ${-V.art.cy}) ${tr}`;
          }
          L[ev].setAttribute('transform', tr);
        },
      };
    },
  };
}
