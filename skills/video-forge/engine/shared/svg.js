// SVG drawing basics shared by both families. Same names and shapes as the hand runtime;
// the default line color, line width, label size and font come from the spec (art.knobs, layout.knobs.font).
import { currentSpec, hasPageSpec } from './spec.js';

export const NS = 'http://www.w3.org/2000/svg';

let STYLE = null;
// Drawing defaults read from the page spec once.
export function style() {
  if (STYLE) return STYLE;
  const sp = currentSpec();
  STYLE = {
    ink: sp.get('/art/knobs/ink'),
    line: sp.get('/art/knobs/line_px'),
    label: sp.get('/art/knobs/label_size_px'),
    font: sp.has('/layout/knobs/font/family') ? sp.get('/layout/knobs/font/family') : 'inherit',
    palette: sp.get('/art/knobs/palette'),
  };
  return STYLE;
}
// Palette color by name, or the fallback when the palette has no such name.
export function color(name, fallback) {
  const p = hasPageSpec() ? style().palette : {};
  return Object.prototype.hasOwnProperty.call(p, name) ? p[name] : fallback;
}

export const sv = (n, a = {}, parent) => {
  const e = document.createElementNS(NS, n);
  for (const k in a) if (a[k] !== undefined) e.setAttribute(k, a[k]);
  if (parent) parent.appendChild(e);
  return e;
};
export const g_ = (p, a = {}) => sv('g', a, p);
export const path = (p, d, a = {}) => sv('path', { d, fill: 'none', stroke: style().ink, 'stroke-width': style().line,
  'stroke-linecap': 'round', 'stroke-linejoin': 'round', ...a }, p);
export const rect = (p, x, y, w, h, a = {}) => sv('rect', { x, y, width: w, height: h, fill: color('white', '#fff'),
  stroke: style().ink, 'stroke-width': style().line, 'stroke-linejoin': 'round', ...a }, p);
export const circ = (p, cx, cy, r, a = {}) => sv('circle', { cx, cy, r, fill: color('white', '#fff'), stroke: style().ink,
  'stroke-width': style().line, ...a }, p);
export const txt = (p, x, y, s, size = style().label, a = {}) => {
  const e = sv('text', { x, y, 'font-size': size, 'text-anchor': 'middle', fill: style().ink, 'font-family': style().font, ...a }, p);
  e.textContent = s; return e;
};
