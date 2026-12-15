# video-forge engine

The engine turns a format spec (`format.json`), a timeline (scenes and word-timed captions) and a scene
module into frames, stills or an mp4 in a headless Chromium. Two families share one harness and one DOM
overlay (title, captions, persistent text, end): `flat2d` (SVG) and `three3d` (three.js). Every look value
comes from the spec; the same scene code draws in each format's own style. No clock, no randomness: a
frame depends only on its time.

## Folders
`harness/` page, host (determinism, fonts, scene loading), CDP client, static server, browser finder ·
`shared/` spec reader, timeline, captions, overlay, svg basics, flat character, easing ·
`flat2d/` stage, motion, parts, character · `three3d/` stage, rigs, parts, labels ·
`fonts/` Do Hyeon + OFL + `SHA256SUMS` · `vendor/three/` three 0.169 (MIT) · `samples/` standard scenes, six specs, a 9 s timeline.

## Commands (`scripts/`, Node 22+, no npm packages)
```
node render.js probe  [--json]                    browser path and version, WebGL strings, node, ffmpeg
node render.js stills --spec F --timeline T --scene S --at 1,5 --out DIR [--scale 0.5] [--png]
node render.js video  --spec F --timeline T --scene S --out V.mp4 [--scale 0.5] [--from s --to s]
node render.js hash   --spec F --timeline T --scene S --out frames.sha256 [--from s --to s]
node render.js g3     --spec F --timeline T --scene S --out DIR   (hash twice in fresh browsers, compare)
```
Exit codes: 0 ok · 1 G3 mismatch, page error, console.error or time-out · 2 bad input · 3 environment (no
browser or ffmpeg, browser does not start) · 4 internal error. Environment: `VIDEO_FORGE_CHROMIUM` (browser
path), `VIDEO_FORGE_NO_SEARCH=1` (use only `VIDEO_FORGE_CHROMIUM`), `VIDEO_FORGE_DEBUG=1` (browser pid and profile).
Legacy runtime: `--legacy-runtime DIR --canvas WxH@fps` instead of `--spec`.

`python3 -I doctor.py [--family flat2d|three3d] [--spec F] [--json]` only looks, never downloads: ffmpeg,
node, browser, WebGL, uv, font sha256 against `fonts/SHA256SUMS`, three, the spec and its font file, the
measurer version (`measure/VERSION` next to the spec, in this skill, or `video-measure/VERSION` beside it).
Exit 1 when something required is missing.

`python3 -I bench.py [--families ..] [--canvases ..] [--scales 1,0.5] [--seconds S] [--out bench.json]`
renders the whole sample timeline per family x canvas x scale and merges the cells into `bench.json`:
`frames`, `wall_s`, `capture_fps`, `startup_s` (fixed cost), `per_frame_ms`, `render_s_per_video_s`
(from the per-frame cost), `split_by`. `--estimate SECONDS` prints `startup_s + render_s_per_video_s x length`.
Exit 1 when a render fails (named) or nothing was measured. Names that differ from the M2 plan: `wall_s`
(plan: `capture_s`) and `capture_fps` (plan: `fps_render`).

## Address space (127.0.0.1, random port)
`/harness/` harness · `/shared/` shared modules · `/fonts/` fonts · `/vendor/` three (import map `three`) ·
`/runtime/` the family folder (or the legacy runtime) · `/job/` the scene file's folder · `/in/` spec.json and
timeline.json. A scene imports `'../runtime/stage.js'`; engine modules import `'../shared/x.js'`.
Any other URL is blocked and fails the job.

## Scene code contract
`export async function init(THREE, renderer, tl)` returns `{ update(t, i, local) }`; `THREE` and `renderer`
are `null` in flat2d. `i` is the scene index, `local` its progress 0..1. Pictures may change only in
`update`. The host fixes `Math.random` and `crypto` to a seed and `Date`/`performance.now` to the frame time;
`requestAnimationFrame`, `setInterval` and `Element.animate` throw (CSS animations are not allowed either).
Images are not awaited by the harness: `await rig.ready` (or the image) in `init`.

## flat2d API
`stage(tl, {chip})` returns `{svg, root, S, MOVE, overlay, setCaption, capAt, layer(L, ev), mount(L, anim)}`;
`anim(ev, local)` poses scene `ev`. Also `sv g_ path rect circ txt clamp sm eo pr lerp` (the hand-made
runtime's names). `S` is a view of the spec with the hand-made runtime's keys.
Parts (`parts.js`): `doc certificate building envelope arrow tag beforeAfter crosshatch vat question crumbs`,
each with a default idle motion (`bob sway pulse spin drift blink`, `idle: false` or `{kind, amp, period}`).
Colors are palette names (`paint('rule', 'grey')`: first name the palette has, else the ink); inner line
widths are ratios of `line_px` (`lw(7)` = 7 px at 9 px). Reach inside a part with `querySelector`.
Motion (`motion.js`): entrances `fade pop slide draw`, the caption beat, idle scope `none|moving|all`.
Character (`character.js`): `limb face BODY character` plus `rig(p, {level, x, y, s, body, sprites})` with
`pose(base|point|surprise|think|joy)`, `expr(...)`, `act(enter|nod|bounce, u)`, `arm(side, [x, y])`,
`hold(el, side)`. Levels: L0 sticker (act), L1 pose swaps (+pose, picture files per pose; a missing pose
uses the base picture and warns once), L2 rig (+expr, arm, hold). `levelCan(level, what)` tells what a level
can do; asking for more throws. Default place: middle of the art band.

## three3d API
`stage3d(THREE, renderer, tl, {chip})` returns `{scene, camera, overlay, MOVE, view, layer(ev), part(name, o),
shot(ev, {rig, ...}), label(ev, target, text, o), character(o), mount(null, anim), fit(radius), safe(margin_px), keepSafe(ev, objects, o)}`.
`safe(margin_px = 24)` is the view band between the title box (grown to its lines) and the top caption line.
`keepSafe(ev, objects, {margin_px, states})` makes mount move that scene's camera (target shifted across the view;
further back, same elevation, when too big) until the screen box of `objects` over the scene's states (default: the
ink states plus .6 .65 .75 .95; pass `states` to leave out, say, a fall below the floor) lies in `safe()`.
`run: [ev, ...]` fits scenes that continue the shot (their shots chained from its end pose) together with it: the box is
the union over all of them and each gets the same correction (`shiftShot`: target shift, distance and height x grow). Call it
for each scene whose subject may run under the title chip or the captions.
Shot option `drift_deg`: after the rig's move the camera turns evenly about the vertical through its look point, up
to that angle at the scene end, so a hold is not frozen (pure `holdDrift`). A scene end rounded past a frame time cuts
on the nearest frame for every family and the legacy runtime: the harness takes `sceneIndex(scenes, t, fps)`
(`shared/timeline.js`), where a scene ending less than half a frame after t is over.
Rigs [provisional: picked from our own 3D renders; revisit when 3D references are measured]:
`static push_in pull_back truck crane orbit follow` (pure `rigPose(kind, params, u)`, `cameraAt(shot, local, dur, p)`).
Parts: `slab disc ring box holeGround pillar arrow dashed`, colors from `art.knobs.materials.colors`.
Labels are DOM text that follows a 3D point; `bg`/`color` are palette (or material) color names, defaults
`art.knobs.label_bg`/`label_fg`. The camera moves only in the first `rhythm.knobs.camera_move_share` of each
scene, then holds (`static` never moves; a follow subject is read at the held moment; no per-shot share).
Characters are the flat character on the overlay SVG.
Engine defaults that are not spec knobs: shadow map 2048 px, bias -0.0005, normal bias 0.02; the key light
and its shadow box sit on each shot's centre (target, or follow path middle), half size 1.6x the shot's half
view height there; grid lines = floor color x 0.8; rig amount 0.3 of the distance, orbit sweep 40 deg.

## Calibration knobs and `knobmap.json`
Optional rhythm knobs; absent, a frame renders as it did before they existed:
`/rhythm/knobs/punch {scale, dur_s}` one quick zoom of the whole picture at each scene cut (not at 0), `scale` 0.08 =
starts 8 % larger and settles in `dur_s` (absent or `scale` 0: off) · `/rhythm/knobs/intro_still_s` the opening
picture holds still that long (no beat, idle or camera move; captions keep real time), absent = 0 ·
`/rhythm/knobs/camera_travel` (three3d) multiplier on how far every rig goes (amount, orbit sweep), absent = 1.
`flat2d/knobmap.json` and `three3d/knobmap.json` (`forge-knobmap/1`) list, per knob, the path, range, step,
default and the measured metrics it moves (+1 up, -1 down, from a sweep on a test episode); `calibrate.py knobs`
prints them and `calibrate.py run` moves only these knobs.

## Traps the engine guards, and their limits
1. Captions follow word times (`tl.caps`), never the scene: the scene cannot desync them.
2. The fit box is the union of seven states (`local` 0, .15, .3, .5, .7, .85, 1) plus each idle motion's
   largest reach (when idle is on). Limit: a scene that is far away only between those states can still leave the box.
3. Group transforms live in the `transform` attribute. `mount` checks the computed style of every element in
   every scene at the seven states (style rules, classes, inline style, `translate`/`rotate`/`scale`) and
   throws naming the element; `update` checks again on the first frame of each scene only. Limit: a CSS
   transform added later inside a scene is not caught.
4. Scenes are hard cuts, so the first frame of a scene must already show its picture. `mount` measures the
   ink of every scene the timeline cuts to (not the opening scene at 0) at the seven states and throws when
   the first state shows less than 0.25 of the fullest (engine default `FIRST_FRAME_MIN_SHARE`,
   `shared/firstframe.js`). flat2d ink: each shape's box in layer units x the opacity of it and its groups x
   the drawn share of a self-drawing stroke (`pathLength` 1); three3d ink: the screen share of each shown
   mesh's box from the camera the scene has at that moment. Fix: start the first entrance before local 0
   (`pr(u, -lead, b)`) or leave a part standing. Limits: boxes, not pixels (a thin diagonal counts its box);
   the flat character's own entrance counts through its opacity only.

   `render.js … --first-frame warn` (default `check`): console.warn instead of the throw, scenes listed in
   `render.json` beside the output. Only for regression runs of old hand-made scene code (`scene.hand.js`).

## Differences from the hand-made runtime
- Text boxes are measured after the font has loaded; the hand-made runtime measured before, with fallback
  metrics. Scenes whose fit box is set by a `<text>` sit 3-10 px apart (same scale and shapes).
- `character()` without `body` uses the spec's `character.knobs.body` (the hand-made runtime: `sheet`); an
  unknown body name throws instead of falling back.
- Torn documents (`doc({torn})`) zigzag from the right edge back, so the outline no longer crosses the sheet.
- Parts return an outer group with an inner group for idle motion: `G.firstChild` / `children[k]` see the inner group.
- `crumbs` wraps each circle in its own group (idle phase per crumb).
- A title chip (or band) whose lines need more than `h_px` grows downward to hold them (lines + gaps + a quarter of
  the size above and below, `chipHeight`); flat2d then takes the grown height off the top of the art fit box. A chip
  that already holds its lines keeps `h_px`. flat2d `tag` uses `art.knobs.label_bg`/`label_fg` (else palette white, ink).
- Caption and title lines wider than their room are set smaller (captions: `max_w_px`; title: chip width less
  the larger of `r_px` and half the size each side). Short lines are unchanged.
- `end.kind = hold` clears the caption during the hold; the picture stops where the hold starts.
- Idle motion is new (`rhythm.knobs.idle`); with `scope: none` the picture matches the hand-made runtime.

## G3 and its scope
`render.js g3` renders twice in fresh browsers and compares every frame's sha256. Equality is promised on the
same machine with the same browser build (and, for three3d, the same WebGL backend), not across machines.

## Licences
three.js 0.169.0: MIT (`vendor/three/LICENSE`). Do Hyeon: SIL Open Font License 1.1 (`fonts/OFL.txt`).
