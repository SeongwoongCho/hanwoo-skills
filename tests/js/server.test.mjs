import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { resolvePath, startServer } from '../../skills/video-forge/engine/harness/server.mjs';

function tmpTree() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'vf-server-'));
  fs.mkdirSync(path.join(root, 'harness'));
  fs.mkdirSync(path.join(root, 'shared', 'sub'), { recursive: true });
  fs.writeFileSync(path.join(root, 'harness', 'page.html'), '<p>hi</p>');
  fs.writeFileSync(path.join(root, 'shared', 'sub', 'x.js'), 'export const x = 1;');
  fs.writeFileSync(path.join(root, 'secret.txt'), 'nope');
  fs.writeFileSync(path.join(root, 'spec.json'), '{"a":1}');
  return root;
}

function get(port, rawPath) {
  return new Promise((resolve, reject) => {
    http.get({ host: '127.0.0.1', port, path: rawPath }, (res) => {
      let body = '';
      res.on('data', (d) => { body += d; });
      res.on('end', () => resolve({ status: res.statusCode, headers: res.headers, body }));
    }).on('error', reject);
  });
}

test('resolvePath maps prefixes and single files, longest prefix first', () => {
  const routes = { '/a/': '/srv/a', '/a/b/': '/srv/other' };
  assert.equal(resolvePath('/a/x.js', { routes }), path.resolve('/srv/a/x.js'));
  assert.equal(resolvePath('/a/b/y.js', { routes }), path.resolve('/srv/other/y.js'));
  assert.equal(resolvePath('/in/spec.json', { files: { '/in/spec.json': '/data/f.json' } }), path.resolve('/data/f.json'));
  assert.equal(resolvePath('/a/x.js?v=1', { routes }), path.resolve('/srv/a/x.js'));
  assert.equal(resolvePath('/nowhere/x.js', { routes }), null);
});

test('resolvePath refuses to leave the folder', () => {
  const routes = { '/a/': '/srv/a' };
  assert.equal(resolvePath('/a/../secret', { routes }), null);
  assert.equal(resolvePath('/a/%2e%2e/secret', { routes }), null);
  assert.equal(resolvePath('/a/sub/../../secret', { routes }), null);
  assert.equal(resolvePath('/a/%00x', { routes }), null);
  assert.equal(resolvePath('/a/%E0%A4%A', { routes }), null);
});

test('server answers files with no-cache headers and reports misses', async () => {
  const root = tmpTree();
  const misses = [];
  const srv = await startServer({
    routes: { '/harness/': path.join(root, 'harness'), '/shared/': path.join(root, 'shared') },
    files: { '/in/spec.json': path.join(root, 'spec.json') },
    onMiss: (p, s) => misses.push([p, s]),
  });
  try {
    const page = await get(srv.port, '/harness/page.html');
    assert.equal(page.status, 200);
    assert.equal(page.body, '<p>hi</p>');
    assert.match(page.headers['content-type'], /text\/html/);
    assert.match(page.headers['cache-control'], /no-store/);
    const js = await get(srv.port, '/shared/sub/x.js');
    assert.equal(js.status, 200);
    assert.match(js.headers['content-type'], /javascript/);
    assert.equal((await get(srv.port, '/in/spec.json')).body, '{"a":1}');
    assert.equal((await get(srv.port, '/harness/missing.js')).status, 404);
    assert.equal((await get(srv.port, '/harness/%2e%2e/secret.txt')).status, 403);
    assert.equal((await get(srv.port, '/harness/../secret.txt')).status, 403);
    assert.equal((await get(srv.port, '/secret.txt')).status, 403);
    assert.equal((await get(srv.port, '/favicon.ico')).status, 204);
    assert.deepEqual(misses.map((m) => m[1]), [404, 403, 403, 403]);
  } finally {
    await srv.close();
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('a symbolic link inside a served folder may not lead out of it', async () => {
  const root = tmpTree();
  fs.symlinkSync(path.join(root, 'secret.txt'), path.join(root, 'harness', 'out.txt'));
  fs.symlinkSync(root, path.join(root, 'harness', 'up'));
  fs.symlinkSync(path.join(root, 'harness', 'page.html'), path.join(root, 'harness', 'same.html'));
  const misses = [];
  const srv = await startServer({ routes: { '/harness/': path.join(root, 'harness') }, onMiss: (p, s) => misses.push([p, s]) });
  try {
    assert.equal((await get(srv.port, '/harness/out.txt')).status, 404);
    assert.equal((await get(srv.port, '/harness/up/secret.txt')).status, 404);
    const same = await get(srv.port, '/harness/same.html');
    assert.equal(same.status, 200);
    assert.equal(same.body, '<p>hi</p>');
    assert.deepEqual(misses, [['/harness/out.txt', 404], ['/harness/up/secret.txt', 404]]);
  } finally {
    await srv.close();
    fs.rmSync(root, { recursive: true, force: true });
  }
});
