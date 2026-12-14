import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

test('video-forge VERSION is x.y.z', () => {
  const p = fileURLToPath(new URL('../../skills/video-forge/VERSION', import.meta.url));
  assert.match(readFileSync(p, 'utf8').trim(), /^\d+\.\d+\.\d+$/);
});
