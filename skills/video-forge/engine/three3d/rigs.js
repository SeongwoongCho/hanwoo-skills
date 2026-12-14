// Named camera rigs for three3d: pure functions, no THREE.
//   rigPose(kind, params, u) -> { pos: [x,y,z], look: [x,y,z], fov }   u in 0..1 is the rig's progress
//   moveProgress(local, p)  -> u: the rig moves in the first p of the scene, then holds
// params: target [x,y,z], distance, height (camera y above the target), angle_deg (azimuth, 0 = on +z),
//         fov, amount (push_in/pull_back/truck/crane: share of the distance, sign = direction),
//         sweep_deg (orbit), subject [x,y,z] or path [[from],[to]] (follow).

export const RIGS = ['static', 'push_in', 'pull_back', 'truck', 'crane', 'orbit', 'follow'];

const DEFAULT_AMOUNT = { push_in: 0.3, pull_back: 0.3, truck: 0.3, crane: 0.3 };
const DEFAULT_SWEEP_DEG = 40;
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

// Distance at which a sphere of `radius` fits the view (vertical fov in degrees, aspect = w / h).
export function fitDistance(radius, fovDeg, aspect, margin = 1) {
  const v = (fovDeg / 2) * RAD;
  const hz = Math.atan(Math.tan(v) * aspect);
  return (margin * radius) / Math.sin(Math.min(v, hz));
}
