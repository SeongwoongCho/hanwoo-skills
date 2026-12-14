// Sample: caption cases (one line, two lines with emphasis, a long line) over a 3D view. Camera: truck.
import { sampleInit, anchor } from './common.js';

export async function buildCaptions(st, ev) {
  const L = st.layer(ev);
  const slab = st.part('slab', { w: 6, d: 2.4, t: 0.25, color: 'paper' });
  L.add(slab);
  const xs = [-2, 0, 2];
  const names = ['ring', 'pillar', 'box'];
  const opts = [{ r: 0.6, tube: 0.14, color: 'accent' }, { r: 0.3, h: 1.8, color: 'metal' }, { size: 0.9, color: 'base' }];
  const objs = names.map((n, k) => {
    const o = st.part(n, opts[k]);
    o.position.set(xs[k], 0.25 + (n === 'ring' ? 0.75 : 0), 0);
    L.add(o);
    return o;
  });
  st.label(ev, anchor(st, objs[1], 2.2), '기둥', { bg: '#FFFFFF' });
  st.shot(ev, { rig: 'truck', target: [0, 0.9, 0], fit: 4.0, amount: 0.1, angle_deg: 0 });
  return null;
}

export const init = sampleInit([['captions', buildCaptions]]);
