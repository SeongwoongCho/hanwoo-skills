import test from 'node:test';
import assert from 'node:assert/strict';
import {
  ENTER_KINDS, IDLE_KINDS, enter, enterTransform, idleAt, idleWeight, idleTime, idleTransform, idleExtent,
} from '../../skills/video-forge/engine/flat2d/motion.js';

test('idle extent: the box an idle motion can reach at its largest amplitude', () => {
  const b = { x: 0, y: 0, width: 10, height: 10 };
  assert.deepEqual(idleExtent('bob', b, { amp: 5 }), { x: 0, y: -5, width: 10, height: 20 });
  assert.deepEqual(idleExtent('drift', b, { amp: 4 }), { x: -4, y: -2, width: 18, height: 14 });
  assert.deepEqual(idleExtent('blink', b, { amp: 4 }), b);
  // spin: the circle through the farthest corner around the pivot
  const s = idleExtent('spin', b, { amp: 1, cx: 0, cy: 0 });
  const r = Math.hypot(10, 10);
  assert.ok(Math.abs(s.x + r) < 1e-9 && Math.abs(s.width - 2 * r) < 1e-9 && Math.abs(s.height - 2 * r) < 1e-9);
  // pulse: scaled about the pivot by 1 + amp %
  const p = idleExtent('pulse', b, { amp: 10, cx: 0, cy: 0 });
  assert.ok(Math.abs(p.width - 11) < 1e-9 && p.x === 0);
  // sway contains the still box and the box turned by +-amp degrees
  const w = idleExtent('sway', b, { amp: 30, cx: 0, cy: 0 });
  assert.ok(w.x < 0 && w.y < 0 && w.x + w.width >= 10 && w.y + w.height >= 10);
  assert.throws(() => idleExtent('wobble', b, { amp: 1 }), /unknown idle kind/);
});

test('entrance kinds end at rest and start hidden or away', () => {
  for (const k of ENTER_KINDS) {
    const e = enter(k, 1);
    assert.deepEqual([e.opacity, e.dx, e.dy, e.scale, e.draw], [1, 0, 0, 1, 1], k);
  }
  assert.equal(enter('fade', 0).opacity, 0);
  assert.ok(Math.abs(enter('pop', 0).scale) < 1e-12);
  assert.equal(enter('slide', 0, { dist: 100, from: 'r' }).dx, 100);
  assert.equal(enter('slide', 0, { dist: 100, from: 'u' }).dy, -100);
  assert.equal(enter('draw', 0).draw, 0);
  assert.throws(() => enter('zoom', 0.5), /unknown entrance kind/);
  assert.equal(enterTransform(enter('fade', 1)), '');
  assert.match(enterTransform(enter('pop', 0.5), 10, 20), /translate\(10 20\) scale/);
});

test('idle kinds are pure functions of t and repeat every period', () => {
  const o = { amp: 4, period: 2, phase: 0 };
  for (const k of IDLE_KINDS) {
    const a = idleAt(k, 0.37, o), b = idleAt(k, 0.37, o), c = idleAt(k, 2.37, o);
    assert.deepEqual(a, b, `${k} is deterministic`);
    if (k !== 'spin') for (const key of ['dx', 'dy', 'scale', 'opacity']) assert.ok(Math.abs(a[key] - c[key]) < 1e-9, `${k}.${key} periodic`);
  }
  assert.ok(Math.abs(idleAt('bob', 0.5, o).dy + 4) < 1e-9);          // quarter period: top of the bob
  assert.ok(Math.abs(idleAt('sway', 0.5, o).rot - 4) < 1e-9);
  assert.ok(Math.abs(idleAt('pulse', 0.5, o).scale - 1.04) < 1e-9);
  assert.equal(idleAt('spin', 1, o).rot, 180);
  assert.equal(idleAt('blink', 0.2, o).opacity, 1);
  assert.ok(idleAt('blink', 1.88, o).opacity < 1);
  assert.throws(() => idleAt('wobble', 0, o), /unknown idle kind/);
});

test('idle scope: none is off, all is on, moving fades out by move_share and stays still after', () => {
  const move = 0.78;
  assert.equal(idleWeight('none', 0.2, move), 0);
  assert.equal(idleWeight('all', 0.99, move), 1);
  assert.equal(idleWeight('moving', 0.1, move), 1);
  const mid = idleWeight('moving', 0.74, move);
  assert.ok(mid > 0 && mid < 1);
  assert.equal(idleWeight('moving', move, move), 0);
  assert.equal(idleWeight('moving', 0.95, move), 0);
  assert.throws(() => idleWeight('some', 0.5, move), /scope/);
  assert.equal(idleTransform(idleAt('bob', 0.5, { amp: 4, period: 2 }), 0), '');
});

test('spin time keeps growing while moving and stops after move_share', () => {
  const move = 0.78, len = 3;
  const a = idleTime('moving', 0.5, len, move), b = idleTime('moving', 0.78, len, move), c = idleTime('moving', 1, len, move);
  assert.equal(a, 1.5);
  assert.ok(b > a && b < 0.78 * len);
  assert.equal(b, c);
  assert.equal(idleTime('none', 0.5, len, move), 0);
  assert.equal(idleTime('all', 0.5, len, move), 1.5);
  // continuous at the start of the slow-down
  assert.ok(Math.abs(idleTime('moving', 0.7 * move + 1e-9, len, move) - 0.7 * move * len) < 1e-6);
});
