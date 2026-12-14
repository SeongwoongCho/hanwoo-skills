// Standard sample scene "character": the rig at the spec's level (character.knobs.level) walks
// through the five poses, their faces and the three actions (enter, nod, bounce), holding a small
// prop. Steps the level cannot do (levelCan) are skipped. No topic.
import { stage, g_, clamp, pr } from '../runtime/stage.js';
import { rig, POSES, levelCan, allowBodyFallback } from '../runtime/character.js';
import { tag } from '../runtime/parts.js';

// Runs with any format's spec: a body only that format's scene code adds is drawn as the engine default.
allowBodyFallback();

export const EV = 'character';

// Draw into a new layer of st; returns anim(local) for this scene.
export function build(st, L) {
  const p = st.layer(L, EV);
  const r = rig(p, { x: 0, y: 0, s: 1 });
  const can = (what) => levelCan(r.level, what);
  if (can('hold')) {
    const prop = g_(null);
    tag(g_(prop, { transform: 'translate(0 70)' }), { text: r.level, w: 120, h: 60, size: 34, idle: false });
    r.hold(prop, 'L');
  }
  // pose windows inside the moving share
  const M = st.MOVE;
  const steps = POSES.map((name, k) => ({ name, at: (0.1 + k * 0.17) * M }));
  return (local) => {
    let cur = 'base';
    for (const s of steps) if (local >= s.at) cur = s.name;
    if (can('pose')) r.pose(cur);
    if (local < 0.12 * M) r.act('enter', pr(local, 0, 0.12 * M));
    else if (local >= 0.3 * M && local < 0.42 * M) r.act('nod', pr(local, 0.3 * M, 0.42 * M));
    else if (local >= 0.66 * M && local < M) r.act('bounce', pr(local, 0.66 * M, M));
    else r.act('nod', 1);
    if (cur === 'think' && can('arm')) r.arm('R', [70 + 10 * Math.sin(clamp(local) * 20), 40]);
  };
}

export async function init(THREE, renderer, tl) {
  const st = stage(tl);
  const L = {}, A = {};
  A[EV] = build(st, L);
  for (const s of tl.scenes) if (!L[s.ev]) st.layer(L, s.ev);   // other scenes stay empty
  return st.mount(L, (ev, local) => { if (A[ev]) A[ev](local); });
}
