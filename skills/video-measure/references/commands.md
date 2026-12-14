# Commands

Usage, examples, result keys and limits of every command in this skill.

## Contents

- Running
- What the results carry
- `shorts_kit.py`
  - Measuring on a common frame rate (`--fps`)
  - `ambient`
  - `ambient` result
  - Profiles and `score`
  - `measure` result (`measure.json`)
  - JSON keys of the other `shorts_kit.py` commands
  - `audio` result (also the `audio` block of `measure.json`)
  - `roi` result
  - `track` result
  - `bbox` result
  - `contrast` result
  - `colors` result
  - `layout` result
  - `onsets` result
  - `sync` result
  - `score` result (scorecard JSON, next to the `.md`)
  - How to read the results
  - Verdicts of `onsets`
  - Corrections
- `art_kit.py`
  - `zones` result
  - `textrows` result
  - `artbox` result
  - `stroke` result
  - `camera` result
- `sound_kit.py`
  - `voice` result
  - `voice-rank` result
  - `ab` result
  - `music` result
  - `music-rank` result
- `script_kit.py`
  - `transcribe` result
  - `structure` result
  - `slots` result
  - `segments` result
- `refs.py`
  - `fetch`
  - `list`
- `align_words.py`
- Getting word timings
- `selftest.py` and `doctor.py`
  - `selftest.py`
  - `doctor.py`
- When a tool cannot measure
- No audio, or no timed words: exit 0 or exit 2
- Limits of the tools

## Running

`<skill dir>` is the folder that holds this skill's `SKILL.md`.

```bash
S=<skill dir>/scripts
python3 -I $S/shorts_kit.py <command> …                          # ffmpeg, ffprobe, Python standard library
uv run -q --no-project --with numpy python -I $S/art_kit.py <command> …       # numpy
uv run -q --no-project --with numpy python -I $S/sound_kit.py <command> …     # numpy
uv run -q --no-project --with numpy --with praat-parselmouth python -I $S/sound_kit.py voice … --engine praat
python3 -I $S/script_kit.py structure …                          # structure, slots, segments: standard library
uv run -q --no-project --with faster-whisper python -I $S/script_kit.py transcribe …
uv run -q --no-project --with faster-whisper python -I $S/align_words.py …    # speech recognition needs the extra package
python3 -I $S/refs.py <command> …                                # standard library; URLs go through uv and yt-dlp
python3 -I $S/doctor.py
uv run -q --no-project --with numpy python -I $S/selftest.py                  # without numpy the camera cases are skipped

kit() { timeout 300 python3 -I $S/shorts_kit.py "$@"; }          # a function, if you want it shorter
```

- Every `uv run` line carries `--no-project`. Without it, `uv run` started in a folder that holds a `pyproject.toml` creates a `.venv` and a `uv.lock` in that project. The tools call uv the same way.
- Do not put a whole command in a variable (`KIT="python3 -I …"; $KIT measure …`). zsh does not split the spaces inside a variable, so it fails. Put only the path in a variable, or use a function. Put a `timeout` on heavy commands.
- `-I` keeps other Python files in the working folder from getting in. Always use it when handling downloaded files.
- Options: `<command> -h`.
- Regions are `x:y:w:h` in **the canvas px of that video** (or ratios, with `%` appended). Read them off `still --grid`. Anything counted in frames is in frames of **the grid that was measured**: that video's fps, or the `--fps` grid you gave. `onsets` and `sync` are the exception. They read no video and count frames at their own `--fps`, which is 30 unless you give it. Pass them the fps of the video, or of the grid it was measured on.
- Write result folders and images into a version folder of your work folder or a temp folder. Never write inside the skill folder.

## What the results carry

- `measure.json`, the result of `ambient`, and the JSON results of the newer tools (`art_kit.py`, `sound_kit.py`, `script_kit.py`, `refs.py`, `selftest.py`, `doctor.py`) carry `"measurer": {"name": "video-measure", "version": "<VERSION>"}`. Those of them that were measured from a video also carry `"canvas": {"width": W, "height": H, "fps": F}`, where F is the frame grid that was actually measured. `measure.json` and the result of `ambient` add `canvas.source_fps`, the frame rate of the file. `zones` and `camera` sample frames at intervals, so their F is that sampling rate (`1 / --every`, `1 / --step`), not the file's frame rate.
  - `measurer`: the measurer that wrote the result
    - `name`: `video-measure`
    - `version`: `<VERSION>`
  - `canvas`: the frame that was measured
    - `width`, `height`: W and H
    - `fps`: F, the frame grid that was actually measured
    - `source_fps`: the frame rate of the file (`measure.json` and `ambient` only)
- The JSON that the older `shorts_kit.py` commands write with `-o` (`scan`, `roi`, `audio`, `bbox`, `track`, `sync`, `onsets` and so on) carries neither key. Their output is kept the same as it was before, so that old and new results can be compared key by key.
- `shorts_kit.py --version` prints the version of the measurer.
- `shorts_kit.py` prints Korean (its messages and the scorecard). `art_kit.py`, `sound_kit.py`, `script_kit.py`, `refs.py`, `selftest.py` and `doctor.py` print English.
- The newer tools share one output rule: a summary for people on stdout by default, `-o FILE` writes JSON to a file, `--json` prints JSON to stdout. `shorts_kit.py` does not follow it: its commands write JSON only to a file (`-o FILE`), and in `layout`, where `-o` is the picture, the numbers go to `--json FILE`. Errors go to stderr as `error: …` (`shorts_kit.py` and `align_words.py`: `오류: …`) with exit code 2. A failed check (`selftest.py`, `doctor.py`) exits with 1. Exit code 0 does not mean every value is there: see "When a tool cannot measure".
- A missing package is reported as `error: needs numpy. Run: uv run -q --no-project --with numpy python -I <file> …` with exit code 2, not as a traceback.
- Word-timing files are read in one of these shapes: `[{"word","start","end"}]`, `{"words": […]}`, `{"segments": [{"words": […]}]}`. The short keys `{"w","s","e"}` are read too.

## `shorts_kit.py`

Standard library and ffmpeg only. Any finished file can be measured, whatever tool made it.

| Command | Use | Common options |
| --- | --- | --- |
| `measure VIDEO --out DIR` | Measures one whole video. Writes `measure.json`, `frames.csv`, `sheet.png`, `first3s.png`, `last2s.png` | `--label`, `--caption-roi`, `--ink-min`/`--ink-max`, `--words`, `--speech-only`, `--fps N`, `--no-ambient`, cut thresholds `--cut-score` `--cut-ydif` |
| `score MEASURE_DIR` | Scorecard (`.md` and `.json`) | `--refs DIR…`, `--prev DIR`, `--profile NAME`, `--length auto`/`short`/`long`, `--baseline FILE`, `-o` |
| `ambient VIDEO` | Per-second change energy and slow zooms | `--rate`, `--quiet-max`, `--busy-min`, `--zoom-min-rate`, `--no-zoom`, `-o` |
| `shots MEASURE_DIR` | Per-shot table `shots.md` (a shot is what lies between two cuts): length, mean change, calm frames, mean brightness, changes inside the shot | `--sheet PNG` (one middle frame per shot), `--kinds FILE` (shot number and screen kind per line; gives the time share per kind and the longest run) |
| `layout VIDEO -o PNG` | An overlay of the whole video and numbers: how much contour (edges of text, shapes, art) sits in each of 5 vertical and 3 horizontal bands, the share that is always in the same place, the area used | `--json FILE` (writes the numbers to that file; it does not print them), `--every SEC`, `--thr` |
| `still VIDEO --at SEC -o PNG` | One frame | `--grid` (measuring lines and coordinates), `--safe` (the bands a platform covers), `--safe-zone top,bottom,left,right[,right_from]`, `--profile`, `--crop`, `--scale` |
| `sheet VIDEO -o PNG` | Frames from several times on one image | `--every SEC`, `--n COUNT`, `--times 1.2,3.4`, `--crop`, `--cols` |
| `strip VIDEO --at SEC -o PNG` | A strip of consecutive frames, frame numbers shown | `--before`, `--after` (how many cells before and after, counted in units of `--step`, not in frames), `--step`, `--crop` |
| `compare OURS REF -o PNG` | Strips of two videos side by side. The arrangement is written on the image: normally ours on top and the reference below (the same relative frames stacked), and for a wide region such as a caption row, ours on the left and the reference on the right | `--ours-at`, `--ref-at` (give both), `--ours-crop`, `--ref-crop` |
| `track VIDEO --at SEC --crop REGION` | Entry motion of one element: position, size and opacity per frame, duration, overshoot, nearest easing | `--ink-min`/`--ink-max`, `--diff`, `--before`, `--after`, `--strip` |
| `roi VIDEO --crop REGION` | Change times and hold times of one region, and the kind of each event (appear, change, vanish) | `--ink-min`/`--ink-max`, `--thr`, `--list`, `--fps N` |
| `bbox VIDEO --ink-min N` | The extent text occupied over the whole video (px), the widest and tallest frames, frames that crossed a safe-zone band | `--crop`, `--ink-max`, `--safe-zone` (ratios), `--profile`, `--min-area` |
| `contrast VIDEO --at SEC,SEC --crop REGION` | Contrast ratio of text against the background right behind it | `--text light`/`dark` |
| `colors VIDEO` | Representative colours (HEX) and area share, share of near-black and near-white | `--at`, `--n`, `--crop`, `-k`, `--swatch`, `--delta HEX HEX` (ΔE) |
| `onsets AUDIO --words JSON` | Checks word timings against the pauses found in the audio, gives a verdict (whole shift / words after pauses / cannot tell / drifting / track with music / boundaries do not match) and fixes the timings accordingly | `--fix NEW.json`, `--shift auto`/`MS` (a value added to everything; `0` means do not move the whole), `--n` (anchors required; warns when there are fewer), `--min-pause`, `--tol`, `--spectro DIR`, `--allow-mix`, `--fps N` (30 by default: the frame rate in which offsets are counted as frames; pass the fps of the video or of the grid it was measured on) |
| `sync --captions JSON --speech JSON` | Offset in frames between the time a caption appears and the speech onset. Also checks whether all captions are shifted as a whole. Summary captions (`@`) are left out | `--tol`, `--lead` (frames by which captions come before speech), `--caption-mode stack`/`group`, `--pair-window SEC`, `--fps N` (30 by default: the frame rate of the offsets, of `--tol` and of `--lead`; pass the fps of the video or of the grid it was measured on) |
| `probe` `scan` `audio` | The pieces of `measure` | `scan --fps N`, `audio --speech-only`, `audio --min-gap SEC` (the shortest silence counted as a pause) |

```bash
kit still video.mp4 --at 5 --grid -o grid.png                                    # read the caption band off the grid first
kit measure video.mp4 --out m/v1 --label v1 --caption-roi X:Y:W:H --ink-min 200  # bright text: --ink-min, dark text: --ink-max
kit measure ref.mp4 --out m/R1 --label R1 --caption-roi X:Y:W:H --ink-min 200    # the reference, with the same measurer
kit score m/v1 --refs m/R1 m/R2 -o m/v1/scorecard.md                             # side by side
kit shots m/v1 --sheet m/v1/shots.png                                            # one cell per shot: how much the composition repeats
kit strip video.mp4 --at 8.93 -o strip.png                                       # open a flagged time frame by frame
kit measure new.mp4 --out m/v2 --label v2 --caption-roi X:Y:W:H --ink-min 200    # after a fix
kit score m/v2 --prev m/v1 --refs m/R1 m/R2 -o m/v2/scorecard.md                 # before and after
```

### Measuring on a common frame rate (`--fps`)

`measure`, `scan` and `roi` take `--fps N`. ffmpeg picks frames with `fps=N` (it does not blend them) and everything is measured on that grid.

- An N higher than the file's own frame rate (more than 1.01 times) stops with exit code 2: picking frames cannot make frames that are not there, and repeated frames would inflate the frozen and calm values. Leave `--fps` out, or give the file's rate or less.
- `scan.settings.fps_filter`, the `fps_filter` of a `roi` result and `caption.fps_filter` in `measure.json` hold N, or `null` when `--fps` was not given.
- Frame numbers and times in the result are on the measured grid. `canvas.fps` is that grid. `probe.fps` and `canvas.source_fps` stay the file's own frame rate.
- Rhythm values (frozen stretches, calm share, change events, cuts per minute) are judged with fixed thresholds on the change between consecutive frames, so they move with the frame rate. Compare two videos only after measuring both with the same `--fps` (the lower of the two).
- When you compare, give the same set of values for every video: every rhythm value that was measured (cuts, change events, frozen stretches, calm share), and the median energy per second (`ambient.energy.p50`) whenever `ambient` ran (`measure` runs it unless `--no-ambient`). Name the grid, and say that rhythm verdicts put fixed thresholds on the change between consecutive frames, which is why a common grid is needed.

```bash
kit measure ref_60fps.mp4 --out m/R1-30 --label R1 --fps 30
kit measure ours_30fps.mp4 --out m/v1 --label v1 --fps 30
kit score m/v1 --refs m/R1-30 -o m/v1/scorecard.md
```

`score` checks the grids. The grid of a measurement is `canvas.fps`; an older measurement without `canvas` falls back to `scan.settings.fps_filter`, then to `probe.fps`. When `--refs` or `--prev` is on another grid than ours, the scorecard adds one line under the reference line, `- **격자가 다르다**: 우리 영상은 30fps 격자로 쟀는데 R1 59.94fps 격자로 잰 측정과 견준다. …` ("the grid differs": measure every compared video again with `measure --fps` on one grid), and the JSON adds the key `grid`. When a measurement has no fps record at all, the line is `- **격자를 알 수 없다**: <labels>의 측정에 fps 기록이 없어 …` ("the grid is unknown"). Both are warnings: they change no verdict, no count and no exit code, and without `--refs`/`--prev`, or with every grid the same, the scorecard is exactly as before. Grids within 1% count as the same (59.94 and 60, 29.97 and 30): the same 1% that `--fps` allows for rounding, and the synthetic `fps-pair` case treats 60 and 59.94 fps clips alike; the 10 to 20% shift comes from grids that differ by a factor such as 2.

### `ambient`

```
ambient VIDEO [--rate 10] [--quiet-max 1.0] [--busy-min 10.0] [--zoom-min-rate 0.3] [--no-zoom] [-o FILE]
```

Change energy per second, and slow zooms. The video is sampled at `--rate` (10 fps by default), scaled to an analysis height of 480, the mean luma difference between consecutive sampled frames (YDIF) is taken, and the values are summed for each second. The analysis rate is fixed, so the result does not depend on the source frame rate.

A second is `quiet` when its energy is below `--quiet-max`, `busy` when it is at or above `--busy-min`, and `normal` in between (`--quiet-max` must be below `--busy-min`). A hard cut adds its whole frame difference to the second it falls in, so one cut can make an otherwise calm second `busy`; read `busy` seconds next to the cut list of `scan`. A video with no second of at least half a second gives an empty `seconds` list, `null` shares and the summary `측정할 초 없음`. `measure` runs it by default and stores the result under the `ambient` key of `measure.json` (`--no-ambient` turns that off). When `ambient` values are present, `score` adds rows for them to the side-by-side table.

```json
{"measurer": {...}, "canvas": {...},
 "settings": {"rate": 10, "analysis_height": 480, "quiet_max": 1.0, "busy_min": 10.0, "zoom_min_rate": 0.3},
 "seconds": [{"t": 0, "energy": 0.42, "class": "quiet"}],
 "energy": {"mean": 0.0, "p10": 0.0, "p50": 0.0, "p90": 0.0, "max": 0.0},
 "share": {"quiet": 0.0, "normal": 0.0, "busy": 0.0},
 "zoom": {"method": "radial-fit", "segments": [{"start": 0.0, "end": 0.0, "rate_pct_per_s": 0.0, "direction": "in", "r2": 0.0}],
          "total_s": 0.0, "share": 0.0}}
```

Slow zooms are measured by a radial fit (`zoom.method` is `radial-fit`, or `none` with `--no-zoom`): for pairs of small frames 0.5 s apart, only the pixels that changed are used to fit "the picture spread from the centre by s and shifted by (tx, ty)". Limit: a zoom is missed when something else moves a lot at the same time. Per-shot camera motion is measured by `art_kit.py camera`.

`--rate` refuses only 0 and values that are not numbers. A rate higher than the file's frame rate is accepted (unlike `--fps` of `measure`). The energy of a second is a sum over the sampled pairs in it, so it moves with `--rate`: compare only values taken at the same rate (the last second of a 3 s synthetic clip gave 5.62 at the default rate and 13.39 at `--rate 60` `[measured]`). A second that holds a cut usually comes out `busy`: the cut alone is a large change.

Use it where frozen stretches and change events stop meaning anything: footage whose camera never rests, and comparisons across frame rates. The thresholds are options and are written into `settings`, so say which ones you used when you report a share.

### `ambient` result

The JSON above, key by key (`measure` stores the same block under its `ambient` key):

- `settings`: the thresholds used
  - `rate`, `analysis_height`, `quiet_max`, `busy_min`, `zoom_min_rate`
- `seconds`: one row per second
  - `t`
  - `energy`: the summed change energy (YDIF) of that second
  - `class`: `quiet`, `normal` or `busy`
- `energy`: over the seconds
  - `mean`, `p10`, `p50`, `p90`, `max`
- `share`: share of the seconds in each class
  - `quiet`, `normal`, `busy`
- `zoom`: slow zooms
  - `method`: `radial-fit`, or `none` with `--no-zoom`
  - `segments`: one row per zoom
    - `start`, `end`
    - `rate_pct_per_s`
    - `direction`: `in` or `out`
    - `r2`
  - `total_s`, `share`

### Profiles and `score`

`score --profile <name>` reads the defect standards from `profiles/<name>.json`. `auto` (the default) picks `vertical-short` when the video is taller than wide, `landscape` when wider than tall, `square` when the sides are equal. `--baseline FILE` is still accepted and wins over `--profile`.

`score --length` says whether the video is judged as a short or a long one. `auto` (the default) calls it `long` when it is longer than the profile's `length.long_over_s` (180 s), and `short` otherwise. Pass `--length long` when you score an excerpt of a long format.

For a long video the short-form items that the profile lists under `length.short_only` are not applied: they get the verdict `none`, and the reason cell says `긴 영상이라 숏폼 기준을 걸지 않았다` ("a long video: the short-form standard was not applied"). The scorecard records what it used: the keys `profile` and `length` (`short` or `long`) in its JSON, and the line `- 프로필: <name> (…) · 길이: …` in its Markdown.

That line reads `짧은 것` for short and `긴 것` for long, says in brackets how the profile and the length were decided, and counts the rows that came out as "no standard". A file given with `--baseline` that has no `length` entry is not split by length: its standards are applied as they are, and the line says so. Which item is short-only and why: `references/profiles.md`.

- An item without a standard gets the verdict `none`, is printed as `기준 없음` ("no standard"), and is not counted among fails or warnings. Its reason cell says `이 프로필에 기준이 없다` ("this profile has no standard"). When you report the verdicts, say the profile and the length class the scorecard used, and that rows shown as `기준 없음` are listed as they are and are not counted as fails or warnings. Say too that the scorecard judges defect standards only, and that style values (caption hold time, rhythm, drawing style) can only be judged against a measured reference (`score --refs`).
- Six rows are not profile items and are judged in every profile and at every length: constant frame rate, scan coverage, black frames between cuts, an abrupt end of the sound, flashes, and a missing or silent audio track.
- `bbox` and `still` read the default safe zone from the profile (`--profile`, default `auto`). When the profile has no safe zone, the extent is reported and the intrusion verdict is "no standard". Pass `--safe-zone` to use your own bands.
- The scorecard is in Korean. Sections: `보편 기준` (the profile's standards), `레퍼런스와 나란히` (side by side with references; `스타일 값(견줄 레퍼런스 없음)` when no reference was given), `눈으로 볼 곳` (places to open and look at), `이 표가 말해 주지 않는 것` (what the table does not tell). Its first note says that reading (screens left with only a particle, screens that make no sense), whether the picture fits the sentence, text contrast, caption sync and sound effects were not measured there, and sends you to the items of "references/qa.md". That file is `video-edit/references/qa.md`, the checklist of the editing skill, not part of `video-measure`. This skill does not judge reading, the fit of picture and sentence, or sound effects; text contrast and caption sync it measures with `contrast` and `sync` when you run them. Verdicts: `통과` pass, `주의` go and look, `미달` fail, `참고` information, `해당 없음` not applicable, `기준 없음` no standard.

### `measure` result (`measure.json`)

How to read it and where it breaks: "How to read the results" below and "Limits of the tools" at the end.

The `scan` and `audio` blocks here are also what `scan -o` and `audio -o` write.

- `measurer`, `canvas`: version of the measurer, and `width`, `height`, `fps` (measured grid), `source_fps` (see "What the results carry")
- `label`: the label given with `--label`
- `probe`:
  - `file`, `duration`, `width`, `height`, `fps`, `frames`, `variable_fps`
  - `vcodec`, `acodec`, `pix_fmt`: codecs
  - `sample_rate`, `channels`, `size_mb`, `has_video`, `has_audio`, `md5`
- `scan`:
  - `settings`: the thresholds used
    - `analysis_height`, `cut_score`, `cut_ydif`, `event_delta`, `frozen_eps`, `calm_eps`, `min_still`, `flash_delta`, `black_ymax`, `fps_filter`
  - `cuts`: cut list
    - `frame`, `t`, `ydif`, `score`
  - `cut_count`: count
  - `cuts_per_min`: cuts per minute
  - `cuts_within_0.6s`: pairs of cuts closer than 0.6 s
  - `borderline`: candidates that may or may not be cuts
    - `frame`, `t`, `ydif`, `score`
  - `shot_len`: shot length
    - `median`, `p10`, `max`
  - `events`: change events
    - `frame`, `t`, `kind`, `peak`
  - `event_count`, `events_per_10s`: their count and rate
  - `event_gap`: the gaps between them
    - `median`, `p90`, `max`
  - `event_kinds`: counts by kind
    - `start`, `cut`, `change`
  - `longest_quiet`: the longest stretches without an event
    - `start`, `dur`
  - `frozen`, `calm`: frozen and calm stretches
    - `start`, `end`, `dur`
    - `at_end`: only when the stretch runs to the end of the video
  - `frozen_total`, `calm_total`: their totals in seconds
  - `calm_share`: the share of calm frames
  - `first3s`: the first 3 s
    - `events`, `first_event_t`, `active_share`, `mean_ydif`
    - `first_frame_yavg`, `first_frame_ymax`: first-frame brightness
    - `first_frame_black`
  - `end`: the ending
    - `hold`, `last_event_t`, `last_frame_black`
  - `flashes`: flashes
    - `frame`, `t`, `jump`
  - `black_runs`, `black_inserts`: runs of black frames, and black frames squeezed between cuts
    - `start_frame`, `frames`, `t`, `where`
  - `frames_read`, `coverage`, `mean_ydif`, `ydif_p5`: how much of the video was read and the overall change level
  - `events_per_word`, `cuts_per_word`: only with `--words`
- `audio`: the `audio` result below
- `caption`: only with `--caption-roi`
  - `roi`
    - `x`, `y`, `w`, `h`
  - `fps_filter`, `mode`, `threshold`, `threshold_auto`, `median_ydif`
  - `events`
    - `frame`, `t`, `settle_frame`, `anim_frames`, `peak`, `ink_before`, `ink_after`, `kind`
  - `change_count`, `changes_per_sec`
  - `hold`
    - `median`, `p10`, `share_le_0.3s`, `share_ge_1s`, `max`
  - `anim_frames`
    - `median`, `p90`
  - `changes_at_cut`
  - `changes_per_word`: only with `--words`
- `ambient`: unless `--no-ambient`; the `ambient` result above
- `speech`: only with `--words`
  - `words`, `words_per_sec`, `chars`, `chars_per_sec`
  - `last_word_end`
  - `after_speech`: how long the video goes on after the last word

### JSON keys of the other `shorts_kit.py` commands

These are the files written with `-o` (and `layout --json`). They carry neither `measurer` nor `canvas`.

### `audio` result (also the `audio` block of `measure.json`)

How to read it and where it breaks: "How to read the results" below and "Limits of the tools" at the end.

- `has_audio`, `silent`, `duration`, `lufs`, `lra`, `true_peak`, `first_sound`, `tail_silence`, `abrupt_end`, `end_level`, `level_spread`
- `momentary`
  - `p10`, `p50`, `p90`
- `pauses`: each pause
  - `start`, `end`, `dur`: in s
- `pause_stats`: counts the pauses
  - `count`
  - `longest`: in s
  - `over_0.5s`: how many last 0.5 s or more
  - `total`: in s
- `speech_onsets_from_pauses`, `speech_onset_method`, `silence_db`, `min_gap`, `speech_only`
- `speech_onset_threshold_db`: only when `speech_onset_method` is `rms` (with `--speech-only`): the threshold fitted to the speech level
- `note`: appears only in the two cases described under "How to read the results".

### `roi` result

How to read it and where it breaks: "How to read the results" below and "Limits of the tools" at the end.

- `roi`: in canvas px
  - `x`, `y`, `w`, `h`
- `fps_filter`
- `mode`
- `threshold`
- `threshold_auto`: whether `threshold` was chosen automatically
- `median_ydif`
- `events`: per event (as in `caption.events` of `measure.json`)
  - `frame`, `t`, `settle_frame`, `anim_frames`, `peak`, `ink_before`, `ink_after`, `kind`
- `change_count`
- `changes_per_sec`
- `hold`
  - `median`, `p10`, `share_le_0.3s`, `share_ge_1s`, `max`
- `anim_frames`
  - `median`, `p90`

### `track` result

How to read it and where it breaks: "How to read the results" below and "Limits of the tools" at the end.

- `video`
- `roi`
  - `x`, `y`, `w`, `h`
- `mode`
- `scale`: analysis scale
- `fps`
- `at_frame`: the frame of `--at`
- `appear_frame`: the first frame the element was caught
- `frames`: per frame
  - `frame`
  - `ink`
  - `before`: whether the frame lies before `--at`
  - `x`, `y`, `w`, `h`, `cx`, `cy`: position and size
  - `alpha`: opacity 0 to 1
  - `edge`: when it touched the region's edge
- `series`:
  - `cx`, `cy`, `w`, `h`: each with
    - `start`
    - `end`
    - `delta`: end minus start
    - `settle_frame`
    - `frames`
    - `overshoot`: share by which it went past the end value
    - `values`
    - `easing`: candidate curves
      - `name`, `error`, `frames`
  - `w`, `h`: add
    - `scale_from`: start size ÷ end size
  - `alpha`:
    - `start`
    - `full_frame`: first frame at full opacity
    - `frames`
    - `values`
- `notes`: a list of Korean warnings
  - fewer than 3 frames caught
  - something caught before `--at`
  - the element touching the region's edge
  - values that never settled
  - position and size settling on different frames
- `flooded`: `true` when the element touched the edge in several places, so the background was caught with it; then the series are not to be used

### `bbox` result

How to read it and where it breaks: "How to read the results" below and "Limits of the tools" at the end.

- `video`
- `size`
- `roi`: the area searched, in canvas px
  - `x`, `y`, `w`, `h`
- `frames`: frames read
- `frames_with_ink`
- `union`: the box of everything caught
  - `x1`, `x2`, `y1`, `y2`
- `margin_px`
  - `left`, `right`, `top`, `bottom`
- `widest`: the box of the widest frame
  - `frame`, `t`, `x1`, `x2`, `y1`, `y2`, `w`
- `tallest`: the box of the tallest frame
  - `frame`, `t`, `x1`, `x2`, `y1`, `y2`, `h`
- `profile`: the profile whose safe zone was used
- `scale_to_1080_wide`: only with the `vertical-short` profile
- `at_1080_wide`: rescaled to a canvas 1080 px wide; only with the `vertical-short` profile
  - `widest_w`, `tallest_h`, `margin_left`, `margin_right`
- `safe_zone_px`: the bands in px, `null` without a safe zone
  - `top`, `bottom`, `left`, `right`
  - `right_from`: where the right band starts
- `violations`: per band
  - `<band>`: the name of the band (Korean)
    - `frames`, `first_t`, `worst_px`, `worst_t`
- `safe_zone_verdict`: `judged`, or `none` when the profile has no safe zone and none was given

### `contrast` result

How to read it and where it breaks: "How to read the results" below and "Limits of the tools" at the end.

A list with one row per time:

- `at`
- `roi`
  - `x`, `y`, `w`, `h`
- `text`: `light` or `dark`: which side was taken as text, from `--text` or guessed
- `text_hex`
- `background_hex`
- `ink_share`: share of the region taken as text; under 0.02 or over 0.6 the region is wrong
- `ratio_typical`
- `ratio_worst10`: the contrast ratio of the worst 10%
- `verdict`: `pass` when the worst 10% reach 4.5, `warn` when only the typical value does, `fail` otherwise

### `colors` result

How to read it and where it breaks: "How to read the results" below and "Limits of the tools" at the end.

- `frames`: how many frames were sampled
- `times`
- `colors`: per colour
  - `hex`, `share`, `luma`
- `near_black_share`, `near_white_share`

### `layout` result

How to read it and where it breaks: "How to read the results" below and "Limits of the tools" at the end.

- `file`, `samples`, `every`
- `threshold`: the brightness difference taken as contour, `--thr`
- `vertical_fifths`, `horizontal_thirds`: contour share per band
- `center`: `[x, y]` as ratios
- `fixed_share`: contour always in the same place
- `occupied_share`: area used

### `onsets` result

How to read it and where it breaks: "How to read the results" below and "Limits of the tools" at the end.

- `fps`
- `quiet_threshold_db`
- `anchors`: one row per word after a pause
  - `index`
  - `word`
  - `aligned`: the word time
  - `energy_onset`: where the sound starts again
  - `pause_start`
  - `pause_before`
  - `raw_diff_ms`
  - `diff_ms`: after the whole shift is removed
  - `diff_frames`
- `pauses_found`
- `pauses_without_word`
- `pauses_inside_word`: words stamped across a pause
- `global_shift_ms`
- `shift_decision`
- `shift_removed_ms`
- `shift_support`
  - `pauses_explained`, `at_zero`, `pauses`
- `last_word_end_minus_last_sound_ms`
- `median_diff_ms`
- `max_abs_diff_ms`
- `outside_tolerance`
- `poor_fit`
- `suggest_shift_ms`
- `speech_to_floor_db`: how far the loud speech (90th percentile of the level) stands above the floor of the pauses (5th percentile), in dB
- `looks_mixed`: `true` below 30 dB
  - `looks_mixed` is `true` for a track with music or noise; `--fix` is refused
- `drift_suspected`: only when the offsets drift
  - `total_ms`, `from`, `to`, `points`
- `fixed`: only with `--fix`
  - `index`, `word`, `from`, `to`
- `fix_skipped`: only with `--fix`; how many words it left alone

The verdict itself is printed, not stored.

### `sync` result

How to read it and where it breaks: "How to read the results" below and "Limits of the tools" at the end.

- `direction`: `mutual_nearest` when the speech side is an `audio` result (starts after pauses), `captions_to_speech` when it is a word list
- `fps`
- `tolerance_frames`
- `target_lead_frames`
- `count`
- `within`
- `share_within`
- `median_diff_frames`
- `worst`, `rows`: the rows (`worst` holds the 8 farthest)
  - `caption_t`, `speech_t`, `text`, `diff_frames`

### `score` result (scorecard JSON, next to the `.md`)

How to read it and where it breaks: "How to read the results" below and "Limits of the tools" at the end.

- `universal`: rows
  - `group`, `name`, `value`, `standard`, `verdict`, `note`
- `compare`:
  - `group`
  - `name`
  - `unit`
  - `ours`
  - `refs`
  - `band`: the range of the references
  - `verdict`
  - `prev`: the value of `--prev`
- `grid`: only when `--refs` or `--prev` was given and a grid differs or is unknown (see "Measuring on a common frame rate")
  - `ours`: the grid fps of our measurement
  - `differ`: `label` and `fps` of each measurement on another grid (`--prev` is labelled `<label>(이전 판)`)
  - `unknown`: labels of measurements with no fps record (`우리 영상` for ours)
- `eyes`: places to look at
  - `t`, `why`
- `profile`
- `length`

### How to read the results

- **Change events** are the moments a new stimulus appears on screen: a cut, something starting to move after being still, a big jump in the middle of a motion. The "change gap" is the time between events. When it is long the video feels slow.
- **Calm frame share** is the share of frames that are almost the same as the frame before. It means something only for graphics-based videos.
- **Frozen stretches** are stretches where the pixels hardly change (mean change 0.1 or less). An emphasis mark that pulses very faintly still counts as frozen. One-frame wobbles put in by the encoder are joined into the same stretch. When one is flagged `주의`, open it with `strip` and see whether it really looks frozen.
- `borderline` in `measure.json` lists candidates that may or may not be cuts. Look at them first when you tune the cut thresholds.
- The region given to `track` must hold exactly one element, and all of its range of motion. For captions whose words pile up, narrow the horizontal range so that only that word is inside, or measure the last word of the group. Get the entry time from `roi --list` or from the caption table. When the warning says the element touched the edge, fix the region and measure again.
- The (duration, easing) pair that `track` prints is one of several descriptions that reproduce the per-frame values. A strongly decelerating easing has a tail of less than 1 px, so the "visible change" comes out shorter than the real duration. After implementing, measure again with the same command and judge by whether the per-frame values match.
- The region given to `contrast` should wrap one block of text. Judge by the "worst 10%" value. Read the coordinates from `still --grid`, and before measuring check with `still --crop <region>` that the text is inside. When the "text area" is under 2% or over 60% the region is wrong: a warning is printed and that value must not be used. In a video that mixes short and long captions, one region lets background into the short ones. Measure per caption (or only the five brightest scenes) with that caption's own extent.
- A high "contour always in the same place" in `layout` means the arrangement stays the same when the scene changes (this includes fixed things such as a header band, a caption box or a source line). A band near 0% is empty for the whole video. There is no good or bad value. Measure a reference with the same command and compare. Live action has contour everywhere, so the numbers mean little there.
- `shots` cannot tell screen kinds apart. Look at the `--sheet` image, write a file with one line per shot such as `1 chart`, `2 person`, and run it again with `--kinds`. Choose kind names that fit the video (person, chart, text card, illustration, source screen and so on). Use the same names for the references, or the shares cannot be compared.
- The bands of `still --safe` come from the profile's safe zone. For `vertical-short` they cover the whole top, bottom and left, and on the right only the part below 40% of the frame height (where the buttons are). They are rough values. When the project or channel has its own bands, pass them with `--safe-zone`.
- "Length after the last word" in the scorecard appears when `measure --words` was given: it is how long the video goes on after the last word ends. Without word timings only the "end hold" (how long the picture stands still) is measured, and that comes out as 0 s when the camera or the background moves on the end screen.
- `audio --speech-only` measures again with a 0.1 s criterion when no pause is found at 0.25 s. The output says which criterion was used (`audio.min_gap`), and `audio.note` reads `쉼이 0.25초 기준으로는 하나도 없어 0.1초 기준으로 다시 쟀다(빠르게 읽은 녹음).` ("no pause at 0.25 s, measured again at 0.1 s: a fast read").
- Without `--speech-only`, when no pause is found at all, `audio.note` reads `무음 구간이 잡히지 않았다. 음악이 깔린 믹스라면 정상이다. 쉼과 말 속도는 말소리만 있는 트랙으로 다시 잰다(--speech-only).` ("no silence found: normal for a mix with music; measure pauses and rate on a speech-only track"). Without either case there is no `note` key. The second note is left out on a track with no sound at all (`audio.silent` is `true`).
- When `--min-gap` is given, only that value is used. With `--speech-only` the "places where speech starts again" that `sync` uses (`speech_onsets_from_pauses`) are measured separately, by the same method as `onsets` (a threshold fitted to the speech level, pauses of 0.1 s or more).
- So the two tools have the same number of anchors, and that number can be larger than the "N pauses" printed next to it, which is a statistic at the fixed −35 dB threshold (a sample: 28 pauses, 38 onsets `[measured]`). In a mix with music no pause is found at the default threshold, because the floor of the gaps in the speech is the music.
- Raise the threshold, for example `--silence-db -20 --min-gap 0.08`, check a few of the pauses it finds in a spectrogram or with `strip`, and then use them as `[estimated]`.
- When `sync --speech` is given an `audio` result, only the very first speech and the starts after pauses become anchors.
- `sync` then pairs each "start after a pause" with the nearest caption appearance (`--pair-window`, 0.25 s by default) and prints three numbers: paired places that are within tolerance / "starts after a pause" with no partner (for captions that appear word by word these are misalignments; for captions that appear as groups they are pauses in the middle of a group and are normal) / caption appearances that are not after a pause and so were not checked.
- Before pairing it checks whether all captions are shifted as a whole and, if they are, says by how many frames on the first line.
- `sync --captions` accepts: a `*.times.json` written next to an ASS caption file by the editing skill's caption tool (these are the times text actually appears on screen, so it is the most accurate), a `roi --list -o` result, `measure.json` (when a caption region was given), a scene timeline, or a caption table. A caption table does not say how it is shown, so tell it with `--caption-mode` (`stack`: word by word, `group`: at the start of the group).
- Events from `roi --list` carry a kind when the text was isolated by brightness: `appear` (text on an empty region), `change`, `vanish`. The kind is decided from the ratio of the amount of text before and after, so it does not depend on the frame size.
- A just-appeared text that pops and settles is merged into the previous event (only when the changed pixels are half or less of the first appearance and the amount of text stays almost the same; a one-character word added to a long line increases the amount of text, so it is counted on its own).
- When a short caption appears in the very frame a long one disappears, the event is `change`, not `vanish` (newly lit pixels of half or more of the remaining text count as an appearance). `sync` does not count `vanish` as a caption appearance, and hold times do not include the empty time after a caption vanished.
- `bbox` isolates text by brightness only. It is most accurate on a test burn with only the captions on a flat background. On a real video, give it just the caption region with `--crop`, and throw away values from scenes whose background is as bright as the text. Pixel values are in the px of the video that was measured, so a half-size preview gives half the numbers. The output also carries the same values rescaled to a canvas 1080 px wide; use that column only when your targets are written for a canvas of that width. `--safe-zone` takes ratios (0 to 1).
- `measure --caption-roi` warns when many caption changes fall on the same frame as a cut (±1). With white captions over bright live action, the bright pixels of the background change at every cut and are easily counted as caption changes. Open a few with `roi --list` and `strip`, count the real captions, and write the corrected values into `corrections.json`.
- A region (`--crop`, `--caption-roi`) that goes outside the frame stops with an error. Read the coordinates again with `still --grid`.
- First sound, tail silence and "abrupt end" are measured in 10 ms steps. An ending is "abrupt" when the tail silence is under 0.2 s and the last 0.1 s is within 6 dB of the level of the body.

### Verdicts of `onsets`

`onsets` finds the pauses in the audio, compares them with the word timings and says one of the following. `--fix` then acts on that verdict. The whole shift is estimated on its own, before nearby words are paired: the tool looks within ±1 s for the shift that explains most of the pauses and checks that the end of the last word points the same way.

| Verdict | Meaning | What `--fix` does |
| --- | --- | --- |
| Everything is N ms late (or early) | Most pauses fit only when the word timings are moved by that much, and the end of the last word is off in the same direction. It is called a whole shift only when the two agree within 60 ms | Moves everything first, then fits the words after pauses |
| N words after pauses are off | The whole is right; only words after pauses are early | Moves the start of each such word to the time the sound starts again, and pulls the end of the word before it back to the start of the pause |
| Cannot tell | The shift the words after pauses point to and the shift the end of the last word points to differ by more than 60 ms. Either everything is shifted and a breath or a music tail hangs on the end of the recording, or the whole is right and only the words after pauses were stamped late | Fixes nothing and refuses (a fix in the wrong direction breaks words that were right). Look at a few words that are not after a pause in the spectrogram and add `--shift <ms>` (everything is shifted) or `--shift 0` (only words after pauses are off) |
| Drifting | What is left of the offset of words after pauses grows in one direction over time by more than 60 ms. The timings come from audio at another speed or frame rate | Refuses. Extract the word timings again from the same audio file (add `--shift 0` only after the spectrogram shows there is no drift) |
| Track with music or noise | The span between the speech level and the floor of the pauses is narrower than 30 dB. The pauses found may be the dynamics of the music | Gives the verdict as `[estimated]` and refuses (it fixes only with `--allow-mix`, and the result is `[estimated]`). Get a speech-only track |
| Word boundaries do not match the pauses | More than 30% of the pauses fall in the middle of a word or have no partner. Words are missing, or the timings belong to another recording | Does not fix. Extract the word timings again |
| All within tolerance | The words after pauses are right | Nothing to move |

- Short words stamped entirely inside a pause are divided again, together with the word after them, in proportion to their character counts (`"src": "snap-interp"`; an estimate). Places where moving would break the word order, or would need a move of more than 0.5 s, are skipped and counted. The original file is never touched (giving the same path as the original is refused).
- Running `onsets` again after `--fix` and getting "0 places" is not verification. The timings were fitted to those same pauses, so of course they fit. The reason to run it again is to see whether pauses in the middle of a word, or pauses without a partner, remain. Whether the timings match the sound is checked by measuring the burned picture against the sound with `sync`, and by ear.
- Words that follow each other without a pause are not checked by this method. Where a word boundary sits in a gap shorter than 0.1 s (a stop consonant, a short breath after a comma) and was stamped 0.1 to 0.2 s early, it stays that way: 6 places in a sample of 126 words `[measured]`. In the spectrogram (`--spectro`) look at a few places where the red line (the word time) is off the left edge of the block of sound, and put 2 or 3 fast phrases on the list of things to check by ear in the preview.
- A whole shift under 50 ms is not treated as a shift. Then only the words after pauses are fitted and the rest stay as they are (within the ±2 frame tolerance).
- It is normal for the number of words moved to be larger than the "outside ±2 frames" count on the verdict line (a sample: 22 off, 39 moved `[measured]`). A word after a pause that is within tolerance but more than half a frame off is fitted to the sound too, and words stamped inside a pause are divided again together with the word that follows.
- Each word keeps its origin in `src`: `match` (as recognised), `interp` (filled from its neighbours because the script and the recognised text differ), `…+snap` (a word after a pause, moved to the sound), `snap-interp` (a stretch after a pause divided again by character count; an estimate).
- `align_words.py` applies this correction by default (`--no-snap` turns it off). When the verdict is "cannot tell", "drifting", "track with music or noise" or "boundaries do not match", it does not correct and says why (`time_fix.applied` is `false` in the JSON). Then check with `onsets` and run `--fix` separately. The state before the correction (the whole shift, the number of early words) stays in the output and in `time_fix`.
- Words whose script text differs from the recognised text, such as numbers and loanwords (`"src": "interp"`), are values divided up from their neighbours and are easily wrong. When such a word is an emphasised word, check it in the spectrogram yourself.
- Where one word is stamped long across a pause ("a pause inside a word"), the lengths stamped before and after the pause are compared with the character counts, and the word is taken as "spoken after the pause" and moved only when the later side clearly fits better. When that cannot be told, the word is not moved and is listed in the output. Look at that place in the spectrogram.
- On a track with music, pauses are not found, or the dynamics of the music are taken for pauses (in one mixed reference 36 "pauses" were found `[measured]`). `onsets` recognises such a track by the span between the speech and the floor, and refuses `--fix`.

### Corrections

When you have checked a value by eye and it is wrong (a false cut, a background change counted as a caption change), leave `measure.json` as it is and put a `corrections.json` in the same folder:

```json
{"scan.cuts_per_min": 57.7, "scan.shot_len.median": 0.95, "caption.changes_per_sec": 1.12, "caption.hold.median": 0.83, "_why": "two axe swings were detected as cuts"}
```

- A path is the keys of `measure.json` joined with dots. Only numbers that already exist can be overridden. A mistyped path, or a path that points at a list, stops with an error.
- **Remove a false cut by its time**: `"_drop_cuts": [12.37, 15.63]`. Each time must match a time in `scan.cuts` of `measure.json` (±1.5 frames). That cut is dropped and the cut count, cuts per minute, shot lengths and "two cuts within 0.6 s" are worked out again. Overriding numbers alone leaves the shot table of `shots` unchanged, so use this way whenever a cut is wrong.
- `score` and `shots` read the file, override the measured values and say at the top what was overridden.
- Use this when changing the cut thresholds (`--cut-score` and the others) cannot separate false cuts from real ones because their scores overlap.

## `art_kit.py`

Needs numpy. Everything is in the canvas px of the measured video. The thresholds not explained here are described in each command's `-h`.

```
zones    VIDEO [--every 0.5] [--tol 6] [--delta 14] [--min-area 0.002] [-o F] [--json]
textrows VIDEO --at T [T ...] [--roi x:y:w:h] [--ink-max 110 | --ink-min N] [--min-rows 3] [-o F] [--json]
artbox   VIDEO --at T [T ...] --roi x:y:w:h [--delta 14] [-o F] [--json]
stroke   VIDEO --at T --roi x:y:w:h [--dark-max 140] [--max-run 40] [--top 8] [-o F] [--json]
camera   VIDEO [--measure DIR_OR_JSON] [--cuts t1,t2,...] [--step 0.2] [--grid 8] [-o F] [--json]
```

| Command | Finds |
| --- | --- |
| `zones` | What sits in the same place with the same shape for the whole video (a title chip, a header band, a corner mark), and the horizontal bands that stay empty to the end. Frames are sampled every `--every` seconds |
| `textrows` | The text rows in the given frames. Dark text: `--ink-max`; bright text: `--ink-min` |
| `artbox` | The extent of the art inside a region, frame by frame |
| `stroke` | Stroke width, from the lengths of runs of dark pixels, and the colour structure of the region |
| `camera` | The global motion of each shot: does the whole picture slide, grow or turn |

```bash
art() { timeout 300 uv run -q --no-project --with numpy python -I $S/art_kit.py "$@"; }
art zones ref.mp4 -o m/R1/zones.json
art textrows ref.mp4 --at 4.0 9.5 21.0 --roi X:Y:W:H -o m/R1/textrows.json
art artbox ref.mp4 --at 4.0 9.5 21.0 --roi X:Y:W:H -o m/R1/artbox.json
art stroke ref.mp4 --at 9.5 --roi X:Y:W:H -o m/R1/stroke.json
art camera ref.mp4 --measure m/R1 -o m/R1/camera.json
```

Every result records what it used in `settings` (listed in each result section below).

About `zones`:

- The video is sampled every `--every` seconds at a reduced size, 400 frames at most. For a long video the interval is stretched, and `settings.every` says what was used.
- `ever_used_share` is the share of the frame that was ink at least once. `never_used_rows` are the horizontal bands (at least 1% of the height) in which ink never showed on more than 0.5% of the width.
- A pixel is fixed when it was ink in at least 95% of the sampled frames and its brightness stayed within `--tol`. Fixed pixels are grouped into boxes, boxes smaller than `--min-area` are dropped, and the largest comes first. A mark that appears late or blinks is not fixed.
- It assumes a background that is flat or changes only from top to bottom. On live action or 3D, do not trust `fixed`. A frame with too few even rows falls back to the plain row median as background; `background_fallback_frames` counts those frames. When half of the frames or more fall back, `fixed`, `never_used_rows` and `ever_used_share` are `null` and `unmeasured` says why.
- When the fixed zones add up to more than half of the frame, `suspect` is set: a patterned background may have been read as a fixed zone.
- A fixed band that runs from edge to edge must be thinner than 15% of the height. A thicker one is read as background: its rows are listed in `band_as_background` and also stay in `never_used_rows`, so a row there may be a coloured band, not an empty row.
- Negative `--tol` or `--delta` stops with exit code 2.
- The edges of a box are refined on one full-size frame. If something else is drawn within 5 px of the fixed element in that frame, the box comes out that much wider.

About `textrows`, `artbox` and `stroke`:

- They separate ink from background by brightness, so they work on flat graphics with a plain background, not on photographs. Give them times at which the thing you measure is fully on screen, and check each time with `still`. A negative `--at` stops with exit code 2.
- A band marked `clipped` or a box with `clipped_sides` touches the edge of `--roi` and may be cut off: widen the region and measure again before using its size.
- `textrows --ink-max N` counts gray values of `N` or less as ink. A row is a text row when it holds at least `max(2, 0.5% of the region's width)` ink pixels (`settings.min_ink_per_row`). `line_pitch` runs from the top of one band to the top of the next.
- `artbox` compares every row with the median of that row inside `--roi`. When the art covers more than half the width of a row, that row flips: the background is read as ink and the box reaches the edge of the region. Give a region in which the background is the larger part of every row. `zones` estimates the background in another way and does not have this limit.
- `stroke` measures horizontal runs of dark pixels only, which is the thickness of strokes that stand upright. Runs longer than `--max-run` (a stroke that lies flat, a filled area) are left out. In `colors`, a colour within 6 per channel of a more frequent one is merged into it, because compression splits one flat fill into several near colours. The hex is that of the most frequent colour.

About `camera`:

- Shot boundaries come from `--cuts`, or else from a measure folder or `measure.json` (`--measure`, its `scan.cuts`). With neither, the whole video is one shot.
- `kind` is one of `static`, `pan`, `zoom`, `rotate`, `mixed`, `unknown`. `moving_share` is the share of the sampled frame pairs in which the picture moved; under 10% the shot is `static`. A shot is `mixed` when a second kind of motion is more than 35% as large as the largest one.
- Units and signs: `pan.dx_per_s` and `pan.dy_per_s` are both fractions of the frame width per second, positive when the content slides to the right or down (negative `dx_per_s`: the content slides to the left). `zoom_pct_per_s` is how many percent larger the picture is one second later (positive: it grows). `rotate_deg_per_s` is positive for a clockwise turn on screen.
- A moving pair whose two neighbours were both read and both held still is a jump (a cut that was not given, a flash), not camera motion. It is left out, counted in `jumps`, and the shot gets `suspect` (the summary prints a `note:` line when no cuts were given). Limit: a real camera move shorter than about 0.4 s (one pair at `--step 0.2`) is dropped the same way. Negative cut times stop with exit code 2.
- When the estimate cannot be trusted (`confidence` under 0.4, or fewer than two usable frame pairs) the shot is `unknown`, its values are `null` and its `unmeasured` says why. A person then looks at the shot sheet (`shorts_kit.py shots --sheet`) and writes the kind of camera move for that shot. `summary.unknown_shots` says how many there are.
- `confidence` says how well the blocks of the picture agree on one motion. It is not a hit rate.
- Flat 2D art (shapes on a plain background) comes out `unknown`: too few blocks hold a corner to follow. Measure the slow zoom of flat 2D with `shorts_kit.py ambient` instead.
- Thin stripes that turn (moiré), and a turn of more than about 4° between two sampled frames (around 20°/s at `--step 0.2`), lower `confidence` and end as `unknown`. For a fast rotation make `--step` smaller.
- An object that moves on its own across more than half of the frame can be read as the camera.
- Still overlays (a title band, a panel, a caption box) and slow motion: between two frames 0.2 s apart a slow motion shifts the blocks by less than the agreement distance (0.75 px at analysis size), so a block that holds still also fits the motion and pulls its size toward 0. A shot whose motion shifts the farthest block by less than 1.5 px per pair (every still shot too) is therefore measured again over frame pairs further apart (`settings.slow_pair_gap_s`, 1.4 s on a vertical frame, 0.8 s on a landscape or square one: the gap in which the slowest motion that counts as moving shifts the frame edge by 1.5 px). There the still blocks fall outside the motion. When those pairs can be trusted, the values of the shot come from them and `pair_gap_s` says so; `still_share` is the share of blocks that held still outside the motion. A pair that spans a jump is left out; there `jumps` counts only the jumps that shift the farthest block by 1.5 px or more (the ones left out of the longer pairs), so smaller jumps and `suspect` drop out. When the shot is shorter than that gap, or those pairs cannot be trusted, the values stay those of the short pairs and `slow_unchecked` says so: a still overlay may have pulled the size toward 0, and the kind may be wrong too (read as `static` or `pan`, a slow zoom under overlays can come out as `pan`). When the short pairs moved but over the longer gap the still blocks win, the two cannot be told apart (still overlays over a moving part, or a picture that does not move as one: depth in 3D, a moving subject), so the short values are kept and `slow_unchecked` says so. On a shot marked `slow_unchecked`, `still_share` is `null`: short pairs cannot tell a still block from a slow motion, so they would always give 0. Every still shot shorter than that gap (1.4 s vertical, 0.8 s landscape or square) is marked too, so the mark is common on short shots: a `static` with `slow_unchecked` means "slow motion was not checked", not "there is no slow motion". `summary.slow_unchecked_shots` counts the marked shots. Limit: a picture that moves only in part (a subject that grows on a still background) is not a camera move, and the still part wins when it is larger.
- With a 59.94 fps source the sampled frames are up to half a frame (8 ms) off their nominal times. The speed of a single pair wobbles by about 4%; a shot value is a median and wobbles less.
- It is checked against synthetic videos in which ffmpeg slides, scales and rotates the whole picture, also a slow zoom under still overlays (`selftest.py`, cases `camera-*`): the kind must match and the size must be within ±25%.
- It does not measure field of view, lighting or materials. How these numbers map to the controls of a 3D camera rig has not been established.


### `zones` result

How it measures and its limits: the text under ## `art_kit.py` above (the table, and the "About" or "Reading the results" notes that name `zones`).

- `settings`:
  - `every`
  - `tol`
  - `delta`
  - `min_area`
  - `analysis_size`: the reduced frame size
  - `present_min`: 0.95, the share of frames a fixed pixel must be ink in
  - `background`: how the background was estimated
- `fixed`: `[{"x","y","w","h","share"}]`
  - `x`, `y`, `w`, `h`, `share`
- `never_used_rows`: `[[y0,y1]]`
- `ever_used_share`
- `frames_sampled`
- `background_fallback_frames`
- `unmeasured`: when in doubt
- `suspect`
- `band_as_background`: below

### `textrows` result

How it measures and its limits: the text under ## `art_kit.py` above (the table, and the "About" or "Reading the results" notes that name `textrows`).

- `settings`:
  - `roi`
  - `ink`: the rule, such as `gray >= 200`
  - `min_rows`
  - `min_ink_per_row`
- `frames`: `[{"t","bands":[[y0,y1]],"x":[x0,x1],"width","center_x"}]`
  - `t`, `bands`, `x`, `width`, `center_x`
  - `clipped`: `true` on a frame whose band touches the top or bottom of `--roi`
- `summary`
  - `max_width`, `line_pitch`, `glyph_h`
  - `clipped`: `true` when a band of any frame is `clipped` (its rows are in these values)
- `unmeasured`: when ink covers most of the region

### `artbox` result

How it measures and its limits: the text under ## `art_kit.py` above (the table, and the "About" or "Reading the results" notes that name `artbox`).

- `settings`:
  - `roi`
  - `delta`
  - `background`
- `frames`: `[{"t","x0","x1","w","cx","y0","y1","h"}]`
  - `t`, `x0`, `x1`, `w`, `cx`, `y0`, `y1`, `h`
  - `clipped_sides`: for example `["left"]`, on a box that touches sides of `--roi`
- `summary`
  - `w_range`, `h_range`
  - `clipped`: `true` when a box of any frame has `clipped_sides` (it is in these ranges)
- `unmeasured`: when a box touches all four sides

### `stroke` result

How it measures and its limits: the text under ## `art_kit.py` above (the table, and the "About" or "Reading the results" notes that name `stroke`).

- `settings`:
  - `t`
  - `roi`
  - `dark_max`
  - `max_run`
  - `color_merge`: 6
- `run_median`
- `run_mode`
- `run_q25`
- `run_q75`
- `samples`
- `colors`: `[{"hex","share"}]`
  - `hex`, `share`
- `unmeasured`: when no dark run fits inside the region the run values are `null` and `unmeasured` says why

### `camera` result

How it measures and its limits: the text under ## `art_kit.py` above (the table, and the "About" or "Reading the results" notes that name `camera`).

Read it like this: `pan.dx_per_s` and `pan.dy_per_s` are fractions of the frame width per second, positive when the content slides to the right or down (negative `dx_per_s`: the content slides to the left, as when the camera pans to the right). `zoom_pct_per_s` is how many percent larger the picture is one second later (positive: it grows), and `rotate_deg_per_s` is positive for a clockwise turn on screen. Give the unit and the meaning of the sign with the number. Field of view, lighting and materials are not measured: say so when the camera is the question.

- `settings`:
  - `step`
  - `grid`
  - `analysis_size`
  - `static_below_widths_per_s`: slower than this share of the width per second counts as still
  - `confidence_min`: 0.4
  - `cuts_from`: `--cuts`, `--measure` or none
  - `slow_pair_gap_s`: seconds between the two frames of the pairs a slow shot is measured again over
- `shots`: one row per shot
  - `i`, `start`, `end`, `kind`
  - `pan`
    - `dx_per_s`, `dy_per_s`
  - `zoom_pct_per_s`, `rotate_deg_per_s`, `moving_share`, `confidence`, `pairs`, `jumps`
  - `pair_gap_s`: seconds between the two frames of the pairs the values come from: `--step`, or `settings.slow_pair_gap_s` for a slow shot measured again
  - `still_share`: over the moving pairs, the median share of the blocks that held still outside the motion (still overlays); 0 when nothing moved, `null` on an `unknown` shot and on a shot marked `slow_unchecked` (its short pairs cannot tell a still block from a slow motion)
  - `unmeasured`: on a shot that could not be estimated
  - `suspect`: on a shot from which jumps were left out
  - `slow_unchecked`: on a slow shot that could not be measured again over the longer gap (too short, those pairs cannot be trusted, or there the still blocks win although the short pairs moved): its values are those of the short pairs: a still overlay may have pulled the size toward 0, and the kind may be wrong too (`static` or `pan`). Every still shot shorter than the longer gap is marked, so a marked `static` means "not checked", not "no slow motion"
- `summary`
  - `moving_share`
  - `kinds`: time share per kind
    - `<kind>`: `static`, `pan`, `zoom`, `rotate`, `mixed` or `unknown`
  - `unknown_shots`
  - `slow_unchecked_shots`: how many shots are marked `slow_unchecked`
- `unmeasured`: at the top level when no shot could be estimated

## `sound_kit.py`

Needs numpy, except `voice-rank` and `ab`, which run on the standard library. `voice --engine praat` also needs praat-parselmouth. How to read voice numbers and where they break is in `references/voice-and-script.md`.

```
voice      AUDIO_OR_VIDEO [--words W.json] [--label L] [--engine auto|praat|autocorr] [--min-pause 0.18] [-o F] [--json]
voice-rank --target T.json CAND.json [...] [--weights f0=1,range=0.5,rate=1,pause=0.5,bright=0.5] [-o F] [--json]
ab         LABEL=FILE [...] -o OUT.wav [--gap 0.6] [--lufs -16] [--sr 44100]
music      AUDIO_OR_VIDEO [--words W.json] [--min-gap 0.40] [--pad 0.08] [-o F] [--json]
music-rank --target M.json TRACK [...] [--first 25] [-o F] [--json]
```

| Command | Does |
| --- | --- |
| `voice` | Pitch, intonation range, speaking rate, pauses and brightness of one voice. With `--words`, pitch is taken only inside word spans, and rate and pauses come from the word times |
| `voice-rank` | Orders candidate `voice` results by their weighted distance from a target `voice` result |
| `ab` | Joins the given clips (at least two, each with its own label) into one mono file for listening tests. Loudness is measured on the clip mixed down to mono. Each clip is brought to `--lufs` (the gain stops where the true peak would pass −1.0 dBTP) and `--gap` seconds of silence go between the clips. It does not synthesize anything |
| `music` | The spectrum of the music: with `--words`, only in the gaps between words (at least `--min-gap` long, with `--pad` seconds trimmed off both ends of each gap) and in what is left after the last word |
| `music-rank` | Orders candidate tracks by how close the band shares of their first `--first` seconds are to those of a target `music` result |

```bash
snd() { timeout 300 uv run -q --no-project --with numpy --with praat-parselmouth python -I $S/sound_kit.py "$@"; }
snd voice ref/audio.16k.wav --words ref/words.json --label R1 -o m/R1/voice.json
snd voice candidate_a.wav --label A -o cand/A.json
snd voice-rank --target m/R1/voice.json cand/A.json cand/B.json -o cand/rank.json
snd ab A=candidate_a.wav B=candidate_b.wav -o cand/ab.wav
snd music ref/audio.16k.wav --words ref/words.json -o m/R1/music.json
snd music-rank --target m/R1/music.json tracks/one.mp3 tracks/two.mp3 -o m/R1/music-rank.json
```

`pitch_engine` says which engine measured the pitch (`praat` when praat-parselmouth is there, otherwise the numpy autocorrelation). Compare pitch values only between results from the same engine. The output is numbers only: no speaker embedding, no voice model.

Reading the results:

- `voice` without `--words` measures pitch over the whole file (`f0.scope` is `all`; with word times it is `words`), gives no rate (the characters are unknown) and finds the pauses from the signal energy. A warning says so.
- `voice` reports no pitch (`f0` values `null`, `unmeasured` says why) when fewer than 20 voiced 10 ms frames are found. Voiced stretches shorter than 50 ms are not used. A file with no audio stream, or a silent one, gives a result whose numbers are all `null`, with `unmeasured`, and exit code 0. Then tell the user to check that the right file or track was exported, and that it is not silent or muted; a speaking rate needs word timings (`voice --words`). Word times that run more than 0.5 s past the end of the audio stop with exit code 2: they belong to another recording.
- Pitch is searched between 60 and 500 Hz by both engines. Under loud music a period common to the music (66 Hz, for example) can come out as the pitch; a warning about pitched sound between the words says so. Audio sampled below 16 kHz gets a warning that brightness is limited. Level and brightness are taken from the mono mix (`settings.mix`).
- `voice` counts the letters and digits of the words as characters. `script_kit.py structure` counts only Hangul syllables for Korean, so the two rates differ on a text with digits or Latin letters.
- `voice-rank`: for each item the difference from the target is divided by one step of that item, and the weighted mean of those is the distance. Smaller is closer.
- The items are `f0` (median pitch; step: 1 semitone), `range` (`f0.iqr_semitones`; step: 1 semitone), `rate` (`chars_per_s_speaking`, or `chars_per_s_total` when one side lacks it; relative difference; step: 0.10), `pause` (`pauses.share`; step: 0.05) and `bright` (`brightness.centroid_hz`; step: 0.25 octave). An item missing on either side is left out and named in `missing`. A weight of 0 shows the difference without counting it.
- `--weights f0=1,rate=2` changes only the items it names.
- `voice-rank`: `compared` is the number of items compared. A candidate with two or more items fewer than the best compared one, or without `f0` when the target has it, or with fewer items than the best one when that one has two or fewer, is `partial`: it is shown after the ranked ones and is not ranked. `warnings` says when candidates were compared on different items, measured with different pitch engines, or with and without `--words`.
- `ab` leaves a clip whose loudness cannot be measured (silence) as it is and says so. It refuses a single clip, a label used twice, an `-o` that does not end in `.wav`, and an `-o` that is one of the inputs (exit code 2). It writes to a temporary file and moves it into place, so a failed run leaves no half-written file.
- `music` does not use the part before the first word. Without `--words`, or when the gaps add up to less than two analysis windows (about 0.19 s), `scope` is `whole` and `bands` and `centroid_hz` are those of the whole file; a warning says so, and another one when the gaps add up to less than 3 s. No audio stream, a silent file, a file too short to measure, or silence in every gap gives `unmeasured` with `null` values and exit code 0. Word times that run more than 0.5 s past the end of the audio, and an `-o` that is one of the inputs, stop with exit code 2.
- Tempo. Without `--words` it is taken over the whole file (`bpm_scope` `whole`) and a warning says that the rhythm of speech may be what was counted. With `--words` it is taken only inside gaps that are still at least 4 s long after `--pad` is trimmed from both ends (`bpm_scope` `gaps`, `bpm_gaps_used` says how many), and `whole.bpm` is `null`, because the narration's rhythm would pass for a beat.
- When no gap is that long, `bpm_scope` is `none` and `bpm` is `null`. Shorts rarely have such a gap, so with `--words` the tempo of a short is usually `null`. When no clear beat is found (`bpm_strength` too low, or nothing that starts sharply and regularly), `bpm` is `null` and a warning says so. `bpm_rivals` lists tempos that fit nearly as well (half and double tempo are easy to mix up).
- When the gaps agree on the tempo, `bpm` is their median, but `bpm_strength` and `bpm_rivals` are those of the longest gap (they are not averaged).
- The value moves in steps of one analysis frame, so a steady 120 bpm can come out a few bpm off (a synthetic 120 bpm click came out 119.9 `[measured]`).
- When `centroid_hz` and `centroid_hz_weighted` differ more than a few times over, a warning says to trust the weighted value (many quiet frames let faint noise set the median).
- `music-rank`: the distance is the sum of the absolute differences of the band shares (0: the same distribution; 2: no band in common). A track with no sound, or one that is too short, gets `distance: null` and `unmeasured`, and goes last. A track of which less than 3 s could be measured is `partial`: shown, not ranked. An `-o` that is one of the inputs is refused. Close band shares do not mean the same mood or genre: a person listens. The track itself is never copied anywhere; only numbers come out.


### `voice` result

How it measures and its limits: the text under ## `sound_kit.py` above (the table, and the "About" or "Reading the results" notes that name `voice`).

- `label`
- `file`
- `duration_s`
- `pitch_engine`
- `with_words`
- `f0`
  - `median_hz`, `p10_hz`, `p25_hz`, `p75_hz`, `p90_hz`, `iqr_semitones`, `voiced_frames`, `scope`
- `f0_gap`: frames more than 150 ms away from any word; `null` without word times
  - `median_hz`, `voiced_share`, `frames`
  - `share`: those frames over all pitch frames of the file (not `pauses.share`, which is pause time over the span from the first word to the last)
- `rate`
  - `chars`, `chars_per_s_total`, `chars_per_s_speaking`, `method`
- `pauses`
  - `count`, `per_min`, `median_s`, `max_s`, `share`, `method`
- `brightness`
  - `centroid_hz`
- `level`
  - `peak_dbfs`
- `formants`: only with praat, otherwise `null`
  - `f1_median_hz`, `f2_median_hz`, `f3_median_hz`
- `quality`: only with praat, otherwise `null`
  - `hnr_db`, `jitter_local`, `shimmer_local`
- `settings`
  - `mix`
  - `f0_range_hz`: 60 to 500
  - `min_pause_s`
- `warnings`
- `cannot_tell`: always `["human vs synthetic"]`
- `words_dropped`: words that end before they start, left out; when it applies
- `unmeasured`: when it applies

### `voice-rank` result

How it measures and its limits: the text under ## `sound_kit.py` above (the table, and the "About" or "Reading the results" notes that name `voice-rank`).

- `target`
  - `label`, `file`
- `weights`: the weight of each item
  - `f0`, `range`, `rate`, `pause`, `bright`
- `scales`: the step of each item, the same names
  - `f0`, `range`, `rate`, `pause`, `bright`
- `distance`: a sentence that says how it is computed
- `ranking`: nearest first
  - `rank`, `label`, `file`, `distance`, `compared`
  - `items`
    - `<item>`: `f0`, `range`, `rate`, `pause` or `bright`
      - `diff`, `unit`, `score`
  - `missing`
  - `partial`
  - `unmeasured`: on a candidate that could not be compared
- `warnings`
- `unmeasured`: at the top level when nothing could be compared

### `ab` result

How it measures and its limits: the text under ## `sound_kit.py` above (the table, and the "About" or "Reading the results" notes that name `ab`).

It writes `OUT.wav` and, next to it, `OUT.json`: a list with one row per input (`[{"label","start","end","file","lufs_in","gain_db"}]`, times in seconds):

- `label`, `start`, `end`, `file`, `lufs_in`, `gain_db`

### `music` result

How it measures and its limits: the text under ## `sound_kit.py` above (the table, and the "About" or "Reading the results" notes that name `music`).

- `file`
- `duration_s`
- `scope`: `gaps`, `whole`, or `null` when nothing was measured
- `gap_seconds`
- `bands`: energy share of 9 bands: `0-40`, then octaves `40-80` up to `5120-11025`
  - `<band>`
- `centroid_hz`: median over frames
- `centroid_hz_weighted`: weighted by energy
- `bpm`
- `bpm_scope`: `gaps`, `whole` or `none`
- `bpm_strength`
- `bpm_rivals`
- `bpm_gaps_used`
- `whole`: the whole file
  - `bands`
    - `<band>`
  - `centroid_hz`
  - `centroid_hz_weighted`
  - `bpm`
  - `bpm_strength`
  - `bpm_rivals`
  - `rms`
- `settings`
  - `min_gap`, `pad`, `sample_rate`, `mix`, `gaps`, `bpm`
- `warnings`
- `unmeasured`: when nothing could be measured

### `music-rank` result

How it measures and its limits: the text under ## `sound_kit.py` above (the table, and the "About" or "Reading the results" notes that name `music-rank`).

- `target`
  - `file`, `scope`
  - `bands`
    - `<band>`
- `first_s`
- `distance`: a sentence that says how it is computed
- `ranking`: nearest first
  - `rank`, `file`, `distance`, `centroid_hz`, `measured_s`, `partial`
  - `bands`
    - `<band>`
  - `unmeasured`: on a track that could not be measured
- `warnings`
- `unmeasured`: at the top level when no track could be ranked

## `script_kit.py`

`transcribe` needs faster-whisper. The others use the standard library.

```
transcribe AUDIO_OR_VIDEO [...] -o OUT [--model small] [--lang auto]
structure  TRANSCRIPT.json | SCRIPT.txt | SCRIPT.json [--lang ko] [-o F] [--json]
slots      STRUCTURE.json [--no-text] [-o F.md] [--json]
segments   TRANSCRIPT.json | WORDS.json [--measure DIR_OR_JSON] [--min-seg 20] [--max K] [-o F] [--json]
```

| Command | Does |
| --- | --- |
| `transcribe` | Transcript with word times. With several inputs `OUT` is a folder and each result is `<stem>.transcript.json` |
| `structure` | Sentence statistics of a transcript or a script |
| `slots` | A table with one row per sentence, ready for a person to write what job each sentence does. `share` is the sentence's share of all characters and the `role` column is left empty for the person. `--no-text` leaves the sentences themselves out (use it for a table made from a reference transcript). In the markers column a caveat found inside the sentence carries "(clause)": `caveat: 다만 (clause)` |
| `segments` | Candidate boundaries between the segments of a long format (intro, chapters, closing) |

```bash
uv run -q --no-project --with faster-whisper python -I $S/script_kit.py transcribe ref/audio.16k.wav -o m/R1/transcript.json --lang ko
python3 -I $S/script_kit.py structure m/R1/transcript.json -o m/R1/structure.json
python3 -I $S/script_kit.py slots m/R1/structure.json --no-text -o m/R1/slots.md
python3 -I $S/script_kit.py segments m/R1/transcript.json --measure m/R1 -o m/R1/segments.json
```

How `structure` reads a text:

- **Characters.** For Korean (`ko`) only Hangul syllables are counted: spaces, punctuation, digits and Latin letters are not. For other languages letters and digits are counted. Every length and rate (`chars`, `chars_mean`, `chars_per_s`) uses this count.
- **Sentences** end at `.`, `?`, `!` or `…` (and their full-width forms). In a `.txt` script a line break ends a sentence too. A Korean text with almost no punctuation is also split at sentence-final endings, and `warnings` says so. A mark glued to the next word is split off only when Hangul follows: "입니다.U.S.정부" stays one sentence up to "U.S.".
- **Tone** (`tone`) is read from the last Hangul of the sentence: `hapsyo` (formal polite), `haeyo` (informal polite), `hae` (plain) or `other`. Korean only. A polite question ending counts as `haeyo`, so a script written in the formal style still shows one `haeyo` per such question. The suggestion ending -ㅂ시다 (갑시다) ends in 다 and counts as `hae`.
- **Questions and numbers.** `is_question` is true for a sentence ending in `?`, or, without punctuation, in a Korean question ending. `has_number` sees digit characters only: a number written out in words is missed, so a script that spells its numbers out reports `number_sentences` 0. When the count is 0, look at the text: if it writes its numbers as words, say that this script spells its numbers out and that this is why the count is 0.
- **Speed.** A script without timings (a `.txt`, or a script JSON without word times) has no length, so `duration_s`, `duration_basis` and `chars_per_s` are `null`. Word timings of a recording of it make the speed measurable.
- **Markers** (`markers`) are looked for at the very start of a sentence. Kinds: `transition`, `caveat`, `conclusion`, `contrast`. Korean only. A `caveat` phrase is also found where it opens the clause right after a word ending in -ㄴ데 (a syllable with the final consonant ㄴ, then 데: 쓰이는데, 좋은데, 지름길인데, 중요한데, 무거운데; not the nouns 가운데 and 군데), -지만 or -으나 (a comma may follow); that one carries `"where": "clause"`, comes after the start marker, and is at most one per sentence. There the single-syllable 단 counts only as "단," with its comma ("단 하나", "단 한 번", "단 3초" mean "only"). A sentence-final -는데요 is no connective ending. Limits: a noun + 만 (의지만, 휴지만) looks the same as -지만 without a morphological analysis, so a caveat phrase right after it is caught too; a comma standing apart from the word ("싸지만 , 다만") hides the clause; the adverb 한데 ("however") standing alone reads as -ㄴ데 too; "반면" is matched as a prefix, so a sentence starting with 반면교사 counts as `contrast`. The human summary writes such a marker as `caveat@6(clause)` and the `slots` table as `caveat: 다만 (clause)`. `segments` reads transition markers only, so a caveat inside a sentence is no boundary signal.
- Sentence numbers (`i`, `number_positions`, `question_positions`, the `sentences` ranges of `segments`) count from 0 in JSON. Only the Markdown table of `slots` counts from 1.
- A text file may be UTF-8 with or without a BOM, or cp949; Hangul in decomposed form (NFD) is composed first. A sentence ending in `?!` counts as a question. Sentences written together without a space after the end mark are split.
- Besides the keys in the table the result carries `source` (`file`, `kind`), `lang` and `warnings` (and `sections` for a script JSON), and `summary` also has `duration_basis` (`file`: the length of the file; `speech-span`: first word to last word). Without `--lang` the language stored in the file is used, and `ko` when there is none.

About `segments`:

- Every gap between two sentences is a candidate. `t` is the time at which the next sentence starts, and `after_sentence` is the number of the sentence before the gap.
- The signals: `pause_s` and `pause_z` (the pause in the gap, and its z-score among all gaps of the video), `cohesion_drop` (how far the word overlap between the four sentences before and the four after falls below the nearest peaks on either side), `marker` (the transition word the next sentence starts with, or `null`), `cut_near` (with `--measure`: the distance in seconds to the nearest cut when one lies within 1.0 s, otherwise `null`).
- The score (0 to 1) weighs the pause most, then the marker, then the cohesion drop, and a cut close by adds a little. Boundaries are picked from the highest score down, stopping when the score falls under 0.35 or under half of the best one (the values used are written to `settings`). Picked boundaries stay at least `--min-seg` seconds away from each other and from both ends, and `--max K` stops at K. `candidates` lists the 20 highest with their signals; `boundaries` lists the times (in seconds) that were picked. In `segments`, the range `sentences: [a, b]` includes both ends.
- The boundaries are candidates. A person confirms, moves or removes each one before it goes into a table, going through `candidates` and their signals one by one (on a narration with even pauses and no cuts the true boundaries sit near the top of the list but are not singled out). Say this when you give the boundaries.
- `kind_hint` only says where the segment sits: `intro` for the first, `outro` for the last, `chapter` in between.
- It needs word timings: a `.txt` script stops with exit code 2, and so does a transcript with no timed word (one of silent audio). Fewer than two sentences gives `unmeasured` and exit code 0. When the pauses between sentences hardly vary (standard deviation under 0.05 s), the pause signal is not used and a warning says so. `settings` records `min_seg`, `max`, `window` (sentences on each side for the word overlap), `pick_min`, `pick_rel`, `weights` (of `pause`, `marker`, `cohesion`), `cut_bonus`, `cut_window` (s) and `cuts`. The time of a dropped fragment is not counted as a pause. Word times that are not finite numbers stop with exit code 2.
- Limit: `start` and `end` of a segment are those of its first and last sentence, so the gap before the next sentence is not in it, and a segment can be shorter than `--min-seg` (a synthetic run: a boundary at 38.0 s, the first segment ending at 28.6 s `[measured]`).

About `transcribe`:

- Silence is not sent to the recogniser: when the peak is under −60 dBFS, or less than 0.3 s of the file is sound (a 20 ms stretch is sound when its RMS is above -50 dBFS, or, when lower, above both 30 dB under the peak and 10 dB over the floor of the stretches (their 20th percentile), so steady hiss or room noise with a click is still silence), the result has no segments and `unmeasured` says why (exit code 0). `structure` and `segments` stop on such a transcript with exit code 2 ("has no word with a start time"), and so does `slots`, which takes only a structure file. Limit: quiet speech (all under -50 dBFS) that runs without pauses through most of the file sits at its own floor, so it is also reported as silence; the reason names the levels. Raise the gain and measure again.
- `warnings` is added when the detected language is uncertain (probability under 0.5; pass `--lang`), when segments look like non-speech (`no_speech_prob` over 0.6), when segments repeat themselves (a recogniser loop), and when word pieces had no time and were left out.
- A `--lang` that is not a language code stops with exit code 2 before the model is loaded. An `-o` that is one of the inputs is refused.

A transcript can be wrong, and every number of `structure` inherits its mistakes. Segment boundaries are candidates: a person confirms, moves or removes each one. Speech recognition uses a lot of memory, so do not run it next to another heavy job. Details and limits: `references/voice-and-script.md`.


### `transcribe` result

How it measures and its limits: the text under ## `script_kit.py` above (the table, and the "About" or "Reading the results" notes that name `transcribe`).

- `measurer`
- `file`
- `language`
- `lang_prob`
- `duration`
- `model`
- `segments`: `[{"start","end","text","words":[{"word","start","end"}]}]`
  - `start`, `end`, `text`
  - `words`
    - `word`, `start`, `end`
- `warnings`, `unmeasured`: when they apply (below)

### `structure` result

How it measures and its limits: the text under ## `script_kit.py` above (the table, and the "About" or "Reading the results" notes that name `structure`).

Read it like this: sentences with numbers (`has_number`, `number_sentences`) are found by digits only, so a script that spells its numbers out reports 0. When the count is 0, look at the text: if it writes its numbers as words, say that this script spells its numbers out and that this is why the count is 0, and mark those sentences by hand. A script without timings has no speed: `duration_s` and `chars_per_s` are `null`.

- `source`
  - `file`, `kind`
- `lang`
- `sentences`: `[{"i","text","chars","tone","is_question","has_number","markers","start","end"}]`
  - `i`, `text`, `chars`, `tone`, `is_question`, `has_number`, `start`, `end`
  - `markers`
    - `kind`, `text`
    - `where`: `clause` on a caveat found inside the sentence; absent on the marker at its start. A noun + 만 (의지만) passes for -지만, so a caveat phrase after it is marked too (see "How `structure` reads a text")
- `summary`:
  - `sentences`
  - `chars_total`
  - `chars_mean`
  - `chars_median`
  - `tone_share`
    - `hapsyo`, `haeyo`, `hae`, `other`
  - `number_sentences`: a count
  - `number_positions`, `question_positions`: lists of sentence numbers
  - `duration_s`
  - `duration_basis`
  - `chars_per_s`
- `warnings`
- `unmeasured`: when no sentence could be counted

### `slots` result

How it measures and its limits: the text under ## `script_kit.py` above (the table, and the "About" or "Reading the results" notes that name `slots`).

`-o F.md` writes a Markdown table; `--json` prints JSON with these keys:

- `source`: the structure file
- `lang`
- `text_included`: `false` with `--no-text`
- `slots`: one row per sentence
  - `i`, `start`, `end`
  - `share`: the sentence's share of all characters
  - `chars`
  - `tone`: `hapsyo`, `haeyo`, `hae` or `other`
  - `is_question`, `has_number`
  - `markers`: the marker the sentence starts with, and a caveat inside it, as `[{"kind","text"}]` (see `structure`)
    - `kind`, `text`
    - `where`: `clause` on a caveat found inside the sentence
  - `role`: left empty for a person
  - `text`: the sentence, left out with `--no-text`
- `summary`: copied from `structure`
  - `sentences`, `chars_total`, `chars_mean`, `chars_median`, `number_sentences`, `number_positions`, `question_positions`, `duration_s`, `duration_basis`, `chars_per_s`
  - `tone_share`
    - `hapsyo`, `haeyo`, `hae`, `other`
- `warnings`
- `unmeasured`: when the structure had it

### `segments` result

How it measures and its limits: the text under ## `script_kit.py` above (the table, and the "About" or "Reading the results" notes that name `segments`).

Read it like this: `boundaries` are candidates, not a segment table. A person confirms, moves or removes each one before it goes into a table, going through `candidates` and their signals one by one. When you give the boundaries, say that they are candidates and give that as the next step.

- `candidates`: `[{"t","after_sentence","score","signals":{"pause_s","pause_z","cohesion_drop","marker","cut_near"}}]`
  - `t`, `after_sentence`, `score`
  - `signals`
    - `pause_s`, `pause_z`, `cohesion_drop`, `marker`, `cut_near`
- `boundaries`
- `segments`: `[{"i","start","end","sentences":[a,b],"kind_hint"}]`
  - `i`, `start`, `end`, `sentences`, `kind_hint`
- `source`
  - `file`
  - `sentences`: how many
- `lang`
- `settings`
  - `min_seg`, `max`, `window`, `pick_min`, `pick_rel`, `cut_bonus`, `cut_window`, `cuts`
  - `weights`
    - `pause`, `cohesion`, `marker`
- `warnings`
- `needs_human_confirmation`: always `true`
- `unmeasured`: with fewer than two sentences `boundaries` and `segments` are `null` and `unmeasured` says why

## `refs.py`

Standard library. For a URL it calls `uv run -q --no-project --with yt-dlp yt-dlp …`.

```
fetch URL_OR_PATH --out DIR [--id ref1] [--link] [--audio-lang ko] [--max-height 1080] [--dry-run] [--json]
list  CHANNEL_OR_PLAYLIST_URL | SAVED.jsonl [-o F] [--tsv F] [--limit N] [--dry-run] [--json]
```

### `fetch`

- `fetch` puts one reference into `DIR/<id>/`: `source.<ext>` (a local file is copied, or linked with `--link`), `audio.16k.wav` (16 kHz mono; only when the source has sound) and `info.json` (keys below).
- It writes only when `DIR/<id>/` is empty; otherwise it stops with exit code 2. It first fills a hidden `DIR/.<id>.partial/` and renames it to `DIR/<id>/` at the end, so a failed run leaves no half-filled reference folder; a `.partial` folder left over from an earlier run stops it with exit code 2 until you move it away. A source with no stream or a length of 0 (a still picture) and an `--id` with no letter, digit, `_` or `-` stop with exit code 2.
- Without `--id` the id is made from the file name or the URL. A URL goes through yt-dlp: the video up to `--max-height`, the audio track in `--audio-lang` when there is one, and the subtitles in that language. `--dry-run` prints the command without running it.

Keys of `info.json` (also what `--json` prints):

- `measurer`
- `id`
- `origin`: `local` or `url`
- `source`
- `audio`
- `probe`: with no absolute path
  - `duration`, `width`, `height`, `fps`, `has_audio`
- `linked`: for a local file, whether it was linked instead of copied
- `original_name`: for a local file, the name the file had
- `url`: for a URL
### `list`

- `list` takes metadata only (`--flat-playlist --dump-json`). It downloads no video. Result: the keys below. A value the source does not give is `null`. `--tsv` writes the same seven columns as a table.
- A saved `.jsonl` file (one JSON object per line) can be given instead of a URL. Lines that are not a JSON object with an id are skipped and counted on the summary (stdout); when no line is usable it stops with exit code 2. An `-o` or `--tsv` file that already exists is refused (exit code 2): move it away or pick another name.
- When yt-dlp ends with an error but returned some entries, the result gets `warnings` (the list may be partial). yt-dlp runs under a time limit, and on a timeout the whole process group is stopped (exit code 2).

Keys of the result:

- `measurer`
- `source`
- `count`
- `items`: `[{"id","title","duration","view_count","upload_date","url","kind"}]`
  - `id`, `title`, `duration`, `view_count`, `upload_date`, `url`
  - `kind`: `short` when the video is 180 s or shorter or its URL contains `/shorts/`, and `long` otherwise
- `summary`
  - `short`, `long`
- `warnings`: when yt-dlp ends with an error but returned some entries

```bash
python3 -I $S/refs.py fetch my_reference.mp4 --out refs --id ref1
python3 -I $S/refs.py list saved_channel.jsonl --tsv refs/candidates.tsv --limit 50
```

Downloading a reference is the responsibility of the person who runs the command. Downloaded originals stay in the `refs/` folder of the work folder. They never go into a result, a format skill or a repository. From a reference only measured numbers and structure are taken.

## `align_words.py`

```
align_words.py AUDIO -o OUT.json [--script SCRIPT.txt] [--lang LANG] [--model MODEL] [--threads N] [--from-words WORDS.json] [--no-snap] [--min-pause SEC]
```

Extracts word timings from speech. Needs faster-whisper, except with `--from-words`. It prints Korean. How to use it is in the next section.

`OUT.json` carries these keys:

- `audio`, `lang`
- `words`: `[{"word","start","end"}]`, with `src` where the script or the correction set the time
- `recognized`: the recognised text when `--script` was given, otherwise `null`
- `snapped`: how many words the correction moved; `null` when it did not run
- `time_fix`: `null` with `--no-snap` or when the correction could not run
  - `pauses`, `pauses_without_word`: counts, as `pauses_found` and `pauses_without_word` in `onsets`
  - `anchors`, `pauses_inside_word`: counts here (the number of words after a pause and of words stamped across a pause), where `onsets` gives the lists
  - `early_before_fix`: words after a pause that started more than 2 frames (at 30 fps) before the sound
  - `global_shift_ms`, `shift_decision`: as in `onsets`
  - `shift_added_ms`: what was added to every word time
  - `speech_to_floor_db`: as in `onsets`; under 30 dB the correction refuses itself
  - `applied`: `false` when the correction refused itself (the reason is printed)
  - `snapped`, `skipped`: only when `applied` is `true`; the words moved and the anchors left alone

## Getting word timings

In order of accuracy:

1. **Word or character times that the TTS tool gives.** When they can be had at synthesis time they are the most accurate. Convert them to `[{"word","start","end"}]`.
2. **An alignment the project has already made.** Look in the production documents.
3. **Speech recognition.** Use `align_words.py`. Give the script with `--script` when there is one: the words of the script come out instead of the recognised text, and places where the text differs, such as numbers, are filled in from their neighbours (`"src": "interp"`). After recognition, a correction that fits the start of each word after a pause to the sound runs by itself (`--no-snap` turns it off). On a track with music, on material where a whole shift cannot be told, and on material whose timing drifts, the correction skips itself and says why.

```bash
uv run -q --no-project --with faster-whisper python -I $S/align_words.py narration.wav -o words.json --lang ko --script script.txt
python3 -I $S/shorts_kit.py onsets narration.wav --words words.json --spectro onsets/ -o onsets.json
python3 -I $S/shorts_kit.py onsets narration.wav --words words.json --fix words.fixed.json     # a new file fixed as the verdict says (whole shift, then words after pauses)
```

- However the timings were obtained, and even when someone else supplied them, check them with `onsets`. The verdict can be trusted only when there are 8 or more anchors (words after pauses).
- **The recurring error of speech recognition**: it attaches a pause in the middle of a sentence to the front of the next word, so the start of the word after the pause is stamped 0.1 to 0.35 s early. Used as it is, the next caption appears while the speech is paused. `onsets --fix` moves those words to the time the sound starts again (the original stays; a new file is written).
- Running `onsets` again on the fixed file naturally shows the words after pauses as right. That is not verification. Whether the timings match the sound is checked with `sync` on the burned picture against the sound, and by ear.
- When all word timings are shifted as a whole (the audio was cut and joined, or the timings come from another take), `onsets` says "everything is N ms late" and `--fix` moves everything first. When it says "cannot tell", `--fix` fixes nothing. Look at a few words that are not after a pause in the spectrogram and give `--shift <ms>` (everything is shifted) or `--shift 0` (only words after pauses are off) together with `--fix`. Places that `--fix` skipped and words that were filled in (`interp`, `snap-interp`) are fixed by hand from the spectrogram.
- When a word-level forced aligner (WhisperX and the like) is installed, it is more accurate. Hand its result, or word timings you already have, to `align_words.py speech.wav -o words.json --from-words given.json [--script script.txt]`: recognition is not run again, the file is converted to the same shape and the correction is applied (this runs with plain `python3 -I`, without the speech recognition package). Accepted shapes: `[{word,start,end}]`, `{"words":[…]}`, `{"segments":[{"words":[…]}]}`. Words without a start time are dropped and counted.
- Speech recognition uses a lot of memory. Do not run it together with another heavy job. When memory is short use `--model small`.
- Extract word timings once and use the same set for captions, cuts and sound effects.

## `selftest.py` and `doctor.py`

```
selftest.py [--only NAME[,NAME...]] [--keep DIR] [--size small|full] [--json] [--require-all] [--answers FILE]
doctor.py   [--deep] [--json]
```

### `selftest.py`

`selftest.py` builds short synthetic videos with ffmpeg, each with a known answer, measures them and checks that the answer comes back within tolerance. Run it every time the measurer changes. Cases: `cuts`, `captions`, `frozen`, `loudness`, `fps-pair`, `aspect-trio`, `ambient`, `camera-pan`, `camera-zoom`, `camera-rotate`, `camera-static`, `camera-zoom-overlays`.

Without numpy the `camera-*` cases are skipped, a case whose ffmpeg filter is missing is skipped too, and with `--require-all` a skipped case counts as a failure. The planted answers and the tolerances are data, not code: they are read from `evals/synthetic.json` (`--answers FILE` reads another key). `--size small` (the default) builds small clips and `full` builds them at full size.

`--keep DIR` keeps the clips and the results in `DIR`: every file name starts with the name of its case, and `selftest.json` holds the report. Each check prints one line, `case | what: planted | measured | tolerance | PASS` (or `FAIL`), a case that could not run prints `SKIP` with the reason, and the last line is the summary.

Exit code 0 when nothing failed, 1 when a check failed (a measured value that is `true`/`false` where a number is planted also fails), 2 for an unknown case name, an unreadable or broken answer key, or a missing ffmpeg. With `--require-all` and no numpy, the skipped `camera-*` cases make it exit with 1. Stopped with Ctrl-C (exit code 130) or SIGTERM (143) it still removes its temp folder. Lines that end in `INFO` are shown but not judged.

`--json` prints:

- `size`, `answers`, `kept`
- `cases`: `[{"name","status","reason","checks":[{"what","planted","measured","tolerance","status"}],"info","files","seconds"}]`
  - `name`, `status`, `reason`, `info`, `files`, `seconds`
  - `checks`
    - `what`, `planted`, `measured`, `tolerance`, `status`
- `summary`
  - `cases`, `pass`, `fail`, `skip`, `checks`, `info`, `require_all`, `ok`

| Planted answer | Must be recovered | Tolerance |
| --- | --- | --- |
| Cut times | Cut count, cut times, cuts per minute | Count exact. Times ±1 frame (at the measured fps). Cuts per minute ±0.1 |
| Caption change times and holds | Change count, change times, median hold | Count exact. Times ±1 frame. Hold ±1 frame length |
| Frozen share | Frozen total, calm share | Total ±0.25 s. Share ±0.03 |
| Loudness | LUFS, true peak | ±0.3 LU, ±0.3 dB |
| The same content at 60 fps, 59.94 fps (60000/1001) and 30 fps: a story clip, and a box that drifts slowly | All measured with `measure --fps 30` | Each faster clip gives back the planted answers on the 30 fps grid. Against the 30 fps clip: cut count and caption change count equal. Times ±1 frame (30 fps). Frozen total ±0.25 s. Calm share ±0.03. Change events per 10 s ±10%. Median energy per second ±10%, class shares ±0.05 |
| The same content as vertical, landscape and square: a story clip and a continuous tone clip on each canvas | For every shape, against the planted answers: canvas size, cuts, caption changes and holds, frozen total, calm share (story clip), LUFS and true peak (tone clip, planted like the loudness row). Landscape and square against the vertical clip: change events per 10 s, median energy per second, class shares, frozen total, calm share | The same tolerances as the rows above for each aspect ratio. Canvas size exact. Against the vertical clip: change events per 10 s ±10%, median energy per second ±10%, class shares ±0.05, frozen total ±0.25 s, calm share ±0.03 |
| Slide, scale, rotate, still, a slow zoom under still overlays | `kind` and size from `camera` | `kind` exact. Size ±25% |

The drifting box is what makes the frame-rate case bite. Measured on its own grid, a 60 fps or 59.94 fps copy shows every other frame of the motion as still, and the calm share comes out too high. Measured with `measure --fps 30`, all three copies agree. The difference between the own-grid values is printed as a notice, not as a verdict.

Four tolerances that the table does not name are written in `evals/synthetic.json`: the rate of a slow zoom ±25%, the end of a zoom stretch ±0.3 s, the other axis of a slide 0.01, and the moving share of a still shot 0.05.

### `doctor.py`

`doctor.py` checks what the tools depend on. Required: Python (3.9 or later), `ffmpeg` and `ffprobe` and the ffmpeg filters the tools use, and the files of the skill itself (`VERSION`, the three profiles, the scripts); it exits with 1 when a required item is missing. Optional: `uv`, without which only the standard-library tools run, and the packages (numpy, praat-parselmouth, faster-whisper, yt-dlp) that a run adds through `uv` with `--with` (the lines under "Running"); a missing optional item is a warning and leaves the exit code at 0. Those packages are checked only by `doctor.py --deep`, which imports each of them through `uv` and so may download them into the uv cache (a network is needed the first time): say so before you run it. When you report, name the two groups, also when everything is ok: the required items, with the rule that a missing one makes `doctor.py` exit with 1, and the optional ones.

Each missing item comes with one line that says how to fix it. It also reports the machine (cores, memory) and how many heavy jobs to run at once on it. What is downloaded on first use is always in the JSON (`first_use_downloads`); the printed summary lists it only with `doctor.py --deep`. The first run of speech recognition downloads a model: about 0.5 GB for `small`, about 1.6 GB for the default model of `align_words.py` `[measured]`.

- `--json` prints these keys:
  - `ok`, `deep`
  - `checks`: `[{"name","required","ok","detail","fix"}]`; names `python`, `ffmpeg`, `ffprobe`, `ffmpeg-filters`, `uv`, `version`, `profiles`, `scripts`, and with `doctor.py --deep` also `package:numpy`, `package:praat-parselmouth`, `package:faster-whisper`, `package:yt-dlp` (`required` is `false` for `uv` and the packages)
    - `name`, `required`, `ok`, `detail`, `fix`
  - `machine`
    - `cores`, `memory_gb`, `memory_available_gb`, `heavy_jobs`, `heavy_jobs_rule`
  - `first_use_downloads`: `[{"what","when","where","size","cached","looked_for"}]`
    - `what`, `when`, `where`, `size`, `cached`, `looked_for`
- When the filter list of ffmpeg cannot be read, the filter check says `could not read`; it does not claim the filters are missing. When ffmpeg or uv cannot run, the checks that depend on them are `skipped`.
- A profile counts only when it is a JSON object with a `profile` key, and a script only when it is not empty.
- A speech model counts as `cached` only when the folder of that exact model repository (`looked_for`) holds `snapshots/`. Paths under your home folder are printed with `~`. An unknown core count is `null`.

## When a tool cannot measure

A tool that cannot measure something says so. It does not fill the gap with a guess. Read these signals before you use a number.

**Exit codes**

| Code | Meaning |
| --- | --- |
| 0 | The tool ran. Some values may still be `null`: look for `unmeasured` and the flag keys below. `score` exits with 0 even when rows are `미달` (fail) |
| 1 | A check failed: `doctor.py` (a required item is missing) and `selftest.py` (a planted answer did not come back, or a case was skipped under `--require-all`). No other tool exits with 1 |
| 2 | A wrong argument or input: the tool stopped before writing a result, with `error: …` (`오류: …` from `shorts_kit.py` and `align_words.py`) on stderr. Also a missing package (`error: needs numpy. Run: …`), an `--fps` above the source frame rate, a refused `onsets --fix`, an output path that already exists or is one of the inputs where that is refused |

**Keys in the JSON results**

- `unmeasured`: a sentence that says why something could not be measured. The values it concerns are `null`. On the top level it covers the whole result; on an item (a shot, a candidate, a track) it covers that item.
- `warnings`: a list of sentences. The values are there, but read them with the warning in mind.
- Flag keys that mark one value or one item as doubtful:

| Command | Keys to look at |
| --- | --- |
| `shorts_kit.py measure` and `audio` | `audio.note` (a Korean sentence, only when it applies: the pauses were measured again at 0.1 s, or no silence was found and the track looks like a mix with music), `audio.silent`, `audio.has_audio`, `probe.variable_fps`, `scan.coverage`, `scan.borderline`, `caption.changes_at_cut`. The live-action warning of `measure` is a printed line |
| `shorts_kit.py track` | `notes` (warnings, including an element touching the region's edge), `flooded` |
| `shorts_kit.py onsets` | `looks_mixed`, `drift_suspected`, `poor_fit`, `outside_tolerance` |
| `shorts_kit.py bbox` | `safe_zone_verdict` (`none`: not judged), `violations` |
| `shorts_kit.py contrast` | `verdict`, `ink_share` (outside 0.02 to 0.6: the region is wrong) |
| `shorts_kit.py score` | `verdict` of each row (`pass`, `warn`, `fail`, `info`, `na`, `none`) |
| `align_words.py` | `time_fix.applied` (`false`: the timing correction refused itself and the reason is in `time_fix`) |
| `art_kit.py zones` | `unmeasured`, `suspect`, `band_as_background`, `background_fallback_frames` |
| `art_kit.py textrows` | `unmeasured`, `clipped` (on a frame) |
| `art_kit.py artbox` | `unmeasured`, `clipped_sides` (on a frame) |
| `art_kit.py stroke` | `unmeasured` |
| `art_kit.py camera` | `unmeasured` (top level and per shot), `suspect`, `jumps` and `slow_unchecked` (per shot), `kind: unknown`, `summary.unknown_shots` |
| `sound_kit.py voice` | `unmeasured`, `warnings`, `words_dropped` |
| `sound_kit.py voice-rank` | `unmeasured` (top level and per candidate), `partial`, `compared`, `missing`, `warnings` |
| `sound_kit.py music` | `unmeasured`, `warnings`, `bpm_scope` (`none`: no tempo was measured) |
| `sound_kit.py music-rank` | `unmeasured` (top level and per track), `partial`, `warnings` |
| `script_kit.py transcribe` `structure` `slots` | `unmeasured`, `warnings` |
| `script_kit.py segments` | `unmeasured`, `warnings`, `needs_human_confirmation` (always `true`) |
| `refs.py list` | `warnings` |
| `selftest.py` | `status` of each case and check (`PASS`, `FAIL`, `SKIP`), `reason`, `summary.ok` |
| `doctor.py` | `ok`, and per check `ok` and `fix` |

The rule: before using a value, check the exit code, then `unmeasured` and the flag keys of that command, then `warnings`. A value next to `suspect`, `partial`, `clipped` or `clipped_sides` is not used as it is: look at the frames (`strip`, `still --crop`) or measure again with a better region or option. Report a `null` value as "not measured", with the reason from `unmeasured`, and say what the user should check. Every row below is a result with exit code 0 (the values concerned are `null`), except where the row says exit code 2:

| What the result says (command) | What to check |
| --- | --- |
| No audio stream, or the audio is silent (peak below −60 dBFS) (`voice`, `music`, `music-rank`: `unmeasured`; `transcribe`: a silent file gives no segments and `unmeasured`, a file with no audio stream stops with exit code 2) | That the right file or track was exported, and that it is not silent or muted. Export the track again, or extract the right audio stream, and measure that |
| Too few voiced frames for a pitch (`voice`) | A recording with more voiced speech (at least 0.2 s). With `--words`, that the word times belong to this recording |
| No speaking rate: `rate.method` reads `not measured (needs --words)`, and the rate values are `null` (`voice`, not an `unmeasured` reason) | Word timings for the recording, given with `--words` ("Getting word timings") |
| The words hold no letters or digits (`voice`) | That the word file holds the spoken words |
| Praat cannot analyse this audio (`voice`) | Audio longer than about 0.05 s, or `--engine autocorr` |
| The audio is too short (`music`, `music-rank`) | A longer clip |
| Nothing can be heard between the words (`music`) | There is no music under this narration. Measure the music track on its own when there is one |
| Quiet speech reported as silence (`transcribe`) | Raise the gain and measure again |
| No sentence with countable characters, the script is empty, only one sentence (`structure`, `slots`, `segments`: `unmeasured`; a transcript with no timed word, such as one of silent audio, stops `structure`, `slots` and `segments` with exit code 2) | That the file holds the text (for a transcript of silent audio, see the first row), and `structure --lang` when the text is not Korean (`segments` takes the language stored in the transcript) |
| A shot is `unknown` or `unmeasured` (`camera`) | That cuts were given (`--measure` or `--cuts`), a smaller `--step` for a fast turn, `shorts_kit.py ambient` for flat 2D art. Otherwise a person writes the camera move from `shorts_kit.py shots --sheet` |
| The background could not be estimated row by row (`zones`) | A photo, a 3D render or a sideways gradient: write the fixed zones by eye |
| Ink covers most of the region (`textrows`) | The ink rule: `--ink-min` for light text, `--ink-max` for dark text |
| The box touches all four sides (`artbox`) | A region larger than the drawing, on an even background |
| No dark run fits inside the region (`stroke`) | A region wider than the outline, on art that has a dark outline |
| The target has no measured value (`voice-rank`, `music-rank`) | Measure the target again first: its own `unmeasured` says why |

## No audio, or no timed words: exit 0 or exit 2

When there is no sound to work on, some commands write a result and exit with 0, others stop with exit code 2. This is how the code behaves on purpose; nothing here is changed by a flag.

| Command | Situation | Exit code | What is written |
| --- | --- | --- | --- |
| `voice` | No audio stream, or silent audio (peak below −60 dBFS) | 0 | The result, every value `null`, and `unmeasured`: `no audio stream in <file>: there is no voice to measure` or `the audio is silent (peak below -60 dBFS): …` |
| `music` | No audio stream, or silent audio (peak below −60 dBFS) | 0 | The result, the values `null`, and `unmeasured`: `no audio stream in <file>: there is no music to measure` or `the audio is silent …` |
| `transcribe` | No audio stream | 2 | Nothing. stderr: `error: no audio stream in <file>` |
| `transcribe` | Silent audio (peak below −60 dBFS, or less than 0.3 s of sound) | 0 | A transcript with no segments and `unmeasured`: `the sound is silent …: there is nothing to recognise` |
| `structure` | A transcript with no timed word (such as the transcript of silent audio) | 2 | Nothing. stderr: `error: <file> has no word with a start time` |
| `segments` | A transcript with no timed word | 2 | Nothing. stderr: `error: <file> has no word with a start time` |
| `slots` | No structure file, because `structure` stopped (given the transcript instead) | 2 | Nothing. stderr: `error: <file> is not a structure file. Make one first: …` |

Why the two groups differ:

- `voice` and `music` measure sound. "There is no voice (no music) to measure" is a finding about the file, so it is written as a result with exit code 0. A batch over many files (a folder of references, every export of a series) then does not stop at one mute clip, and `voice-rank` and `music-rank` list such a file as not ranked, with the reason, instead of failing.
- The script commands turn speech into words and words into a structure; their result is made of words. A file with no audio stream gives `transcribe` nothing to decode: the shared audio reader treats it as a wrong input, like a missing file, and stops with exit code 2. A silent sound file is a valid input, so `transcribe` writes an empty transcript with `unmeasured`. `structure` and `segments` read that transcript with the shared word reader, which treats a word list without any timed word as a wrong input (the same check as for a words file that holds no word), so they stop with exit code 2 and write nothing. `slots` reads a structure file; when there is none, it stops with exit code 2.
- Words that are there but make no countable sentence are different: `structure`, `slots` (from that structure) and `segments` write their result with `unmeasured` and exit with 0 (see "When a tool cannot measure").

How a caller tells them apart:

- Exit code 0: read the result. A top-level `unmeasured` key means the values are `null`; report "not measured" with that reason. Do not read a `null` as zero.
- Exit code 2: no result was written (a file already at the `-o` path is an old one). The reason is the `error: …` line on stderr.
- In a chain `transcribe` → `structure` / `segments` / `slots`: look at `unmeasured` in the transcript first. When it is there, report the transcript as not measured and do not run the next commands. Before `transcribe`, `shorts_kit.py probe` says whether the file has an audio stream (`has_audio`).

## Limits of the tools

Know these before you use a number. A value that hits a limit is reported as "not measured" or "checked by eye".

- On live action or grainy footage every frame differs a little, so "calm stretches" and "frozen stretches" are not found (`measure` warns).
- A frozen stretch means the change stayed under the threshold, not that the frames are identical. The tools cannot tell compression noise from very slow motion. `ambient` reports slow zooms; other slow moves are measured by hand from coordinates in `strip`.
- With a camera that never rests the change between frames is above the thresholds all the time. Frozen stretches, change events and calm share lose their meaning. Use `ambient` and `art_kit.py camera` there.
- The ink mode of `roi` isolates text by brightness only. A background as bright as the text is counted as text. Narrow the region or give `--thr` yourself. With a translucent caption box, bright art passing behind it can be counted as a caption change. Check changes less than 0.3 s apart with `strip`.
- In the other direction, a change from small text to similar text (a one-syllable caption, a single digit) changes few pixels, so its peak lands near the automatic threshold of 0.4 (all 15 one-syllable captions of a 540-px-wide video were caught, the lowest peak being 0.5 `[measured]`). When the count is lower than what you count by eye, narrow the region to the width of the text and measure again.
- Changes in which parts of the text change in quick succession within 8 frames (numbers counting up fast) are merged into the motion of the event before them and counted once.
- `track` isolates the element by brightness only. Where the background is about as bright as the text and moving, as in live action, background gets mixed in (a warning is printed), and elements told apart only by colour (a red arrow) cannot be followed. Then count frames by eye in `strip` and write the value as `[estimated]`, or apply a filter that keeps only that colour and measure the result. Captions replaced in place give the warning that the previous caption was caught. Check with `strip` whether there is simply no entry motion (0 frames).
- `track` cannot catch opacity below 30%. A fade that starts very faint comes out 1 or 2 frames short. So the "first frame caught" by `track` can be about one frame later than the first frame you see in `strip` or `roi`. Take the entry time from the frame number in `strip`.
- `onsets` compares pauses (0.1 s or longer by default) with word timings. It can check and fix only a whole shift and the words after pauses. Words that follow each other without a pause, and words after a gap shorter than 0.1 s, are not seen (in a sample, 6 of 126 words stayed 0.1 to 0.2 s early `[measured]`).
- When the whole shift and the offset of the words after pauses point to different values it says "cannot tell" and does not move everything; that is the case when they differ by more than 60 ms from the shift the end of the last word points to (a recording with a breath or a music tail of more than 0.1 s on its end lands here even when everything really is shifted; check the spectrogram and give `--shift`).
- A whole shift under 50 ms is not fixed (the speech recognition result of the sample was about 40 ms early as a whole against the sound `[measured]`, which is within tolerance). Values placed again in proportion to character count for words stamped inside a pause (`snap-interp`) are estimates and can be off by 0.05 to 0.12 s. On a track with music, pauses are not found, or the dynamics of the music are taken for pauses.
- When the span between the speech and the floor is narrower than 30 dB, `onsets` says so and refuses `--fix`; give it a speech-only track (speech recorded in a quiet room can land here too when the noise floor is high; once you have checked, use `--allow-mix`). Material whose timing drifts is recognised only when 8 or more words after pauses are in place.
- `contrast` compares the bright side and the dark side inside the region. Text with a thick outline measures the contrast between the text and its outline, so the value comes out high. Whether the outline is close to the background colour, so that the edge of the text is lost, is checked with `still --crop`.
- `sync` pairs the nearest items. When the speech side is a word list, it is wrong wherever the word timings are wrong (which is why it is measured once more against the sound). When the speech side is an `audio` result, only appearances after pauses are checked. Look at places that are far off with `strip`.
- In a variable-frame-rate video, frame numbers and stretch lengths drift (`score` flags it `주의`). Make a constant-rate copy with `ffmpeg -i source -vf fps=<fps> copy.mp4` and measure the copy.
- Hold times and frozen-stretch lengths are "frames the picture was shown ÷ fps". Nothing finer than one frame can be measured (0.033 s at 30 fps).
- The default ratios of the safe-zone bands are rough values. They change when a platform changes its interface. Only the `vertical-short` profile has them.
- `shorts_kit.py` does not measure the key, tempo or instruments of the music, or the kinds of sound effects. `sound_kit.py music` gives the band distribution, the centroid and a tempo estimate. Key, instruments, mood and the kinds of sound effects stay "not measured" unless you have a separate source-separation or analysis tool.
- `art_kit.py camera` returns `unknown` when it cannot trust its estimate. A real camera move shorter than about 0.4 s can be left out as a jump. It does not measure field of view, lighting or materials.
- `art_kit.py zones`: rows read as a full-width background band stay in `never_used_rows` (they are also listed in `band_as_background`).
- `shorts_kit.py ambient` counts a second that holds a cut as a busy second.
- Voice: whether a voice is human or synthetic cannot be told. On audio with music only the pitch inside word spans is trustworthy; formants, jitter and shimmer are inflated. Loud music can make a period common to the music come out as the pitch (a warning says so). Voiced stretches shorter than 50 ms are not measured.
- Music tempo: with `--words` it is measured only inside gaps that are still at least 4 s long after `--pad` is trimmed from both ends. Shorts rarely have one, so their tempo is usually `null`.
- `script_kit.py segments`: because of the gaps between segments, a segment can be shorter than `--min-seg`. Transcripts can be wrong, and segment boundaries are candidates (`references/voice-and-script.md`).
- Whether the picture fits the sentence, whether a single screen makes sense on its own, and how the sound is heard: no command can judge these.
