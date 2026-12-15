# Flow A: improve an existing video

Measure a video that is already made, find what is wrong, write a prescription in numbers, fix it, then measure again with the same measurer to show it got better. If the request is "diagnosis only", stop at step 5. If it is "diagnosis and a fix plan, no render or edit yet", decide the scope in step 6 as a recommendation, write the step 7 prescription as a plan document (`assets/fix_plan.template.md`), and stop.

The profile (`vertical-short`, `landscape` or `square`) and the length class (short, or long over 180 s) are decided in the situation check of `SKILL.md`. Every threshold below is read from that profile; rules are the common `references/rules.md` plus the profile's rules file when it has one (`references/rules-vertical-short.md` for `vertical-short`). In a Korean report use the Korean terms listed in `SKILL.md`.

## Contents

1. Check what can be fixed
2. Measure
3. Look with your own eyes
4. Turn symptoms into measured values
5. Diagnosis report
6. ★ Decide the scope of the fix
7. Write the prescription in numbers
8. Implement
9. Preview and feedback
10. QA: before and after
11. Fixing many videos at once
12. Common mistakes

## 1. Check what can be fixed

What you received decides what you can do. Say this first.

| Received | Can fix | Cannot fix |
| --- | --- | --- |
| Source that can be re-rendered (timeline, scene code, project file) | Everything | Nothing |
| Raw clips before editing + the finished video | Everything (edit again) | Nothing. Use the finished video for reference only |
| Finished file only | Final loudness and peak, trimming head and tail, holding the end screen, elements laid on top | Text, sync and motion of burned-in captions, cuts, transitions, the balance of music and speech |

With a finished file only, first look for the source (timeline, script, scene files in the same folder; the production path written in the project documents). If there really is none, state the limits, write the diagnosis and "the prescription possible if the source exists" separately, stop at the diagnosis report (step 5), and ask the person where the source is. Do not patch by laying new captions over burned-in ones.

If the source exists, read the project's render method in its documents and check how long one re-render takes and whether it can output low quality. If it cannot, make one with "Low-quality preview" in `references/tools.md`.

## 2. Measure

Before measuring, write the profile, the canvas (W×H), the fps and the length class (short/long) at the head of the diagnosis (`kit probe` reads them). The scorecard prints the profile it used on its `- 프로필: … · 길이: …` line ("profile: … · length: …"); it must agree with what you wrote. If `score --profile auto` (the default) picked another profile than you expected, say why in the diagnosis and pass `--profile <name>` (and `--length` if the length class is wrong, e.g. an excerpt of a long video).

```bash
kit() { timeout 300 python3 -I <video-measure folder>/scripts/shorts_kit.py "$@"; }      # a function, not a variable (`$KIT`)
kit still video.mp4 --at 5 --grid -o grid.png        # read the coordinates of the caption line
kit measure video.mp4 --out m/v1 --label v1 --caption-roi 0:1100:1080:300 [--ink-min 200] [--words words.json]
```

The `--caption-roi` value is an example for a 1080x1920 canvas; read the real coordinates from `kit still --grid`.

- `--caption-roi` is the band where captions appear. If the picture moves behind the captions, make it look at the letters only with `--ink-min` (light letters) or `--ink-max` (dark letters). Read the coordinates off the still with measuring lines. If the caption box is semi-transparent, a bright picture passing behind it can be caught as a "caption change". Where the change interval is shorter than 0.3 s, open it with `strip` and check whether it is a real change.
- If the project source has a timeline or word timings, give them with `--words`. "Length after the last word" (end screen) comes out right only with this. Without it, it is measured only as the length the screen is still, so if the camera moves on the end screen it comes out as 0 s.
- Word timings (`--words`) are optional. With them, "per spoken word" values come out too; use these to compare the rhythm of videos with different speech speeds. If the project already has an alignment, use it; if not, you may skip it at the diagnosis stage (speech recognition is heavy). It is required when you measure caption sync or make new captions. How to get them: "Getting word timings" in `video-measure/references/commands.md`.
- Prepare the target values. If there is a library, the references' measure folders already exist. If the user gave only reference videos, measure them with the same command. If there is nothing, proceed with the defect standards only.
- **When ours and the references differ in fps** (e.g. 30 and 59.94), measure all of them at one common fps with `measure --fps N` (the lower of the two), because rhythm values move with the frame rate. See "Measuring on a common frame rate (`--fps`)" in `video-measure/references/commands.md`. Say in the diagnosis that the values were measured on that grid.
- **Compare only videos of the same editing frame.** A fast-cut live-action video and a graphic explainer differ in cut count and amount of screen change by orders of magnitude (an example measured with this tool on trial: mean change 7.4 for one live-action video, 0.7 for one graphic video — not a value from the original source, an example to get a feel). `score` warns at the head of the scorecard when the frames look different. Taking the rhythm values of a reference with another frame straight as targets ruins the video. From a reference with another frame take only the caption, text-motion and sound values.

```bash
kit score m/v1 --refs m/R1 m/R2 -o m/v1/scorecard.md
```

The scorecard has these verdicts. `미달` (fail) breaks a defect standard, `주의` (warning) means go and look (including outside the reference range), `참고` (information) is material for judgement, `통과` (pass) is within the standard. `기준 없음` ("no standard") marks an item for which the profile (or a long video) has no standard; it is listed as it is, not judged, and not counted among fails or warnings.

## 3. Look with your own eyes

Do not fix from numbers alone. Actually open the following.

| What to see | How | What to look for |
| --- | --- | --- |
| Whole flow | `m/v1/sheet.png` | How screen kinds mix, whether the same composition repeats in a row, whether the drawing style is unified |
| Repeated screen composition | `shots m/v1 --sheet shots.png` → look at the picture, write a file with the kind of each shot and give it back with `--kinds` | Time share per kind, the longest run of the same kind, mean change and brightness per shot. The most common cause of "looks mass-produced" shows here |
| Repeated layout | `layout video -o layout.png` | Whether every scene has the same skeleton (share of outlines always in the same place), whether a band stays empty all video (the tool reports fifths and thirds of the frame: write the band in px of the canvas), whether it leans to one side |
| Text on one screen | Open a shot's representative frame with `still` and count text blocks and characters (captions separately) | How many texts ask "look at me", whether the top text and the caption say the same thing twice |
| Start | `m/v1/first3s.png` | Whether the strongest picture is in the first frame, how many times the screen changes in the first 3 s, whether the intro is the most striking part of the video |
| End | `m/v1/last2s.png` | Whether the last word is cut off, whether the key screen stays |
| Places the scorecard flags | The `strip` commands under "places to look" (`눈으로 볼 곳`) in the scorecard | Defect or intent |
| Text contrast | `contrast --at 3.2,12,25 --crop <text block>` | Whether the worst spot is above the profile's `contrast_min`. Pick and measure scenes over bright pictures |
| Covered by the platform's interface | `still --safe` | Whether captions and key pictures stay out of the marked bands (the profile's `safe_zone`; if the profile has none, no bands are shown and the item is `no standard` unless the project passes its own with `--safe-zone`) |
| Text entry | `track --at <entry time> --crop <that text block>` at 2-3 places (enough for a diagnosis; QA after the fix follows `qa.md`). For captions where words stack up, take one word as the region; for captions that change as a whole group, take the whole group (including the box) | Whether it moves in, how many frames, whether there is easing and overshoot. "Instant entry" (`즉시 등장`) means there is no entry motion |
| Caption sync | "The way to measure sync" below | Whether caption starts are within the profile's `sync_tolerance_frames` of the speech onsets |
| Reading | If there is a caption table or timeline, `captions.py check` (for a profile other than vertical-short see `references/captions.md`) | Screens left with only a particle, hold time too short, half lines, mixed speech styles |
| Transitions | `strip --before 4 --after 6` at each cut time | Count the kinds (cut, fade, push, zoom, wipe…). Is there only one kind |

**Every row ends in the report.** Each row of this table goes into the "Checks run" table of the diagnosis template, same name and order, with exactly one status: `done`, `not applicable: <why>`, or `no standard` (the profile has no standard for it, e.g. "Covered by the platform's interface" on a profile without `safe_zone`: run `still --safe` anyway and list the item under "no standard in this profile"). For a row with several places (each cut, each kind of text) write how many places were looked at out of how many. A row that applies and is not done means the diagnosis is not finished: do it before you write the report.

**The way to measure sync.** You need two things: the time a caption appears and the time the speech starts.

- Caption times: if there is a source (caption table, timeline), use it. With a finished file only, extract them with `roi video --crop <caption band> --list -o caps.json` (if you gave `--caption-roi` to `measure`, you can pass `measure.json` as it is).
- Speech times: if there is a speech-only track (narration file), use the word timings from `align_words.py` judged with `onsets` (fix a whole shift and words after pauses with `onsets --fix`). Word timings the project already has are also used only after checking them with `onsets`. If the project's word timings come out shifted as a whole, it means the cuts and sound effects that use those times are shifted too, not just the captions.
- Then `sync --captions caps.json --speech words.json`, and `sync --captions caps.json --speech narr.json`, which compares directly with the sound (`audio speech --speech-only --min-gap 0.1 -o narr.json`). The latter is the verdict. `onsets` and `sync` count frames at the vertical-short 30 fps unless given `--fps`; pass the video's fps. If all captions are shifted as a whole, the first line says by how many frames. In a video where captions deliberately appear a little before the speech, the median comes out negative. If that value is steady (e.g. around −3 frames throughout) it is style, not a defect; if it jumps around, it is a defect.
- If there is no speech-only track and only a finished video with music mixed in: speech recognition mostly works on the mix too, but cannot be verified with `onsets`. Write its result only as `[estimated]`, open 3-5 places that look off with `strip` and check only "the frame where the caption appears" (instead of mouth shapes or waveforms), then write sync as "not measured — needs a speech track". If the music is well below the speech, you can raise the threshold like `audio video --speech-only --silence-db -20 --min-gap 0.08` to catch a few pauses (the music is the floor, so the default −35 dB finds 0). Pauses found that way are `[estimated]`; use them only as "clues for finding places that look off", not as a verdict.

**The way to measure sound.** Loudness, peak and whether the end cuts off abruptly come straight from the finished video through `measure`. "How loud the music is during speech" cannot be measured directly in the finished mix. If the source has separate speech and music tracks, measure each with `audio` and write the difference (LU); if a source-separation tool is available, split with it and measure. But if the mix ducks the music automatically during speech (sidechain), the difference of the separately measured tracks differs from reality. Then read the mix settings, or measure the level of short gaps in the speech in the finished video and write it as `[estimated]`. If there is nothing, leave it as "not measured" and write the times to check by ear. The mood of the music and the kind of sound effects (whether a sound has pitch) are judged by a person listening in every case.

Measure speech pauses with `audio --speech-only` on the speech-only track. A fast-read recording (TTS) has pauses of 0.1-0.2 s, so the default threshold (0.25 s) catches none; then the tool measures again with a 0.1 s threshold (the output says which threshold it used). If all pauses are about the same length, that is the evidence for the impression "reads without room to breathe".

Write down by human eye what the tools cannot measure.

- Are two or more elements on one screen asking "look at me" (are the fixed top text and the bottom caption similar in size and weight)
- Does the picture show the meaning of its sentence (can it be explained in one line)
- Is there camera motion on still pictures
- Is the same treatment (zoom cut etc.) repeated at every emphasis
- Are there music and sound effects, where do they start and end

## 4. Turn symptoms into measured values

What users say is usually an adjective. Turn adjectives into measured values and prescriptions with the table below. When a symptom has several causes, tell which one by measuring.

Thresholds in the table come from the profile: "the profile's `<key>`" is the standard of that key in `video-measure/profiles/<profile>.json` (the scorecard decides whether a breach is `미달` or `주의`), and `rules-vertical-short.md` §N is a style default of the vertical-short profile only. Where the profile (or a long video) has `no standard` for an item, report that row as `no standard` and do not judge it. For the style direction of a row (targets for rhythm, captions, motion, transitions), take the values from the case that applies in step 5 (references or library / vertical-short defaults / none (measure references)).

| What people say | Value to check | Direction of the prescription |
| --- | --- | --- |
| Static, flat, boring | Share of calm frames and the longest calm stretch (the profile's `calm_max`), longest change interval | Camera motion on still pictures, inserted supporting screens, more ways to fill the screen |
| | Text changes per second and median hold time | Captions in short groups by meaning, words stacking up |
| | Does `track` say "instant entry" | Entry motion for each word (length, easing and overshoot from reference values) |
| | Number of transition kinds | Transition kinds other than cuts per `rules-vertical-short.md` §9 `[default]` for vertical-short; other profiles: none (measure references) |
| | Is the easing linear or the overshoot 0 | Easing and bounce at reference values |
| | Is there no music in the sound measurement | Music under the speech, sound effects on picture changes |
| Hectic, scattered | Places with two cuts within the profile's `cut_pair_min_gap`, number of zoom cuts | Remove consecutive cuts over faces, zoom only as many times as counted in the references |
| | Number of text blocks of the same rank, number of elements moving at once, number of flashes | One protagonist per screen, less fixed top text |
| Looks mass-produced, seen before | Are captions only white letters with a black outline, is there only one way of emphasis | Size contrast, a typography set such as emphasis font and box (TY and BD of the library) |
| | Do colour and font differ per video, are drawing styles mixed | Channel identity (flow D), one drawing style per video |
| | Time share per screen kind (`shots --kinds`) and layout overlap (`layout`): is one frame most of it, how long does the same kind run, does every scene have the same skeleton in the same place | Add and mix ways to fill the screen (`rules.md` §3 and §10, and the profile's rules file). Set the share targets by measuring references with the same method |
| | Number of text blocks and characters on one screen, does the top text say the same as the caption | One protagonist per screen. Cut screen text and drop wording that repeats the caption |
| | Are the lengths of transitions, caption entries and pauses one kind from start to end | Vary the rhythm: transition kinds, a pause before emphasised passages, the strength of entry motions |
| Looks amateur | Sync difference, half lines, screens with only a particle, black frames inserted, uneven loudness | Fix all defects first |
| Doesn't grab at the start | Is the first frame black or weak (the profile's `first_frame`), does the first sound take longer than the profile's `first_sound_max`, number of change events in the first 3 s | The most intriguing sentence first, a strong picture from the first frame, the intro the most striking |
| The end feels empty, cuts off abruptly | End screen hold time (the profile's `end_hold`), last word cut off, how the music ends | Hold the key screen for the profile's `end_hold`, end the music at the end (if the channel decided on an immediate cut for looping, follow that rule) |
| Captions can't be read | Contrast below the profile's `contrast_min`, hold time shorter than the profile's `reading_speed_max` allows, safe-zone intrusion (the profile's `safe_zone`) | A box or band holding the white letters, longer hold time, move the position |
| Sound too quiet, too loud, speech buried | Loudness (LUFS, the profile's `loudness`), max peak (the profile's `true_peak_max`), music level during speech | Loudness and peak within the profile's `loudness` and `true_peak_max`, lower the music during speech |

## 5. Diagnosis report

Write with the template `assets/diagnosis.template.md` (`assets/diagnosis.template.ko.md` for a Korean report). Put the profile header and a one-line conclusion first, then the "measured values at a glance" table; if there are things you decided because the user told you not to ask or you could not ask, collect them under "decided on your behalf". Copy the items the scorecard shows as `기준 없음` into the "no standard in this profile" section as they are; do not judge them. Split the body into three groups.

1. **Defects**: fix without asking. Defects are fixed first in every case below. The defect list is the tool's output copied as it is (see "The defect list is the tool's output" below).
2. **Style gap**: state which of three cases applies.
   1. References or a part library exist: the difference between the values measured on the references and ours.
   2. None, and the profile is `vertical-short` (short length): a recommendation marked `[default]` from `rules-vertical-short.md`, with the note "pick 3-5 well-performing videos of the same format and I will replace these with their values".
   3. None, and any other profile or a long video: write `none (measure references)` in every style cell, propose no values, and do not scale vertical-short values. Recommend measuring 3-5 references of the same format; choosing them is the person's job ★.
3. **For the person to decide (★)**: references, scope of the fix, rules that clash (e.g. whether to keep an end screen), generation budget.

Order items by effect, largest first. Usually: defects → first 3 s → captions (reading, sync, entry motion) → static stretches → transitions → material → sound → end.

For each item write "what the fix needs" (source edits only, new material, generation cost). That lets the person choose the scope.

**The defect list is the tool's output.** The defect list (section 1 of the template) is copied from the `score` scorecard of `video-measure`: every row of its `## 보편 기준` table (`universal` in the scorecard's `.json`) whose verdict is `미달` (fail) or `주의` (warn), one row each, in the scorecard's order, with the group, item name, value or count, standard, verdict and `어디` cell unchanged. Do not rename, merge, split, reorder, add or drop rows, and do not drop a row because you judge it intended. Diagnosing the same video twice with the same measurer and profile must give the same defect list. You write only "how to fix" and "needs" for each row. Everything the tool did not print — what you saw in the frames (step 3), a defect the tools cannot measure, your judgement that a row is an intention — goes into the **Observations** section (section 3 of the template), with its time and evidence, never into the defect list (gaps against references stay in the style-gap section). Order "by effect" above applies to the fix order (section 6), not to the defect list.

Write positions and sizes in px on the video's canvas (W×H); a share (%) may be added but never replaces px. Hand the diagnosis over only when its "Checks run" table is complete: every step-3 row has one of the three statuses.

## 6. ★ Decide the scope of the fix

Propose the scope in three bundles and recommend one.

- (a) Defects only
- (b) Defects + captions, text motion, transitions, sound — everything done in code without new material
- (c) (b) + replacing material (including generation)

If the user said to go ahead without asking, go with (b), and for (c) write only the list of needed material and the expected cost.

## 7. Write the prescription in numbers

One prescription line holds five things: what, where (time or scene), how (start value → end value, frames, easing), basis (part id or measured value), how to check.

The numbers below are examples showing the form (from a vertical 1080x1920 short). Write the real values as measured on that video and the references.

```
[captions] scenes 3-7: one block per scene → groups by meaning (11 characters per line, max 2 lines), words stack at the speech-onset frame.
        basis: median hold time ours 1.68 s / references 0.6-0.8 s [measured]. check: measure again → 0.6-0.9 s.
[text motion] every word: 5 frames, scale 80%→100%, back.out(1.7), opacity 2 frames. basis: TM-01 [measured].
        check: measure again with track, per-frame values ±4px.
[camera] 0:08.9-0:12.2 still picture: 100%→106% zoom, 99 frames, linear, centre (540, 820). basis: CM-02 [measured].
        check: 0 calm stretches of 3 s or more.
```

- If there is a library, make a requirements document from the part ids and notes the person chose (`board.py requirements`). Values stay only in the library; the prescription points to them by id.
- If there is no library, choose targets by the three cases of step 5: (2) for `vertical-short` use the defaults of `references/rules-vertical-short.md` and mark them `[default]`; (3) for another profile or a long video there are no default targets: prescribe the defect fixes only and write the style targets as `none (measure references)`. Defaults are starting points, not targets. If you must set a value that is not in the rules either (screen-kind shares, number of text blocks, pause lengths and such), mark it `[proposed]` and add one line on why that value — in case (3) only where it fixes a defect, never as a style target. Say in the report that the more such values there are, the stronger the reason to measure references.
- For a plan-only request, write with the template `assets/fix_plan.template.md`: prescription table, scene table (screen kind, caption groups, transition and sound effect per scene), target values to measure again after the fix, work order, the minimum bundle when time runs short.
- If the references and our video differ in speech speed, convert the rhythm targets to "per spoken word" before carrying them over.
- Readability comes before rhythm. If changing captions every 0.5 s like the reference would make the sentence unreadable, keep the hold time and mark "deviates for readability".

## 8. Implement

- Work in a new version folder. Leave the original and the previous version as they are.
- Use the project's render path. If a prescription needs a file several videos share, stop and say so. Until allowed, implement in a file only this video uses or in a copy.
- Fix one bundle at a time and check with stills (captions → text motion → camera and transitions → sound). Changing everything at once makes it impossible to know what worked and what broke.
- When changing captions to word units, make a caption table with `captions.py plan`, refine the screen-split draft (`*.screens.txt`) by meaning, run again, and pass `check`. Make the renderer read that table, or if there is no renderer, burn it in with `ass`.
- Implementation tips (camera motion, transitions, loudness matching, end screen) are in `references/tools.md`.

## 9. Preview and feedback

1. Extract a still per scene, look at them yourself, then show the person (★ approval before render). Mark caption groups, transition kind, picture and sound effect for each scene.
2. Render in low quality (half the canvas). Before sending, look yourself at the first 3 s, each transition, word entries and the end screen as strips of consecutive frames. If the project's render tool cannot output low quality and that tool is a shared file, do not modify it. Change only the scale in a copy used by that video alone, or substitute stills per scene and short renders of the problem sections (`tools.md` §8).
3. Take feedback by part id or time ("TM-01 is not visible at 0:12"). Give the version that reflects the feedback a raised number like `v2.1`, and write what changed in the version log.
4. When the person approves, render once in final quality.

## 10. QA: before and after

```bash
kit measure new.mp4 --out m/v2 --label v2 --caption-roi …
kit score m/v2 --prev m/v1 --refs m/R1 m/R2 -o m/v2/scorecard.md
```

- Did the values you meant to fix actually move? If not, the prescription was not implemented.
- Did other values get worse (new black frames, lower contrast, loudness change, length change)?
- Go through the items of `references/qa.md` to the end. If something fails, fix it but only twice; report what remains as it is.

## 11. Fixing many videos at once

1. Measure every video in turn (one at a time). Keep measurements and results separate per video (`<work folder>/<video name>/m/v1`, `<work folder>/<video name>/v2/…`). Collect the defect count and key values per video in one table (`<work folder>/overview.md`).
2. Separate problems common to all videos from problems of single videos. Common problems come from the way they are made (shared code, caption method, mix settings).
3. Pick one video and fix it to the end. Take the most representative one or the one the user cares about most. After the person approves that result (★), apply the same prescription to the rest. Applying it to all without checking spreads a wrong prescription to all.
4. If fixing a common problem in a shared file is the right way, propose it and get permission. Say at the same time that changing a shared file also changes the re-render result of other videos already made.
5. Leave a version folder and before/after scorecards per video. Whether to re-upload videos already published is the person's decision.

## 12. Common mistakes

- Deciding "make it flashier" freely without references. → Fix only defects; for style give the `[default]` recommendation if the profile is `vertical-short`, otherwise `none (measure references)`.
- Fixing from the scorecard numbers alone. → Open the screen at the flagged time. A "calm stretch" may be a deliberately still emphasis screen.
- Following the cut count of a reference with another frame. → Compare rhythm only within the same frame.
- Repeatedly laying things over the finished video and re-encoding. → Re-render from the source.
- Making unreadable captions to match the rhythm. → Readability first.
- Saying "improved" without measuring again after the fix. → Without before/after scorecards it is not done.
