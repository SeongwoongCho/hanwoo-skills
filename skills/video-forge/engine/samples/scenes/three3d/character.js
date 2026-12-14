// Sample: flat character on the overlay + 3D parts + screen-space labels. Camera: push_in.
import { sampleInit, anchor, charPlace } from './common.js';
import { levelCan } from '../shared/character.js';

const POSES = ['base', 'point', 'surprise', 'think', 'joy'];

export async function buildCharacter(st, ev) {
  const L = st.layer(ev);
  const ground = st.part('holeGround', { w: 5, d: 4, hole: 'round', r: 0.9, color: 'metal' });
  ground.position.set(0.6, 0, 0);
  const disc = st.part('disc', { r: 1.0, t: 0.18, color: 'base' });
  disc.position.set(0.6, 0.3, 0);
  const box = st.part('box', { size: 0.9, color: 'accent' });
  box.position.set(2.3, 0.3, -1.0);
  L.add(ground, disc, box);
  st.label(ev, anchor(st, disc, 0.9), '원판', { bg: '#FFFFFF' });
  st.label(ev, anchor(st, box, 1.4), '상자', { bg: '#FFFFFF' });
  st.shot(ev, { rig: 'push_in', target: [1.0, 0.6, 0], fit: 3.2, amount: 0.2, angle_deg: -12 });

  const p = charPlace(st, 0.24, 0.6);
  const who = await st.character({ ev, ...p });
  return (local) => {
    who.act('enter', Math.min(1, local / 0.25));
    // the level comes from character.knobs.level; steps the level cannot do are skipped
    if (levelCan(who.level, 'pose')) who.pose(POSES[Math.min(POSES.length - 1, Math.floor(local * POSES.length))]);
    disc.rotation.y = 0.4 * local;
  };
}

export const init = sampleInit([['character', buildCharacter]]);
