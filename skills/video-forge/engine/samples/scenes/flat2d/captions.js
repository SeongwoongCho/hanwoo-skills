// Standard sample scene "captions": plain art so the captions are what you look at. The timeline
// walks through one line, two lines, emphasis, a short and a too-long line, and the end beat.
import { stage, g_, eo, clamp } from '../runtime/stage.js';
import { doc, tag } from '../runtime/parts.js';

export const EV = 'captions';

export function build(st, L) {
  const p = st.layer(L, EV);
  // sheet and tag side by side: a wide, low picture leaves room above and below on every canvas
  const d = g_(p, { transform: 'translate(-220 0)' });
  doc(d, { w: 320, h: 400, lines: 5 });
  const tg = g_(p);
  tag(tg, { text: '자막 시험', w: 300, h: 76, size: 40 });
  const at = [230, 0];
  return (local) => {
    const k = eo(clamp(local / (0.25 * st.MOVE)));
    tg.setAttribute('transform', `translate(${at[0]} ${at[1] + 40 * (1 - k)})`);
    tg.setAttribute('opacity', k.toFixed(3));
  };
}

export async function init(THREE, renderer, tl) {
  const st = stage(tl);
  const L = {}, A = {};
  A[EV] = build(st, L);
  for (const s of tl.scenes) if (!L[s.ev]) st.layer(L, s.ev);
  return st.mount(L, (ev, local) => { if (A[ev]) A[ev](local); });
}
