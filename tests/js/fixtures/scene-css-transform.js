// flat2d engine scene that moves an SVG group with a CSS rule (trap 3): mount must refuse it.
import { stage, g_, rect } from '../runtime/stage.js';

export async function init(THREE, renderer, tl) {
  const css = document.createElement('style');
  css.textContent = '.slid { transform: translate(30px, 0); }';
  document.head.appendChild(css);
  const st = stage(tl, { chip: ['css', 'transform'] });
  const L = {};
  for (const ev of ['one', 'two']) {
    const g = g_(st.layer(L, ev), ev === 'two' ? { class: 'slid' } : {});
    rect(g, 0, 0, 200, 200);
  }
  return st.mount(L, () => {});
}
