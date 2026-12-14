import test from 'node:test';
import assert from 'node:assert/strict';
import { candidates, findBrowser, HOW_TO_GET, launchArgs } from '../../skills/video-forge/engine/harness/browser.mjs';

const has = (...paths) => (p) => paths.includes(p);

const linuxCache = {
  '/h/.cache/ms-playwright': ['chromium-1100', 'chromium_headless_shell-1100', 'chromium_headless_shell-1234', 'chromium-1234', 'ffmpeg-1011', 'chromium_headless_shell-old'],
};
const listDir = (tree) => (d) => tree[d] || [];

test('the environment variable wins', () => {
  const r = findBrowser({
    env: { VIDEO_FORGE_CHROMIUM: '/opt/my/chrome', PATH: '/usr/bin' }, platform: 'linux', home: '/h',
    listDir: listDir(linuxCache), exists: has('/opt/my/chrome', '/usr/bin/google-chrome'),
  });
  assert.deepEqual(r, { path: '/opt/my/chrome', source: 'env' });
});

test('a missing env browser falls through to the system browser', () => {
  const r = findBrowser({
    env: { VIDEO_FORGE_CHROMIUM: '/nope', PATH: '/usr/local/bin:/usr/bin' }, platform: 'linux', home: '/h',
    listDir: listDir(linuxCache), exists: has('/usr/bin/chromium'),
  });
  assert.deepEqual(r, { path: '/usr/bin/chromium', source: 'system' });
});

test('system names are tried in order on each PATH entry', () => {
  const r = findBrowser({
    env: { PATH: '/a:/b' }, platform: 'linux', home: '/h',
    exists: has('/b/google-chrome', '/a/chromium-browser'),
  });
  assert.equal(r.path, '/a/chromium-browser');
});

test('the Playwright cache: headless shell first, highest build first', () => {
  const shell = '/h/.cache/ms-playwright/chromium_headless_shell-1234/chrome-headless-shell-linux64/chrome-headless-shell';
  const shellOld = '/h/.cache/ms-playwright/chromium_headless_shell-1100/chrome-headless-shell-linux64/chrome-headless-shell';
  const full = '/h/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome';
  const base = { env: { PATH: '/usr/bin' }, platform: 'linux', home: '/h', listDir: listDir(linuxCache) };
  assert.deepEqual(findBrowser({ ...base, exists: has(shell, shellOld, full) }), { path: shell, source: 'playwright-shell' });
  assert.equal(findBrowser({ ...base, exists: has(shellOld, full) }).path, shellOld);
  assert.deepEqual(findBrowser({ ...base, exists: has(full) }), { path: full, source: 'playwright-full' });
});

test('macOS and Windows places', () => {
  const mac = findBrowser({
    env: { PATH: '/usr/bin' }, platform: 'darwin', home: '/Users/u', listDir: () => [],
    exists: has('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'),
  });
  assert.equal(mac.source, 'system');
  const macCache = findBrowser({
    env: {}, platform: 'darwin', home: '/Users/u',
    listDir: listDir({ '/Users/u/Library/Caches/ms-playwright': ['chromium_headless_shell-1200'] }),
    exists: has('/Users/u/Library/Caches/ms-playwright/chromium_headless_shell-1200/chrome-headless-shell-mac-arm64/chrome-headless-shell'),
  });
  assert.equal(macCache.source, 'playwright-shell');
  const win = findBrowser({
    env: { LOCALAPPDATA: 'C:\\Users\\u\\AppData\\Local', PROGRAMFILES: 'C:\\Program Files' }, platform: 'win32', home: 'C:\\Users\\u',
    listDir: () => [], exists: has('C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'),
  });
  assert.equal(win.path, 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe');
  const winCache = findBrowser({
    env: { LOCALAPPDATA: 'C:\\L' }, platform: 'win32', home: 'C:\\Users\\u',
    listDir: listDir({ 'C:\\L\\ms-playwright': ['chromium_headless_shell-1300'] }),
    exists: has('C:\\L\\ms-playwright\\chromium_headless_shell-1300\\chrome-headless-shell-win64\\chrome-headless-shell.exe'),
  });
  assert.equal(winCache.source, 'playwright-shell');
});

test('VIDEO_FORGE_NO_SEARCH limits the search to the environment variable', () => {
  const opts = {
    env: { VIDEO_FORGE_CHROMIUM: '/nope', VIDEO_FORGE_NO_SEARCH: '1', PATH: '/usr/bin' }, platform: 'linux', home: '/h',
    listDir: listDir(linuxCache), exists: () => true,
  };
  assert.deepEqual(candidates(opts).map((c) => c.path), ['/nope']);
  assert.equal(findBrowser({ ...opts, exists: () => false }), null);
});

test('nothing found gives null and a one-line way to get a browser', () => {
  assert.equal(findBrowser({ env: { PATH: '/usr/bin' }, platform: 'linux', home: '/h', listDir: () => [], exists: () => false }), null);
  assert.ok(!HOW_TO_GET.includes('\n'));
  assert.match(HOW_TO_GET, /playwright install chromium-headless-shell/);
  assert.match(HOW_TO_GET, /VIDEO_FORGE_CHROMIUM/);
});

test('launch arguments ask for a free DevTools port and software WebGL', () => {
  const a = launchArgs('/tmp/x');
  assert.ok(a.includes('--remote-debugging-port=0'));
  assert.ok(a.includes('--user-data-dir=/tmp/x'));
  assert.ok(a.includes('--use-angle=swiftshader'));
});
