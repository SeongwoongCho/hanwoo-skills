#!/usr/bin/env node
// Drive a picker page (picker/page.html as round.py new writes it) in a headless browser.
//
//   node picker_drive.mjs <page/index.html> [--shot out.png] [--width 1280 --height 900] [--full]
//        [--answer '{"type":"pick","pick":"B","note":"..."}'] [--fake-db] [--out answer.json|line.txt]
//
// Serves the page folder on 127.0.0.1 (the same relative paths as an artifact upload), opens it, answers it with
// real clicks and typing when --answer is given, presses Save, then
//   local route:     prints the "VF-ANSWER {...}" line the page shows (and writes it to --out);
//   --fake-db:       window.claude = {use: async n => n === "db" ? fake : null} is put in before the page script runs;
//                    fake.doc(path).set(v) keeps v in window.__vfStore[path]; prints and writes {"path", "data"}.
// --shot saves a PNG of the viewport (--full: the whole page). Any page error or any request that is not for the
// local server fails the run: the page must load nothing from outside.
// Answer fields: type pick|rank|mix|none|as_is, pick "B", rank ["B","A","C"], mix [{"from":"A","what":"..."}], note.
// Exit codes: 0 done, 1 the page failed, 2 bad arguments, 3 the browser cannot start.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ENGINE = process.env.VIDEO_FORGE_ENGINE_DIR
  || ['engine', 'runtime'].map((n) => path.resolve(__dirname, '..', n)).find((d) => fs.existsSync(d))
  || path.resolve(__dirname, '..', 'engine');

class Exit extends Error { constructor(code, msg) { super(msg); this.code = code; } }

function parseArgs(argv) {
  const o = { width: 1280, height: 900 };
  const flags = new Set(['fake-db', 'full']);
  const known = new Set(['shot', 'width', 'height', 'answer', 'out', ...flags]);
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a.startsWith('--')) {
      const k = a.slice(2);
      if (!known.has(k)) throw new Exit(2, `unknown option ${a}`);
      if (flags.has(k)) { o[k] = true; continue; }
      if (i + 1 >= argv.length) throw new Exit(2, `${a} needs a value`);
      o[k] = argv[++i];
    } else if (!o.page) o.page = a;
    else throw new Exit(2, `unexpected argument ${a}`);
  }
  if (!o.page) throw new Exit(2, 'usage: node picker_drive.mjs <page/index.html> [--shot F] [--answer JSON] [--fake-db] [--out F]');
  if (!fs.existsSync(o.page) || !fs.statSync(o.page).isFile()) throw new Exit(2, `no page file ${o.page}`);
  for (const k of ['width', 'height']) {
    o[k] = Number(o[k]);
    if (!(o[k] >= 200 && o[k] <= 4000)) throw new Exit(2, `--${k} must be 200..4000`);
  }
  if (o.answer !== undefined) {
    try { o.answer = JSON.parse(o.answer); } catch (e) { throw new Exit(2, `--answer is not JSON: ${e.message}`); }
    if (!o.answer || !['pick', 'rank', 'mix', 'none', 'as_is'].includes(o.answer.type)) {
      throw new Exit(2, '--answer needs a type: pick|rank|mix|none|as_is');
    }
  }
  return o;
}

const FAKE_DB = `(() => {
  window.__vfStore = {};
  const db = { doc: (p) => ({ set: async (v) => { window.__vfStore[p] = JSON.parse(JSON.stringify(v)); return true; } }) };
  window.claude = { use: async (n) => (n === 'db' ? db : null) };
})();`;

async function main() {
  const o = parseArgs(process.argv.slice(2));
  const load = (rel) => import(pathToFileURL(path.join(ENGINE, rel)).href);
  const B = await load('harness/browser.mjs');
  const { CDP, Page } = await load('harness/cdp.mjs');
  const { startServer } = await load('harness/server.mjs');
  process.on('exit', () => B.killAllSync());
  for (const sig of ['SIGINT', 'SIGTERM', 'SIGHUP']) process.on(sig, () => { B.killAllSync(); process.exit(130); });

  const errors = [];
  const dir = path.dirname(path.resolve(o.page));
  const name = path.basename(o.page);
  const server = await startServer({ routes: { '/': dir }, onMiss: (p, s) => errors.push(`HTTP ${s} ${p}`) });
  const found = B.findBrowserHere();
  if (!found) { await server.close(); throw new Exit(3, `no Chrome or Chromium found\n${B.HOW_TO_GET}`); }
  let br; let cdp;
  try { br = await B.launch(found.path); } catch (e) { await server.close(); throw new Exit(3, `browser did not start: ${e.message.trim()}`); }
  try { cdp = await CDP.connect(br.wsUrl); } catch (e) {
    await br.close(); await server.close(); throw new Exit(3, `cannot connect to the browser: ${e.message}`);
  }
  try {
    const page = await Page.open(cdp);
    const own = server.origin + '/';
    page.on('Fetch.requestPaused', ({ requestId, request }) => {
      if (request.url.startsWith(own)) { page.send('Fetch.continueRequest', { requestId }).catch(() => {}); return; }
      errors.push(`blocked request to ${request.url} (the page may load only its own files)`);
      page.send('Fetch.failRequest', { requestId, errorReason: 'BlockedByClient' }).catch(() => {});
    });
    await page.send('Fetch.enable', { patterns: [{ urlPattern: '*' }] });
    page.on('Runtime.exceptionThrown', ({ exceptionDetails: d }) =>
      errors.push(`page error: ${(d.exception && d.exception.description) || d.text}`));
    await page.send('Page.enable');
    await page.send('Runtime.enable');
    await page.send('Emulation.setDeviceMetricsOverride', { width: o.width, height: o.height, deviceScaleFactor: 1, mobile: o.width < 600 });
    if (o['fake-db']) await page.send('Page.addScriptToEvaluateOnNewDocument', { source: FAKE_DB });
    const loaded = page.once('Page.loadEventFired');
    await page.send('Page.navigate', { url: `${own}${encodeURIComponent(name)}` });
    await loaded;

    const js = (expr) => page.evaluate(expr);
    const imagesIn = () => js(`Promise.race([Promise.all([...document.images].map((i) => i.complete ? 0 : new Promise((r) => { i.onload = i.onerror = r; }))),
      new Promise((r) => setTimeout(r, 3000))]).then(() => true)`);
    await imagesIn();
    // scroll the element into view, then wait until it stops moving before pressing at its middle
    const click = async (sel) => {
      const r = await js(`(async () => { const e = document.querySelector(${JSON.stringify(sel)}); if (!e) return null;
        e.scrollIntoView({ block: 'center' }); let prev = '';
        for (let i = 0; i < 20; i++) { await new Promise((f) => requestAnimationFrame(() => f()));
          const b = e.getBoundingClientRect(); const now = [b.left, b.top, b.width, b.height].join();
          if (now === prev) return b.width && b.height ? { x: b.left + b.width / 2, y: b.top + b.height / 2 } : null;
          prev = now; }
        return null; })()`);
      if (!r) throw new Exit(1, `nothing visible to click: ${sel}`);
      for (const type of ['mouseMoved', 'mousePressed', 'mouseReleased']) {
        await page.send('Input.dispatchMouseEvent', { type, x: r.x, y: r.y, button: 'left', clickCount: type === 'mouseMoved' ? 0 : 1 });
      }
    };
    const type = async (sel, text) => {
      await click(sel);
      await js(`document.querySelector(${JSON.stringify(sel)}).select()`);
      if (text) await page.send('Input.insertText', { text });
    };

    let result = null;
    if (o.answer) {
      const a = o.answer;
      await click(`input[name=vf-type][value="${a.type}"]`);
      if (a.type === 'pick') await click(`input[name=vf-pick][value="${a.pick}"]`);
      if (a.type === 'rank') { await click('#vf-rank-reset'); for (const l of a.rank || []) await click(`[data-rank="${l}"]`); }
      if (a.type === 'mix') for (const m of a.mix || []) await type(`#vf-mix-${m.from}`, m.what);
      await type('#vf-note', a.note || '');
      await click('#vf-save');
      let state = '';
      for (let i = 0; i < 100 && !['saved', 'shown', 'error'].includes(state); i++) {
        await new Promise((r) => setTimeout(r, 50));
        state = await js(`document.getElementById('vf-status').getAttribute('data-state') || ''`);
      }
      const said = await js(`document.getElementById('vf-status').textContent`);
      if (state === 'error') throw new Exit(1, `the page refused the answer: ${said}`);
      if (!state) throw new Exit(1, 'the page did not answer the Save press');
      const store = o['fake-db'] ? await js('JSON.stringify(window.__vfStore || {})').then(JSON.parse) : {};
      const keys = Object.keys(store);
      if (state === 'saved' && keys.length) result = { kind: 'db', doc: { path: keys[0], data: store[keys[0]] } };
      else result = { kind: 'line', line: await js(`document.getElementById('vf-answer').value`) };
    }

    if (o.shot) {
      await js('window.scrollTo(0, 0)');
      if (o.full) {
        const h = await js('Math.ceil(document.documentElement.scrollHeight)');
        await page.send('Emulation.setDeviceMetricsOverride', { width: o.width, height: Math.min(h, 12000), deviceScaleFactor: 1, mobile: o.width < 600 });
      }
      await imagesIn();
      fs.mkdirSync(path.dirname(path.resolve(o.shot)), { recursive: true });
      fs.writeFileSync(o.shot, await page.screenshot());
    }
    if (errors.length) throw new Exit(1, errors.join('\n'));
    if (result && result.kind === 'db') {
      const text = JSON.stringify(result.doc, null, 1);
      if (o.out) fs.writeFileSync(o.out, text + '\n');
      process.stdout.write(text + '\n');
    } else if (result) {
      if (!result.line.startsWith('VF-ANSWER ')) throw new Exit(1, 'the page showed no VF-ANSWER line');
      if (o.out) fs.writeFileSync(o.out, result.line + '\n');
      process.stdout.write(result.line + '\n');
    }
  } finally {
    cdp.close();
    await br.close();
    await server.close();
  }
}

main().then(() => process.exit(0), (e) => {
  process.stderr.write(`${e.message}\n`);
  process.exit(e instanceof Exit ? e.code : 1);
});
