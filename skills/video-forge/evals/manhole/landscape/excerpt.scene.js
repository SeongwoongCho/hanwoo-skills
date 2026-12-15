// Test episode "why are manhole covers round", long script, landscape 2-minute excerpt (excerpt.json):
// the intro, the whole of chapter 1 "the shape that does not fall in" and the outro, on the flat2d engine.
// Grown from scene.js (the 57 s sample: intro + start of chapter 1); scenes from squareIdea on are new.
// Timing comes only from the spec: motion runs in the first rhythm.knobs.move_share of each scene, idle
// motion, caption beat, cut punch and the opening still are applied by the stage from rhythm.knobs.
// Every picture is drawn here (our own drawings). The host is the engine rig (L2) with a hard-hat body
// added to BODY at load time. Each scene is drawn in its own coordinates; the stage fits it into the
// art box, so the layout is wide (about 1800 x 700) for the landscape canvas.
import { stage, sv, g_, path, rect, circ, txt, clamp, sm, eo, pr, lerp } from '../runtime/stage.js';
import { enter, idle } from '../runtime/motion.js';
import { arrow, tag, question, building, C } from '../runtime/parts.js';
import { rig, BODY } from '../runtime/character.js';

const IRON = '#AEB4BA', IRON_D = '#6F777E', HOLE = '#3B4046', PAVE = '#E7E3DA', PAVE_L = '#C9C2B4';
const EARTH = '#D8C6A4', EARTH_D = '#BFA77F', OK = '#4FAF6E', BAD = '#E0574F', HAT = '#F2B533';
const SKY_B = '#E9E4DA', BULB = '#FFF3B0', PLATE = '#9DB4C8';

// Our own host body: a rounded box wearing a hard hat.
BODY.hardhat = (p, fill = '#BFDDEB') => {
  rect(p, -132, -150, 264, 330, { fill, rx: 56 });
  path(p, 'M -112 -150 C -112 -262 112 -262 112 -150 Z', { fill: HAT });
  path(p, 'M -12 -246 L -12 -160 M 12 -246 L 12 -160', { stroke: '#D99A1E', 'stroke-width': 7 });
  rect(p, -158, -164, 316, 28, { fill: HAT, rx: 14 });
  rect(p, -86, 96, 172, 40, { fill: '#F7F3E8', rx: 20 });
};

// ---- small helpers ---------------------------------------------------------------------------
const at = (p, x, y, s = 1, r = 0) => g_(p, { transform: `translate(${x} ${y}) rotate(${r}) scale(${s})` });
const place = (el, x, y, s = 1, r = 0) =>
  el.setAttribute('transform', `translate(${x.toFixed(1)} ${y.toFixed(1)}) rotate(${r.toFixed(2)}) scale(${Math.max(0.0001, s).toFixed(4)})`);
const fade = (el, a) => el.setAttribute('opacity', clamp(a).toFixed(3));
// Entrance (engine motion vocabulary) at (x, y): fade | pop | slide.
const show = (el, kind, u, x, y, s = 1, r = 0, o = {}) => {
  const e = enter(kind, u, o);
  place(el, x + e.dx, y + e.dy, s * e.scale, r);
  fade(el, e.opacity);
};
// A stroke that draws itself: set u in 0..1.
const drawn = (p, d, a = {}) => path(p, d, { pathLength: 1, 'stroke-dasharray': 1, 'stroke-dashoffset': 1, ...a });
const draw = (el, u) => el.setAttribute('stroke-dashoffset', (1 - clamp(u)).toFixed(4));
const ringD = (r) => `M ${r} 0 A ${r} ${r} 0 1 1 ${-r} 0 A ${r} ${r} 0 1 1 ${r} 0`;

// Round cover seen from above. The two bolt holes show its turn.
function lidTop(p, r, fill = IRON) {
  const G = g_(p);
  circ(G, 0, 0, r, { fill });
  circ(G, 0, 0, r * 0.8, { fill: 'none', stroke: IRON_D, 'stroke-width': 7 });
  for (const k of [-2, -1, 0, 1, 2]) {
    const x = k * r * 0.26, h = Math.sqrt(Math.max(0, (r * 0.66) ** 2 - x * x));
    path(G, `M ${x.toFixed(1)} ${(-h).toFixed(1)} L ${x.toFixed(1)} ${h.toFixed(1)}`, { stroke: IRON_D, 'stroke-width': 6 });
    path(G, `M ${(-h).toFixed(1)} ${x.toFixed(1)} L ${h.toFixed(1)} ${x.toFixed(1)}`, { stroke: IRON_D, 'stroke-width': 6 });
  }
  for (const s of [-1, 1]) circ(G, s * r * 0.9, 0, r * 0.055, { fill: HOLE, stroke: 'none' });
  return G;
}
// Round cover seen at a slant (on the street): an ellipse.
function lidSlant(p, rx, ry) {
  const G = g_(p);
  sv('ellipse', { cx: 0, cy: 0, rx, ry, fill: IRON, stroke: C.ink || '#3C3C3C', 'stroke-width': 7 }, G);
  sv('ellipse', { cx: 0, cy: 0, rx: rx * 0.78, ry: ry * 0.78, fill: 'none', stroke: IRON_D, 'stroke-width': 6 }, G);
  for (const k of [-2, -1, 0, 1, 2])
    path(G, `M ${k * rx * 0.2 - ry * 0.25} ${-ry * 0.5} L ${k * rx * 0.2 + ry * 0.25} ${ry * 0.5}`, { stroke: IRON_D, 'stroke-width': 5 });
  return G;
}
function squareTop(p, w, fill = IRON) {
  const G = g_(p);
  rect(G, -w / 2, -w / 2, w, w, { fill, rx: 10 });
  rect(G, -w * 0.4, -w * 0.4, w * 0.8, w * 0.8, { fill: 'none', stroke: IRON_D, 'stroke-width': 7, rx: 6 });
  for (const k of [-1, 0, 1]) {
    path(G, `M ${k * w * 0.2} ${-w * 0.3} L ${k * w * 0.2} ${w * 0.3}`, { stroke: IRON_D, 'stroke-width': 6 });
    path(G, `M ${-w * 0.3} ${k * w * 0.2} L ${w * 0.3} ${k * w * 0.2}`, { stroke: IRON_D, 'stroke-width': 6 });
  }
  return G;
}
// A cover stood on its edge, seen from above or from the side: a thick bar.
function bar(p, len, th = 36, fill = IRON) {
  const G = g_(p);
  rect(G, -len / 2, -th / 2, len, th, { fill, rx: 12 });
  return G;
}
function check(p, x, y, s = 1) {
  return path(at(p, x, y, s), 'M -40 0 L -12 30 L 42 -32', { stroke: OK, 'stroke-width': 20 }).parentNode;
}
function cross(p, x, y, s = 1) {
  return path(at(p, x, y, s), 'M -32 -32 L 32 32 M 32 -32 L -32 32', { stroke: BAD, 'stroke-width': 20 }).parentNode;
}
// Paved square with a round or square opening, seen from above.
function frameTop(p, size, hole, shape = 'round') {
  const G = g_(p);
  rect(G, -size / 2, -size / 2, size, size, { fill: PAVE, rx: 16 });
  for (const k of [-1, 1]) {
    path(G, `M ${k * size / 4} ${-size / 2} L ${k * size / 4} ${-size * 0.38}`, { stroke: PAVE_L, 'stroke-width': 6 });
    path(G, `M ${k * size / 4} ${size / 2} L ${k * size / 4} ${size * 0.38}`, { stroke: PAVE_L, 'stroke-width': 6 });
  }
  if (shape === 'round') circ(G, 0, 0, hole / 2, { fill: HOLE });
  else rect(G, -hole / 2, -hole / 2, hole, hole, { fill: HOLE, rx: 4 });
  return G;
}
function pin(p, fill = BAD) {
  const G = g_(p);
  path(G, 'M 0 0 C -30 -40 -56 -70 -56 -104 A 56 56 0 1 1 56 -104 C 56 -70 30 -40 0 0 Z', { fill });
  circ(G, 0, -104, 20, { fill: '#fff' });
  return G;
}
function sparkle(p, s = 40, fill = HAT) {
  return path(p, `M 0 ${-s} Q 0 0 ${s} 0 Q 0 0 0 ${s} Q 0 0 ${-s} 0 Q 0 0 0 ${-s} Z`, { fill, 'stroke-width': 5 });
}
function bulb(p) {
  const G = g_(p);
  circ(G, 0, -60, 130, { fill: BULB });
  path(G, 'M -34 46 L -34 -24 Q 0 -70 34 -24 L 34 46', { stroke: '#D99A1E', 'stroke-width': 9 });
  rect(G, -62, 58, 124, 36, { fill: C.grey, rx: 8 });
  rect(G, -50, 94, 100, 34, { fill: '#7E7E7D', rx: 8 });
  const rays = g_(G);
  const ray = [];
  for (let k = 0; k < 8; k++) {
    const a = (k * 45 - 90) * Math.PI / 180, c = Math.cos(a), s = Math.sin(a);
    if (k === 4) continue;                                     // no ray straight down into the base
    ray.push(drawn(rays, `M ${(165 * c).toFixed(1)} ${(-60 + 165 * s).toFixed(1)} L ${(225 * c).toFixed(1)} ${(-60 + 225 * s).toFixed(1)}`,
      { stroke: HAT, 'stroke-width': 16 }));
  }
  return { G, rays, ray };
}
function warn(p) {
  const G = g_(p);
  path(G, 'M 0 -110 L 122 96 L -122 96 Z', { fill: HAT });
  txt(G, 0, 78, '!', 140);
  return G;
}
// Dark board behind a whole scene (palette navy): cuts between a board scene and a light scene change most of
// the frame at once, the strong energy peaks of the landscape references (their hard cuts swap the whole board).
function panel(p) {
  return rect(p, -60, -60, 1920, 820, { fill: C.navy || '#2F4A63', stroke: 'none', rx: 0 });
}
// Numbered badge.
function badge(p, n, r = 70, size = 96) {
  const G = g_(p);
  circ(G, 0, 0, r, { fill: C.gold });
  txt(G, 0, size * 0.36, String(n), size);
  return G;
}

export async function init(THREE, renderer, tl) {
  const st = stage(tl, { chip: [['맨홀 뚜껑은 왜 ', '둥글까', '?'], ''] });
  const L = {}, A = {};
  const host = (p, x, y, s) => rig(p, { level: 'L2', x, y, s, body: 'hardhat' });

  { // 0 street — every day we walk over a manhole cover without a thought.
    const p = st.layer(L, 'street');
    const back = g_(p);
    [[0, 150, 230], [250, 70, 200], [470, 190, 260], [760, 110, 210], [1000, 40, 240], [1270, 160, 220], [1520, 90, 280]]
      .forEach(([x, top, w]) => {
        rect(back, x, top, w, 330 - top, { fill: SKY_B, stroke: PAVE_L, rx: 6 });
        for (let yy = top + 40; yy < 290; yy += 80) for (let xx = x + 40; xx < x + w - 50; xx += 80)
          rect(back, xx, yy, 40, 40, { fill: '#F6F2EA', stroke: PAVE_L, 'stroke-width': 4, rx: 3 });
      });
    rect(p, 0, 330, 1800, 300, { fill: PAVE, rx: 18 });
    for (let k = 1; k < 12; k++) path(p, `M ${k * 150} 340 L ${k * 150} 620`, { stroke: PAVE_L, 'stroke-width': 6 });
    path(p, 'M 10 480 L 1790 480', { stroke: PAVE_L, 'stroke-width': 6 });
    const lid = at(p, 1000, 490);
    lidSlant(lid, 175, 64);
    idle(lid, 'pulse', { amp: 1.2, period: 0.6 });
    const lines = g_(p);
    for (const y of [-50, 10, 70]) path(lines, `M -50 ${y} L 40 ${y}`, { stroke: C.grey, 'stroke-width': 10 });
    const h = host(p, 250, 250, 0.75);
    A.street = { h, lines };
  }
  { // 1 always — not easy to notice, but the cover is nearly always round.
    const p = st.layer(L, 'always'); panel(p);
    const h = host(p, 380, 380, 0.9);
    const lidG = g_(p);
    frameTop(lidG, 620, 430, 'round');
    lidTop(lidG, 228);
    const ring = drawn(at(p, 1150, 340), ringD(270), { stroke: C.gold, 'stroke-width': 14 });
    A.always = { h, lidG, ring };
  }
  { // 2 everywhere — not one or two places: every neighbourhood has round covers.
    const p = st.layer(L, 'everywhere');
    path(p, 'M 0 560 L 1800 560', { 'stroke-width': 10 });
    const wins = [C.mint, '#F6E3B4', '#F3D3DB'];
    const homes = [], lids = [], pins = [];
    [250, 850, 1450].forEach((x, k) => {
      const hm = g_(p);
      building(hm, { w: 300, h: 300, win: wins[k], idle: false });
      homes.push({ el: hm, x });
      const ld = g_(p);
      lidSlant(ld, 105, 38);
      lids.push({ el: ld, x: x + 230 });
      const pn = g_(p);
      pin(pn);
      idle(pn, 'bob', { amp: 2, period: 0.5, phase: k * 0.3 });
      pins.push({ el: pn, x: x + 230 });
    });
    A.everywhere = { homes, lids, pins };
  }
  { // 3 squares — paving, windows and buildings are square; only the cover is round. Strange?
    const p = st.layer(L, 'squares'); panel(p);
    const bld = g_(p);
    rect(bld, 60, 40, 340, 480, { fill: '#F1E4D0', rx: 8 });
    for (let r = 0; r < 4; r++) for (let c = 0; c < 2; c++) rect(bld, 115 + c * 150, 85 + r * 110, 80, 80, { fill: C.mint, rx: 4 });
    const win = g_(p);
    rect(win, 1400, 70, 320, 320, { fill: C.mint, rx: 8 });
    path(win, 'M 1560 70 L 1560 390 M 1400 230 L 1720 230', {});
    const tiles = g_(p);
    for (let k = 0; k < 13; k++) rect(tiles, 40 + k * 130, 570, 118, 110, { fill: PAVE, rx: 6 });
    const lid = g_(p);
    lidTop(lid, 150);
    const ring = drawn(at(p, 880, 320), ringD(192), { stroke: C.gold, 'stroke-width': 13 });
    const q = g_(p);
    question(q, { size: 190 });
    A.squares = { parts: [[bld, 'l'], [win, 'r'], [tiles, 'd']], lid, ring, q };
  }
  { // 4 pretty — just because it looks nice?
    const p = st.layer(L, 'pretty');
    const h = host(p, 400, 380, 0.9);
    const dots = [[650, 190, 22], [730, 120, 34]].map(([x, y, r]) => { const g = at(p, x, y); circ(g, 0, 0, r); return { g, x, y }; });
    const cloud = g_(p);
    sv('ellipse', { cx: 0, cy: 0, rx: 330, ry: 245, fill: '#fff', stroke: '#3C3C3C', 'stroke-width': 7 }, cloud);
    lidTop(cloud, 140);
    const sp = [[-230, -150, 44], [230, -140, 36], [240, 140, 48], [-230, 150, 32]].map(([x, y, s], k) => {
      const g = at(cloud, x, y);
      sparkle(g, s);
      idle(g, 'pulse', { amp: 8, period: 0.35, phase: k * 0.25 });
      return g;
    });
    const q = g_(p);
    question(q, { size: 200 });
    A.pretty = { h, dots, cloud, sp, q };
  }
  { // 5 reason — the reason comes from the shape itself.
    const p = st.layer(L, 'reason'); panel(p);
    const lid = g_(p);
    lidTop(lid, 175);
    const t1 = g_(p);
    tag(t1, { text: '모양', w: 240, h: 96, size: 62, fill: '#fff' });
    const ar = g_(p);
    arrow(ar, { len: 300, dir: 'r', w: 18 });
    const b = bulb(g_(p));
    idle(b.rays, 'pulse', { amp: 4, period: 0.4, cx: 0, cy: -60 });
    const t2 = g_(p);
    tag(t2, { text: '까닭', w: 240, h: 96, size: 62, fill: '#FFF3B0' });
    A.reason = { lid, t1, ar, b, t2 };
  }
  { // 7 chapter1 — chapter title: "1. the shape that does not fall in".
    const p = st.layer(L, 'chapter1');
    const bd = g_(p);
    badge(bd, 1, 150, 230);
    idle(bd, 'sway', { amp: 2, period: 0.6 });
    const eyebrow = txt(p, 1010, 190, '첫 번째 까닭', 70, { fill: '#7A7A79' });
    const title = g_(p);
    txt(title, 0, 0, '빠지지 않는 모양', 158);
    const under = drawn(p, 'M 430 470 L 1590 470', { stroke: C.gold, 'stroke-width': 20 });
    const mini = at(p, 1010, 610);
    rect(mini, -300, 0, 210, 80, { fill: EARTH, rx: 6 });
    rect(mini, 90, 0, 210, 80, { fill: EARTH, rx: 6 });
    rect(mini, -90, 0, 180, 80, { fill: HOLE, stroke: 'none' });
    const mlid = bar(mini, 240, 30);
    const ok = check(mini, 390, 20, 1);
    A.chapter1 = { bd, eyebrow, title, under, mini, mlid, ok };
  }
  { // 8 deep — people go down a deep shaft; a cover that drops in would be a serious accident.
    const p = st.layer(L, 'deep');
    rect(p, 100, 300, 660, 400, { fill: EARTH, rx: 10 });
    rect(p, 1040, 300, 660, 400, { fill: EARTH, rx: 10 });
    rect(p, 760, 300, 280, 400, { fill: HOLE, stroke: 'none' });
    rect(p, 100, 282, 660, 22, { fill: PAVE, rx: 6 });
    rect(p, 1040, 282, 660, 22, { fill: PAVE, rx: 6 });
    const lad = g_(p);
    path(lad, 'M 790 316 L 790 690 M 880 316 L 880 690', { stroke: '#C9A86A', 'stroke-width': 10 });
    for (let y = 350; y < 690; y += 55) path(lad, `M 790 ${y} L 880 ${y}`, { stroke: '#C9A86A', 'stroke-width': 9 });
    const depth = at(p, 1130, 500);
    arrow(depth, { len: 330, dir: 'd', both: true, w: 12, color: C.navy, idle: false });
    txt(p, 1260, 525, '깊다', 72, { fill: C.navy });
    const h = host(p, 400, 150, 0.72);
    const lid = g_(p);
    bar(lid, 320, 40);
    const lines = g_(p);
    for (const x of [-30, 30]) path(lines, `M ${x} -150 L ${x} -60`, { stroke: '#fff', 'stroke-width': 8 });
    const w = g_(p);
    warn(w);
    idle(w, 'blink', { period: 0.3 });
    const wt = txt(p, 1560, 200, '큰 사고', 80, { fill: BAD });
    A.deep = { h, lid, lines, w, wt };
  }
  { // 9 width — a circle is equally wide whichever way you measure it.
    const p = st.layer(L, 'width');
    const c = at(p, 450, 330);
    circ(c, 0, 0, 230, { fill: '#DDE1E5' });
    const dia = [0, 60, 120].map((a) => drawn(at(c, 0, 0, 1, a), 'M -230 0 L 230 0', { stroke: C.gold, 'stroke-width': 14 }));
    txt(p, 450, 660, '어느 방향이든', 66);
    const plL = g_(p), plR = g_(p);
    rect(plL, -18, -260, 36, 520, { fill: PLATE, rx: 10 });
    rect(plR, -18, -260, 36, 520, { fill: PLATE, rx: 10 });
    const lid = g_(p);
    lidTop(lid, 210);
    const ar = at(p, 1300, 610);
    arrow(ar, { len: 420, dir: 'r', both: true, w: 12, color: C.navy, idle: false });
    const lb = txt(p, 1300, 715, '폭은 같다', 70);
    A.width = { dia, plL, plR, lid, ar, lb };
  }
  { // 10 diameter — the diameter is the width, so turning the cover never changes it.
    const p = st.layer(L, 'diameter');
    const ANG = [0, 50, 110];
    const lids = [330, 900, 1470].map((x, k) => {
      const g = g_(p);
      lidTop(g, 170);
      const d = drawn(g, 'M -170 0 L 170 0', { stroke: C.gold, 'stroke-width': 14 });
      const ru = g_(p);
      rect(ru, -170, -20, 340, 40, { fill: '#F6E3B4', rx: 8 });
      for (let i = 0; i <= 8; i++) path(ru, `M ${-170 + i * 42.5} -20 L ${-170 + i * 42.5} ${i % 4 ? -6 : 4}`, { 'stroke-width': 5 });
      return { g, d, ru, x, a: ANG[k] };
    });
    const eq = [615, 1185].map((x) => txt(p, x, 595, '=', 110));
    const lb = txt(p, 900, 700, '지름 = 폭', 70);
    A.diameter = { lids, eq, lb };
  }
  { // 11 catch — slightly bigger than the hole: lying, standing or tilted, it catches on the rim.
    const p = st.layer(L, 'catch');
    const X = [330, 900, 1470];
    X.forEach((x) => frameTop(at(p, x, 300), 440, 300, 'round'));
    const flat = g_(p);
    lidTop(flat, 172);
    const up = g_(p);
    bar(up, 344, 42);
    const tilt = g_(p);
    sv('ellipse', { cx: 0, cy: 0, rx: 172, ry: 82, fill: IRON, stroke: '#3C3C3C', 'stroke-width': 7 }, tilt);
    sv('ellipse', { cx: 0, cy: 0, rx: 136, ry: 62, fill: 'none', stroke: IRON_D, 'stroke-width': 6 }, tilt);
    const oks = X.map((x) => check(p, x + 190, 120, 1.1));
    const labels = ['눕히든', '세우든', '기울이든'].map((s, k) => txt(p, X[k], 615, s, 70));
    A.catch = { flat, up, tilt, oks, labels, X };
  }
  { // 12 squareIdea — a square: the diagonal is longer than the side.
    const p = st.layer(L, 'squareIdea');
    const sq = g_(p);
    squareTop(sq, 360);
    const side = drawn(at(p, 480, 340), 'M -180 -205 L 180 -205', { stroke: C.navy, 'stroke-width': 14 });
    const sideT = txt(p, 480, 105, '변', 66, { fill: C.navy });
    const diag = drawn(at(p, 480, 340), 'M -180 180 L 180 -180', { stroke: C.gold, 'stroke-width': 16 });
    const diagT = txt(p, 590, 640, '대각선', 66, { fill: '#B8860B' });
    const bS = g_(p);
    rect(bS, 0, -30, 360, 60, { fill: PLATE, rx: 12 });
    txt(bS, -80, 22, '변', 60, { fill: C.navy });
    const bD = g_(p);
    rect(bD, 0, -30, 509, 60, { fill: C.gold, rx: 12 });
    txt(bD, -110, 22, '대각선', 60);
    const gt = g_(p);
    tag(gt, { text: '더 길다', w: 230, h: 92, size: 56, fill: '#FFF3B0' });
    idle(gt, 'pulse', { amp: 3, period: 0.4 });
    A.squareIdea = { sq, side, sideT, diag, diagT, bS, bD, gt };
  }
  { // 13 squareFall — stood up and turned to the hole's diagonal, a square cover drops straight in.
    const p = st.layer(L, 'squareFall'); panel(p);
    const fr = g_(p);
    frameTop(fr, 600, 360, 'square');
    const dg = drawn(at(p, 520, 350), 'M -180 180 L 180 -180', { stroke: C.gold, 'stroke-width': 10, 'stroke-dasharray': '1' });
    const ar = g_(p);
    path(ar, 'M -250 -60 A 260 260 0 0 1 -60 -250', { stroke: C.navy, 'stroke-width': 10 });
    path(ar, 'M -84 -268 L -52 -250 L -78 -222', { stroke: C.navy, 'stroke-width': 10 });
    const bar_ = g_(p);
    bar(bar_, 380, 44);
    const x = g_(p);
    cross(x, 0, 0, 2.2);
    idle(x, 'pulse', { amp: 4, period: 0.35 });
    const xt = txt(p, 1150, 560, '쑥 빠진다', 80, { fill: BAD });
    const h = host(p, 1600, 380, 0.8);
    A.squareFall = { fr, dg, ar, bar: bar_, x, xt, h };
  }
  { // 14 triangle — a triangle is narrower one way: stood on that side it can fall in too.
    const p = st.layer(L, 'triangle');
    const tri = g_(p);
    path(tri, 'M 0 -220 L 190 110 L -190 110 Z', { fill: IRON, 'stroke-linejoin': 'round' });
    path(tri, 'M 0 -150 L 130 75 L -130 75 Z', { fill: 'none', stroke: IRON_D, 'stroke-width': 6 });
    const wSide = drawn(at(p, 420, 360), 'M -190 160 L 190 160', { stroke: C.navy, 'stroke-width': 12 });
    const wHeight = drawn(at(p, 420, 360), 'M 250 -220 L 250 110', { stroke: C.gold, 'stroke-width': 14 });
    const wT = txt(p, 670, 100, '좁은 쪽', 62, { fill: '#B8860B' });
    const gr = g_(p);
    rect(gr, -420, 380, 250, 300, { fill: EARTH, rx: 8 });
    rect(gr, 170, 380, 250, 300, { fill: EARTH, rx: 8 });
    rect(gr, -170, 380, 340, 300, { fill: HOLE, stroke: 'none' });
    rect(gr, -420, 366, 250, 18, { fill: PAVE, rx: 4 });
    rect(gr, 170, 366, 250, 18, { fill: PAVE, rx: 4 });
    const drop = g_(p);
    path(drop, 'M -165 0 L 165 0 L 0 -40 Z', { fill: IRON });
    rect(drop, -165, -6, 330, 34, { fill: IRON, rx: 8 });
    const x = g_(p);
    cross(x, 0, 0, 1.8);
    idle(x, 'pulse', { amp: 4, period: 0.35 });
    A.triangle = { tri, wSide, wHeight, wT, gr, drop, x };
  }
  { // 15 safe — a width that never changes keeps the cover safe.
    const p = st.layer(L, 'safe'); panel(p);
    const lid = g_(p);
    lidTop(lid, 220);
    const dia = [0, 60, 120].map((a) => drawn(at(lid, 0, 0, 1, a), 'M -220 0 L 220 0', { stroke: C.gold, 'stroke-width': 14 }));
    const sh = g_(p);
    path(sh, 'M 0 -230 L 190 -160 L 170 60 Q 120 190 0 240 Q -120 190 -170 60 L -190 -160 Z', { fill: C.mint });
    const ck = drawn(sh, 'M -80 0 L -20 70 L 100 -80', { stroke: OK, 'stroke-width': 30 });
    const h = host(p, 1620, 400, 0.8);
    const sp = [[920, 120], [1350, 110], [1380, 560]].map(([x, y], k) => {
      const g = g_(p);
      sparkle(g, 40);
      idle(g, 'pulse', { amp: 8, period: 0.35, phase: k * 0.3 });
      g.__x = x; g.__y = y;
      return g;
    });
    A.safe = { lid, dia, sh, ck, h, sp };
  }
  { // 16 recap (outro opens) — summing up: same width any way, so it does not fall in.
    const p = st.layer(L, 'recap');
    const tg = g_(p);
    tag(tg, { text: '정리', w: 260, h: 110, size: 72, fill: C.gold });
    const fr = g_(p);
    frameTop(fr, 520, 340, 'round');
    const lid = g_(p);
    lidTop(lid, 190);
    const ok = check(p, 760, 180, 1.4);
    const rows = [['어느 방향이든', '폭이 같다'], ['구멍으로', '빠지지 않는다']].map(([a, b], k) => {
      const g = g_(p);
      rect(g, -330, -80, 660, 160, { fill: '#fff', rx: 28 });
      txt(g, 0, -8, a, 58, { fill: '#7A7A79' });
      txt(g, 0, 58, b, 66, { fill: k ? C.navy : '#3C3C3C' });
      return g;
    });
    const ar = g_(p);
    arrow(ar, { len: 60, dir: 'd', w: 14, color: C.gold, idle: false });
    A.recap = { tg, fr, lid, ok, rows, ar };
  }
  { // 17 handle — no direction to match, and it rolls like a wheel: easy to handle.
    const p = st.layer(L, 'handle'); panel(p);
    path(p, 'M 0 620 L 1100 620', { 'stroke-width': 10 });
    const wheel = g_(p);
    lidTop(wheel, 150);
    const trail = g_(p);
    for (const y of [-50, 0, 50]) path(trail, `M -90 ${y} L 0 ${y}`, { stroke: C.grey, 'stroke-width': 10 });
    const h = host(p, 0, 400, 0.7);
    const fr = g_(p);
    frameTop(fr, 440, 300, 'round');
    const small = g_(p);
    lidTop(small, 158);
    const ok = check(p, 1720, 170, 1.2);
    A.handle = { wheel, trail, h, fr, small, ok };
  }
  { // 18 choice — other shapes can work but are not as simple: round is a reasoned choice.
    const p = st.layer(L, 'choice');
    const sqG = g_(p);
    rect(sqG, -230, -230, 460, 460, { fill: PAVE, rx: 14 });
    rect(sqG, -150, -150, 300, 300, { fill: '#D9D3C6', stroke: C.ink || '#3C3C3C', 'stroke-dasharray': '18 12' });
    squareTop(at(sqG, 0, 0), 260);
    const ledgeT = txt(p, 300, 640, '넓은 턱이 필요', 54, { fill: '#7A7A79' });
    const vs = txt(g_(p), 0, 30, '<', 110);
    const rdG = g_(p);
    frameTop(rdG, 300, 220, 'round');
    lidTop(rdG, 130);
    const easyT = txt(p, 900, 600, '간단', 70, { fill: C.navy });
    const card = g_(p);
    rect(card, -330, -280, 660, 520, { fill: '#fff', rx: 30 });
    const cks = ['빠지지 않는다', '다루기 쉽다', '만들기 간단'].map((s, k) => {
      txt(card, 40, -150 + k * 150 + 22, s, 60);
      rect(card, -280, -150 + k * 150 - 40, 80, 80, { fill: '#F3F3F3', rx: 12 });
      return drawn(card, `M -268 ${-150 + k * 150} L -244 ${-150 + k * 150 + 26} L -200 ${-150 + k * 150 - 30}`, { stroke: OK, 'stroke-width': 16 });
    });
    const pick = g_(p);
    tag(pick, { text: '고른 결과', w: 340, h: 100, size: 64, fill: '#FFF3B0' });
    idle(pick, 'bob', { amp: 3, period: 0.5 });
    A.choice = { sqG, ledgeT, vs, rdG, easyT, card, cks, pick };
  }
  { // 19 bye — next time you see one on the street, remember why it is round.
    const p = st.layer(L, 'bye'); panel(p);
    rect(p, 0, 330, 1800, 300, { fill: PAVE, rx: 18 });
    for (let k = 1; k < 12; k++) path(p, `M ${k * 150} 340 L ${k * 150} 620`, { stroke: PAVE_L, 'stroke-width': 6 });
    const lid = at(p, 1000, 500);
    lidSlant(lid, 175, 64);
    const h = host(p, 300, 260, 0.75);
    const dots = [[150, 150, 18], [210, 90, 26]].map(([dx, y, r]) => { const g = g_(p); circ(g, 0, 0, r, { fill: '#fff' }); return { g, dx, y }; });
    const cloud = g_(p);
    sv('ellipse', { cx: 0, cy: 0, rx: 300, ry: 190, fill: '#fff', stroke: '#3C3C3C', 'stroke-width': 7 }, cloud);
    lidTop(at(cloud, -110, 0), 110);
    const b = bulb(at(cloud, 140, 30, 0.55));
    idle(b.rays, 'pulse', { amp: 4, period: 0.4, cx: 0, cy: -60 });
    A.bye = { h, dots, cloud, b };
  }

  // Motion runs only in the first st.MOVE of each scene; the rest holds still. Scenes are hard cuts: the
// first entrance of each scene starts before local 0 (window from -LEAD), so the cut already shows a picture.
  const LEAD = 0.3;
  function anim(ev, local) {
    const u = clamp(local / st.MOVE), q = sm(u);
    const a = A[ev];
    if (ev === 'street') {
      const x = lerp(250, 1400, q), y = 250 - 14 * Math.abs(Math.sin(q * Math.PI * 7));
      a.h.pose('base').expr(u > 0.5 ? 'joy' : 'base');
      a.h.el.setAttribute('transform', `translate(${x.toFixed(1)} ${y.toFixed(1)}) scale(0.75)`);
      place(a.lines, x - 230, 260);
      fade(a.lines, u < 1 ? 1 : 0);
    } else if (ev === 'always') {
      a.h.act('enter', pr(u, -LEAD, 0.25));
      a.h.pose(u < 0.3 ? 'base' : 'point').expr(u < 0.55 ? 'base' : 'surprise');
      show(a.lidG, 'pop', pr(u, 0.1 - LEAD, 0.45), 1150, 340);
      draw(a.ring, pr(u, 0.45, 0.85));
    } else if (ev === 'everywhere') {
      a.homes.forEach((o, k) => show(o.el, 'slide', pr(u, k * 0.12 - LEAD, k * 0.12 + 0.35), o.x, 380, 1, 0, { from: 'r', dist: 220 }));
      a.lids.forEach((o, k) => show(o.el, 'pop', pr(u, 0.3 + k * 0.15, 0.5 + k * 0.15), o.x, 520));
      a.pins.forEach((o, k) => show(o.el, 'slide', pr(u, 0.45 + k * 0.15, 0.65 + k * 0.15), o.x, 470, 0.9, 0, { from: 'u', dist: 160 }));
    } else if (ev === 'squares') {
      a.parts.forEach(([g, from], k) => show(g, 'slide', pr(u, k * 0.1 - LEAD, k * 0.1 + 0.35), 0, 0, 1, 0, { from, dist: 120 }));
      show(a.lid, 'pop', pr(u, 0.4, 0.7), 880, 320);
      draw(a.ring, pr(u, 0.6, 0.85));
      show(a.q, 'pop', pr(u, 0.78, 1), 1190, 200);
    } else if (ev === 'pretty') {
      a.h.act('enter', pr(u, -LEAD, 0.25));
      a.h.pose(u < 0.15 ? 'base' : 'think');
      a.dots.forEach((d, k) => show(d.g, 'pop', pr(u, 0.15 + k * 0.08 - LEAD, 0.35 + k * 0.08), d.x, d.y));
      show(a.cloud, 'pop', pr(u, 0.3, 0.6), 1100, 290);
      a.sp.forEach((g, k) => fade(g, pr(u, 0.5 + k * 0.08, 0.6 + k * 0.08)));
      show(a.q, 'pop', pr(u, 0.7, 0.95), 1560, 180);
    } else if (ev === 'reason') {
      show(a.lid, 'pop', pr(u, -LEAD, 0.3), 380, 300, 1, lerp(-90, 0, eo(pr(u, -LEAD, 0.4))));
      show(a.t1, 'fade', pr(u, 0.15, 0.35), 380, 580);
      show(a.ar, 'slide', pr(u, 0.3, 0.55), 850, 300, 1, 0, { from: 'l', dist: 120 });
      show(a.b.G, 'pop', pr(u, 0.5, 0.75), 1340, 330);
      a.b.ray.forEach((r, k) => draw(r, pr(u, 0.68 + k * 0.03, 0.8 + k * 0.03)));
      show(a.t2, 'fade', pr(u, 0.7, 0.9), 1340, 580);
    } else if (ev === 'chapter1') {
      show(a.bd, 'pop', pr(u, -LEAD, 0.25), 230, 360);
      fade(a.eyebrow, pr(u, 0.1 - LEAD, 0.3));
      show(a.title, 'slide', pr(u, 0.15 - LEAD, 0.45), 1010, 400, 1, 0, { from: 'r', dist: 200 });
      draw(a.under, pr(u, 0.4, 0.7));
      fade(a.mini, pr(u, 0.55, 0.7));
      place(a.mlid, 0, lerp(-110, -15, eo(pr(u, 0.6, 0.85))));
      fade(a.ok, pr(u, 0.85, 1));
    } else if (ev === 'deep') {
      a.h.act('enter', pr(u, 0, 0.18));
      a.h.pose(u < 0.4 ? 'base' : 'surprise');
      const tl_ = sm(pr(u, 0.15, 0.4)), dr = eo(pr(u, 0.4, 0.72));
      place(a.lid, 900, lerp(262, 515, dr), 1, lerp(0, 84, tl_));
      place(a.lines, 900, lerp(262, 515, dr));
      fade(a.lines, dr > 0.05 && dr < 0.98 ? 1 : 0);
      show(a.w, 'pop', pr(u, 0.68, 0.88), 1330, 170);
      fade(a.wt, pr(u, 0.78, 0.95));
    } else if (ev === 'width') {
      a.dia.forEach((el, k) => draw(el, pr(u, k * 0.18, k * 0.18 + 0.3)));
      show(a.plL, 'slide', pr(u, 0, 0.3), 1300 - 228, 330, 1, 0, { from: 'l', dist: 140 });
      show(a.plR, 'slide', pr(u, 0, 0.3), 1300 + 228, 330, 1, 0, { from: 'r', dist: 140 });
      place(a.lid, 1300, 330, 1, lerp(0, 150, sm(pr(u, 0.15, 1))));
      fade(a.ar, pr(u, 0.35, 0.55));
      fade(a.lb, pr(u, 0.5, 0.7));
    } else if (ev === 'diameter') {
      a.lids.forEach((o, k) => {
        show(o.g, 'pop', pr(u, k * 0.12 - LEAD, k * 0.12 + 0.3), o.x, 280, 1, lerp(0, o.a, sm(pr(u, 0.25, 0.7))));
        draw(o.d, pr(u, 0.15 + k * 0.08, 0.35 + k * 0.08));
        show(o.ru, 'slide', pr(u, 0.5 + k * 0.08, 0.7 + k * 0.08), o.x, 570, 1, 0, { from: 'd', dist: 90 });
      });
      a.eq.forEach((e, k) => fade(e, pr(u, 0.75 + k * 0.05, 0.85 + k * 0.05)));
      fade(a.lb, pr(u, 0.85, 1));
    } else if (ev === 'catch') {
      const [x0, x1, x2] = a.X;
      show(a.flat, 'pop', pr(u, 0.02, 0.28), x0, 300);
      show(a.up, 'fade', pr(u, 0.25, 0.4), x1, 300, 1, lerp(-40, 60, sm(pr(u, 0.3, 0.62))));
      show(a.tilt, 'fade', pr(u, 0.5, 0.62), x2, 300, 1, lerp(20, -35, sm(pr(u, 0.55, 0.85))));
      a.oks.forEach((ok, k) => fade(ok, pr(u, [0.3, 0.62, 0.86][k], [0.38, 0.7, 0.94][k])));
      a.labels.forEach((lb, k) => fade(lb, pr(u, [0.05, 0.3, 0.52][k], [0.18, 0.42, 0.64][k])));
    } else if (ev === 'squareIdea') {
      show(a.sq, 'pop', pr(u, -LEAD, 0.2), 480, 340, 1, lerp(-25, 0, eo(pr(u, -LEAD, 0.3))));
      draw(a.side, pr(u, 0.12, 0.3));
      fade(a.sideT, pr(u, 0.22, 0.32));
      draw(a.diag, pr(u, 0.32, 0.55));
      fade(a.diagT, pr(u, 0.45, 0.55));
      show(a.bS, 'slide', pr(u, 0.52, 0.68), 1100, 260, 1, 0, { from: 'r', dist: 260 });
      show(a.bD, 'slide', pr(u, 0.62, 0.78), 1100, 440, 1, 0, { from: 'r', dist: 260 });
      show(a.gt, 'pop', pr(u, 0.8, 0.95), 1660, 350);
    } else if (ev === 'squareFall') {
      show(a.fr, 'fade', pr(u, -LEAD, 0.15), 520, 350);
      const rot = lerp(0, 45, sm(pr(u, 0.2, 0.5))), fall = eo(pr(u, 0.52, 0.75));
      show(a.bar, 'slide', pr(u, 0, 0.18), 520, 350 + 20 * fall, lerp(1, 0.55, fall), rot, { from: 'u', dist: 200 });
      a.bar.setAttribute('opacity', (clamp(u * 6) * (1 - 0.8 * fall)).toFixed(3));
      draw(a.dg, pr(u, 0.12, 0.3));
      show(a.ar, 'fade', pr(u, 0.25, 0.4), 520, 350, 1, lerp(0, 45, sm(pr(u, 0.2, 0.5))));
      show(a.x, 'pop', pr(u, 0.72, 0.85), 1150, 330);
      fade(a.xt, pr(u, 0.8, 0.95));
      a.h.act('enter', pr(u, 0.05, 0.25));
      a.h.pose(u < 0.7 ? 'think' : 'surprise').expr(u < 0.7 ? 'base' : 'surprise');
    } else if (ev === 'triangle') {
      show(a.tri, 'pop', pr(u, -LEAD, 0.2), 420, 360, 1, lerp(-30, 0, eo(pr(u, -LEAD, 0.3))));
      draw(a.wSide, pr(u, 0.15, 0.32));
      draw(a.wHeight, pr(u, 0.3, 0.47));
      fade(a.wT, pr(u, 0.4, 0.5));
      show(a.gr, 'fade', pr(u, 0.4, 0.55), 1260, 0);
      const fall = eo(pr(u, 0.62, 0.86));
      show(a.drop, 'slide', pr(u, 0.48, 0.6), 1260, lerp(340, 640, fall), 1, 0, { from: 'u', dist: 180 });
      a.drop.setAttribute('opacity', (clamp(pr(u, 0.48, 0.52)) * (1 - 0.7 * fall)).toFixed(3));
      show(a.x, 'pop', pr(u, 0.84, 0.97), 1650, 220);
    } else if (ev === 'safe') {
      show(a.lid, 'pop', pr(u, -LEAD, 0.2), 480, 340, 1, lerp(0, 300, sm(pr(u, 0, 1))));
      a.dia.forEach((d, k) => draw(d, pr(u, 0.12 + k * 0.1, 0.25 + k * 0.1)));
      show(a.sh, 'pop', pr(u, 0.4, 0.6), 1130, 330);
      draw(a.ck, pr(u, 0.58, 0.75));
      a.h.act('enter', pr(u, 0.3, 0.5));
      a.h.pose(u < 0.6 ? 'point' : 'joy').expr(u < 0.6 ? 'base' : 'joy');
      a.sp.forEach((g, k) => show(g, 'pop', pr(u, 0.7 + k * 0.06, 0.8 + k * 0.06), g.__x, g.__y));
    } else if (ev === 'recap') {
      show(a.tg, 'slide', pr(u, -LEAD, 0.15), 230, 90, 1, 0, { from: 'l', dist: 200 });
      show(a.fr, 'pop', pr(u, -LEAD + 0.05, 0.2), 480, 400);
      show(a.lid, 'fade', pr(u, 0.15, 0.3), 480, lerp(240, 400, eo(pr(u, 0.15, 0.45))), 1, lerp(0, 200, sm(pr(u, 0.15, 0.6))));
      fade(a.ok, pr(u, 0.48, 0.58));
      a.rows.forEach((r, k) => show(r, 'slide', pr(u, 0.4 + k * 0.17, 0.58 + k * 0.17), 1250, 300 + k * 200, 1, 0, { from: 'r', dist: 220 }));
      show(a.ar, 'pop', pr(u, 0.55, 0.7), 1250, 400);
    } else if (ev === 'handle') {
      const roll = sm(pr(u, 0.05, 0.6)), x = lerp(220, 900, roll);
      place(a.wheel, x, 470, 1, (x - 220) / 150 * 180 / Math.PI);
      fade(a.wheel, clamp(pr(u, -LEAD, 0.05)));
      place(a.h.el, x - 260, 400, 0.7);
      a.h.pose(u < 0.6 ? 'point' : 'joy').expr(u < 0.6 ? 'base' : 'joy');
      fade(a.trail, pr(u, 0.1, 0.2) * (1 - pr(u, 0.55, 0.65)));
      place(a.trail, x - 200, 470);
      show(a.fr, 'fade', pr(u, -LEAD, 0.1), 1450, 380);
      show(a.small, 'pop', pr(u, 0.55, 0.7), 1450, lerp(200, 380, eo(pr(u, 0.62, 0.85))), 1, lerp(0, 160, sm(pr(u, 0.55, 0.85))));
      fade(a.ok, pr(u, 0.85, 0.95));
    } else if (ev === 'choice') {
      show(a.sqG, 'slide', pr(u, -LEAD, 0.15), 300, 330, 1, 0, { from: 'l', dist: 200 });
      fade(a.ledgeT, pr(u, 0.1, 0.2));
      show(a.vs, 'pop', pr(u, 0.15, 0.25), 620, 330);
      show(a.rdG, 'pop', pr(u, 0.2, 0.35), 900, 330);
      fade(a.easyT, pr(u, 0.3, 0.4));
      show(a.card, 'slide', pr(u, 0.38, 0.52), 1460, 340, 1, 0, { from: 'r', dist: 240 });
      a.cks.forEach((c, k) => draw(c, pr(u, 0.5 + k * 0.1, 0.6 + k * 0.1)));
      show(a.pick, 'pop', pr(u, 0.85, 0.97), 1460, 690);
    } else if (ev === 'bye') {
      const x = lerp(300, 700, sm(pr(u, 0, 0.5)));
      a.h.el.setAttribute('transform', `translate(${x.toFixed(1)} ${(260 - 12 * Math.abs(Math.sin(pr(u, 0, 0.5) * Math.PI * 4))).toFixed(1)}) scale(0.75)`);
      a.h.pose(u < 0.5 ? 'base' : 'joy').expr(u < 0.5 ? 'base' : 'joy');
      a.dots.forEach((d, k) => show(d.g, 'pop', pr(u, 0.45 + k * 0.06, 0.55 + k * 0.06), x + d.dx, d.y));
      show(a.cloud, 'pop', pr(u, 0.55, 0.75), 1300, 220);
      a.b.ray.forEach((r, k) => draw(r, pr(u, 0.75 + k * 0.025, 0.85 + k * 0.025)));
    }
  }

  return st.mount(L, anim);
}
