// Pure caption logic shared by both families. Captions follow word times (tl.caps), never scenes.
// Same results as the hand runtime's capAt / beatDy for the same input.

// Sorted caption list with the end beat added: when the last caption starts more than `lead`
// seconds before the end, the last text is repeated at duration - lead so the art bumps once more
// and the still tail does not grow too long.
export function buildCaps(caps, duration, lead) {
  const out = (caps || []).slice().sort((a, b) => a.t - b.t);
  if (duration && out.length && duration - lead > out[out.length - 1].t)
    out.push({ t: duration - lead, text: out[out.length - 1].text });
  return out;
}

// Index of the caption that shows at t (last one with c.t <= t), or -1 before the first.
export function capIndex(CAPS, t) {
  let lo = 0, hi = CAPS.length - 1, ans = -1;
  while (lo <= hi) {
    const m = (lo + hi) >> 1;
    if (CAPS[m].t <= t) { ans = m; lo = m + 1; } else hi = m - 1;
  }
  return ans;
}

// Caption text at t ('' before the first one).
export function capText(CAPS, t) {
  const i = capIndex(CAPS, t);
  return i < 0 ? '' : CAPS[i].text;
}

// Start time of the run of identical text that contains caption i (the end beat repeats the
// last text, which must not count as a new caption for entrance effects).
export function capRunStart(CAPS, i) {
  if (i < 0) return 0;
  let j = i;
  while (j > 0 && CAPS[j - 1].text === CAPS[i].text) j--;
  return CAPS[j].t;
}

// Beat offset in px at t: one sine bump of height amp over dur seconds after every caption change
// (negative = up).
export function beatDy(CAPS, t, { dur, amp }) {
  const i = capIndex(CAPS, t);
  if (i < 0) return 0;
  const u = (t - CAPS[i].t) / dur;
  return u >= 0 && u <= 1 ? -amp * Math.sin(Math.PI * u) : 0;
}

// "{강조}" marks emphasis: 'a {b} c' -> [{text:'a ', hi:false}, {text:'b', hi:true}, {text:' c', hi:false}].
export function splitEmphasis(line) {
  const out = [];
  const re = /\{([^{}]*)\}/g;
  let last = 0, m;
  while ((m = re.exec(line))) {
    if (m.index > last) out.push({ text: line.slice(last, m.index), hi: false });
    out.push({ text: m[1], hi: true });
    last = m.index + m[0].length;
  }
  if (last < line.length) out.push({ text: line.slice(last), hi: false });
  return out;
}

// Text without the emphasis braces.
export const plainText = (text) => String(text || '').replace(/[{}]/g, '');

// Lines of a caption ("<br>" breaks a line).
export function splitLines(text) {
  return text ? String(text).split('<br>') : [];
}

// Top y (px) of each line: one line at one_line_y_px, two lines at two_line_y_px.
export function lineTops(n, { one, two, max = 2 }) {
  if (n > max) throw new Error(`caption has ${n} lines but captions.knobs.lines_max is ${max}`);
  if (n <= 0) return [];
  if (n === 1) return [one];
  if (n === 2) return [two[0], two[1]];
  // more than two lines: keep the two-line spacing going down
  const step = two[1] - two[0];
  return Array.from({ length: n }, (_, k) => two[0] + k * step);
}

// Entrance state of a caption shown for `since` seconds: { opacity, scale }. Only a function of time.
export function captionEnter(kind, since, dur) {
  if (kind === 'cut' || !(dur > 0)) return { opacity: 1, scale: 1 };
  const u = Math.min(1, Math.max(0, since / dur));
  if (kind === 'fade') return { opacity: u, scale: 1 };
  if (kind === 'pop') {
    // back-out from 0.6 to 1 with a small overshoot; fully opaque after the first third
    const x = u - 1, s = 1.70158;
    const k = 1 + (s + 1) * x * x * x + s * x * x;
    return { opacity: Math.min(1, u * 3), scale: 0.6 + 0.4 * k };
  }
  throw new Error(`unknown caption enter kind: ${kind}`);
}
