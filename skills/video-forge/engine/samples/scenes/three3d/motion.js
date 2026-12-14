// Sample: camera orbit (moves in the first camera_move_share, then holds), every part with its
// paired idle motion, a dashed path and an arrow.
import { sampleInit, anchor } from './common.js';

export async function buildMotion(st, ev) {
  const L = st.layer(ev);
  const at = (o, x, y, z) => { o.position.set(x, y, z); L.add(o); return o; };
  const ring = at(st.part('ring', { r: 0.55, tube: 0.13, color: 'accent' }), -1.6, 1.4, -0.6);
  at(st.part('slab', { w: 1.6, d: 1.2, t: 0.2, color: 'paper' }), 1.5, 0.2, -0.8);
  const disc = at(st.part('disc', { r: 0.7, t: 0.16, color: 'base' }), 0, 0.2, 0.9);
  at(st.part('box', { size: 0.8, color: 'base' }), 1.6, 0.4, 1.0);
  at(st.part('pillar', { r: 0.25, h: 1.6, color: 'metal' }), -0.2, 0, -1.4);
  at(st.part('dashed', { from: [-2.2, 0.04, 1.6], to: [2.2, 0.04, 1.6], color: 'accent' }), 0, 0, 0);
  const arrow = at(st.part('arrow', { len: 1.4, color: 'accent' }), -2.2, 0.5, 0.6);
  arrow.rotation.y = -0.3;
  st.label(ev, anchor(st, ring, 0.9), '고리', { bg: '#FFFFFF' });
  st.label(ev, anchor(st, disc, 0.6), '원판', { bg: '#FFFFFF' });
  st.shot(ev, { rig: 'orbit', target: [0, 0.6, 0], fit: 3.0, sweep_deg: 70, angle_deg: -35 });
  return null;
}

export const init = sampleInit([['motion', buildMotion]]);
