// Named camera rigs for three3d: pure functions, no THREE.
//   rigPose(kind, params, u) -> { pos: [x,y,z], look: [x,y,z], fov }   u in 0..1 is the rig's progress
//   moveProgress(local, p)  -> u: the rig moves in the first p of the scene, then holds
// params: target [x,y,z], distance, height (camera y above the target), angle_deg (azimuth, 0 = on +z),
//         fov, amount (push_in/pull_back/truck/crane: share of the distance, sign = direction),
//         sweep_deg (orbit), subject [x,y,z] or path [[from],[to]] (follow).
//   cameraAt(shot, local, dur, p, {start, resolve}) -> the shot's pose at scene progress local, holding after p

// The rig list is provisional: picked from our own 3D renders; revisit when 3D references are measured.
export const RIGS = ['static', 'push_in', 'pull_back', 'truck', 'crane', 'orbit', 'follow'];

// Engine defaults when a shot names no amount / sweep (not spec knobs; listed in engine/README.md).
export const DEFAULT_AMOUNT = { push_in: 0.3, pull_back: 0.3, truck: 0.3, crane: 0.3 };
export const DEFAULT_SWEEP_DEG = 40;
const RAD = Math.PI / 180;

const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const scale = (a, s) => [a[0] * s, a[1] * s, a[2] * s];
const lerp3 = (a, b, u) => [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u];

function vec3(v, what) {
  if (!Array.isArray(v) || v.length !== 3 || !v.every(Number.isFinite)) throw new Error(`camera rig: ${what} must be [x, y, z]`);
  return v;
}

// Smooth 0..1 -> 0..1 with zero speed at both ends (smootherstep).
export function ease(x) {
  const u = Math.min(1, Math.max(0, x));
  return u * u * u * (u * (u * 6 - 15) + 10);
}

// Rig progress for a scene: eased 0 -> 1 over the first p of the scene, then 1. p <= 0: always 0.
export function moveProgress(local, p) {
  if (!(p > 0)) return 0;
  return ease(local / Math.min(1, p));
}

// Camera offset from the look point for a given distance (horizontal), height and azimuth.
function offset(distance, height, angleDeg) {
  const a = angleDeg * RAD;
  return [distance * Math.sin(a), height, distance * Math.cos(a)];
}

export function basePose(params) {
  const target = vec3(params.target, 'target');
  return { pos: add(target, offset(params.distance, params.height, params.angle_deg || 0)), look: target.slice(), fov: params.fov };
}

export function rigPose(kind, params, u) {
  if (!RIGS.includes(kind)) throw new Error(`unknown camera rig: ${kind} (known: ${RIGS.join(', ')})`);
  const target = vec3(params.target, 'target');
  const d = params.distance, h = params.height, ang = params.angle_deg || 0;
  const amount = params.amount ?? DEFAULT_AMOUNT[kind] ?? 0;
  const x = Math.min(1, Math.max(0, u));
  const fov = params.fov;
  switch (kind) {
    case 'static':
      return basePose(params);
    case 'push_in':
    case 'pull_back': {
      const k = kind === 'push_in' ? 1 - amount * x : 1 + amount * x;
      return { pos: add(target, offset(d * k, h * k, ang)), look: target.slice(), fov };
    }
    case 'truck': {
      // slide along the camera's right vector, centred on the base pose half way
      const a = ang * RAD;
      const right = [Math.cos(a), 0, -Math.sin(a)];
      const shift = scale(right, amount * d * (x - 0.5));
      return { pos: add(add(target, offset(d, h, ang)), shift), look: add(target, shift), fov };
    }
    case 'crane': {
      const dy = amount * d * (x - 0.5);
      return { pos: add(target, offset(d, h + dy, ang)), look: target.slice(), fov };
    }
    case 'orbit': {
      const sweep = params.sweep_deg ?? DEFAULT_SWEEP_DEG;
      return { pos: add(target, offset(d, h, ang + sweep * x)), look: target.slice(), fov };
    }
    case 'follow': {
      let subject;
      if (params.path) subject = lerp3(vec3(params.path[0], 'path[0]'), vec3(params.path[1], 'path[1]'), x);
      else subject = vec3(params.subject || target, 'subject');
      return { pos: add(subject, offset(d, h, ang)), look: subject, fov };
    }
  }
  throw new Error(`unhandled camera rig: ${kind}`);
}

// Scene progress at which the rig stops: local until the first p of the scene is over, then p.
// p <= 0: 0 (the rig stays at its start); p >= 1: local (it moves through the whole scene).
export function holdLocal(local, p) {
  if (!(p > 0)) return 0;
  return Math.min(local, Math.min(1, p));
}

// Camera pose of a shot at scene progress local (0..1) of a scene lasting dur seconds, for the
// spec's camera_move_share p. Every rig moves only in the first p of the scene and then holds
// (static never moves). A follow subject is read at the held moment, so a moving subject cannot
// keep the camera moving after p:
//   subject [x,y,z]                  used as given
//   subject (local, t) => [x,y,z]    called with the held progress and its time (start + local * dur)
//   any other subject (an object)    resolve(subject, local, t) -> [x,y,z], at the held moment
// shot: { rig, target, distance, height, angle_deg, fov, amount, sweep_deg, path, subject }.
// travel (rhythm.knobs.camera_travel, default 1) multiplies how far every rig goes: the amount of
// push_in / pull_back / truck / crane (the shot's or the engine default) and the orbit sweep; follow keeps its path.
export function cameraAt(shot, local, dur, p, { start = 0, resolve, travel = 1 } = {}) {
  if ('move_share' in shot) throw new Error('camera shot: move_share is not a shot option; the spec knob /rhythm/knobs/camera_move_share sets it for every scene');
  const { rig, subject, ...params } = shot;
  if (travel !== 1) {
    if (rig in DEFAULT_AMOUNT) params.amount = (params.amount ?? DEFAULT_AMOUNT[rig]) * travel;
    if (rig === 'orbit') params.sweep_deg = (params.sweep_deg ?? DEFAULT_SWEEP_DEG) * travel;
  }
  const u = rig === 'static' ? 0 : moveProgress(local, p);
  if (subject != null) {
    const lh = holdLocal(local, p), th = start + lh * dur;
    if (Array.isArray(subject)) params.subject = subject;
    else if (typeof subject === 'function') params.subject = vec3(subject(lh, th), 'subject(local, t)');
    else if (resolve) params.subject = vec3(resolve(subject, lh, th), 'resolve(subject)');
    else throw new Error('camera shot: an object subject needs resolve(subject, local, t)');
  }
  return rigPose(rig, params, u);
}

// ---- stage-level rhythm knobs of three3d (optional; a spec without them renders as before) -------
// rhythm.knobs.camera_travel: rig travel multiplier (cameraAt). rhythm.knobs.punch {scale, dur_s}: at each
// cut (not at 0) the view starts zoomed in by 1 + scale (fov narrower) and settles over dur_s.
// rhythm.knobs.intro_still_s: before still_s the opening scene shows the moment still_s (camera, parts, idle).
export const EXTRA_DEFAULTS_3D = Object.freeze({ camera_travel: 1, punch: Object.freeze({ scale: 0, dur_s: 0.4 }), intro_still_s: 0 });

export function rhythmExtras3d(spec) {
  const opt = (p, d) => (spec && spec.has(p) ? spec.get(p) : d);
  const D = EXTRA_DEFAULTS_3D;
  return { camera_travel: opt('/rhythm/knobs/camera_travel', D.camera_travel),
           punch: { scale: opt('/rhythm/knobs/punch/scale', D.punch.scale), dur_s: opt('/rhythm/knobs/punch/dur_s', D.punch.dur_s) },
           intro_still_s: opt('/rhythm/knobs/intro_still_s', D.intro_still_s) };
}

// Field of view `since` seconds after a cut: fov / (1 + scale x (1 - ease-out)), fov itself when off.
export function punchFov(fov, since, punch) {
  if (!punch || !punch.scale || !(punch.dur_s > 0) || !(since >= 0) || since >= punch.dur_s) return fov;
  const x = since / punch.dur_s, k = 1 + punch.scale * (1 - (1 - (1 - x) ** 3));
  const half = Math.atan(Math.tan((fov * RAD) / 2) / k);
  return (2 * half) / RAD;
}

// Time and progress the opening scene (start 0) shows at real time t: held at still_s before it.
export function introHold(t, local, sc, still) {
  if (!(still > 0) || !sc || sc.start > 0 || t >= still) return { t, local };
  const th = Math.max(t, Math.min(still, sc.end - 1e-3));
  return { t: th, local: Math.min(1, Math.max(0, (th - sc.start) / Math.max(0.001, sc.end - sc.start))) };
}

// Distance at which a sphere of `radius` fits the view (vertical fov in degrees, aspect = w / h).
export function fitDistance(radius, fovDeg, aspect, margin = 1) {
  const v = (fovDeg / 2) * RAD;
  const hz = Math.atan(Math.tan(v) * aspect);
  return (margin * radius) / Math.sin(Math.min(v, hz));
}
