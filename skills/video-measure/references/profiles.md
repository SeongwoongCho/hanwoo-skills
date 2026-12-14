# Profiles: every item and where its value comes from

A profile is a file of defect standards, `profiles/<name>.json`. `score` reads it. There are three: `vertical-short`, `landscape`, `square`. `score --profile auto` (the default) picks by the shape of the video: taller than wide, wider than tall, or equal.

Two rules govern these files.

- **A profile holds defect standards only.** Style values (caption hold time, rhythm, drawing style) are never in a profile. They come from measuring references.
- **No value is invented.** An item without a basis is `{"standard": null, "why": "..."}`. `score` gives it the verdict `none`, prints `기준 없음` ("no standard") and leaves it out of the fail and warning counts.

## Where the `vertical-short` values come from

`vertical-short` is the standards file of the vertical short-form editing skill this measurer was split from, with its values unchanged, plus three things: the first-frame check (it used to be fixed in the code), the safe zone and the length rule. Each value in the file carries a `source`:

- `영상` ("video"): the value appears in the editing know-how material that skill was built on.
- `기본값` ("default"): a starting point that skill chose. It is replaced by the value of your references once you have measured them.

Two of the values (`contrast_min` and `true_peak_max`) also coincide with published standards. The table names them.

The frame-based values of `vertical-short` are meant for a 30 fps grid: score a result measured with `--fps 30` (a 59.94 fps video measured as it is counts twice as many frames). `score` does not check the grid; the scorecard's screen line shows only the video's own frame rate.

## What is carried over to `landscape` and `square`

Only the three items that do not depend on aspect ratio: `contrast_min`, `sync_tolerance_frames`, `true_peak_max`. They carry `"basis": "aspect-independent"`. Every other item is "no standard" in those two profiles, because its value was set for vertical short-form video and nothing supports using it elsewhere.

## Short and long videos

`score` also sorts the video by length. Up to `length.long_over_s` seconds (180) it is `short`; above that it is `long`. `--length short` or `--length long` overrides this, and whoever scores an excerpt of a long format passes `long`.

Each profile lists, under `length`, which of its items are `short_only` and which apply at `any_length`, with a reason for each. For a long video the `short_only` items are not applied: their verdict is `none` and the reason cell of the scorecard says `긴 영상이라 숏폼 기준을 걸지 않았다` ("a long video: the short-form standard was not applied"). An item that has no standard in the profile at all says `이 프로필에 기준이 없다` ("this profile has no standard"). Neither kind counts as a fail or a warning. The scorecard records what it used: `profile` and `length` in its JSON, and a line `- 프로필: … · 길이: …` in its Markdown.

The reason for the split: the values of the `short_only` items come from short-form know-how (the source material, or a default of that skill) and were never measured or confirmed on long videos. Standards for long videos come from measuring references. In `landscape` and `square` the `short_only` list is empty, because the short-form items have no standard there in the first place.

## Item by item

The fourth column answers "is the value used as it is in the other two profiles?", the fifth "is it used as it is for a long video?".

| Item | `vertical-short` | Where the value comes from | `landscape`, `square` | Long videos | Basis |
| --- | --- | --- | --- | --- | --- |
| `spec` | 1080 × 1920, 30 fps | `영상` | No standard | Any length | The size and frame rate are the delivery size of vertical short-form video. The other profiles set no delivery size and read the frame size from the video. Within a profile, size and frame rate do not depend on length |
| `first_frame` | `not_black`: a black first frame fails | `영상` | No standard | Short only | In the short-form feed the first frame is what the viewer sees, and it is the hook. Video outside that feed, and long video, often fades in from black, and there is no basis for calling that a defect |
| `first_sound_max` | 0.3 s | `기본값` | No standard | Short only | A default chosen so that a feed video sounds from its first frame and is not skipped. No evidence was collected for other formats or for long videos |
| `frozen_max` | 2.0 s | `기본값` | No standard | Short only | A default chosen so that a short does not look like a stopped video. How long a still frame may last elsewhere has not been measured |
| `calm_max` | 3.0 s | `기본값` | No standard | Short only | A default chosen so that a short does not feel static. How long a nearly still stretch may last elsewhere has not been measured. In `vertical-short` too, the range of your references replaces it |
| `end_hold` | 1.5 to 2.0 s | `영상` | No standard | Short only | The ending length of the short-form source material (keep the key frame for a moment after the last word). No evidence was collected for how other formats should end |
| `loudness` | −15 LUFS, ±1 | Target `영상`, tolerance `기본값` | No standard | Short only | The target comes from the short-form source material and the tolerance is a default of that skill. Loudness targets for other formats and lengths were not verified |
| `true_peak_max` | −1.0 dBTP | `영상` | Carried over: −1.0 dBTP | Any length | Headroom against clipping after lossy encoding depends neither on the shape of the frame nor on the length. −1 dBTP is also the maximum permitted true peak level of EBU R 128 |
| `reading_speed_max` | 12 characters per second | `기본값` | No standard | Short only | A default for short-form captions that repeat the narration, counted in characters (the skill it comes from works on Korean captions). It was not verified for other caption styles, formats or lengths |
| `contrast_min` | 4.5:1 | `영상` | Carried over: 4.5:1 | Any length | Whether text can be read against what is right behind it depends neither on the shape of the frame nor on the length. 4.5:1 is also the minimum contrast for normal-size text in WCAG 2.x |
| `sync_tolerance_frames` | 2 frames | `영상` | Carried over: 2 frames | Any length | How far a caption may sit from the word it shows is a limit of perception, not of layout or length. It is counted in frames, so its length in seconds changes with the fps (2 frames are 0.067 s at the 30 fps of the `vertical-short` spec) |
| `cut_pair_min_gap` | 0.6 s | `영상` | No standard | Short only | What the short-form source material says about cuts on a live-action face. It was not verified elsewhere. For graphics it is a reference value even in `vertical-short` |
| `safe_zone` | top 0.08, bottom 0.20, left 0.04, right 0.14 (the right band starts at 0.40 of the height) | `기본값` | No standard | Any length | Rough bands for what the short-form player lays over the picture (a bar at the top, the description text at the bottom, buttons on the right). They do not depend on length. No measured bands exist for other formats: `bbox` and `still` then report the extent only, and a project with its own bands passes them with `--safe-zone` |

## Checks that have no profile item

Six rows of the scorecard are not profile items. They are technical and defect checks, and they are judged in every profile and at every length.

| Scorecard row | What it checks | Why it is judged everywhere |
| --- | --- | --- |
| `프레임레이트 일정` (constant frame rate) | The file does not have a variable frame rate | A technical check: frame numbers and stretch lengths drift in a variable-rate file |
| `측정 범위` (scan coverage) | The whole video was measured | A technical check on the measurement itself |
| `컷 사이 검정 끼임` (black between cuts) | One or two unintended black frames between two shots | A defect in any format |
| `끝이 뚝 끊김` (abrupt end) | The sound is cut off at the end | A defect in any format |
| `깜빡임` (flashes) | Flashes, counted | A photosensitivity matter, which does not depend on the format |
| `소리` (sound) | A video with no audio track, or with a silent one, fails | A finished video with no sound is treated as a defect in any format |

## How the file is read

- `score` judges with `spec` (the frame must be 9:16, at least `spec.width` wide, with even sizes; `spec.fps` is not judged), `first_frame`, `first_sound_max`, `frozen_max`, `calm_max`, `end_hold`, `loudness`, `true_peak_max` and `cut_pair_min_gap`, and reads `length` to decide which of them apply. `reading_speed_max`, `contrast_min`, `sync_tolerance_frames` and the fps of `spec` are the defaults of other commands (the caption check of the editing skill, `contrast`, `sync`) gathered in one place for reference (`score` shows `reading_speed_max` only as a reference row, `읽기 속도 가늠`). To change the standard of one of those commands, give the option to that command.
- `bbox` and `still` read `safe_zone`.
- A channel with its own standards copies a profile, edits the copy and passes it with `score --baseline FILE`. `--baseline` wins over `--profile`. A file whose `universal` holds none of the standards `score` reads is refused (exit code 2) rather than scored as "0 fails".
- The values marked `기본값` are starting points. Once references are measured, their values are the standard, and the report says so.

## Adding a value to `landscape` or `square`

Add a value only with a basis that can be named: a published standard, or the documented requirement of the platform the video goes to. Write the basis into the item's `source`. A value that merely feels right stays out; the item stays "no standard" and the scorecard says so.
