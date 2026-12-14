// Test episode "why are manhole covers round", long script, landscape excerpt: the intro (7 sentences)
// and the start of chapter 1 "the shape that does not fall in" (5 sentences), on the flat2d engine.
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
    const p = st.layer(L, 'always');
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
    const p = st.layer(L, 'squares');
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
    const p = st.layer(L, 'reason');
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
  { // 6 three — three reasons, one by one (the three chapters).
    const p = st.layer(L, 'three');
    const titles = [['빠지지 않는', '모양'], ['다루기 쉬운', '모양'], ['둥글지 않아도', '되는 경우']];
    const cards = [330, 900, 1470].map((x, k) => {
      const g = g_(p);
      rect(g, -255, -280, 510, 600, { fill: '#fff', rx: 30 });
      badge(at(g, 0, -190), k + 1);
      titles[k].forEach((line, j) => txt(g, 0, -40 + j * 86, line, 76));
      const ic = at(g, 0, 205);
      if (k === 0) {
        rect(ic, -60, -10, 120, 70, { fill: HOLE, stroke: 'none' });
        path(ic, 'M -130 -10 L -60 -10 M 60 -10 L 130 -10', {});
        rect(ic, -92, -40, 184, 30, { fill: IRON, rx: 8 });
      } else if (k === 1) {
        path(ic, 'M -140 60 L 140 60', {});
        lidTop(at(ic, 0, 0), 58);
        for (const y of [-25, 5, 35]) path(ic, `M -140 ${y} L -90 ${y}`, { stroke: C.grey, 'stroke-width': 8 });
      } else {
        squareTop(at(ic, 0, 0), 120);
      }
      return { g, x };
    });
    A.three = { cards };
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
    } else if (ev === 'three') {
      a.cards.forEach((c, k) => show(c.g, 'pop', pr(u, k * 0.22 - LEAD, k * 0.22 + 0.35), c.x, 330, 1));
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
    }
  }

  return st.mount(L, anim);
}
