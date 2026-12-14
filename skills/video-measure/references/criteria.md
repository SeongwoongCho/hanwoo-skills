# The 15 criteria and the measuring rules

One reference video is taken apart along 15 criteria and written up on one sheet. The sheet templates are `assets/reference_sheet.template.md` (English) and `assets/reference_sheet.template.ko.md` (Korean). This document says what each criterion is, which part a tool measures, which part a person writes down by eye, and the rules that keep the numbers honest.

Nothing is edited or generated while doing this. It is measuring only.

## How to fill a sheet

Measure the whole video first.

```bash
S=<skill dir>/scripts; kit() { timeout 300 python3 -I $S/shorts_kit.py "$@"; }
kit still refs/R1/source.mp4 --at 5 --grid -o evidence/R1_grid.png      # read the coordinates of the caption row
# --words: word timings of the narration (references/commands.md, "Getting word timings", or script_kit.py transcribe)
kit measure refs/R1/source.mp4 --out refs/R1/measure --label R1 --caption-roi X:Y:W:H --ink-min 200 --words refs/R1/words.json
```

Then fill the criteria one by one.

- When the video has no such element, do not leave the cell blank. Write "none".
- Attach 2 to 5 evidence frames to each criterion.
- Write the resolution, fps, length and the share of the video you measured (the aim is 100%) at the top of each sheet. Coordinates are in the canvas px of that video and frame counts are at its fps (or at the `--fps` grid you measured on; say which).
- For each scene, write one line from the editor's point of view: why this picture, design, colour, effect or motion. At the end of the sheet write three lines on why this video works. Without the reasons nobody can later say why a part is good or when to use it.
- The analysis gets long. Save the sheet to a file each time one video is finished.

## The criteria at a glance

| # | Criterion | Measured with a tool | Written down by eye |
| --- | --- | --- | --- |
| 1 | Editing form | `sheet.png` | The kind of editing form. By segment when forms are mixed |
| 2 | Composition | The cut list in `measure.json`, one frame per shot from `sheet --times` | A screen kind for every shot, then time share, count, mean length and the order they alternate in. Framing of people (face height, centre y, from `still --grid`), magnification and count of punch-in cuts |
| 3 | Rhythm and density | Shot length distribution, change events, caption changes and hold times (`measure`); speaking rate and changes per word only with `measure --words` | How many elements move at the same time |
| 4 | Design | Colours and area share (`colors`), contrast ratio (`contrast`), glyph height, baseline and margins (`still --grid --crop`) | Typeface, weight, tracking, size steps, legibility treatment (shadow, box, band) |
| 5 | Text | Change times (`roi --list`), offset from speech (`sync`), word entry (`track`) | How much of the speech is put on screen, how emphasis is done, how lines are replaced |
| 6 | Motion | `track` (for each target), `strip` | Every target and every phase, without gaps. Bounce and squash |
| 7 | Transitions and camera | `strip --before 4 --after 6` at each cut time | Kind, values per layer (blur, overlapping matte, direction, brightness), count and length, the moment they come in, the transitions of the first 5 s |
| 8 | Footage and assets | `sheet.png` | Kind, relation to the speech, position and size, effects, entry motion, length |
| 9 | Recurring elements | `sheet.png` | Motifs, colours and positions repeated across scenes |
| 10 | Sound | Loudness and peak, pauses (`audio`) | Music (level, instruments, genre, tempo, key), kinds and positions of sound effects. What could not be measured for lack of a source-separation tool is written as "not measured" |
| 11 | Opening and ending | `first3s.png`, `last2s.png`, `frames.csv` | The first 3 s and the last 2 s as a table of only the frames where the picture changes |
| 12 | Scenes to study | `strip` at 6 or more places | Opening 1, transitions 2 or more, a typeface combination 1 or more, a scene where text piles up 1 or more, an asset scene 1 or more |
| 13 | Voice | Pitch, intonation range, speaking rate, pauses, brightness (`sound_kit.py voice`) | Whether it sounds read or spoken, the manner of delivery. Human or synthetic cannot be told by the tool |
| 14 | Script structure | Sentence count, sentence length, tone, where numbers and questions sit, the order of slots; for long formats the segments (`script_kit.py structure`, `slots`, `segments`) | What job each slot does (hook, question, turn, answer, closing). Segment boundaries, confirmed |
| 15 | Character and drawing grammar | Fixed zones, art box range, stroke width and colour structure (`art_kit.py zones`, `textrows`, `artbox`, `stroke`); for moving-camera footage the camera move per shot (`art_kit.py camera`) and per-second change energy (`shorts_kit.py ambient`) | The character's build and proportions, expressions and poses, drawing style; for 3D the field of view, lighting and materials. What the tools cannot measure stays a table written by eye |

## 1. Editing form

The kind of editing form: live action of a person cut and dressed up, narration with graphics or illustration laid over it, a montage of pictures, and so on. Read it from `sheet.png`. When forms are mixed, write it by segment. Rhythm numbers of different forms cannot be compared with each other.

## 2. Composition

Take the cut list from `measure.json` and one frame per shot with `sheet --times` (or `shots --sheet`). Give every shot a screen kind, then work out the time share, the count, the mean length and the order in which the kinds alternate (`shots --kinds`). For people, write the framing (face height and centre y, read from `still --grid`). For punch-in cuts, write the magnification and how many there are.

## 3. Rhythm and density

From `measure`: shot length distribution, change events, caption changes and hold times. Speaking rate (`speech.words_per_sec`, `speech.chars_per_sec`) and changes per spoken word (`scan.events_per_word`, `caption.changes_per_word`) are there only when `measure` got word timings (`--words`); without them write "not measured". By eye: the number of elements moving at the same time. When the video is compared with another one, both must be measured on the same frame grid (`--fps`, the lowest frame rate of the set). For footage whose camera never rests, use the per-second change energy of criterion 15 instead of frozen stretches and change events.

## 4. Design

Colours and their area share with `colors`, contrast ratio with `contrast`, glyph height, baseline and margins with `still --grid --crop`. By eye: typeface, weight and tracking, the steps of size, and the legibility treatment (shadow, box, band).

## 5. Text

Change times with `roi --list`, the offset from speech with `sync`, word entry with `track`. By eye: how much of the speech is put on screen, how emphasis is done, how one line gives way to the next.

## 6. Motion

`track` for each target, and `strip`. Write every target and every phase without gaps, including bounce and squash. An entry with no motion at all (replaced in 0 frames) is a value too: write "no motion".

## 7. Transitions and camera

Run `strip --before 4 --after 6` at each cut time. Write the kind of transition, the values per layer (blur, overlapping matte, direction, brightness), the count and length, the moment they come in, and the transitions of the first 5 s. This tool does not use optical flow, so a slow camera move whose frame difference is small (a slow push or drift) is measured directly from coordinates in `strip`.

## 8. Footage and assets

From `sheet.png`: the kind of asset, how it relates to the speech, position and size, effects, entry motion, length.

## 9. Recurring elements

From `sheet.png`: motifs, colours and positions that repeat across scenes.

## 10. Sound

Loudness, peak and pauses with `audio`. `audio` counts a silence of 0.25 s or more as a pause (`--min-gap`), and `sound_kit.py voice` counts gaps of 0.18 s or more between words (`--min-pause`): the two pause values are not comparable. Write the `audio` value here and the `voice` value under criterion 13, each with its threshold. By ear, or with a separate tool: the music (level against the speech, instruments, genre, tempo, key) and the kinds and positions of sound effects. `sound_kit.py music` adds the band distribution of the music in the gaps between words and a tempo estimate. With `--words` the tempo is taken only inside gaps that are still at least 4 s long after `--pad` is trimmed from both ends, so for a short it is usually `null` (`bpm_scope` is `none`); without `--words` it is taken over the whole file and may count the rhythm of the speech (a warning says so). `bpm` is also `null` when no clear beat is found. What could not be measured is written as "not measured", not guessed. The keys: `references/commands.md`, section "`music` result".

## 11. Opening and ending

From `first3s.png`, `last2s.png` and `frames.csv`: the first 3 s and the last 2 s, as a table that lists only the frames in which the picture changes. Add the kind of the first words, the first picture, when a face first appears, and how the video ends.

## 12. Scenes to study

Six or more places, each with a `strip`: the opening (1), transitions (2 or more), a typeface combination (1 or more), a scene where text piles up (1 or more), an asset scene (1 or more). For a kind the video does not have, write "none (whole video checked)". Do not pad the count with other scenes.

## 13. Voice

Measured with `sound_kit.py voice`: pitch (median f0 and percentiles), intonation range (`f0.iqr_semitones`), speaking rate (characters per second over the whole clip and while speaking), pauses (count, per minute, median, share) and brightness (spectral centroid). Its pauses are gaps of at least 0.18 s between words (`--min-pause`), not the 0.25 s silences of `audio` under criterion 10: do not compare the two, and write this one here with its threshold. Give it word timings (`--words`) whenever the audio has music under the voice: pitch is then taken only inside word spans, and rate and pauses come from the word times. Write on the sheet which engine measured the pitch (`pitch_engine`) and whether word timings were used (`with_words`, `f0.scope`).

When fewer than 20 voiced 10 ms frames are found, no pitch is reported (the `f0` values are `null` and `unmeasured` says why); voiced stretches shorter than 50 ms are not used. Under loud music a period common to the music can come out as the pitch, even inside word spans; the warning about pitched sound between the words says so. Read `warnings` before copying a number. The keys: `references/commands.md`, section "`voice` result".

The tool cannot tell whether a voice is human or synthetic, and brightness, formants, jitter and shimmer are values of the mixed sound, so music inflates them. Write those as "not measured" or as reference values. The numbers describe a voice. They are not material for cloning one. How to measure and where it breaks: `references/voice-and-script.md`.

## 14. Script structure

Measured with `script_kit.py structure` (sentence count, sentence length, tone shares, sentences that carry a number and where they sit, where questions sit, length and characters per second) and `script_kit.py slots` (a table with one row per sentence). A person then writes what job each slot does (hook, question, turn, answer, closing and so on) and in what order the slots come. For long formats, `script_kit.py segments` proposes the boundaries between segments (intro, chapters, closing); they are candidates, and a person confirms, moves or removes each one before it goes into a table, going through `candidates` and their signals one by one (the result always carries `needs_human_confirmation: true`), and the rhythm values are then read per kind of segment. When the pauses between sentences hardly vary (standard deviation under 0.05 s), `segments` does not use the pause signal and says so in `warnings`.

A transcript can be wrong, so check a sample against the audio before trusting the counts, and read the `warnings` of `transcribe` (uncertain language, segments that look like non-speech, a recogniser loop). Silence is not transcribed: the result then has no segments and `unmeasured` says why, and `structure` and `segments` stop on such a transcript with exit code 2 ("has no word with a start time"), and so does `slots`, which takes only a structure file. For Korean a "character" is a Hangul syllable (spaces, punctuation, digits and Latin letters are not counted), and sentences with numbers are found by digits only, so a script that spells its numbers out reports `number_sentences` 0. When the count is 0, look at the text: if it writes its numbers as words, say that this script spells its numbers out and that this is why the count is 0, and mark those sentences by hand. Do not copy the sentences of a reference into the sheet: write counts, lengths, positions and the jobs of the slots (`slots --no-text`).

## 15. Character and drawing grammar

Measured with `art_kit.py`: zones that stay fixed for the whole video and rows never used (`zones`), text row bands (`textrows`), the range of the art box (`artbox`), stroke width and the colour structure of the art (`stroke`). For 3D or any footage whose camera moves, add the camera move per shot (`art_kit.py camera`) and the per-second change energy (`shorts_kit.py ambient`: the shares of quiet, normal and busy seconds, slow zooms).

What the tools cannot measure stays a table written by eye: the character's build and proportions, the set of expressions and poses, the drawing style (flat or shaded, outlined or not), and for 3D the field of view, lighting and materials. Shots that `camera` returns as `unknown` are filled in by a person from the shot sheet.

Read the flags before the sizes. `zones` sets `suspect` when the fixed zones add up to more than half of the frame (a patterned background may have been read as fixed, and then `never_used_rows` is just as doubtful), lists thick full-width bands read as background in `band_as_background` (their rows also stay in `never_used_rows`), and gives `unmeasured` with `null` values when half of the frames or more fall back to a plain background estimate. A `textrows` band marked `clipped` or an `artbox` box with `clipped_sides` touches the edge of `--roi`: widen the region and measure again. `camera` leaves jumps (a flash, a cut that was not given) out of a shot, counts them in `jumps` and marks the shot `suspect`; a real camera move shorter than about 0.4 s can be dropped the same way. A slow shot is measured again over frame pairs further apart so that still overlays (title band, panel, caption box) do not pull its size toward 0 (`pair_gap_s`, `still_share`); a slow shot too short for that, or one whose longer pairs cannot be trusted, is marked `slow_unchecked`: its size may be pulled toward 0 and its kind may be wrong too (`static` or `pan`). It is marked as well when the short pairs moved but over the longer pairs the still blocks win (still overlays over a moving part, or a 3D picture that does not move as one), and then the short values are kept. Every still shot shorter than 1.4 s on a vertical frame (0.8 s landscape or square) is marked, so the mark is common on short shots: a `static` with `slow_unchecked` means "not checked", not "no slow motion" (`summary.slow_unchecked_shots` counts them). Write such shots from the shot sheet when their camera move matters. From a reference only the grammar is taken (sizes, positions, widths, structure), never the character or the art itself.

## Where measuring usually gets stuck

- When `measure` warns that M of N caption changes fall on the same frame as a cut, do not use the caption values (change count, hold time) as they are. With white captions over bright live action, the background is counted as a caption change at every cut. Count the real captions with `roi --list` and `strip`, and write the corrected values into `corrections.json`.
- `track`, used for criteria 5 and 6, isolates an element by brightness only. Art told apart only by colour (a red arrow) and captions replaced in place cannot be followed. Count frames in `strip` and write the value as `[estimated]`. An entry with no motion (a 0-frame swap) is a value too: write "no motion".
- `strip --before 4 --after 6`, used for criterion 7, shows 4 cells before the cut and 6 after (with `--step 1` a cell is a frame). A wide `--crop` stacks the cells vertically and is hard to read. Give transitions the whole frame, and caption motion only the narrow caption band.
- `contrast`, used for criterion 4, is not measured with one region when caption lengths vary a lot. Measure each caption with its own extent.
- For criterion 12, a kind the video does not have (a typeface combination, text piling up) is written as "none (whole video checked)". Do not slip in other scenes to fill the count.
- For criterion 13, a voice over music measured without word timings gives the pitch of the music as well. Measure it again with `--words`.
- For criterion 14, `segments` on a narration with even pauses and no cuts leans on transition words and word overlap alone: go through its candidates one by one instead of taking the picked boundaries.
- For criterion 15, `zones`, `textrows`, `artbox` and `stroke` separate ink from background by brightness. They work on flat graphics with a plain background and not on photographs. `camera` is the other way round: flat 2D art comes back as `unknown`, so measure its slow zooms with `ambient`. A size next to `suspect`, `clipped` or `clipped_sides` is not used as it is.

## Measuring rules

- **Measure every frame.** Do not skip frames. `measure` takes the change of every frame and uses two signals together to call a cut (the scene score and the frame difference). Do not trust a single signal. These measures do not use optical flow, so a slow camera move whose frame difference is small (a slow push or drift) is measured directly from coordinates in `strip`, or with `ambient` (slow zooms) and `art_kit.py camera` (motion per shot).
- **Fit the automatic thresholds by eye before using them.** In 10 or more strips of consecutive frames, check "is what the tool called a cut really a cut, and did it miss any". When it is wrong, change the thresholds (`--cut-score`, `--cut-ydif`, `--event-delta`) and measure again. Look first at `borderline` in `measure.json` (the doubtful candidates).
- **Pull evidence frames out as images and open them yourself.** A wrong value is not erased: it stays in a "corrected values" table (first value, corrected value, reason) in the README of the reference set. Write the corrected value into `corrections.json` in the measure folder as well (`references/commands.md`, "Corrections"), so that `score` and `shots` compare with the corrected value. If you do not, the wrong first value becomes the target.
- **Some false cuts cannot be separated by any threshold.** A fast motion across the frame (an axe swing, a flash) scores like a real cut. Raising the threshold loses real cuts. Leave the threshold alone and write the times of the false cuts into `"_drop_cuts": [12.37, 15.63]` in `corrections.json`. Cut count, cuts per minute, shot lengths and the shot table of `shots` are then worked out without them.
- **Judge small things by pixels.** One-frame states (a blink, a dropped frame, characters appearing one at a time) and small text are judged by the amount of ink and by contrast (`roi --ink-min`, `track`), not left to character recognition.
- **It is a "rule" only when it repeats in 2 or more videos.** What appears in one video stays as an "exception" and is not thrown away. An element that videos do in opposite ways is a "choice", with the criterion for choosing written down. "Seen in how many videos" is always written as N out of the total.
- **Write each value in one place only.** Other documents point to it by its id.
- **Keep `[measured]` and `[estimated]` apart.** Core values must be `[measured]`.
- **Compare on one frame grid.** When videos have different frame rates, measure all of them with the same `--fps` before putting rhythm values side by side, and write the grid on the sheet. Use the lowest frame rate of the set: `--fps` picks frames and cannot make new ones, so a value above a video's own frame rate stops with exit code 2. The profile's targets are set on a 30 fps grid, so the result given to `score` is the one measured with `--fps 30`; `score` does not check the grid.
- A reference that shows before and after side by side is measured on the finished side only, converted to the full frame.
- If character recognition is used, filter out false changes that differ only in spacing by comparing the strings before and after.
- When a codec makes a frame look shifted by one, look half a frame earlier (these tools already do).
- On live action or grainy footage the "calm stretch" verdict does not register (`measure` warns). Do not use that value for comparison.
- **Read the signals before the number.** Check the exit code, then `unmeasured` and the flag keys of that command, then `warnings` (`references/commands.md`, "When a tool cannot measure"). A `null` value is written as "not measured", with the reason.
- The limits of the tools are listed in `references/commands.md` ("Limits of the tools"). Write what could not be measured into the README of the reference set.
