// The first frame of every scene must show its picture: a hard cut to a stage on which every part
// still has to enter reads as dropped frames (M2: 1-6 empty frames at each landscape cut, 0.4 s in 3D).
import test from 'node:test';
import assert from 'node:assert/strict';
import { FIRST_FRAME_MIN_SHARE, clipArea, ndcArea, firstFrameShare, firstFrameIssue, firstFrameRefuse, cutTo } from '../../skills/video-forge/engine/shared/firstframe.js';

test('clipArea: the part of a box inside the view', () => {
  const view = { x: 0, y: 0, width: 100, height: 50 };
  assert.equal(clipArea({ x: 10, y: 10, width: 20, height: 10 }, view), 200);
  assert.equal(clipArea({ x: -10, y: 40, width: 20, height: 20 }, view), 100);   // 10 x 10 inside
  assert.equal(clipArea({ x: 200, y: 0, width: 20, height: 20 }, view), 0);
  assert.equal(clipArea({ x: 0, y: 0, width: 0, height: 20 }, view), 0);
});

test('ndcArea: share of the view a set of projected corners covers (clipped, nothing behind the camera)', () => {
  const sq = (h, z = 0.5) => [[-h, -h, z], [h, -h, z], [-h, h, z], [h, h, z]];
  assert.ok(Math.abs(ndcArea(sq(0.5)) - 0.25) < 1e-12);           // half of each side: a quarter of the view
  assert.equal(ndcArea(sq(3)), 1);                                // larger than the view: the whole view
  assert.equal(ndcArea(sq(0.5, 1.5)), 0);                         // beyond the far plane / behind the camera
  assert.equal(ndcArea([[2, 2, 0.5], [3, 3, 0.5]]), 0);           // outside the view
  assert.equal(ndcArea([]), 0);
});

test('firstFrameShare: first state ink over the fullest state', () => {
  assert.equal(firstFrameShare([0, 5, 10, 10]), 0);
  assert.equal(firstFrameShare([5, 5, 10, 10]), 0.5);
  assert.equal(firstFrameShare([0, 0, 0]), 1);                    // a scene that never draws is not this check's business
  assert.equal(firstFrameShare([12, 10]), 1);
});

test('firstFrameIssue names the scene when its first frame is (nearly) empty, else null', () => {
  assert.ok(FIRST_FRAME_MIN_SHARE > 0 && FIRST_FRAME_MIN_SHARE < 1);
  const msg = firstFrameIssue('sum', [0.0005, 0.2, 0.4, 0.4, 0.4, 0.4, 0.4]);
  assert.match(msg, /scene "sum"/);
  assert.match(msg, /first frame/);
  assert.match(msg, /0\.1 ?%/);
  assert.equal(firstFrameIssue('ok', [0.3, 0.4, 0.4]), null);
  assert.equal(firstFrameIssue('edge', [FIRST_FRAME_MIN_SHARE, 1]), null);
  assert.match(firstFrameIssue('edge', [FIRST_FRAME_MIN_SHARE - 0.01, 1]), /scene "edge"/);
  assert.equal(firstFrameIssue('never', [0, 0]), null);
});

test('cutTo: scenes the timeline cuts to after the start (the opening scene is not a cut)', () => {
  const tl = { scenes: [{ ev: 'a', start: 0 }, { ev: 'b', start: 2 }, { ev: 'a', start: 0 }] };
  assert.equal(cutTo(tl, 'a'), false);
  assert.equal(cutTo(tl, 'b'), true);
  assert.equal(cutTo(tl, 'nowhere'), false);
  assert.equal(cutTo({ scenes: [{ ev: 'a', start: 0 }, { ev: 'a', start: 5 }] }, 'a'), true);
});

test('firstFrameRefuse: throws by default, lists and warns under --first-frame warn', () => {
  assert.throws(() => firstFrameRefuse(['scene "two": empty'], {}), /mount: scene "two"/);
  const g = { __vfFirstFrame: 'warn' };
  const warn = console.warn, said = [];
  console.warn = (...a) => said.push(a.join(' '));
  try { firstFrameRefuse(['scene "two": empty'], g); } finally { console.warn = warn; }
  assert.deepEqual(g.__vfFirstFrameAllowed, ['scene "two": empty']);
  assert.match(said[0], /^first-frame \(allowed\): scene "two"/);
});
