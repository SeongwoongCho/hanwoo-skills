// cameraAt: the camera of a three3d shot as a pure function of the scene progress, so the
// camera_move_share contract (rigs move only in the first p of a scene) is tested outside the browser.
import test from 'node:test';
import assert from 'node:assert/strict';
import { RIGS, rigPose, moveProgress, cameraAt, holdLocal } from '../../skills/video-forge/engine/three3d/rigs.js';

const BASE = { target: [0, 1, 0], distance: 10, height: 3, angle_deg: 15, fov: 35 };
const SHOT = {
  static: { rig: 'static', ...BASE },
  push_in: { rig: 'push_in', ...BASE },
  pull_back: { rig: 'pull_back', ...BASE, amount: 0.4 },
  truck: { rig: 'truck', ...BASE, amount: -0.3 },
  crane: { rig: 'crane', ...BASE },
  orbit: { rig: 'orbit', ...BASE, sweep_deg: 60 },
  follow: { rig: 'follow', ...BASE, path: [[-2, 0.5, 0], [3, 0.5, 1]] },
};
const DUR = 6.5;
const same = (a, b, eps = 1e-12) => {
  for (const k of ['pos', 'look']) a[k].forEach((x, i) => assert.ok(Math.abs(x - b[k][i]) < eps, `${k}[${i}] ${x} != ${b[k][i]}`));
  assert.equal(a.fov, b.fov);
};
const differ = (a, b) => assert.ok(a.pos.some((x, i) => Math.abs(x - b.pos[i]) > 1e-6), 'camera should have moved');

test('every rig in RIGS has a shot here', () => {
  assert.deepEqual(Object.keys(SHOT).sort(), [...RIGS].sort());
});

test('holdLocal: the scene progress at which the move stops', () => {
  assert.equal(holdLocal(0.7, 0), 0);
  assert.equal(holdLocal(0.2, 0.5), 0.2);
  assert.equal(holdLocal(0.9, 0.5), 0.5);
  assert.equal(holdLocal(0.9, 1), 0.9);
  assert.equal(holdLocal(0.9, 3), 0.9);
});

test('static never moves, whatever p is', () => {
  for (const p of [0, 0.3, 0.6, 1]) {
    const a = cameraAt(SHOT.static, 0, DUR, p);
    for (const l of [0.1, 0.5, 0.99, 1]) same(cameraAt(SHOT.static, l, DUR, p), a);
  }
});

test('every rig holds after the first p of the scene', () => {
  for (const rig of RIGS) {
    for (const p of [0.25, 0.6]) {
      const at = cameraAt(SHOT[rig], p, DUR, p);
      for (const l of [p + 0.01, 0.8, 1]) same(cameraAt(SHOT[rig], l, DUR, p), at);
      if (rig !== 'static') differ(cameraAt(SHOT[rig], 0, DUR, p), at);
    }
  }
});

test('the pose before the hold is the rig at moveProgress', () => {
  for (const rig of RIGS) {
    if (rig === 'static') continue;
    const { rig: _r, ...params } = SHOT[rig];
    const l = 0.2, p = 0.6;
    same(cameraAt(SHOT[rig], l, DUR, p), rigPose(rig, params, moveProgress(l, p)));
  }
});

test('p = 0 keeps every rig at its start pose; p = 1 moves through the whole scene', () => {
  for (const rig of RIGS) {
    const start = cameraAt(SHOT[rig], 0, DUR, 0);
    for (const l of [0.3, 1]) same(cameraAt(SHOT[rig], l, DUR, 0), start);
    if (rig === 'static') continue;
    differ(cameraAt(SHOT[rig], 0.5, DUR, 1), cameraAt(SHOT[rig], 0.9, DUR, 1));
    const { rig: _r, ...params } = SHOT[rig];
    same(cameraAt(SHOT[rig], 1, DUR, 1), rigPose(rig, params, 1));
  }
});

test('follow with a moving subject function stops with the move: the subject is read at the hold', () => {
  const seen = [];
  const subject = (local, t) => { seen.push([local, t]); return [4 * local, 0.5, -local]; };
  const shot = { rig: 'follow', ...BASE, subject };
  const p = 0.4, start = 10;
  const held = cameraAt(shot, p, DUR, p, { start });
  for (const l of [0.5, 0.75, 1]) same(cameraAt(shot, l, DUR, p, { start }), held);
  assert.deepEqual(held.look, [4 * p, 0.5, -p]);
  // the function is asked at the held moment, in scene progress and in seconds
  const last = seen[seen.length - 1];
  assert.equal(last[0], p);
  assert.ok(Math.abs(last[1] - (start + p * DUR)) < 1e-12);
  // before the hold it follows
  const early = cameraAt(shot, 0.1, DUR, p, { start });
  assert.deepEqual(early.look, [0.4, 0.5, -0.1]);
  // p = 0: the subject's start position for the whole scene
  for (const l of [0, 0.5, 1]) assert.deepEqual(cameraAt(shot, l, DUR, 0).look, [0, 0.5, -0]);
});

test('follow with an object subject goes through resolve at the held moment', () => {
  const obj = { isObject3D: true };
  const calls = [];
  const resolve = (s, local, t) => { calls.push([s, local, t]); return [local, 0, 0]; };
  const shot = { rig: 'follow', ...BASE, subject: obj };
  const a = cameraAt(shot, 0.9, DUR, 0.5, { start: 2, resolve });
  assert.equal(calls.length, 1);
  assert.equal(calls[0][0], obj);
  assert.equal(calls[0][1], 0.5);
  assert.ok(Math.abs(calls[0][2] - (2 + 0.5 * DUR)) < 1e-12);
  assert.deepEqual(a.look, [0.5, 0, 0]);
  assert.throws(() => cameraAt(shot, 0.9, DUR, 0.5), /resolve/);
});

test('a shot cannot carry its own move share', () => {
  assert.throws(() => cameraAt({ ...SHOT.orbit, move_share: 1 }, 0.5, DUR, 0.5), /move_share/);
});
