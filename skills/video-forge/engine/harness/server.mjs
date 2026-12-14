// Static file server for the render page: URL prefixes map to folders, single URLs map to files.
// Bound to 127.0.0.1 on a free port, never serves outside its folders, never lets the page cache.
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';

export const MIME = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8', '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml',
  '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.gif': 'image/gif',
  '.ttf': 'font/ttf', '.otf': 'font/otf', '.woff': 'font/woff', '.woff2': 'font/woff2',
  '.wasm': 'application/wasm', '.glb': 'model/gltf-binary', '.gltf': 'model/gltf+json',
  '.mp3': 'audio/mpeg', '.wav': 'audio/wav', '.txt': 'text/plain; charset=utf-8',
};

// Pure: map a request path to a file path, or null (no route, or an escape out of the folder).
// routes: { '/harness/': '/abs/dir', ... } (prefixes end with '/'); files: { '/in/spec.json': '/abs/file' }.
export function resolvePath(urlPath, opts = {}) {
  const m = matchPath(urlPath, opts);
  return m && m.full;
}

// { full, root } for a request path (root is null for a single-file URL), or null.
function matchPath(urlPath, { routes = {}, files = {} } = {}) {
  let p;
  try { p = decodeURIComponent(String(urlPath).split(/[?#]/)[0]); } catch { return null; }
  if (p.includes('\0')) return null;
  if (Object.prototype.hasOwnProperty.call(files, p)) return { full: path.resolve(files[p]), root: null };
  const prefixes = Object.keys(routes).sort((a, b) => b.length - a.length);
  for (const prefix of prefixes) {
    if (!p.startsWith(prefix)) continue;
    const root = path.resolve(routes[prefix]);
    const rel = p.slice(prefix.length);
    const full = path.resolve(root, '.' + path.posix.sep + rel);
    if (full !== root && !full.startsWith(root + path.sep)) return null;
    return { full, root };
  }
  return null;
}

// The file a request may read: the real path (symbolic links followed) must still be inside the real
// folder of its route; a link that points out of the folder is treated as a missing file. null when not.
export function realFile(urlPath, opts = {}) {
  const m = matchPath(urlPath, opts);
  if (!m) return null;
  let real;
  try { real = fs.realpathSync(m.full); } catch { return null; }
  if (m.root === null) return real;
  let root;
  try { root = fs.realpathSync(m.root); } catch { return null; }
  return real === root || real.startsWith(root + path.sep) ? real : null;
}

// Start the server. onMiss(urlPath, status) is called for every request that is not answered 200.
export function startServer({ routes = {}, files = {}, onMiss = () => {} } = {}) {
  const srv = http.createServer((req, res) => {
    const urlPath = (req.url || '/').split(/[?#]/)[0];
    const head = { 'Cache-Control': 'no-store, max-age=0', 'Pragma': 'no-cache', 'Expires': '0' };
    if (urlPath === '/favicon.ico') { res.writeHead(204, head); return res.end(); }
    if (req.method !== 'GET' && req.method !== 'HEAD') { res.writeHead(405, head); onMiss(urlPath, 405); return res.end(); }
    const file = resolvePath(urlPath, { routes, files });
    if (!file) { res.writeHead(403, head); onMiss(urlPath, 403); return res.end('forbidden'); }
    const real = realFile(urlPath, { routes, files });
    if (!real) { res.writeHead(404, head); onMiss(urlPath, 404); return res.end('not found'); }
    fs.readFile(real, (err, buf) => {
      if (err) { res.writeHead(404, head); onMiss(urlPath, 404); return res.end('not found'); }
      res.writeHead(200, { ...head, 'Content-Type': MIME[path.extname(file).toLowerCase()] || 'application/octet-stream' });
      res.end(req.method === 'HEAD' ? undefined : buf);
    });
  });
  return new Promise((resolve, reject) => {
    srv.once('error', reject);
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address();
      resolve({ port, origin: `http://127.0.0.1:${port}`, close: () => new Promise((r) => srv.close(() => r())) });
    });
  });
}
