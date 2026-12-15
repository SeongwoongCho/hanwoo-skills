// Part library of the flat2d family. Same names, arguments and return values as the hand runtime;
// line and colors come from the spec (art.knobs.ink, line_px, palette), so the same part draws in
// each format's own style. Colors are palette names (paint('rule', 'grey'): the first name the
// palette has); widths inside parts are ratios of line_px (lw(7) is 7 px at a 9 px line).
// Every part is drawn around (0, 0); place it with g_(p, { transform: 'translate(x y)' }).
// Each part is paired with a default idle motion (PARTS[name].idle). The drawing goes into an inner
// group of the returned group and the idle motion is put on that inner group, so the transform the
// scene gives the returned group never fights it. Pass idle: false to turn it off for one part, or
// idle: { kind, amp, period, phase } to change it. rhythm.knobs.idle sets the size and when it shows.
// Reach inside a part with querySelector, not firstChild / children[k] (the inner group sits between).
import { sv, g_, path, rect, circ, txt, style, paint, lw, pickColor } from '../shared/svg.js';
import { hasPageSpec, currentSpec } from '../shared/spec.js';
import { idle as addIdle } from './motion.js';

// Palette from the spec (the hand runtime's C keys).
export const C = hasPageSpec() ? { ...currentSpec().get('/art/knobs/palette') } : {};

// Outer group + inner group; the inner one carries the idle motion.
function shell(p) {
  const G = g_(p);
  const I = g_(G);
  G.__idleInner = I;
  return { G, I };
}
function withIdle(name, G, opt) {
  if (opt === false) return G;
  const d = { ...PARTS[name].idle, ...(opt && typeof opt === 'object' ? opt : {}) };
  addIdle(G, d.kind, d);
  return G;
}

function drawDoc(p, { w = 320, h = 420, fill = paint('paper3', 'paper2'), lines = 5, torn = 0 } = {}) {
  const { G, I } = shell(p);
  if (torn) {
    const zz = [];
    // zigzag from the right edge back to the left (the hand runtime ran it left to right and crossed the sheet)
    for (let i = 6; i >= 0; i--) zz.push(`${-w / 2 + (i * w) / 6} ${h / 2 - (i % 2 ? torn : 0)}`);
    path(I, `M ${-w / 2} ${-h / 2} L ${w / 2} ${-h / 2} L ${w / 2} ${h / 2 - torn} L ${zz.join(' L ')} Z`, { fill });
  } else {
    rect(I, -w / 2, -h / 2, w, h, { fill });
  }
  for (let k = 0; k < lines; k++)
    path(I, `M ${-w / 2 + 40} ${-h / 2 + 60 + k * 60} L ${w / 2 - 40} ${-h / 2 + 60 + k * 60}`,
         { stroke: paint('rule', 'grey'), 'stroke-width': lw(7) });
  return G;
}

function drawCertificate(p, { w = 300, h = 420, title = '', seal = '인증', band = paint('gold') } = {}) {
  const { G, I } = shell(p);
  rect(I, -w / 2, -h / 2, w, h, { rx: 12 });
  rect(I, -w / 2, -h / 2, w, 72, { fill: band, rx: 12 });
  if (title) txt(I, 0, -h / 2 + 48, title, 34);
  for (let k = 0; k < 3; k++)
    path(I, `M ${-w / 2 + 44} ${-h / 2 + 130 + k * 54} L ${w / 2 - 44} ${-h / 2 + 130 + k * 54}`,
         { stroke: paint('grey'), 'stroke-width': lw(7) });
  circ(I, 0, h / 2 - 90, 42, { fill: paint('seal', 'pink') });
  if (seal) txt(I, 0, h / 2 - 78, seal, 30);
  return G;
}

function drawBuilding(p, { w = 340, h = 340, label = '', win = paint('mint'), door = paint('navy') } = {}) {
  const { G, I } = shell(p);
  rect(I, -w / 2, -h / 2, w, h, { rx: 10 });
  path(I, `M ${-w / 2 - 20} ${-h / 2} L 0 ${-h / 2 - 110} L ${w / 2 + 20} ${-h / 2}`, { fill: paint('roof', 'white') });
  for (const [cx, cy] of [[-90, -60], [0, -60], [90, -60], [-90, 50], [90, 50]])
    rect(I, cx - 36, cy - 40, 72, 80, { fill: win, rx: 6 });
  rect(I, -46, 30, 92, h / 2 - 30, { fill: door, rx: 8 });
  if (label) txt(p, 0, h / 2 + 70, label, 40);      // the label sits outside the group, as in the hand runtime
  return G;
}

function drawEnvelope(p, { w = 140, h = 92, label = '', fill = paint('paper') } = {}) {
  const { G, I } = shell(p);
  rect(I, -w / 2, -h / 2, w, h, { fill, rx: 8 });
  path(I, `M ${-w / 2} ${-h / 2} L 0 ${h * 0.1} L ${w / 2} ${-h / 2}`, {});
  if (label) txt(I, 0, h / 2 + 40, label, 36);
  return G;
}

// dir: 'r' 'l' 'u' 'd'. both: heads at both ends.
function drawArrow(p, { len = 230, dir = 'r', both = false, w = lw(14), color: c = paint('gold') } = {}) {
  const { G, I } = shell(p);
  const h = 28, a = len / 2;
  const vert = dir === 'u' || dir === 'd';
  const pt = (x, y) => (vert ? `${y} ${x}` : `${x} ${y}`);
  const sign = dir === 'l' || dir === 'u' ? -1 : 1;
  path(I, `M ${pt(-a, 0)} L ${pt(a, 0)}`, { stroke: c, 'stroke-width': w });
  path(I, `M ${pt(a * sign - sign * h, -h)} L ${pt(a * sign, 0)} L ${pt(a * sign - sign * h, h)}`,
       { stroke: c, 'stroke-width': w });
  if (both) path(I, `M ${pt(-a * sign + sign * h, -h)} L ${pt(-a * sign, 0)} L ${pt(-a * sign + sign * h, h)}`,
                 { stroke: c, 'stroke-width': w });
  return G;
}

// Tag colors (pure): the spec's label colors (art.knobs.label_bg / label_fg) as in three3d labels;
// without them the palette white (else paper) and the ink. An explicit fill / color wins.
export function tagColors(art = {}, { fill, color } = {}) {
  const pal = art.palette || {}, ink = art.ink;
  return {
    fill: fill ?? art.label_bg ?? pickColor(pal, ['white', 'paper'], ink),
    color: color ?? art.label_fg ?? ink,
  };
}

function drawTag(p, { text = '', w = 300, h = 68, fill, color, size = 34 } = {}) {
  const { G, I } = shell(p);
  const c = tagColors(hasPageSpec() ? currentSpec().get('/art/knobs') : {}, { fill, color });
  rect(I, -w / 2, -h / 2, w, h, { fill: c.fill, rx: h / 2 });
  if (text) txt(I, 0, h / 4, text, size, { fill: c.color });
  return G;
}

function drawBeforeAfter(p, { gap = 300, w = 180, h = 240, labels = ['전', '후'],
                              fills = [paint('paper'), paint('after', 'paper2')] } = {}) {
  const { G, I } = shell(p);
  [[-gap / 2, fills[0], labels[0]], [gap / 2, fills[1], labels[1]]].forEach(([x, f, lb]) => {
    rect(I, x - w / 2, -h / 2, w, h, { fill: f, rx: 8 });
    if (lb) txt(I, x, h / 2 + 46, lb, 34);
  });
  const a = drawArrow(I, { len: gap - w - 40, color: style().ink, w: lw(10) });
  a.setAttribute('transform', 'translate(0 0)');
  return G;
}

let hatchN = 0;
function drawCrosshatch(p, { w = 500, h = 340, angles = [-26, 26], cols = [paint('hatch_a', 'paper2'), paint('hatch_b', 'paper')], id } = {}) {
  const cid = id || `fg-hatch-${++hatchN}`;
  const { G, I } = shell(p);
  rect(I, -w / 2, -h / 2, w, h, { fill: paint('paper'), rx: 10 });
  const clip = sv('clipPath', { id: cid }, I);
  sv('rect', { x: -w / 2, y: -h / 2, width: w, height: h, rx: 10 }, clip);
  const layers = angles.map((a, k) => {
    const ly = g_(I, { 'clip-path': `url(#${cid})` });
    for (let i = -7; i <= 7; i++)
      path(ly, `M ${i * 46 - w * 0.44} ${-h * 0.68} L ${i * 46 + w * 0.44} ${h * 0.68}`,
           { stroke: cols[k], 'stroke-width': lw(9), transform: `rotate(${a})` });
    return ly;
  });
  rect(I, -w / 2, -h / 2, w, h, { fill: 'none', rx: 10 });
  return { group: G, layers };
}

function drawVat(p, { w = 480, h = 300, fill = paint('mint'), stripe = paint('stripe', 'mint') } = {}) {
  const { G, I } = shell(p);
  rect(I, -w / 2, -h / 2, w, h, { fill, rx: 14 });
  for (let k = 0; k <= 12; k++)
    path(I, `M ${-w / 2 + 20 + (k * (w - 40)) / 12} ${-h / 2 + 10} L ${-w / 2 + 20 + (k * (w - 40)) / 12} ${h / 2 - 10}`,
         { stroke: stripe, 'stroke-width': lw(5) });
  return G;
}

function drawQuestion(p, { size = 190, color: c = paint('gold') } = {}) {
  const { G, I } = shell(p);
  txt(I, 0, size * 0.24, '?', size, { 'font-size': size, stroke: paint('white', 'paper'), 'stroke-width': lw(18), 'paint-order': 'stroke' });
  txt(I, 0, size * 0.24, '?', size, { fill: c });
  return G;
}

// Small dots in a row; returns the circles so the scene can move their cy.
function drawCrumbs(p, { n = 5, x0 = -120, dx = 60, y = 0 } = {}) {
  return Array.from({ length: n }, (_, k) =>
    sv('circle', { cx: x0 + k * dx, cy: y, r: 7 + k, fill: paint('crumb', 'paper2') }, p));
}

// name -> { draw, idle: { kind, amp, period } }. amp and period are multiples of rhythm.knobs.idle
// (amp 1 = amp_px, period 1 = period_s). cx, cy: pivot for sway, spin and pulse.
export const PARTS = {
  doc:          { draw: drawDoc,          idle: { kind: 'sway',  amp: 0.6, period: 1.2, cx: 0, cy: 0 } },
  certificate:  { draw: drawCertificate,  idle: { kind: 'sway',  amp: 0.6, period: 1.4, cx: 0, cy: -150 } },
  building:     { draw: drawBuilding,     idle: { kind: 'pulse', amp: 0.6, period: 1.6, cx: 0, cy: 170 } },
  envelope:     { draw: drawEnvelope,     idle: { kind: 'bob',   amp: 1,   period: 0.9 } },
  arrow:        { draw: drawArrow,        idle: { kind: 'drift', amp: 1.2, period: 0.8 } },
  tag:          { draw: drawTag,          idle: { kind: 'bob',   amp: 0.8, period: 1.1 } },
  beforeAfter:  { draw: drawBeforeAfter,  idle: { kind: 'pulse', amp: 0.5, period: 1.5 } },
  crosshatch:   { draw: drawCrosshatch,   idle: { kind: 'sway',  amp: 0.4, period: 1.8 } },
  vat:          { draw: drawVat,          idle: { kind: 'pulse', amp: 0.5, period: 1.3, cx: 0, cy: 150 } },
  question:     { draw: drawQuestion,     idle: { kind: 'bob',   amp: 1.4, period: 0.8 } },
  crumbs:       { draw: drawCrumbs,       idle: { kind: 'blink', amp: 1,   period: 1.0 } },
};

// Public drawing functions: draw, then register the default idle motion (args.idle overrides it).
export function doc(p, a = {}) { return withIdle('doc', drawDoc(p, a), a.idle); }
export function certificate(p, a = {}) { return withIdle('certificate', drawCertificate(p, a), a.idle); }
export function building(p, a = {}) { return withIdle('building', drawBuilding(p, a), a.idle); }
export function envelope(p, a = {}) { return withIdle('envelope', drawEnvelope(p, a), a.idle); }
export function arrow(p, a = {}) { return withIdle('arrow', drawArrow(p, a), a.idle); }
export function tag(p, a = {}) { return withIdle('tag', drawTag(p, a), a.idle); }
export function beforeAfter(p, a = {}) { return withIdle('beforeAfter', drawBeforeAfter(p, a), a.idle); }
export function crosshatch(p, a = {}) {
  const r = drawCrosshatch(p, a);
  withIdle('crosshatch', r.group, a.idle);
  return r;
}
export function vat(p, a = {}) { return withIdle('vat', drawVat(p, a), a.idle); }
export function question(p, a = {}) { return withIdle('question', drawQuestion(p, a), a.idle); }
// crumbs are loose circles: each gets its own wrapper group with a phase step, so the scene can keep moving cy.
export function crumbs(p, a = {}) {
  const cs = drawCrumbs(p, a);
  if (a.idle !== false) cs.forEach((c, k) => addIdle(c, PARTS.crumbs.idle.kind, { ...PARTS.crumbs.idle, phase: k * 0.17, ...(typeof a.idle === 'object' ? a.idle : {}) }));
  return cs;
}
