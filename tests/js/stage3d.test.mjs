import test from 'node:test';
import assert from 'node:assert/strict';
import { holdDrift, shiftShot, safeFitIssue } from '../../skills/video-forge/engine/three3d/stage.js';

// The cut on the nearest frame (a scene end rounded to 4 decimals) is shared: sceneIndex(scenes, t, fps)
// in engine/shared/timeline.js, tested in timeline.test.mjs.

test('hold drift turns the camera about the look point only after the move share', () => {
  const pose = { pos: [0, 5, 10], look: [0, 1, 0], fov: 40 };
  assert.equal(holdDrift(pose, 0, 1, 0.6), pose);
  assert.equal(holdDrift(pose, 6, 0.5, 0.6), pose);
  const end = holdDrift(pose, 6, 1, 0.6);
  const r0 = Math.hypot(10, 0), r1 = Math.hypot(end.pos[0] - 0, end.pos[2] - 0);
  assert.ok(Math.abs(r0 - r1) < 1e-9);                  // same distance, same height
  assert.equal(end.pos[1], 5);
  const deg = (Math.atan2(end.pos[0], end.pos[2]) * 180) / Math.PI;
  assert.ok(Math.abs(Math.abs(deg) - 6) < 1e-9);
  const mid = holdDrift(pose, 6, 0.8, 0.6);
  assert.ok(Math.abs(Math.abs((Math.atan2(mid.pos[0], mid.pos[2]) * 180) / Math.PI) - 3) < 1e-9);
});

test('keepSafe run correction: same shift and scale on every scene of a run keeps a chained push_in chained', () => {
  const a = { rig: 'push_in', target: [0, 1, 0], distance: 10, height: 6, amount: 0.2, drift_deg: 4 };
  const end = (s) => ({ target: s.target, distance: s.distance * (1 - s.amount), height: s.height * (1 - s.amount) });
  const b = { rig: 'orbit', ...end(a), sweep_deg: 20 };
  const d = [0.5, -0.8, 0.25], g = 1.3;
  const a2 = shiftShot(a, d, g), b2 = shiftShot(b, d, g);
  assert.deepEqual(b2.target, end(a2).target);
  assert.ok(Math.abs(b2.distance - end(a2).distance) < 1e-12 && Math.abs(b2.height - end(a2).height) < 1e-12);
  assert.equal(a2.drift_deg, 4); assert.equal(b2.sweep_deg, 20); assert.equal(b2.rig, 'orbit');
  assert.deepEqual(a.target, [0, 1, 0]);                // the input is not changed
  assert.ok(Math.abs(a2.height / a2.distance - a.height / a.distance) < 1e-12);
});

test('keepSafe that cannot fit the subject gives a scene note (a warning, not a throw)', () => {
  const r = { x: 60, y: 300, w: 960, h: 1200 };
  assert.equal(safeFitIssue('a', { x0: 60, y0: 300, x1: 1020, y1: 1500 }, r), null);
  assert.equal(safeFitIssue('a', { x0: 59.6, y0: 300, x1: 1020.4, y1: 1500 }, r), null);   // half a pixel of slack
  const msg = safeFitIssue('lid', { x0: 40, y0: 280, x1: 1040, y1: 1700 }, r);
  assert.match(msg, /^scene "lid": keepSafe could not fit/);
  assert.match(msg, /x 40-1040, y 280-1700 px is outside x 60-1020, y 300-1500 px/);
  assert.match(msg, /sideways offset is not corrected/);
});
