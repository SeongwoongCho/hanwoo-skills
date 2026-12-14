// three3d stage: a three.js view under the shared DOM overlay. Every look value comes from the spec.
//
//   const st = stage3d(THREE, renderer, tl, { chip: [...] });
//   const A = st.layer('scene_ev');               // THREE.Group shown only in that scene
//   A.add(st.part('disc', { color: 'base' }));    // part with its paired idle motion
//   st.shot('scene_ev', { rig: 'orbit', fit: 2 }); // named camera rig for the scene
//   st.label('scene_ev', mesh, 'text');           // screen-space label that follows a 3D point
//   return st.mount(null, (ev, local, t) => { ... });
//
// Determinism (see the G3 WebGL report): antialias on, PCFSoft shadows, transparency allowed.
import { currentSpec } from '../shared/spec.js';
import { createOverlay } from '../shared/overlay.js';
import { RIGS, rigPose, moveProgress, fitDistance, cameraAt } from './rigs.js';
import { project } from './labels.js';
import { PARTS3D, idle3d, idleEnvelope, idleTime } from './parts.js';
import { firstFrameIssue, cutTo, ndcArea, INK_STATES } from '../shared/firstframe.js';

export { RIGS, rigPose, moveProgress, fitDistance, project, PARTS3D };

export const SHADOW_TYPE = 'PCFSoftShadowMap';
// Engine defaults that are not spec knobs (listed in engine/README.md).
const SHADOW_MAP_PX = 2048;
const SHADOW_BIAS = -0.0005;
const SHADOW_NORMAL_BIAS = 0.02;
const SHADOW_REACH = 1.6;          // shadow box half size = this x the shot's half view height at its centre
const GRID_SHADE = 0.8;            // grid lines: the floor color times this
const FIT_MARGIN = 1.1;

const vec = (v) => [v[0], v[1], v[2]];

function cssGradient(colors, stops) {
  if (colors.length === 1) return colors[0];
  const parts = colors.map((c, k) => `${c} ${stops && stops[k] != null ? (stops[k] * 100).toFixed(1) + '%' : ''}`.trim());
  return `linear-gradient(180deg, ${parts.join(', ')})`;
}

export function stage3d(THREE, renderer, tl, opts = {}) {
  if (!THREE || !renderer) throw new Error('stage3d needs THREE and a renderer (meta.engine.family must be three3d)');
  const spec = opts.spec || currentSpec();
  const get = spec.get;
  const { w: W, h: H } = spec.canvas;
  const view = get('/layout/knobs/view');
  const camK = get('/art/knobs/camera');
  const light = get('/art/knobs/light');
  const matK = get('/art/knobs/materials');
  const floorK = get('/layout/knobs/floor');
  const backdrop = get('/layout/knobs/backdrop');
  const cameraShare = get('/rhythm/knobs/camera_move_share');
  const idleK = get('/rhythm/knobs/idle');
  const MOVE = get('/rhythm/knobs/move_share');
  const bg = get('/layout/knobs/background');
  if (!camK.rigs.includes(camK.default_rig)) throw new Error(`art.knobs.camera.default_rig ${camK.default_rig} is not in rigs`);
  if (view.x_px + view.w_px > W || view.y_px + view.h_px > H) throw new Error('layout.knobs.view must lie inside meta.canvas');

  // ---- page: background, GL canvas in the view, overlay on top ----
  const root = opts.root || document.getElementById('stage');
  root.style.background = cssGradient(bg.colors, bg.stops_share);
  renderer.setPixelRatio(window.devicePixelRatio);
  renderer.setSize(view.w_px, view.h_px, true);
  Object.assign(renderer.domElement.style, { position: 'absolute', left: `${view.x_px}px`, top: `${view.y_px}px` });
  renderer.shadowMap.enabled = !!light.shadows;
  renderer.shadowMap.type = THREE[SHADOW_TYPE];
  const overlay = createOverlay(root, spec, tl, opts);
  const aspect = view.w_px / view.h_px;

  // ---- scene, backdrop, lights, floor ----
  const scene = new THREE.Scene();
  if (backdrop.kind === 'solid' || backdrop.colors.length === 1) scene.background = new THREE.Color(backdrop.colors[0]);
  else {
    const c = document.createElement('canvas');
    c.width = 4; c.height = 512;
    const g = c.getContext('2d');
    const grad = g.createLinearGradient(0, 0, 0, c.height);
    backdrop.colors.forEach((col, k) => grad.addColorStop(k / (backdrop.colors.length - 1), col));
    g.fillStyle = grad;
    g.fillRect(0, 0, c.width, c.height);
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    scene.background = tex;
  }
  const camera = new THREE.PerspectiveCamera(camK.fov_deg, aspect, 0.1, 1000);
  scene.add(new THREE.AmbientLight(light.ambient_color, light.ambient_intensity));
  const key = new THREE.DirectionalLight(light.key_color, light.key_intensity);
  const kd = new THREE.Vector3(...light.key_dir).normalize();
  key.castShadow = !!light.shadows;
  key.shadow.mapSize.set(SHADOW_MAP_PX, SHADOW_MAP_PX);
  key.shadow.bias = SHADOW_BIAS;
  key.shadow.normalBias = SHADOW_NORMAL_BIAS;
  scene.add(key, key.target);
  // The key light and its shadow box sit on the shot's centre and cover the shot's view there
  // (not the floor), so the shadow map stays fine for every scene. Set once per scene.
  let keyFor = null;
  function aimKey(ev, s, params) {
    if (keyFor === ev) return;
    keyFor = ev;
    const ctr = keyCentre(s, params);
    const half = SHADOW_REACH * Math.hypot(params.distance, params.height) * Math.tan((params.fov * Math.PI) / 360);
    key.position.set(...ctr).addScaledVector(kd, half * 3);
    key.target.position.set(...ctr);
    key.target.updateMatrixWorld(true);
    Object.assign(key.shadow.camera, { left: -half, right: half, top: half, bottom: -half, near: 0.1, far: half * 6 });
    key.shadow.camera.updateProjectionMatrix();
  }
  if (floorK.kind !== 'none') {
    const fl = new THREE.Mesh(new THREE.PlaneGeometry(floorK.size, floorK.size),
      new THREE.MeshStandardMaterial({ color: floorK.color, roughness: matK.roughness, metalness: matK.metalness }));
    fl.rotation.x = -Math.PI / 2;
    fl.position.y = floorK.y;
    fl.receiveShadow = true;
    scene.add(fl);
    if (floorK.kind === 'grid') {
      const line = new THREE.Color(floorK.color).multiplyScalar(GRID_SHADE);
      const grid = new THREE.GridHelper(floorK.size, Math.round(floorK.size), line, line);
      grid.position.y = floorK.y + 0.002;
      scene.add(grid);
    }
  }

  // ---- materials by color name ----
  const mats = new Map();
  function mat(name, extra = {}) {
    if (!(name in matK.colors)) throw new Error(`no material color "${name}" in art.knobs.materials.colors (have: ${Object.keys(matK.colors).join(', ')})`);
    const k = `${name}|${JSON.stringify(extra)}`;
    if (!mats.has(k)) mats.set(k, new THREE.MeshStandardMaterial({ color: matK.colors[name], roughness: matK.roughness, metalness: matK.metalness, ...extra }));
    return mats.get(k);
  }

  // ---- layers, parts, shots, labels, flat characters ----
  const layers = [];                 // { ev, group }
  function layer(L, ev) {
    if (ev === undefined) { ev = L; L = null; }
    const group = new THREE.Group();
    group.name = `layer:${ev}`;
    (L && L.isObject3D ? L : scene).add(group);
    layers.push({ ev, group });
    return group;
  }

  const parts = [];                  // { inner, idle, radius, phase }
  function part(name, o = {}) {
    const P = PARTS3D[name];
    if (!P) throw new Error(`unknown 3D part: ${name} (known: ${Object.keys(PARTS3D).join(', ')})`);
    const outer = new THREE.Group(), inner = new THREE.Group();
    outer.name = `part:${name}`;
    inner.add(P.make(THREE, api, o));
    outer.add(inner);
    const idle = { ...P.idle, ...(o.idle || {}) };
    parts.push({ inner, idle, radius: o.radius || P.radius, phase: (parts.length * 0.37) % 1 });
    outer.userData.inner = inner;
    return outer;
  }

  const shots = new Map();
  function shot(ev, o = {}) {
    const rig = o.rig || camK.default_rig;
    if (!RIGS.includes(rig)) throw new Error(`unknown camera rig: ${rig}`);
    if (!camK.rigs.includes(rig)) throw new Error(`camera rig ${rig} is not allowed by art.knobs.camera.rigs (${camK.rigs.join(', ')})`);
    if ('move_share' in o) throw new Error('shot: move_share is not a shot option; the spec knob /rhythm/knobs/camera_move_share sets it for every scene');
    shots.set(ev, { ...o, rig });
  }

  // Rig parameters of a shot with the spec's defaults filled in (subject kept as given; cameraAt reads it).
  function shotParams(s) {
    const fov = s.fov ?? camK.fov_deg;
    let distance = s.distance ?? camK.distance, height = s.height ?? camK.height;
    if (s.fit != null && s.distance == null) {
      distance = fitDistance(s.fit, fov, aspect, FIT_MARGIN);
      if (s.height == null) height = camK.height * (distance / camK.distance);   // keep the spec's elevation
    }
    const p = { rig: s.rig, target: s.target ? vec(s.target) : vec(camK.target), distance, height, angle_deg: s.angle_deg || 0, fov,
      amount: s.amount, sweep_deg: s.sweep_deg, path: s.path };
    if (s.subject != null) p.subject = s.subject;
    return p;
  }
  // Centre of a shot for the key light: the middle of a follow path, else the target.
  function keyCentre(s, params) {
    if (params.path) return params.path[0].map((v, k) => (v + params.path[1][k]) / 2);
    return params.target;
  }

  const tmp = new THREE.Vector3();
  function pointOf(target) {
    if (target && target.isObject3D) { target.updateWorldMatrix(true, false); target.getWorldPosition(tmp); return [tmp.x, tmp.y, tmp.z]; }
    return vec(target);
  }

  const labels = [];                 // { ev, target, handle, dy }
  function label(ev, target, text, o = {}) {
    const handle = overlay.addLabel({ text, size_px: o.size_px, color: o.color, bg: o.bg });
    labels.push({ ev, target, handle, dy: o.dy_px || 0 });
    return handle;
  }

  const characters = [];             // { ev, el }
  async function character(o = {}) {
    const mod = await import('../shared/character.js');
    const c = mod.rig(overlay.svg, o);
    characters.push({ ev: o.ev ?? null, el: c.el });
    return c;
  }

  // Camera of scene sc at progress local from the scene's rig: moves in the first camera_move_share of
  // the scene, then holds. An object subject is read after running the scene at the held moment (anim
  // must set state from (ev, local, t) alone, which the scene contract already asks).
  function placeCamera(sc, local, anim) {
    const ev = sc.ev;
    const s = shots.get(ev) || { rig: camK.default_rig };
    const params = shotParams(s);
    const resolve = (subj, lh, th) => {
      if (anim) anim(ev, lh, th);
      scene.updateMatrixWorld(true);
      return pointOf(subj);
    };
    const pose = cameraAt(params, local, sc.end - sc.start, cameraShare, { start: sc.start, resolve });
    aimKey(ev, s, params);
    camera.fov = pose.fov;
    camera.aspect = aspect;
    camera.position.set(...pose.pos);
    camera.lookAt(...pose.look);
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld(true);
    return pose;
  }

  // Screen share the shown meshes of a group cover now (sum of each mesh's projected box, times its
  // material opacity when transparent). A measure for comparing states of one scene.
  const box3 = new THREE.Box3(), corner = new THREE.Vector3();
  function inkOf(group) {
    let ink = 0;
    group.traverse((o) => {
      if (!o.isMesh || !isShown(o)) return;
      const mats = Array.isArray(o.material) ? o.material : [o.material];
      const op = Math.max(0, ...mats.map((m) => (!m || m.visible === false ? 0 : m.transparent ? m.opacity : 1)));
      if (op <= 0) return;
      if (!o.geometry.boundingBox) o.geometry.computeBoundingBox();
      box3.copy(o.geometry.boundingBox).applyMatrix4(o.matrixWorld);
      const pts = [];
      for (const x of [box3.min.x, box3.max.x]) for (const y of [box3.min.y, box3.max.y]) for (const z of [box3.min.z, box3.max.z]) {
        corner.set(x, y, z).project(camera);
        pts.push([corner.x, corner.y, corner.z]);
      }
      ink += ndcArea(pts) * op;
    });
    return ink;
  }

  // First-frame check (engine/README.md, trap 4): every scene the timeline cuts to must show part of its
  // picture at local 0. Runs the scene at the ink states with its own camera; update() sets everything again.
  function firstFrameCheck(anim) {
    const issues = [];
    for (const l of layers) {
      if (!cutTo(tl, l.ev)) continue;
      const sc = tl.scenes.find((x) => x.ev === l.ev && x.start > 0);
      for (const o of layers) o.group.visible = o === l;
      const inks = INK_STATES.map((u) => {
        placeCamera(sc, u, anim);
        if (anim) anim(sc.ev, u, sc.start + u * (sc.end - sc.start));
        scene.updateMatrixWorld(true);
        return inkOf(l.group);
      });
      const issue = firstFrameIssue(sc.ev, inks);
      if (issue) issues.push(issue);
    }
    if (issues.length) throw new Error(`mount: ${issues.join('\n')}`);
  }

  function mount(L, anim) {
    firstFrameCheck(anim);
    return {
      update(t, i, local) {
        const sc = tl.scenes[i] || tl.scenes[tl.scenes.length - 1];
        const ev = sc.ev;
        const dur = sc.end - sc.start;
        for (const l of layers) l.group.visible = l.ev === ev;
        for (const c of characters) c.el.style.display = c.ev == null || c.ev === ev ? '' : 'none';

        const pose = placeCamera(sc, local, anim);

        // idle motion: idle.amp_px converted to world units at the camera distance
        const camDist = Math.hypot(pose.pos[0] - pose.look[0], pose.pos[1] - pose.look[1], pose.pos[2] - pose.look[2]);
        const worldPerPx = (2 * camDist * Math.tan((pose.fov * Math.PI) / 360)) / view.h_px;
        const env = idleEnvelope(idleK.scope, local, MOVE);
        const spinT = idleK.scope === 'all' ? t : idleTime(idleK.scope, local, dur, MOVE);
        for (const p of parts) {
          const o = idle3d(p.idle.kind, t, { amp: p.idle.amp * idleK.amp_px * worldPerPx, period: p.idle.period * idleK.period_s,
            phase: p.phase, radius: p.radius, env, spinTime: spinT });
          p.inner.position.set(o.dx, o.dy, 0);
          p.inner.rotation.set(o.rx, o.ry, o.rz);
          p.inner.scale.setScalar(o.s);
        }

        if (anim) anim(ev, local, t);
        scene.updateMatrixWorld(true);

        const cam = { pos: pose.pos, look: pose.look, fov: pose.fov, aspect };
        const vr = { x: view.x_px, y: view.y_px, w: view.w_px, h: view.h_px };
        for (const l of labels) {
          if (l.ev !== ev) { l.handle.set(0, 0, false); continue; }
          if (l.target && l.target.isObject3D && !isShown(l.target)) { l.handle.set(0, 0, false); continue; }
          const q = project(pointOf(l.target), cam, vr);
          l.handle.set(q.x, q.y - l.dy, q.visible);
        }
        overlay.update(t);
        renderer.render(scene, camera);
      },
    };
  }

  function isShown(o) {
    for (let x = o; x; x = x.parent) if (!x.visible) return false;
    return true;
  }

  const api = { THREE, scene, camera, renderer, overlay, spec, MOVE, view, aspect, mat, layer, part, shot, label, character, mount,
    fit: (radius, fov = camK.fov_deg) => fitDistance(radius, fov, aspect, FIT_MARGIN) };
  return api;
}
