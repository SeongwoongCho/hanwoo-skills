// Scene whose import is missing (404); the harness must stop with exit 1.
import { nothing } from './no-such-module.js';

export async function init() { return { update() { return nothing; } }; }
