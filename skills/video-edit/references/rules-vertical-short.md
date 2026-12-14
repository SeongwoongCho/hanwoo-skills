# Editing rules of the vertical short-form profile (`vertical-short`)

Read `rules.md` first (the common defect rules, the marks and how thresholds are named), then this file. This file holds the rules of the `vertical-short` profile only: every `[style]` rule with its default recommendation and reason, the recommendations born in vertical short-form editing, the numbers that `rules.md` leaves to "the profile's rule file", and the full table of numeric standards (§14). These values apply to this profile only. Do not use them for `landscape`, `square` or long videos, and never scale them to another canvas.

The canvas of this profile is 1080x1920 at 30 fps: every px value in this file is on that canvas and every frame count is at 30 fps.

The marks are those of `rules.md`: **[defect]** / **[style]**, **[live]** / **[graphic]** (no mark: applies to both). A `[style]` rule is set from values measured on references; without references, use the default written here and label it `[default]`. The sections keep the numbers 1-14 of `rules.md`, so "§N" is the same topic in both files.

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
14. Numeric standards

## 1. Hook and structure

- [style] Open the first 3 seconds with the sentence of the original that raises the most curiosity (a question, a twist, a strong claim). Do not cut the sentence off; let it be said to the end. — If the first 3 seconds give no reason to watch, the viewer swipes away.
- [style] Make the intro (the first 4-5 seconds) the most dazzling part of the video. Use 3 or more kinds of transition.
- [style] Do not make scenes the references do not have (a cover card, an intro logo, a title at the top). — What well-performing videos do not do usually has a reason.
- What to measure on references: kind of first line (question, conclusion, metaphor, number), first picture, time the face first appears, number of transitions in the first 3 seconds, how it ends. For the first 3 seconds and the last 2 seconds, tabulate only the frames where the picture changes.

Values for `rules.md` §1 in this profile: `first_frame` and `first_sound_max`, see §14.

## 2. Cuts and seams

No style rule in this section; the rules are in `rules.md` §2. Value: `cut_pair_min_gap`, see §14.

## 3. Composition

- [style] Keep the caption in the same position in every scene. Centred captions are the default (left-aligned looks empty on the right). Fill the empty space above and below so it does not look empty.
- [live] Put the person in the centre of the frame. A black gradient above and below the person draws the eye to them and gives weight.
- [style] Only the main screen that carries the story, on and on, is boring. Insert cutaways that show what is said as pictures. Place the screen-filling devices measured on the references at the measured frequency, and do not let the same layout come twice in a row.
- [style] Repeating only one or two treatments also moves away from the references. Use the treatments in the library evenly, at their frequency. Use the same asset only once while it runs.
- Decide the editing frame first: card + person, picture montage, collage, graphic, cutaway, captions-only person. If a signature treatment of another frame fits the content, mix it in.

Values for `rules.md` §3 in this profile: graphic and graph position on the rendered frame, ±10 px of the coordinates (source material). The safe-zone bands (`safe_zone`): see §14.

## 4. Camera

- [style] Give still pictures camera motion too (a slow zoom or pan). — A run of still pictures makes the video look static. Check: scorecard row `잔잔한 구간` ("calm stretch").
- [style] Use the zoom and pan values measured on references. Starting point without references `[default]`: 100%→105-108%, linear over the whole length of the shot.

## 5. Captions: sync

- [style] How many frames the text appears before the speech is measured on references and followed (`sync --lead`, `captions.py plan --lead-frames`). Without a measured value, do not lead.

Values for `rules.md` §5 in this profile: anchor points for checking the alignment, 8 or more (source material; `onsets --words … --n 8 --spectro DIR`). `sync_tolerance_frames`: see §14.

## 6. Captions: writing to be read

- [style] Finish a caption group inside its own scene. Only a montage that moves from picture to picture is an exception.
- [style] Translate translated captions naturally, sentence by sentence; chunk them by meaning and build them up in the word order of the viewer's language.
- What to measure on references: what goes on screen (all the words, key words, a summary), characters per screen, text changes (per second), hold time per screen (median, bottom 10%, share at 0.3 s or less, share at 1 s or more), speech rate, interval between words building up (frames), maximum lines per screen, how lines change, the distance (px) and time by which the existing block re-aligns when a line is added.

Values for `rules.md` §6 in this profile: reading speed, hold time per screen ≥ characters ÷ 12 s `[default]`; minimum hold time, 0.3 s however short `[default]`.

## 7. Captions: emphasis and hierarchy, contrast, typeface

- [style] Write only the key words large and give them the accent colour. Use the accent colour only for emphasised key words. — Used anywhere, it stops being emphasis.
- [style] Give a size contrast between large and small text. Changing the typeface of the emphasised word (for Korean, a Myeongjo serif) or adding a box are other ways.
- [style] Give every word that builds up an entrance motion. — Text that simply appears is flat. Check: `track`.
- [style] The same 0.2-second entrance feels different depending on typeface, position on screen and cut rhythm. Do not copy the motion on its own; bring it together with the typeface, position and rhythm (the set card BD of the library).
- [style] Choose a free Korean typeface matching the reference typeface by rendering the candidates on the same baseline over the reference frame.

Value for `rules.md` §7 in this profile: `contrast_min`, see §14.

## 8. Motion

- [style] Direct motion with numbers only. Turn "comes in slowly and leaves fast" into a start value, an end value, a duration (frames) and an easing name.
- [style] Give text micro-animations and screens transitions. Without easing and bounce, elements just float or move flatly.
- Starting point without references `[default]`: word entrance 4-6 frames, scale 85%→100% or 24-48 px from below, power2.out or back.out(1.7), opacity 2 frames.

Example for the `track` rule of `rules.md` §8 (an entrance that slides in, not "instant"): remaining distance 48→17→9→5→3 px, expo.out.

Values for `rules.md` §8 in this profile: tolerances when matching a reference, position ±4 px, timing ±1 frame, colour ΔE 5 or less (source material).

## 9. Transitions

- [live] Use a cut from person to person. Going into or out of a picture or graphic, use a different transition every time.
- [style] Mix 5 or more kinds of transition other than the cut in one video. Use 3 or more in the intro. — A fade as the only transition looks static.

## 10. Cutaways and assets

- [style] Attach a cutaway to every metaphor in the speech. Make several candidates and choose by three tests: does it fit the sentence, is the area where the caption sits dark and simple, is it free of frames and text.
- [style] Still photos alone make the video static. Make the first scene and the 2-3 key metaphors short videos. When using still images, give them camera motion too.
- Decide the generation budget first. Starting point: pictures and images, 2-3 videos for key scenes, 2-3 background music candidates. To cut cost, generate only images instead of video and give them camera motion.

## 11. Sound

- [style] Make the end of the track land on the end of the video. Make 2-3 candidates and compare them to choose.
- [style] Do not set the music mood by guesswork. Measure the reference music's level (LU relative to the speech), instruments, genre, BPM and key, and compare them side by side with the candidate tracks. An estimated BPM comes from `sound_kit.py music` of `video-measure` (`<video-measure folder>/scripts/sound_kit.py music`; `kit` does not forward to it).
- [style] Put sound effects only at the moments, and of the kinds, where the reference has sound effects.

Values for `rules.md` §11 in this profile: sound effect position, the peak 1 frame after the picture change (source material). `loudness` and `true_peak_max`: see §14.

## 12. Ending

- [style] If the original ends right on its last word, hold the key frame for 1.5-2 seconds and let the music end softly (source material). Cutting right at the last word so that it loops back to the start is another way (this is not in the source material; measuring the references gives an end hold of 0 seconds). If the channel's rule or the reference works that way, it clashes with the source-material rule, so ask a person (★).

## 13. Common implementation mistakes

Nothing specific to this profile; the list is in `rules.md` §13.

## 14. Numeric standards

In "source", "source material" is a value from the editing know-how this skill was built on, and "default" is a starting point this skill chose. Replace a default with the value of your references once you have measured them.

| Item | Standard | Source |
| --- | --- | --- |
| Output format | 1080×1920, 30 fps. Coordinates and sizes in px of this canvas, times in frames at this rate | source material |
| Low-quality preview | 540×960 | source material |
| File for checking on a phone | 30 MB or less, same content as the final | source material |
| Number of references | 3-5 | source material |
| Condition for accepting a rule | repeated in 2 or more references | source material |
| When to settle the context | before the halfway point | source material |
| Caption start error | start of speech ±2 frames | source material |
| Speech alignment check | 8 or more anchor points | source material |
| Cut interval on a face | no two cuts within 0.6 s | source material |
| Text contrast | 4.5:1 or more against the background right behind it | source material |
| Kinds of transition | 5 or more other than the cut, 3 or more in the intro (first 4-5 s) | source material |
| End screen | hold the key frame 1.5-2 s | source material |
| Picture and graph position check | ±10 px of the rendered frame's coordinates | source material |
| Tolerance when matching a reference | position ±4 px, timing ±1 frame, colour ΔE 5 or less | source material |
| Sound effect position | peak 1 frame after the picture change | source material |
| Final loudness | around −15 LUFS, maximum peak −1 dBTP or less | source material |
| Starting generation budget | 2-3 videos for key scenes, 2-3 background music candidates | source material |
| Fixing after QA | at most 2 times; report the remaining fails as they are | source material |
| Evidence frames | 2-5 per standard, 3-5 per part card | source material |
| Check of "instant entrance" | check 20 or more texts so classified on consecutive-frame strips | source material |
| Calibrating an automatic verdict | match by eye on 10 or more consecutive-frame strips, then apply to the whole | source material |
| Until the first sound | within 0.3 s | default |
| Stopped stretch (pixels barely change) | 0 stretches of 2 s or more | default |
| Calm stretch | 0 stretches of 3 s or more, or the references' range | default |
| Reading speed | hold time per screen ≥ characters ÷ 12 s, at least 0.3 s | default |
| Loudness tolerance | −15 LUFS ±1 | default |
| Verdict against the references' range | more than 10% outside the references' minimum-maximum: `주의` ("warning") | default |
| Safe area (covered bands) | top 8%, bottom 20%, left 4%, right 14% | default (rough) |
| Sample counts for contrast and entrance motion | at QA, contrast at 5 or more places, entrance motion at 5 or more places | default |

The values used for judging are in `video-measure/profiles/vertical-short.json`, and `score` reads that file (a vertical video picks this profile automatically). If a channel's standards differ, copy the file, edit it and pass it with `score --baseline`.
