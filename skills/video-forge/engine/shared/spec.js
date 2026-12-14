// Strict, read-only view of a format.json spec. Pure: imported by the page and by Node.
// There are no defaults: reading a key the spec does not have is an error, so a missing value
// shows up at once instead of silently falling back to a number baked into the engine.

function splitPath(path) {
  if (typeof path !== 'string' || !path.startsWith('/')) throw new Error(`spec path must start with "/": ${path}`);
  return path.split('/').slice(1).filter((s) => s !== '');
}

function walk(json, path) {
  let o = json;
  for (const k of splitPath(path)) {
    if (o === null || typeof o !== 'object') return { ok: false };
    if (Array.isArray(o)) {
      const i = Number(k);
      if (!Number.isInteger(i) || i < 0 || i >= o.length) return { ok: false };
      o = o[i];
    } else {
      if (!Object.prototype.hasOwnProperty.call(o, k)) return { ok: false };
      o = o[k];
    }
  }
  return { ok: true, value: o };
}

export function makeSpec(json) {
  if (!json || typeof json !== 'object') throw new Error('makeSpec: spec must be an object');
  const get = (path) => {
    const r = walk(json, path);
    if (!r.ok) throw new Error(`spec has no value at ${path}`);
    return r.value;
  };
  const has = (path) => walk(json, path).ok;
  const canvas = { ...get('/meta/canvas') };
  const family = get('/meta/engine/family');
  return { json, get, has, canvas, family };
}

let current = null;
let currentJson = null;
// The spec of the page (window.__FORGE__.spec), made once.
export function currentSpec() {
  const f = typeof window !== 'undefined' ? window.__FORGE__ : undefined;
  if (!f || !f.spec) throw new Error('currentSpec: window.__FORGE__.spec is not set (spec mode only)');
  if (!current || currentJson !== f.spec) { current = makeSpec(f.spec); currentJson = f.spec; }
  return current;
}

// True when a page spec is available (false in Node and in legacy mode).
export function hasPageSpec() {
  return typeof window !== 'undefined' && !!(window.__FORGE__ && window.__FORGE__.spec);
}
