// Test episode "why are manhole covers round" in the three3d engine: the same script, narration and
// timeline as the flat2d short (scene names ev match). Every shape is a plain solid made here or an
// engine part; the camera moves only through the named rig of each scene (SHOTS).
// Geometry is kept true: a circle has the same width every way; a square's diagonal is longer than
// its side, so a square cover stood on edge and turned to the diagonal falls through its hole.
import { stage3d } from '../runtime/stage.js';
import { BODY } from '../shared/character.js';
import { rect, path, paint } from '../shared/svg.js';
import { clamp, sm, eo, pr, lerp } from '../shared/ease.js';

// One row per scene, in timeline order. rig = camera rig name; the rest goes to st.shot().
export const SHOTS = [
  { ev: 'street', rig: 'follow', path: [[0, 0.3, 3.0], [0, 0.3, 0.2]], distance: 5.8, height: 3.4, angle_deg: 0 },
  { ev: 'squares', rig: 'pull_back', target: [0, 0.6, 0.2], distance: 11, height: 7.5, amount: 0.3, angle_deg: 20 },
  { ev: 'ask', rig: 'static', target: [0, 0.7, 0.6], distance: 12.5, height: 8, angle_deg: 0 },
  { ev: 'notfall', rig: 'push_in', target: [0, 1.2, 0], distance: 13, height: 9, amount: 0.25, angle_deg: -20 },
  { ev: 'width', rig: 'orbit', target: [0, 2.0, 0], distance: 14, height: 6, angle_deg: -25, sweep_deg: 50 },
  { ev: 'diagonal', rig: 'crane', target: [0, 1.4, 0], distance: 13, height: 7.5, amount: 0.4, angle_deg: 25 },
  { ev: 'anyway', rig: 'push_in', target: [0, 0.9, 0.2], distance: 12, height: 10.5, amount: 0.08, angle_deg: 0 },
  { ev: 'roll', rig: 'static', target: [0.1, 1.2, 0], distance: 18, height: 6, angle_deg: 0 },
  { ev: 'ledge', rig: 'push_in', target: [0, 1.4, 0], distance: 13.5, height: 9, amount: 0.28, angle_deg: 30 },
  { ev: 'sum', rig: 'pull_back', target: [0.4, 0.6, 0], distance: 11.5, height: 9.5, amount: 0.15, angle_deg: 0 },
];

// Our own character: a rounded box wearing a hard hat (same drawing as the flat2d short).
// Its colors are palette names (hat, hat_line, suit, badge) in the episode spec.
BODY.hardhat = (p, fill = paint('suit')) => {
  const HAT = paint('hat');
  rect(p, -132, -150, 264, 330, { fill, rx: 56 });
  path(p, 'M -112 -150 C -112 -262 112 -262 112 -150 Z', { fill: HAT });
  path(p, 'M -12 -246 L -12 -160 M 12 -246 L 12 -160', { stroke: paint('hat_line'), 'stroke-width': 7 });
  rect(p, -158, -164, 316, 28, { fill: HAT, rx: 14 });
  rect(p, -86, 96, 172, 40, { fill: paint('badge'), rx: 20 });
};

const LID_R = 1.12, HOLE_R = 1.0, LID_T = 0.18, PIT = 1.0;   // cover a little wider than its hole
const SQ = 2.2, SQ_HOLE = 2.0;                                // square cover side and its opening
const TAU = Math.PI * 2;
// label colors are spec color names (palette, then materials); note = the spec's label defaults
const ok = { bg: 'ok', color: 'white' }, bad = { bg: 'bad', color: 'white' }, note = {}, mark = { bg: 'hi' };

export async function init(THREE, renderer, tl) {
  const st = stage3d(THREE, renderer, tl, { chip: ['맨홀 뚜껑은', ['왜 ', '둥글게', ' 만들까?']] });
  const { mat } = st;
  const anims = {};

  // ---- building blocks ----
  const box = (w, h, d, color, x = 0, y = 0, z = 0) => {
    const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat(color));
    m.position.set(x, y + h / 2, z);
    m.castShadow = m.receiveShadow = true;
    return m;
  };
  const cyl = (r, h, color, seg = 64) => {
    const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, h, seg), mat(color));
    m.castShadow = m.receiveShadow = true;
    return m;
  };
  // Round cover: an engine disc (idle: turn) with a grip pattern and two lift holes on both faces,
  // so its turning shows. Local frame: faces along y, centre at y = LID_T / 2.
  function lid(r = LID_R) {
    const o = st.part('disc', { r, t: LID_T, color: 'iron' });
    const inner = o.userData.inner;
    for (const s of [1, -1]) {
      const y = LID_T / 2 + s * (LID_T / 2 + 0.006);
      const ring = new THREE.Mesh(new THREE.TorusGeometry(r * 0.8, 0.035, 8, 64), mat('iron_dark'));
      ring.rotation.x = Math.PI / 2; ring.position.y = y; inner.add(ring);
      for (const k of [-2, -1, 0, 1, 2]) {
        const half = Math.sqrt(Math.max(0, (r * 0.66) ** 2 - (k * r * 0.26) ** 2));
        const a = box(0.05, 0.012, 2 * half, 'iron_dark', k * r * 0.26, y - 0.006, 0); inner.add(a);
        const b = box(2 * half, 0.012, 0.05, 'iron_dark', 0, y - 0.006, k * r * 0.26); inner.add(b);
      }
      for (const sx of [-1, 1]) { const d = cyl(r * 0.06, 0.012, 'hole', 24); d.position.set(sx * r * 0.9, y, 0); inner.add(d); }
    }
    return o;
  }
  // Square cover: an engine slab (idle: bob) with a frame line and a grip pattern on top.
  function sqLid(w = SQ) {
    const o = st.part('slab', { w, d: w, t: LID_T, color: 'iron' });
    const inner = o.userData.inner;
    for (const s of [1, -1]) {
      const y = LID_T / 2 + s * (LID_T / 2 + 0.004) - 0.006;
      for (const k of [-1, 0, 1]) {
        inner.add(box(0.05, 0.012, w * 0.6, 'iron_dark', k * w * 0.2, y, 0));
        inner.add(box(w * 0.6, 0.012, 0.05, 'iron_dark', 0, y, k * w * 0.2));
      }
      for (const [x, z, a, b] of [[0, 0.4, 0.8, 0.04], [0, -0.4, 0.8, 0.04], [0.4, 0, 0.04, 0.8], [-0.4, 0, 0.04, 0.8]])
        inner.add(box(w * a + 0.04, 0.012, w * b + 0.04 * (b > 0.5 ? 1 : 0), 'iron_dark', w * x, y, w * z));
    }
    return o;
  }
  // A ground block with a pit (the hole), a dark floor in it. Top surface at y = PIT.
  function pitBlock(kind = 'round', size = HOLE_R, w = 6, d = 6, color = 'pave') {
    const g = new THREE.Group();
    g.add(st.part('holeGround', { w, d, t: PIT, hole: kind, r: size, color }));
    const floor = kind === 'round' ? cyl(size, 0.01, 'hole') : box(2 * size, 0.01, 2 * size, 'hole');
    floor.position.y = 0.01;
    g.add(floor);
    return g;
  }
  // Anchor point for a label: an empty object placed in a parent.
  const anchor = (parent, x, y, z = 0) => { const a = new THREE.Object3D(); a.position.set(x, y, z); parent.add(a); return a; };
  const show = (a, on) => { a.visible = !!on; };
  const charAt = (fx, fy, s) => ({ x: Math.round(st.view.x_px + st.view.w_px * fx), y: Math.round(st.view.y_px + st.view.h_px * fy), s });

  // Upright cover resting across a round hole: its centre sits sqrt(R^2 - r^2) above the rim.
  const CAUGHT_Y = PIT + Math.sqrt(LID_R * LID_R - HOLE_R * HOLE_R);

  // ---- 1 street: a sidewalk of square slabs with one round cover; the camera walks up to it ----
  {
    const ev = 'street', L = st.layer(ev);
    L.add(box(14, 0.05, 30, 'road', -8.2, 0, 0));
    L.add(box(0.35, 0.18, 30, 'pave_dark', -1.45, 0, 0));
    for (let z = -6; z <= 8; z++) for (let x = -1; x <= 1; x++) {
      if (z === 0 && x === 0) continue;
      L.add(box(0.96, 0.08, 0.96, (x + z) % 2 ? 'pave' : 'pave_dark', x, 0, z));
    }
    const cover = lid(0.46); cover.position.set(0, 0.0, 0); L.add(cover);
    const tag = anchor(L, 0, 0.9, 0);
    st.label(ev, tag, '둥근 맨홀 뚜껑', note);
    const who = await st.character({ ev, ...charAt(0.8, 0.6, 0.62) });
    anims[ev] = (u) => {
      who.act('enter', u / 0.12);
      who.pose(u < 0.55 ? 'base' : 'point');
      who.expr(u >= 0.55 ? 'joy' : 'base');
      // walks in from the right edge of the view to its place, stepping until it points
      const at = charAt(lerp(0.926, 0.8, eo(u / 0.3)), 0.6, 0.62);
      const step = (st.view.h_px / 192) * Math.abs(Math.sin(u * 30)) * (u < 0.55 ? 1 : 0);
      who.el.setAttribute('transform', `translate(${at.x.toFixed(1)} ${(at.y - step).toFixed(1)}) scale(${at.s})`);
      show(tag, u > 0.45);
    };
  }

  // ---- 2 squares: square paving, buildings with square windows; one round cover among them ----
  {
    const ev = 'squares', L = st.layer(ev);
    const tiles = [];
    for (let z = -3; z <= 3; z++) for (let x = -3; x <= 3; x++) {
      if (x === 0 && z === 1) continue;
      const t = box(0.94, 0.08, 0.94, (x + z) % 2 ? 'pave' : 'pave_dark', x, 0, z); L.add(t); tiles.push(t);
    }
    const blds = [];
    for (const [x, z, w, h, c] of [[-2.6, -5.5, 2.2, 5.5, 'wall'], [0.2, -6.2, 2.6, 7.5, 'wall2'], [3.0, -5.4, 2.0, 4.6, 'wall']]) {
      const b = new THREE.Group(); b.position.set(x, 0, z);
      b.add(box(w, h, 2, c));
      for (let y = 0.6; y < h - 0.6; y += 1.1) for (const wx of [-w / 4, w / 4]) b.add(box(0.5, 0.6, 0.06, 'glass', wx, y, 1.0));
      L.add(b); blds.push(b);
    }
    const cover = lid(0.46); cover.position.set(0, 0, 1); L.add(cover);
    const tags = [anchor(L, -2.6, 0.5, -4.4), anchor(L, 2.0, 0.1, 1.5), anchor(L, 0, 0.8, 1)];
    st.label(ev, tags[0], '건물·창문 네모', note);
    st.label(ev, tags[1], '보도블록 네모', note);
    st.label(ev, tags[2], '뚜껑만 둥글다', ok);
    anims[ev] = (u) => {
      blds.forEach((b, k) => b.scale.set(1, Math.max(0.001, eo(pr(u, 0.04 + 0.08 * k, 0.24 + 0.08 * k))), 1));
      const pop = eo(pr(u, 0.55, 0.7));
      cover.scale.setScalar(Math.max(0.001, pop * (1 + 0.25 * Math.sin(Math.PI * pr(u, 0.55, 0.8)))));
      // the conclusion label lands as the motion ends (st.MOVE), so the hold after the camera stops is not one still stretch
      show(tags[0], u > 0.25); show(tags[1], u > 0.38); show(tags[2], u > st.MOVE);
    };
  }

  // ---- 3 ask: a square cover and a round cover side by side; a question mark ----
  {
    const ev = 'ask', L = st.layer(ev);
    const sq = sqLid(2.0); sq.position.set(-1.4, 0, 0.6); L.add(sq);
    const rd = lid(1.08); rd.position.set(1.4, 0, 0.6); L.add(rd);
    const q = anchor(L, 0, 2.6, 0.6), a = anchor(L, -1.4, 1.3, 0.6), b = anchor(L, 1.4, 1.3, 0.6);
    st.label(ev, q, '?', { bg: 'navy', color: 'hi', size_px: 110 });
    st.label(ev, a, '네모?', note);
    st.label(ev, b, '둥글게!', note);
    const who = await st.character({ ev, ...charAt(0.5, 0.6, 0.5) });
    anims[ev] = (u) => {
      who.act('enter', u / 0.15);
      who.pose(u < 0.5 ? 'think' : 'surprise');
      sq.position.y = 0.25 * eo(pr(u, 0.1, 0.3)) * (u < 0.5 ? 1 : 0.4);
      rd.position.y = 0.25 * eo(pr(u, 0.5, 0.7));
      show(q, u > 0.05); show(a, u > 0.3); show(b, u > 0.6);
    };
  }

  // ---- 4 notfall: an upright cover over a round hole, turned to several directions: it stays caught ----
  {
    const ev = 'notfall', L = st.layer(ev);
    L.add(pitBlock('round'));
    const hold = new THREE.Group(); L.add(hold);           // turns about the vertical through the hole
    const c = lid(); c.rotation.x = Math.PI / 2; c.position.z = -LID_T / 2; hold.add(c);
    const tag = anchor(L, 0, CAUGHT_Y + LID_R + 0.5, 0), tag2 = anchor(L, 0, PIT + 0.05, 2.0);
    st.label(ev, tag, '어느 방향이든', note);
    st.label(ev, tag2, '안 빠진다', ok);
    anims[ev] = (u) => {
      const drop = eo(pr(u, 0.0, 0.18));
      hold.position.y = lerp(CAUGHT_Y + 2.2, CAUGHT_Y, drop);
      // turns to three directions, holding at each; flat on the rim at the end
      const turn = sm(pr(u, 0.22, 0.38)) * 60 + sm(pr(u, 0.44, 0.6)) * 60;
      hold.rotation.y = (turn * Math.PI) / 180;
      const lay = sm(pr(u, 0.7, 0.86));
      c.rotation.x = Math.PI / 2 * (1 - lay);
      c.position.set(0, -lay * (CAUGHT_Y - PIT), -(LID_T / 2) * (1 - lay));
      show(tag, u > 0.2 && u < 0.7); show(tag2, u > 0.62);
    };
  }

  // ---- 5 width: a cover turning between two parallel plates (same width every way), then dropped upright ----
  {
    const ev = 'width', L = st.layer(ev);
    L.add(pitBlock('round'));
    const UP = PIT + LID_R + 0.35;
    const plates = [-1, 1].map((s) => { const p = box(0.12, 2.9, 1.6, 'gold', 0, 0, 0); const g = new THREE.Group(); g.add(p); g.position.set(s * (LID_R + 0.06), PIT, 0); L.add(g); return g; });
    const spin = new THREE.Group(); L.add(spin);
    const c = lid(); c.rotation.x = Math.PI / 2; c.position.z = -LID_T / 2; spin.add(c);
    const bar = box(2 * LID_R, 0.09, 0.09, 'accent', 0, -0.045, LID_T / 2 + 0.07); spin.add(bar);
    const tag = anchor(L, 0, PIT + 0.05, 1.6), tag2 = anchor(L, 0, PIT + 0.05, 1.6);
    st.label(ev, tag, '폭이 늘 같다', note);
    st.label(ev, tag2, '걸린다', ok);
    anims[ev] = (u) => {
      spin.rotation.z = -TAU * 0.75 * sm(pr(u, 0.05, 0.5));
      const away = sm(pr(u, 0.5, 0.62));
      plates.forEach((g, k) => { g.position.x = (k ? 1 : -1) * (LID_R + 0.06 + 1.6 * away); g.scale.y = Math.max(0.001, 1 - away); });
      spin.position.y = lerp(UP, CAUGHT_Y, eo(pr(u, 0.62, 0.76)));
      show(tag, u < 0.55); show(tag2, u > 0.76);
    };
  }

  // ---- 6 diagonal: square cover over a square hole; diagonal vs side; stood up, turned to the diagonal, falls ----
  {
    const ev = 'diagonal', L = st.layer(ev);
    L.add(pitBlock('square', SQ_HOLE / 2));
    const h = SQ_HOLE / 2;
    const diag = st.part('dashed', { from: [-h, PIT + 0.03, h], to: [h, PIT + 0.03, -h], color: 'bad', r: 0.06 });
    L.add(diag);
    const g = new THREE.Group(); L.add(g);                 // turns about the vertical
    const c = sqLid(); g.add(c);
    const side = box(SQ, 0.07, 0.07, 'gold', 0, LID_T - 0.02, SQ / 2); c.add(side);   // one side of the cover
    const tD = anchor(L, 0.75, PIT + 0.05, 1.25), tS = anchor(c, 0, LID_T + 0.1, SQ / 2 + 0.35), tF = anchor(L, 0, PIT + 0.05, 2.0);
    st.label(ev, tD, '대각선이 더 길다', bad);
    st.label(ev, tS, '변', mark);
    st.label(ev, tF, '빠진다!', bad);
    anims[ev] = (u) => {
      const up = sm(pr(u, 0.3, 0.46)), turn = sm(pr(u, 0.48, 0.6)), fall = clamp((u - 0.64) / 0.16);
      // flat on the rim -> on edge (rotate about x; the pivot is then the cover's centre)
      // -> turned 45 deg to the diagonal -> drops through
      c.rotation.x = (Math.PI / 2) * up;
      c.position.set(0, 0, -(LID_T / 2) * up);
      g.rotation.y = (Math.PI / 4) * turn;          // stood face along x, turned onto the marked diagonal (1, 0, -1)
      // hovers flat above the hole (diagonal and side both in view), stands up just above the rim
      g.position.y = lerp(PIT + 1.0, PIT + SQ / 2 + 0.08, up) - 3.6 * fall * fall;
      show(tD, u > 0.08 && u < 0.66); show(tS, u > 0.16 && u < 0.66); show(tF, u > 0.7);
      diag.visible = side.visible = u < 0.66;
    };
  }

  // ---- 7 anyway: round cover spun and lowered onto its frame at any angle fits; a turned square one does not ----
  {
    const ev = 'anyway', L = st.layer(ev);
    const left = new THREE.Group(), right = new THREE.Group();
    left.position.z = 1.9; right.position.z = -1.9; L.add(left, right);   // round in front (low on screen), square behind
    left.add(pitBlock('round', HOLE_R, 3.2, 3.2));
    right.add(pitBlock('square', SQ_HOLE / 2, 3.2, 3.2));
    const rc = lid(); left.add(rc);
    const sc = sqLid(); right.add(sc);
    const tL = anchor(left, 0, PIT + 0.05, -1.5), tR = anchor(right, 0, PIT + 0.05, 1.5);   // both in the strip between the frames
    st.label(ev, tL, '아무렇게나 OK', ok);
    st.label(ev, tR, '방향을 맞춰야', bad);
    // Both frames stay in view while the camera pushes in toward the round one (SHOTS), which the
    // captions talk about: the turned square cover first comes down askew and lies crooked on the rim,
    // then the round cover, turning all the way down, drops into its frame at whatever angle.
    const TILT = 0.06, SQ_YAW = 0.5;
    const SQ_REST = PIT + (SQ / Math.SQRT2) * Math.sin(TILT);   // the lowest corner on the rim, the far side raised
    anims[ev] = (u) => {
      const s = eo(pr(u, 0.02, 0.2));
      sc.position.y = lerp(PIT + 1.6, SQ_REST, s);
      sc.rotation.set(TILT * s, SQ_YAW, 0);
      const d = eo(pr(u, 0.45, 0.78));
      rc.position.y = lerp(PIT + 0.8, PIT, d);
      rc.rotation.y = 0.7 + TAU * 0.8 * sm(pr(u, 0.25, 0.78));
      show(tR, u > 0.16 && u < 0.72); show(tL, u > 0.74);
    };
  }

  // ---- 8 roll: lifting the heavy cover vs rolling it on its edge like a wheel ----
  {
    const ev = 'roll', L = st.layer(ev);
    L.add(box(12, 0.04, 2.2, 'pave_dark', 0, 0, 0));
    L.add(st.part('dashed', { from: [-4.5, 0.06, 0.9], to: [4.5, 0.06, 0.9], color: 'accent' }));
    const w = new THREE.Group(); L.add(w);                 // the cover's centre
    const c = lid(); c.rotation.x = Math.PI / 2; c.position.z = -LID_T / 2;
    const spin = new THREE.Group(); spin.add(c); w.add(spin);
    const tA = anchor(w, 0, LID_R + 0.3, 0);
    st.label(ev, tA, '들어서 나르기', bad);
    const tB = anchor(w, 0, LID_R + 0.5, 0.01);
    st.label(ev, tB, '굴리면 수월', ok);
    const who = await st.character({ ev, ...charAt(0.2, 0.62, 0.5) });
    const X0 = -1.8, X1 = 2.0;                            // the whole path stays in the static shot
    anims[ev] = (u) => {
      who.act('enter', u / 0.12);
      who.pose(u < 0.4 ? 'surprise' : 'joy');
      const lift = u < 0.4;
      const k = sm(pr(u, 0.4, 0.46));                       // lowered and stood on its edge
      const x = lerp(X0 + 0.3, X1, sm(pr(u, 0.48, 0.92)));
      c.rotation.x = (Math.PI / 2) * k;
      c.position.z = -(LID_T / 2) * k;
      // heavy: held up flat, shaking, barely moving; then rolled like a wheel (angle = distance / radius)
      const shake = lift ? 0.05 * Math.sin(u * 120) * sm(pr(u, 0.05, 0.12)) : 0;
      w.position.set(u < 0.46 ? X0 + 0.3 * pr(u, 0.1, 0.4) : x, lerp(1.7 + shake, LID_R, k), 0);
      spin.rotation.z = -(x - (X0 + 0.3)) / LID_R;
      show(tA, lift && u > 0.06); show(tB, u > 0.5);
    };
  }

  // ---- 9 ledge: a square hole whose ledge widens; the cover on edge at the diagonal now catches ----
  {
    const ev = 'ledge', L = st.layer(ev);
    L.add(pitBlock('square', SQ_HOLE / 2));
    const h = SQ_HOLE / 2, LY = PIT - 0.35;           // ledge strips just below the top
    const strips = [0, 1, 2, 3].map((k) => {
      const g = new THREE.Group(); g.rotation.y = (k * Math.PI) / 2;
      const b = box(SQ_HOLE, 0.12, 1, 'gold', 0, LY, 0); b.position.z = h - 0.5;   // grows inward from the wall
      const s = new THREE.Group(); s.add(b); s.position.z = 0;
      g.add(s); L.add(g); return { g, b };
    });
    const g = new THREE.Group(); L.add(g);
    const c = sqLid(); c.rotation.x = Math.PI / 2; c.position.set(0, 0, -LID_T / 2); g.add(c);   // g = cover centre
    g.rotation.y = -Math.PI / 4;
    const tL = anchor(L, 1.6, PIT + 0.05, 0), tOk = anchor(L, 0, PIT + 0.05, 1.9);   // in front of the pit, clear of the title
    st.label(ev, tL, '넓은 턱', mark);
    st.label(ev, tOk, '안 빠진다', ok);
    // opening 2.0 -> 1.5: its diagonal 2.12 is shorter than the cover side 2.2, so it cannot pass any way
    const E = 0.25;
    anims[ev] = (u) => {
      const e = E * sm(pr(u, 0.08, 0.35));
      for (const s of strips) { s.b.scale.z = Math.max(0.001, e); s.b.position.z = h - e / 2; }
      const d = eo(pr(u, 0.42, 0.66));
      const rest = LY + 0.12 + SQ / 2;                  // bottom corners on the ledge
      g.position.y = lerp(PIT + SQ / 2 + 1.4, rest, d);
      show(tL, u > 0.2); show(tOk, u > 0.66);
    };
  }

  // ---- 10 sum: three small cards in 3D: does not fall in, any direction, rolls ----
  {
    const ev = 'sum', L = st.layer(ev);
    // stacked front to back, so they read top to bottom on the tall screen
    const zs = [-2.2, 0, 2.2];
    const groups = zs.map((z) => { const g = new THREE.Group(); g.position.set(-0.6, 0, z); L.add(g); return g; });
    groups[0].add(pitBlock('round', 0.7, 2.0, 2.0));
    const c0 = lid(0.8); c0.rotation.x = Math.PI / 2; c0.position.set(0, PIT + Math.sqrt(0.64 - 0.49), -LID_T / 2); groups[0].add(c0);
    groups[1].add(pitBlock('round', 0.7, 2.0, 2.0));
    const c1 = lid(0.8); c1.position.y = PIT; groups[1].add(c1);
    groups[2].add(box(2.0, 0.04, 2.0, 'pave_dark'));
    const rl = new THREE.Group(); groups[2].add(rl);
    const c2 = lid(0.8); c2.rotation.x = Math.PI / 2; c2.position.z = -LID_T / 2; rl.add(c2);
    const tags = groups.map((g) => anchor(g, 2.6, 0.6, 0));
    ['안 빠짐', '방향 무관', '굴리기'].forEach((s, k) => st.label(ev, tags[k], s, ok));
    // a hard cut: the cards' growth starts before local 0 (LEAD), so the first frame already shows them
    const LEAD = 0.3;
    anims[ev] = (u) => {
      groups.forEach((g, k) => g.scale.setScalar(Math.max(0.001, eo(pr(u, 0.05 + 0.15 * k - LEAD, 0.2 + 0.15 * k)))));
      c1.rotation.y = TAU * 0.5 * sm(pr(u, 0.2, 0.7));
      const x = lerp(-0.5, 0.5, sm(pr(u, 0.35, 0.75)));
      rl.position.set(x, 0.8, 0);
      rl.rotation.z = -(x + 0.5) / 0.8;
      tags.forEach((t, k) => show(t, u > 0.15 + 0.15 * k));
    };
  }

  for (const s of SHOTS) { const { ev, ...o } = s; st.shot(ev, o); }
  return st.mount(null, (ev, local, t) => { if (anims[ev]) anims[ev](local, t); });
}
