// three3d engine scene whose second scene grows from nothing (scale 0.001 at local 0): the hard cut
// would show an empty view, so mount must refuse it. Scene "one" stands from the start.
import { stage3d } from '../runtime/stage.js';

export async function init(THREE, renderer, tl) {
  const st = stage3d(THREE, renderer, tl, { chip: ['first', 'frame'] });
  const A = {};
  for (const ev of ['one', 'two']) {
    const L = st.layer(ev);
    A[ev] = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 2), new THREE.MeshStandardMaterial({ color: 0xe0a030 }));
    L.add(A[ev]);
  }
  return st.mount(null, (ev, local) => {
    if (ev === 'one') A.one.rotation.y = local;
    else A.two.scale.setScalar(Math.max(0.001, Math.min(1, local / 0.4)));
  });
}
