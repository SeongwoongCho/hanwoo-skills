// Pure easing and interpolation helpers. Same names and shapes as the hand runtime, plus a few more.
// Imported by the page and by Node (tests).

export const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
// smoothstep
export const sm = (x) => { x = clamp(x); return x * x * (3 - 2 * x); };
// ease-out cubic
export const eo = (x) => 1 - Math.pow(1 - clamp(x), 3);
// progress of t through [a, b], clamped to 0..1
export const pr = (t, a, b) => clamp((t - a) / (b - a));
export const lerp = (a, b, k) => a + (b - a) * k;
// ease-in-out cubic
export const eio = (x) => { x = clamp(x); return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; };
// ease-out with a small overshoot (back-out). s = 1.70158 is the usual overshoot.
export const bo = (x, s = 1.70158) => { x = clamp(x) - 1; return 1 + (s + 1) * x * x * x + s * x * x; };
