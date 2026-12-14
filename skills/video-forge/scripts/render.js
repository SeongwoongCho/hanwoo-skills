#!/usr/bin/env node
// video-forge render harness CLI (Node 22+, no dependencies).
//   node render.js probe  [--json]
//   node render.js stills --spec F --timeline T --scene S --at 1,5,12 --out DIR [--scale 0.5] [--png]
//   node render.js video  --spec F --timeline T --scene S --out V.mp4 [--scale 0.5] [--from s --to s]
//   node render.js hash   --spec F --timeline T --scene S --out frames.sha256 [--from s --to s] [--frames-dir DIR]
//   node render.js g3     --spec F --timeline T --scene S --out DIR [--from s --to s]
// Legacy (hand runtime, no spec): --legacy-runtime DIR --canvas 1080x1920@30 instead of --spec.
// Other options: --engine-dir DIR (default ../engine), --no-antialias (three3d WebGL),
//   --timeout S (time limit of each step: page load + window.ready default 120 s, one frame default 30 s),
//   --first-frame check|warn (default check; warn lets a scene whose first frame is near empty through with a
//   console.warn and records the scenes in render.json beside the output: for regression runs of old hand scene code).
// The page may load only what the harness serves (127.0.0.1); any other URL is blocked and is a page error.
// Exit codes: 0 ok, 1 G3 mismatch, page error or time-out, 2 bad input, 3 environment (no browser or ffmpeg,
// browser does not start, DevTools connection fails), 4 internal error. INT/TERM/HUP close the browser,
// remove its temporary profile folder and exit 130/143/129. VIDEO_FORGE_DEBUG=1 prints the browser pid and
// profile folder on stderr.
'use strict';
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { spawn, spawnSync } = require('child_process');
const { pathToFileURL } = require('url');

class Exit extends Error { constructor(code, msg) { super(msg); this.code = code; } }

const USAGE = `usage: render.js <command> [options]
  probe  [--json]
  stills --spec F --timeline T --scene S --at 1,5,12 --out DIR [--scale 0.5] [--png]
  video  --spec F --timeline T --scene S --out V.mp4 [--scale 0.5] [--from s --to s]
  hash   --spec F --timeline T --scene S --out frames.sha256 [--from s --to s] [--frames-dir DIR]
  g3     --spec F --timeline T --scene S --out DIR [--from s --to s]
  legacy runtime: --legacy-runtime DIR --canvas WxH@fps instead of --spec
  any command: --engine-dir DIR; render commands: --no-antialias, --timeout S (default 120 s to get ready, 30 s a frame),
    --first-frame check|warn (default check; warn: an empty first frame is recorded in render.json, not refused)
exit: 0 ok, 1 G3 mismatch / page error / time-out, 2 bad input, 3 environment (browser, ffmpeg), 4 internal error`;
const FLAGS = new Set(['--json', '--png', '--no-antialias']);

// Options each command accepts; anything else is a typo and exit 2.
const JOB = ['spec', 'timeline', 'scene', 'scale', 'legacy-runtime', 'canvas', 'engine-dir', 'no-antialias', 'timeout', 'first-frame'];
const ALLOWED = {
  probe: ['json', 'engine-dir'],
  stills: [...JOB, 'at', 'out', 'png'],
  video: [...JOB, 'out', 'from', 'to'],
  hash: [...JOB, 'out', 'from', 'to', 'frames-dir'],
  g3: [...JOB, 'out', 'from', 'to'],
};

function parseArgs(argv) {
  const cmd = argv[0];
  const o = {};
  for (let i = 1; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--help' || a === '-h') { o.help = true; continue; }
    if (!a.startsWith('--')) throw new Exit(2, `unexpected argument: ${a}`);
    if (FLAGS.has(a)) { o[a.slice(2)] = true; continue; }
    if (i + 1 >= argv.length) throw new Exit(2, `${a} needs a value`);
    o[a.slice(2)] = argv[++i];
  }
  return { cmd, o };
}

function checkOptions(cmd, o) {
  const ok = new Set(ALLOWED[cmd]);
  const bad = Object.keys(o).filter((k) => !ok.has(k));
  if (bad.length) throw new Exit(2, `${cmd}: unknown option ${bad.map((k) => '--' + k).join(', ')} (known: ${[...ok].map((k) => '--' + k).join(' ')})`);
}

// ---- clean-up on signals and exit -----------------------------------------------------------
let BROWSER = null;                          // harness/browser.mjs once loaded (it tracks live browsers)
const SIGNALS = { SIGINT: 130, SIGTERM: 143, SIGHUP: 129 };
let stopping = false;
for (const [sig, code] of Object.entries(SIGNALS)) {
  process.on(sig, () => {
    if (stopping) return;
    stopping = true;
    process.stderr.write(`stopped by ${sig}: closing the browser\n`);
    const quit = () => process.exit(code);
    const hard = setTimeout(quit, 5000);
    Promise.resolve(BROWSER && BROWSER.closeAll()).catch(() => {}).then(() => { clearTimeout(hard); quit(); });
  });
}
process.on('exit', () => { if (BROWSER) BROWSER.killAllSync(); });

const FIX_BROWSER = 'fix: run `node render.js probe` to see what fails; point VIDEO_FORGE_CHROMIUM at a working Chrome or Chromium, ' +
  'or run `npx playwright install chromium-headless-shell` (on Linux also `npx playwright install-deps chromium`)';

// Start the browser and connect to it; failures here are the environment (exit 3).
async function startBrowser(B, found, CDP) {
  let br;
  try { br = await B.launch(found.path); } catch (e) {
    throw new Exit(3, `browser ${found.path} did not start: ${e.message.trim()}\n${FIX_BROWSER}`);
  }
  if (process.env.VIDEO_FORGE_DEBUG === '1') process.stderr.write(`debug: browser pid=${br.pid} user-data-dir=${br.userDataDir}\n`);
  try { return { br, cdp: await CDP.connect(br.wsUrl) }; } catch (e) {
    await br.close();
    throw new Exit(3, `cannot connect to the browser's DevTools (${e.message})\n${FIX_BROWSER}`);
  }
}

// Run a page step; a time-out or a crash stops the job with exit 1 and says what was waited for.
async function step(what, fn) {
  try { return await fn(); } catch (e) {
    if (e instanceof Exit) throw e;
    if (e && e.name === 'TimeoutError' || /timed out/.test(e && e.message)) {
      throw new Exit(1, `timed out: ${what} (${e.message}); the scene may never settle, or raise --timeout`);
    }
    throw new Exit(1, `${what} failed: ${e && e.message}`);
  }
}

async function load(rel) { return import(pathToFileURL(path.join(ENGINE, rel)).href); }
// engine folder: VIDEO_FORGE_ENGINE_DIR, then ../engine (this repository), then ../runtime (a compiled format skill)
let ENGINE = process.env.VIDEO_FORGE_ENGINE_DIR
  || ['engine', 'runtime'].map((n) => path.resolve(__dirname, '..', n)).find((d) => fs.existsSync(d))
  || path.resolve(__dirname, '..', 'engine');

function readJSON(file, what) {
  try { return JSON.parse(fs.readFileSync(file, 'utf8')); } catch (e) { throw new Exit(2, `cannot read ${what} ${file}: ${e.message}`); }
}
function needFile(o, key) {
  if (!o[key]) throw new Exit(2, `--${key} is required`);
  const p = path.resolve(o[key]);
  if (!fs.existsSync(p)) throw new Exit(2, `--${key}: no such file: ${o[key]}`);
  return p;
}
function num(o, key, def) {
  if (o[key] === undefined) return def;
  const v = Number(o[key]);
  if (!Number.isFinite(v) || v < 0) throw new Exit(2, `--${key} must be a non-negative number`);
  return v;
}

// Everything a render job needs, checked before the browser starts.
async function jobConfig(o, TL) {
  const scene = needFile(o, 'scene');
  const timelinePath = needFile(o, 'timeline');
  const timeline = readJSON(timelinePath, 'timeline');
  const scale = num(o, 'scale', 1);
  if (!(scale > 0)) throw new Exit(2, '--scale must be > 0');
  let canvas, family, specPath = null, legacyDir = null;
  if (o['legacy-runtime']) {
    legacyDir = path.resolve(o['legacy-runtime']);
    if (!fs.existsSync(legacyDir) || !fs.statSync(legacyDir).isDirectory()) throw new Exit(2, `--legacy-runtime: no such folder: ${o['legacy-runtime']}`);
    canvas = TL.parseCanvas(o.canvas);
    if (!canvas) throw new Exit(2, '--legacy-runtime needs --canvas WxH@fps, e.g. 1080x1920@30');
    family = 'legacy';
  } else {
    specPath = needFile(o, 'spec');
    const spec = readJSON(specPath, 'spec');
    const c = (spec.meta && spec.meta.canvas) || {};
    canvas = { w: c.w, h: c.h, fps: c.fps };
    if (![canvas.w, canvas.h, canvas.fps].every((x) => typeof x === 'number' && x > 0)) throw new Exit(2, `${o.spec}: meta.canvas.{w,h,fps} must be positive numbers`);
    family = spec.meta && spec.meta.engine && spec.meta.engine.family;
    if (family !== 'flat2d' && family !== 'three3d') throw new Exit(2, `${o.spec}: meta.engine.family must be flat2d or three3d`);
  }
  const duration = TL.timelineDuration(timeline);
  const from = o.from === undefined ? null : num(o, 'from');
  const to = o.to === undefined ? null : num(o, 'to');
  const limit = o.timeout === undefined ? null : num(o, 'timeout');
  if (limit !== null && !(limit > 0)) throw new Exit(2, '--timeout must be > 0 seconds');
  const timeouts = { readyMs: (limit || 120) * 1000, frameMs: (limit || 30) * 1000 };
  const firstFrame = o['first-frame'] === undefined ? 'check' : o['first-frame'];
  if (firstFrame !== 'check' && firstFrame !== 'warn') throw new Exit(2, '--first-frame must be check or warn');
  return { scene, timelinePath, timeline, specPath, legacyDir, canvas, family, scale, duration, from, to, antialias: !o['no-antialias'], timeouts, firstFrame };
}

async function findBrowserOrExit() {
  const B = await load('harness/browser.mjs');
  BROWSER = B;
  const found = B.findBrowserHere(process.env);
  if (!found) throw new Exit(3, B.HOW_TO_GET);
  if (process.env.VIDEO_FORGE_CHROMIUM && found.source !== 'env')
    process.stderr.write(`warning: VIDEO_FORGE_CHROMIUM=${process.env.VIDEO_FORGE_CHROMIUM} not found, using ${found.path}\n`);
  return { B, found };
}

// Start server + browser + page, load the job, wait for window.ready.
async function openSession(cfg) {
  const { B, found } = await findBrowserOrExit();
  const { startServer } = await load('harness/server.mjs');
  const { CDP, Page, withTimeout } = await load('harness/cdp.mjs');
  const errors = [];
  const seen = new Set();
  const addError = (msg) => { if (!seen.has(msg)) { seen.add(msg); errors.push(msg); } };

  const routes = {
    '/harness/': path.join(ENGINE, 'harness'), '/shared/': path.join(ENGINE, 'shared'),
    '/fonts/': path.join(ENGINE, 'fonts'), '/vendor/': path.join(ENGINE, 'vendor'),
    '/runtime/': cfg.legacyDir || path.join(ENGINE, cfg.family), '/job/': path.dirname(cfg.scene),
  };
  // the hand runtime's stage.js asks for its font at this URL; it is only an alias of engine/fonts
  if (cfg.legacyDir) routes['/pipeline/compositor/fonts/'] = path.join(ENGINE, 'fonts');
  const files = { '/in/timeline.json': cfg.timelinePath };
  if (cfg.specPath) files['/in/spec.json'] = cfg.specPath;
  const server = await startServer({ routes, files, onMiss: (p, s) => addError(`HTTP ${s} ${p}`) });

  let browser = null, cdp = null;
  const close = async () => {
    if (cdp) cdp.close();
    if (browser) await browser.close();
    await server.close();
  };
  try {
    ({ br: browser, cdp } = await startBrowser(B, found, CDP));
    cdp.timeoutMs = cfg.timeouts.frameMs;
    // target events (Target.targetCrashed among them) reach cdp, which fails every waiting call on a crash
    await step('opening the page', () => cdp.send('Target.setDiscoverTargets', { discover: true }));
    const page = await step('opening the page', () => Page.open(cdp));
    // Block every request that is not for the harness server (data:, blob: and about: never reach Fetch).
    const own = server.origin + '/';
    page.on('Fetch.requestPaused', ({ requestId, request }) => {
      if (request.url.startsWith(own)) { page.send('Fetch.continueRequest', { requestId }).catch(() => {}); return; }
      addError(`blocked network request to ${request.url} (a scene may only load files the harness serves)`);
      page.send('Fetch.failRequest', { requestId, errorReason: 'BlockedByClient' }).catch(() => {});
    });
    await step('opening the page', () => page.send('Fetch.enable', { patterns: [{ urlPattern: '*' }] }));
    await step('opening the page', () => page.send('Inspector.enable'));
    page.on('Runtime.exceptionThrown', ({ exceptionDetails: d }) =>
      addError('exception: ' + ((d.exception && d.exception.description) || d.text)));
    page.on('Runtime.consoleAPICalled', ({ type, args }) => {
      if (type === 'error' || type === 'assert') addError('console.error: ' + args.map((a) => (a.value !== undefined ? a.value : a.description)).join(' '));
    });
    page.on('Log.entryAdded', ({ entry }) => { if (entry.level === 'error') addError(`${entry.source}: ${entry.text}${entry.url ? ' ' + entry.url : ''}`); });
    await step('opening the page', async () => {
      await page.send('Page.enable');
      await page.send('Runtime.enable');
      await page.send('Log.enable');
      await page.send('Emulation.setDeviceMetricsOverride', { width: cfg.canvas.w, height: cfg.canvas.h, deviceScaleFactor: cfg.scale, mobile: false });
    });
    const q = new URLSearchParams({ mode: cfg.legacyDir ? 'legacy' : 'spec', scene: '/job/' + path.basename(cfg.scene), aa: cfg.antialias ? '1' : '0' });
    if (cfg.legacyDir) { q.set('w', cfg.canvas.w); q.set('h', cfg.canvas.h); q.set('fps', cfg.canvas.fps); }
    if (cfg.firstFrame === 'warn') q.set('ff', 'warn');
    const { readyMs, frameMs } = cfg.timeouts;
    await step('loading the page and waiting for window.ready', () => withTimeout((async () => {
      const loaded = page.once('Page.loadEventFired');
      await page.send('Page.navigate', { url: `${server.origin}/harness/page.html?${q}` }, { timeoutMs: readyMs });
      await loaded;
      try { await page.evaluate('window.ready.then(() => true)', { timeoutMs: readyMs }); } catch (e) {
        if (/timed out|crashed/.test(e.message)) throw e;
        addError('page did not get ready: ' + e.message);
      }
    })(), readyMs, 'page load and window.ready'));
    const session = { page, errors, close, browser: found, frameMs };
    checkErrors(session);
    if (cfg.firstFrame === 'warn') await recordFirstFrame(session);
    return session;
  } catch (e) {
    await close();
    throw e;
  }
}

// --first-frame warn: the scenes the stage let through, on stderr and in render.json beside the output
// (inside the output folder for stills and g3, next to the output file otherwise), with the command line.
async function recordFirstFrame(session) {
  const issues = await session.page.evaluate('JSON.stringify(window.__vfFirstFrameAllowed || [])').then(JSON.parse);
  process.stderr.write(`first-frame warn: ${issues.length} scene(s) let through${issues.length ? ': ' + issues.join(' | ') : ''}\n`);
  const argv = process.argv.slice(2);
  const i = argv.indexOf('--out');
  if (i < 0 || i + 1 >= argv.length) return;
  const out = path.resolve(argv[i + 1]);
  const dir = ['stills', 'g3'].includes(argv[0]) ? out : path.dirname(out);
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, 'render.json'), JSON.stringify({ argv, first_frame: { mode: 'warn', issues } }, null, 2) + '\n');
}

function checkErrors(session) {
  if (!session.errors.length) return;
  for (const e of session.errors) process.stderr.write(`page error: ${e}\n`);
  throw new Exit(1, `stopped: ${session.errors.length} page error(s)`);
}

async function frameAt(session, t) {
  const timeoutMs = session.frameMs;
  try { await session.page.evaluate(`window.setFrame(${JSON.stringify(t)})`, { timeoutMs }); } catch (e) {
    if (/timed out|crashed|connection closed/.test(e.message)) await step(`setFrame(${t})`, () => Promise.reject(e));
    session.errors.push(`setFrame(${t}) failed: ${e.message}`);
  }
  // let late CDP events (console, exceptions) for this frame arrive before judging it
  await step(`the page after setFrame(${t})`, () => session.page.evaluate('0', { timeoutMs }));
  checkErrors(session);
}

function shot(session, t, opts) {
  return step(`capturing the frame at ${t} s`, () => session.page.screenshot({ ...opts, timeoutMs: session.frameMs }));
}

function progress(f, i, n, t0) {
  if (i % 150 === 0) process.stdout.write(`frame ${f} (${i}/${n})  ${((Date.now() - t0) / 1000).toFixed(0)}s\n`);
}
function done(n, t0) {
  const s = (Date.now() - t0) / 1000;
  process.stdout.write(`done ${n} frames in ${s.toFixed(1)}s (${(n / Math.max(s, 1e-6)).toFixed(1)} fps)\n`);
}

// Render frames [f0, f1) and hash each PNG; returns lines "<frame> <sha256>".
async function hashRun(cfg, TL, framesDir) {
  const { fps } = cfg.canvas;
  const [f0, f1] = TL.frameRange(cfg.duration, fps, cfg.from, cfg.to);
  if (f1 <= f0) throw new Exit(2, 'no frames in the requested range');
  const session = await openSession(cfg);
  const lines = [];
  try {
    if (framesDir) fs.mkdirSync(framesDir, { recursive: true });
    const t0 = Date.now();
    for (let f = f0; f < f1; f++) {
      progress(f, f - f0, f1 - f0, t0);
      await frameAt(session, f / fps);
      const png = await shot(session, f / fps, { format: 'png' });
      if (framesDir) fs.writeFileSync(path.join(framesDir, `f${String(f).padStart(5, '0')}.png`), png);
      lines.push(`${f} ${crypto.createHash('sha256').update(png).digest('hex')}`);
    }
    done(f1 - f0, t0);
  } finally { await session.close(); }
  return lines;
}

function canvasLabel(cfg) { return `${cfg.canvas.w}x${cfg.canvas.h}@${cfg.canvas.fps}${cfg.scale !== 1 ? ` scale=${cfg.scale}` : ''}`; }

const COMMANDS = {
  async probe(o) {
    const { B, found } = await findBrowserOrExit();
    const { CDP, Page } = await load('harness/cdp.mjs');
    const { br, cdp } = await startBrowser(B, found, CDP);
    const out = { node: process.version, browser: { path: found.path, source: found.source } };
    try {
      const v = await cdp.send('Browser.getVersion');
      Object.assign(out.browser, { product: v.product, revision: v.revision, protocol: v.protocolVersion });
      const page = await Page.open(cdp);
      out.webgl = await page.evaluate(`(() => {
        const c = document.createElement('canvas');
        const gl = c.getContext('webgl2') || c.getContext('webgl');
        if (!gl) return { enabled: false };
        const ext = gl.getExtension('WEBGL_debug_renderer_info');
        return { enabled: true, version: gl.getParameter(gl.VERSION),
          vendor: ext ? gl.getParameter(ext.UNMASKED_VENDOR_WEBGL) : gl.getParameter(gl.VENDOR),
          renderer: ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER) };
      })()`);
    } finally { if (cdp) cdp.close(); await br.close(); }
    const ff = spawnSync('ffmpeg', ['-hide_banner', '-version'], { encoding: 'utf8' });
    out.ffmpeg = ff.status === 0 ? ff.stdout.split('\n')[0] : null;
    if (o.json) process.stdout.write(JSON.stringify(out, null, 2) + '\n');
    else {
      process.stdout.write(`node     ${out.node}\nbrowser  ${out.browser.product} (${out.browser.source}) ${out.browser.path}\n`);
      process.stdout.write(`webgl    ${out.webgl.enabled ? `${out.webgl.version} | ${out.webgl.renderer}` : 'NOT AVAILABLE'}\n`);
      process.stdout.write(`ffmpeg   ${out.ffmpeg || 'not found'}\n`);
    }
  },

  async stills(o, TL) {
    const cfg = await jobConfig(o, TL);
    const times = TL.parseTimes(o.at);
    if (!times) throw new Exit(2, '--at needs a comma list of seconds, e.g. 1,5,12');
    if (!o.out) throw new Exit(2, '--out DIR is required');
    const outDir = path.resolve(o.out);
    fs.mkdirSync(outDir, { recursive: true });
    const session = await openSession(cfg);
    try {
      for (const t of times) {
        await frameAt(session, t);
        const ext = o.png ? 'png' : 'jpg';
        const buf = await shot(session, t, o.png ? { format: 'png' } : { format: 'jpeg', quality: 93 });
        const file = path.join(outDir, `t${t.toFixed(2).padStart(6, '0')}.${ext}`);
        fs.writeFileSync(file, buf);
        process.stdout.write(`${file}\n`);
      }
    } finally { await session.close(); }
  },

  async video(o, TL) {
    const cfg = await jobConfig(o, TL);
    if (!o.out) throw new Exit(2, '--out V.mp4 is required');
    if (spawnSync('ffmpeg', ['-hide_banner', '-version']).status !== 0) throw new Exit(3, 'ffmpeg not found: install ffmpeg and put it on PATH');
    const { fps } = cfg.canvas;
    const [f0, f1] = TL.frameRange(cfg.duration, fps, cfg.from, cfg.to);
    if (f1 <= f0) throw new Exit(2, 'no frames in the requested range');
    const out = path.resolve(o.out);
    fs.mkdirSync(path.dirname(out), { recursive: true });
    const session = await openSession(cfg);
    const w = Math.round(cfg.canvas.w * cfg.scale), h = Math.round(cfg.canvas.h * cfg.scale);
    const even = w % 2 || h % 2 ? ['-vf', 'scale=trunc(iw/2)*2:trunc(ih/2)*2'] : [];
    const ff = spawn('ffmpeg', ['-v', 'error', '-y', '-f', 'image2pipe', '-c:v', 'mjpeg', '-r', String(fps), '-i', '-',
      ...even, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p', '-r', String(fps), out],
    { stdio: ['pipe', 'inherit', 'inherit'] });
    const ffDone = new Promise((r) => ff.on('close', r));
    try {
      const t0 = Date.now();
      for (let f = f0; f < f1; f++) {
        progress(f, f - f0, f1 - f0, t0);
        await frameAt(session, f / fps);
        const buf = await shot(session, f / fps, { format: 'jpeg', quality: 93 });
        if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once('drain', r));
      }
      ff.stdin.end();
      const code = await ffDone;
      if (code !== 0) throw new Exit(1, `ffmpeg failed (${code})`);
      done(f1 - f0, t0);
      process.stdout.write(`${out}\n`);
    } catch (e) {
      ff.stdin.destroy();
      ff.kill();
      throw e;
    } finally { await session.close(); }
  },

  async hash(o, TL) {
    const cfg = await jobConfig(o, TL);
    if (!o.out) throw new Exit(2, '--out frames.sha256 is required');
    const lines = await hashRun(cfg, TL, o['frames-dir'] ? path.resolve(o['frames-dir']) : null);
    const out = path.resolve(o.out);
    fs.mkdirSync(path.dirname(out), { recursive: true });
    fs.writeFileSync(out, lines.join('\n') + '\n');
    process.stdout.write(`${out}\n`);
  },

  async g3(o, TL) {
    const cfg = await jobConfig(o, TL);
    if (!o.out) throw new Exit(2, '--out DIR is required');
    const dir = path.resolve(o.out);
    fs.mkdirSync(dir, { recursive: true });
    const runs = [];
    for (const k of [1, 2]) {
      process.stdout.write(`run ${k} (fresh browser)\n`);
      const lines = await hashRun(cfg, TL, null);
      fs.writeFileSync(path.join(dir, `run${k}.sha256`), lines.join('\n') + '\n');
      runs.push(lines);
    }
    const bad = runs[0].filter((l, i) => l !== runs[1][i]);
    const head = `family=${cfg.family} canvas=${canvasLabel(cfg)} frames=${runs[0].length} mismatched=${bad.length}`;
    if (bad.length) {
      const line = `G3 FAIL ${head} first=${bad[0].split(' ')[0]}`;
      fs.writeFileSync(path.join(dir, 'g3.txt'), line + '\n');
      throw new Exit(1, line);
    }
    const line = `G3 PASS ${head}`;
    fs.writeFileSync(path.join(dir, 'g3.txt'), line + '\n');
    process.stdout.write(line + '\n');
  },
};

async function main() {
  const { cmd, o } = parseArgs(process.argv.slice(2));
  if (cmd === '--help' || cmd === '-h' || cmd === 'help' || (o.help && COMMANDS[cmd])) { process.stdout.write(USAGE + '\n'); return; }
  if (!COMMANDS[cmd]) throw new Exit(2, USAGE);
  delete o.help;
  checkOptions(cmd, o);
  if (o['engine-dir']) ENGINE = path.resolve(o['engine-dir']);
  const TL = await load('shared/timeline.js');
  await COMMANDS[cmd](o, TL);
}

// once a signal is being handled, the signal handler decides the exit code (the job fails as its browser closes)
main().then(() => { if (!stopping) process.exit(0); }, (e) => {
  if (stopping) return;
  if (e instanceof Exit) {
    (e.code === 1 && e.message.startsWith('G3 FAIL') ? process.stdout : process.stderr).write(e.message + '\n');
    process.exit(e.code);
  }
  process.stderr.write(`internal error: ${(e && e.stack) || e}\n`);
  process.exit(4);
});
