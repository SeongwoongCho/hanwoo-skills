# Engine: rendering and scene code

Step ⑦ (and any scene fix later). The full contract is `engine/README.md`: harness, address space, the `flat2d` and `three3d` APIs, the traps the engine guards and their limits. Read it before writing scene code. This page is the short version.

## 1. What the engine is

One harness and two frame modules. A page receives `setFrame(t)` for every frame; the harness captures the page and encodes. Size and fps come from `meta.canvas`. Every look value comes from `format.json`, so the same scene code draws in each format's own style. No clock, no randomness: a frame depends only on its time (that is what G3 checks).

| | `flat2d` | `three3d` |
| --- | --- | --- |
| Draws with | SVG and DOM | a three.js canvas; title, captions and labels on the DOM overlay above it |
| Parts | `doc certificate building envelope arrow tag beforeAfter crosshatch vat question crumbs`, each with an idle motion | `slab disc ring box holeGround pillar arrow dashed`, colours from the spec's materials |
| Camera | — | rigs `static push_in pull_back truck crane orbit follow`; moves only in the first `camera_move_share` of each scene |
| Character | L0 sticker, L1 pose swaps, L2 rig (poses `base point surprise think joy`) | the flat character on the overlay (no 3D rig) |

## 2. Rendering

```bash
VF=<skill dir>/scripts
node $VF/render.js probe --json                                                   # browser, WebGL strings, node, ffmpeg
node $VF/render.js stills --spec F --timeline T --scene S --at 1,5,12 --out DIR [--scale 0.5]
node $VF/render.js video --spec F --timeline T --scene S --out V.mp4 [--scale 0.5] [--from s --to s]
node $VF/render.js hash --spec F --timeline T --scene S --out frames.sha256
node $VF/render.js g3 --spec F --timeline T --scene S --out DIR
```

Exit 0 ok, 1 G3 mismatch, page error or time-out, 2 bad input, 3 environment (browser, ffmpeg), 4 internal. In a format skill the same commands run from its own `scripts/render.js`. Order: stills (look at them) → half-size preview → full render once. Open the frames yourself.

## 3. The timeline

`build_timeline.py <script.json> <words.json> <timeline.json> --spec format.json [--from s --to s]` turns the script and the narration's word times into scene boundaries and caption chunks. Each scene of the script has `n` (the sentence read), `ev` (scene kind) and `caps` (`[word count, text]` chunks whose counts add up to the words of `n`). Captions follow word times, never the scene, so a scene cannot put them out of sync. `--from/--to` cut an excerpt (long formats).

## 4. Writing a scene

```js
import { stage } from '../runtime/stage.js';
export async function init(THREE, renderer, tl) {      // THREE and renderer are null in flat2d
  const st = stage(tl, {});
  // build every scene's parts here; await pictures (rig.ready) here
  return { update(t, i, local) { /* pose scene i at progress local (0..1) */ } };
}
```

- Pictures change only in `update`. `Math.random`, `crypto`, `Date` and `performance.now` are fixed by the host; `requestAnimationFrame`, `setInterval`, `Element.animate` and CSS animations are not allowed.
- Put group transforms in the `transform` attribute, not in CSS: `mount` checks every element at seven states and throws, naming the element.
- Scenes are hard cuts: the first frame of a scene must already show its picture. `mount` measures the ink at the seven states and throws when the first shows less than a quarter of the fullest. Start the first entrance before local 0 or leave a part standing. `--first-frame warn` is only for old hand-made scene code.
- The fit box is the union of seven states plus each idle motion's reach. A part that goes far only between those states can still leave the box.
- 3D: call `keepSafe(ev, objects)` for each scene whose subject may run under the title chip or the captions; use the shot option `drift_deg` so a hold is not frozen.
- Colours are palette names from the spec (`paint('rule', 'grey')`); line widths are ratios of `line_px`.
- Labels and chips take their text from the timeline (`title`) unless the scene passes its own.
- A feature the engine lacks: ask the person first (drop it, approximate it, or build it, with the cost). There is no extension file in this version (the design's `runtime/custom.js` does not exist); build it inside the scene code, or in the engine and re-assemble.

## 5. Samples to start from

`engine/samples/scenes/<family>/` holds the standard scenes (character, captions, motion, all) and `engine/samples/timelines/sample.json` a 9 s timeline; `engine/samples/specs/` six specs, one per family and canvas. `evals/manhole/` holds the test topic's scripts and scenes for the vertical, landscape and 3D axes.

## 6. When a render goes wrong

| Symptom | Look at |
| --- | --- |
| exit 3 | `render.js probe`: no browser, no ffmpeg, or the browser does not start; for 3D, the WebGL strings |
| exit 1 with a page error | the scene threw: `mount` names the element (CSS transform) or the scene (first frame too empty) |
| a still is empty or cut | the fit box (union of states), the title chip's grown height, `keepSafe` in 3D |
| G3 mismatch | something read a clock or randomness outside the host's fixed ones, or an image was not awaited in `init` |
