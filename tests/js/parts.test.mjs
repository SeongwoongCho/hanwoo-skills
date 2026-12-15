import test from 'node:test';
import assert from 'node:assert/strict';
import * as parts from '../../skills/video-forge/engine/flat2d/parts.js';
import { IDLE_KINDS } from '../../skills/video-forge/engine/flat2d/motion.js';
import { pickColor, lineRatio } from '../../skills/video-forge/engine/shared/svg.js';
import { readFileSync } from 'node:fs';

const NAMES = ['doc', 'certificate', 'building', 'envelope', 'arrow', 'tag', 'beforeAfter', 'crosshatch', 'vat', 'question', 'crumbs'];

test('the eleven hand parts are exported under the same names, plus C', () => {
  for (const n of NAMES) assert.equal(typeof parts[n], 'function', n);
  assert.equal(typeof parts.C, 'object');
});

test('colors come from palette names, falling back to names the palette has, then the ink', () => {
  const pal = { paper2: '#E7DCBE', grey: '#9B9B9A', rule: '#C9B88E' };
  assert.equal(pickColor(pal, ['rule', 'grey'], '#3C3C3C'), '#C9B88E');
  assert.equal(pickColor(pal, ['paper3', 'paper2'], '#3C3C3C'), '#E7DCBE');
  assert.equal(pickColor(pal, ['eye'], '#3C3C3C'), '#3C3C3C');
  assert.equal(pickColor({}, ['white'], '#3C3C3C'), '#3C3C3C');
});

test('line widths inside parts are ratios of line_px (the reference line is 9 px)', () => {
  assert.equal(lineRatio(9, 7), 7);
  assert.equal(lineRatio(9, 14), 14);
  assert.equal(lineRatio(9, 5), 5);
  assert.equal(lineRatio(18, 7), 14);
});

test('no color is hard-coded in the parts, the character or the drawing basics', () => {
  const ENG = new URL('../../skills/video-forge/engine/', import.meta.url);
  for (const f of ['flat2d/parts.js', 'shared/character.js', 'shared/svg.js']) {
    const code = readFileSync(new URL(f, ENG), 'utf8').split('\n').filter((l) => !/^\s*\/\//.test(l)).join('\n');
    assert.doesNotMatch(code, /#[0-9A-Fa-f]{3}(?:[0-9A-Fa-f]{3})?\b/, f);
    assert.doesNotMatch(code, /'stroke-width': \d/, `${f}: a fixed stroke width`);
  }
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

test('tags take the spec label colors (label_bg, label_fg); without them palette white and the ink; explicit colors win', () => {
  const art = { ink: '#3C3C3C', palette: { white: '#FFFFFF', paper: '#F7F0DE' }, label_bg: '#FF00FF', label_fg: '#00FF00' };
  assert.deepEqual(parts.tagColors(art), { fill: '#FF00FF', color: '#00FF00' });
  assert.deepEqual(parts.tagColors({ ink: '#3C3C3C', palette: { white: '#FFFFFF' } }), { fill: '#FFFFFF', color: '#3C3C3C' });
  assert.deepEqual(parts.tagColors({ ink: '#111111', palette: { paper: '#F7F0DE' } }), { fill: '#F7F0DE', color: '#111111' });
  assert.deepEqual(parts.tagColors(art, { fill: '#123456', color: '#654321' }), { fill: '#123456', color: '#654321' });
});
