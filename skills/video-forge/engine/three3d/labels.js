// Screen-space labels for three3d: project a 3D point to canvas px. Pure, no THREE.
//   project(point, cam, view) -> { x, y, depth, visible }
//   cam:  { pos, look, fov (vertical, degrees), aspect (w / h), up = [0,1,0], near = 0.1 }
//   view: { x, y, w, h } in canvas px (layout.knobs.view)
// visible is false behind the camera (depth <= near) or outside the view (with `margin` px of slack).

const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = (a) => { const l = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };

// Camera basis as THREE's lookAt builds it: forward, right, up.
export function cameraBasis(pos, look, up = [0, 1, 0]) {
  const f = norm(sub(look, pos));
  let r = cross(f, up);
  if (Math.hypot(r[0], r[1], r[2]) < 1e-9) r = [1, 0, 0];   // looking straight along `up`
  r = norm(r);
  return { f, r, u: cross(r, f) };
}

export function project(point, cam, view, margin = 0) {
  const { f, r, u } = cameraBasis(cam.pos, cam.look, cam.up);
  const rel = sub(point, cam.pos);
  const depth = dot(rel, f);
  const near = cam.near ?? 0.1;
  if (depth <= near) return { x: NaN, y: NaN, depth, visible: false };
  const t = Math.tan((cam.fov * Math.PI) / 360);
  const nx = dot(rel, r) / (depth * t * cam.aspect);
  const ny = dot(rel, u) / (depth * t);
  const x = view.x + ((nx + 1) / 2) * view.w;
  const y = view.y + ((1 - ny) / 2) * view.h;
  const visible = x >= view.x - margin && x <= view.x + view.w + margin && y >= view.y - margin && y <= view.y + view.h + margin;
  return { x, y, depth, visible };
}
