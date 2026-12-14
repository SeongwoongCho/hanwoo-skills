// All three standard sample scenes on one timeline (timelines/sample.json): character, captions, motion.
// bench and the sample stills use this file.
import { stage } from '../runtime/stage.js';
import * as character from './character.js';
import * as captions from './captions.js';
import * as motion from './motion.js';

export async function init(THREE, renderer, tl) {
  const st = stage(tl);
  const L = {}, A = {};
  for (const m of [character, captions, motion]) A[m.EV] = m.build(st, L);
  for (const s of tl.scenes) if (!L[s.ev]) st.layer(L, s.ev);
  return st.mount(L, (ev, local) => { if (A[ev]) A[ev](local); });
}
