// Standard sample scene "motion": the four entrance kinds (fade, pop, slide, draw), then the six idle
// kinds on parts (bob, sway, pulse, spin, drift, blink). Everything moves in the first move_share of
// the scene and holds still after it (rhythm.knobs.idle.scope). The caption beat bumps the art.
// The grid is chosen from the art fit box, so it fills vertical, landscape and square canvases.
import { stage, g_, path, rect, txt, pr } from '../runtime/stage.js';
import { enter, enterTransform, drawOn, idle } from '../runtime/motion.js';
import { envelope, doc, vat, arrow, question, crumbs, C } from '../runtime/parts.js';

export const EV = 'motion';
const CELL = 300;

// Columns that give the biggest cells for n items in a w x h box.
export function bestCols(n, w, h) {
  let best = 1, size = 0;
  for (let c = 1; c <= n; c++) {
    const r = Math.ceil(n / c), s = Math.min(w / c, h / r);
    if (s > size) { size = s; best = c; }
  }
  return best;
}

export function build(st, L) {
  const p = st.layer(L, EV);
  const items = [];
  const ENTER = ['fade', 'pop', 'slide', 'draw'];
  const IDLE = [
    ['bob', (g) => envelope(g, { w: 170, h: 112, idle: false })],
    ['sway', (g) => doc(g, { w: 150, h: 196, lines: 3, idle: false })],
    ['pulse', (g) => vat(g, { w: 200, h: 130, idle: false })],
    ['spin', (g) => arrow(g, { len: 190, idle: false })],
    ['drift', (g) => question(g, { size: 170, idle: false })],
    ['blink', (g) => crumbs(g, { n: 4, x0: -75, dx: 50, y: 0, idle: false })],
  ];
  const n = ENTER.length + IDLE.length;
  const cols = bestCols(n, st.S.art.fitW, st.S.art.fitH);
  const pos = (k) => [(k % cols) * CELL, Math.floor(k / cols) * CELL];

  ENTER.forEach((kind, k) => {
    const [x, y] = pos(k);
    const cell = g_(p, { transform: `translate(${x} ${y})` });
    const box = g_(cell);
    if (kind === 'draw') path(box, 'M -80 40 L -20 -60 L 30 20 L 80 -50', { stroke: C.navy, 'stroke-width': 14 });
    else rect(box, -80, -80, 160, 160, { rx: 24, fill: k % 2 ? C.mint : C.gold });
    txt(cell, 0, 125, kind, 40);
    items.push({ kind, box, at: k * 0.08 });
  });
  IDLE.forEach(([kind, draw], j) => {
    const [x, y] = pos(ENTER.length + j);
    const cell = g_(p, { transform: `translate(${x} ${y})` });
    const holder = g_(cell, { transform: 'translate(0 -10)' });
    const out = draw(holder);
    if (kind === 'blink') out.forEach((c, i) => idle(c, 'blink', { phase: i * 0.17 }));
    else idle(holder, kind, { amp: kind === 'sway' ? 2 : kind === 'pulse' ? 2 : 3, period: kind === 'spin' ? 1.2 : 0.5 });
    txt(cell, 0, 125, kind, 40);
  });

  return (local) => {
    for (const it of items) {
      const u = pr(local, it.at * st.MOVE, (it.at + 0.3) * st.MOVE);
      const s = enter(it.kind, u, { dist: 140, from: 'l' });
      if (it.kind === 'draw') drawOn(it.box, s.draw);
      const tf = enterTransform(s);
      if (tf) it.box.setAttribute('transform', tf); else it.box.removeAttribute('transform');
      if (s.opacity < 1) it.box.setAttribute('opacity', s.opacity.toFixed(3)); else it.box.removeAttribute('opacity');
    }
  };
}

export async function init(THREE, renderer, tl) {
  const st = stage(tl);
  const L = {}, A = {};
  A[EV] = build(st, L);
  for (const s of tl.scenes) if (!L[s.ev]) st.layer(L, s.ev);
  return st.mount(L, (ev, local) => { if (A[ev]) A[ev](local); });
}
