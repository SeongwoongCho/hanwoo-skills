// three3d engine scene that asks for the spec's character body; the test's spec names a body the engine
// does not have and this scene does not register (BODY.x = ...), so init fails and the render must exit 1.
import { stage3d } from '../runtime/stage.js';

export async function init(THREE, renderer, tl) {
  const st = stage3d(THREE, renderer, tl, { chip: ['unknown', 'body'] });
  for (const ev of ['one', 'two']) {
    st.layer(ev).add(new THREE.Mesh(new THREE.BoxGeometry(2, 2, 2), new THREE.MeshStandardMaterial({ color: 0xe0a030 })));
    await st.character({ ev });
  }
  return st.mount(null, () => {});
}
