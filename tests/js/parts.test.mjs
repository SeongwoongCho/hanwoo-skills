import test from 'node:test';
import assert from 'node:assert/strict';
import * as parts from '../../skills/video-forge/engine/flat2d/parts.js';
import { IDLE_KINDS } from '../../skills/video-forge/engine/flat2d/motion.js';

const NAMES = ['doc', 'certificate', 'building', 'envelope', 'arrow', 'tag', 'beforeAfter', 'crosshatch', 'vat', 'question', 'crumbs'];

test('the eleven hand parts are exported under the same names, plus C', () => {
  for (const n of NAMES) assert.equal(typeof parts[n], 'function', n);
  assert.equal(typeof parts.C, 'object');
});

test('every part is paired with a draw function and a known idle motion', () => {
  assert.deepEqual(Object.keys(parts.PARTS), NAMES);
  for (const n of NAMES) {
    const e = parts.PARTS[n];
    assert.equal(typeof e.draw, 'function', n);
    assert.ok(IDLE_KINDS.includes(e.idle.kind), `${n}: ${e.idle.kind}`);
    assert.ok(e.idle.amp > 0 && e.idle.period > 0, n);
  }
});
