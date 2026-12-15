import test from 'node:test';
import assert from 'node:assert/strict';
import {
  buildCaps, capIndex, capText, capRunStart, beatDy, splitEmphasis, plainText, splitLines, lineTops, captionEnter,
} from '../../skills/video-forge/engine/shared/captions.js';
import { shrunkSize, titleMaxWidth, chipHeight, safeRect } from '../../skills/video-forge/engine/shared/overlay.js';

test('a caption or title line wider than its room is set smaller; one that fits is left alone', () => {
  assert.equal(shrunkSize(88, 900, 980), null);
  assert.equal(shrunkSize(88, 980, 980), null);
  assert.equal(shrunkSize(80, 1000, 500), '40.00px');
  // title room: chip width (or canvas width for a band) less a margin each side (the larger of r_px and half the size)
  assert.equal(titleMaxWidth({ kind: 'chip', w_px: 723, r_px: 38, size_px: 74 }, 1080), 647);
  assert.equal(titleMaxWidth({ kind: 'band', w_px: 723, r_px: 0, size_px: 60 }, 1920), 1860);
});

// Reference: the hand runtime's capAt / beatDy, copied as they are (stateful index).
function handCaptions(tl, S) {
  const CAPS = (tl.caps || []).slice().sort((a, b) => a.t - b.t);
  if (tl.duration && CAPS.length && tl.duration - S.endBeatLead > CAPS[CAPS.length - 1].t)
    CAPS.push({ t: tl.duration - S.endBeatLead, text: CAPS[CAPS.length - 1].text });
  let capIdx = -1;
  function capAt(t) {
    let i = capIdx >= 0 && CAPS[capIdx] && CAPS[capIdx].t <= t ? capIdx : 0;
    while (i + 1 < CAPS.length && CAPS[i + 1].t <= t) i++;
    while (i > 0 && CAPS[i].t > t) i--;
    capIdx = i;
    return CAPS.length && CAPS[i].t <= t ? CAPS[i].text : '';
  }
  function beat(t) {
    const c = CAPS[capIdx];
    if (!c) return 0;
    const u = (t - c.t) / S.beat.dur;
    return u >= 0 && u <= 1 ? -S.beat.amp * Math.sin(Math.PI * u) : 0;
  }
  return { capAt, beat };
}

const S = { endBeatLead: 1.05, beat: { dur: 0.3, amp: 11 } };
const tl = {
  duration: 9,
  caps: [
    { t: 3.2, text: '셋째' }, { t: 0.4, text: '첫째' }, { t: 1.6, text: '둘째<br>두 줄' },
    { t: 5.0, text: '{강조} 넷째' }, { t: 6.4, text: '마지막' },
  ],
};

test('captions match the hand runtime frame by frame (text and beat), forwards and backwards', () => {
  const CAPS = buildCaps(tl.caps, tl.duration, S.endBeatLead);
  const hand = handCaptions(tl, S);
  const times = [];
  for (let f = 0; f <= 9 * 30; f++) times.push(f / 30);
  for (const t of [...times, ...times.slice().reverse()]) {
    assert.equal(capText(CAPS, t), hand.capAt(t), `text at ${t}`);
    assert.ok(Math.abs(beatDy(CAPS, t, S.beat) - hand.beat(t)) < 1e-12, `beat at ${t}`);
  }
});

test('end beat repeats the last text at duration - lead, only when there is room', () => {
  const CAPS = buildCaps(tl.caps, 9, 1.05);
  assert.equal(CAPS.length, 6);
  assert.deepEqual(CAPS[5], { t: 9 - 1.05, text: '마지막' });
  assert.equal(buildCaps([{ t: 8.5, text: 'x' }], 9, 1.05).length, 1);
  assert.equal(buildCaps([{ t: 1, text: 'x' }], undefined, 1.05).length, 1);
  assert.equal(buildCaps([], 9, 1.05).length, 0);
});

test('capIndex, capRunStart and the beat shape', () => {
  const CAPS = buildCaps(tl.caps, 9, 1.05);
  assert.equal(capIndex(CAPS, 0), -1);
  assert.equal(capIndex(CAPS, 0.4), 0);
  assert.equal(capIndex(CAPS, 8.99), 5);
  assert.equal(capRunStart(CAPS, 5), 6.4);   // the end beat is not a new caption
  assert.equal(capRunStart(CAPS, 2), 3.2);
  assert.equal(beatDy(CAPS, 0.4 + 0.15, { dur: 0.3, amp: 11 }), -11);
  assert.equal(beatDy(CAPS, 0.4 + 0.31, { dur: 0.3, amp: 11 }), 0);
  assert.equal(beatDy(CAPS, 0.1, { dur: 0.3, amp: 11 }), 0);
});

test('emphasis, lines and line tops', () => {
  assert.deepEqual(splitEmphasis('왼쪽 {강조} 오른쪽'), [
    { text: '왼쪽 ', hi: false }, { text: '강조', hi: true }, { text: ' 오른쪽', hi: false }]);
  assert.deepEqual(splitEmphasis('{a}{b}'), [{ text: 'a', hi: true }, { text: 'b', hi: true }]);
  assert.deepEqual(splitEmphasis('plain'), [{ text: 'plain', hi: false }]);
  assert.equal(plainText('a {b} c'), 'a b c');
  assert.deepEqual(splitLines('a<br>b'), ['a', 'b']);
  assert.deepEqual(splitLines(''), []);
  const pos = { one: 1437, two: [1369, 1456], max: 2 };
  assert.deepEqual(lineTops(1, pos), [1437]);
  assert.deepEqual(lineTops(2, pos), [1369, 1456]);
  assert.deepEqual(lineTops(0, pos), []);
  assert.throws(() => lineTops(3, pos), /lines_max/);
});

test('caption entrance is a function of time only', () => {
  assert.deepEqual(captionEnter('cut', 0, 0.2), { opacity: 1, scale: 1 });
  assert.deepEqual(captionEnter('fade', 0.1, 0.2), { opacity: 0.5, scale: 1 });
  assert.deepEqual(captionEnter('fade', 1, 0.2), { opacity: 1, scale: 1 });
  const p0 = captionEnter('pop', 0, 0.2), p1 = captionEnter('pop', 0.2, 0.2), pm = captionEnter('pop', 0.14, 0.2);
  assert.ok(Math.abs(p0.scale - 0.6) < 1e-9 && p0.opacity === 0);
  assert.ok(Math.abs(p1.scale - 1) < 1e-9 && p1.opacity === 1);
  assert.ok(pm.scale > 1, 'pop overshoots a little');
  assert.throws(() => captionEnter('spin', 0, 1), /unknown/);
});

test('the title chip grows to hold its lines; chips that already hold them keep h_px', () => {
  const v = { kind: 'chip', h_px: 230, size_px: 74, gap_px: 6 };
  assert.equal(chipHeight(v, [74, 74]), 230);            // vertical two lines: unchanged
  assert.equal(chipHeight(v, [74]), 230);                // vertical one line: unchanged
  const l = { kind: 'chip', h_px: 118, size_px: 70, gap_px: 0 };
  assert.equal(chipHeight(l, [70]), 118);                // landscape one line: unchanged
  assert.equal(chipHeight(l, [70, 70]), 176);            // landscape two lines: 140 + 2 x 18
  assert.equal(chipHeight(l, []), 118);
});

test('the safe band lies between the title bottom and the top caption line', () => {
  const cap = { one_line_y_px: 1437, two_line_y_px: [1369, 1456], lines_max: 2 };
  assert.deepEqual(safeRect(1080, 1920, { y: 197, h: 230 }, cap, 24), { x: 0, y: 451, w: 1080, h: 894 });
  assert.deepEqual(safeRect(1080, 1920, null, { ...cap, lines_max: 1 }, 0), { x: 0, y: 0, w: 1080, h: 1437 });
});
