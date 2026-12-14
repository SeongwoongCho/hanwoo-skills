# Editing rules: common defect rules

The rules for editing a video, grouped by area. This file holds what applies to every profile: every `[defect]` rule with its reason, and the method rules that carry no value. The `[style]` rules, the default recommendations and the numbers of the vertical short-form profile are in `rules-vertical-short.md`. Both files keep the same section numbers 1-14, so "§N" is the same topic in both. Read this file first, then the rule file of the video's profile if it has one ("Profiles" at the end).

Every rule carries two kinds of mark.

- **[defect]** Independent of taste. If it is broken, fix it. / **[style]** Set from values measured on references. Without references, use the default written in the profile's rule file and label it `[default]`. A profile without style defaults has `none (measure references)`.
- **[live]** Applies only to videos that cut and dress live-action clips of people. / **[graphic]** Applies to videos that put graphics or drawings over narration. A rule without either mark applies to both.

Rules carry reasons. If the reason does not apply to the video at hand, do not apply the rule mechanically; write in the notes why you did otherwise.

**Thresholds.** A defect threshold is named here by its key in the profile file (`<video-measure folder>/profiles/<profile>.json`), for example "the profile's `contrast_min`". Read the number from that file. When the profile carries no value for an item (`"standard": null`), or the video is long (over the profile's `length.long_over_s`) and the item is listed under `length.short_only`, the item has `no standard`: do not judge it, do not count it as a fail, and do not borrow the vertical-short number. A few defect rules have a value that is in no profile file (it comes from the vertical short-form know-how); for those this file says "value: the profile's rule file". A profile without a rule file has `no standard` for that value. Coordinates and sizes are px of the video's canvas; times are frames at the video's fps (and seconds).

In a Korean report use the Korean terms listed in `SKILL.md`.

## Contents

1. Hook and structure
2. Cuts and seams
3. Composition
4. Camera
5. Captions: sync
6. Captions: writing to be read
7. Captions: emphasis and hierarchy, contrast, typeface
8. Motion
9. Transitions
10. Cutaways and assets
11. Sound
12. Ending
13. Common implementation mistakes
14. Numeric standards by profile key

## 1. Hook and structure

- [live] A sentence pulled forward is not used again in the body. The body keeps the original's order of speech.
- [defect] The first frame must not be black or empty. The strongest picture shows from the first frame. Standard: the profile's `first_frame`. — Check: `first3s.png`, scorecard row `첫 프레임` ("first frame").
- [defect] Keep the time until the first sound within the profile's `first_sound_max` (`[default]` in `vertical-short`). — Check: scorecard row `첫 소리까지` ("until the first sound").

## 2. Cuts and seams

- [live][defect] Cut only three things: filler at the very start, stumbles before a sentence, and pauses longer than the standard. Do not cut in the middle of a sentence or inside a word.
- [live][defect] Make a seam only where the whole crossfade span is quiet. If there is no quiet gap, do not cut. — Cutting over speech makes the sound jump. Check: compare the pause list of `audio --speech-only` with the seam times.
- [live] Hide on-screen seams with a change of framing, a picture or a graphic.
- [live][defect] Do not let two cuts fall on a face within the profile's `cut_pair_min_gap`. — A jump cut at every emphasis gets frantic. Check: open the times listed in the scorecard row `…초 안에 컷 두 번` ("two cuts within … s"; the number is the profile's `cut_pair_min_gap`) with `strip` and see whether they are on a face.
- Shot length, text-change interval and motion length are different values. Measure them separately and match them separately.
- [defect] No black frame between cuts. — Check: scorecard row `컷 사이 검정 끼임` ("black between cuts").

## 3. Composition

- [defect] One screen has only one element that asks to be looked at. If the fixed text at the top and the caption at the bottom are similar in size and weight, the eye splits. Keep fixed text at the top to a minimum.
- [defect] Graphs, shapes and drawings do not cover the caption line. Check by coordinates on the rendered frame (px tolerance — value: the profile's rule file). — Check: `still --grid`.
- [defect] Captions and the key picture are not actually covered by platform buttons or description text. — Check: `still --safe` with the profile's `safe_zone`. The bands are a rough estimate (`[default]` in `vertical-short`), so match them once against the screen as actually uploaded. If the reference's caption position overlaps a band, follow the reference position rather than the band's numbers, but check on the real screen whether it gets covered (if it does, it is a readability problem: move it). A profile without `safe_zone` has `no standard` for the bands.
- What to measure on references: share of time, count and average length per screen type, cuts per minute, the order in which they mix, framing of people (face height, centre y) and how often it changes, which screen is used for which kind of line, and motifs, colours and positions repeated across scenes (if there are none, say so).

## 4. Camera

- [defect] Use a total zoom only within the limit the source quality holds. The scale to the output format × the creative zoom must not go past the source pixels and blur.
- [live] Do not add a zoom cut at every emphasis. Count the zoom factor and the number of zooms on the references and use only that many.
- [live] Captions over a face stay fixed; they do not follow the camera zoom.
- Measure camera motion (factor, duration, easing) separately from the person's own movement.

## 5. Captions: sync

- [defect] Caption times come from word-level speech alignment. Use one alignment result for captions, cuts and sound effects alike. Do not measure again at each stage.
- [defect] Before trusting the alignment result, measure its error against the sound at anchor points and correct it (number of anchor points — value: the profile's rule file). Breath sounds do not count as the start of speech. — Check: `onsets --words … --n <anchor points> --spectro DIR`; correct: `onsets --fix`. Speech recognition often stamps the word after a pause too early, and spliced audio can have all its word times shifted as a block (`references/captions.md` §1). Re-measuring the corrected file with the same tool and getting a match is not verification. Judge by comparing the burned-in picture with the sound.
- [defect] Start each caption group within the profile's `sync_tolerance_frames` of the start of speech. Snap every time to a frame boundary. — Check: `sync`.

## 6. Captions: writing to be read

Readability comes before rhythm. One screen alone must make sense; rhythm is set through how the text is chunked and when it changes.

- [defect] Do not break inside a word unit (어절, eojeol). Do not leave a screen holding only a particle or an ending.
- [defect] If one screen alone does not make sense, add context or merge it with the screen before or after.
- [defect] Use one sentence-ending register throughout (the polite 해요체 if nothing else was decided). If the channel mixes them on purpose, write that down.
- [defect] Do not let a line show as a lopsided half line.
- [defect] Make no screen that flashes by too briefly to be read. The standard is the reading speed measured on references; without references, hold time ≥ characters ÷ the profile's `reading_speed_max`, and never shorter than a minimum hold time (value: the profile's rule file); in `vertical-short` both are `[default]`. For captions that build up word by word, measure the time the group stays after it has fully appeared, not the time of one word.
- Check: `captions.py check` (screens with only a particle left, hold time, time left after full appearance, line length, half lines, frame boundaries, overlaps, register). Whether one screen alone makes sense is judged by a person reading it.

## 7. Captions: emphasis and hierarchy, contrast, typeface

- [defect] Every piece of text over video or a picture must have a contrast of at least the profile's `contrast_min` against the background right behind it. Measure on the rendered frame. — Check: `contrast`. Pick the scene with the brightest (or busiest) background.
- [defect] Do not put coloured text directly on a photo or drawing. Use the colour for a box that holds the text (a text colour that contrasts with the box: white text on a dark box, dark text on a light box). — It mixes with the colours of the picture and cannot be read. Coloured text with a thick outline does not mix with the picture, so it is not this defect, but what the source know-how recommends is the box. Choose the outline method when the reference uses it, and either way check with `contrast` on the brightest scene.
- [defect] Check line spacing, box padding and the emphasis typeface by rendering a still with real Korean sentences, and make sure nothing looks stuck together or indistinguishable.
- Measure text position by the baseline, not by the text box. Where typefaces mix, measure size ratio, baseline difference, spacing and visual centre on a measuring-line image (`still --grid --crop`).
- If the chosen typeface is not on the computer, write how to install it and a substitute typeface on the part card. A missing typeface is silently replaced by another, so check with a still.
- What to measure on references: what is written large, number of emphasised words per group, emphasis method (colour, size, typeface, box), typeface, weight and tracking, size steps, baseline position and margins, legibility treatment (shadow, box, band), emphasis box padding (relative to text height).

## 8. Motion

- Measure by target (text, asset, screen, person, drawing, graphic) and by phase (entrance, hold, exit).
- If there is elasticity, measure the overshoot (%) and the number of bounces separately; if there is squash, measure the squash ratio separately.
- [defect] Do not classify a text entrance by opacity or blur alone. Follow the position and size of the word box frame by frame, or an entrance that slides in (a measured example: `rules-vertical-short.md` §8) is wrongly counted as "instant". — Check: `track`.
- For every value, note whether it is visible (distance moved in px, duration, amount of change). Mark motion that can be measured but is barely visible as such.
- [defect] Put the implemented motion side by side with the reference at the same relative frames (`compare`). Tolerances for position, timing and colour ΔE — value: the profile's rule file. If the numbers match but the shape differs, fix it.

## 9. Transitions

- For each transition measure the values per layer (blur, overlaid film, wipe direction, brightness), the duration, and the moment it starts (how many frames relative to the word, sentence or beat).
- Keep the evidence frame from the middle of the transition.

## 10. Cutaways and assets

- [defect] A picture must show the meaning of its sentence. For each scene write one line, "what this picture shows this sentence with"; if one line cannot explain it, change the picture.
- [defect] Keep one art style within a video. — Realistic stock footage mixed in makes it ordinary; one art style throughout becomes the difference.
- Fill material the original lacks (other angles, cutaways, pictures) with substitutes: other framings within the quality limit, generated pictures and video, graphics.
- [defect] Do not deliver a preview with generated assets still left as placeholders. The only exception is a budget of zero, where only the list is written.
- Images gathered during branding research are assets too (only those you have the right to use). Textured backgrounds or object images come in that way.
- Asset prescription (written on the part card): the selection criteria (era, art style, colour HEX, composition, empty space, whether the focus of emotion sits above the caption line), a generation prompt template and 2 examples, banned words, what to check when choosing. For 3D and graphics: material, light (outline colour, bloom, light rays, chromatic aberration), camera motion, physicality (springs, shake).
- What to measure on references: asset type, relation to the words (shows the word literally, a metaphor, a mood), position and size, overlap with text, effects, entrance motion, duration.

## 11. Sound

- [defect] Do not leave the sound empty. — Without music the video feels static even if the picture is good.
- [defect] Lay background music under the speech, and lower the music while someone speaks.
- [defect] Do not use pitched sound effects such as bells, chimes or dings. Use air sounds or hits. — A pitched sound clashes with the key of the music.
- [defect] Do not use the same sound effect twice in a row. Do not use sounds that jump out of the video's tone. Choose only from the agreed list of sound effects.
- [defect] Place a sound effect's peak after the picture change, by a set number of frames (value: the profile's rule file). Align it by looking at the waveform.
- [defect] Set the final loudness to the profile's `loudness` (target and tolerance) and keep the maximum true peak at or below the profile's `true_peak_max`. In `vertical-short` the target and the peak come from the source material and the width of "around the target" is a `[default]`. — Check: scorecard group `소리` ("sound").
- [defect] No seam may be cut over speech.
- Sort the reference's sound effects by type, position (frames relative to the picture) and nature (air sound, hit, pitched sound). Compare with random times to confirm they really were placed on picture changes.
- State that the sound check results are "measured", not "heard", and make a separate list of times for a person to check by ear (seams, sound effects, music start and end, translation).

## 12. Ending

- [defect] Do not cut off the last word.

## 13. Common implementation mistakes

- A one-frame black slips in between cuts. → Lay the same picture under the asset cut to block it.
- Frame counts drift from segment to segment. → Fix the frame count of each segment.
- Animating `display` or `visibility` in an HTML render breaks. → Use opacity and transforms.
- Text hides behind an asset. → Check the stacking order.
- An odd height or width makes encoding fail.
- Effects that belong in the video pixels (blur, colour, crop, shake) done as CSS filters give different results from frame to frame. → Burn them in with ffmpeg.
- A source with a variable frame rate throws off frame-number arithmetic. → Convert it to a constant rate before use.
- Processes are left behind after parallel jobs finish. → Check that no process remains.

## 14. Numeric standards by profile key

No numbers here. "The profile file" is `<video-measure folder>/profiles/<profile>.json`; "the profile's rule file" is the rules file of that profile (only `vertical-short` has one). The `vertical-short` values of every row are quoted in `rules-vertical-short.md` §14. Where the place holds no value for the profile, or the video is long and the item is short-only, the item has `no standard`.

A row of this table is a standard the scorecard checks; it is not a `[defect]` rule by itself. The scorecard marks a breach `미달` (fail) or `주의` (warning: go and look), and what a `주의` turns out to be (a defect, a style gap or intent) is judged after looking, as `improve.md` step 2 says. The `[defect]` or `[style]` mark is on the rule named in the "Rule" column.

| Standard | Key | Rule | Where the value is |
| --- | --- | --- | --- |
| Delivery canvas and fps | `spec` | (output format) | the profile file; without a value, read the canvas and fps from the video |
| First frame | `first_frame` | §1 | the profile file |
| Time until the first sound | `first_sound_max` | §1 | the profile file |
| Two cuts on a face | `cut_pair_min_gap` | §2 | the profile file |
| Bands covered by the player | `safe_zone` | §3 | the profile file |
| Caption start against the start of speech | `sync_tolerance_frames` | §5 | the profile file |
| Reading speed | `reading_speed_max` | §6 | the profile file |
| Text contrast | `contrast_min` | §7 | the profile file |
| Final loudness and its tolerance | `loudness` | §11 | the profile file |
| Maximum true peak | `true_peak_max` | §11 | the profile file |
| Stopped stretch (pixels barely change) | `frozen_max` | scorecard | the profile file |
| Calm stretch | `calm_max` | scorecard `잔잔한 구간` ("calm stretch") | the profile file |
| End hold | `end_hold` | scorecard; the rule is `rules-vertical-short.md` §12 | the profile file |
| Graphic and graph position on the rendered frame | — | §3 | the profile's rule file |
| Anchor points for checking the alignment | — | §5 | the profile's rule file |
| Minimum hold time of a screen | — | §6 | the profile's rule file |
| Tolerances when matching a reference | — | §8 | the profile's rule file |
| Sound effect position | — | §11 | the profile's rule file |

The scorecard rows that are not profile items (constant frame rate, scan coverage, black between cuts, abrupt end, flashes, sound) are judged in every profile and at every length (`video-measure/references/profiles.md`).

## Profiles

One line per profile file in `video-measure/profiles/`.

- `vertical-short` → defect values in `profiles/vertical-short.json`; style rules and defaults in `rules-vertical-short.md`.
- `landscape` → defect values in `profiles/landscape.json` (only the three aspect-independent ones: `contrast_min`, `sync_tolerance_frames`, `true_peak_max`); style defaults: `none (measure references)`.
- `square` → defect values in `profiles/square.json` (the same three); style defaults: `none (measure references)`.
- Long videos (over the profile's `length.long_over_s`) → the short-form items (`length.short_only`) are `no standard`; style defaults: `none (measure references)`.

For a profile without style defaults, work in this order: fix the defects first; report every style gap as "cannot be stated until references are measured"; propose no values; never scale or reuse a vertical-short value.
