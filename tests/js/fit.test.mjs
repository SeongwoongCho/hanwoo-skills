import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { makeSpec } from '../../skills/video-forge/engine/shared/spec.js';
import { stageView, unionBox, fitTransform, backgroundCss, FIT_STATES } from '../../skills/video-forge/engine/flat2d/stage.js';

const SPECS = new URL('../../skills/video-forge/engine/samples/specs/', import.meta.url);
const load = (n) => makeSpec(JSON.parse(readFileSync(new URL(n, SPECS), 'utf8')));

// The hand runtime's S (sagungi-short/runtime/stage.js), written out.
const HAND_S = {
  W: 1080, H: 1920,
  chip: { x: 179, y: 197, w: 723, h: 230, r: 38, bg: '#4A4949', fg: '#FFFFFF', hi: '#FFE14D', size: 74 },
  art: { top: 430, h: 830, cx: 540, cy: 415, fitW: 1000, fitH: 820 },
  cap: { size: 88, color: '#1B1B1B', stroke: 11, two: [1369, 1456], one: 1437 },
  bg: ['#F4F5F5', '#F0F1F1', '#DADBDB'],
  ink: '#3C3C3C', line: 9, move: 0.78, beat: { dur: 0.30, amp: 11 }, endBeatLead: 1.05,
};

test('S built from the vertical sample spec equals the hand S (colors in #RRGGBB)', () => {
  assert.deepEqual(stageView(load('flat2d-vertical.json')), HAND_S);
});

test('S has the hand keys on every flat2d canvas', () => {
  for (const c of ['vertical', 'landscape', 'square'])
    assert.deepEqual(Object.keys(stageView(load(`flat2d-${c}.json`))).sort(), Object.keys(HAND_S).sort());
});

test('fit uses the union of the states and the hand numbers', () => {
  assert.deepEqual(FIT_STATES, [0, 0.15, 0.3, 0.5, 0.7, 0.85, 1]);
  const u = unionBox([{ x: 0, y: 0, width: 100, height: 50 }, { x: 0, y: 0, width: 0, height: 0 }, { x: 400, y: -50, width: 100, height: 50 }]);
  assert.deepEqual(u, { x: 0, y: -50, width: 500, height: 100 });
  assert.equal(unionBox([{ x: 1, y: 1, width: 0, height: 0 }]), null);
  // hand formula: k = min(fitH/h, fitW/w), centre on (cx, cy)
  const art = HAND_S.art;
  assert.equal(fitTransform(u, art), 'translate(40.0 415.0) scale(2.0000)');
  const box = { x: 100, y: 100, width: 300, height: 600 };
  const k = Math.min(820 / 600, 1000 / 300);
  assert.equal(fitTransform(box, art), `translate(${(540 - 250 * k).toFixed(1)} ${(415 - 400 * k).toFixed(1)}) scale(${k.toFixed(4)})`);
});

test('background css follows the spec stops', () => {
  assert.equal(backgroundCss({ kind: 'gradient', colors: ['#F4F5F5', '#F0F1F1', '#DADBDB'], stops_share: [0, 0.45, 1] }),
    'linear-gradient(180deg, #F4F5F5 0%, #F0F1F1 45%, #DADBDB 100%)');
  assert.equal(backgroundCss({ kind: 'solid', colors: ['#112233'] }), '#112233');
});
