import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from '../../skills/video-forge/engine/vendor/three/three.module.min.js';
import { project } from '../../skills/video-forge/engine/three3d/labels.js';

const view = { x: 0, y: 0, w: 1080, h: 1920 };
const cam = { pos: [0, 4, 10], look: [0, 1, 0], fov: 35, aspect: 1080 / 1920 };

test('the look point lands in the middle of the view', () => {
  const p = project([0, 1, 0], cam, view);
  assert.ok(p.visible);
  assert.ok(Math.abs(p.x - 540) < 1e-6 && Math.abs(p.y - 960) < 1e-6);
});

test('the view offset moves the label with the view', () => {
  const p = project([0, 1, 0], cam, { x: 100, y: 200, w: 1080, h: 1920 });
  assert.ok(Math.abs(p.x - 640) < 1e-6 && Math.abs(p.y - 1160) < 1e-6);
});

test('points behind the camera or off screen are not visible', () => {
  assert.equal(project([0, 4, 20], cam, view).visible, false);
  assert.equal(project([0, 4, 10], cam, view).visible, false);
  const side = project([30, 1, 0], cam, view);
  assert.equal(side.visible, false);
  assert.ok(side.x > 1080);
  assert.equal(project([30, 1, 0], cam, view, 1e6).visible, true);
});

test('matches THREE.PerspectiveCamera projection for many points and poses', () => {
  const poses = [cam, { pos: [7, 3, -2], look: [0, 1, 1], fov: 50, aspect: 16 / 9 }, { pos: [-3, 9, 4], look: [1, 0, 0], fov: 28, aspect: 1 }];
  for (const c of poses) {
    const v = { x: 0, y: 0, w: 1000, h: Math.round(1000 / c.aspect) };
    const pc = new THREE.PerspectiveCamera(c.fov, c.aspect, 0.1, 1000);
    pc.position.set(...c.pos);
    pc.lookAt(...c.look);
    pc.updateMatrixWorld(true);
    for (const pt of [[0, 0, 0], [1, 2, -1], [-2, 0.5, 1.5], [0.3, 1.2, 0.7]]) {
      const ours = project(pt, c, v);
      const n = new THREE.Vector3(...pt).project(pc);
      const tx = (n.x + 1) / 2 * v.w, ty = (1 - n.y) / 2 * v.h;
      assert.ok(Math.abs(ours.x - tx) < 1e-6 * v.w && Math.abs(ours.y - ty) < 1e-6 * v.h, `${pt} -> ${ours.x},${ours.y} vs ${tx},${ty}`);
    }
  }
});
