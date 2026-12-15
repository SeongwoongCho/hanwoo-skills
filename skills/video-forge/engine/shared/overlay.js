// The DOM overlay both families share: title (chip | band | none, always | hook), captions
// (outline, optional box, entrance cut | pop | fade as a function of t, emphasis color),
// persistent text and badges, and the end (none | hold | card). Every value comes from the spec.
//
//   const ov = createOverlay(root, spec, tl, { chip: ['top line', ['left ', 'hi', ' right']] });
//   ov.update(t);              // once per frame
//   ov.beatDy(t);              // beat offset in px; the family moves its art with it
//
// ov.svg is a canvas-sized SVG under the captions where a family can put flat drawings
// (the 3D family puts flat characters there).
import { buildCaps, capIndex, capRunStart, beatDy as beatAt, splitEmphasis, splitLines, lineTops, captionEnter } from './captions.js';
import { timelineDuration, chipLines } from './timeline.js';
import { NS } from './svg.js';

const div = (cls, parent) => {
  const e = document.createElement('div');
  if (cls) e.className = cls;
  if (parent) parent.appendChild(e);
  return e;
};

// Fill an element with text pieces; emphasised pieces get the emphasis color.
function fillPieces(el, line, hiColor, tag = 'span') {
  el.textContent = '';
  for (const p of splitEmphasis(line)) {
    if (!p.hi) { el.appendChild(document.createTextNode(p.text)); continue; }
    const b = document.createElement(tag);
    b.textContent = p.text;
    b.style.color = hiColor;
    b.style.fontWeight = 'inherit';
    el.appendChild(b);
  }
}

// Title lines: [line1, line2] where a line is a string ('{hi}' marks emphasis) or [left, hi, right].
function titleLine(l) {
  if (Array.isArray(l)) return `${l[0] || ''}${l[1] ? `{${l[1]}}` : ''}${l[2] || ''}`;
  return String(l || '');
}

// When the overlay is in its end phase: { kind, active, from }.
export function endPhase(end, duration, t) {
  if (!end || end.kind === 'none' || !duration) return { kind: 'none', active: false, from: duration || 0 };
  const len = end.kind === 'card' ? end.card_s : end.hold_s;
  const from = Math.max(0, duration - (len || 0));
  return { kind: end.kind, active: len > 0 && t >= from, from };
}

// Font size for a line wpx wide that must fit in max px: null when it fits, else the smaller size ('40.00px').
export function shrunkSize(size, wpx, max) {
  return wpx > max ? `${(size * max / wpx).toFixed(2)}px` : null;
}

// Room for one title line: the chip (or, for a band, the canvas) width less a margin each side,
// the larger of the corner radius and half the font size.
export function titleMaxWidth(title, W) {
  const pad = Math.max(title.r_px || 0, title.size_px / 2);
  return (title.kind === 'band' ? W : title.w_px) - 2 * pad;
}

// Title chip (or band) height for its lines (pure): h_px when the lines fit, else the lines' height
// plus the gaps plus a margin of a quarter of the font size above and below. lineHeights are the
// heights of the drawn lines in px (line-height 1: the font size, or the smaller size of a shrunk line).
export const TITLE_PAD_SHARE = 0.25;
export function chipHeight(title, lineHeights) {
  const n = lineHeights.length;
  if (!n) return title.h_px;
  const need = lineHeights.reduce((a, b) => a + b, 0) + (n - 1) * (title.gap_px || 0) + 2 * Math.round(title.size_px * TITLE_PAD_SHARE);
  return Math.max(title.h_px, Math.ceil(need));
}

// Canvas band free of the title and the captions (pure): { x, y, w, h } between the title's bottom
// (titleRect: { y, h }, or null without a title) and the top of the highest
// caption line, with margin_px kept from both. Scenes fit their picture in it (three3d: st.safe).
export function safeRect(W, H, titleRect, cap, margin_px = 24) {
  const top = titleRect ? titleRect.y + titleRect.h + margin_px : margin_px;
  const tops = [cap.one_line_y_px, ...(cap.lines_max >= 2 ? cap.two_line_y_px : [])];
  const bottom = Math.min(H, Math.min(...tops) - margin_px);
  return { x: 0, y: top, w: W, h: Math.max(0, bottom - top) };
}

let uid = 0;

// Box and text colors of a label (pure). Names are looked up in art.palette, then in
// art.materials.colors (three3d); the defaults are art.label_bg (null: no box) and art.label_fg.
// Raw color values are refused so every label color stays a spec knob.
export function labelColors({ bg, color } = {}, art) {
  const named = (name, what) => {
    const pal = art.palette || {}, mc = (art.materials && art.materials.colors) || {};
    if (Object.prototype.hasOwnProperty.call(pal, name)) return pal[name];
    if (Object.prototype.hasOwnProperty.call(mc, name)) return mc[name];
    const have = [...Object.keys(pal), ...Object.keys(mc)].join(', ');
    throw new Error(`label ${what} "${name}" is not a palette (or material) color name; add it to art.knobs.palette (have: ${have})`);
  };
  return {
    bg: bg === 'none' ? null : bg != null ? named(bg, 'bg') : art.label_bg ?? null,
    fg: color != null ? named(color, 'color') : art.label_fg,
  };
}

export function createOverlay(root, spec, tl, opts = {}) {
  const get = spec.get;
  const { w: W, h: H } = spec.canvas;
  const id = `fo${++uid}`;
  const title = get('/layout/knobs/title');
  const cap = get('/captions/knobs');
  const end = get('/layout/knobs/end');
  const persistent = get('/layout/knobs/persistent');
  const fontFam = spec.has('/layout/knobs/font/family')
    ? `"${get('/layout/knobs/font/family')}", ${spec.has('/layout/knobs/font/fallback') ? get('/layout/knobs/font/fallback') : 'sans-serif'}`
    : 'inherit';
  const duration = timelineDuration(tl);

  const css = document.createElement('style');
  const capLeft = cap.align === 'center' ? 0 : Math.round((W - cap.max_w_px) / 2);
  const capW = cap.align === 'center' ? W : cap.max_w_px;
  css.textContent = `
    #${id} { position: absolute; left: 0; top: 0; width: ${W}px; height: ${H}px; overflow: hidden;
             pointer-events: none; font-family: ${fontFam}; }
    #${id} > svg { position: absolute; left: 0; top: 0; }
    #${id} .chip { position: absolute; left: ${title.x_px}px; top: ${title.y_px}px; width: ${title.w_px}px;
                   height: ${title.h_px}px; border-radius: ${title.r_px}px; background: ${title.bg};
                   display: flex; flex-direction: column; align-items: center; justify-content: center; gap: ${title.gap_px}px; }
    #${id} .band { position: absolute; left: 0; top: ${title.y_px}px; width: ${W}px; height: ${title.h_px}px;
                   background: ${title.bg}; display: flex; flex-direction: column; align-items: center;
                   justify-content: center; gap: ${title.gap_px}px; }
    #${id} .chip div, #${id} .band div { color: ${title.fg}; font-size: ${title.size_px}px; line-height: 1;
                   letter-spacing: -.01em; white-space: nowrap; }
    #${id} .cap { position: absolute; left: ${capLeft}px; width: ${capW}px; text-align: ${cap.align};
                  font-size: ${cap.size_px}px; line-height: 1; color: ${cap.color};
                  -webkit-text-stroke: ${cap.stroke_px}px ${cap.stroke_color}; paint-order: stroke fill;
                  white-space: nowrap; transform-origin: 50% 50%; }
    #${id} .cap > span { ${cap.box.on ? `background: ${cap.box.bg}; padding: ${cap.box.pad_y_px}px ${cap.box.pad_x_px}px;
                  border-radius: ${cap.box.r_px}px; -webkit-box-decoration-break: clone; box-decoration-break: clone;` : ''} }
    #${id} .persist { position: absolute; white-space: nowrap; line-height: 1; }
    #${id} .label { position: absolute; left: 0; top: 0; white-space: nowrap; line-height: 1; }
    #${id} .card { position: absolute; left: 0; top: 0; width: ${W}px; height: ${H}px; display: none;
                   align-items: center; justify-content: center; text-align: center; }
  `;
  document.head.appendChild(css);

  const el = div('', root);
  el.id = id;

  // flat drawing layer under the captions
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.setAttribute('width', W);
  svg.setAttribute('height', H);
  el.appendChild(svg);

  // title
  let titleEl = null, titleRect = null;
  if (title.kind !== 'none') {
    const c = chipLines(tl, opts);
    titleEl = div(title.kind === 'band' ? 'band' : 'chip', el);
    const heights = [];
    for (const l of [c[0], c[1]]) {
      const line = titleLine(l);
      if (!line && title.kind === 'band') continue;
      const d = div('', titleEl);
      fillPieces(d, line, title.hi, 'b');
      // a line wider than the chip (or band) is set smaller, as captions are
      const small = shrunkSize(title.size_px, d.offsetWidth, titleMaxWidth(title, W));
      if (small) d.style.fontSize = small;
      if (line) heights.push(d.offsetHeight);
    }
    // more lines than h_px holds: the chip grows downward (its top stays at y_px) so no line spills out
    const h = chipHeight(title, heights);
    if (h > title.h_px) titleEl.style.height = `${h}px`;
    titleRect = { x: title.kind === 'band' ? 0 : title.x_px, y: title.y_px, w: title.kind === 'band' ? W : title.w_px, h };
  }

  // persistent text and badges
  for (const p of persistent) {
    const e = div('persist', el);
    e.dataset.id = p.id;
    e.textContent = p.text;
    e.style.left = `${p.x_px}px`;
    e.style.top = `${p.y_px}px`;
    e.style.fontSize = `${p.size_px}px`;
    e.style.color = p.color;
    if (p.kind === 'badge') {
      e.style.background = p.bg;
      e.style.borderRadius = `${p.r_px || 0}px`;
      e.style.padding = `${Math.round(p.size_px * 0.3)}px ${Math.round(p.size_px * 0.5)}px`;
    }
  }

  // labels sit between the drawing layer and the captions
  const labels = div('', el);

  // captions
  const CAPS = buildCaps(tl.caps, tl.duration, cap.end_beat_lead_s);
  const lines = [];
  let capKey = null;
  function setCaption(text) {
    if (text === capKey) return;
    capKey = text;
    const parts = splitLines(text);
    const tops = lineTops(parts.length, { one: cap.one_line_y_px, two: cap.two_line_y_px, max: cap.lines_max });
    while (lines.length < parts.length) { const d = div('cap', el); d.appendChild(document.createElement('span')); lines.push(d); }
    lines.forEach((d, k) => {
      if (k >= parts.length) { d.style.display = 'none'; return; }
      d.style.display = 'block';
      d.style.top = `${tops[k]}px`;
      d.style.fontSize = '';
      fillPieces(d.firstChild, parts[k], cap.emphasis.color);
      // a line wider than max_w_px is set smaller instead of running off the canvas
      const small = shrunkSize(cap.size_px, d.firstChild.offsetWidth, cap.max_w_px);
      if (small) d.style.fontSize = small;
    });
  }

  // end card
  let card = null;
  if (end.kind === 'card') {
    card = div('card', el);
    card.style.background = end.card_bg;
    card.style.color = end.card_fg;
    card.style.fontSize = `${cap.size_px}px`;
    splitLines(end.card_text).forEach((l) => fillPieces(div('', card), l, cap.emphasis.color));
    card.style.flexDirection = 'column';
  }

  const beat = { dur: get('/rhythm/knobs/beat/dur_s'), amp: get('/rhythm/knobs/beat/amp_px') };
  const captionAt = (t) => { const i = capIndex(CAPS, t); return i < 0 ? '' : CAPS[i].text; };

  return {
    el, svg, CAPS, setCaption,
    captionAt,
    // drawn title box ({ x, y, w, h }, h grown to its lines) or null; the band free of title and captions
    titleRect,
    safe: (margin_px) => safeRect(W, H, titleRect, cap, margin_px),
    beatDy: (t) => beatAt(CAPS, t, beat),
    endPhase: (t) => endPhase(end, duration, t),
    update(t) {
      const ep = endPhase(end, duration, t);
      if (titleEl) titleEl.style.display = title.when === 'hook' && t >= title.hook_s ? 'none' : '';
      const i = capIndex(CAPS, t);
      setCaption(ep.active ? '' : i < 0 ? '' : CAPS[i].text);
      if (i >= 0 && !ep.active) {
        const st = captionEnter(cap.enter.kind, t - capRunStart(CAPS, i), cap.enter.dur_s);
        for (const d of lines) {
          d.style.opacity = st.opacity === 1 ? '' : st.opacity.toFixed(3);
          d.style.transform = st.scale === 1 ? '' : `scale(${st.scale.toFixed(4)})`;
        }
      }
      if (card) card.style.display = ep.active ? 'flex' : 'none';
    },
    // Screen-space label: set(x_px, y_px, visible) centres it on the point.
    // bg / color are palette names (3D: also material color names); bg 'none' drops the box.
    // Left out, they are art.knobs.label_bg / label_fg.
    addLabel({ text, size_px, color, bg } = {}) {
      const e = div('label', labels);
      const c = labelColors({ bg, color }, get('/art/knobs'));
      e.textContent = text;
      e.style.fontSize = `${size_px || get('/art/knobs/label_size_px')}px`;
      e.style.color = c.fg;
      if (c.bg) {
        e.style.background = c.bg;
        const s = size_px || get('/art/knobs/label_size_px');
        e.style.padding = `${Math.round(s * 0.25)}px ${Math.round(s * 0.45)}px`;
        e.style.borderRadius = `${Math.round(s * 0.5)}px`;
      }
      e.style.display = 'none';
      return {
        el: e,
        set(x, y, visible = true) {
          e.style.display = visible ? '' : 'none';
          if (visible) e.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, -50%)`;
        },
      };
    },
  };
}
