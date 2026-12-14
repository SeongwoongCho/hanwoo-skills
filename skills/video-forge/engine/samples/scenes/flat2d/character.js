// Standard sample scene "character": the L2 rig walks through the five poses, their faces and the
// three actions (enter, nod, bounce), holding a small prop. No topic.
import { stage, g_, clamp, pr } from '../runtime/stage.js';
import { rig, POSES } from '../runtime/character.js';
import { tag } from '../runtime/parts.js';

export const EV = 'character';

// Draw into a new layer of st; returns anim(local) for this scene.
export function build(st, L) {
  const p = st.layer(L, EV);
  const r = rig(p, { level: 'L2', x: 0, y: 0, s: 1 });
  const prop = g_(null);
  tag(g_(prop, { transform: 'translate(0 70)' }), { text: 'L2', w: 120, h: 60, size: 34, idle: false });
  r.hold(prop, 'L');
  // pose windows inside the moving share
  const M = st.MOVE;
  const steps = POSES.map((name, k) => ({ name, at: (0.1 + k * 0.17) * M }));
  return (local) => {
    let cur = 'base';
    for (const s of steps) if (local >= s.at) cur = s.name;
    r.pose(cur);
    if (local < 0.12 * M) r.act('enter', pr(local, 0, 0.12 * M));
    else if (local >= 0.3 * M && local < 0.42 * M) r.act('nod', pr(local, 0.3 * M, 0.42 * M));
    else if (local >= 0.66 * M && local < M) r.act('bounce', pr(local, 0.66 * M, M));
    else r.act('nod', 1);
    if (cur === 'think') r.arm('R', [70 + 10 * Math.sin(clamp(local) * 20), 40]);
  };
}

export async function init(THREE, renderer, tl) {
  const st = stage(tl);
  const L = {}, A = {};
  A[EV] = build(st, L);
  for (const s of tl.scenes) if (!L[s.ev]) st.layer(L, s.ev);   // other scenes stay empty
  return st.mount(L, (ev, local) => { if (A[ev]) A[ev](local); });
}
