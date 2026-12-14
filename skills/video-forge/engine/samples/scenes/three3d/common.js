// Shared set-up for the three3d sample scenes: one stage, then each sample adds its own scene (ev).
//   export const init = sampleInit([build1, build2]);
// A build is async (st, ev) => anim(local, t) | null; it adds layers, shots, labels and characters for `ev`.
import { stage3d } from '../runtime/stage.js';
import { allowBodyFallback } from '../shared/character.js';

// Runs with any format's spec: a body only that format's scene code adds is drawn as the engine default.
allowBodyFallback();

export function sampleInit(builds) {
  return async function init(THREE, renderer, tl) {
    const st = stage3d(THREE, renderer, tl, { chip: tl.chipLines });
    const anims = {};
    for (const [ev, build] of builds) anims[ev] = await build(st, ev);
    return st.mount(null, (ev, local, t) => { if (anims[ev]) anims[ev](local, t); });
  };
}

// An invisible point above a part, so a label follows the part (and its idle motion).
export function anchor(st, obj, y) {
  const a = new st.THREE.Object3D();
  a.position.y = y;
  (obj.userData.inner || obj).add(a);
  return a;
}

// Flat character size and place from the 3D view: left part of the view, scaled to its short side.
export function charPlace(st, fx = 0.22, fy = 0.6) {
  const v = st.view;
  return { x: Math.round(v.x_px + v.w_px * fx), y: Math.round(v.y_px + v.h_px * fy), s: 0.85 * Math.min(v.w_px, v.h_px) / 1080 };
}
