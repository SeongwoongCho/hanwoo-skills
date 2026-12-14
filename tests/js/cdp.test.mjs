import test from 'node:test';
import assert from 'node:assert/strict';
import { withTimeout, TimeoutError } from '../../skills/video-forge/engine/harness/cdp.mjs';
import { launchArgs } from '../../skills/video-forge/engine/harness/browser.mjs';

test('withTimeout passes a settled value through and names what timed out', async () => {
  assert.equal(await withTimeout(Promise.resolve(7), 1000, 'x'), 7);
  await assert.rejects(withTimeout(Promise.reject(new Error('boom')), 1000, 'x'), /boom/);
  await assert.rejects(withTimeout(new Promise(() => {}), 30, 'Runtime.evaluate'),
    (e) => e instanceof TimeoutError && /Runtime\.evaluate timed out after 0\.03 s/.test(e.message));
});

test('the browser resolves no host name except 127.0.0.1', () => {
  assert.ok(launchArgs('/tmp/x').includes('--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'));
});
