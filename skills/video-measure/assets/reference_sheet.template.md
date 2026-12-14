# Reference sheet: R? (title)

- File: `refs/R?/source.mp4` (never modified) · Channel: (…) · URL: (…)
- Spec: (width)×(height) · (fps) · (length) s · Measured share: (…)% · Measured on: (source fps, or `--fps N`)
- Measure folder: `refs/R?/measure/` · Measurer version: (…) · Word timings (`measure --words`): (the file, or "none": then speaking rate and changes per spoken word in slot 3 are "not measured") · Where the thresholds were fitted by eye: (times of 10 or more consecutive-frame strips)

Mark every value [measured] or [estimated]. Write "none" for an element the video does not have. 2 to 5 evidence frames per criterion. Coordinates are in the canvas px of this video.

## 1. Editing form

## 2. Composition

| Screen kind | Time share | Count | Mean length |
| --- | --- | --- | --- |

Cuts per minute: · Order they alternate in: · Framing of people (face height, centre y): · Punch-in cuts (magnification × count):

## 3. Rhythm and density

Shot length (median / lowest 10%): · Text changes (per second): · Hold of one screen (median / lowest 10% / share at 0.3 s or less / share at 1 s or more): · Speaking rate: · Changes per spoken word: · Elements moving at the same time:

## 4. Design

Colours (HEX, area share): · Typeface, weight, tracking: · Size steps: · Baseline and margins: · Legibility treatment: · Contrast ratio:

## 5. Text

How much of the speech goes on screen: · When text is made big, and how emphasis is done: · Timing against speech (frames ahead): · Micro motion per word: · How lines are replaced:

## 6. Motion

| Target | Phase | Start value → end value | Length (frames) | Easing | Overshoot, squash | Visible? | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- |

## 7. Transitions and camera

| Kind | Count | Length | Values per layer | Moment it comes in | Evidence |
| --- | --- | --- | --- | --- | --- |

Transitions of the first 5 s:

## 8. Footage and assets

| Kind | Relation to the speech | Position, size | Effects | Entry motion | Length |
| --- | --- | --- | --- | --- | --- |

## 9. Recurring elements

## 10. Sound

Loudness, peak: · Pauses and jump cuts: · Music (level against speech, instruments, genre, tempo, key): · Sound effects (kind, frames against the picture):

## 11. Opening and ending

| Frame | What changed |
| --- | --- |

Kind of the first words: · First picture: · When a face first appears: · How it ends:

## 12. Scenes to study (6 or more)

| Time | What | Why this picture, design, motion | Consecutive-frame strip |
| --- | --- | --- | --- |

## 13. Voice

Measured with `sound_kit.py voice`. Say whether word timings were given (without them, on audio with music, the values include the music). A `null` value is written as "not measured" with the reason from `unmeasured`; read `warnings` before copying a number.

Pitch (median f0 in Hz, quartiles): · Intonation range (interquartile, semitones): · Rate (whole clip / while speaking, characters per second): · Pauses (count, per minute, median, share): · Brightness (spectral centroid, Hz): · Engine and scope (word spans only / whole file): · Not measured (human or synthetic; formants, jitter, shimmer over music):

## 14. Script structure

Measured with `script_kit.py structure` and `slots` (and `segments` for long formats). A transcript can be wrong: say whether a sample was checked against the audio. Do not copy the reference's sentences here.

Sentences: · Sentence length (mean / median, characters): · Tone shares: · Where the questions sit: · Sentences with numbers, and where: · Length (s) and characters per second:

| Slot | Sentence numbers | Job | Tone | Number |
| --- | --- | --- | --- | --- |

Segments (long formats only; boundaries are candidates until a person confirms them):

| Segment | Start | End | Kind | Confirmed by, and how |
| --- | --- | --- | --- | --- |

## 15. Character and drawing grammar

Measured with `art_kit.py` and `shorts_kit.py ambient`. Coordinates are in the canvas px of this video. A value marked `suspect`, `clipped` or `clipped_sides` is not copied as it is (widen the region and measure again).

Fixed zones (`zones`: x, y, w, h): · Bands never used: · Text rows (`textrows`: widest row, line pitch, glyph height): · Art box (`artbox`: range of width and height): · Stroke width (`stroke`: median px) and colour structure (HEX, share): · Change energy per second (`ambient`: median; shares of quiet, normal, busy seconds): · Slow zooms (count, % per second):

Camera move per shot (3D or moving-camera footage only; shots that `camera` returns as `unknown` are written by a person from the shot sheet):

| Shot | Start–end | Kind (static, pan: sideways or up-and-down slide, zoom, rotate, mixed) | Size | Measured / by eye |
| --- | --- | --- | --- | --- |

Written by eye (the tools cannot measure these): character build and proportions · expressions and poses · drawing style (flat or shaded, outlined or not) · for 3D: field of view, lighting, materials ·

## Why this video works

1. 
2. 
3. 

## Corrected values

| First value | Corrected value | Reason |
| --- | --- | --- |
