// Find a Chromium-family browser and start it with a DevTools endpoint.
// Search order: VIDEO_FORGE_CHROMIUM -> system Chrome/Chromium -> Playwright cache
// (headless shell first, highest build first). Nothing is ever downloaded.
// VIDEO_FORGE_NO_SEARCH=1 limits the search to VIDEO_FORGE_CHROMIUM (used by tests).
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

export const HOW_TO_GET =
  'no Chromium browser found: run `npx playwright install chromium-headless-shell`, install Google Chrome, ' +
  'or set VIDEO_FORGE_CHROMIUM=/path/to/chrome';

const SYSTEM_NAMES = ['google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'chrome'];

// Executable inside a Playwright cache entry, per platform; the first existing one wins.
const CACHE_LAYOUT = {
  linux: {
    shell: [['chrome-headless-shell-linux64', 'chrome-headless-shell'], ['chrome-linux', 'headless_shell']],
    full: [['chrome-linux64', 'chrome'], ['chrome-linux', 'chrome']],
  },
  darwin: {
    shell: [['chrome-headless-shell-mac-arm64', 'chrome-headless-shell'], ['chrome-headless-shell-mac-x64', 'chrome-headless-shell'],
      ['chrome-mac', 'headless_shell']],
    full: [['chrome-mac-arm64', 'Google Chrome for Testing.app', 'Contents', 'MacOS', 'Google Chrome for Testing'],
      ['chrome-mac-x64', 'Google Chrome for Testing.app', 'Contents', 'MacOS', 'Google Chrome for Testing'],
      ['chrome-mac', 'Chromium.app', 'Contents', 'MacOS', 'Chromium']],
  },
  win32: {
    shell: [['chrome-headless-shell-win64', 'chrome-headless-shell.exe'], ['chrome-win', 'headless_shell.exe']],
    full: [['chrome-win64', 'chrome.exe'], ['chrome-win', 'chrome.exe']],
  },
};

function joiner(platform) { return platform === 'win32' ? path.win32.join : path.posix.join; }

function cacheRoot({ platform, env, home }) {
  if (env.PLAYWRIGHT_BROWSERS_PATH) return env.PLAYWRIGHT_BROWSERS_PATH;
  const join = joiner(platform);
  if (platform === 'darwin') return join(home, 'Library', 'Caches', 'ms-playwright');
  if (platform === 'win32') return env.LOCALAPPDATA ? join(env.LOCALAPPDATA, 'ms-playwright') : null;
  return join(home, '.cache', 'ms-playwright');
}

function systemCandidates({ platform, env }) {
  const join = joiner(platform);
  const out = [];
  const sep = platform === 'win32' ? ';' : ':';
  const exe = platform === 'win32' ? '.exe' : '';
  for (const dir of (env.PATH || env.Path || '').split(sep).filter(Boolean))
    for (const n of SYSTEM_NAMES) out.push(join(dir, n + exe));
  if (platform === 'darwin') {
    out.push('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
      '/Applications/Chromium.app/Contents/MacOS/Chromium');
  }
  if (platform === 'win32') {
    for (const base of [env.PROGRAMFILES, env['PROGRAMFILES(X86)'], env.LOCALAPPDATA].filter(Boolean))
      out.push(join(base, 'Google', 'Chrome', 'Application', 'chrome.exe'), join(base, 'Chromium', 'Application', 'chrome.exe'));
  }
  return out;
}

// Pure: every candidate in search order. `listDir(dir)` returns entry names ([] when missing).
export function candidates({ env = {}, platform = 'linux', home = '/', listDir = () => [] } = {}) {
  const out = [];
  if (env.VIDEO_FORGE_CHROMIUM) out.push({ path: env.VIDEO_FORGE_CHROMIUM, source: 'env' });
  if (env.VIDEO_FORGE_NO_SEARCH === '1') return out;
  for (const p of systemCandidates({ platform, env })) out.push({ path: p, source: 'system' });
  const root = cacheRoot({ platform, env, home });
  const layout = CACHE_LAYOUT[platform] || CACHE_LAYOUT.linux;
  if (root) {
    const join = joiner(platform);
    const entries = listDir(root);
    for (const [prefix, kind] of [['chromium_headless_shell-', 'shell'], ['chromium-', 'full']]) {
      const builds = entries.filter((e) => e.startsWith(prefix) && /^\d+$/.test(e.slice(prefix.length)))
        .sort((a, b) => Number(b.slice(prefix.length)) - Number(a.slice(prefix.length)));
      for (const b of builds)
        for (const rel of layout[kind]) out.push({ path: join(root, b, ...rel), source: 'playwright-' + kind });
    }
  }
  return out;
}

// Pure: first candidate for which exists(path) is true, or null.
export function findBrowser(opts = {}) {
  const exists = opts.exists || (() => false);
  for (const c of candidates(opts)) if (exists(c.path)) return c;
  return null;
}

export function findBrowserHere(env = process.env) {
  return findBrowser({
    env, platform: process.platform, home: os.homedir(),
    listDir: (d) => { try { return fs.readdirSync(d); } catch { return []; } },
    exists: (p) => { try { return fs.statSync(p).isFile(); } catch { return false; } },
  });
}

export const GL_ARGS = ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'];

// --no-sandbox as Playwright does by default: many Linux hosts disable unprivileged user
// namespaces, and the harness only ever loads its own local pages.
export function launchArgs(userDataDir) {
  return [
    '--headless=new', '--remote-debugging-port=0', `--user-data-dir=${userDataDir}`, '--no-sandbox',
    ...GL_ARGS, '--disable-dev-shm-usage', '--no-first-run', '--no-default-browser-check', '--hide-scrollbars',
    '--mute-audio', '--disable-background-networking', '--disable-extensions', '--disable-sync',
    '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows',
    '--font-render-hinting=none', '--force-color-profile=srgb', '--disable-lcd-text', '--disable-features=Translate',
    // no name resolves except the harness server's 127.0.0.1 (render.js also blocks other URLs itself)
    '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
    'about:blank',
  ];
}

// Browsers started by this process and not closed yet: { proc, userDataDir }.
const LIVE = new Set();

// Synchronous last-resort clean-up for process 'exit': kill every browser still running and remove
// its user-data folder. Returns how many browsers it had to kill.
export function killAllSync() {
  let n = 0;
  for (const b of LIVE) {
    if (b.proc.exitCode === null && b.proc.signalCode === null) {
      try { b.proc.kill('SIGKILL'); n++; } catch { /* already gone */ }
    }
    try { fs.rmSync(b.userDataDir, { recursive: true, force: true }); } catch { /* best effort */ }
  }
  LIVE.clear();
  return n;
}

// Close every browser still open (TERM, then KILL after 3 s) and remove the folders.
export async function closeAll() {
  await Promise.all([...LIVE].map((b) => b.close()));
}

// Start the browser; resolves { proc, pid, userDataDir, wsUrl, close() } once DevTools is listening.
export function launch(exe, { timeoutMs = 30000 } = {}) {
  const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'video-forge-'));
  const proc = spawn(exe, launchArgs(userDataDir), { stdio: ['ignore', 'ignore', 'pipe'] });
  let closed = false;
  const entry = { proc, userDataDir, close: () => close() };
  LIVE.add(entry);
  const close = async () => {
    if (closed) return;
    closed = true;
    if (proc.exitCode === null) {
      const gone = new Promise((r) => proc.once('exit', r));
      proc.kill('SIGTERM');
      await Promise.race([gone, new Promise((r) => setTimeout(r, 3000))]);
      if (proc.exitCode === null) proc.kill('SIGKILL');
    }
    try { fs.rmSync(userDataDir, { recursive: true, force: true }); } catch { /* best effort */ }
    LIVE.delete(entry);
  };
  return new Promise((resolve, reject) => {
    let buf = '';
    const timer = setTimeout(() => { close(); reject(new Error('browser did not start in time:\n' + buf.slice(-2000))); }, timeoutMs);
    proc.on('error', (e) => { clearTimeout(timer); close(); reject(e); });
    proc.on('exit', (code) => { clearTimeout(timer); reject(new Error(`browser exited (${code}):\n${buf.slice(-2000)}`)); });
    proc.stderr.setEncoding('utf8');
    proc.stderr.on('data', (d) => {
      buf += d;
      const m = buf.match(/DevTools listening on (ws:\/\/\S+)/);
      if (m) { clearTimeout(timer); proc.stderr.removeAllListeners('data'); proc.stderr.resume(); resolve({ proc, pid: proc.pid, userDataDir, wsUrl: m[1], close }); }
    });
  });
}
