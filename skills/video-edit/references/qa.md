# QA and report

The checks to run before sending. Do not lower the standards. If something fails, fix it but only twice; report the failures still left as they are.

Standards come from the video's profile: "the profile's `<key>`" is the standard of that key in `video-measure/profiles/<profile>.json` (the scorecard decides whether a breach is `미달` or `주의`), and `rules-vertical-short.md` §N is a style default of the vertical-short profile only. An item the profile (or a long video) has no standard for is reported as `no standard` and not judged. In a Korean report use the Korean terms listed in `SKILL.md`.

## Contents

1. QA items
2. Side by side with references
3. List of times to check by ear
4. Edit notes
5. Final report

## 1. QA items

| Group | Pass standard | How to check |
| --- | --- | --- |
| Spec | The profile's `spec` (`no standard` when the profile sets no delivery size; the size is then read from the video), constant frame rate, even width and height | The spec rows of `score` |
| Defects | 0 black first frames (the profile's `first_frame`), 0 black frames inserted between cuts, [live] 0 places with two cuts over a face within the profile's `cut_pair_min_gap` | `score`; open the flagged times with `strip` and see whether it is over a face (in graphic videos it is information only) |
| Reading | 0 screens with only a particle or ending, 0 screens with too short a hold time, 0 half lines, 0 sentence endings in a different speech style (if the channel mixes them on purpose, note that. `check` reports mixed speech styles separately from "flagged". If the job cannot change the script, report "mixed in the script: N formal, M polite sentences" and move on) | `captions.py check` |
| Reading (human) | 0 screens whose meaning does not come across from that screen alone, emphasis words correct | Read the caption table (`check --md`) from start to end |
| Sync | Caption group starts within the profile's `sync_tolerance_frames` of the speech onset (if a lead was measured on references, judge against that value) | Judge the word timings with `onsets` (whole shift and words after pauses with `--fix`. Measuring the fixed file again and seeing it match is not verification) → `sync` (if you made the captions with `captions.py ass`, pass `*.times.json`; otherwise the times extracted from the rendered video with `roi --list -o`) → compare directly with the sound: give `--speech` the result of `audio --speech-only --min-gap 0.1 -o`. `onsets` and `sync` count frames at the vertical-short 30 fps unless given `--fps`; pass the video's fps. Every paired place must be within tolerance, and for captions that appear word by word the unpaired "starts after a pause" must be 0 (`references/captions.md` §5). If `onsets` says "cannot tell", "drifting" or "track with music", `--fix` is refused, and a person decides on the spectrogram or the word timings are extracted again. Words that run on without pauses cannot be measured, so put 2-3 fast phrases on the list a person checks by ear |
| Contrast | 0 places below the profile's `contrast_min`, measured on rendered frames | `contrast` on at least the number of scenes with the brightest or busiest background given in `rules-vertical-short.md` §14 `[default]` (other profiles: none (measure references); measure the brightest and busiest scenes and say how many) |
| Placement | Captions and key pictures outside the bands the platform covers (the profile's `safe_zone`; `no standard` when the profile has none), pictures not covering the caption line (within the tolerance of `rules-vertical-short.md` §14 for vertical-short) | `still --safe`, `still --grid`. Measure captions over the whole video with `bbox` (on a test burn with only the captions, if there is one. If you measured at preview size, compare the "1080 wide" values (`at_1080_wide`, given for vertical-short only; for other profiles scale by canvas width ÷ measured width)) |
| Pictures | 0 pictures that do not fit their sentence, unified drawing style, 0 placeholders | Compare "what the picture shows" in the scene table with `sheet.png` |
| Motion | Every word moves in, special effects are not lost in the background, flashes within the number counted on references | `track` on at least the number of samples given in `rules-vertical-short.md` §14 `[default]` (other profiles: none (measure references); say how many you measured) (an entry with a fade measures a small starting scale; `references/captions.md` §5), `strip` of word entries and effect sections |
| Transitions | Number of kinds as in the requirements (without references: `rules-vertical-short.md` §9 for vertical-short; other profiles: none (measure references)) | Count with `strip` at every cut and transition time |
| Rhythm | The values you meant to fix moved into the target range, 0 stretches frozen longer than the profile's `frozen_max` | `score --prev --refs` |
| Sound | Loudness within the profile's `loudness` (tolerance `[default]` in `rules-vertical-short.md` §14), peak at or below the profile's `true_peak_max`, 0 joins cut over speech | The sound rows of `score`; compare the join list with the pause list (`audio --speech-only`) |
| Sound (human) | 0 pitched sound effects, 0 identical sound effects in a row, speech not buried by music | Tools cannot tell. Write the sound effect list (file name, kind) in the edit notes and put it on the list of times to check by ear |
| Start and end | Picture from the first frame, last word not cut off, end screen as the rules say | `first3s.png`, `last2s.png` |
| Part implementation table | For each chosen part: implemented or not, in which scene, why if left out | Compare the scene table with the requirements |
| Tools | 0 check errors from the render tool. Write the reason for every warning ignored | Render log |
| Cleanup | No processes left, temporary files cleaned up | Process list |

Even when `score` says `통과` (pass), that holds only for the items it measured. Fill "what this table does not tell you" (`이 표가 말해 주지 않는 것`) at the end of the scorecard with the other rows of the table above.

## 2. Side by side with references

Always do this when there is a library. If the numbers match but the look differs, fix it.

```bash
kit() { timeout 300 python3 -I <video-measure folder>/scripts/shorts_kit.py "$@"; }
kit compare ours.mp4 reference.mp4 --ours-at 3.40 --ref-at 2.47 --before 2 --after 8 \
     --ours-crop 0:1100:1080:300 --ref-crop 0:1150:1080:250 -o cmp_TM-01.png
```

The crops are an example for 1080x1920 canvases; read the real coordinates from `kit still --grid`.

- Places to compare: the 3 s intro, each transition kind, each text-entry kind, font pairing and line gaps, picture entries.
- Align on the same relative frame (entry start frame as 0).
- Tolerance: the matching tolerances of `rules-vertical-short.md` §14 for vertical-short (position, timing, colour ΔE with `colors --delta`); other profiles have none set: report the differences as measured.
- Measure the edit with the same measurer as the references and put it next to the target values: text changes and hold time, shot length and screen-kind shares, number of transition kinds, music level. Mark values that deviate for readability as "deviates for readability".

## 3. List of times to check by ear

Sound QA results are measured, not heard. Write this in the report and give the times where a person should listen.

```
Places to check by ear
- 0:00.0 does the first sound come right away
- 0:07.3 join (0.42 s pause shortened to 0.12 s) does it jump
- 0:11.5 does the sound effect (air sound) match the transition
- 0:03.0~ does the music cover the speech while talking
- 0:41.2 does the music end naturally
- (if there are translated subtitles) 0:15.0 is the meaning right
```

## 4. Edit notes

Fill `assets/edit_notes.template.md` (`assets/edit_notes.template.ko.md` for a Korean report). It holds: missing inputs and the defaults used, decision notes (what was decided outside ★ and why, what won in rule clashes), scene table (part id, what the picture shows), join list, caption table, generated material table (model, prompt, chosen candidate, usage), music and sound effect list, QA results, differences from the references, version log (feedback → what changed).

## 5. Final report

Write it short in plain words.

- 5-10 key points: what was done and what changed. Attach before/after numbers ("caption hold time 1.7 s → 0.8 s").
- File locations: final, phone check copy, scorecard, edit notes.
- Failures and limits left: what fell short of the standard, what could not be measured, what was set by default.
- Times that need checking: by ear, by eye.
- Decisions for the person (★) and the recommendation.
- Generation usage.

Use the word "done" only after measuring the result file again and opening the screens yourself.
