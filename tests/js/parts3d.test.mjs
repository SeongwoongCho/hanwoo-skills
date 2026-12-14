import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from '../../skills/video-forge/engine/vendor/three/three.module.min.js';
import { PARTS3D, IDLE_KINDS, idle3d, idleEnvelope, idleTime } from '../../skills/video-forge/engine/three3d/parts.js';

const near = (a, b, eps = 1e-9) => assert.ok(Math.abs(a - b) < eps, `${a} != ${b}`);
const COLORS = { base: '#E9B949', accent: '#2F4A63', metal: '#9B9B9A', paper: '#F7F0DE' };
const st = { mat: (n) => { if (!COLORS[n]) throw new Error(`no material color ${n}`); return new THREE.MeshStandardMaterial({ color: COLORS[n] }); } };

test('the part store has the general shapes, each with an idle of a known kind', () => {
  assert.deepEqual(Object.keys(PARTS3D).sort(), ['arrow', 'box', 'dashed', 'disc', 'holeGround', 'pillar', 'ring', 'slab']);
  for (const [name, p] of Object.entries(PARTS3D)) {
    assert.ok(IDLE_KINDS.includes(p.idle.kind), name);
    assert.ok(p.idle.period > 0 && p.radius > 0, name);
  }
});

test('every part builds with THREE and only uses named material colors', () => {
  for (const [name, p] of Object.entries(PARTS3D)) {
    const o = p.make(THREE, st, {});
    assert.ok(o.isObject3D, name);
    const box = new THREE.Box3().setFromObject(o);
    assert.ok(!box.isEmpty(), name);
  }
  assert.throws(() => PARTS3D.box.make(THREE, st, { color: 'nope' }), /no material color/);
  assert.throws(() => PARTS3D.holeGround.make(THREE, st, { hole: 'star' }), /round or square/);
  const g = PARTS3D.holeGround.make(THREE, st, { hole: 'square' });
  near(new THREE.Box3().setFromObject(g).min.y, 0, 1e-6);
});

test('idle3d: oscillations scale with amp and envelope, spin keeps turning', () => {
  const o = idle3d('bob', 0.25, { amp: 2, period: 1 });
  near(o.dy, 2);
  near(idle3d('bob', 0.25, { amp: 2, period: 1, env: 0.5 }).dy, 1);
  near(idle3d('sway', 0.25, { amp: 1, period: 1, radius: 2 }).rz, 0.5);
  near(idle3d('pulse', 0.25, { amp: 1, period: 1, radius: 4 }).s, 1.25);
  near(idle3d('nudge', 0.75, { amp: 1, period: 1 }).dx, -1);
  const z = idle3d('none', 0.3, { amp: 5, period: 1 });
  assert.deepEqual(z, { dx: 0, dy: 0, rx: 0, ry: 0, rz: 0, s: 1 });
  near(idle3d('spin', 0, { amp: 1, period: 1, spinTime: 4 }).ry, 2 * Math.PI);
  assert.throws(() => idle3d('wobble', 0, { amp: 1, period: 1 }), /unknown idle kind/);
});

test('idle scope: none is off, all is on, moving fades out at the end of the moving share', () => {
  assert.equal(idleEnvelope('none', 0.1, 0.8), 0);
  assert.equal(idleEnvelope('all', 0.99, 0.2), 1);
  assert.equal(idleEnvelope('moving', 0.5, 0.8), 1);
  assert.equal(idleEnvelope('moving', 0.8, 0.8), 0);
  assert.equal(idleEnvelope('moving', 0.95, 0.8), 0);
  const mid = idleEnvelope('moving', 0.7, 0.8);
  assert.ok(mid > 0 && mid < 1);
  assert.equal(idleEnvelope('moving', 0.5, 1), 1);
  assert.throws(() => idleEnvelope('sometimes', 0, 0.5), /unknown idle scope/);
});

test('idleTime is the integral of the envelope: it grows, then holds', () => {
  near(idleTime('all', 0.5, 3, 0.4), 1.5);
  near(idleTime('moving', 0.5, 3, 0.8), 1.5);  // before the fade (0.56)
  const hold = idleTime('moving', 0.8, 3, 0.8);
  near(idleTime('moving', 1, 3, 0.8), hold);
  near(hold, 3 * (0.56 + 0.24 * 0.5), 1e-9);
  let prev = -1;
  for (let l = 0; l <= 1; l += 0.01) { const v = idleTime('moving', l, 3, 0.8); assert.ok(v >= prev - 1e-12); prev = v; }
});
