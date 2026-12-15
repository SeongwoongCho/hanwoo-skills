// Test episode "why are manhole covers round", short script, vertical, on the flat2d engine.
// Same picture per sentence as the hand-made scene (scene.hand.js), redrawn with the engine's stage, parts,
// motion and character. Every timing follows the spec: entrances run inside the first rhythm.knobs.move_share
// of each scene (st.MOVE) and hold after it; the parts' repeating motion is the engine's idle registry
// (rhythm.knobs.idle sets its size, period and when it shows); the caption beat, the cut punch, the opening
// still and the slow zoom are applied by the stage from rhythm.knobs. No number of the rhythm is set here.
// Scenes are hard cuts: the first entrance of each scene starts before local 0 (pr(u, -LEAD, b)) or a part
// stands from the start, so a cut already shows a picture.
import { stage, sv, g_, path, rect, circ, txt, clamp, sm, eo, pr, lerp } from '../runtime/stage.js';
import { enter, idle } from '../runtime/motion.js';
import { arrow, tag, question, building, C } from '../runtime/parts.js';
import { rig, BODY, levelCan } from '../runtime/character.js';

const IRON = '#AEB4BA', IRON_D = '#6F777E', HOLE = '#3B4046', PAVE = '#E7E3DA', PAVE_L = '#C9C2B4';
const EARTH = '#D8C6A4', EARTH_D = '#BFA77F', OK = '#4FAF6E', BAD = '#E0574F', HAT = '#F2B533';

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
// Entrance of the engine motion vocabulary (fade | pop | slide) at (x, y).
const show = (el, kind, u, x, y, s = 1, r = 0, o = {}) => {
  const e = enter(kind, u, o);
  place(el, x + e.dx, y + e.dy, s * e.scale, r);
  fade(el, e.opacity);
};
// A stroke that draws itself (entrance kind draw): set u in 0..1.
const drawn = (p, d, a = {}) => path(p, d, { pathLength: 1, 'stroke-dasharray': 1, 'stroke-dashoffset': 1, ...a });
const draw = (el, u) => el.setAttribute('stroke-dashoffset', (1 - enter('draw', u).draw).toFixed(4));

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
// A cover stood on its edge, seen from above: a thick bar.
function bar(p, len, th = 32, fill = IRON) {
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
// Curved arrow round a centre, from angle a0 to a1 (degrees), flattened by ky.
function turnArrow(p, r, a0, a1, ky = 1, color = C.gold) {
  const G = g_(p);
  const pt = (a) => [r * Math.cos((a * Math.PI) / 180), ky * r * Math.sin((a * Math.PI) / 180)];
  const [x0, y0] = pt(a0), [x1, y1] = pt(a1);
  const big = Math.abs(a1 - a0) > 180 ? 1 : 0;
  const arc = drawn(G, `M ${x0.toFixed(1)} ${y0.toFixed(1)} A ${r} ${(ky * r).toFixed(1)} 0 ${big} 1 ${x1.toFixed(1)} ${y1.toFixed(1)}`,
    { stroke: color, 'stroke-width': 14 });
  const t = ((a1 + 90) * Math.PI) / 180, n = ((a1 + 180) * Math.PI) / 180;
  const tip = (dx, dy) => `${(x1 + dx).toFixed(1)} ${(y1 + dy).toFixed(1)}`;
  const head = path(G, `M ${tip(-34 * Math.cos(t) + 22 * Math.cos(n), -34 * ky * Math.sin(t) + 22 * Math.sin(n))} L ${tip(0, 0)} ` +
    `L ${tip(-34 * Math.cos(t) - 22 * Math.cos(n), -34 * ky * Math.sin(t) - 22 * Math.sin(n))}`, { stroke: color, 'stroke-width': 14 });
  return { G, arc, head };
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

export async function init(THREE, renderer, tl) {
  const st = stage(tl, { chip: ['맨홀 뚜껑은', ['왜 ', '둥글게', ' 만들까?']] });
  const L = {}, A = {};
  const host = (p, x, y, s) => rig(p, { x, y, s, body: 'hardhat' });
  // what the spec's character level can do (character.knobs.level)
  const lvl = (h) => ({ pose: levelCan(h.level, 'pose'), expr: levelCan(h.level, 'expr') });
  const pose = (h, name, ex) => {
    const c = lvl(h);
    if (c.pose) h.pose(name);
    if (c.expr && ex) h.expr(ex);
  };

  { // 1 street — someone walks over a round cover on the pavement.
    const p = st.layer(L, 'street');
    rect(p, 40, 470, 1000, 300, { fill: PAVE, rx: 24 });
    for (let k = 1; k < 8; k++) path(p, `M ${40 + k * 125} 480 L ${40 + k * 125} 760`, { stroke: PAVE_L, 'stroke-width': 6 });
    path(p, 'M 50 620 L 1030 620', { stroke: PAVE_L, 'stroke-width': 6 });
    const lid = at(p, 540, 620);
    const li = g_(lid);
    sv('ellipse', { cx: 0, cy: 0, rx: 175, ry: 66, fill: IRON, stroke: C.ink || '#3C3C3C', 'stroke-width': 9 }, li);
    sv('ellipse', { cx: 0, cy: 0, rx: 136, ry: 50, fill: 'none', stroke: IRON_D, 'stroke-width': 7 }, li);
    for (const k of [-2, -1, 0, 1, 2]) path(li, `M ${k * 34 - 18} -34 L ${k * 34 + 18} 34`, { stroke: IRON_D, 'stroke-width': 6 });
    idle(li, 'pulse', { amp: 1.2, period: 0.5 });
    const h = host(p, 380, 285, 1);
    const lines = g_(p);
    for (const y of [-40, 20, 80]) path(lines, `M -40 ${y} L 40 ${y}`, { stroke: C.grey, 'stroke-width': 9 });
    A.street = { h, lines };
  }
  { // 2 squares — paving, buildings and windows are square; only the cover is round.
    const p = st.layer(L, 'squares');
    const bld = g_(p);
    building(at(bld, 0, 0), { w: 300, h: 460, win: C.mint });
    const win = g_(p);
    rect(win, -150, -150, 300, 300, { fill: C.mint, rx: 8 });
    path(win, 'M 0 -150 L 0 150 M -150 0 L 150 0', {});
    const tiles = g_(p);
    for (let k = 0; k < 8; k++) rect(tiles, -480 + k * 120, -54, 108, 108, { fill: PAVE, rx: 6 });
    const lid = g_(p);
    const ring = g_(lid);
    circ(ring, 0, 0, 150, { fill: 'none', stroke: C.gold, 'stroke-width': 12, 'stroke-dasharray': '26 18' });
    idle(ring, 'spin', { period: 2 });
    lidTop(lid, 120);
    const q = g_(p);
    question(q, { size: 150 });
    A.squares = { parts: [[bld, 220, 330, 'l'], [win, 840, 220, 'r'], [tiles, 540, 694, 'd']], lid, q };
  }
  { // 3 ask — why round and not square?
    const p = st.layer(L, 'ask');
    // the question scene sits on a dark board: the one big change of picture at a cut (the references'
    // energy peaks come from whole-picture changes like this, not from small moves)
    rect(p, 0, 0, 1080, 800, { fill: HOLE, rx: 40 });
    const h = host(p, 300, 470, 1);
    const q = g_(p);
    question(q, { size: 200 });
    const sq = g_(p);
    squareTop(sq, 210);
    const rd = g_(p);
    lidTop(rd, 115);
    const vs = txt(p, 830, 470, 'vs', 64, { fill: C.grey });
    A.ask = { h, q, sq, rd, vs };
  }
  // Scenes that dissolve from the one before (no hard cut): they hold a copy of the previous scene's last
  // picture that fades out while their own picture fades in. Both layers carry the same invisible frame box,
  // so the stage fits them alike and the copy sits exactly where the previous picture was.
  const CARRY = { width: 'notfall', diagonal: 'width' };
  const BUILD = {}, POSE = {};
  const frameBox = (p) => rect(p, 0, 0, 1080, 800, { fill: 'none', stroke: 'none' });
  const carryIn = (p, ev) => {
    frameBox(p);
    const prev = CARRY[ev];
    if (!prev) return { own: p };
    const ghost = g_(p);
    const ga = BUILD[prev](ghost);
    return { own: g_(p), ghost, ga, prev };
  };
  const carryAnim = (c, u) => {
    if (!c.ghost) return;
    POSE[c.prev](c.ga, 1);
    fade(c.ghost, 1 - sm(pr(u, 0.02, 0.22)));
    fade(c.own, sm(pr(u, 0, 0.18)));
  };

  BUILD.notfall = (p) => { // 4 notfall — a round cover, however it lies, rests on the rim and does not drop in.
    rect(p, 60, 300, 330, 400, { fill: EARTH, rx: 10 });
    rect(p, 690, 300, 330, 400, { fill: EARTH, rx: 10 });
    rect(p, 390, 300, 300, 400, { fill: HOLE, stroke: 'none' });
    path(p, 'M 60 300 L 390 300 M 690 300 L 1020 300', { 'stroke-width': 12 });
    const lid = g_(p);
    rect(lid, -190, -26, 380, 52, { fill: IRON, rx: 10 });
    for (const k of [-2, -1, 0, 1, 2]) path(lid, `M ${k * 60} -26 L ${k * 60} -8`, { stroke: IRON_D, 'stroke-width': 7 });
    const turn = turnArrow(at(p, 540, 270), 230, 200, 470, 0.22);
    const ok = g_(p);
    tag(at(ok, 830, 130), { text: '안 빠진다', w: 360, h: 110, size: 70 });
    check(ok, 555, 130, 1.4);
    return { lid, turn, ok };
  };
  POSE.notfall = (a, u) => {
    const d = eo(pr(u, 0, 0.45));
    place(a.lid, 540, lerp(150, 270, d), 1, lerp(-30, 0, d));
    draw(a.turn.arc, pr(u, 0.4, 0.85)); fade(a.turn.head, pr(u, 0.8, 0.85));
    show(a.ok, 'pop', pr(u, 0.85, 1), 0, 0);
  };
  BUILD.width = (p) => { // 5 width — a circle is equally wide every way, so a cover stood on edge still spans the opening.
    const c = at(p, 260, 380);
    circ(c, 0, 0, 175, { fill: '#DDE1E5' });
    const dia = [0, 60, 120].map((a) => drawn(at(c, 0, 0, 1, a), 'M -175 0 L 175 0', { stroke: C.gold, 'stroke-width': 14 }));
    const lb = txt(p, 260, 680, '폭이 같다', 72);
    frameTop(at(p, 770, 380), 420, 290, 'round');
    const b = g_(p);
    bar(b, 350);
    const tg = g_(p);
    tag(tg, { text: '걸린다', w: 280, h: 110, size: 70 });
    return { c, dia, lb, b, tg };
  };
  POSE.width = (a, u) => {
    a.dia.forEach((el, k) => draw(el, pr(u, k * 0.15, k * 0.15 + 0.3)));
    fade(a.lb, pr(u, 0.3, 0.45));
    place(a.b, 770, 380, 1, lerp(0, 150, sm(pr(u, 0.3, 1))));
    show(a.tg, 'pop', pr(u, 0.6, 0.8), 770, 670);
  };
  for (const ev of ['notfall', 'width']) {
    const c = carryIn(st.layer(L, ev), ev);
    A[ev] = { c, a: BUILD[ev](c.own) };
  }
  { // 6 diagonal — a square's diagonal is longer than its side, so a square cover stood up and turned slips in.
    const c = carryIn(st.layer(L, 'diagonal'), 'diagonal');
    const p = c.own;
    const s = g_(p);
    squareTop(s, 260);
    const diag = drawn(s, 'M -130 130 L 130 -130', { stroke: BAD, 'stroke-width': 14 });
    const side = drawn(s, 'M -130 160 L 130 160', { stroke: C.gold, 'stroke-width': 14 });
    const sl = txt(p, 250, 640, '변', 72);
    const dl = txt(p, 250, 210, '대각선', 72, { fill: BAD });
    frameTop(at(p, 770, 380), 440, 260, 'square');
    const b = g_(p);
    const bi = bar(b, 300);
    const tg = g_(p);
    tag(tg, { text: '빠진다', w: 280, h: 110, size: 70, fill: '#F9D9D6' });
    A.diagonal = { c, s, diag, side, sl, dl, b, bi, tg };
  }
  { // 7 anyway — a round cover fits whichever way it is turned; a square one has to be lined up.
    const p = st.layer(L, 'anyway');
    frameTop(at(p, 320, 400), 460, 300, 'round');
    const lid = g_(p);
    lidTop(lid, 160);
    const turn = turnArrow(at(p, 320, 400), 215, -150, 60, 1);
    const ok = check(p, 320, 690, 1.2);
    frameTop(at(p, 830, 400), 300, 190, 'square');
    const sq = g_(p);
    squareTop(sq, 200);
    const no = cross(p, 830, 690, 1);
    idle(no, 'sway', { amp: 2, period: 0.4, cx: 0, cy: 0 });
    A.anyway = { lid, turn, ok, sq, no };
  }
  { // 8 roll — stood on its edge, the heavy cover rolls like a wheel; lifting and carrying is hard.
    const p = st.layer(L, 'roll');
    const lift = g_(p);
    path(lift, 'M 60 230 L 560 230', { 'stroke-width': 10 });
    const lh = host(lift, 300, 70, 0.55);
    rect(lift, 170, -110, 260, 34, { fill: IRON, rx: 10 });
    for (const [x, y] of [[180, 0], [420, 10]]) path(lift, `M ${x} ${y} q -14 22 0 30 q 14 -8 0 -30 Z`, { fill: '#9FD3F0', 'stroke-width': 6 });
    const no = cross(lift, 650, 80, 1.3);
    const ok = g_(p);
    check(ok, 960, 330, 1.3);
    path(p, 'M 40 610 L 1040 610', { 'stroke-width': 12 });
    const h = host(p, 30, 445, 0.8);
    const lid = g_(p);
    const face = lidTop(lid, 140);
    const lines = g_(p);
    for (const y of [-50, 0, 50]) path(lines, `M -60 ${y} L 20 ${y}`, { stroke: C.grey, 'stroke-width': 9 });
    const ar = g_(p);
    arrow(ar, { len: 260, dir: 'r' });
    A.roll = { lift, lh, no, ok, h, lid, face, lines, ar };
  }
  { // 9 ledge — but a square cover also stays up if the ledge round the opening is wide enough.
    const p = st.layer(L, 'ledge');
    rect(p, 40, 300, 240, 380, { fill: EARTH, rx: 10 });
    rect(p, 520, 300, 240, 380, { fill: EARTH, rx: 10 });
    rect(p, 280, 340, 240, 340, { fill: HOLE, stroke: 'none' });
    const lw = [rect(p, 280, 340, 20, 340, { fill: EARTH_D }), rect(p, 500, 340, 20, 340, { fill: EARTH_D })];
    rect(p, 280, 302, 240, 38, { fill: IRON, rx: 6 });
    const pt = g_(p);
    const ptr = drawn(pt, 'M 0 0 L 0 90', { stroke: C.gold, 'stroke-width': 12 });
    const lb = txt(pt, 0, -24, '턱', 80);
    frameTop(at(p, 950, 440), 300, 220, 'square');
    const inner = at(p, 950, 440);
    rect(inner, -110, -110, 220, 220, { fill: EARTH_D, rx: 4 });
    const open = rect(inner, -110, -110, 220, 220, { fill: HOLE, rx: 4 });
    const b = at(p, 950, 440, 1, 45);
    bar(b, 220);
    const ok = g_(p);
    check(ok, 950, 680, 1.3);
    A.ledge = { lw, open, ok, pt, ptr, lb };
  }
  { // 10 sum — does not fall in, fits any way round, easy to roll.
    const p = st.layer(L, 'sum');
    const cards = [200, 540, 880].map((x, k) => {
      const g = g_(p);
      rect(g, -150, -200, 300, 400, { fill: C.white || '#fff', rx: 28 });
      const ic = g_(g);
      if (k === 0) {
        rect(ic, -70, -10, 140, 120, { fill: HOLE, stroke: 'none' });
        path(ic, 'M -120 -10 L -70 -10 M 70 -10 L 120 -10', {});
        rect(ic, -96, -40, 192, 30, { fill: IRON, rx: 8 });
        check(ic, 0, -120, 0.8);
      } else if (k === 1) {
        lidTop(ic, 80);
        turnArrow(ic, 115, -150, 120, 1).arc.setAttribute('stroke-dashoffset', 0);
      } else {
        path(ic, 'M -120 120 L 120 120', {});
        lidTop(at(ic, 20, 30), 85);
        for (const y of [-10, 30, 70]) path(ic, `M -125 ${y} L -80 ${y}`, { stroke: C.grey, 'stroke-width': 9 });
      }
      idle(ic, ['bob', 'sway', 'drift'][k], { amp: 1, period: 0.6, phase: k * 0.3 });
      txt(g, 0, 300, ['안 빠짐', '방향 무관', '굴리기'][k], 66);
      return { g, x };
    });
    A.sum = { cards };
  }

  // Motion runs only in the first st.MOVE of each scene (u = local / MOVE); the rest holds still.
  const LEAD = 0.3;
  function anim(ev, local) {
    const u = clamp(local / st.MOVE), q = sm(u);
    const a = A[ev];
    if (ev === 'street') {
      const x = lerp(380, 640, q), y = 285 - 12 * Math.abs(Math.sin(q * Math.PI * 5));
      pose(a.h, 'base', u > 0.6 ? 'joy' : 'base');
      a.h.el.setAttribute('transform', `translate(${x.toFixed(1)} ${y.toFixed(1)})`);
      place(a.lines, x - 250, 285);
      fade(a.lines, u > 0 && u < 1 ? 1 : 0);
    } else if (ev === 'squares') {
      a.parts.forEach(([g, x, y, from], k) => show(g, 'slide', pr(u, k * 0.12 - LEAD, k * 0.12 + 0.3), x, y, 1, 0, { from, dist: 140 }));
      show(a.lid, 'pop', pr(u, 0.35, 0.7), 560, 470);
      show(a.q, 'pop', pr(u, 0.75, 1), 900, 520);
    } else if (ev === 'ask') {
      a.h.act('enter', pr(u, -LEAD, 0.25));
      pose(a.h, u < 0.3 ? 'base' : 'think', u < 0.3 ? 'base' : 'surprise');
      show(a.q, 'pop', pr(u, 0.1 - LEAD, 0.35), 580, 200);
      show(a.sq, 'slide', pr(u, 0.3, 0.6), 830, 260, 1, 0, { from: 'r', dist: 120 });
      fade(a.vs, pr(u, 0.5, 0.65));
      show(a.rd, 'slide', pr(u, 0.55, 0.85), 830, 640, 1, 0, { from: 'r', dist: 120 });
    } else if (ev === 'notfall' || ev === 'width') {
      carryAnim(a.c, u);
      // a carried scene starts its own moves after the dissolve
      POSE[ev](a.a, a.c.ghost ? pr(u, 0.15, 1) : u);
    } else if (ev === 'diagonal') {
      carryAnim(a.c, u);
      show(a.s, 'pop', pr(u, 0.05, 0.25), 250, 380);
      draw(a.side, pr(u, 0.05, 0.2)); fade(a.sl, pr(u, 0.1, 0.2));
      draw(a.diag, pr(u, 0.15, 0.35)); fade(a.dl, pr(u, 0.25, 0.35));
      const r = sm(pr(u, 0.35, 0.7)), f = eo(pr(u, 0.7, 1));
      place(a.b, 770, 380, lerp(1, 0.55, f), lerp(0, 45, r));
      a.bi.querySelector('rect').setAttribute('fill', f > 0.05 ? '#7C838A' : IRON);
      show(a.tg, 'pop', pr(u, 0.75, 0.95), 770, 680);
    } else if (ev === 'anyway') {
      const s = eo(pr(u, 0, 0.8));
      place(a.lid, 320, 400, lerp(1.12, 1, s), lerp(-120, 80, s));
      draw(a.turn.arc, pr(u, 0, 0.6)); fade(a.turn.head, pr(u, 0.55, 0.6));
      fade(a.turn.G, 1 - pr(u, 0.85, 1));
      show(a.ok, 'pop', pr(u, 0.8, 0.95), 320, 690, 1.2);
      show(a.sq, 'fade', pr(u, 0.2, 0.45), 830, 400, 1, lerp(0, 25, sm(pr(u, 0.2, 0.5))));
      show(a.no, 'pop', pr(u, 0.5, 0.7), 830, 690);
    } else if (ev === 'roll') {
      const x = lerp(360, 700, q);
      place(a.lid, x, 470);
      place(a.face, 0, 0, 1, ((x - 360) / 140) * (180 / Math.PI));
      a.h.el.setAttribute('transform', `translate(${(x - 330).toFixed(1)} 445) scale(0.8)`);
      pose(a.h, 'base', u > 0.8 ? 'joy' : 'base');
      pose(a.lh, 'surprise', 'surprise');
      place(a.lines, x - 170, 470);
      fade(a.lines, u > 0 && u < 1 ? 1 : 0);
      show(a.ar, 'slide', pr(u, 0.3, 0.45), 700, 320, 1, 0, { from: 'l', dist: 100 });
      place(a.lift, 0, -6 * Math.abs(Math.sin(u * Math.PI * 6)));
      fade(a.no, pr(u, 0.2, 0.35));
      show(a.ok, 'pop', pr(u, 0.8, 0.95), 0, 0);
    } else if (ev === 'ledge') {
      const w = lerp(20, 70, sm(pr(u, 0.1, 0.6)));
      a.lw[0].setAttribute('width', w.toFixed(1));
      a.lw[1].setAttribute('x', (520 - w).toFixed(1)); a.lw[1].setAttribute('width', w.toFixed(1));
      place(a.pt, 280 + w / 2, 230);
      draw(a.ptr, pr(u, 0, 0.25));
      const o = lerp(220, 130, sm(pr(u, 0.1, 0.6)));
      a.open.setAttribute('x', (-o / 2).toFixed(1)); a.open.setAttribute('y', (-o / 2).toFixed(1));
      a.open.setAttribute('width', o.toFixed(1)); a.open.setAttribute('height', o.toFixed(1));
      show(a.ok, 'pop', pr(u, 0.7, 0.9), 0, 0);
    } else if (ev === 'sum') {
      a.cards.forEach((c, k) => show(c.g, 'pop', pr(u, k * 0.22 - LEAD, k * 0.22 + 0.35), c.x, 400));
    }
  }

  return st.mount(L, anim);
}
