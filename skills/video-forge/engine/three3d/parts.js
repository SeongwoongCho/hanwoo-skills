// 3D parts for three3d: plain shapes, each paired with a default idle motion.
//   PARTS3D[name] = { make(THREE, st, opts) -> Object3D, idle: { kind, amp, period }, radius }
// Colors are material color names from the spec (art.knobs.materials.colors) through st.mat(name).
// The idle motion is a pure function of time (idle3d); the stage applies it to an inner group so
// the transform a scene gives the outer group never fights it. Sizes are world units.
// idle.amp is a multiplier of rhythm.knobs.idle.amp_px (converted to world units at the camera
// distance); idle.period is a multiplier of rhythm.knobs.idle.period_s.

export const IDLE_KINDS = ['none', 'bob', 'sway', 'turn', 'spin', 'pulse', 'nudge'];
export const SPIN_PERIODS = 4;     // one spin turn takes this many idle periods
const FADE_FROM = 0.7;             // "moving" idle fades out from 0.7 of the moving share (as flat2d motion.js)
const TAU = Math.PI * 2;

const smooth = (x) => { const u = Math.min(1, Math.max(0, x)); return u * u * (3 - 2 * u); };

// Amplitude envelope of idle motion in a scene. scope: none | moving (only in the first moveShare) | all.
export function idleEnvelope(scope, local, moveShare) {
  if (scope === 'none') return 0;
  if (scope === 'all') return 1;
  if (scope !== 'moving') throw new Error(`unknown idle scope: ${scope}`);
  const b = Math.max(0, moveShare), a = FADE_FROM * b;
  if (b <= 0) return 0;
  return 1 - smooth((local - a) / Math.max(1e-6, b - a));
}

// Effective seconds of continuous idle motion (spin): the time integral of the envelope, so a
// spinning part slows to a stop instead of unwinding. local in 0..1, dur = scene length in s.
export function idleTime(scope, local, dur, moveShare) {
  if (scope === 'none') return 0;
  if (scope === 'all') return local * dur;
  const b = Math.max(0, moveShare), a = FADE_FROM * b, w = b - a;
  if (b <= 0) return 0;
  const F = (x) => x - x * x * x + (x * x * x * x) / 2;    // integral of 1 - smoothstep
  const x = Math.min(1, Math.max(0, (local - a) / Math.max(1e-6, w)));
  return dur * (Math.min(local, a) + (local > a ? w * F(x) : 0));
}

// Idle offsets for one part. t: seconds; amp: world units; period: s; radius: part size for angles.
// Returns { dx, dy, rx, ry, rz, s } to apply on the part's inner group.
export function idle3d(kind, t, { amp, period, phase = 0, radius = 1, env = 1, spinTime = t }) {
  const o = { dx: 0, dy: 0, rx: 0, ry: 0, rz: 0, s: 1 };
  const w = Math.sin(TAU * (t / period + phase));
  const a = amp * env;
  switch (kind) {
    case 'none': break;
    case 'bob': o.dy = a * w; break;
    case 'nudge': o.dx = a * w; break;
    case 'sway': o.rz = (a / radius) * w; break;
    case 'turn': o.ry = (a / radius) * w; break;
    case 'pulse': o.s = 1 + (a / radius) * w; break;
    case 'spin': o.ry = TAU * (spinTime / (SPIN_PERIODS * period) + phase); break;
    default: throw new Error(`unknown idle kind: ${kind} (known: ${IDLE_KINDS.join(', ')})`);
  }
  return o;
}

// ---- shapes ------------------------------------------------------------------------------------
function mesh(THREE, st, geo, color) {
  const m = new THREE.Mesh(geo, st.mat(color));
  m.castShadow = true;
  m.receiveShadow = true;
  return m;
}

function slabShape(THREE, w, d, hole, r) {
  const s = new THREE.Shape();
  s.moveTo(-w / 2, -d / 2); s.lineTo(w / 2, -d / 2); s.lineTo(w / 2, d / 2); s.lineTo(-w / 2, d / 2); s.lineTo(-w / 2, -d / 2);
  if (hole) {
    const h = new THREE.Path();
    if (hole === 'round') h.absarc(0, 0, r, 0, TAU, true);
    else if (hole === 'square') { h.moveTo(-r, -r); h.lineTo(-r, r); h.lineTo(r, r); h.lineTo(r, -r); h.lineTo(-r, -r); }
    else throw new Error(`holeGround: hole must be round or square, got ${hole}`);
    s.holes.push(h);
  }
  return s;
}

export const PARTS3D = {
  slab: {
    idle: { kind: 'bob', amp: 1, period: 1 }, radius: 1.5,
    make(THREE, st, { w = 3, d = 2, t = 0.2, color = 'paper' } = {}) {
      const m = mesh(THREE, st, new THREE.BoxGeometry(w, t, d), color);
      m.position.y = t / 2;
      return m;
    },
  },
  disc: {
    idle: { kind: 'turn', amp: 1, period: 1 }, radius: 1.2,
    make(THREE, st, { r = 1.2, t = 0.2, color = 'base' } = {}) {
      const m = mesh(THREE, st, new THREE.CylinderGeometry(r, r, t, 64), color);
      m.position.y = t / 2;
      return m;
    },
  },
  ring: {
    idle: { kind: 'spin', amp: 1, period: 1 }, radius: 1,
    make(THREE, st, { r = 1, tube = 0.15, color = 'accent' } = {}) {
      return mesh(THREE, st, new THREE.TorusGeometry(r, tube, 24, 96), color);
    },
  },
  box: {
    idle: { kind: 'bob', amp: 1, period: 1 }, radius: 0.7,
    make(THREE, st, { size = 1.2, color = 'base' } = {}) {
      const m = mesh(THREE, st, new THREE.BoxGeometry(size, size, size), color);
      m.position.y = size / 2;
      return m;
    },
  },
  holeGround: {
    idle: { kind: 'none', amp: 0, period: 1 }, radius: 3,
    make(THREE, st, { w = 6, d = 6, t = 0.3, hole = 'round', r = 1.2, color = 'metal' } = {}) {
      const geo = new THREE.ExtrudeGeometry(slabShape(THREE, w, d, hole, r), { depth: t, bevelEnabled: false, curveSegments: 48 });
      const m = mesh(THREE, st, geo, color);
      m.rotation.x = -Math.PI / 2;   // extrusion goes up from y = 0
      return m;
    },
  },
  pillar: {
    idle: { kind: 'none', amp: 0, period: 1 }, radius: 1,
    make(THREE, st, { r = 0.35, h = 2.5, square = false, color = 'metal' } = {}) {
      const geo = square ? new THREE.BoxGeometry(2 * r, h, 2 * r) : new THREE.CylinderGeometry(r, r, h, 48);
      const m = mesh(THREE, st, geo, color);
      m.position.y = h / 2;
      return m;
    },
  },
  arrow: {
    idle: { kind: 'nudge', amp: 2, period: 1 }, radius: 1,
    // points along +x from the origin; rotate the outer group to aim it
    make(THREE, st, { len = 2, r = 0.09, head = 0.45, color = 'accent' } = {}) {
      const g = new THREE.Group();
      const shaft = mesh(THREE, st, new THREE.CylinderGeometry(r, r, len - head, 24), color);
      shaft.rotation.z = -Math.PI / 2;
      shaft.position.x = (len - head) / 2;
      const tip = mesh(THREE, st, new THREE.ConeGeometry(r * 2.6, head, 32), color);
      tip.rotation.z = -Math.PI / 2;
      tip.position.x = len - head / 2;
      g.add(shaft, tip);
      return g;
    },
  },
  dashed: {
    idle: { kind: 'none', amp: 0, period: 1 }, radius: 1,
    // a dashed line from `from` to `to` (world points) made of short bars
    make(THREE, st, { from = [-2, 0.05, 0], to = [2, 0.05, 0], dash = 0.3, gap = 0.2, r = 0.05, color = 'accent' } = {}) {
      const g = new THREE.Group();
      const a = new THREE.Vector3(...from), b = new THREE.Vector3(...to);
      const dir = b.clone().sub(a);
      const len = dir.length();
      dir.normalize();
      const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir);
      const geo = new THREE.CylinderGeometry(r, r, dash, 12);
      for (let s = 0; s + dash <= len + 1e-6; s += dash + gap) {
        const m = mesh(THREE, st, geo, color);
        m.quaternion.copy(q);
        m.position.copy(a).addScaledVector(dir, s + dash / 2);
        g.add(m);
      }
      return g;
    },
  },
};
