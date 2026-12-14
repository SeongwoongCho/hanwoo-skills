// Minimal Chrome DevTools Protocol client over Node's built-in WebSocket (Node 22+).
// One browser connection; page sessions are attached with flatten=true and addressed by sessionId.

export class CDP {
  constructor(ws) {
    this.ws = ws;
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = new Map();   // "sessionId|method" -> [fn]
    this.closed = false;
    ws.addEventListener('message', (ev) => this._onMessage(ev.data));
    ws.addEventListener('close', () => {
      this.closed = true;
      for (const { reject } of this.pending.values()) reject(new Error('CDP connection closed'));
      this.pending.clear();
    });
  }

  static connect(wsUrl) {
    if (typeof WebSocket !== 'function') throw new Error('this Node has no built-in WebSocket (need Node 22 or later)');
    return new Promise((resolve, reject) => {
      const ws = new WebSocket(wsUrl);
      ws.addEventListener('open', () => resolve(new CDP(ws)), { once: true });
      ws.addEventListener('error', (e) => reject(new Error('CDP connect failed: ' + (e.message || wsUrl))), { once: true });
    });
  }

  _onMessage(data) {
    const msg = JSON.parse(typeof data === 'string' ? data : Buffer.from(data).toString('utf8'));
    if (msg.id !== undefined) {
      const p = this.pending.get(msg.id);
      if (!p) return;
      this.pending.delete(msg.id);
      if (msg.error) p.reject(new Error(`${p.method}: ${msg.error.message}${msg.error.data ? ' ' + msg.error.data : ''}`));
      else p.resolve(msg.result);
      return;
    }
    const fns = this.listeners.get(`${msg.sessionId || ''}|${msg.method}`);
    if (fns) for (const fn of fns) fn(msg.params);
  }

  send(method, params = {}, sessionId) {
    if (this.closed) return Promise.reject(new Error('CDP connection closed'));
    const id = this.nextId++;
    const msg = { id, method, params };
    if (sessionId) msg.sessionId = sessionId;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject, method });
      this.ws.send(JSON.stringify(msg));
    });
  }

  on(method, fn, sessionId) {
    const key = `${sessionId || ''}|${method}`;
    if (!this.listeners.has(key)) this.listeners.set(key, []);
    this.listeners.get(key).push(fn);
  }

  once(method, sessionId) {
    return new Promise((resolve) => {
      const key = `${sessionId || ''}|${method}`;
      const fn = (p) => { const l = this.listeners.get(key); l.splice(l.indexOf(fn), 1); resolve(p); };
      this.on(method, fn, sessionId);
    });
  }

  close() { try { this.ws.close(); } catch { /* already closed */ } }
}

// A page target with helpers bound to its session.
export class Page {
  constructor(cdp, sessionId, targetId) { this.cdp = cdp; this.sessionId = sessionId; this.targetId = targetId; }

  static async open(cdp) {
    const { targetId } = await cdp.send('Target.createTarget', { url: 'about:blank' });
    const { sessionId } = await cdp.send('Target.attachToTarget', { targetId, flatten: true });
    return new Page(cdp, sessionId, targetId);
  }

  send(method, params) { return this.cdp.send(method, params, this.sessionId); }
  on(method, fn) { this.cdp.on(method, fn, this.sessionId); }
  once(method) { return this.cdp.once(method, this.sessionId); }

  async evaluate(expression, { awaitPromise = true } = {}) {
    const r = await this.send('Runtime.evaluate', { expression, awaitPromise, returnByValue: true });
    if (r.exceptionDetails) {
      const d = r.exceptionDetails;
      throw new Error((d.exception && (d.exception.description || d.exception.value)) || d.text);
    }
    return r.result.value;
  }

  async screenshot({ format = 'png', quality } = {}) {
    const params = { format, fromSurface: true, captureBeyondViewport: false, optimizeForSpeed: format === 'jpeg' };
    if (format === 'jpeg') params.quality = quality ?? 93;
    const { data } = await this.send('Page.captureScreenshot', params);
    return Buffer.from(data, 'base64');
  }
}
