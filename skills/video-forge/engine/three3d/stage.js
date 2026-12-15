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
import { RIGS, rigPose, moveProgress, fitDistance, cameraAt, rhythmExtras3d, punchFov, introHold } from './rigs.js';
import { project } from './labels.js';
import { PARTS3D, idle3d, idleEnvelope, idleTime } from './parts.js';
import { firstFrameIssue, firstFrameRefuse, cutTo, ndcArea, INK_STATES } from '../shared/firstframe.js';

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

// Slow camera drift in a scene's hold (pure): after the rig's move (camera_move_share) the camera
// turns about the vertical through its look point, evenly, by up to drift_deg at the scene end, so a
// held picture is never frozen. A shot option (st.shot(ev, { drift_deg })); 0 or absent: no drift.
// A shot moved by keepSafe's correction: target + delta, distance and height x grow (the camera's elevation
// angle kept). Used on every scene of a run, so a shot chained from another (rig end pose) stays chained.
export function shiftShot(s, delta, grow) {
  return { ...s, target: s.target.map((v, j) => v + delta[j]), distance: s.distance * grow, height: s.height * grow };
}

// keepSafe's test (pure): null when the subject's screen box b {x0, y0, x1, y1} is inside the safe rect
// r {x, y, w, h} (half a pixel of slack), else a note in firstFrameIssue's form for the warning.
export function safeFitIssue(ev, b, r) {
  if (b.y0 >= r.y - 0.5 && b.y1 <= r.y + r.h + 0.5 && b.x0 >= r.x - 0.5 && b.x1 <= r.x + r.w + 0.5) return null;
  const f = (v) => Math.round(v);
  return `scene "${ev}": keepSafe could not fit the subject in the safe area: its box x ${f(b.x0)}-${f(b.x1)}, `
    + `y ${f(b.y0)}-${f(b.y1)} px is outside x ${f(r.x)}-${f(r.x + r.w)}, y ${f(r.y)}-${f(r.y + r.h)} px; `
    + 'make the subject smaller, give the shot more distance or a lower margin_px '
    + '(keepSafe only moves the shot up or down and back: a sideways offset is not corrected, aim the shot at the subject)';
}

export function holdDrift(pose, drift_deg, local, share) {
  if (!drift_deg) return pose;
  const h = share >= 1 ? 0 : Math.min(1, Math.max(0, (local - share) / (1 - share)));
  if (h <= 0) return pose;
  const a = (drift_deg * h * Math.PI) / 180, c = Math.cos(a), s = Math.sin(a);
  const dx = pose.pos[0] - pose.look[0], dz = pose.pos[2] - pose.look[2];
  return { ...pose, pos: [pose.look[0] + dx * c + dz * s, pose.pos[1], pose.look[2] - dx * s + dz * c] };
}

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
  const X = rhythmExtras3d(spec);        // camera_travel, punch at cuts, opening still (optional knobs, rigs.js)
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
    const pose = holdDrift(cameraAt(params, local, sc.end - sc.start, cameraShare, { start: sc.start, resolve, travel: X.camera_travel }), s.drift_deg, local, cameraShare);
    if (sc.start > 0 && X.punch.scale) pose.fov = punchFov(pose.fov, local * (sc.end - sc.start), X.punch);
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
    if (issues.length) firstFrameRefuse(issues);
  }

  function mount(L, anim) {
    for (const f of safeFits) fitSafe(f, anim);
    firstFrameCheck(anim);
    return {
      update(t, i, local) {
        const sc = tl.scenes[i] || tl.scenes[tl.scenes.length - 1];
        const ev = sc.ev;
        const dur = sc.end - sc.start;
        const tCap = t;                    // captions keep real time; the opening still holds the picture only
        ({ t, local } = introHold(t, local, sc, X.intro_still_s));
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
        overlay.update(tCap);
        renderer.render(scene, camera);
      },
    };
  }

  function isShown(o) {
    for (let x = o; x; x = x.parent) if (!x.visible) return false;
    return true;
  }

  // ---- safe band: keep a scene's subject clear of the title and the captions ----
  // st.keepSafe(ev, objects, { margin_px, states }) asks mount to move that scene's camera (shift its target
  // across the view, and move it back keeping the elevation when the subject is too big) until the
  // screen box of the objects, over the scene's states and its camera path, lies inside st.safe().
  const safeFits = [];
  const safe = (margin_px = 24) => {
    const r = overlay.safe(margin_px);
    const y0 = Math.max(r.y, view.y_px), y1 = Math.min(r.y + r.h, view.y_px + view.h_px);
    return { x: view.x_px, y: y0, w: view.w_px, h: Math.max(0, y1 - y0) };
  };
  // o.run: more scenes that continue this one's shot (their shots chained from it); they are fitted together
  // and all get the same correction (shiftShot), so the joins between them stay joined.
  function keepSafe(ev, objects, o = {}) {
    safeFits.push({ ev, run: o.run || [], objects: Array.isArray(objects) ? objects : [objects], margin_px: o.margin_px ?? 24, states: o.states || SAFE_STATES });
  }
  const SAFE_STATES = [...new Set([...INK_STATES, 0.6, 0.65, 0.75, 0.95])].sort((a, b) => a - b);
  // screen box (canvas px) of the shown meshes under objs, over the scene's states with its own camera
  function screenBox(sc, objs, anim, states) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const u of states) {
      placeCamera(sc, u, anim);
      if (anim) anim(sc.ev, u, sc.start + u * (sc.end - sc.start));
      scene.updateMatrixWorld(true);
      for (const ob of objs) ob.traverse((m) => {
        if (!m.isMesh || !isShown(m)) return;
        if (!m.geometry.boundingBox) m.geometry.computeBoundingBox();
        box3.copy(m.geometry.boundingBox).applyMatrix4(m.matrixWorld);
        for (const x of [box3.min.x, box3.max.x]) for (const y of [box3.min.y, box3.max.y]) for (const z of [box3.min.z, box3.max.z]) {
          corner.set(x, y, z).project(camera);
          if (corner.z > 1) continue;
          const px = view.x_px + ((corner.x + 1) / 2) * view.w_px, py = view.y_px + ((1 - corner.y) / 2) * view.h_px;
          x0 = Math.min(x0, px); x1 = Math.max(x1, px); y0 = Math.min(y0, py); y1 = Math.max(y1, py);
        }
      });
    }
    return x0 === Infinity ? null : { x0, y0, x1, y1 };
  }
  function fitSafe(f, anim) {
    const sc = tl.scenes.find((x) => x.ev === f.ev);
    const s = shots.get(f.ev);
    if (!sc || !s) throw new Error(`keepSafe: scene "${f.ev}" needs a timeline scene and a st.shot()`);
    const r = safe(f.margin_px);
    const runs = [f.ev, ...f.run].map((ev) => {
      const x = tl.scenes.find((y) => y.ev === ev), sh = shots.get(ev);
      if (!x || !sh) throw new Error(`keepSafe: run scene "${ev}" needs a timeline scene and a st.shot()`);
      return { sc: x, s: sh, p: shotParams(sh) };
    });
    const setRun = (d, g) => { for (const q of runs.slice(1)) shots.set(q.sc.ev, shiftShot({ ...q.s, ...q.p, subject: q.s.subject }, d, g)); };
    const runBox = () => {
      let b = null;
      for (const q of runs) {
        for (const l of layers) l.group.visible = l.ev === q.sc.ev;
        const c = screenBox(q.sc, f.objects, anim, f.states);
        if (c) b = b ? { x0: Math.min(b.x0, c.x0), y0: Math.min(b.y0, c.y0), x1: Math.max(b.x1, c.x1), y1: Math.max(b.y1, c.y1) } : c;
      }
      return b;
    };
    const p0 = shotParams(s);
    let target = p0.target.slice(), distance = p0.distance, height = p0.height;
    for (let k = 0; k < (runs.length > 1 ? 12 : 8); k++) {
      shots.set(f.ev, { ...s, target, distance, height });
      setRun(target.map((v, j) => v - p0.target[j]), distance / p0.distance);
      const b = runBox();
      if (!b) break;
      const bw = b.x1 - b.x0, bh = b.y1 - b.y0;
      const grow = Math.max(1, bw / r.w, bh / r.h);
      const dy = (r.y + r.h / 2) - (b.y0 + b.y1) / 2;       // px to move the subject down the screen
      if (!safeFitIssue(f.ev, b, r)) break;
      if (grow > 1.001) { distance *= grow * 1.02; height *= grow * 1.02; continue; }
      // moving the target up the screen moves the picture down: shift it along the camera's up vector
      const pose = placeCamera(sc, 1, anim);
      const { u } = cameraBasisOf(pose);
      const depth = Math.hypot(...pose.look.map((v, j) => v - pose.pos[j]));
      const worldPerPx = (2 * depth * Math.tan((pose.fov * Math.PI) / 360)) / view.h_px;
      target = target.map((v, j) => v + u[j] * dy * worldPerPx);
    }
    shots.set(f.ev, { ...s, target, distance, height });
    setRun(target.map((v, j) => v - p0.target[j]), distance / p0.distance);
    const fin = runBox();
    const issue = fin && safeFitIssue(f.ev, fin, r);
    if (issue) {                       // warn, never throw: the render goes on and the person sees the note
      (globalThis.__vfSafeFitUnmet || (globalThis.__vfSafeFitUnmet = [])).push(issue);
      console.warn(`safe-fit (not met): ${issue}`);
    }
    for (const l of layers) l.group.visible = true;
    keyFor = null;
  }
  function cameraBasisOf(pose) {
    const f = new THREE.Vector3(...pose.look).sub(new THREE.Vector3(...pose.pos)).normalize();
    const r = new THREE.Vector3().crossVectors(f, new THREE.Vector3(0, 1, 0)).normalize();
    const u = new THREE.Vector3().crossVectors(r, f);
    return { u: [u.x, u.y, u.z] };
  }

  const api = { THREE, scene, camera, renderer, overlay, spec, MOVE, view, aspect, mat, layer, part, shot, label, character, mount,
    safe, keepSafe,
    fit: (radius, fov = camK.fov_deg) => fitDistance(radius, fov, aspect, FIT_MARGIN) };
  return api;
}
