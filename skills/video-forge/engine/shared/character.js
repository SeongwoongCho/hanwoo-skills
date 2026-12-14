// Flat characters for both families (the 3D family puts them on the overlay SVG).
// Same names and shapes as the hand runtime (limb, face, BODY, character) plus rig():
//
//   const r = rig(p, { level: 'L2', x: 540, y: 415, s: 1, body: 'round' });
//   r.pose('point'); r.expr('joy'); r.act('enter', u); r.arm('R', [250, -40]); r.hold(el, 'R');
//
// Levels: L0 sticker (one picture: enter, nod, bounce), L1 pose swaps (+ pose), L2 rig
// (+ expr, arm, hold). Calling something the level cannot do throws and says what is missing.
// L0 and L1 take picture files (character.assets.sprites, one per pose) as <image>; without
// pictures they draw the code character.
import { sv, g_, path, circ, rect, style, paint, lw } from './svg.js';
import { currentSpec, hasPageSpec } from './spec.js';
import { clamp, eo, bo } from './ease.js';

export const POSES = ['base', 'point', 'surprise', 'think', 'joy'];
export const EXPRESSIONS = POSES;
export const ACTIONS = ['enter', 'nod', 'bounce'];
export const LEVELS = ['L0', 'L1', 'L2'];
const CAN = {
  L0: new Set(['act']),
  L1: new Set(['act', 'pose']),
  L2: new Set(['act', 'pose', 'expr', 'arm', 'hold']),
};

// What a level can do (pure, for tests and doctor output).
export function levelCan(level, what) {
  if (!CAN[level]) throw new Error(`unknown character level "${level}" (use ${LEVELS.join('|')})`);
  return CAN[level].has(what);
}

// Arms (hand position, body-centre units) and face for each pose.
export const POSE_TABLE = {
  base: { armL: [-230, 190], armR: [230, 190], expr: 'base' },
  point: { armL: [-230, 190], armR: [285, -45], expr: 'base' },
  surprise: { armL: [-255, -150], armR: [255, -150], expr: 'surprise' },
  think: { armL: [-230, 190], armR: [70, 40], expr: 'think' },
  joy: { armL: [-275, -70], armR: [275, -70], expr: 'joy' },
};

// Limb: a thick ink line covered by a thinner white line makes an outlined tube.
export function limb(p, d, tube = 40) {
  const a = path(p, d, { 'stroke-width': tube + 2 * style().line });
  const b = path(p, d, { stroke: paint('white', 'paper'), 'stroke-width': tube });
  return [a, b];
}

const armPath = (side, h) => {
  const sx = side === 'L' ? -110 : 110;
  return `M ${sx} 60 C ${h[0] * 0.6} ${h[1] * 0.5} ${h[0] * 0.95} ${h[1] * 0.8} ${h[0]} ${h[1]}`;
};

// Face: two eyes with highlights, a mouth and one brow. s scales it. expr picks the expression.
export function face(p, cx, cy, s = 1, expr = 'base') {
  const ink = style().ink, line = style().line;
  // eyes: palette "eye", else the ink
  const dark = paint('eye'), white = paint('white', 'paper'), pink = paint('pink');
  const G = expr === 'base' ? p : g_(p);
  if (expr === 'base' || expr === 'point') {
    for (const dx of [-46, 46]) {
      sv('ellipse', { cx: cx + dx * s, cy, rx: 19 * s, ry: 24 * s, fill: dark }, G);
      circ(G, cx + dx * s - 6 * s, cy - 9 * s, 6.5 * s, { fill: white, stroke: 'none' });
    }
    sv('ellipse', { cx, cy: cy + 46 * s, rx: 15 * s, ry: 18 * s, fill: pink, stroke: ink, 'stroke-width': line }, G);
    path(G, `M ${cx + 26 * s} ${cy - 58 * s} q ${20 * s} ${-16 * s} ${40 * s} 0`, {});
  } else if (expr === 'joy') {
    for (const dx of [-46, 46])
      path(G, `M ${cx + (dx - 20) * s} ${cy + 6 * s} q ${20 * s} ${-30 * s} ${40 * s} 0`, { 'stroke-width': line * 1.1 });
    path(G, `M ${cx - 32 * s} ${cy + 34 * s} Q ${cx} ${cy + 86 * s} ${cx + 32 * s} ${cy + 34 * s} Z`, { fill: pink });
    for (const dx of [-80, 80])
      sv('ellipse', { cx: cx + dx * s, cy: cy + 30 * s, rx: 16 * s, ry: 9 * s, fill: pink, opacity: 0.7 }, G);
  } else if (expr === 'surprise') {
    for (const dx of [-46, 46]) {
      sv('ellipse', { cx: cx + dx * s, cy, rx: 23 * s, ry: 30 * s, fill: dark }, G);
      circ(G, cx + dx * s - 7 * s, cy - 11 * s, 7.5 * s, { fill: white, stroke: 'none' });
      path(G, `M ${cx + (dx - 22) * s} ${cy - 62 * s} q ${22 * s} ${-18 * s} ${44 * s} 0`, {});
    }
    sv('ellipse', { cx, cy: cy + 56 * s, rx: 17 * s, ry: 24 * s, fill: dark, stroke: ink, 'stroke-width': line }, G);
  } else if (expr === 'think') {
    for (const dx of [-46, 46]) {
      sv('ellipse', { cx: cx + dx * s, cy, rx: 19 * s, ry: 24 * s, fill: dark }, G);
      circ(G, cx + dx * s + 5 * s, cy - 12 * s, 6.5 * s, { fill: white, stroke: 'none' });
    }
    path(G, `M ${cx - 16 * s} ${cy + 50 * s} L ${cx + 20 * s} ${cy + 42 * s}`, {});
    path(G, `M ${cx + 24 * s} ${cy - 66 * s} q ${20 * s} ${-12 * s} ${42 * s} 4`, {});
    path(G, `M ${cx - 66 * s} ${cy - 50 * s} L ${cx - 26 * s} ${cy - 54 * s}`, {});
  } else {
    throw new Error(`unknown expression "${expr}" (use ${EXPRESSIONS.join('|')})`);
  }
  return G;
}

// Body shapes, centred at (0, 0), about 130 x 180 in half-size. Add one for a new channel.
export const BODY = {
  // The engine default: a neutral rounded blob with a soft highlight.
  round(p, fill = paint('mint'), shine = paint('white', 'paper')) {
    path(p, 'M 0 -186 C 104 -186 146 -110 146 -6 C 146 110 102 180 0 180 C -102 180 -146 110 -146 -6 C -146 -110 -104 -186 0 -186 Z',
         { fill });
    path(p, 'M -96 -92 Q -88 -132 -52 -148', { stroke: shine, 'stroke-width': lw(14), opacity: 0.8 });
  },
  // A sheet with the top right corner folded.
  sheet(p, fill = paint('paper'), fold = paint('paper2')) {
    path(p, 'M -132 -186 L 60 -186 L 132 -114 L 132 154 Q 132 180 106 180 L -106 180 Q -132 180 -132 154 Z',
         { fill });
    path(p, 'M 60 -186 L 60 -114 L 132 -114', { fill: fold });
  },
  // A rolled scroll with caps top and bottom.
  scroll(p, fill = paint('paper'), cap = paint('paper2')) {
    rect(p, -108, -160, 216, 322, { fill });
    rect(p, -142, -198, 284, 62, { fill: cap, rx: 31 });
    rect(p, -142, 138, 284, 62, { fill: cap, rx: 31 });
  },
  // A bound book with stitches on the spine.
  book(p, fill = paint('book', 'paper'), spine = paint('navy'), thread = paint('gold')) {
    rect(p, -136, -190, 272, 380, { fill, rx: 18 });
    rect(p, -136, -190, 62, 380, { fill: spine, rx: 18 });
    for (const y of [-126, -36, 54, 144])
      path(p, `M -105 ${y - 16} L -105 ${y + 16}`, { stroke: thread, 'stroke-width': lw(11) });
  },
};

const defaultBody = () => (hasPageSpec() && currentSpec().has('/character/knobs/body') ? currentSpec().get('/character/knobs/body') : 'round');

// The standard sample scenes run with any format's spec, but a body a format adds (BODY.x = ...) lives in
// that format's episode scene code. Sample scenes turn this on: an unknown body is drawn as the engine
// default 'round' with a console warning. Off (episode scenes): an unknown body throws.
let BODY_FALLBACK = false;
export function allowBodyFallback(on = true) { BODY_FALLBACK = !!on; }
export function bodyFallback() { return BODY_FALLBACK; }

// The body to draw for a name (pure apart from BODY): { name, fellBack }.
export function pickBody(body, fallback = BODY_FALLBACK) {
  if (BODY[body]) return { name: body, fellBack: false };
  if (!fallback) throw new Error(`unknown body "${body}" (have ${Object.keys(BODY).join('|')})`);
  return { name: 'round', fellBack: true };
}

function drawBody(B, body, bodyArgs) {
  const pick = pickBody(body);
  if (pick.fellBack) {
    console.warn(`video-forge: body "${body}" is not in the engine (the format's scene code adds it); sample scene draws "round"`);
    bodyArgs = [];
  }
  const fn = BODY[pick.name];
  fn(B, ...bodyArgs);
  // outline every body piece once more so it covers the arm lines
  B.querySelectorAll('path, rect').forEach((e) => {
    if (!e.getAttribute('stroke')) { e.setAttribute('stroke', style().ink); e.setAttribute('stroke-width', style().line); }
    e.setAttribute('stroke-linejoin', 'round');
  });
}

// One character, same call as the hand runtime:
//   character(p, { x, y, s, body, armL: [-230, 190], armR: [230, 190] })
// armL/armR are hand positions relative to the body centre. expr (new) picks the face.
export function character(p, { x = 540, y = 415, s = 1, body = defaultBody(), bodyArgs = [],
                               armL = [-230, 190], armR = [230, 190], face: fy = -30, expr = 'base' } = {}) {
  const G = g_(p, { transform: `translate(${x} ${y}) scale(${s})` });
  limb(G, armPath('L', armL));
  limb(G, armPath('R', armR));
  const B = g_(G);
  drawBody(B, body, bodyArgs);
  face(G, 0, fy, 1, expr);
  circ(G, armL[0], armL[1], 30);
  circ(G, armR[0], armR[1], 30);
  return G;
}

// Picture for a pose from opts.sprites or character.assets.sprites (paths relative to the scene folder):
// the pose's own file, else the base picture as a stand-in (so one character never mixes pictures
// and code drawing), else none (the code character is drawn). Pure.
export function pickSprite(sprites, pose) {
  if (sprites && sprites[pose]) return { href: sprites[pose], standIn: false };
  if (sprites && sprites.base) return { href: sprites.base, standIn: true };
  return { href: null, standIn: false };
}

// Default place and picture size of rig(): the middle of the art band (flat2d) or of the canvas
// (three3d draws on the canvas-sized overlay); pictures scale with the band height (830 px -> 320 x 400). Pure.
export function rigDefaults(canvas, art, family) {
  const band = family !== 'three3d' && art && art.h > 0 ? art.h : canvas.h;
  const k = band / 830;
  const r1 = (v) => Math.round(v * 10) / 10;
  return { x: canvas.w / 2, y: band / 2, size: [r1(320 * k), r1(400 * k)] };
}
function pageRigDefaults() {
  if (!hasPageSpec()) return { x: 540, y: 415, size: [320, 400] };
  const sp = currentSpec();
  const art = sp.has('/layout/knobs/art/h_px') ? { h: sp.get('/layout/knobs/art/h_px') } : null;
  const fam = (typeof window !== 'undefined' && window.__FORGE__ && window.__FORGE__.family) || 'flat2d';
  return rigDefaults(sp.canvas, art, fam);
}
function specSprites() {
  return hasPageSpec() && currentSpec().has('/character/assets/sprites') ? currentSpec().get('/character/assets/sprites') : null;
}
function image(p, href, [w, h]) {
  const url = /^([a-z]+:|\/)/i.test(href) ? href : `/job/${href}`;
  const e = sv('image', { href: url, x: -w / 2, y: -h / 2, width: w, height: h, preserveAspectRatio: 'xMidYMid meet' }, p);
  return e;
}

// Action transform at progress u (0..1) for 'enter' | 'nod' | 'bounce' (pure).
export function actState(name, u) {
  u = clamp(u);
  if (name === 'enter') { const k = eo(u); return { tf: `translate(0 ${((1 - k) * 90).toFixed(2)}) scale(${(0.82 + 0.18 * bo(u)).toFixed(4)})`, opacity: clamp(u * 2.5) }; }
  if (name === 'nod') return { tf: `rotate(${(-7 * Math.sin(Math.PI * 2 * u)).toFixed(3)} 0 170)`, opacity: 1 };
  if (name === 'bounce') return { tf: `translate(0 ${(-46 * Math.abs(Math.sin(Math.PI * 2 * u))).toFixed(2)})`, opacity: 1 };
  throw new Error(`unknown action "${name}" (use ${ACTIONS.join('|')})`);
}

// Character rig at a level. opts: { level, x, y, s, body, bodyArgs, sprites: {pose: path}, size: [w, h] }.
export function rig(p, opts = {}) {
  const level = opts.level || (hasPageSpec() ? currentSpec().get('/character/knobs/level') : 'L2');
  if (!LEVELS.includes(level)) throw new Error(`unknown character level "${level}" (use ${LEVELS.join('|')})`);
  const D = pageRigDefaults();
  const { x = D.x, y = D.y, s = 1, body = defaultBody(), bodyArgs = [], size = D.size } = opts;
  const sprites = opts.sprites || specSprites();
  const el = g_(p, { transform: `translate(${x} ${y}) scale(${s})` });
  const A = g_(el);                       // action transform lives here
  const need = (what, call) => {
    if (!CAN[level].has(what)) {
      const lv = LEVELS.find((l) => CAN[l].has(what));
      throw new Error(`character level ${level} cannot ${call}: it needs level ${lv} or higher`);
    }
  };
  const api = { el, level, ready: Promise.resolve() };
  const loads = [];
  api.act = (name, u) => {
    const st = actState(name, u);
    A.setAttribute('transform', st.tf);
    if (st.opacity < 1) A.setAttribute('opacity', st.opacity.toFixed(3)); else A.removeAttribute('opacity');
    return api;
  };

  if (level === 'L0' || level === 'L1') {
    const groups = {};
    const names = level === 'L0' ? ['base'] : POSES;
    const standIns = [];
    for (const n of names) {
      const g = g_(A, n === 'base' ? {} : { style: 'display:none' });
      const { href, standIn } = pickSprite(sprites, n);
      if (standIn) standIns.push(n);
      if (href) {
        const im = image(g, href, size);
        // api.ready resolves when every picture has loaded (the harness does not wait for pictures)
        loads.push(new Promise((ok) => { const i = new Image(); i.onload = i.onerror = ok; i.src = im.getAttribute('href'); }));
      }
      else {
        const pt = POSE_TABLE[n];
        character(g, { x: 0, y: 0, s: 1, body, bodyArgs, armL: pt.armL, armR: pt.armR, expr: pt.expr });
      }
      groups[n] = g;
    }
    api.ready = Promise.all(loads);
    if (standIns.length) console.warn(`character ${level}: no picture for pose ${standIns.join(', ')}; the base picture stands in`);
    let cur = 'base';
    api.pose = (name) => {
      need('pose', `pose('${name}')`);
      if (!groups[name]) throw new Error(`unknown pose "${name}" (use ${POSES.join('|')})`);
      if (name !== cur) { groups[cur].style.display = 'none'; groups[name].style.display = ''; cur = name; }
      return api;
    };
    api.expr = (name) => { need('expr', `expr('${name}')`); return api; };
    api.arm = (side) => { need('arm', `arm('${side}', …)`); return api; };
    api.hold = (e, side) => { need('hold', `hold(el, '${side}')`); return api; };
    return api;
  }

  // L2: arms, face and held props are separate pieces.
  const hands = { L: POSE_TABLE.base.armL.slice(), R: POSE_TABLE.base.armR.slice() };
  const arms = { L: limb(A, armPath('L', hands.L)), R: limb(A, armPath('R', hands.R)) };
  const B = g_(A);
  drawBody(B, body, bodyArgs);
  const F = g_(A);
  let curExpr = null;
  const held = { L: g_(A), R: g_(A) };
  const handDots = { L: circ(A, hands.L[0], hands.L[1], 30), R: circ(A, hands.R[0], hands.R[1], 30) };
  const place = (side) => {
    const h = hands[side];
    for (const e of arms[side]) e.setAttribute('d', armPath(side, h));
    handDots[side].setAttribute('cx', h[0]); handDots[side].setAttribute('cy', h[1]);
    held[side].setAttribute('transform', `translate(${h[0]} ${h[1]})`);
  };
  api.expr = (name) => {
    if (!EXPRESSIONS.includes(name)) throw new Error(`unknown expression "${name}" (use ${EXPRESSIONS.join('|')})`);
    if (name !== curExpr) {
      while (F.firstChild) F.removeChild(F.firstChild);
      face(F, 0, -30, 1, name);
      curExpr = name;
    }
    return api;
  };
  api.arm = (side, h) => {
    if (side !== 'L' && side !== 'R') throw new Error(`arm side must be 'L' or 'R', got ${side}`);
    hands[side] = [h[0], h[1]];
    place(side);
    return api;
  };
  api.pose = (name) => {
    const pt = POSE_TABLE[name];
    if (!pt) throw new Error(`unknown pose "${name}" (use ${POSES.join('|')})`);
    api.arm('L', pt.armL); api.arm('R', pt.armR); api.expr(pt.expr);
    return api;
  };
  api.hold = (e, side = 'R') => {
    if (!held[side]) throw new Error(`hold side must be 'L' or 'R', got ${side}`);
    held[side].appendChild(e);
    return api;
  };
  place('L'); place('R'); api.expr('base');
  return api;
}
