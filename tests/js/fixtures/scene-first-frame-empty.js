// flat2d engine scene whose second scene enters from nothing (every part at opacity 0 at local 0):
// the hard cut would show an empty stage, so mount must refuse it. Scene "one" stands from the start.
import { stage, g_, rect, circ, clamp } from '../runtime/stage.js';

export async function init(THREE, renderer, tl) {
  const st = stage(tl, { chip: ['first', 'frame'] });
  const L = {}, A = {};
  { const p = st.layer(L, 'one'); rect(p, 0, 0, 300, 200); A.one = circ(p, 150, 100, 60); }
  { const p = st.layer(L, 'two'); A.two = g_(p); rect(A.two, 0, 0, 300, 200); circ(A.two, 150, 100, 60); }
  return st.mount(L, (ev, local) => {
    if (ev === 'one') A.one.setAttribute('opacity', (0.5 + 0.5 * local).toFixed(3));
    else A.two.setAttribute('opacity', clamp(local / 0.4).toFixed(3));
  });
}
