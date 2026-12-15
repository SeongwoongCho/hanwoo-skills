# Spec: format.json and sources.json

Step ③ and every later change. A format is one `format.json` (values only) and one `sources.json` (where each value came from). The schema is `schema/format.schema.json` and `schema/sources.schema.json`; `spec.py` reads both.

```bash
VF=<skill dir>/scripts
python3 -I $VF/spec.py draft --id my-format --family flat2d --profile vertical-short --length short \
    --measures WORK/refs/ref1 WORK/refs/ref2 WORK/refs/ref3 \
    --structure WORK/refs/ref1/structure.json WORK/refs/ref2/structure.json WORK/refs/ref3/structure.json \
    --voice WORK/refs/ref1/voice.json WORK/refs/ref2/voice.json WORK/refs/ref3/voice.json \
    [--targets WORK/refs/targets.json] [--base old/format.json --base-sources old/sources.json] [--pick picks.json] \
    --out WORK/spec
python3 -I $VF/spec.py draft … --base old/format.json --base-sources old/sources.json --samples-only --out WORK/spec2
python3 -I $VF/spec.py validate WORK/spec/format.json --sources WORK/spec/sources.json
python3 -I $VF/spec.py paths WORK/spec/format.json          # every leaf path
python3 -I $VF/spec.py get WORK/spec/format.json /captions/targets/hold_s
python3 -I $VF/spec.py schema                               # the schema itself is well formed
```

## 1. `meta`: canvas and length

| Key | Sets |
| --- | --- |
| `meta.canvas` `{w, h, fps}` | frame size and rate. Every coordinate in the spec is a px of this canvas |
| `meta.profile` | `vertical-short`, `landscape` or `square`: the safe area and defect standards of `video-measure` |
| `meta.length` | `short` (up to 3 min) or `long`; long formats get sections (intro, chapter, outro) and per-section rhythm targets (`rhythm.targets.by_section`) |
| `meta.engine.family` | `flat2d` or `three3d` |
| `meta.lang` | script and voice language; also the language of the format skill's `SKILL.md` |
| `meta.made_with` | versions of video-forge and of the measurer that measured the targets |

## 2. The nine dimensions

| Dimension | Holds | Comes from |
| --- | --- | --- |
| `layout` | zones (title chip or band, art band, caption band, empty rows), background, persistent text, end; 3D: floor and background | measured |
| `captions` | font, size, stroke, box, lines, words per chunk, entry, emphasis; hold and change targets | measured + chosen |
| `rhythm` | length, cuts, change events, calm share, first 3 s, end; motion knobs (`move_share`, `beat`, `idle`, `punch`, `intro_still_s`, `slow_zoom`; 3D `camera_move_share`, `camera_travel`) | measured + calibrated + chosen |
| `art` | line width and colour structure, palette, scene kinds, motion vocabulary; 3D rig kinds, field of view, lights, materials | measured + seen by eye |
| `character` | roles, level (L0 sticker, L1 pose swaps, L2 rig), poses and expressions | given or chosen |
| `script` | sentence count and length, tone, slot order, required devices, bans; long: sections | measured + a person checks |
| `voice` | target pitch, rate, pauses; engine, voice id, speed, tune; disclosure | measured + chosen by ear |
| `audio` | loudness and peak targets; music gain, ducking, high-pass; sound effects | measured + chosen by ear |
| `packaging` | title rules, description frame, tags, disclosure lines; channel-level signals as rules only | rules |

## 3. Four kinds of value

The kind is the path segment: `knobs`, `targets`, `rules`, `assets`.

| Kind | Meaning | Example |
| --- | --- | --- |
| knob | a value the engine uses as it is | chip position, caption size, `move_share` 0.78, beat 11 px |
| target | a `[min, max]` range the measured result must fall in | caption hold 1.43-2.03 s, loudness range |
| rule | a sentence | "Captions change on word times, not on scene changes." |
| asset | a file path | character, font, track |

- Under `knobs` there are no ranges; under `targets` only ranges (or `by_section` maps of them); under `assets` only paths.
- A key ending in a unit carries that unit: `_px` canvas px, `_s` seconds, `_share` 0-1, `_hz`, `_lufs`, `_dbtp`, `_deg`, `_per_10s`, `_per_min`, `_per_s`.
- Some knobs are copied from measurements (coordinates). Others are turned until a target is met (`move_share` → calm share): calibration owns those (`references/calibrate.md`).
- A target starts as the reference range (min to max of the references, never widened). Next to it the draft keeps the value of each reference, `<dim>.samples.<name> = {"ref1": v, …}` (section targets: `rhythm.samples.by_section.<kind>.<name>`; a reference with no value is left out). Numbers only, so not a leak; samples are not leaves and need no sources entry. The scorecard uses them for its three-level reading (`SKILL.md`, "Reading the scorecard").
- When a person picks a value outside it in a round, the picked value becomes the target and the reference range stays next to it (`range` in the source).

## 4. Sources

One entry per leaf path, or per group path covering the leaves under it (a deeper entry wins):

```json
"/captions/targets/hold_s": {"kind": "target", "src": "measured", "refs": ["ref1", "ref2", "ref3"]},
"/rhythm/knobs/move_share": {"kind": "knob", "src": "calibrated", "owner": "calibration", "to_hit": "/rhythm/targets/calm_share", "tries": 4},
"/voice/knobs/voice_id":    {"kind": "knob", "src": "chosen", "owner": "human", "round": "R03", "by": "human", "over": ["F3", "F1"]},
"/layout/knobs/accent":     {"kind": "knob", "src": "default", "owner": "human", "note": "not asked: a person checks"},
"/voice/assets/clone_sample": {"kind": "asset", "src": "given", "consent": {"who": "…", "when": "…", "scope": "…"}}
```

- `src` is one of five: `measured` (needs `refs`), `chosen` (needs `round`, e.g. `R03`, or a draft name such as `M3-draft`), `given`, `calibrated` (`to_hit`, `tries`, `was`), `default`.
- `by`: `human` (a person chose) or `stand-in` (an agent chose in a person's place). A person's later pick replaces a stand-in's; a stand-in never replaces a person's.
- `owner` (knobs only): `human`, `calibration` or `stand-in`. One owner per knob.
- `lock: true`: a person said "do not touch". No round and no calibration moves it.
- `consent` (who, when, scope) on an asset that needs it, such as a clone sample.
- Values still at `default`, values a stand-in picked and questions closed by default are listed for a person before packaging (`PROVENANCE.md`, G1 WARN).

## 5. `spec.py draft`

Where each value comes from, first match wins: a hand pick (`--pick`, `{path: {value, src, round, note}}`) > a measured target (the `--targets` file before the measure folders, then `structure.json`, `voice.json`) > `--base` and its sources > the engine sample spec of the family and profile (`src: default`).

- Knobs, rules and assets are never taken from measurements; a measured target that differs from the base is listed in `draft-report.md`.
- Only numbers are copied: no transcript text and no input path reaches the draft.
- A pick without `by` is a stand-in's draft pick: it gets `by: stand-in`, `round` from `--pick-round` (default `draft`, never `R01`…) and `owner: stand-in`.
- Mixed measurer versions among the inputs: exit 1, nothing written. Measure again with one version.
- Samples are kept only for a target whose reference values span exactly its range (1e-6); a picked target keeps none and is read pass / fail. A `--targets` file's `"samples": {metric: {ref: value}}` is used when it spans the range, else the measure folders' values.
- `--samples-only` (needs `--base`): writes the base spec unchanged except its samples, for every target whose reference span equals the base's; `--base-sources` is copied as it is. Use it to add samples to a spec drafted before they existed.
- Output: `format.json`, `sources.json`, `draft-report.md`. The report and the last stdout line are the leave-one-out summary: `leave one out: real references are also outside the range on x~y rows, fail on p~q rows; allowed fails k (n references, m rows with samples)`. The fewer the references, the larger a difference must be for the numeric gate to catch it.

Read `draft-report.md` next: its targets table (base / measured / chosen) and the values left at `default`. Turn split values, unmeasured properties and engine gaps into questions (`references/intake.md`).

## 6. `spec.py validate`

One line per problem, `<path>: <why>` (wrong unit, out-of-range value, `min > max`, a 3D-only key in `flat2d`, sections in a short format, NaN, an unknown key, a sources entry of the wrong kind), then `OK <id> (<family>, <w>x<h>@<fps>, <N> leaves)` or `INVALID <n> problems`. Exit 0 valid, 1 invalid, 2 unreadable. With `--sources` it first prints how many leaves are `default`, `measured`, `calibrated`, `chosen`, `given` and without an entry.

`round.py apply` validates after writing and puts both files back on failure. After any other change to the spec (calibration, a clone sample, a hand edit) run `spec.py validate --sources` yourself before assembling.
