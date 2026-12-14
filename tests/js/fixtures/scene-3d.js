// 3D test scene: a lit spinning box; the clear colour encodes the frame number (checked in a corner).
import * as T from 'three';
import { frameColor } from './frame-color.js';

export async function init(THREE, renderer, tl) {
  if (!THREE || !renderer) throw new Error('three3d scenes get THREE and a renderer');
  if (T.REVISION !== THREE.REVISION || T.Mesh !== THREE.Mesh) throw new Error('import map and host give different three modules');
  const { canvas } = window.__FORGE__;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(35, canvas.w / canvas.h, 0.1, 100);
  camera.position.set(0, 1.2, 6);
  camera.lookAt(0, 0, 0);
  scene.add(new THREE.AmbientLight(0xffffff, 0.5));
  const sun = new THREE.DirectionalLight(0xffffff, 2.2);
  sun.position.set(3, 5, 4);
  scene.add(sun);
  const box = new THREE.Mesh(new THREE.BoxGeometry(1.4, 1.4, 1.4), new THREE.MeshStandardMaterial({ color: 0xe0a030, roughness: 0.5 }));
  scene.add(box);
  const ball = new THREE.Mesh(new THREE.SphereGeometry(0.4, 32, 16), new THREE.MeshStandardMaterial({ color: 0x3070e0 }));
  scene.add(ball);
  const label = document.createElement('div');
  label.style.cssText = `position:absolute;left:0;bottom:40px;width:${canvas.w}px;text-align:center;font-size:30px;color:#fff;`;
  document.getElementById('stage').appendChild(label);
  const clear = new THREE.Color();
  return {
    update(t, i, local) {
      const [r, g, b] = frameColor(Math.round(t * canvas.fps));
      renderer.setClearColor(clear.setRGB(r / 255, g / 255, b / 255, THREE.SRGBColorSpace), 1);
      box.rotation.set(0.4 + t * 0.9, t * 1.7, 0);
      ball.position.set(Math.cos(t * 3) * 1.8, -0.2, Math.sin(t * 3) * 1.8);
      label.textContent = tl.scenes[i].caption;
      renderer.render(scene, camera);
    },
  };
}
