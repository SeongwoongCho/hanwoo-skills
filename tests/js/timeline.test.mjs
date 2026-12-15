import test from 'node:test';
import assert from 'node:assert/strict';
import {
  sceneIndex, localProgress, timelineDuration, frameRange, parseCanvas, parseTimes, seededRandom, chipLines,
} from '../../skills/video-forge/engine/shared/timeline.js';

const scenes = [{ ev: 'a', start: 0, end: 2 }, { ev: 'b', start: 2, end: 5 }, { ev: 'c', start: 5, end: 6 }];

test('sceneIndex picks the first scene with t < end, the last one past the end', () => {
  assert.equal(sceneIndex(scenes, 0), 0);
  assert.equal(sceneIndex(scenes, 1.999), 0);
  assert.equal(sceneIndex(scenes, 2), 1);
  assert.equal(sceneIndex(scenes, 5.5), 2);
  assert.equal(sceneIndex(scenes, 99), 2);
  assert.equal(sceneIndex([], 1), -1);
  assert.equal(sceneIndex(undefined, 1), -1);
});

test('with fps, sceneIndex cuts on the frame nearest a scene end rounded to 4 decimals', () => {
  const sc = [{ ev: 'a', start: 0, end: 24.6667 }, { ev: 'b', start: 24.6667, end: 32.3333 }, { ev: 'c', start: 32.3333, end: 40 }];
  assert.equal(sceneIndex(sc, 740 / 30), 0);            // without fps: 24.66666.. < 24.6667, the old scene
  assert.equal(sceneIndex(sc, 740 / 30, 30), 1);        // frame 740 is the cut frame
  assert.equal(sceneIndex(sc, 739 / 30, 30), 0);        // a whole frame before: unchanged
  assert.equal(sceneIndex(sc, 970 / 30, 30), 2);        // end rounded down (32.3333 < 32.33333..): unchanged
  assert.equal(sceneIndex(sc, 969 / 30, 30), 1);
  assert.equal(sceneIndex(sc, 39.99, 30), 2);           // the last scene stays
  assert.equal(sceneIndex(sc, 99, 30), 2);
  const f = 1479;                                       // 59.94 fps: frame 1479 = 24.67467.., end rounded up to 4 decimals
  assert.equal(sceneIndex([{ start: 0, end: 24.6747 }, { start: 24.6747, end: 30 }], f / 59.94, 59.94), 1);
});

test('localProgress is clamped 0..1 and safe on zero-length scenes', () => {
  assert.equal(localProgress(scenes[1], 2), 0);
  assert.equal(localProgress(scenes[1], 3.5), 0.5);
  assert.equal(localProgress(scenes[1], 9), 1);
  assert.equal(localProgress(scenes[0], -1), 0);
  assert.equal(localProgress({ start: 1, end: 1 }, 1), 0);
  assert.equal(localProgress(undefined, 1), 0);
});

test('timelineDuration falls back to the last scene end', () => {
  assert.equal(timelineDuration({ duration: 7.5, scenes }), 7.5);
  assert.equal(timelineDuration({ scenes }), 6);
  assert.equal(timelineDuration({}), 0);
});

test('frameRange honours --from/--to and clamps to the timeline', () => {
  assert.deepEqual(frameRange(6, 30), [0, 180]);
  assert.deepEqual(frameRange(6, 30, 1, 2), [30, 60]);
  assert.deepEqual(frameRange(6, 30, 5, 99), [150, 180]);
  assert.deepEqual(frameRange(6, 30, 3, 1), [90, 90]);
  assert.deepEqual(frameRange(1, 30), [0, 30]);
});

test('parseCanvas reads WxH@fps', () => {
  assert.deepEqual(parseCanvas('1080x1920@30'), { w: 1080, h: 1920, fps: 30 });
  assert.deepEqual(parseCanvas('270x480@29.97'), { w: 270, h: 480, fps: 29.97 });
  assert.equal(parseCanvas('1080x1920'), null);
  assert.equal(parseCanvas('0x10@30'), null);
  assert.equal(parseCanvas(undefined), null);
});

test('parseTimes reads a comma list of seconds', () => {
  assert.deepEqual(parseTimes('1, 3.5,5'), [1, 3.5, 5]);
  assert.equal(parseTimes('1,x'), null);
  assert.equal(parseTimes('-1'), null);
  assert.equal(parseTimes(''), null);
});

test('seededRandom is repeatable and in [0, 1)', () => {
  const a = seededRandom(42), b = seededRandom(42), c = seededRandom(43);
  const xs = Array.from({ length: 100 }, () => a());
  assert.deepEqual(xs, Array.from({ length: 100 }, () => b()));
  assert.notDeepEqual(xs.slice(0, 5), Array.from({ length: 5 }, () => c()));
  assert.ok(xs.every((x) => x >= 0 && x < 1));
});

test('chipLines: opts.chip wins, then tl.chipLines, then tl.title, else blank', () => {
  assert.deepEqual(chipLines({ title: ['a', 'b'], chipLines: ['c', 'd'] }, { chip: ['e', 'f'] }), ['e', 'f']);
  assert.deepEqual(chipLines({ title: ['a', 'b'], chipLines: ['c', 'd'] }), ['c', 'd']);
  assert.deepEqual(chipLines({ title: ['맨홀 뚜껑은', '왜 둥글까?'] }), ['맨홀 뚜껑은', '왜 둥글까?']);
  assert.deepEqual(chipLines({ title: '맨홀 뚜껑은|왜 둥글까?' }), ['맨홀 뚜껑은', '왜 둥글까?']);
  assert.deepEqual(chipLines({ title: '한 줄' }), ['한 줄', '']);
  assert.deepEqual(chipLines({ title: ['한 줄'] }), ['한 줄', '']);
  assert.deepEqual(chipLines({}), ['', '']);
});
