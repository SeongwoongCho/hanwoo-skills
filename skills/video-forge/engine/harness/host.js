// Page side of the render harness. render.js loads /harness/page.html?…, awaits window.ready,
// then for every frame awaits window.setFrame(t) and takes a screenshot.
// Query: mode=spec|legacy, scene=/job/<file>, aa=0|1 (WebGL antialias, default 1),
//        w, h, fps (legacy only; spec mode reads meta.canvas).
import { sceneIndex, localProgress, seededRandom } from '/shared/timeline.js';

// ---- determinism: no wall clock, no unseeded randomness ------------------------------------
const SEED = 0x5eed;
const EPOCH_MS = Date.UTC(2026, 0, 1);
let clock = 0;                                   // seconds of the last setFrame(t)
let rng = seededRandom(SEED);
const fixedNow = () => EPOCH_MS + Math.round(clock * 1000);
Math.random = () => rng();
performance.now = () => clock * 1000;
{
  const RealDate = Date;
  function FixedDate(...a) {
    if (!new.target) return new RealDate(fixedNow()).toString();
    return a.length ? new RealDate(...a) : new RealDate(fixedNow());
  }
  FixedDate.prototype = RealDate.prototype;
  FixedDate.now = fixedNow;
  FixedDate.parse = RealDate.parse;
  FixedDate.UTC = RealDate.UTC;
  window.Date = FixedDate;
}
// Pictures may change only through setFrame(t). Real-time loops and browser-run animation tick with the
// wall clock, so asking for them is an error that names the rule. setTimeout is left alone on purpose:
// a one-shot deferral does not tick with time, libraries use it to defer work, and an error thrown
// inside it still reaches the harness (the frame then fails).
{
  const only = (name) => function () { throw new Error(`${name} is not allowed in a video-forge scene: use setFrame(t) only`); };
  window.requestAnimationFrame = only('requestAnimationFrame');
  window.setInterval = only('setInterval');
  Element.prototype.animate = only('Element.animate (Web Animations)');
  // crypto randomness follows the same seed as Math.random
  const fill = (arr) => {
    const b = new Uint8Array(arr.buffer, arr.byteOffset, arr.byteLength);
    for (let i = 0; i < b.length; i++) b[i] = Math.floor(rng() * 256);
    return arr;
  };
  const uuid = () => {
    const b = fill(new Uint8Array(16));
    b[6] = (b[6] & 0x0f) | 0x40;
    b[8] = (b[8] & 0x3f) | 0x80;
    const h = [...b].map((x) => x.toString(16).padStart(2, '0')).join('');
    return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
  };
  Object.defineProperty(window.crypto, 'getRandomValues', { value: fill, configurable: true, writable: true });
  Object.defineProperty(window.crypto, 'randomUUID', { value: uuid, configurable: true, writable: true });
}

// ---- error collection ------------------------------------------------------------------------
const errors = (window.__FORGE_ERRORS__ = []);
window.addEventListener('error', (e) => {
  const t = e.target;
  if (t && t !== window && (t.src || t.href)) errors.push(`resource failed to load: ${t.src || t.href}`);
  else errors.push(String((e.error && e.error.stack) || e.message));
}, true);
window.addEventListener('unhandledrejection', (e) => errors.push('unhandled rejection: ' + String((e.reason && e.reason.stack) || e.reason)));
{
  const consoleError = console.error.bind(console);
  console.error = (...a) => { errors.push(a.map(String).join(' ')); consoleError(...a); };
}

// ---- set-up ----------------------------------------------------------------------------------
const qs = new URLSearchParams(location.search);
// render.js --first-frame warn (ff=warn): the stages let an empty first frame through and list it here.
window.__vfFirstFrame = qs.get('ff') === 'warn' ? 'warn' : 'check';
window.__vfFirstFrameAllowed = [];
const mode = qs.get('mode') === 'legacy' ? 'legacy' : 'spec';

async function getJSON(url) {
  const r = await fetch(url, { cache: 'no-store' });
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return r.json();
}

function css(text) {
  const el = document.createElement('style');
  el.textContent = text;
  document.head.appendChild(el);
}

async function loadFonts() {
  const faces = [...document.fonts];
  await Promise.all(faces.map((f) => (f.status === 'unloaded' ? f.load() : f.loaded).catch(() => {
    throw new Error(`font failed to load: ${f.family}`);
  })));
  await document.fonts.ready;
}

let api = null, tl = null;

async function init() {
  tl = await getJSON('/in/timeline.json');
  let spec = null, canvas, family;
  if (mode === 'legacy') {
    canvas = { w: Number(qs.get('w')), h: Number(qs.get('h')), fps: Number(qs.get('fps')) };
    family = 'legacy';
  } else {
    spec = await getJSON('/in/spec.json');
    const c = (spec.meta && spec.meta.canvas) || {};
    canvas = { w: c.w, h: c.h, fps: c.fps };
    family = spec.meta && spec.meta.engine && spec.meta.engine.family;
    if (family !== 'flat2d' && family !== 'three3d') throw new Error(`meta.engine.family must be flat2d or three3d, got ${family}`);
  }
  if (!(canvas.w > 0 && canvas.h > 0 && canvas.fps > 0)) throw new Error('canvas w, h and fps must be positive numbers');
  window.__FORGE__ = { spec, timeline: tl, canvas, mode, family };

  css(`html, body { width: ${canvas.w}px; height: ${canvas.h}px; margin: 0; padding: 0; overflow: hidden; }
       #stage { position: relative; width: ${canvas.w}px; height: ${canvas.h}px; overflow: hidden; }`);
  const stage = document.createElement('div');
  stage.id = 'stage';
  document.body.appendChild(stage);

  if (mode === 'legacy') {
    // The hand runtime draws into #stage and styles #base itself.
    const base = document.createElement('div');
    base.id = 'base';
    stage.appendChild(base);
  } else {
    const layout = spec.layout || {};
    const assets = layout.assets || {};
    if (assets.font) {
      // family: layout.knobs.font.family (schema v0.1) or layout.assets.font_family; the file path is
      // relative to the engine folder, or to the skill folder when it starts with "engine/".
      const knobFont = (layout.knobs && layout.knobs.font) || {};
      const fam = knobFont.family || assets.font_family || 'ForgeFont';
      const file = String(assets.font).replace(/^(\.\/)?engine\//, '');
      css(`@font-face { font-family: "${fam}"; src: url("/${file}"); }
           #stage { font-family: "${fam}", sans-serif; }`);
      await document.fonts.load(`48px "${fam}"`);
    }
  }

  let THREE = null, renderer = null;
  if (family === 'three3d') {
    THREE = await import('three');
    const gl = document.createElement('canvas');
    gl.id = 'gl';
    gl.style.cssText = 'position:absolute;left:0;top:0;';
    stage.appendChild(gl);
    renderer = new THREE.WebGLRenderer({ canvas: gl, antialias: qs.get('aa') !== '0', preserveDrawingBuffer: true });
    renderer.setPixelRatio(window.devicePixelRatio);
    renderer.setSize(canvas.w, canvas.h, true);
    window.__FORGE__.renderer = renderer;
  }

  const sceneUrl = qs.get('scene');
  if (!sceneUrl) throw new Error('no scene given');
  const mod = await import(sceneUrl);
  if (typeof mod.init !== 'function') throw new Error(`${sceneUrl} does not export init()`);
  api = await mod.init(THREE, renderer, tl);
  if (!api || typeof api.update !== 'function') throw new Error(`${sceneUrl}: init() must return { update(t, i, local) }`);
  await loadFonts();
  return true;
}

window.setFrame = async (t) => {
  clock = t;
  rng = seededRandom((SEED ^ Math.imul(Math.round(t * 1000), 2654435761)) >>> 0);
  const i = sceneIndex(tl.scenes, t, window.__FORGE__.canvas.fps);
  const local = i < 0 ? 0 : localProgress(tl.scenes[i], t);
  await api.update(t, i, local);
  return true;
};

window.ready = init().catch((e) => {
  console.error('init failed: ' + String((e && e.stack) || e));
  throw e;
});
