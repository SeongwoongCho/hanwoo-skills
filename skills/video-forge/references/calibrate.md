# Calibrate: knobs toward the measured targets

Step ⑧, and again in ⑨ whenever a person moves a target. Calibration renders a half-size sample of the trial episode, measures it, moves the motion knobs one step toward the failing targets and repeats, up to five tries.

```bash
VF=<skill dir>/scripts
python3 -I $VF/calibrate.py knobs --family flat2d            # the engine's knob map
python3 -I $VF/calibrate.py run --work WORK --episode EP --targets WORK/spec/format.json \
    [--max-tries 5] [--max-knobs 2] [--scale 0.5] [--window 20:48 | --full-metrics] \
    [--scene EP/scene.js] [--timeline EP/timeline.json] [--first-frame check|warn] [--out DIR]
```

## 1. Who owns which knob

A person chooses **targets** (how long a caption stays, how calm, how fast the voice speaks). Calibration sets the **knobs** that hit them. One knob has one owner; a person and calibration never both turn the same knob, and the same thing is never asked twice.

| Knob (calibration sets it) | Target it is turned to hit |
| --- | --- |
| share of each scene that moves (`rhythm.knobs.move_share`) | calm share, frozen time |
| caption beat length and strength (`rhythm.knobs.beat`) | change events, event gaps, energy distribution |
| idle motion of parts: strength, period, scope (`rhythm.knobs.idle`) | energy of quiet seconds |
| still opening (`rhythm.knobs.intro_still_s`) | first 3 s active share |
| punch on a beat (`rhythm.knobs.punch`) | energy peaks |
| camera moving share and travel (`rhythm.knobs.camera_move_share`, `camera_travel`, 3D) | energy distribution, calm share, frozen time |
| words per caption chunk | caption hold, changes per second (set in the timeline, not by `calibrate.py`) |
| voice speed | characters per second (`narrate.py --fit`, not by `calibrate.py`) |
| sentence count x length | length (the script, not by `calibrate.py`) |
| music level and ducking | loudness, speech-music gap (`mix.py`, not by `calibrate.py`) |

Calibration and hand fixes move knobs and scenes only in ways a viewer would accept. A scene-code trick that changes a row without a visible reason (holding the picture for a few frames in mid-motion to add change events) is not a fix: the trial run that tried it hit `events_per_10s` and the person watching called the video stuttery. Report the row as a miss instead.

## 2. The knob map

`engine/<family>/knobmap.json` lists, per knob path, the metrics it moves (`+1` rises with the knob, `-1` falls), its range, step, default, priority and a note on the sweep it came from. Only metrics that moved one way over weak, mid and strong samples are listed; a knob with no one-way metric is left out.

- `flat2d`: `beat/amp_px`, `beat/dur_s`, `move_share`, `intro_still_s`, `punch/scale`.
- `three3d`: `camera_move_share` (share of each scene the camera moves: raises energy and busy share, lowers calm share and frozen time), `camera_travel` (how far every rig goes, a multiplier, absent = 1: raises energy; frozen time does not move because the camera holds after its moving share), `intro_still_s`, `punch/scale`.
- The maps come from one sweep (weak, mid, strong) of our own test episode at half size; a metric not listed did not move one way and cannot be steered by that knob. Misses no knob reaches are fixed in the scene code (shot lengths, holds, drift) or reported.

`calibrate.py knobs --json` prints the map as JSON.

## 3. What `run` does

1. Reads `WORK/spec/format.json` and `sources.json`, `EP/timeline.json` and the scene (`scene.js`, else `scene.hand.js`, or `--scene`). Targets come from `--targets` (a targets-by-fps file, a numbers file or a format spec; usually the spec itself).
2. Renders the sample with `sample.py` (the middle 28 s at `--scale 0.5`, `--window a:b`, or the whole length with `--full-metrics`), measures it with `shorts_kit.py measure` (the skill's `measure/` copy when there is one) and scores it with `check.py`.
3. Moves at most `--max-knobs` knobs one step toward the rows outside their range (caution and fail), proportional to the distance; the step halves when a knob's metric crosses its range.
4. Repeats up to `--max-tries`. The best try is the smallest by, in order: fail + unmeasured rows, caution rows, then the sum of distances (per row, how far outside the range, divided by the half-width of its prediction interval; by the range width when that is 0, else 1). It is written to the spec; its sources get `src: calibrated`, `to_hit`, `tries` and `was` (what it replaced); `owner` becomes `calibration` (the old owner is kept as `was.owner`).
5. Writes `DIR/calibrate.json` (every try: knob values, rows, distances) and `DIR/CALIBRATE.md` (DIR defaults to `<episode>/../calib`). Last line `CALIBRATE done tries=<n> outside=<n> caution=<c> fail=<f>`: the best try's rows still outside their range (caution + fail), named in `remaining_rows`.

Exit 0 done (also with rows left), 1 the first sample could not be rendered or measured, 2 bad input.

- **Never moved**: a knob with `lock: true` or a person's pick (`by: human` or `user`) on its own entry or on any group entry above it (`/rhythm/knobs/beat`, `/rhythm/knobs`), and a knob whose entry says `src: given` or `owner: human`. A stand-in's pick may be moved; its value is kept under `was`.
- **Rows a window cannot judge are left out**: first-3-s rows need a window from 0; `end_hold_s` one that reaches the end; `length_s` and `shot_len_median_s` the whole length. `frozen_total_s` is scaled from the window to the whole length. Judge those on the full render (G2).
- Long formats: calibrate on a window inside the section whose targets you use (`rhythm.targets.by_section`).
- Renders are heavy: one at a time, behind the machine's lock.

## 4. Rows it could not fix

Calibration never edits a target, a tolerance or a verdict rule. When rows remain:

1. Read `CALIBRATE.md`: which rows, how far, which knobs hit their range.
2. Fix what is not a knob: the scene code (a still scene, a long hold, a camera that never rests), the timeline (words per chunk), the narration speed, the mix.
3. Calibrate again, at most once more per change.
4. Report what still misses as a miss in the trial episode's verdict and in the format skill's known gaps: the row, the target, the measured value, what was tried. A target that looks wrong (for example one measured on a 360p excerpt) is reported with its evidence, never changed to pass.
