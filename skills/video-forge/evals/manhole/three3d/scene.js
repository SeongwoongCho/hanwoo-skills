// Test episode "why are manhole covers round" in the three3d engine, for the 22-sentence 3D script
// (evals/manhole/three3d/script.json: one timeline scene per sentence). Sentences that talk about one
// picture share one shot (RUNS): one set of objects moves on through their joint progress and each next
// scene's camera starts where the last one stopped (after()), so the cut between them is not a cut.
// Every shape is a plain solid made here or an engine part; the camera moves only through named rigs.
// Geometry is kept true: a circle has the same width every way; a square's diagonal is longer than its side.
// Camera targets sit below the subject (LIFT), so the subject shows above the captions.
import { stage3d } from '../runtime/stage.js';
import { rhythmExtras3d, DEFAULT_AMOUNT, DEFAULT_SWEEP_DEG } from '../runtime/rigs.js';
import { BODY } from '../shared/character.js';
import { rect, path, paint } from '../shared/svg.js';
import { clamp, sm, eo, pr, lerp } from '../shared/ease.js';

const LIFT = 2.4;   // camera target this far below the subject: the subject sits in the upper part of the view
const T = (x, y, z) => [x, y - LIFT, z];

// Shots, in timeline order. A run lists its scenes; the first has a full shot, each next one only the rig
// it moves with from where the last stopped (static | push_in | pull_back | orbit: their u = 0 pose is the
// base pose). drift_deg: the camera turns that far, slowly, while a scene holds after its move.
export const SHOTS = [
  { evs: ['street', 'daily'], shot: { rig: 'push_in', target: T(0, 0.3, 0.4), distance: 8, height: 6.2, amount: 0.2, angle_deg: -12, drift_deg: 6 },
    next: [{ rig: 'orbit', sweep_deg: 24, drift_deg: 6 }] },
  { evs: ['squares', 'rare'], shot: { rig: 'pull_back', target: T(0, 1.4, 0), distance: 11, height: 9, amount: 0.25, angle_deg: 20, drift_deg: -14 },
    next: [{ rig: 'push_in', amount: 0.2, drift_deg: -14 }] },
  { evs: ['ask'], shot: { rig: 'push_in', target: T(0, 0.7, 0.6), distance: 12.5, height: 9.5, amount: 0.15, angle_deg: 8, drift_deg: -8 }, safe: true },
  { evs: ['key'], shot: { rig: 'orbit', target: T(0, 1.4, 0), distance: 11, height: 8, angle_deg: 30, sweep_deg: -30, drift_deg: -6 }, safe: true },
  { evs: ['any', 'notfall'], shot: { rig: 'orbit', target: T(0, 1.6, 0), distance: 12, height: 8.5, angle_deg: -25, sweep_deg: 30, drift_deg: 6 },
    next: [{ rig: 'push_in', amount: 0.15, drift_deg: 8 }] },
  { evs: ['width', 'catch'], shot: { rig: 'orbit', target: T(0, 2.0, 0), distance: 13, height: 7.5, angle_deg: -30, sweep_deg: 40, drift_deg: 6 },
    next: [{ rig: 'orbit', sweep_deg: 20, drift_deg: 8 }] },
  { evs: ['diagonal', 'longer'], shot: { rig: 'crane', target: T(0, 1.6, 0), distance: 12, height: 9, amount: 0.3, angle_deg: -35, drift_deg: -6 },
    next: [{ rig: 'orbit', sweep_deg: -25, drift_deg: -6 }] },
  { evs: ['tilt'], shot: { rig: 'push_in', target: T(0, 1.8, 0), distance: 13.5, height: 8.5, amount: 0.15, angle_deg: 35, drift_deg: 10 },
    safe: { states: [0, 0.15, 0.3, 0.46, 0.5, 0.6, 0.64] } },
  { evs: ['noalign', 'fit'], shot: { rig: 'push_in', target: T(0, 0.9, 0.2), distance: 13, height: 11, amount: 0.15, angle_deg: -10, drift_deg: 6 },
    next: [{ rig: 'orbit', sweep_deg: 20, drift_deg: 6 }] },
  { evs: ['move'], shot: { rig: 'pull_back', target: T(0, 1.6, 0), distance: 10, height: 7.5, amount: 0.15, angle_deg: -20, drift_deg: 8 } },
  { evs: ['roll', 'carry'], shot: { rig: 'orbit', target: T(0, 1.2, 0), distance: 14, height: 9, angle_deg: -15, sweep_deg: 20, drift_deg: 6 },
    next: [{ rig: 'pull_back', amount: 0.1, drift_deg: 8 }] },
  { evs: ['but', 'ledge'], shot: { rig: 'push_in', target: T(0, 1.6, 0), distance: 13.5, height: 9.5, amount: 0.2, angle_deg: 30, drift_deg: -6 },
    next: [{ rig: 'orbit', sweep_deg: -25, drift_deg: -6 }] },
  { evs: ['sum', 'sum2'], shot: { rig: 'pull_back', target: T(0.4, 0.6, 0), distance: 12, height: 10, amount: 0.15, angle_deg: 0, drift_deg: -14 },
    next: [{ rig: 'orbit', sweep_deg: -20, drift_deg: -16 }] },
];

// The pose a shot ends on (rig at u = 1, then the hold drift), as the base of the next shot.
// travel = rhythm.knobs.camera_travel (how far every rig goes), so a run stays joined whatever it is.
export function after(s, travel = 1) {
  const a = (s.amount ?? DEFAULT_AMOUNT[s.rig] ?? 0) * travel;
  let target = s.target.slice(), d = s.distance, h = s.height, ang = s.angle_deg || 0;
  if (s.rig === 'push_in') { d *= 1 - a; h *= 1 - a; }
  else if (s.rig === 'pull_back') { d *= 1 + a; h *= 1 + a; }
  else if (s.rig === 'crane') h += a * s.distance * 0.5;
  else if (s.rig === 'truck') {
    const r = (ang * Math.PI) / 180, k = a * s.distance * 0.5;
    target = [target[0] + Math.cos(r) * k, target[1], target[2] - Math.sin(r) * k];
  } else if (s.rig === 'orbit') ang += (s.sweep_deg ?? DEFAULT_SWEEP_DEG) * travel;
  ang += s.drift_deg || 0;
  return { target, distance: d, height: h, angle_deg: ang };
}

// Our own character: a rounded box wearing a hard hat (same drawing as the flat2d short).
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
const ok = { bg: 'ok', color: 'white' }, bad = { bg: 'bad', color: 'white' }, note = {}, mark = { bg: 'hi' };

export async function init(THREE, renderer, tl) {
  const st = stage3d(THREE, renderer, tl, { chip: ['맨홀 뚜껑은', ['왜 ', '둥글게', ' 만들까?']] });
  const { mat } = st;
  const travel = rhythmExtras3d(st.spec).camera_travel;
  const anims = {};
  const sceneOf = (ev) => tl.scenes.find((s) => s.ev === ev);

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
  // Round cover: an engine disc (idle: turn) with a grip pattern and two lift holes on both faces.
  function lid(r = LID_R) {
    const o = st.part('disc', { r, t: LID_T, color: 'iron' });
    const inner = o.userData.inner;
    for (const s of [1, -1]) {
      const y = LID_T / 2 + s * (LID_T / 2 + 0.006);
      const ring = new THREE.Mesh(new THREE.TorusGeometry(r * 0.8, 0.035, 8, 64), mat('iron_dark'));
      ring.rotation.x = Math.PI / 2; ring.position.y = y; inner.add(ring);
      for (const k of [-2, -1, 0, 1, 2]) {
        const half = Math.sqrt(Math.max(0, (r * 0.66) ** 2 - (k * r * 0.26) ** 2));
        inner.add(box(0.05, 0.012, 2 * half, 'iron_dark', k * r * 0.26, y - 0.006, 0));
        inner.add(box(2 * half, 0.012, 0.05, 'iron_dark', 0, y - 0.006, k * r * 0.26));
      }
      for (const sx of [-1, 1]) { const d = cyl(r * 0.06, 0.012, 'hole', 24); d.position.set(sx * r * 0.9, y, 0); inner.add(d); }
    }
    return o;
  }
  // Square cover: an engine slab (idle: bob) with a grip pattern on both faces.
  function sqLid(w = SQ) {
    const o = st.part('slab', { w, d: w, t: LID_T, color: 'iron' });
    const inner = o.userData.inner;
    for (const s of [1, -1]) {
      const y = LID_T / 2 + s * (LID_T / 2 + 0.004) - 0.006;
      for (const k of [-1, 0, 1]) {
        inner.add(box(0.05, 0.012, w * 0.6, 'iron_dark', k * w * 0.2, y, 0));
        inner.add(box(w * 0.6, 0.012, 0.05, 'iron_dark', 0, y, k * w * 0.2));
      }
    }
    return o;
  }
  // A ground block with a pit (the hole), a dark floor in it. Top surface at y = PIT.
  // Paving joints: thin dark lines every 1.2 on a surface at height y, kept off a hole of half size `clear`,
  // so a wide paved area reads as paving down to the bottom of the view (no empty band under the captions).
  function joints(g, w, d, y, clear = 0) {
    const L = (len, x, z, along) => { if (len > 0.05) g.add(along ? box(0.05, 0.012, len, 'pave_dark', x, y, z) : box(len, 0.012, 0.05, 'pave_dark', x, y, z)); };
    for (let c = -Math.floor(w / 2.4) * 1.2; c <= w / 2 - 0.1; c += 1.2) {
      for (const along of [true, false]) {
        const half = (along ? d : w) / 2;
        if (Math.abs(c) < clear + 0.15) {           // two pieces, one each side of the hole
          const a = clear + 0.15, len = half - a;
          L(len, along ? c : a + len / 2, along ? a + len / 2 : c, along);
          L(len, along ? c : -(a + len / 2), along ? -(a + len / 2) : c, along);
        } else L(2 * half, along ? c : 0, along ? 0 : c, along);
      }
    }
  }
  function pitBlock(kind = 'round', size = HOLE_R, w = 11, d = 11, color = 'pave') {
    const g = new THREE.Group();
    g.add(st.part('holeGround', { w, d, t: PIT, hole: kind, r: size, color }));
    const floor = kind === 'round' ? cyl(size, 0.01, 'hole') : box(2 * size, 0.01, 2 * size, 'hole');
    floor.position.y = 0.01;
    g.add(floor);
    if (w >= 6) joints(g, w, d, PIT, size * (kind === 'round' ? 1 : Math.SQRT2) + 0.3);
    return g;
  }
  // A label's 3D point. It carries an unseen box (material not drawn, no ink, no shadow) about a label's size, so
  // keepSafe counts a shown label in the subject's screen box and keeps it clear of the title band too.
  const markMat = new THREE.MeshBasicMaterial({ visible: false });
  const anchor = (parent, x, y, z = 0) => {
    const a = new THREE.Object3D(); a.position.set(x, y, z); parent.add(a);
    a.add(new THREE.Mesh(new THREE.BoxGeometry(0.5, 0.5, 0.5), markMat));
    return a;
  };
  const show = (a, on) => { a.visible = !!on; };
  const charAt = (fx, fy, s) => ({ x: Math.round(st.view.x_px + st.view.w_px * fx), y: Math.round(st.view.y_px + st.view.h_px * fy), s });
  const CAUGHT_Y = PIT + Math.sqrt(LID_R * LID_R - HOLE_R * HOLE_R);   // upright cover across a round hole

  // A shot over one or more scenes: one group of objects (re-hung into the shown scene's layer), labels and
  // a character made for each scene, one motion f(U) over the run's joint progress U (0..1).
  async function run(evs, build) {
    const Ls = evs.map((ev) => st.layer(ev));
    const G = new THREE.Group(); Ls[0].add(G);
    const s0 = sceneOf(evs[0]), s1 = sceneOf(evs[evs.length - 1]);
    const lab = (target, text, o) => evs.forEach((ev) => st.label(ev, target, text, o));
    const character = async (o) => {
      const ws = [];
      for (const ev of evs) ws.push(await st.character({ ev, ...o }));
      const all = (k) => (...a) => ws.forEach((w) => w[k](...a));
      return { act: all('act'), pose: all('pose'), expr: all('expr'),
        place: (tr) => ws.forEach((w) => w.el.setAttribute('transform', tr)) };
    };
    const f = await build(G, { lab, character });
    evs.forEach((ev, k) => {
      const sc = sceneOf(ev);
      anims[ev] = (u) => {
        if (G.parent !== Ls[k]) Ls[k].add(G);
        const t = sc.start + u * (sc.end - sc.start);
        f(clamp((t - s0.start) / (s1.end - s0.start)));
      };
    });
    return G;
  }
  // walking character: from fx0 to fx1 of the view, stepping while it walks
  const walk = (who, U, fx0, fx1, fy, s, until) => {
    const at = charAt(lerp(fx0, fx1, eo(clamp(U / until))), fy, s);
    const step = (st.view.h_px / 192) * Math.abs(Math.sin(U * 60)) * (U < until ? 1 : 0);
    who.place(`translate(${at.x.toFixed(1)} ${(at.y - step).toFixed(1)}) scale(${at.s})`);
  };

  const built = {};

  // ---- street + daily: a sidewalk of square slabs with one round cover; someone walks over it ----
  built.street = await run(['street', 'daily'], (G, { lab, character }) => {
    G.add(box(16, 0.05, 30, 'road', -9.2, 0, 0));
    G.add(box(0.35, 0.18, 30, 'pave_dark', -1.45, 0, 0));
    for (let z = -8; z <= 8; z++) for (let x = -1; x <= 3; x++) {
      if (Math.abs(z) <= 1 && x <= 1) continue;
      G.add(box(0.96, 0.08, 0.96, (x + z) % 2 ? 'pave' : 'pave_dark', x, 0, z));
    }
    G.add(box(2.9, 0.06, 2.9, 'pave', 0, 0, 0));      // one concrete square around the cover
    const cover = lid(0.9); cover.position.y = 0.06; G.add(cover);
    const tag = anchor(G, 0, 0.9, 1.0), tag2 = anchor(G, 0.2, 1.7, -1.2);
    G.userData.subject = [cover, tag, tag2];
    lab(tag, '맨홀 뚜껑', note);
    lab(tag2, '하루에도 몇 번씩', mark);
    return character({ ...charAt(0.85, 0.8, 0.55) }).then((who) => (U) => {
      who.act('enter', U / 0.08);
      who.pose(U < 0.5 ? 'base' : 'point');
      who.expr(U > 0.5 ? 'joy' : 'base');
      walk(who, U, 0.95, 0.72, 0.8, 0.55, 0.4);
      // stepped on: the cover gives a little thump twice
      const thump = (a) => Math.sin(Math.PI * clamp((U - a) / 0.05));
      cover.position.y = 0.06 - 0.03 * (thump(0.55) + thump(0.72));
      show(tag, U > 0.12); show(tag2, U > 0.52);
    });
  });

  // ---- squares + rare: square paving, buildings with square windows; one round cover pops up ----
  built.squares = await run(['squares', 'rare'], (G, { lab }) => {
    for (let z = -3; z <= 3; z++) for (let x = -3; x <= 3; x++) {
      if (x === 0 && z === 1) continue;
      G.add(box(0.94, 0.08, 0.94, (x + z) % 2 ? 'pave' : 'pave_dark', x, 0, z));
    }
    const blds = [];
    for (const [x, z, w, h, c] of [[-2.6, -5.5, 2.2, 5.5, 'wall'], [0.2, -6.2, 2.6, 7.5, 'wall2'], [3.0, -5.4, 2.0, 4.6, 'wall']]) {
      const b = new THREE.Group(); b.position.set(x, 0, z);
      b.add(box(w, h, 2, c));
      for (let y = 0.6; y < h - 0.6; y += 1.1) for (const wx of [-w / 4, w / 4]) b.add(box(0.5, 0.6, 0.06, 'glass', wx, y, 1.0));
      G.add(b); blds.push(b);
    }
    const cover = lid(0.46); cover.position.set(0, 0, 1); G.add(cover);
    const tags = [anchor(G, -2.6, 0.5, -4.4), anchor(G, 2.4, 0.1, 2.8), anchor(G, 0, 0.8, 1)];
    lab(tags[0], '건물·창문 네모', note);
    lab(tags[1], '보도블록 네모', note);
    lab(tags[2], '뚜껑은 둥글다', { ...ok, dy_px: 90 });
    G.userData.subject = [cover, ...blds, ...tags];
    const LEAD = 0.1;   // a hard cut: the buildings start rising before U 0, so the first frame shows them
    return (U) => {
      blds.forEach((b, k) => b.scale.set(1, Math.max(0.001, eo(pr(U, 0.02 + 0.05 * k - LEAD, 0.14 + 0.05 * k))), 1));
      const pop = eo(pr(U, 0.52, 0.62));
      cover.scale.setScalar(Math.max(0.001, pop * (1 + 0.25 * Math.sin(Math.PI * pr(U, 0.52, 0.7)))));
      cover.rotation.y = 2 * U;
      show(tags[0], U > 0.15); show(tags[1], U > 0.28); show(tags[2], U > 0.6);
    };
  });

  // ---- ask: a square cover and a round cover side by side; a question mark ----
  built.ask = await run(['ask'], (G, { lab, character }) => {
    const sq = sqLid(2.0); sq.position.set(-1.4, 0, 0.6); G.add(sq);
    const rd = lid(1.08); rd.position.set(1.4, 0, 0.6); G.add(rd);
    const q = anchor(G, 0, 2.2, 0.6), a = anchor(G, -1.4, 1.3, 0.6), b = anchor(G, 1.4, 1.3, 0.6);
    lab(q, '?', { bg: 'navy', color: 'hi', size_px: 110 });
    lab(a, '네모?', note);
    lab(b, '둥글게!', note);
    G.userData.subject = [sq, rd, q, a, b];
    return character({ ...charAt(0.5, 0.8, 0.5) }).then((who) => (u) => {
      who.act('enter', u / 0.15);
      who.pose(u < 0.5 ? 'think' : 'surprise');
      sq.position.y = 0.3 * eo(pr(u, 0.05, 0.25)) * (u < 0.5 ? 1 : 0.4);
      rd.position.y = 0.3 * eo(pr(u, 0.45, 0.65));
      show(q, u > 0.02); show(a, u > 0.2); show(b, u > 0.55);
    });
  });

  // ---- key: a round cover comes down over its hole and rests on the rim ----
  built.key = await run(['key'], (G, { lab }) => {
    G.add(pitBlock('round'));
    const c = lid(); G.add(c);
    const tag = anchor(G, 0, PIT + 0.05, 1.9);
    lab(tag, '빠지지 않는다', ok);
    G.userData.subject = [c, tag];
    return (u) => {
      c.position.y = lerp(PIT + 1.8, PIT, eo(pr(u, -0.1, 0.45)));
      c.rotation.y = 1.5 * u;
      show(tag, u > 0.45);
    };
  });

  // ---- any + notfall: an upright cover over a round hole, turned to several directions: it stays caught ----
  built.any = await run(['any', 'notfall'], (G, { lab }) => {
    G.add(pitBlock('round'));
    const hold = new THREE.Group(); G.add(hold);
    const c = lid(); c.rotation.x = Math.PI / 2; c.position.z = -LID_T / 2; hold.add(c);
    const tag = anchor(G, 0, CAUGHT_Y + LID_R + 0.5, 0), tag2 = anchor(G, 0, PIT + 0.05, 2.0);
    lab(tag, '어느 방향이든', note);
    lab(tag2, '안 빠진다', ok);
    G.userData.subject = [hold, tag, tag2];
    return (U) => {
      hold.position.y = lerp(CAUGHT_Y + 1.6, CAUGHT_Y, eo(pr(U, -0.05, 0.12)));
      const turn = sm(pr(U, 0.12, 0.3)) * 60 + sm(pr(U, 0.34, 0.5)) * 60 + sm(pr(U, 0.54, 0.7)) * 60;
      hold.rotation.y = (turn * Math.PI) / 180;
      const lay = sm(pr(U, 0.78, 0.92));
      c.rotation.x = Math.PI / 2 * (1 - lay);
      c.position.set(0, -lay * (CAUGHT_Y - PIT), -(LID_T / 2) * (1 - lay));
      show(tag, U > 0.1 && U < 0.78); show(tag2, U > 0.6);
    };
  });

  // ---- width + catch: a cover turning between two parallel plates (same width every way), then dropped upright ----
  built.width = await run(['width', 'catch'], (G, { lab }) => {
    G.add(pitBlock('round'));
    const UP = PIT + LID_R + 0.35;
    const plates = [-1, 1].map((s) => { const g = new THREE.Group(); g.add(box(0.12, 2.9, 1.6, 'gold')); g.position.set(s * (LID_R + 0.06), PIT, 0); G.add(g); return g; });
    const spin = new THREE.Group(); G.add(spin);
    const c = lid(); c.rotation.x = Math.PI / 2; c.position.z = -LID_T / 2; spin.add(c);
    spin.add(box(2 * LID_R, 0.09, 0.09, 'accent', 0, -0.045, LID_T / 2 + 0.07));
    const tag = anchor(G, 0, PIT + 0.05, 1.6), tag2 = anchor(G, 0, PIT + 0.05, 1.6);
    lab(tag, '폭이 늘 같다', note);
    lab(tag2, '세워도 걸린다', ok);
    G.userData.subject = [spin, ...plates, tag, tag2];
    return (U) => {
      spin.rotation.z = -TAU * 0.75 * sm(pr(U, 0.02, 0.42));
      const away = sm(pr(U, 0.46, 0.56));
      plates.forEach((g, k) => { g.position.x = (k ? 1 : -1) * (LID_R + 0.06 + 1.6 * away); g.scale.y = Math.max(0.001, 1 - away); });
      spin.position.y = lerp(UP, CAUGHT_Y, eo(pr(U, 0.56, 0.7)));
      spin.rotation.y = 1.6 * sm(pr(U, 0.72, 1.0));
      show(tag, U < 0.5); show(tag2, U > 0.7);
    };
  });

  // ---- diagonal + longer: a square cover over a square hole; its side and its diagonal compared ----
  built.diagonal = await run(['diagonal', 'longer'], (G, { lab }) => {
    G.add(pitBlock('square', SQ_HOLE / 2));
    const h = SQ_HOLE / 2;
    const diag = st.part('dashed', { from: [-h, PIT + 0.03, h], to: [h, PIT + 0.03, -h], color: 'bad', r: 0.06 });
    G.add(diag);
    const c = sqLid(); G.add(c);
    const side = box(SQ, 0.07, 0.07, 'gold', 0, LID_T - 0.02, SQ / 2); c.add(side);
    const tD = anchor(G, 0.75, PIT + 0.05, 1.25), tS = anchor(c, 0, LID_T + 0.1, SQ / 2 + 0.35);
    lab(tD, '대각선이 더 길다', bad);
    lab(tS, '변', mark);
    G.userData.subject = [c, tD, tS];
    return (U) => {
      c.position.y = PIT + 1.0 + 0.6 * sm(pr(U, 0.0, 0.3)) - 0.6 * sm(pr(U, 0.75, 1.0));
      c.rotation.y = 0.5 * sm(pr(U, 0.3, 0.7));
      diag.visible = U > 0.12;
      show(tD, U > 0.2); show(tS, U > 0.45);
    };
  });

  // ---- tilt: the square cover stood on edge, turned to the diagonal, falls through ----
  built.tilt = await run(['tilt'], (G, { lab }) => {
    G.add(pitBlock('square', SQ_HOLE / 2));
    const g = new THREE.Group(); G.add(g);
    const c = sqLid(); g.add(c);
    const tF = anchor(G, 0, PIT + 0.05, 2.0);
    lab(tF, '빠진다!', bad);
    G.userData.subject = [g, tF];
    return (u) => {
      const up = sm(pr(u, -0.1, 0.25)), turn = sm(pr(u, 0.28, 0.45)), fall = clamp((u - 0.5) / 0.2);
      c.rotation.x = (Math.PI / 2) * up;
      c.position.set(0, 0, -(LID_T / 2) * up);
      g.rotation.y = (Math.PI / 4) * turn;
      g.position.y = lerp(PIT + 1.0, PIT + SQ / 2 + 0.08, up) - 3.6 * fall * fall;
      show(tF, u > 0.58);
    };
  });

  // ---- noalign + fit: the turned square cover lies crooked; the round one fits at any angle ----
  built.noalign = await run(['noalign', 'fit'], (G, { lab }) => {
    const left = new THREE.Group(), right = new THREE.Group();
    left.position.z = 1.9; right.position.z = -1.9; G.add(left, right);
    left.add(pitBlock('round', HOLE_R, 3.2, 3.2));
    right.add(pitBlock('square', SQ_HOLE / 2, 3.2, 3.2));
    const rc = lid(); left.add(rc);
    const sc = sqLid(); right.add(sc);
    const tL = anchor(left, 0, PIT + 0.05, -1.5), tR = anchor(right, 0, PIT + 0.05, 1.5);
    lab(tL, '아무렇게나 OK', ok);
    lab(tR, '방향을 맞춰야', bad);
    G.userData.subject = [rc, sc, tL, tR];
    const TILT = 0.06, SQ_YAW = 0.5, SQ_REST = PIT + (SQ / Math.SQRT2) * Math.sin(TILT);
    return (U) => {
      const s = eo(pr(U, -0.05, 0.2));
      sc.position.y = lerp(PIT + 1.6, SQ_REST, s);
      sc.rotation.set(TILT * s, SQ_YAW, 0);
      const d = eo(pr(U, 0.5, 0.8));
      rc.position.y = lerp(PIT + 0.8, PIT, d);
      rc.rotation.y = 0.7 + TAU * 0.8 * sm(pr(U, 0.25, 0.8)) + 0.4 * clamp((U - 0.8) / 0.2);
      show(tR, U > 0.12 && U < 0.6); show(tL, U > 0.72);
    };
  });

  // Wide ground for the scenes that look far along the floor (no floor edge in view).
  const ground = (G) => { const m = box(80, 0.02, 80, 'pave', 0, -0.03, 0); m.castShadow = false; G.add(m); joints(G, 24, 24, -0.012); };

  // ---- move: lifting the heavy cover: held up flat, shaking, barely moving ----
  built.move = await run(['move'], (G, { lab, character }) => {
    ground(G);
    G.add(box(12, 0.04, 2.2, 'pave_dark', 0, 0, 0));
    const w = new THREE.Group(); G.add(w);
    const c = lid(); w.add(c);
    const tA = anchor(w, 0, 0.8, 0);
    lab(tA, '들어서 나르기', bad);
    G.userData.subject = [w];
    return character({ ...charAt(0.22, 0.8, 0.5) }).then((who) => (u) => {
      who.act('enter', u / 0.12);
      who.pose('surprise');
      const shake = 0.05 * Math.sin(u * 140) * sm(pr(u, 0.05, 0.15));
      w.position.set(-0.6 + 0.5 * u, lerp(0.05, 1.5, eo(pr(u, -0.1, 0.3))) + shake, 0);
      show(tA, u > 0.2);
    });
  });

  // ---- roll + carry: the cover stood on its edge and rolled like a wheel ----
  built.roll = await run(['roll', 'carry'], (G, { lab, character }) => {
    ground(G);
    G.add(box(14, 0.04, 2.2, 'pave_dark', 0, 0, 0));
    G.add(st.part('dashed', { from: [-5, 0.06, 0.9], to: [5, 0.06, 0.9], color: 'accent' }));
    const w = new THREE.Group(); G.add(w);
    const c = lid(); c.rotation.x = Math.PI / 2; c.position.z = -LID_T / 2;
    const spin = new THREE.Group(); spin.add(c); w.add(spin);
    const tB = anchor(w, 0, LID_R + 0.5, 0), tC = anchor(G, 0, 0.05, 1.8);
    lab(tB, '굴리면 수월', ok);
    lab(tC, '들 필요 없음', note);
    G.userData.subject = [w, tC];
    const X0 = -2.6, X1 = 2.6;
    return character({ ...charAt(0.2, 0.8, 0.5) }).then((who) => (U) => {
      who.act('enter', U / 0.06);
      who.pose(U < 0.3 ? 'point' : 'joy');
      // rolled one way and back a little: angle = distance / radius, so it never slides
      const x = lerp(X0, X1, sm(pr(U, -0.05, 0.6))) - 1.2 * sm(pr(U, 0.65, 1.0));
      w.position.set(x, LID_R, 0);
      spin.rotation.z = -(x - X0) / LID_R;
      show(tB, U > 0.1); show(tC, U > 0.55);
    });
  });

  // ---- but + ledge: a square hole whose ledge widens; the cover on edge at the diagonal now catches ----
  built.but = await run(['but', 'ledge'], (G, { lab }) => {
    G.add(pitBlock('square', SQ_HOLE / 2));
    const h = SQ_HOLE / 2, LY = PIT - 0.35;
    const strips = [0, 1, 2, 3].map((k) => {
      const g = new THREE.Group(); g.rotation.y = (k * Math.PI) / 2;
      const b = box(SQ_HOLE, 0.12, 1, 'gold', 0, LY, 0); b.position.z = h - 0.5;
      g.add(b); G.add(g); return b;
    });
    const g = new THREE.Group(); G.add(g);
    const c = sqLid(); c.rotation.x = Math.PI / 2; c.position.set(0, 0, -LID_T / 2); g.add(c);
    g.rotation.y = -Math.PI / 4;
    const tQ = anchor(G, 0, PIT + 0.05, 2.0), tL = anchor(G, 1.6, PIT + 0.05, 0), tOk = anchor(G, 0, PIT + 0.05, 2.0);
    lab(tQ, '네모도 될까?', note);
    lab(tL, '넓은 턱', mark);
    lab(tOk, '안 빠진다', ok);
    G.userData.subject = [g, ...strips, tQ, tL, tOk];
    const E = 0.25;
    return (U) => {
      const e = E * sm(pr(U, 0.45, 0.65));
      for (const b of strips) { b.scale.z = Math.max(0.001, e); b.position.z = h - e / 2; }
      g.position.y = lerp(PIT + SQ / 2 + 1.4, LY + 0.12 + SQ / 2, eo(pr(U, 0.68, 0.85))) + 0.15 * Math.sin(TAU * U * 1.5) * (U < 0.68 ? 1 : 0);
      g.rotation.y = -Math.PI / 4 + 0.3 * Math.sin(TAU * U) * (1 - sm(pr(U, 0.6, 0.68)));
      show(tQ, U > 0.08 && U < 0.45); show(tL, U > 0.55); show(tOk, U > 0.86);
    };
  });

  // ---- sum + sum2: three small cards in 3D: does not fall in, any direction, rolls ----
  built.sum = await run(['sum', 'sum2'], (G, { lab }) => {
    G.add(box(16, 0.02, 16, 'pave', 0, -0.03, 0)); joints(G, 16, 16, -0.012);   // paving under the summary: the closing drift reads as motion
    const zs = [-2.2, 0, 2.2];
    const groups = zs.map((z) => { const g = new THREE.Group(); g.position.set(-0.6, 0, z); G.add(g); return g; });
    groups[0].add(pitBlock('round', 0.7, 2.0, 2.0));
    const c0 = lid(0.8); c0.rotation.x = Math.PI / 2; c0.position.set(0, PIT + Math.sqrt(0.64 - 0.49), -LID_T / 2); groups[0].add(c0);
    groups[1].add(pitBlock('round', 0.7, 2.0, 2.0));
    const c1 = lid(0.8); c1.position.y = PIT; groups[1].add(c1);
    groups[2].add(box(2.0, 0.04, 2.0, 'pave_dark'));
    const rl = new THREE.Group(); groups[2].add(rl);
    const c2 = lid(0.8); c2.rotation.x = Math.PI / 2; c2.position.z = -LID_T / 2; rl.add(c2);
    const tags = groups.map((g) => anchor(g, 2.6, 0.6, 0));
    ['안 빠짐', '방향 무관', '굴리기'].forEach((s, k) => lab(tags[k], s, ok));
    G.userData.subject = [...groups];
    const S0 = sceneOf('sum').start, S1 = sceneOf('sum2').end;
    const HOP = (S1 - 1.3 - S0) / (S1 - S0), HOP_DU = 0.4 / (S1 - S0);
    const LEAD = 0.3;   // the cards are already rising on the cut (first-frame check with the paving in view)
    return (U) => {
      groups.forEach((g, k) => g.scale.setScalar(Math.max(0.001, eo(pr(U, 0.02 + 0.08 * k - LEAD, 0.1 + 0.08 * k)))));
      const hop = Math.sin(Math.PI * pr(U, HOP, HOP + HOP_DU));   // one closing hop of the three cards
      groups.forEach((g, k) => { g.position.y = 0.55 * hop; });
      c0.rotation.y = 0.8 * U;
      c1.rotation.y = TAU * 0.5 * sm(pr(U, 0.45, 0.75)) + 0.6 * U;
      const x = lerp(-0.5, 0.5, sm(pr(U, 0.55, 1.0)));
      rl.position.set(x, 0.8, 0);
      rl.rotation.z = -(x + 0.5) / 0.8;
      tags.forEach((t, k) => show(t, U > 0.08 + 0.2 * k));
    };
  });

  // ---- shots: a run's next scenes start from where the last one ended ----
  for (const r of SHOTS) {
    let s = r.shot;
    st.shot(r.evs[0], s);
    const G = built[r.evs[0]];
    r.evs.slice(1).forEach((ev, k) => {
      s = { ...after(s, travel), ...r.next[k] };
      st.shot(ev, s);
    });
    // the whole shot (a run's scenes together) is fitted into the safe band with one correction, so a run stays joined
    st.keepSafe(r.evs[0], G.userData.subject, { ...(r.safe && r.safe !== true ? r.safe : {}), run: r.evs.slice(1) });
  }
  return st.mount(null, (ev, local, t) => { if (anims[ev]) anims[ev](local, t); });
}
