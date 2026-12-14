// Label colors come from the spec: scene code names a palette color (or a 3D material color),
// and the box / text defaults are art.knobs.label_bg / label_fg.
import test from 'node:test';
import assert from 'node:assert/strict';
import { labelColors } from '../../skills/video-forge/engine/shared/overlay.js';

const ART = {
  ink: '#3C3C3C', label_bg: '#FFFFFF', label_fg: '#3C3C3C',
  palette: { white: '#FFFFFF', navy: '#2F4A63', hi: '#FFE14D' },
  materials: { colors: { ok: '#4FAF6E', bad: '#E0574F', navy: '#000001' } },
};

test('no names: the spec defaults', () => {
  assert.deepEqual(labelColors({}, ART), { bg: '#FFFFFF', fg: '#3C3C3C' });
});

test('a null label_bg means no box', () => {
  assert.deepEqual(labelColors({}, { ...ART, label_bg: null }), { bg: null, fg: '#3C3C3C' });
  assert.deepEqual(labelColors({ bg: 'none' }, ART), { bg: null, fg: '#3C3C3C' });
});

test('palette names, then material color names; the palette wins a shared name', () => {
  assert.deepEqual(labelColors({ bg: 'navy', color: 'hi' }, ART), { bg: '#2F4A63', fg: '#FFE14D' });
  assert.deepEqual(labelColors({ bg: 'ok', color: 'white' }, ART), { bg: '#4FAF6E', fg: '#FFFFFF' });
});

test('raw color values and unknown names are refused', () => {
  assert.throws(() => labelColors({ bg: '#FFFFFF' }, ART), /palette/);
  assert.throws(() => labelColors({ color: 'nope' }, ART), /nope/);
  assert.throws(() => labelColors({ bg: 'ok' }, { ...ART, materials: undefined }), /ok/);
});
