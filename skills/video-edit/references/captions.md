# Making and fixing captions only

Follow this when you take speech and a script (or word times) and make captions, or fix the sync, reading or motion of existing captions. The caption steps of flow A (improve) and flow C (new edit) follow this document too.

Caption quality is decided in three places: do the word times match the sound (§1), is each screen split by units of meaning (§2), and was the burned picture measured again (§5). Style values (§3) come after that.

Every caption table and style states the canvas (WxH) and the fps it was made for. Positions and sizes are px of that canvas; times are frames at that fps (plus seconds).

## Contents

0. Check what you received
1. Make the word times trustworthy
2. Splitting into screens
3. Style values
4. Making and test burns
5. QA
6. What to hand over

```bash
kit() { timeout 300 python3 -I <video-measure folder>/scripts/shorts_kit.py "$@"; }
cap() { python3 -I <skill folder>/scripts/captions.py "$@"; }
```

## 0. Check what you received

- Speech track: is there one without music mixed in? If not, say first that the sync cannot be checked ("sync" section of `references/improve.md`).
- Script and word times: even when word times were handed over, do the check of §1. It is the same whoever made them.
- Canvas and frame rate: read them from the video with `kit probe`; never assume them. The caption table's `fps` is the basis of every time; if it differs from the video, the frame boundaries go wrong. `captions.py` with no canvas options works as for vertical short-form at 1080x1920 and 30 fps. For any other canvas give `plan` `--canvas WxH` and `--fps` (§3, `references/tools.md` §3); `plan` writes the fps, and for a canvas other than vertical-short 1080x1920 also `canvas` and `profile`, into the caption table, and `check` and `ass` read them from there. `onsets` and `sync` read no video and count frames at their own `--fps` (30 unless given): pass them the video's fps.
- Does the project have a renderer that draws captions? If so, do not burn ASS; hand the caption table (JSON) to that renderer.
- Where the style values come from: the library (`library.json`) → the channel identity → otherwise `[default]` (vertical short-form only; for other profiles `none (measure references)`: the values are measured from references of that format or chosen by the person ★). Write in the QA document which one you used.

## 1. Make the word times trustworthy

Word times from speech recognition carry two recurring errors.

- **Words after a pause are early.** Recognition attaches a mid-sentence pause to the front of the next word, so the start of the word after the pause is stamped 0.1-0.35 s early. Used as it is, the next caption appears while the speech is paused. The word after a pause is usually the first word of a sentence or phrase, the spot the eye catches most.
- **Everything is shifted as a whole.** This happens when the audio was cut and joined, when the times come from another take, or when leading silence was removed without fixing the times. Every caption is early or late by the same amount.

```bash
kit onsets narration.wav --words words.json -o v1/onsets.json --spectro v1/onsets   # read the verdict
kit onsets narration.wav --words words.json --fix v1/words.fixed.json              # make a new file fixed as the verdict says
```

`onsets` finds the pauses in the sound, compares them with the word times and gives one of the verdicts below. `--fix` fixes as the verdict says.

| Verdict | Meaning | What `--fix` does |
| --- | --- | --- |
| Everything is N ms late (early) | Most pauses fit only if the word times move by that much. The end of the last word is off in the same direction | Moves everything first, then fits the words after pauses |
| N words after pauses are off | The whole is right; only words after pauses are early | Moves the start of those words to the time the sound starts again, and pulls the end of the previous word back to the time the pause starts |
| Cannot tell | The shift the words after pauses point to and the shift the end of the last word points to differ by more than 60 ms. Either everything is shifted and a breath or a music tail is stuck to the end of the recording, or the whole is right and only the words after pauses were stamped late | Fixes nothing and refuses (fixing in the wrong direction would break words that were right). Look at a few words that are not after a pause in the spectrogram and add `--shift <ms>` (everything is shifted) or `--shift 0` (only words after pauses are off) |
| Drifting apart | The remaining offset of the words after pauses grows in one direction over time by more than 60 ms. The times were extracted from audio at another speed, or the material has another frame rate | Refuses. Extract the word times again from the same audio file (if the spectrogram shows it is not drifting, add `--shift 0`) |
| Track with music or noise | The span between the speech level and the floor of the pauses is narrower than 30 dB. The pauses found may be the dynamics of the music | Gives the verdict as `[estimated]` and refuses (it fixes only with `--allow-mix`, and the result is `[estimated]`). Get a speech-only track |
| Word boundaries do not match the pauses | More than 30% of the pauses fall in the middle of a word or have no partner. Words are missing or the times belong to another recording | Does not fix. Extract the word times again |
| All within tolerance | The words after pauses are right | Nothing to move |

- Short words stamped entirely inside a pause are placed again together with the following word, in proportion to their character counts (`"src": "snap-interp"`; an estimate). Places where moving would break the word order or need a move of more than 0.5 s are skipped, and their number is reported. The original file is not touched (giving the same path as the original is refused).
- **Running `onsets` again after `--fix` and getting "0 places" is not verification.** It was fitted to the same pauses, so of course it fits. The reason to run it again is to see whether pauses in the middle of a word or pauses without a partner remain. Whether the times match the sound is checked with the "burned picture ↔ sound" sync of §5 and by ear.
- **Words that follow each other without a pause are not checked by this method.** Word boundaries stamped 0.1-0.2 s early at gaps shorter than 0.1 s (closures, a short breath after a comma) stay as they are. In a 126-word sample, 6 places were like that `[measured]`. In the spectrogram (`--spectro`) look at a few places where the red line (the word time) is off the left edge of a sound block, and put 2-3 fast phrases on the list to check by ear in the preview.
- A whole shift under 50 ms is not treated as a shift. Then only the words after pauses are fitted and the rest stays (it is within the profile's `sync_tolerance_frames`).
- It is normal for the number of moved words to be larger than the "outside tolerance" count (the profile's `sync_tolerance_frames`) in the verdict line (sample: 22 off, 39 moved `[measured]`). Words after pauses that are off by more than half a frame are fitted to the sound even within tolerance, and words stamped inside a pause are placed again together with the following words. Each word keeps its source in `src`: `match` (as recognised), `interp` (filled from its neighbours because the script's letters differ), `…+snap` (moved to the sound because it follows a pause), `snap-interp` (an estimate placed again in proportion to character count in the span after a pause).
- `align_words.py` applies this correction by default (`--no-snap` turns it off). When the verdict is "cannot tell", "drifting apart", "track with music or noise" or "boundaries do not match", it does not correct and says why (`time_fix.applied` in the JSON is `false`). Then check with `onsets` and run `--fix` separately. The state before correction (whole shift, number of early words) stays in the output and in `time_fix`.
- Words whose script letters differ from the recognised letters, such as numbers and loanwords (`"src": "interp"`), are values filled in from their neighbours and are often wrong. If such a word is emphasised, check it in the spectrogram yourself.
- Where one word is stamped long across a pause ("the pause is inside the word"), compare the lengths stamped before and after the pause with the character count, and move it as "a word spoken after the pause" only when the part after clearly fits better. When that cannot be told, it is not moved and the word is listed in the output. Look at that place in the spectrogram yourself.
- On a track with music, pauses are not found, or the dynamics of the music are taken for pauses (on one reference mix, 36 "pauses" were found `[measured]`). `onsets` recognises such a track by the span between the speech and the floor and refuses `--fix`.
- Each word needs an `end` to be fixed. Words without a start time (numbers WhisperX could not align and the like) are skipped and counted.

## 2. Splitting into screens

```bash
cap plan v1/words.fixed.json -o v1/captions.json --max-chars-per-line 11        # the draft and v1/captions.screens.txt
#   fix screens.txt
cap plan v1/words.fixed.json -o v1/captions.json --screens v1/captions.screens.txt --max-chars-per-line 11
cap check v1/captions.json --md v1/captions.md
```

The example is for a 1080x1920 canvas at 30 fps (vertical short-form). For any other fps add `--fps` (the video's, from `kit probe`). For any other canvas add `--canvas WxH` and give every grouping value yourself, measured from references of that format or chosen by the person ★; `plan` stops and lists what is missing (§3). Two more grouping values exist only on vertical-short 1080x1920: `--join-gap S` (a screen stays until the next one when the next starts within S seconds) and `--merge-slack N` (extra characters allowed when a lone particle is merged into the previous screen). Elsewhere they are not applied unless you give them (no joining, slack 0); neither is the one character by which a line re-broken at a meaning boundary may pass the line-length standard on vertical-short 1080x1920 (no option; 0 elsewhere). `plan` prints one line naming them with `없음(레퍼런스를 재야 한다)` ("none (measure references)"). Values you give are written into the table's `settings`. For a canvas other than vertical-short 1080x1920 the table also records `canvas` ([W, H], when known) and `profile`. A table without them is vertical-short 1080x1920: `check` and `ass` stop when given a `--canvas` or `--profile` that says otherwise. Emphasis words can also come from a file, one per line: `--emphasis-file FILE` (added to `--emphasis`).

Outside vertical-short 1080x1920, `--max-chars-per-line` is a hard limit. `plan` adds a word to a screen only while the screen can still be split into at most `--max-lines` lines of at most that many characters each (when a lone particle is merged into the previous screen, plus `--merge-slack` if you give it). A single word longer than the limit is never cut: it gets its own line, and `plan` says so in a note (`긴 낱말`); its own check then flags that line as long.

The automatic grouping is a draft. Fixing `captions.screens.txt` the way a person reads decides most of the caption quality.

| How to write | Meaning |
| --- | --- |
| One line | One screen |
| ` / ` | Line break |
| `{…}` | Emphasis (it can cover part of a word: `{55경기}를`) |
| `55경기를<2>` | Use this one token for 2 original words ("쉰다섯 경기를"). For turning spelled-out numbers into digits |
| `@3.47-6.30 text` | A summary caption that does not repeat the speech. Give the time yourself. **This line stands in for the words spoken in that span, so delete them from the file** (keeping both gives a word-count error). Spans must not overlap. `<count>` does not work on this line |
| `# 4.88-6.42초` at the line end | The speech time of that screen, written by the draft (for reference). Keep it or delete it. The time of an `@` line is read from this value on the screens it replaces (start of the first screen to end of the last) |

What to look at while fixing:

- Does one screen make sense on its own? Do not split a modifier from what it modifies, a number from its unit, or a name from its particle.
- Attach screens left with only a particle or ending, and one-word short screens, to the previous screen.
- Break lines where a meaning ends too. If the two lines differ a lot in length (a half line), change the split.
- Write numbers as digits, not spelled out as spoken (the eye reads "55경기" faster than "쉰다섯 경기"). If the channel decided otherwise, follow that.
- One emphasis per screen. Pick it by asking what you would keep if only one could stay on that screen.
- Either keep punctuation on screen or drop it, one way throughout. If it is dropped, the speech-style check of `check` takes only screens ending in a clear sentence ending (…니다, …어요, …었다) as sentence ends, and reports its result as "reference" only.
- **Mixed speech styles cannot be fixed by splitting screens.** `check` reports "two or more speech styles are mixed" separately from the flagged items. Captions write what was said, so fixing it means changing the script and the recording. In caption work, write "the script mixes N sentences in 합쇼체 and M in 해요체" and hand it on, apart from whether the reading rules pass.
- When a word-count error appears, the message says on which line of the screen file which word is extra or missing. Even if the total matches, it refuses when a word dropped from one line and was added on another (made as it is, the captions in between would appear one word off). Give `--trust-order` only when you rewrote so many letters that this comparison flags wrongly.
- Running `plan` again with `--screens` does not overwrite the screen file. The draft file (`captions.screens.txt`) is written only when run without `--screens`.
- Summary captions (`@`) are left out of the word-sync check of `sync` (a person set their times). Whether they appear at the right moment is checked in the preview.

What `check` looks at: screens left with only a particle, hold time (characters ÷ reading speed), **time left after everything has appeared** (in the piling-up mode, from the moment the last word appears until the screen changes), number and length of lines, half lines, frame boundaries, overlaps, sentence-end speech style. If the groups will be burned to appear all at once, give `--mode group` (or `highlight`); then "time left after everything has appeared" is not checked. Remove flagged items by fixing the split; for one kept on purpose, write the reason. If "time left after everything has appeared" is short, move the last words of that screen to the next one or raise `--tail`. The reading-speed limit is the profile's `reading_speed_max`; where the profile has none, `check` prints `기준 없음` ("no standard") for that check and leaves it out of the verdict. The limit used is, in this order: `--reading-cps`, then the file given with `--baseline`, then `<video-measure folder>/profiles/<profile>.json`. A line is "long" when it exceeds the line-length standard by more than `--line-slack N` characters, and two lines are a "half line" when the shorter ÷ the longer is below `--half-line R`. Both come from the option, then the table's `settings` (`line_slack`, `half_line`), then the vertical-short 1080x1920 values (see `check -h`). On any other profile or canvas with neither: the line-length item is judged against the known line limit (`--max-chars-per-line` or the table's `settings`) with slack 0, because a limit the person gave is a standard, and it prints `기준 없음` only when no line limit is known; the half-line item prints `기준 없음` and is left out of the verdict.

Give `--lead-frames` (frames by which captions appear before the speech) only when there is a value measured from references. The default is 0. One frame of lead, plus frame snapping (±0.5 frame) and the error left in the word times, makes places that exceed the profile's `sync_tolerance_frames`. When you use a lead, check in the sound-based sync of §5 that the earliest place is not early by more than that tolerance.

## 3. Style values

Copy `assets/caption_style.example.json` and change it (`ass --print-style` prints the built-in style of the profile, which exists only on vertical-short 1080x1920; elsewhere it says there is none). With nothing given, `captions.py` behaves as today: vertical short-form at 1080x1920, 30 fps, and values you leave out of the style file are its built-in defaults. Those built-in defaults are the vertical short-form profile's defaults (`rules-vertical-short.md`). For any other canvas there are no defaults, `none (measure references)`: give every style value yourself in the style file, measured from references of that format or chosen by the person ★. `ass` takes the canvas from `--canvas WxH` (from `kit probe`), the style's `play_res` or the `canvas` the caption table records, and the fps from the caption table (`--fps` only for plain lists and timelines without one). A `--canvas`, `--profile` or `play_res` that contradicts the table stops the tool. If a value is missing, the tool stops and lists what is missing, with the sentence `스타일 기본값이 없다(레퍼런스를 재야 한다)` ("there are no style defaults; references have to be measured"), instead of inventing values. Never scale a vertical-short value to another canvas.

- **`font_size` is not the glyph height.** The ASS font size is based on the typeface's line height, so the real height of one Hangul glyph is about 65% of it (in Noto Sans CJK KR, 108 → about 70 px). A target given as "glyph height N px" is matched by measuring with `bbox` or `still --grid --crop` after a test burn.
- **Position**: `x`, `y`, `anchor`, in px of the canvas. Even with both lines on screen, the text must stay outside the bands the platform covers: the profile's `safe_zone` (vertical short-form bands, `[default]`: `rules-vertical-short.md` §14). Where the profile has no safe zone the check is `no standard` and `bbox` reports the extent only. Check over the whole video with `bbox` in §5.
- **Mode (`mode`)**: `stack` (words pile up at their own times; the speech rate shows as it is), `group` (a group appears at once; easy to read), `highlight` (the whole group is on screen and only the spoken word changes colour). Follow the references if there are any; otherwise `stack` `[default]` (vertical short-form; other profiles `none (measure references)`).
- **Emphasis**: two ways. (a) Coloured text with a thick outline (the default example). (b) Put it in a coloured box: `"emphasis": {"color": "#101418", "box": {"color": "#FFD23F", "pad": 8}}`. Text inside the box is drawn without an outline, so give it a text colour that contrasts with the box (dark text on a light box). Over photos and video, (b) is safer (`rules.md` §7 and `rules-vertical-short.md` §7). In `highlight` mode, words inside a box are not given the pointing colour (if it equals the box colour, the text disappears).
- **Blur and outline opacity**: `"blur": 12` blurs the outline (black blurred captions), `"outline_alpha": 0.85` makes the outline slightly see-through. When copying a reference's blur width, match `outline` (width) and `blur` together.
- **Entry motion (`enter`)**: `frames` (length), `ease` (easing name), `scale_from` (starting size ratio), `dy`·`dx` (px between the starting and the end position), `fade_frames` (frames until fully opaque), `blur_from`, `overshoot`. Frames are frames at the caption table's fps. The vertical-short built-in defaults (entry 4 frames, fade 2 frames, counted at 30 fps; `rules-vertical-short.md`): at another table fps they are converted to the same length in seconds. Values written in a style file are used as written, in frames at the video's fps.
  - `overshoot` is how far the size goes past the end size and comes back (0.06 = 6% larger, then back; largest at 70% of the progress). The `back.out(1.7)` easing alone overshoots only about 10% of the distance moved. With `scale_from` 0.85 that is 1.5%, barely visible. When a bounce is needed, write `overshoot` yourself.
  - Use the length, overshoot and easing measured from references with `track`. Without them, 4-6 frames and 0-6% overshoot `[default]` (vertical short-form, `rules-vertical-short.md` §8; other profiles `none (measure references)`).
- When something ASS cannot do is needed (rounded box corners, per-glyph gradients, fine baseline adjustment on lines that mix typefaces), make it with a renderer such as HTML. The caption table (JSON) can be used as it is.

## 4. Making and test burns

```bash
cap ass v1/captions.json -o v1/captions.ass --style v1/style.json      # captions.times.json (when text appears on screen) comes with it
# W, H, FPS: the canvas and fps of the caption table (from kit probe); test burns are made at half the canvas
# Test burn 1: plain background (for measuring). Half the canvas is enough (pixel values come out at that size; for vertical short-form bbox also gives the values at 1080 wide)
ffmpeg -nostdin -v error -y -f lavfi -i "color=c=0x2a5a48:size=${W}x${H}:rate=${FPS}:duration=<speech length>" -i narration.wav \
  -vf "ass=filename=v1/captions.ass,scale=$((W/2)):$((H/2))" -c:v libx264 -crf 28 -preset veryfast -c:a aac -shortest v1/qa/preview_plain.mp4
# for 1080x1920 at 30 fps:
ffmpeg -nostdin -v error -y -f lavfi -i "color=c=0x2a5a48:size=1080x1920:rate=30:duration=<speech length>" -i narration.wav \
  -vf "ass=filename=v1/captions.ass,scale=540:960" -c:v libx264 -crf 28 -preset veryfast -c:a aac -shortest v1/qa/preview_plain.mp4
# Test burn 2: over the real video (or its brightest and busiest scene). See whether it reads
ffmpeg -nostdin -v error -y -i video.mp4 -vf "ass=filename=v1/captions.ass,scale=$((W/2)):$((H/2))" -c:v libx264 -crf 28 -preset veryfast -c:a copy v1/qa/preview.mp4
# for 1080x1920:
ffmpeg -nostdin -v error -y -i video.mp4 -vf "ass=filename=v1/captions.ass,scale=540:960" -c:v libx264 -crf 28 -preset veryfast -c:a copy v1/qa/preview.mp4
```

- Give the background colour as one quoted argument (written as `$var:s=…` in zsh, it is taken as a variable modifier and breaks).
- The burn command that `ass` prints has the special characters of the path handled. Use the first line for the real burn (full size) and the second line (`scale=…,ass=…`, half the canvas: `scale=540:960` for 1080x1920) for the small preview. For the preview size in the commands above, use the size the tool prints: it rounds half the canvas to even numbers (1366x768 gives `684:384`, while `$((W/2))` gives 683).
- The background of test burn 2 must be a video without captions. Burned over a finished video that already has captions, `contrast` and `bbox` measure the old captions too. If there is no caption-free source, use a few stills of the brightest and busiest scenes as the background (`ffmpeg -loop 1 -i scene.png …`) and write in the QA document that you did.
- When the entry has a fade, the outline's opacity and blur fill in together toward the style values (they do not jump at the end).
- If a typeface is missing on the computer, another one replaces it silently. Check with `fc-match "typeface name"` and look at a still.
- Do the real burn once, after §5 passes. It re-encodes the video, so do not overwrite the original.

## 5. QA

| What to check | Pass standard | Command |
| --- | --- | --- |
| Reading rules | 0 flagged (any kept: reason); items printed as `기준 없음` are out of the verdict | `cap check v1/captions.json` (`--mode group` if groups appear at once; a table made for another canvas carries its `canvas` and `profile`, so no `--canvas` is needed) |
| Reading (person) | Each screen makes sense on its own, the emphasised words are right | Read `captions.md` from start to end |
| Sync (plan) | Captions appear within the profile's `sync_tolerance_frames` of the word times | `kit sync --captions v1/captions.times.json --speech v1/words.fixed.json` |
| Sync (burned picture ↔ sound) | Every paired "start after a pause" within the profile's `sync_tolerance_frames`, and for captions that appear word by word, 0 unpaired | `kit roi v1/qa/preview_plain.mp4 --crop <caption region> --ink-min 180 --list -o v1/qa/roi.json` → `kit audio narration.wav --speech-only --min-gap 0.1 -o v1/qa/narr.json` → `kit sync --captions v1/qa/roi.json --speech v1/qa/narr.json` |
| Text extent | Outside the profile's safe-zone bands throughout the video (the band ratios are `[default]`; profile without a safe zone: `no standard`, report the extent). To compare with px targets, use values at the target's canvas size (the "1080 wide" column for vertical short-form; otherwise the half-canvas values doubled) | `kit bbox v1/qa/preview_plain.mp4 --ink-min 180` |
| Contrast | The profile's `contrast_min` or more, over the brightest or busiest backgrounds: at least the number of places given in `rules-vertical-short.md` §14 `[default]` (other profiles: none (measure references); measure the brightest and busiest scenes and say how many places were checked) | `kit contrast v1/qa/preview.mp4 --at … --crop …` |
| Entry motion | Comes out with the length and overshoot written in the style file | `kit track v1/qa/preview_plain.mp4 --at <word appearance time> --crop <that word only> --ink-min 180`, at least the number of places given in `rules-vertical-short.md` §14 `[default]` (other profiles: none (measure references); say how many places were checked) |
| Screen (person) | Line spacing, emphasis and line breaks are not awkward in sentences of the caption language | `kit sheet v1/qa/preview.mp4 --every 1.5 -o v1/qa/sheet.png` |
| Length and sound | The burned video has the same length and sound as the source | `kit probe` on both files |

- At a table fps other than 30, give `sync` the table's fps (`--fps`).
- Measure the sync twice. First, "was it burned as planned" (against the word times); second, "does it match the sound" (against the sound). If the word times are wrong, the first passes and the second catches it. The second is the real verdict.
- When `sync --speech` is given an `audio --speech-only` result, it pairs the sound's "starts after a pause" with caption appearances, nearest to nearest (within ±0.25 s). The output is three numbers: of the paired places, those within tolerance; "starts after a pause" without a partner (for captions that appear by group this is normal, a pause in the middle of a group; for captions that appear word by word that place is off); caption appearances not after a pause, outside this check. If all captions are shifted as a whole, it says that first.
- **How to get `--crop <caption region>`**: first run `kit bbox v1/qa/preview_plain.mp4 --ink-min 180`, read "range occupied throughout the video x a-b · y c-d", widen it by about 20 px on every side and write it as `x:y:w:h` (it then holds the height with both lines on screen). The coordinates are in the size of the burned video (if burned at half the canvas, that size: 540x960 for 1080x1920).
- The "places where speech starts again" from `audio --speech-only` are measured the same way as `onsets` (a threshold fitted to the speech level, pauses of 0.1 s or longer), so both tools find the same number of anchor points. The "N pauses" printed with it is a statistic at a fixed threshold (−35 dB) and can come out lower (sample: 28 pauses, 38 start points `[measured]`). `sync` uses the start points.
- "N caption appearances not after a pause" cannot be measured from the sound alone and are outside this check (for captions that appear word by word, about 2/3 of all fall here). Those words are covered by the "Sync (plan)" row and the list to check by ear.
- The line of a place that is off also shows "the nearest caption on the other side". The values are paired nearest to nearest, so the caption of that word after the pause may really be the one on the other side (then the sign and the word change). See which with `strip`.
- The events of `roi --list` carry a kind (`appear`, `change`, `vanish`; decided by the ratio of the amount of text before and after). `sync` does not count the moment of vanishing (`vanish`) as an appearance, and the hold time leaves out the empty time after vanishing. An entry motion that pops and settles is merged into one event (only when the changed pixels are at most half of the first appearance and the amount of text stays almost the same; a change to other text of the same length, or a one-letter word added to a long line, is counted separately). A one-syllable caption appearing in the very frame a long caption vanishes is counted as an appearance too.
- On text with a thick outline, `contrast` sometimes measures the contrast between the text and its outline. That value comes out high, so a judgement that has to compare with the background outside the outline (is the outline colour close to the background?) is made by eye with `still --crop`.
- Set the region of `track` so that only the one word being measured is in it. The caption time file has no positions, so read that word's place with `kit still v1/qa/preview_plain.mp4 --at <a moment after the entry has settled; 0.3 s after appearing for the vertical-short default entry> --grid`, leave about 30 px of room above and below so the moving range fits, and keep the neighbouring words out. First check with `still --crop <region> --scale 3` that only that word is in the region. Avoid words that overlap the frame where the previous caption vanishes (the first word right after the screen changes).
- Pick the `--ink-min` of `track` so that only the text remains: 180-200 for white text, about 20 below the brightness of the colour for coloured text. **When the entry has a fade**, the edges of the faint first frame do not pass the threshold, so the starting size comes out smaller than it is (sample: style 82%, measured 67% at threshold 180 and 78% at 130 `[measured]`). Then lower the threshold to about half the text brightness (120-130), and judge pass or fail not by the single "starting size" number but by the length (frames), the end size and the overshoot. The starting size is confirmed only as far as "comes out smaller than or equal to the style value".
- If something is flagged, fix it and measure again. What remains after two fixes is reported as it is.

## 6. What to hand over

`captions.ass`, `captions.json` (the caption table), `captions.times.json`, `style.json`, the corrected word times (`words.fixed.json`), the screen file, the QA document. In the QA document write the canvas and fps, the measured values and commands, what could not be measured, the `[default]` values used (or, for a profile without style defaults, which style values the person chose), and what you decided on the person's behalf (number notation, punctuation, how the emphasised words were picked). Say that the sound was "measured", not "heard". Give the one-line command that burns it onto the real video. In a Korean report use the Korean terms listed in `SKILL.md`.
