# Fix plan: (video name) v(current) → v(next)

- Profile: (vertical-short / landscape / square) · canvas: (W×H) · fps: (…) · length: (short / long) ((…) s)
- References or library used: (R1, R2 … / `(library path)` / none)
- Diagnosis: `(path)` · measure folder: `(path)`
- Scope: (a) defects only / (b) defects + captions, motion, transitions, sound / (c) material too — (the one chosen and why; chosen by the person or decided on their behalf)
- Files touched: (list of files only this video uses) · files not touched: (shared files)
- Source of the target values: (library part id / reference measurement / [default] (vertical-short only) / [proposed] / `none (measure references)` (other profiles, long videos without references: defect fixes only))

## 1. Prescriptions

Each line holds five things: what, where, how (start value → end value, frames, easing), basis, how to check.

| # | Bundle | Where (time, scene) | What and how | Basis | How to check (command to measure again and expected value) |
| --- | --- | --- | --- | --- | --- |
| P1 | Defects | | | diagnosis D1 [measured] | |
| P2 | Captions | | | | |
| P3 | Text motion | | | | |
| P4 | Camera, transitions | | | | |
| P5 | Sound | | | | |

Differences from the references and why: (…)

## 2. Scene table

| Scene | Time | Speech (script) | Screen kind and picture | Screen text (blocks) | Caption groups | Incoming transition | Camera | Sound effect |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 0:00.0~ | | | | | | | |

## 3. Targets to measure again after the fix

| Item | Now | Target | Tag |
| --- | --- | --- | --- |
| | | | [measured] / [default] / [proposed] / `none (measure references)` |

## 4. Work order

1. (One bundle at a time: defects → captions → text motion → camera, transitions → sound. Check each bundle with stills)

## 5. Minimum bundle when time runs short

(Only what has a large effect and needs no new material, speech recognition or long render)

## 6. Needs and decisions for the person (★)

| Decision | Options | Recommendation and reason |
| --- | --- | --- |
| | | |

- New material: (list; expected cost if generation is needed)
- Times to check by ear: (…)
