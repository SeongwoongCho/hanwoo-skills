// Scene that imports a module from outside the harness server; the request must be blocked (exit 1).
import 'https://example.invalid/x.js';

export async function init() {
  return { update() {} };
}
