# Measure: fetching and measuring references

Steps ① (fetch) and ② (measure). All measuring is done by the neighbour skill `video-measure`; read `video-measure/SKILL.md` and `video-measure/references/commands.md` before a command you have not used. This skill only orders the commands and reads the results.

```bash
VF=<skill dir>/scripts; VM=<skill dir>/../video-measure/scripts
kit() { timeout 600 python3 -I $VM/shorts_kit.py "$@"; }
```

## 1. Fetch, one empty folder per reference

```bash
python3 -I $VM/refs.py fetch "https://…" --out WORK/refs --id ref1 --max-height 360 --audio-lang ko
python3 -I $VM/refs.py fetch clip2.mp4 --out WORK/refs --id ref2 --link        # a local file: link, do not copy
```

- Ids are `ref1`, `ref2`, … (sources entries point at them: `refs: ["ref1", "ref2"]`).
- Take the lowest quality that still shows the caption band; numbers on a 30 fps grid do not need more. Check that the audio track is the original language (a dubbed track gives wrong voice and script numbers).
- Reference files never leave `WORK/refs/`: not into a format skill, not onto a picker page, not into a repository.
- Downloading is the user's responsibility; a local file is taken the same way.
- Long references (over 3 min): measure the whole file for the script, and an excerpt (intro + one chapter + closing, or the first 3 min) for rhythm. Say which.

## 2. Measuring order per reference

```bash
python3 -I $VM/doctor.py
kit probe WORK/refs/ref1/source.mp4                                              # canvas, fps, length
kit still WORK/refs/ref1/source.mp4 --at 5 --grid -o WORK/refs/ref1/grid.png      # read the caption band (canvas px)
kit measure WORK/refs/ref1/source.mp4 --out WORK/refs/ref1/m30 --label ref1 --caption-roi X:Y:W:H --ink-min 200 --fps 30
kit layout WORK/refs/ref1/source.mp4 -o WORK/refs/ref1/layout.png --json WORK/refs/ref1/layout.json
uv run -q --no-project --with numpy python -I $VM/art_kit.py zones WORK/refs/ref1/source.mp4 --json -o WORK/refs/ref1/zones.json
uv run -q --no-project --with numpy python -I $VM/art_kit.py camera WORK/refs/ref1/source.mp4 --measure WORK/refs/ref1/m30 --json -o WORK/refs/ref1/camera.json
uv run -q --no-project --with faster-whisper python -I $VM/script_kit.py transcribe WORK/refs/ref1/audio.16k.wav -o WORK/refs/ref1/transcript.json --lang ko
python3 -I $VM/script_kit.py structure WORK/refs/ref1/transcript.json --json -o WORK/refs/ref1/structure.json
uv run -q --no-project --with numpy python -I $VM/sound_kit.py voice WORK/refs/ref1/audio.16k.wav --words WORK/refs/ref1/transcript.json --json -o WORK/refs/ref1/voice.json
```

- Caption ink: `--ink-min N` counts pixels at least N bright as letters (light letters), `--ink-max N` at most N (dark letters). Pick N between the band's background and the letters: read both on a frame with a caption and one without, e.g. `ffmpeg -ss 5 -i source.mp4 -frames:v 1 -vf crop=W:H:X:Y,format=gray,signalstats,metadata=print -f null -` (`YMIN`/`YAVG`/`YMAX`). On a light background (band ≈ 225-229) with white, outlined letters (255), 200 catches the background: use about 245.
- Then, as the format needs: `art_kit.py textrows` / `artbox` / `stroke` (title and art bands, line width and colour structure), `kit colors`, `sound_kit.py music` (music bands between words), `script_kit.py segments` (long formats: boundary candidates a person confirms).
- Run heavy commands one at a time, each under a `timeout`. Look at the exit code and at `unmeasured`, `warnings` and the per-command doubt keys before using a number.
- A value the tools cannot measure (live-action frozen stretches, 3D field of view, lighting, materials, music mood) is written "not measured" and becomes an `unmeasured` question. It is never guessed.

## 3. The 30 fps grid

Rhythm verdicts put a fixed threshold on the change between consecutive frames, so they move with the frame rate. Our renders are 30 fps (`meta.canvas.fps`), so every reference is measured with `--fps 30` (ffmpeg picks frames, it does not blend). An `--fps` above the file's own rate stops with exit 2. The result records the grid: `canvas.fps` (measured), `canvas.source_fps`, `scan.settings.fps_filter`. Never put a number measured on another grid next to ours. `ambient` (change energy per second) runs at its own analysis rate and compares across grids as it is.

When the format's fps is not 30, measure the references and our episodes at the format's fps (the lower of the two rates) and say so.

## 4. A measure folder

A folder per reference, for example `WORK/refs/ref1/`:

| File | From | Used by |
| --- | --- | --- |
| `source.*`, `audio.16k.wav`, `info.json` | `refs.py fetch` | measuring; `channel.py group` reads `info.json` |
| `m30/measure.json` (+ sheet, strips) | `shorts_kit.py measure --fps 30` | `spec.py draft --measures` (a parent folder of `m30/` is found too), `check.py` |
| `structure.json` | `script_kit.py structure` | `spec.py draft --structure` (sentence counts and lengths) |
| `voice.json` | `sound_kit.py voice` | `spec.py draft --voice`, `voices.py --target` |
| `transcript.json` | `script_kit.py transcribe` | `gate.py g1 --transcripts` (leak check); never copied anywhere |
| `layout.*`, `zones.json`, `camera.json`, … | `art_kit.py`, `shorts_kit.py layout` | reading layout knobs and filling the "seen by eye" table |

All folders of one format must come from one measurer version: `spec.py draft` refuses mixed versions (exit 1).

## 5. A target file (optional)

`spec.py draft --measures` already takes min-max over the measure folders. A target file is needed only to pin a different rule (for example metrics measured on excerpts, or a metric dropped because it is missing in every reference). No tool writes it; write it by hand or with a short script, in the "targets-by-fps" shape `check.py` and `spec.py draft --targets` read:

```json
{"fps": 30,
 "measurer": {"name": "video-measure", "version": "0.1.0", "content_sha256": "<compile.py measurer-hash>"},
 "refs": {"ref1": {}, "ref2": {}, "ref3": {}},
 "targets": {"cuts_per_min": [5.0, 9.7], "caption_hold_median_s": [0.77, 1.88]},
 "targets_59": {}}
```

- A target is `[min, max]` (min of the references to max of the references) or one number. An optional `"samples": {metric: {"ref1": v, …}}` keeps each reference's value; with 3 or more values spanning the range, the scorecard reads that row pass / caution / fail. `targets_59` is an optional second set (an older grid); `check.py --set targets_59` picks it.
- Record the measurer that measured the targets. Its content hash comes from `python3 -I $VF/compile.py measurer-hash <video-measure dir> --profile <profile>`; `compile.py --measured-with <target file>` reads `measurer.content_sha256` from it, or pass the hash with `--measurer-hash`. Without one, a measurer outside git fails G1.
- Never edit a target to make a scorecard pass.

## 6. What to write down

Per reference: id, measured on (date), length, canvas and source fps, the part measured (whole or excerpt), the caption region used, and anything not measured with its reason. These go to `provenance.py --notes` (`refs`) and to the draft report. A channel's name, titles and addresses stay in `WORK` only.
