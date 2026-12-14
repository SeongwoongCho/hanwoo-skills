#!/usr/bin/env node
// video-forge render harness CLI (Node 22+, no dependencies).
//   node render.js probe  [--json]
//   node render.js stills --spec F --timeline T --scene S --at 1,5,12 --out DIR [--scale 0.5] [--png]
//   node render.js video  --spec F --timeline T --scene S --out V.mp4 [--scale 0.5] [--from s --to s]
//   node render.js hash   --spec F --timeline T --scene S --out frames.sha256 [--from s --to s] [--frames-dir DIR]
//   node render.js g3     --spec F --timeline T --scene S --out DIR [--from s --to s]
// Legacy (hand runtime, no spec): --legacy-runtime DIR --canvas 1080x1920@30 instead of --spec.
// Other options: --engine-dir DIR (default ../engine), --no-antialias (three3d WebGL).
// Exit codes: 0 ok, 1 G3 mismatch or page errors, 2 bad input, 3 missing browser or ffmpeg.
'use strict';
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { spawn, spawnSync } = require('child_process');
const { pathToFileURL } = require('url');

class Exit extends Error { constructor(code, msg) { super(msg); this.code = code; } }

const USAGE = 'usage: render.js probe|stills|video|hash|g3 [options]  (see the header of scripts/render.js)';
const FLAGS = new Set(['--json', '--png', '--no-antialias']);

function parseArgs(argv) {
  const cmd = argv[0];
  const o = {};
  for (let i = 1; i < argv.length; i++) {
    const a = argv[i];
    if (!a.startsWith('--')) throw new Exit(2, `unexpected argument: ${a}`);
    if (FLAGS.has(a)) { o[a.slice(2)] = true; continue; }
    if (i + 1 >= argv.length) throw new Exit(2, `${a} needs a value`);
    o[a.slice(2)] = argv[++i];
  }
  return { cmd, o };
}

async function load(rel) { return import(pathToFileURL(path.join(ENGINE, rel)).href); }
let ENGINE = path.resolve(__dirname, '..', 'engine');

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
  return { scene, timelinePath, timeline, specPath, legacyDir, canvas, family, scale, duration, from, to, antialias: !o['no-antialias'] };
}

async function findBrowserOrExit() {
  const B = await load('harness/browser.mjs');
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
  const { CDP, Page } = await load('harness/cdp.mjs');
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
    browser = await B.launch(found.path);
    cdp = await CDP.connect(browser.wsUrl);
    const page = await Page.open(cdp);
    page.on('Runtime.exceptionThrown', ({ exceptionDetails: d }) =>
      addError('exception: ' + ((d.exception && d.exception.description) || d.text)));
    page.on('Runtime.consoleAPICalled', ({ type, args }) => {
      if (type === 'error' || type === 'assert') addError('console.error: ' + args.map((a) => (a.value !== undefined ? a.value : a.description)).join(' '));
    });
    page.on('Log.entryAdded', ({ entry }) => { if (entry.level === 'error') addError(`${entry.source}: ${entry.text}${entry.url ? ' ' + entry.url : ''}`); });
    await page.send('Page.enable');
    await page.send('Runtime.enable');
    await page.send('Log.enable');
    await page.send('Emulation.setDeviceMetricsOverride', { width: cfg.canvas.w, height: cfg.canvas.h, deviceScaleFactor: cfg.scale, mobile: false });
    const q = new URLSearchParams({ mode: cfg.legacyDir ? 'legacy' : 'spec', scene: '/job/' + path.basename(cfg.scene), aa: cfg.antialias ? '1' : '0' });
    if (cfg.legacyDir) { q.set('w', cfg.canvas.w); q.set('h', cfg.canvas.h); q.set('fps', cfg.canvas.fps); }
    const loaded = page.once('Page.loadEventFired');
    await page.send('Page.navigate', { url: `${server.origin}/harness/page.html?${q}` });
    await loaded;
    try { await page.evaluate('window.ready.then(() => true)'); } catch (e) { addError('page did not get ready: ' + e.message); }
    const session = { page, errors, close, browser: found };
    checkErrors(session);
    return session;
  } catch (e) {
    await close();
    throw e;
  }
}

function checkErrors(session) {
  if (!session.errors.length) return;
  for (const e of session.errors) process.stderr.write(`page error: ${e}\n`);
  throw new Exit(1, `stopped: ${session.errors.length} page error(s)`);
}

async function frameAt(session, t) {
  try { await session.page.evaluate(`window.setFrame(${JSON.stringify(t)})`); } catch (e) { session.errors.push(`setFrame(${t}) failed: ${e.message}`); }
  // let late CDP events (console, exceptions) for this frame arrive before judging it
  await session.page.evaluate('0');
  checkErrors(session);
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
      const png = await session.page.screenshot({ format: 'png' });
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
    const br = await B.launch(found.path);
    let cdp;
    const out = { node: process.version, browser: { path: found.path, source: found.source } };
    try {
      cdp = await CDP.connect(br.wsUrl);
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
        const buf = await session.page.screenshot(o.png ? { format: 'png' } : { format: 'jpeg', quality: 93 });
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
        const buf = await session.page.screenshot({ format: 'jpeg', quality: 93 });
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
  if (!COMMANDS[cmd]) throw new Exit(2, USAGE);
  if (o['engine-dir']) ENGINE = path.resolve(o['engine-dir']);
  const TL = await load('shared/timeline.js');
  await COMMANDS[cmd](o, TL);
}

main().then(() => process.exit(0), (e) => {
  if (e instanceof Exit) {
    (e.code === 1 && e.message.startsWith('G3 FAIL') ? process.stdout : process.stderr).write(e.message + '\n');
    process.exit(e.code);
  }
  process.stderr.write(`error: ${(e && e.stack) || e}\n`);
  process.exit(1);
});
