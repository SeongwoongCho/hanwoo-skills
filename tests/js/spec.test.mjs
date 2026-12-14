import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { makeSpec, currentSpec, hasPageSpec } from '../../skills/video-forge/engine/shared/spec.js';

const SPECS = new URL('../../skills/video-forge/engine/samples/specs/', import.meta.url);
const load = (n) => JSON.parse(readFileSync(new URL(n, SPECS), 'utf8'));

test('get reads values by path, arrays by index', () => {
  const sp = makeSpec(load('flat2d-vertical.json'));
  assert.equal(sp.get('/captions/knobs/size_px'), 88);
  assert.equal(sp.get('/captions/knobs/two_line_y_px/1'), 1456);
  assert.deepEqual(sp.canvas, { w: 1080, h: 1920, fps: 30 });
  assert.equal(sp.family, 'flat2d');
  assert.equal(sp.get('/audio/assets/music'), null);
});

test('missing keys throw and name the path; has() says false', () => {
  const sp = makeSpec(load('flat2d-vertical.json'));
  assert.throws(() => sp.get('/captions/knobs/nope'), /\/captions\/knobs\/nope/);
  assert.throws(() => sp.get('/captions/knobs/two_line_y_px/5'), /two_line_y_px\/5/);
  assert.throws(() => sp.get('captions'), /start with/);
  assert.equal(sp.has('/captions/knobs/nope'), false);
  assert.equal(sp.has('/layout/knobs/title/kind'), true);
});

test('every sample spec opens', () => {
  for (const f of ['flat2d', 'three3d']) for (const c of ['vertical', 'landscape', 'square']) {
    const sp = makeSpec(load(`${f}-${c}.json`));
    assert.equal(sp.family, f);
    assert.ok(sp.canvas.w > 0 && sp.canvas.h > 0);
  }
});

test('currentSpec needs a page spec', () => {
  assert.equal(hasPageSpec(), false);
  assert.throws(() => currentSpec(), /__FORGE__/);
  globalThis.window = { __FORGE__: { spec: load('flat2d-square.json') } };
  try {
    assert.equal(currentSpec().canvas.w, 1080);
    assert.equal(currentSpec(), currentSpec());
  } finally { delete globalThis.window; }
});
