import test from 'node:test';
import assert from 'node:assert/strict';
import { clamp, sm, eo, pr, lerp, eio, bo } from '../../skills/video-forge/engine/shared/ease.js';

test('hand easing names keep their values', () => {
  assert.equal(clamp(2), 1); assert.equal(clamp(-1), 0); assert.equal(clamp(5, 0, 10), 5);
  assert.equal(sm(0.5), 0.5); assert.equal(sm(2), 1);
  assert.equal(eo(0), 0); assert.equal(eo(1), 1); assert.equal(eo(0.5), 0.875);
  assert.equal(pr(5, 0, 10), 0.5); assert.equal(pr(-5, 0, 10), 0);
  assert.equal(lerp(10, 20, 0.25), 12.5);
});

test('added easings start at 0 and end at 1', () => {
  for (const f of [eio, bo]) { assert.ok(Math.abs(f(0)) < 1e-12); assert.ok(Math.abs(f(1) - 1) < 1e-12); }
  assert.equal(eio(0.5), 0.5);
  assert.ok(bo(0.7) > 1, 'back-out overshoots');
});
