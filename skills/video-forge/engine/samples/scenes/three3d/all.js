// All three three3d samples on one timeline (engine/samples/timelines/sample.json); bench uses this.
import { sampleInit } from './common.js';
import { buildCharacter } from './character.js';
import { buildCaptions } from './captions.js';
import { buildMotion } from './motion.js';

export const init = sampleInit([['character', buildCharacter], ['captions', buildCaptions], ['motion', buildMotion]]);
