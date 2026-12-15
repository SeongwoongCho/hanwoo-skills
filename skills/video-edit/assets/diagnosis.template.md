# Diagnosis: (video name)

(Write every position and size in px on the video's canvas (W×H), in every section; a share (%) may be added after it but never replaces px.)

- Profile: (vertical-short / landscape / square) · canvas: (W×H) · fps: (…) · length: (short / long) ((…) s) — the same as the scorecard's `- 프로필: … · 길이: …` line (if not, why, and the `--profile` / `--length` passed)
- References or library used: (R1, R2 … / `(library path)` / "none — defect standards only; style: `[default]` recommendation (vertical-short) or `none (measure references)` (other profiles, long videos)") · common fps if measured with `measure --fps`: (… / not needed)
- Target: `(file path)`
- Editing frame: (live-action person clips / narration + graphics / picture montage …)
- Received: (finished file only / source available / raw clips available) → what can be fixed: (…)
- Measure folder and scorecard: `(path)`
- Missing inputs and defaults used: (…)

## One-line conclusion

(The one or two biggest problems and what will change when they are fixed)

## Measured values at a glance

| Item | Ours | Standard or reference | Verdict |
| --- | --- | --- | --- |
| Spec · length | | the profile's `spec` | |
| Time to first sound | | the profile's `first_sound_max` | |
| Cuts (per minute) · longest change interval | | (reference range) | |
| Share of calm frames · longest calm stretch | | | |
| Time share per screen kind (`shots --kinds`) | (e.g. charts 80%, people 20%) | | |
| Layout (`layout`): share always in the same place · empty bands (in px of the canvas: y or x from–to) | | | |
| Caption hold time median · shortest | | | |
| Caption sync (median, share within tolerance) | | the profile's `sync_tolerance_frames` | |
| Text contrast (worst spot) | | the profile's `contrast_min` | |
| Loudness · max peak | | the profile's `loudness`, `true_peak_max` | |
| Length after the last word | | | |

(Do not leave a cell empty when it could not be measured; write "not measured — reason". Where the scorecard prints `기준 없음`, write `no standard` in the standard and verdict cells.)

## No standard in this profile

(Copied from the scorecard's `기준 없음` rows as they are; not judged, not counted as fails or warnings. If there are none, "none".)

| Item | Ours | Reason (from the scorecard) |
| --- | --- | --- |
| | | `이 프로필에 기준이 없다` |

## Decided on your behalf

(What you decided in the person's place while going ahead without asking, and why. If nothing, "none". E.g. scope set to (b), target values written as [default]/[proposed] because there are no references, safe-zone bands taken from the approximate values)

## 1. Defects — fix without asking

(Copied from the scorecard, not written by hand: one row per row of its `## 보편 기준` table whose verdict is `미달` or `주의`, in the scorecard's order, with its group, item, value, standard, verdict and `어디` cell unchanged. Do not rename, merge, split, add or drop rows. Diagnosing the same video twice gives the same list. Only "How to fix" and "Needs" are yours. Anything the tool did not print goes to section 3. When the scorecard has a `이전` (previous) column because it was compared with an earlier version, do not copy that column.)

| # | Group | Item | Our value | Standard | Verdict | Where (`어디`) | How to fix | Needs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| D1 | (as printed) | (as printed) | (as printed) | (as printed) | `미달` / `주의` | (as printed) | | source edit |

## 2. Style gap — difference from the references

- Case: (1) references or library measured / (2) none, vertical-short: `[default]` from `rules-vertical-short.md` / (3) none, other profile or long video: every style cell reads `none (measure references)`, no values proposed, measure 3-5 references of the same format (choosing them ★)

| # | Item | Ours | Reference (range) | Prescription (number or part id) | Basis tag | Needs |
| --- | --- | --- | --- | --- | --- | --- |
| S1 | Caption hold time median | | (or `none (measure references)`) | (or `none (measure references)`) | [measured] / [default] / [proposed] | |

Items that do not follow the reference value because of readability: (…)

## 3. Observations — seen with my own eyes, not printed by the tool

(Everything that is not a scorecard row: what the frames show, a defect the tool cannot measure, and your judgement of a defect row, such as "intended". It never goes into the defect list of section 1.)

| Time | What I saw | Judgement | Screen |
| --- | --- | --- | --- |
| | | defect / intent / needs a person to check | `(image path)` |

## 4. Not measured

- (How the sound is heard, the mood of the music, how picture and sentence fit, etc. — with the times for a person to check)

## 5. For the person to decide (★)

| Decision | Options | Recommendation and reason |
| --- | --- | --- |
| Scope of the fix | (a) defects only / (b) defects + captions, motion, transitions, sound / (c) material too | |
| References | | |

## 6. Fix order (recommended)

1. (Largest effect first)

## 7. Checks run

(One row per row of the step-3 table of `references/improve.md`, same names, same order. Status is exactly one of `done`, `not applicable: <why>`, `no standard`. A check that applies and was not done is not allowed here: do it first. `no standard` is for a check whose standard the profile does not have, e.g. "Covered by the platform's interface" on a profile without `safe_zone`: run `still --safe` anyway (it prints `기준 없음`) and list the item under "No standard in this profile" too. For a check with several places (each cut, each kind of text) the evidence names how many places were looked at out of how many.)

| Check | Status | Evidence (file or command) |
| --- | --- | --- |
| Whole flow | | |
| Repeated screen composition | | |
| Repeated layout | | |
| Text on one screen | | |
| Start | | |
| End | | |
| Places the scorecard flags | | |
| Text contrast | | |
| Covered by the platform's interface | | |
| Text entry | | |
| Caption sync | | |
| Reading | | |
| Transitions | | |
