import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { RIGS, rigPose, moveProgress, fitDistance, basePose } from '../../skills/video-forge/engine/three3d/rigs.js';

const P = { target: [0, 1, 0], distance: 10, height: 3, angle_deg: 0, fov: 35 };
const near = (a, b, eps = 1e-9) => assert.ok(Math.abs(a - b) < eps, `${a} != ${b}`);
const vnear = (a, b, eps = 1e-9) => a.forEach((x, k) => near(x, b[k], eps));
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
const flat = (a, b) => Math.hypot(a[0] - b[0], a[2] - b[2]);

test('RIGS matches the schema enum, in order', () => {
  const schema = JSON.parse(fs.readFileSync(new URL('../../skills/video-forge/schema/format.schema.json', import.meta.url)));
  const cam = schema.tree.art.keys.knobs.keys.camera.keys;
  assert.deepEqual(RIGS, cam.rigs.items.enum);
  assert.deepEqual(RIGS, cam.default_rig.enum);
  assert.equal(RIGS.length, 7);
});

test('basePose puts the camera at distance/height/angle around the target', () => {
  const b = basePose(P);
  vnear(b.pos, [0, 4, 10]);
  vnear(b.look, [0, 1, 0]);
  const b90 = basePose({ ...P, angle_deg: 90 });
  vnear(b90.pos, [10, 4, 0], 1e-9);
});

test('static never moves', () => {
  for (const u of [0, 0.3, 1]) { vnear(rigPose('static', P, u).pos, [0, 4, 10]); vnear(rigPose('static', P, u).look, [0, 1, 0]); }
});

test('every rig starts at the base pose (follow: around its subject)', () => {
  for (const k of RIGS.filter((r) => r !== 'truck' && r !== 'crane' && r !== 'follow')) vnear(rigPose(k, P, 0).pos, [0, 4, 10]);
});

test('push_in ends closer, pull_back ends farther, both keep looking at the target', () => {
  const a = rigPose('push_in', { ...P, amount: 0.3 }, 1);
  near(flat(a.pos, P.target), 7);
  vnear(a.look, P.target);
  const b = rigPose('pull_back', { ...P, amount: 0.3 }, 1);
  near(flat(b.pos, P.target), 13);
  assert.ok(flat(rigPose('push_in', P, 0.5).pos, P.target) < 10);
});

test('truck slides sideways in parallel and is centred half way', () => {
  const s = rigPose('truck', { ...P, amount: 0.4 }, 0), e = rigPose('truck', { ...P, amount: 0.4 }, 1);
  near(e.pos[0] - s.pos[0], 4);
  near(e.look[0] - s.look[0], 4);
  near(s.pos[2], 10); near(e.pos[2], 10); near(s.pos[1], 4);
  vnear(rigPose('truck', P, 0.5).pos, [0, 4, 10]);
});

test('crane rises and keeps looking at the target', () => {
  const s = rigPose('crane', { ...P, amount: 0.4 }, 0), e = rigPose('crane', { ...P, amount: 0.4 }, 1);
  near(e.pos[1] - s.pos[1], 4);
  vnear(e.look, P.target);
  vnear(rigPose('crane', P, 0.5).pos, [0, 4, 10]);
  assert.ok(rigPose('crane', { ...P, amount: -0.4 }, 1).pos[1] < 4);
});

test('orbit turns sweep_deg around the target at a constant radius', () => {
  const e = rigPose('orbit', { ...P, sweep_deg: 90 }, 1);
  vnear(e.pos, [10, 4, 0], 1e-9);
  near(flat(rigPose('orbit', { ...P, sweep_deg: 90 }, 0.37).pos, P.target), 10);
});

test('follow keeps the same offset from a moving subject', () => {
  const path = [[-4, 0.5, 0], [4, 0.5, 0]];
  const a = rigPose('follow', { ...P, path }, 0), b = rigPose('follow', { ...P, path }, 1);
  vnear(a.look, [-4, 0.5, 0]); vnear(b.look, [4, 0.5, 0]);
  vnear([b.pos[0] - a.pos[0], b.pos[1] - a.pos[1], b.pos[2] - a.pos[2]], [8, 0, 0]);
  // a fixed subject point is a fixed camera: rigPose takes the subject as given (cameraAt reads a
  // moving subject at the held moment, camera.test.mjs), so u has no effect on it
  const c = rigPose('follow', { ...P, subject: [1, 2, 3] }, 0.4), c1 = rigPose('follow', { ...P, subject: [1, 2, 3] }, 1);
  vnear(c.look, [1, 2, 3]);
  vnear(c.pos, c1.pos);
  near(dist(c.pos, [1, 2, 3]), Math.hypot(10, 3));
});

test('fov passes through; unknown rigs and bad u throw', () => {
  assert.equal(rigPose('orbit', P, 0.5).fov, 35);
  assert.throws(() => rigPose('dolly_zoom', P, 0), /unknown camera rig/);
  assert.throws(() => rigPose('static', { ...P, target: [0, 0] }, 0), /target/);
});

test('moveProgress moves only in the first p of the scene, then holds', () => {
  for (const l of [0, 0.5, 1]) assert.equal(moveProgress(l, 0), 0);
  near(moveProgress(0, 0.5), 0);
  near(moveProgress(0.25, 0.5), 0.5);
  near(moveProgress(0.5, 0.5), 1);
  near(moveProgress(0.8, 0.5), 1);
  near(moveProgress(1, 1), 1);
  let prev = -1;
  for (let l = 0; l <= 1.0001; l += 0.01) { const v = moveProgress(l, 0.6); assert.ok(v >= prev - 1e-12); prev = v; }
  assert.ok(moveProgress(0.05, 0.6) < 0.05 / 0.6, 'eases in');
});

test('fitDistance keeps a sphere inside both the vertical and the horizontal field', () => {
  const tall = fitDistance(2, 35, 1080 / 1920), wide = fitDistance(2, 35, 1920 / 1080);
  assert.ok(tall > wide, 'a tall view needs to stand farther back');
  const half = (35 / 2) * Math.PI / 180;
  near(wide, 2 / Math.sin(half), 1e-9);
  const hHalf = Math.atan(Math.tan(half) * 1080 / 1920);
  near(tall, 2 / Math.sin(hHalf), 1e-9);
  near(fitDistance(2, 35, 1920 / 1080, 1.2), 1.2 * wide, 1e-9);
});
