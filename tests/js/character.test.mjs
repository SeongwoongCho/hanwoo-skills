import test from 'node:test';
import assert from 'node:assert/strict';
import * as shared from '../../skills/video-forge/engine/shared/character.js';
import * as flat from '../../skills/video-forge/engine/flat2d/character.js';

test('standard names', () => {
  assert.deepEqual(shared.POSES, ['base', 'point', 'surprise', 'think', 'joy']);
  assert.deepEqual(shared.ACTIONS, ['enter', 'nod', 'bounce']);
  assert.deepEqual(shared.LEVELS, ['L0', 'L1', 'L2']);
  assert.deepEqual(Object.keys(shared.POSE_TABLE), shared.POSES);
  for (const p of shared.POSES) assert.ok(shared.EXPRESSIONS.includes(shared.POSE_TABLE[p].expr));
});

test('flat2d re-exports the shared character with the hand names', () => {
  for (const n of ['limb', 'face', 'BODY', 'character', 'rig']) {
    assert.equal(typeof flat[n], typeof shared[n], n);
    assert.equal(flat[n], shared[n], n);
  }
  for (const b of ['round', 'sheet', 'scroll', 'book']) assert.equal(typeof shared.BODY[b], 'function', b);
});

test('what each level can do', () => {
  const can = (l, w) => shared.levelCan(l, w);
  assert.ok(can('L0', 'act') && !can('L0', 'pose') && !can('L0', 'expr'));
  assert.ok(can('L1', 'pose') && !can('L1', 'expr') && !can('L1', 'arm') && !can('L1', 'hold'));
  assert.ok(['act', 'pose', 'expr', 'arm', 'hold'].every((w) => can('L2', w)));
  assert.throws(() => can('L9', 'act'), /unknown character level/);
});

test('actions are pure and end at rest', () => {
  assert.deepEqual(shared.actState('enter', 1), { tf: 'translate(0 0.00) scale(1.0000)', opacity: 1 });
  assert.equal(shared.actState('enter', 0).opacity, 0);
  assert.equal(shared.actState('nod', 1).tf, 'rotate(0.000 0 170)');
  assert.equal(shared.actState('bounce', 0.25).tf, 'translate(0 -46.00)');
  assert.throws(() => shared.actState('wave', 0.5), /unknown action/);
});
