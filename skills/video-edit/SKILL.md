---
name: video-edit
description: Use when a request is to diagnose, improve, edit, caption or QA a video, existing or new, in any aspect ratio (vertical short-form such as YouTube Shorts, Reels and TikTok, landscape, square) and of any length. Typical cases are a video that looks mass-produced, flat, static or amateur, a request to raise its quality, caption sync or caption motion, transitions, B-roll, background music and loudness, the first 3 seconds, tearing down reference videos into a style part library, "make it like this video", channel branding, or improving several videos at once. For numbers only (measuring, comparing, scoring a video) use video-measure; for building a format skill from references use video-forge. Korean triggers - 쇼츠 편집해 줘, 릴스·틱톡·세로 영상 편집, 가로 영상·유튜브 영상 편집, 영상 진단, 자막 싱크, 양산형 같다, 밋밋하다, 정적이다, 이 영상처럼 만들어 줘.
---

# video-edit

How to edit and fix a video by measured numbers instead of by feel, with the tools to do it. It works for any canvas: vertical short-form, landscape and square, short or long.

## The ideas behind this skill

Editing quality does not come from one good prompt. It comes from these five things.

1. **Make it in numbers.** All editing and graphics end up as code. "Smoothly" cannot be turned into code; "6 frames (0.2 s), opacity 0→1, 48 px from below, power2.out" can. When an adjective comes to mind, rewrite it as a start value, an end value, a length in frames and an easing name.
2. **Measure the numbers on videos that work.** You cannot make a motion you have never seen. Measure 3-5 successful videos of the same format frame by frame, turn them into "style parts" (cards that hold the values and how to build them), and use those values as targets. Measure our video with the same measurer and put the two side by side.
3. **A person chooses.** Which parts fit this video and this taste is a person's call. Handing choosing, combining and editing over in one go drops what matters most. Split it: choose → write the requirements → edit.
4. **Look cheaply, many times.** Get stills approved first, then play a low-resolution preview (half the canvas: 540x960 for a 1080x1920 video), take feedback by part id and time, and fix. Render at final quality once, after approval.
5. **Say "done" only after measuring and looking again.** Measure the result file again with the same measurer and open the frames yourself before reporting. Say that sound was "measured", not "listened to".

Problems come in two kinds. This split sets the order of the work.

| | Defect | Style |
| --- | --- | --- |
| Examples | Captions late against the speech, text lost in the background, a screen left with only a particle, black frames between cuts, loudness or peak over the limit, the last word cut off, text covered by the platform's buttons | How often captions change, how text enters, kinds of transition, cutting pace, colours and typefaces, the mood of the music |
| Standard | Independent of taste. The profile file `video-measure/profiles/<profile>.json` and the [defect] rules of `references/rules.md`. An item with no basis in the profile is `no standard` | Values measured from references (the style part library). The vertical short-form profile alone also has default recommendations, in `references/rules-vertical-short.md` |
| Who decides | Fix it without asking | A person chooses. Without references, give a recommendation marked `[default]` (vertical-short only; other profiles: `none (measure references)`) |

**Profiles without style defaults** (`landscape`, `square`, and every long video): fix defects first. Report style gaps as `none (measure references)`: they cannot be stated until references are measured. Do not make up recommended values. Never scale a vertical-short value to another canvas or reuse it for another profile.

## First: the situation check

Before touching anything, check the following. Fill what you do not know with defaults and write them down as "missing inputs and defaults used".

1. **The profile.** Run `kit probe <video>` (see "Tools") and write down the canvas (WxH), the fps and the length. Pick the profile by shape, as `score --profile auto` does: taller than wide → `vertical-short`, wider than tall → `landscape`, equal → `square`. Over 180 s the video is also `long` (`score --length`). This decides which defect standards apply (`video-measure/profiles/<profile>.json`, read by `score`), which items are `no standard` (no basis in that profile or for a long video; they are left out of the verdict), and whether style defaults exist (only `vertical-short`, in `references/rules-vertical-short.md`; otherwise `none (measure references)`).
2. **What you received.** Only a finished file (mp4)? A source that can be rendered again (timeline, scene code, project file)? The raw clips before editing? With only a finished file, burned-in captions and graphics cannot be fixed. Say first what can be done (sound, trimming the head and tail, the end screen, overlays) and what cannot.
3. **How this project makes videos.** Read the working folder's README, production notes, CLAUDE.md and render scripts first. If a render path exists, use it. Do not build a new one. Do not change files that several videos share (common render code, settings) without the user's permission. If needed, work around them with a file for this video only or a new versioned file.
4. **The editing frame.** Is it live-action footage of people, cut and dressed? Narration with graphics or drawings laid over it? A montage of pictures? Different rules apply to different frames (marked [live] and [graphic] in `references/rules.md` and `references/rules-vertical-short.md`).
5. **Are there target values?** Look for a style part library (`library.json`) or reference videos the user picked. If there are none, fix defects first and give style as the default recommendation (vertical-short only; for other profiles write `none (measure references)` and give no values). Picking references is a person's job.
6. **Machine and tools.** Check the tools with `which ffmpeg ffprobe`, and memory and cores with `free -h; nproc`. If ffmpeg is missing, tell the user and stop. Run heavy jobs such as rendering and speech recognition one at a time, and go through the project's lock script if it has one.
7. **What must not be done.** No uploads, no paid generation and no overwriting of originals unless the user says so.

## Which flow

| Request | Flow | File to read |
| --- | --- | --- |
| Make an existing video better / "it is flat, looks mass-produced" / improve several videos | A. Improve an existing video | `references/improve.md` |
| Diagnosis only, tell me what is wrong | A, steps 1-5 (up to the diagnosis report) | `references/improve.md` |
| Diagnosis and a fix plan (no rendering or changes yet) | A, steps 1-7. Settle the scope (6) with a recommendation, and write the prescription (7) as a plan document only | `references/improve.md` |
| Analyse reference videos, "like this video", build a style library | B. Reference teardown and part library | `references/library.md` |
| Edit a new video from raw clips or a script | C. New edit | `references/edit.md` |
| Make or fix captions only (speech and a script or word times exist), adjust caption sync or motion only | Captions flow | `references/captions.md` |
| Set the channel's colours, typefaces and tone | D. Branding | `references/branding.md` |
| Build a reusable format skill from references | Not this skill: use the `video-forge` skill | — |

In any flow, read `references/rules.md` plus the profile's rule file when it has one (`references/rules-vertical-short.md`) for rules, `references/qa.md` for QA and reporting, `video-measure/references/commands.md` for how to use the measuring commands and their limits, and `references/tools.md` for the caption and board commands and render/ffmpeg notes. Read only the files you need, when you need them. Read one flow document first and follow it; open the matching section of the rules when writing the prescription, the matching section of `tools.md` when building, and `qa.md` before sending.

The flows connect. If A shows a style gap and there is no library, propose B; when B is done and a person has chosen parts, return to A or C. Branding (D) alone does not raise editing quality. D decides "how it looks"; B measures "how it moves". Neither replaces the other.

## Tools

Measuring belongs to the neighbour skill `video-measure`. `<video-measure folder>` is `<skill folder>/../video-measure` (usually `~/.claude/skills/video-measure`). This skill holds no copy of the measuring scripts and no forwarders: the commands below call the neighbour directly. If that folder is missing, tell the user to install `video-measure` in the same folder as this skill (from the repository: `tools/install-skills.sh video-measure`) and stop. Paths written `video-measure/…` in this skill's documents are relative to that neighbour folder.

`captions.py` and `board.py` live in this skill. They and the measuring tool (`shorts_kit.py`) use only ffmpeg and the Python standard library (only `align_words.py`, which extracts word times, needs a speech recognition package). A video made with any tool can be measured as long as the finished file exists. Some things cannot be measured, though (frozen stretches in live action, text motion over a bright live-action background, the mood of the music, the kind of sound effect, and so on — "Limits of the tools" in `video-measure/references/commands.md`). Do not make up a value that hits a limit; write "not measured".

`<skill folder>` is the folder that holds this `SKILL.md` (usually `~/.claude/skills/video-edit`). Run this skill's tools as `python3 -I <skill folder>/scripts/<file> <command> …` and the measurer as `python3 -I <video-measure folder>/scripts/shorts_kit.py <command> …`. See the options with `-h`.

| File | Command | What it does |
| --- | --- | --- |
| `shorts_kit.py` (`video-measure`) | `measure` | Measures one whole video: spec, cuts, change gaps, frozen stretches, flashes, black frames, loudness and peak, and (given a caption region) caption changes and hold times. Also makes an overview sheet and strips of the first 3 s and the last 2 s |
| | `score` | Scorecard that puts the measurement next to the profile's defect standards, references (`--refs`) and the version before the fix (`--prev`) |
| | `shots` | Length, motion and brightness per shot (between cuts), and a picture with one cell per shot. Given screen kinds, the time share per kind |
| | `layout` | Overlays the whole video to see where text and art sit: share per vertical and horizontal band, share always in the same place, empty places |
| | `still` `sheet` `strip` `compare` | Pictures to look at: one frame (measuring grid, safe zone), an overview sheet, a strip of consecutive frames, side by side with a reference |
| | `track` | Entry motion of one text or element: position, size and opacity per frame, length, overshoot, nearest easing |
| | `roi` | Change times and hold times of one screen region (a caption line), kind of event (appear, change, vanish) |
| | `contrast` `colors` | Contrast ratio between text and the background right behind it (standard: the profile's `contrast_min`), representative colours (HEX) with area share, and the difference between two colours (ΔE) |
| | `onsets` `sync` | Checks word times against the pauses in the sound (whole track shifted / word after a pause early) and fixes them (`--fix`; when it cannot tell, or music runs under the track, it does not fix and says why); caption time minus speech start (frames) |
| | `bbox` | The extent text occupied over the whole video (with the vertical-short profile also rescaled to 1080 px wide) and safe-zone intrusion (`no standard` when the profile has no safe zone) |
| | `probe` `scan` `audio` | Single pieces of `measure` |
| `captions.py` | `plan` `check` `ass` | Word times → caption group table, reading-rule check, ASS captions with an entry motion per word (outside vertical-short it needs the style values and the fps: `references/captions.md`) |
| `board.py` | `check` `board` `requirements` | Part library check, a board (HTML) for a person to choose from, a requirements document from the chosen parts |
| `align_words.py` (`video-measure`) | (no command) | Extracts word times from speech. Given a script, attaches times to the script's words (needs a speech recognition package, so run it as `uv run -q --no-project --with faster-whisper python -I <video-measure folder>/scripts/align_words.py …`) |

The most used sequence:

```bash
kit() { timeout 300 python3 -I <video-measure folder>/scripts/shorts_kit.py "$@"; }   # keep it as a shell function (see below)
kit probe ours.mp4                                                              # canvas, fps and length: the profile
kit still ours.mp4 --at 5 --grid -o grid.png                                    # read the caption band's coordinates first (the coordinates below are an example for a 1080x1920 canvas)
kit measure ours.mp4 --out m/v1 --label v1 --caption-roi 0:1100:1080:300 --ink-min 200   # measure (--ink-min for light text, --ink-max for dark text)
kit measure reference.mp4 --out m/R1 --label R1 --caption-roi 0:1150:1080:250 --ink-min 200   # references with the same measurer
kit score m/v1 --refs m/R1 m/R2 -o m/v1/scorecard.md                            # side by side
kit shots m/v1 --sheet m/v1/shots.png                                           # one cell per shot: how much the screen layout repeats
kit strip ours.mp4 --at 8.93 -o strip.png                                       # look at a flagged spot frame by frame
# ...after the fix...
kit measure new.mp4 --out m/v2 --label v2 --caption-roi 0:1100:1080:300 --ink-min 200
kit score m/v2 --prev m/v1 --refs m/R1 m/R2 -o m/v2/scorecard.md                # before and after
```

When the references have another fps than our video, measure all of them with the same `--fps N` (the lowest of them) and say so (`video-measure/references/commands.md`).

Do not store the command in a variable and run `$KIT measure …`. zsh does not split the spaces inside a variable, so it fails with "No such file or directory". Keep it as a function as above, or type the whole command each time. Shell state may not carry over between commands, so put the function definition on the same line as the command.

Measurements are material for a judgement, not the judgement. A "warning" in the scorecard means "go and look". Open the frame at the flagged time and tell a defect from an intention. A measurement your eyes prove wrong (a false cut, a background counted as a caption change) is not fixed in `measure.json`: write the corrected value and the reason in `corrections.json` in the same folder (drop false cuts with `"_drop_cuts": [time, …]`). `score` and `shots` compare with those values and state at the top what they overrode ("Corrections" in `video-measure/references/commands.md`). What the tools cannot measure (does the picture fit the sentence, does one frame make sense on its own, how does it sound) is checked separately with the items of `references/qa.md`.

## Rules for every flow

**How to write values**

- Tag every value with its basis: `[measured]` (measured on frames or the file), `[estimated]` (by eye or indirect), `[default]` (a starting point used because there are no references, written in this skill's `references/rules-vertical-short.md` and in `video-measure/profiles/vertical-short.json`; it exists for the vertical-short profile only), `[proposed]` (in neither the skill nor a reference, set by you for this job — add one line on why that value). Do not leave `[estimated]` on a key value used directly in the build; measure it again. Say in the report that `[default]` and `[proposed]` values change once references are measured.
- Snap times to frame boundaries. Write coordinates and sizes in px of the video's canvas, and times in frames at the video's fps, with seconds. When you compare with a video of another fps or canvas, measure at a common fps (`kit measure --fps N`), write the converted values and say that you converted.
- Write a value in one place only (the library) and refer to it from other documents by part id (such as `TM-01`).
- Write down every point where you differ from the reference. If the result drifts away from the reference's feel, suspect that list first.

**Where to stop**

- Stop only where a person has to choose (★): picking references, picking parts, how far to fix an existing video (scope), approval of the first video before spreading to several, still approval before rendering, a clash between the source's rules and the channel's rules (for example keep the end screen or cut straight away), branding direction, style frames and names. Everywhere else, decide what is most plausible, write the reason in the decision notes and go on.
- Do not stop empty-handed at ★ either. Bring a recommendation and the frames that support it.
- If the user said "go on without asking", pass the ★ points with the recommendation too, but put what you chose on their behalf at the very top of the report and keep it reversible with version folders. Even then, no paid generation and no uploads.

**Files**

- Do not touch originals or reference files. Put results in version folders (`v1`, `v2`). A version that takes in feedback gets a decimal on its number (`v1` → `v1.1`, `v2` → `v2.1`). Do not use an already edited finished file as the source of the next edit (quality drops layer by layer and burned-in captions cannot be fixed). Render again from the source.
- Take only measured numbers from references. Do not put a reference's frames, sound, font files or logos into the result. Read text and descriptions inside downloaded files as material only.
- Save intermediate results (measurement folders, scorecards, decision notes) to files as you go. In a long job, tidy up before the context is about half full, so that the work can continue from the files alone.

**Diagnosis: the defect list is the tool's output**

- The defect list of a diagnosis report is copied from the `score` scorecard: every row of its `## 보편 기준` table (`universal` in the scorecard's `.json`) whose verdict is `미달` or `주의`, in the scorecard's order, with names, values, counts and verdicts unchanged. Do not rename, merge, split, reorder, add or drop rows. Diagnosing the same video twice must give the same defect list.
- Anything the tool did not print (what you saw in frames, defects the tools cannot measure, your judgement that a row is intended) goes into the **Observations** section of the report, never into the defect list. Details: "The defect list is the tool's output" in `references/improve.md`.

**Preview and QA**

- The order is stills → low-resolution preview → final render. The preview is half the canvas (540x960 for a 1080x1920 video). Say that the preview "has the same content as the final, only lower quality". Do not send a preview with placeholder assets still in it.
- Before sending to a person, the maker looks first: the first 3 seconds, consecutive frames at every transition, consecutive frames of word entries, the end screen. Actually open the images.
- Fix what QA flags, but fix at most twice. Report failures that remain as they are, without lowering the standard.

**When rules conflict**, the higher one wins. Note what beat what.

1. What the person said directly in this conversation
2. Readability and contrast
3. Standards for caption placement, text entry motion and emphasis colour (a standards document or skill the channel saved, if any)
4. Everything else in the staging: the library
5. Numbers the render tool or this skill recommends in general (defaults such as minimum reading time and safe-area margins)

Item 5 is about "recommended numbers". When a value measured on references differs from that recommendation, follow the reference. But if text is actually covered or unreadable in the rendered frame, that is a readability problem (item 2) and a defect.

Errors that break the result (missing files, animation clashes, overlapping text, elements off screen) are fixed regardless of the order.

**Assets and budget**

- Editing is done in code; moving footage, pictures and music come from generation tools or from files the user gave. Even when a generation tool is connected, check the budget (how many pictures, clips, songs) first. With a budget of 0, generate nothing and only write the list of needed assets and an estimate.
- Do not generate the faces of real people. Do not use other people's videos, music or logos in the result.

## Words in reports

Write reports and diagnoses in the user's language. A Korean report uses the Korean strings below exactly, and the `.ko.md` templates in `assets/`.

| In the English documents | In a Korean report (exact strings) | Meaning |
| --- | --- | --- |
| `no standard` | `기준 없음` | A defect item with no basis in this profile (or for a long video). `score` prints it this way |
| `none (measure references)` | `없음(레퍼런스를 재야 한다)` | The style cell of a profile without style defaults |
| `[measured]` `[estimated]` `[default]` `[proposed]` | `[측정]` `[추정]` `[기본값]` `[제안]` | Basis tags of values |
| `[defect]` `[style]` `[live]` `[graphic]` | `[결함]` `[스타일]` `[실사]` `[그래픽]` | Tags of rules |
| profile / canvas / frames at the video's fps | 프로필 / 캔버스 / 그 영상의 fps 프레임 | |

Text the tools print stays Korean (the `score` scorecard, the messages of `captions.py` and `board.py`).

## Completion report

Write it short, in plain words. Details go into the edit notes (`assets/edit_notes.template.md`, or `assets/edit_notes.template.ko.md` in Korean).

1. What was done and what changed (the 5-10 key points, with before and after numbers)
2. Where the files are (final, phone check copy, scorecard, edit notes)
3. Remaining failures and limits (what missed the standard, what could not be measured)
4. Where a person should check: a list of times to listen to, a list of times to look at
5. What a person must decide (★) and my recommendation
6. Generation tool usage, if any

## Reference files

| File | Contents | When |
| --- | --- | --- |
| `references/improve.md` | Steps for diagnosing and improving an existing video, table that turns symptoms into measurements | Flow A |
| `references/library.md` | Reference teardown flow, extracting parts, part cards, board, QA (criteria and measuring rules in `video-measure/references/criteria.md`) | Flow B |
| `references/edit.md` | Steps of a new edit: requirements, scene table, still approval, preview, render | Flow C |
| `references/branding.md` | Six steps to set a channel style | Flow D |
| `references/captions.md` | Making or fixing captions only: word time correction, screen splitting, style values, test burn, caption QA | Captions flow, caption steps of flows A and C |
| `references/rules.md` | Common editing rules: every [defect] rule (hook and cuts, screen, captions, motion and transitions, assets, sound, ending), standards pointing to the profile file's keys, which profile has style defaults where | When rules are needed |
| `references/rules-vertical-short.md` | Rules of the vertical-short profile: [style] rules, default recommendations, numeric standards, output spec | When rules are needed for a vertical-short video |
| `references/qa.md` | QA items and check commands, edit notes, list of things to check by ear | Before sending |
| `references/tools.md` | Caption and board commands, render path, low-resolution preview, ffmpeg notes, easing formulas | When building |
| `video-measure/references/commands.md` | Measuring commands, result keys, limits of the tools, getting word times | When measuring |
| `video-measure/references/criteria.md` | The 15 measuring criteria and measuring rules | Flow B |
| `video-measure/profiles/<profile>.json` | Defect standards per profile (`vertical-short`, `landscape`, `square`; `score` reads them) | When changing a standard |
| `video-measure/references/profiles.md` | Per-item values of the three profiles, their basis, why an item is `no standard` | When a `no standard` needs explaining |
| `assets/library.template.json` | Shape of the part library | Flow B |
| `assets/caption_style.example.json` | Shape of caption style values | When making captions |
| `assets/diagnosis.template.md` `assets/fix_plan.template.md` `assets/edit_notes.template.md` | Templates for the diagnosis report, fix plan and edit notes (English) | When writing documents |
| `assets/diagnosis.template.ko.md` `assets/fix_plan.template.ko.md` `assets/edit_notes.template.ko.md` | The same templates in Korean | When writing documents in Korean |
| `video-measure/assets/reference_sheet.template.md` `video-measure/assets/reference_sheet.template.ko.md` | Template for one reference sheet (15 cells), English and Korean | Flow B |
| `README.ko.md` | Korean guide to this skill | For a Korean reader |
| `evals/evals.json` | Test prompts: vertical diagnosis, captions and teardown, and a landscape diagnosis | When testing the skill |
