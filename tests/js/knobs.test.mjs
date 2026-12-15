// Stage-level rhythm knobs (punch at cuts, opening still, camera travel) and the knob maps.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { EXTRA_DEFAULTS, rhythmExtras, punchScale, introTime } from '../../skills/video-forge/engine/flat2d/motion.js';
import { EXTRA_DEFAULTS_3D, rhythmExtras3d, punchFov, introHold, cameraAt, rigPose } from '../../skills/video-forge/engine/three3d/rigs.js';
import { makeSpec } from '../../skills/video-forge/engine/shared/spec.js';

const VF = new URL('../../skills/video-forge/', import.meta.url);
const read = (rel) => JSON.parse(fs.readFileSync(new URL(rel, VF), 'utf8'));
const near = (a, b, eps = 1e-9) => assert.ok(Math.abs(a - b) < eps, `${a} != ${b}`);
const P = { target: [0, 1, 0], distance: 10, height: 3, angle_deg: 0, fov: 35 };

test('a spec without the new keys reads the defaults (old renders stay the same)', () => {
  const base = read('engine/samples/specs/flat2d-vertical.json');
  const old = JSON.parse(JSON.stringify(base));
  delete old.rhythm.knobs.punch; delete old.rhythm.knobs.intro_still_s;
  assert.deepEqual(rhythmExtras(makeSpec(old)), { punch: { ...EXTRA_DEFAULTS.punch }, intro_still_s: 0 });
  // the sample specs carry the defaults explicitly
  assert.deepEqual(rhythmExtras(makeSpec(base)), rhythmExtras(makeSpec(old)));
  const s3 = read('engine/samples/specs/three3d-vertical.json');
  assert.deepEqual(rhythmExtras3d(makeSpec(s3)), { camera_travel: 1, punch: { ...EXTRA_DEFAULTS_3D.punch }, intro_still_s: 0 });
});

test('punch: off at scale 0, starts at 1 + scale, settles by dur_s, never below 1', () => {
  assert.equal(punchScale(0, { scale: 0, dur_s: 0.4 }), 1);
  near(punchScale(0, { scale: 0.1, dur_s: 0.4 }), 1.1);
  assert.equal(punchScale(0.4, { scale: 0.1, dur_s: 0.4 }), 1);
  assert.equal(punchScale(-0.1, { scale: 0.1, dur_s: 0.4 }), 1);
  let prev = Infinity;
  for (let s = 0; s < 0.4; s += 0.02) {
    const v = punchScale(s, { scale: 0.1, dur_s: 0.4 });
    assert.ok(v <= prev && v >= 1);
    prev = v;
  }
});

test('intro still: holds the opening scene at still_s, leaves later scenes and later times alone', () => {
  assert.equal(introTime(0.5, 0, 0, 7), 0.5);           // off
  assert.equal(introTime(0.5, 2, 0, 7), 2);             // held
  assert.equal(introTime(2.5, 2, 0, 7), 2.5);           // after
  assert.equal(introTime(8, 2, 7, 14), 8);              // not the opening scene
  near(introTime(0.2, 2, 0, 1), 1 - 1e-3);              // opening shorter than the still: its last moment
  const h = introHold(0.5, 0.5 / 7, { start: 0, end: 7 }, 2);
  near(h.t, 2); near(h.local, 2 / 7);
  assert.deepEqual(introHold(3, 3 / 7, { start: 0, end: 7 }, 2), { t: 3, local: 3 / 7 });
});

test('camera travel scales every rig distance; 1 is the rig as before', () => {
  for (const rig of ['push_in', 'pull_back', 'truck', 'crane', 'orbit']) {
    const shot = { ...P, rig };
    const a = cameraAt(shot, 1, 6, 1), b = cameraAt(shot, 1, 6, 1, { travel: 1 });
    assert.deepEqual(a, b, rig);
    const start = rigPose(rig, P, 0).pos;
    const d = (pose) => Math.hypot(...pose.pos.map((x, k) => x - start[k]));
    const half = cameraAt(shot, 1, 6, 1, { travel: 0.5 }), dbl = cameraAt(shot, 1, 6, 1, { travel: 2 });
    assert.ok(d(half) < d(a) && d(a) < d(dbl), rig);
  }
  assert.deepEqual(cameraAt({ ...P, rig: 'static' }, 1, 6, 1, { travel: 3 }), rigPose('static', P, 0));
});

test('punch fov: narrower at the cut, back to the fov by dur_s', () => {
  assert.equal(punchFov(35, 0, { scale: 0, dur_s: 0.4 }), 35);
  const f0 = punchFov(35, 0, { scale: 0.1, dur_s: 0.4 });
  near(Math.tan((f0 * Math.PI) / 360) * 1.1, Math.tan((35 * Math.PI) / 360), 1e-9);
  assert.equal(punchFov(35, 0.4, { scale: 0.1, dur_s: 0.4 }), 35);
});

test('knob maps: every knob path is a schema path, directions are +1/-1, steps fit the range', () => {
  const schema = read('schema/format.schema.json');
  const node = (path) => path.split('/').filter(Boolean).reduce((n, k) => (n && n.keys ? n.keys[k] : undefined), { keys: schema.tree });
  for (const fam of ['flat2d', 'three3d']) {
    const km = read(`engine/${fam}/knobmap.json`);
    assert.equal(km.family, fam);
    assert.ok(km.knobs.length > 0);
    for (const k of km.knobs) {
      const n = node(k.path);
      assert.ok(n, `${fam}: ${k.path} is not in the schema`);
      assert.ok(!n.engine || fam in n.engine, `${fam}: ${k.path} is not a ${fam} knob`);
      assert.ok(Array.isArray(k.range) && k.range[0] < k.range[1], k.path);
      assert.ok(k.step > 0 && k.step <= k.range[1] - k.range[0], k.path);
      assert.ok(Object.keys(k.metrics).length > 0, k.path);
      for (const [m, dir] of Object.entries(k.metrics)) assert.ok(dir === 1 || dir === -1, `${k.path} ${m}`);
    }
  }
});
