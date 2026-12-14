# Tools and implementation notes

## Contents

1. How to run
2. `shorts_kit.py` commands (moved to `video-measure`)
3. `captions.py` commands
4. `board.py` and `align_words.py`
5. Limits of the tools (moved to `video-measure`)
6. Getting word timings (moved to `video-measure`)
7. Choosing a render path
8. Low-resolution preview
9. ffmpeg recipes (commands that were run)
10. Easing names and formulas
11. What to keep to on screens made by code
12. On a slow machine

## 1. How to run

```bash
S=<skill folder>/scripts                         # this skill: captions.py, board.py
M=<video-measure folder>/scripts                 # the neighbour skill video-measure: shorts_kit.py, align_words.py
python3 -I $M/shorts_kit.py <command> …      # ffmpeg, ffprobe, Python standard library
python3 -I $S/captions.py   <command> …
python3 -I $S/board.py      <command> …
uv run -q --no-project --with faster-whisper python -I $M/align_words.py …   # only speech recognition needs an extra package
kit() { timeout 300 python3 -I <video-measure folder>/scripts/shorts_kit.py "$@"; }           # a function, if you want it shorter
```

- Do not put a whole command in a variable (`KIT="python3 -I …"; $KIT measure …`). zsh does not split the spaces inside a variable, so it fails. Put only the path in a variable, or use a function. Put a `timeout` on heavy commands.

- `-I` keeps other Python files in the working folder from getting in. Always use it when handling downloaded files.
- See the options with `<command> -h`. Regions are `x:y:w:h` (px of the video's canvas, or ratios with `%` appended).
- Put result folders and images in a version folder or a temp folder of the working folder. Never write inside the skill folder.
- `shorts_kit.py` and `align_words.py` live in the neighbour skill `video-measure`: `<video-measure folder>` is `<skill folder>/../video-measure` (usually `~/.claude/skills/video-measure`). This skill holds no copy of them and no forwarders; the commands call the neighbour directly. If that folder is missing, tell the user how to install it (put `video-measure` in the same folder as this skill) and stop.

## 2. `shorts_kit.py` commands

The descriptions of the measuring commands (`measure` `score` `shots` `layout` `still` `sheet` `strip` `compare` `track` `roi` `bbox` `contrast` `colors` `onsets` `sync` `probe` `scan` `audio`) live in the neighbour skill `video-measure`. Read the `shorts_kit.py` section of `video-measure/references/commands.md`. What is there:

- The command table and the options used most
- How to read the results (change events, calm frames, frozen stretches, `borderline`, and what to watch with `track` `contrast` `layout` `shots` `sync` `roi --list` `onsets` `bbox`)
- Corrected values (`corrections.json`, `_drop_cuts` to drop false cuts by time): "Corrections"
- Newer additions: `--fps` to measure on a common frame rate, the change energy per second `ambient`, profiles (`score --profile`)

The `kit` examples in this skill's documents run as they are: `kit` calls `<video-measure folder>/scripts/shorts_kit.py` directly. See the options with `<command> -h`.

## 3. `captions.py` commands

| Command | Use |
| --- | --- |
| `plan words.json -o table.json` | Splits word times into screen groups. A draft screen file (`*.screens.txt`) comes with it |
| `plan … --screens fixed.txt` | Puts a screen split fixed by meaning (by a person, or by you) back onto the word times |
| `check table.json` | Reading-rule check. Also takes a `[{text,start,end}]` list or a scene timeline (`scenes[].caption`). `--md` writes the caption table. The line-length standard is `--max-chars-per-line`, else the value used when the table was made; a line longer than that by more than `--line-slack` characters is flagged, and two lines whose shorter ÷ longer is below `--half-line` are a half line. On vertical-short 1080x1920 the missing values fall back to that profile's built-in values (12 characters, slack 2, half line 0.35). On any other profile or canvas `check` takes `--min-hold`, `--max-lines`, `--max-chars-per-line` from the options or the table's `settings` and stops if one is missing; `--line-slack` and `--half-line` come from the options or the table's `settings`. Without `--line-slack` the line-length item is judged against the known line limit with slack 0 (a limit the person gave is a standard); it prints `기준 없음` ("no standard") only when no line limit is known. Without `--half-line` the half-line item prints `기준 없음` and is left out of the verdict |
| `ass table.json -o captions.ass --style style.json` | ASS captions with an entry motion per word, and a table of when text appears on screen (`captions.times.json`). Also prints the ffmpeg commands that burn it (the special characters of the path are handled, so use them as they are; one line for full size, one for the small preview at half the canvas) |

- Canvas and profile: `--canvas WxH` (from `kit probe`) or the style's `play_res` gives the canvas; `--profile {auto,vertical-short,landscape,square}` gives the profile (default `auto`: from the shape of the canvas; with no canvas at all, `vertical-short` at 1080x1920, which is today's behaviour). Defect standards such as the reading-speed limit are read from `<video-measure folder>/profiles/<profile>.json`; `--baseline FILE` reads them from another file. The reading-speed limit used by `plan` and `check` is, in this order: `--reading-cps`, then `--baseline FILE`, then the profile file. See `<command> -h` for which command takes which option.
- The caption table records its frame: `plan` writes `fps`, and for anything other than vertical-short 1080x1920 also `canvas` ([W, H], when a canvas was given) and `profile`. `check` and `ass` read them when `--canvas` and `--profile` are not given; a `--canvas`, `--profile` (or, for `ass`, a style `play_res`) that contradicts the table stops with exit code 2. A table without these keys is vertical-short 1080x1920, as before, and a `--canvas` or `--profile` that is not vertical-short 1080x1920 stops `check` and `ass` with exit code 2 (plain lists and timelines still take the profile from the options).
- With nothing given it behaves as today (vertical short-form, 1080x1920, 30 fps), and the built-in style and grouping defaults are the vertical short-form profile's (`rules-vertical-short.md`). For any other canvas pass `plan` `--canvas` and `--fps` (`ass` then reads the canvas and the fps from the table, or the canvas from `--canvas` or the style's `play_res`), and give every style and grouping value yourself (measured from references of that format, or chosen by the person ★). If one is missing, the tool stops and lists what is missing with the sentence `스타일 기본값이 없다(레퍼런스를 재야 한다)` ("there are no style defaults; references have to be measured") instead of inventing values.
- The reading-speed check uses the profile's `reading_speed_max`; where the profile has none (`standard: null`) it prints `기준 없음` ("no standard") and leaves the check out of the verdict.

- The frame rate is the caption table's `fps` (set with `plan --fps`). The style file carries no fps. For plain lists and timelines without fps in the table, give `check --fps`, `ass --fps`. For vertical short-form a missing fps is read as 30 (the profile's spec, today's behaviour); for other profiles a table without fps needs `--fps`.

- Grouping options of `plan`: `--max-chars-per-line`, `--max-lines`, `--max-words`, `--gap-break` (a pause at least this long changes the screen), `--lead-frames` (frames by which captions appear before the speech), `--min-hold`, `--tail`, `--emphasis "word,word"`, `--emphasis-file FILE` (emphasis words, one per line, added to `--emphasis`). Outside vertical-short 1080x1920 `plan` stops until the first seven are given, and `--max-chars-per-line` is a hard limit there: a word joins a screen only while the screen can still be split into at most `--max-lines` lines of at most that many characters (when a lone particle is merged, plus `--merge-slack` if given); a single longer word is never cut, gets its own line, and `plan` says so in a note (`긴 낱말`). `--reading-cps` is not a grouping value: it overrides the defect standard and `plan` never asks for it.
- `--join-gap S` (a screen stays until the next one when the next starts within S seconds) and `--merge-slack N` (extra characters allowed when a lone particle is merged into the previous screen) have built-in values only on vertical-short 1080x1920 (`plan -h`). Elsewhere they are not applied unless given (no joining, slack 0), and `plan` prints one line naming them with `없음(레퍼런스를 재야 한다)` ("none (measure references)"). Given values are applied and written into the table's `settings`. The same line names the line re-break slack (the characters by which a line re-broken at a meaning boundary may pass `--max-chars-per-line`): it has a built-in value only on vertical-short 1080x1920, no option, and is 0 elsewhere.
- Screen file: one line = one screen, ` / ` = line break, `{…}` = emphasis. Keep the word count (wrong letters may be corrected). To write several words as one token, append `<count>` (`쉰다섯 경기를` → `55경기를<2>`). For a summary caption that does not repeat the speech, put `@start-end ` (seconds) at the front of the line and delete the words spoken in that span from the file (the line stands in for them). The `# start-end s` appended to the draft's lines is that screen's speech time (for reference; look at it when setting the time of an `@` line). Even if the total word count matches, it refuses when words dropped in one place and were added in another (`--trust-order` turns this off). When the word count does not match, it says on which line of the file which word is extra or missing.
- In captions where words pile up, `check` also flags screens whose "time left after everything has appeared" (from the last word appearing until the screen changes) is shorter than `--min-hold`. If groups appear at once, give `--mode group` (or `highlight`) to turn this check off. Overlaps are compared with every group still on screen at that time, not only the previous one. For captions without punctuation, only screens ending in a clear sentence ending are taken as sentence ends and the speech-style result is reported as "reference" only. Mixed speech styles are reported apart from the flagged items (it is the script's job and cannot be fixed by splitting screens).
- Caption mode (`--mode`): `stack` (words pile up at their own times and stay until the group ends), `group` (a group appears at once), `highlight` (the whole group is on screen and only the spoken word changes colour).
- Style values: `assets/caption_style.example.json`. `ass --print-style` prints the built-in style JSON to copy and change (vertical-short 1080x1920 only; for other profiles it says there is none). The entry motion is written in `enter` as frame count, easing name, starting size, move in px, opacity frames and overshoot (`overshoot`, as a ratio of the end size). Frames are frames at the table's fps; the vertical-short built-in defaults (entry 4 frames, fade 2 frames, counted at 30 fps) are converted to the same length in seconds at another fps, while values written in a style file are used as written. What the values mean and how to choose them: `references/captions.md` §3.
- `font_size` is based on the typeface's line height. The real height of one Hangul glyph is about 65% of it (in Noto Sans CJK KR, 108 → about 70 px). A target given as glyph height is matched by measuring with `bbox` after a test burn.
- When emphasis is put in a coloured box (`emphasis.box`), text inside the box is drawn without an outline. Give it a text colour that contrasts with the box. The box is drawn in all three modes (in `highlight`, words inside a box are not given the pointing colour).
- `"blur"` (outline blur) and `"outline_alpha"` (outline opacity 0-1) make black blurred captions. With `--max-lines 1` every screen comes out as one line.
- If the project has its own renderer that draws captions, do not burn ASS; let that renderer read the caption table (JSON). The table holds the frame numbers of groups and words, the lines and the emphasis ranges.
- ASS cannot do rounded box corners, per-glyph gradients or fine baseline adjustment when typefaces are mixed. Make such parts with a renderer such as HTML.

## 4. `board.py` and `align_words.py`

- `board.py check folder` / `board folder -o board.html` / `requirements folder --select "…" -o requirements.md`: `references/library.md` §9-§11. `check` exits with code 1 when something falls short, and `board` does not build when something falls short (`--force` is for previewing).
- `align_words.py speech -o words.json [--script script.txt] [--lang ko] [--model small]` (in `video-measure`): "Getting word timings" in `video-measure/references/commands.md`.

## 5. Limits of the tools

The limits of the tools moved to "Limits of the tools" in `video-measure/references/commands.md`. Read it before you use a number. Report a value that hits a limit as "not measured" or "checked by eye".

Only the ones hit most often, again: on live action or grainy footage "calm stretches" and "frozen stretches" are not found. Commands that tell text apart by brightness only (`roi` `track` `bbox`) count the background as text when it is as bright as the text. On a track with music `onsets` refuses to fix. No command can judge whether the picture fits the sentence, whether one screen makes sense on its own, or how the sound is heard.

## 6. Getting word timings

How to get word timings moved to "Getting word timings" in `video-measure/references/commands.md`. What is there: the order to get them in (times from the synthesis tool → the project's alignment → speech recognition), how to use `align_words.py`, checking and fixing with `onsets`, the recurring errors of speech recognition. The commands are the same.

```bash
uv run -q --no-project --with faster-whisper python -I <video-measure folder>/scripts/align_words.py narration.wav -o words.json --lang ko --script script.txt
python3 -I <video-measure folder>/scripts/shorts_kit.py onsets narration.wav --words words.json --spectro onsets/ -o onsets.json
python3 -I <video-measure folder>/scripts/shorts_kit.py onsets narration.wav --words words.json --fix words.fixed.json     # a new file fixed as the verdict says (whole shift → words after pauses)
```

The verdict table of `onsets` and what `--fix` does are in `references/captions.md` §1, unchanged. `onsets` counts frames at its own `--fps` (30 unless given): give it the video's fps. Use one set of extracted word times for captions, cuts and sound effects.

## 7. Choosing a render path

| Situation | Path |
| --- | --- |
| The project has a renderer | Use it. Read its documents first |
| Only captions, camera moves, transitions and sound go on top of source clips | ffmpeg alone does it: `captions.py ass` + the recipes in §9 |
| Lots of typography, shapes and micro-motion | A renderer that captures HTML frame by frame (a timeline animation library + a headless browser) or a React-based video renderer |
| 3D graphics | A 3D library that gives the same result for each frame (time computed from the frame number) |
| Effects that go into the pixels, such as blur, colour, crop and shake | Burn them with ffmpeg |

Tell the user first about any path that needs a new tool installed.

## 8. Low-resolution preview

The content is the same as the final; only the pixels are reduced to half the canvas. Length, frame count and timing must not change.

| Render method | How |
| --- | --- |
| Headless browser capture | Keep the viewport at the canvas size (W×H) and set the device scale factor to 0.5 (`deviceScaleFactor: 0.5`). The layout stays as it is and half the canvas comes out (for 1080x1920: viewport 1080×1920, out comes 540×960) |
| React-based renderer | The output scale option (for example `--scale=0.5`) |
| ffmpeg filter graph | At the end `scale=W/2:H/2:flags=area` (for 1080x1920: `scale=540:960:flags=area`), a fast preset and a high CRF |
| Cannot render again | Shrink the finished video (the command below). This is not a preview but a check copy |

```bash
# W, H: the video's canvas (kit probe)
ffmpeg -i final.mp4 -vf "scale=$((W/2)):$((H/2)):flags=area" -c:v libx264 -preset veryfast -crf 28 -c:a aac -b:a 96k preview.mp4
# for 1080x1920:
ffmpeg -i final.mp4 -vf "scale=540:960:flags=area" -c:v libx264 -preset veryfast -crf 28 -c:a aac -b:a 96k preview.mp4
```

If the project's renderer has no low-resolution mode and shared files would have to change, propose a mode switched on by an environment variable or option and get permission. Until then, either (1) copy the render script for this video only and change just the scale, or (2) look at one still per scene and render only the problem sections briefly at final quality. Either way, leave the shared files as they are.

## 9. ffmpeg recipes (commands that were run)

These forms were run and checked on ffmpeg 8. The numbers are examples; replace them with library values. `W`, `H` and `FPS` are the video's canvas and fps (from `kit probe`); each recipe that depends on them is written with these variables and followed by the worked example for 1080x1920 at 30 fps. In scripts add `-nostdin` and a time limit.

**Camera move on a still picture**: 100%→106%, 90 frames, centred. Scale up 2x first, or it judders.

```bash
ffmpeg -loop 1 -i image.png -vf "scale=$((W*2)):$((H*2)):flags=lanczos,zoompan=z='1+0.06*on/89':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=90:s=${W}x${H}:fps=${FPS}" \
  -frames:v 90 -c:v libx264 -crf 18 -pix_fmt yuv420p out.mp4
# for 1080x1920 at 30 fps:
ffmpeg -loop 1 -i image.png -vf "scale=2160:3840:flags=lanczos,zoompan=z='1+0.06*on/89':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=90:s=1080x1920:fps=30" \
  -frames:v 90 -c:v libx264 -crf 18 -pix_fmt yuv420p out.mp4
# zoom in while slowing down (power2.out, 30 frames, 10%):  z='1+0.10*(1-pow(1-on/29,3))'
# move: join a start ratio and an end ratio, as in x='(iw-iw/zoom)*(0.3+0.4*on/89)'
```

**Transition**: both pieces must have the same size and frame rate. `offset` is the length of the first piece − the transition length. Resulting frame count = first + second − transition frames.

```bash
ffmpeg -i a.mp4 -i b.mp4 -filter_complex "[0:v][1:v]xfade=transition=slideleft:duration=0.2:offset=1.8,format=yuv420p[v]" -map "[v]" out.mp4
```

Useful kinds: `fade` `fadeblack` `fadewhite` `dissolve` `wipeleft/right/up/down` `slideleft/right/up/down` `smoothleft/right/up/down` `coverleft/…` `revealleft/…` `circleopen` `circleclose` `zoomin` `hblur` `pixelize` `radial` `squeezeh/v`. Pick the one whose layer values match the reference's transition; if none matches, make it in the HTML renderer.

**Joining clips of different specs with a hard cut**: match size, pixel aspect ratio and frame rate first (without `setsar=1`, `concat` refuses). Resulting frame count = the sum of the pieces' frame counts. Check with `scan` that the cut landed on the planned frame.

```bash
N="scale=${W}:${H}:force_original_aspect_ratio=increase,crop=${W}:${H},setsar=1,fps=${FPS}"
# for 1080x1920 at 30 fps:
N="scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30"
ffmpeg -i a.mp4 -i b.mp4 -filter_complex "[0:v]trim=0:1.2,setpts=PTS-STARTPTS,${N}[v0];[1:v]trim=2.0:3.1,setpts=PTS-STARTPTS,${N}[v1];[v0][v1]concat=n=2:v=1:a=0[v]" -map "[v]" -an video_only.mp4
```

In zsh `$N[v0]` is expanded as an array subscript and the filter becomes an empty string. Wrap it in braces, as in `${N}[v0]`.

**Burning captions**

```bash
ffmpeg -i in.mp4 -vf "fps=${FPS},ass=captions.ass" -c:a copy out.mp4        # to give a font folder: ass=captions.ass:fontsdir=fonts
# for 30 fps:
ffmpeg -i in.mp4 -vf "fps=30,ass=captions.ass" -c:a copy out.mp4
```

**Holding the end screen and finishing the sound**: add 1.5 s of the last frame and fade the sound out over 0.8 s (an example that comes to 3.5 s in all).

```bash
ffmpeg -i in.mp4 -filter_complex "[0:v]tpad=stop_mode=clone:stop_duration=1.5[v];[0:a]apad=whole_dur=3.5,afade=t=out:st=2.7:d=0.8[a]" -map "[v]" -map "[a]" out.mp4
```

Give `apad` the total length (`whole_dur`). An `apad` without a length never ends.

**Setting the final loudness**: do it in two passes. Measure first, then put the measured values in and set it linearly (`linear`). The peak rises after encoding, so give −1.5 as the target peak. The numbers are the vertical short-form target (the profile's `loudness` and `true_peak_max`, `rules-vertical-short.md` §11); where the profile's `loudness` is `no standard`, take no target from another profile.

```bash
ffmpeg -i in.mp4 -af "loudnorm=I=-15:TP=-1.5:LRA=11:print_format=json" -vn -f null - 2>&1 | sed -n '/^{/,/^}/p' > ln.json
ffmpeg -i in.mp4 -c:v copy -ar 48000 -c:a aac -b:a 192k \
  -af "loudnorm=I=-15:TP=-1.5:LRA=11:measured_I=<input_i>:measured_TP=<input_tp>:measured_LRA=<input_lra>:measured_thresh=<input_thresh>:offset=<target_offset>:linear=true" out.mp4
python3 -I $M/shorts_kit.py audio out.mp4        # measure again
```

**Lowering the music while someone speaks**

```bash
ffmpeg -i speech.wav -i music.wav -filter_complex "[0:a]asplit=2[v1][v2];[1:a][v1]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=300[duck];[v2][duck]amix=inputs=2:normalize=0[out]" -map "[out]" mix.wav
```

**Cutting and joining in a quiet gap**: the list of pauses comes from `shorts_kit.py audio speech.wav --speech-only`. The picture is joined as it is and only the sound overlaps by 0.1 s (3 frames at the vertical-short 30 fps). The whole overlap must lie inside the pause.

```bash
ffmpeg -i in.mp4 -filter_complex "[0:v]trim=0:3.4,setpts=PTS-STARTPTS[v0];[0:v]trim=4.0:7.0,setpts=PTS-STARTPTS[v1];[0:a]atrim=0:3.45,asetpts=PTS-STARTPTS[a0];[0:a]atrim=3.95:7.0,asetpts=PTS-STARTPTS[a1];[v0][v1]concat=n=2:v=1:a=0[v];[a0][a1]acrossfade=d=0.1:c1=tri:c2=tri[a]" -map "[v]" -map "[a]" out.mp4
```

**Phone check copy (30 MB or less)**: bitrate (kbps) = 30 × 8000 × 0.93 ÷ length (s) − 128 for the sound.

```bash
ffmpeg -i final.mp4 -c:v libx264 -preset veryfast -b:v 4300k -maxrate 4800k -bufsize 9600k -c:a aac -b:a 128k -movflags +faststart check.mp4
```

**Other**

- A source with a variable frame rate: even it out first with `-vf fps=${FPS}` (vertical-short example, 30 fps: `-vf fps=30`).
- Counting frames: `ffprobe -v error -count_frames -select_streams v -show_entries stream=nb_read_frames -of csv=p=0 file`.
- No black between cuts: when joining pieces, lay the first frame of the next piece (or the same picture) underneath. After joining, check that `measure`'s "black frame between cuts" is 0.
- Width and height even.
- When an `overlay` coordinate expression makes motion from the frame number, compute it from `t`, not `n` (`floor(t*FPS+0.5)`; vertical-short example, 30 fps: `floor(t*30+0.5)`). In the ffmpeg tested, `n` started at 1 on the first frame and the motion came out one frame early `[measured]`. Add `eval=frame`. After burning, check the position on the first frame with `strip`.

## 10. Easing names and formulas

t is the progress from 0 to 1, value = start + (end − start) × f(t). These are the names `captions.py` and `track` use. When moving to another tool, match with these formulas.

| Name | f(t) | Feel |
| --- | --- | --- |
| `linear` | t | Steady |
| `power1.out` | 1 − (1−t)² | Slight slow-down |
| `power2.out` | 1 − (1−t)³ | Slow-down |
| `power3.out` | 1 − (1−t)⁴ | Strong slow-down |
| `power4.out` | 1 − (1−t)⁵ | Very strong slow-down |
| `expo.out` | 1 − 2^(−10t) | Shoots out and stops |
| `sine.out` | sin(tπ/2) | Smooth slow-down |
| `back.out(s)` | 1 + (s+1)(t−1)³ + s(t−1)² | Goes past the end value and comes back. With s=1.7 the overshoot is about 10% |
| `power2.in` | t³ | Speed-up (for exits) |
| `power2.inOut` | t<0.5: 4t³, otherwise 1 − (−2t+2)³/2 | Speed-up, then slow-down |

A motion of n frames uses f(j/n) on frame j (from 0) and reaches the end value on frame n.

## 11. What to keep to on screens made by code

- Compute time from the frame number, not the wall clock. The same frame must draw the same picture whenever it is drawn (fix the seed of random values; springs as functions of the frame number).
- Do not animate `display` or `visibility`. Use opacity and transforms (move, scale).
- Fix the frame count of each piece, and count the total frames after joining.
- Fix the stacking order: background → assets → graphics → captions → fixed elements on top.
- Capture web fonts only after they have all loaded. A missing font is replaced silently by another.
- Burn pixel effects (blur, colour correction, shake) with ffmpeg instead of CSS filters.
- Align text by its baseline. When typefaces are mixed, correct the baseline difference by value.
- Render a still with real sentences in the video's language. Line spacing and boxes fitted with Latin placeholder text go wrong with Hangul.

## 12. On a slow machine

- Run rendering, speech recognition and large video encodes one at a time. If the project has a lock script, go through it.
- Put a time limit on long commands, and check afterwards that no processes are left.
- `measure` scales down to 480 px height before measuring, so it is light. When measuring several videos, still run them one after another.
- If the final render takes long, render only sections to check, and render the whole once, after approval.
