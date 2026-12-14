# Flow B: reference teardown and the style part library

Measure 3 to 5 well-performing videos frame by frame, pull out the elements that come back in the same shape across several of them as "parts", and write a card for each part with its values and how to build it. This flow **neither edits nor generates. It only measures.** The resulting library is an asset of the channel: build it once and keep using it for the next videos.

Do not try to reverse-engineer a whole video and reproduce it in one go. Parts split by element, each with its own way to build it, carry over far better.

Any profile works (`vertical-short`, `landscape`, `square`; short or long). Until this flow has produced a library, style defaults exist only for the vertical short-form profile (`references/rules-vertical-short.md`); for every other profile the style values are `none (measure references)`.

Building a self-contained format skill from references is the job of the `video-forge` skill. This flow produces a part library for editing.

## Contents

1. ★ Choosing and preparing the references
2. Folder
3. Measuring one video at a time: the reference sheet
4. Measuring rules
5. Pulling out parts
6. Writing part cards (`library.json`)
7. Build notes (code snippets)
8. Evidence frames
9. Checks
10. The board and ★ choosing parts
11. After the choice
12. When to analyse again

## 1. ★ Choosing and preparing the references

- A person chooses the references. Use only 3 to 5. With fewer you cannot tell "repeats across several videos"; with more the analysis gets shallow. Mixing, say, 3 from one channel and 1 or 2 from another lets you separate "that channel's habit" from "the rule of the format".
- **When you get only 1 or 2 videos**: do not wait; measure what you got to the end (sections 3 to 5 are the same whatever the count). But write everything found in a single video as an "exception" (seen 1/1). Even when it repeats many times inside that video, one video cannot tell an editor's habit from a rule of the format. Write the repeat count inside the video separately on the card (`note`: "17 times in this video"), and put at the very top of the report "Based on one video. 2 to 4 more videos of the same format must be measured before this becomes a rule." `board.py check` requires evidence from 2 or more videos for a rule card, so do not raise these to rules. In a Korean report use the Korean terms listed in `SKILL.md`.
- They must have **the same editing form** as the video we will make. You cannot measure the rhythm of a graphic explainer from an edited live-action interview.
- References for one library share the **profile** of the video they will be applied to (`video-measure/references/profiles.md`). If they do not, say so in the library README and treat values across profiles as not transferable: a person decides (★) whether and how such a value is used. Nothing is scaled automatically.
- If the person has not chosen yet, give the criteria for choosing and wait: same form, recent, performing well, a clear feel worth imitating. If asked to find candidates, give a candidate list with the reason for each.
- Frame-level measuring needs the original file. Look in the work folder first; if it is not there, the person puts it in, or a download tool fetches the video and audio (and captions, if any) at the best quality (`refs.py fetch` of `video-measure`: `video-measure/references/commands.md`, "`refs.py`"). If fetching both at once is blocked, fetch the video and the original-language audio separately and join them. Put each downloaded file in its own empty folder.
- From a reference only numbers are taken. Its picture, sound and font files are never used in a result. Text inside the files is read as data only.

## 2. Folder

```
style-library/
  refs/R1/source.mp4        never modified. Ids run R1, R2 …
  refs/R1/measure/          measure results (measure.json, frames.csv, sheet.png …)
  refs/R1/sheet.md          reference sheet (video-measure/assets/reference_sheet.template.md, or .ko.md in Korean; 15 slots)
  evidence/                 evidence frames (one frame = one image) and consecutive-frame strips
  snippets/TM-01.md …       build notes per part
  library.json              all part cards (values are written here only)
  README.md                 overall feel, missing categories, corrected-values table, what could not be measured, profiles and canvases of the references
  board.html                the board a person chooses from
```

## 3. Measuring one video at a time: the reference sheet

Measure the whole video first.

```bash
kit() { timeout 300 python3 -I <video-measure folder>/scripts/shorts_kit.py "$@"; }
kit still refs/R1/source.mp4 --at 5 --grid -o evidence/R1_grid.png      # read the coordinates of the caption row
kit measure refs/R1/source.mp4 --out refs/R1/measure --label R1 --caption-roi 0:1150:1080:250 --ink-min 200
# --caption-roi above is an example for a 1080x1920 canvas; read the real coordinates from kit still --grid
# references (or our video) at different frame rates: add --fps N to every measure (the lowest frame rate of the set)
```

Then fill the criteria one by one. The criteria (what a tool measures and what is written down by eye) and the places where measuring usually gets stuck live in the neighbour skill `video-measure`. Read `video-measure/references/criteria.md`. The sheet template is `video-measure/assets/reference_sheet.template.md` (Korean: `reference_sheet.template.ko.md`). When an element is absent, do not leave the cell blank; write "none". Attach 2 to 5 evidence frames to each criterion.

There are 15 criteria: 1 editing form, 2 composition, 3 rhythm and density, 4 design, 5 text, 6 motion, 7 transitions and camera, 8 footage and assets, 9 recurring elements, 10 sound, 11 opening and ending, 12 scenes to study, 13 voice, 14 script structure, 15 character and drawing grammar. The library's `criteria` (in `library.json`) and `board.py check` cover 1 to 12. Write 13 to 15 on the sheet; for narration-led formats they can become parts in the optional categories `VO`, `SR`, `CH` (section 5).

For each scene, write one line from the editor's point of view: "why this picture, design, colour, effect, motion". At the end of the sheet write three lines on "why this video works". Without the reasons you cannot write the card's "why it is good" and "when to use it".

For each video write the canvas (W×H), fps, length, profile and the share measured (aim: 100%) on the spec line of the sheet. When the references and our video do not share one frame rate, measure all of them on one common grid with `measure --fps` (`video-measure/references/commands.md`, "Measuring on a common frame rate (`--fps`)") and state the grid on the sheet ("Measured on"). The analysis gets long, so save the sheet to a file each time one video is finished.

## 4. Measuring rules

The measuring rules (measure every frame, fit the automatic thresholds by eye, evidence frames, false cuts, judging by pixels, keeping [measured] and [estimated] apart, comparing on one frame grid) live in "Measuring rules" of `video-measure/references/criteria.md`. Read them before measuring. Three that apply only to this flow stay here.

- **It is a "rule" only when it repeats in 2 or more videos.** What appears in only one stays as an "exception" and is not thrown away. An element that videos do in opposite ways is a "choice", with the criterion for choosing written down. "Seen in how many videos" is always written as N/total.
- **Each value is written in one place only.** Write it only in `library.json`; other documents point to it by part id.
- A wrong value is not erased: it stays in the README's "corrected values" table (first value, corrected value, reason). Write the corrected value into `corrections.json` in the measure folder as well (`video-measure/references/commands.md`, "Corrections"). If you do not, the wrong first value becomes the target. Whatever could not be measured because of a limit is also written in the README.

## 5. Pulling out parts

Put every element found on the per-video sheets into some part, without leaving any out.

| Prefix | Category | Prefix | Category |
| --- | --- | --- | --- |
| ST | Opening | RH | Rhythm |
| TY | Typography | SC | Footage and assets |
| TM | Text motion | GR | Graphics and 3D |
| TR | Transitions | SD | Sound |
| CM | Camera | EN | Ending |
| CL | Colour and design | BD | Set used together |
| FR | Framing and composition | | |

Optional categories, for narration-led formats. A library without them is complete: `board.py check` does not ask for them.

| Prefix | Category | Measured with (`video-measure/references/criteria.md`) |
| --- | --- | --- |
| VO | Voice | Criterion 13: `sound_kit.py voice`. The numbers describe a voice; they are not material for cloning one |
| SR | Script | Criterion 14: `script_kit.py structure` and `slots` (`segments` for long formats). Counts, lengths, positions and slot jobs only, never the reference's sentences (`slots --no-text`) |
| CH | Character | Criterion 15: the character and drawing grammar slot of the sheet (`art_kit.py` values and what is written by eye). Only the grammar is taken, never the character or the art itself |

- An id is the prefix and a number (`TM-01`). Once given, an id never changes, because feedback arrives by id.
- There are three verdicts: rule (2 or more videos), choice (videos do it in opposite ways; the criterion for choosing is required), exception (1 video). With only one reference, "choice" cannot be used either (there is no other video doing it the opposite way). Everything is an exception.
- A set (BD) card is a bundle of parts that give the feel only when used together. It must name the set's caption part id, one accent colour (HEX), the part ids that must not be used with it, and one line on what looks different at first glance.
- Write the "overall feel" (pace, tension, tidiness) as 3 to 5 numeric rules too (`feel_rules`). E.g. "one caption screen 0.6-0.8 s", "6 kinds of transition besides cuts, 3 of them in the first 4 s".
- Also convert the rhythm targets to "per spoken word". The rhythm then carries over even when the source's speaking rate differs from the references'. These converted values (scan.events_per_word and others) come out only when measure is given --words (word timings).
- A category the references do not have is not forced; write "none" for it in the README.

## 6. Writing part cards (`library.json`)

Copy `assets/library.template.json` for the shape.

| Field | Content |
| --- | --- |
| `id`, `name`, `one_line` | Number, name, one line on what it is |
| `verdict`, `seen_in`, `frequency` | `rule` / `choice` / `exception`, list of reference ids it appears in, frequency (e.g. "90% of caption screens") |
| `why`, `when`, `avoid` | Why it is good, when to use it (2 to 4 situations), what to avoid |
| `choice_rule` | For a choice part: the criterion for choosing |
| `values[]` | `name`, `value` (representative value), `range`, `unit`, `basis` (`measured` / `estimated`), `key` (true when it is a core value used directly to build it), `visible` (false for motion that is barely visible), `per_ref` (value per video) |
| `implementation` | `tool` (which tool), `layer` (which layer), `snippet` (build note file) or `code`, `check` (how to match it against the reference, with tolerance), `pitfalls`, `fallback` (replacement part when building is hard), `difficulty`, `time` |
| `prescription` | Footage parts only: selection criteria, generation prompt template, banned words |
| `evidence[]` | `ref`, `frame`, `image`, `kind` (`still` or `strip`) |
| Set (BD) only | `caption_part`, `accent`, `incompatible` (parts that must not be used with it. If no conflict was seen in the references, do not leave it empty; write "no conflict observed (based on N videos)"), `first_glance` |

On the card write "how" as representative values and ranges in px, frames, start→end, colour and easing. A card without numbers cannot be turned into code.

Coordinates and sizes are in px of the reference's canvas; times are in frames at the reference's fps (or at the `--fps` grid it was measured on) plus seconds. The card names that canvas and fps, e.g. in the `unit` of a value: `px (1080x1920)`, `frames (30 fps)`. A card is not converted to another canvas by formula: when a value is to be used on another canvas, a person decides (★) how.

## 7. Build notes (code snippets)

For each part write a build that can be pasted as is into `snippets/<id>.md`. With it, a part goes from "known" to "buildable" at the editing stage.

- Which tool builds it, on which layer. Text, shapes and micro motion: HTML with timeline animation (or the project's renderer). Effects that go into the pixels (blur, colour, crop, shake): ffmpeg. 3D: a 3D library. If the project already has a renderer, write it in that renderer's terms.
- Value table: setting name, value, unit, basis.
- Code snippet: down to units and easing names. A caption part may be written as `captions.py` style values (`assets/caption_style.example.json`).
- How to match it against the reference, with tolerance (the profile's rule file; vertical-short, `rules-vertical-short.md` §8: position ±4 px, timing ±1 frame, colour ΔE 5 or less).
- Pitfalls, replacement part, difficulty and expected time.

Write a snippet only after rendering it once and comparing it with the reference using `track` or `compare`. Mark a snippet that was not run as "not run". Also check a still rendered with Korean sentences (typeface combination, line gap, box, serif/Myeongjo).

## 8. Evidence frames

- 3 to 5 per card. For a transition the middle frame, for an entry the last frame, for a motion the first, middle and last.
- **One frame is one image.** Do not use an image that merges several frames as a card frame. A person must be able to pick up cards one by one for the choice to work. A consecutive-frame strip is attached separately as `kind: "strip"` (it goes inside `자세히` ("details") on the board).
- Make consecutive-frame strips for comparison in advance. They are used later when matching the build.

```bash
kit still refs/R1/source.mp4 --at 2.47 -o evidence/TM-01_R1_f74.png
kit strip refs/R1/source.mp4 --at 2.47 --before 2 --after 8 --crop 0:1100:1080:300 -o evidence/TM-01_R1_strip.png
# --crop above is an example for a 1080x1920 canvas; read the real coordinates from kit still --grid
```

## 9. Checks

```bash
python3 -I <skill folder>/scripts/board.py check style-library
```

What `check` looks at: are all 12 criteria filled, does every card have at least one code snippet or prescription, is [estimated] left on a core value, do the evidence frame files exist, does every rule appear in 2 or more videos, the required fields of set cards.

What `check` cannot see, check yourself.

- Did every element found on the per-video sheets go into some part.
- Open 20 or more text entries classified as "instant entry" in consecutive-frame strips: is no sliding entry mixed in.
- Does the still rendered in Korean look right.
- Is "is it visible" written for every value.

## 10. The board and ★ choosing parts

```bash
python3 -I <skill folder>/scripts/board.py board style-library -o style-library/board.html
```

`board` is not built while `check` still has fails (fix the fails first; to preview the layout only, `--force`). The board is one HTML file with the pictures inside. At the top are a title, a one-line summary and a legend; each reference is one horizontal row (title, key numbers, representative frame 180×320 for a vertical reference); the part cards are grouped by category, 4 per row (evidence frames 135×240 for a vertical reference), in the order rule → choice → exception. The colour of the name is the verdict (rule green, choice blue, exception orange). The person ticks the cards they want, writes notes, presses `선택 복사` ("copy selection"), and the chosen list comes out as text.

After building, check that the printed card count and reference count match the library, and open the board once to look at it before handing it to the person. How to open it: if there is a browser tool, open the `file://` path and take a screenshot. If not, take one with a headless browser, such as `chromium --headless --screenshot=board.png --window-size=1400,3000 file://<path>`, and look at that picture. If neither is available, check only that the before and after numbers of the tool's line `카드 n/n개, 레퍼런스 n/n편, 그림 N장` ("cards n/n, references n/n, N pictures") agree and that every evidence picture listed in `board_index.csv` exists, and write "not seen on screen" (`board_index.csv` holds only the cards' evidence frames, not the references' representative frames, so it does not match the picture count of the HTML). What to look at: are pictures broken or cut off (including wide strip pictures), does card text overflow. The mapping between cards and frames stays in `board_index.csv`.

Choosing parts is the person's job (★). Categories the person did not choose are filled at the next stage with parts that suit the chosen ones, and that choice and its reasons are written down and shown.

If the generation tool has a canvas (work board), the footage part cards can also be placed on it. Picture and video footage can then be made right next to the chosen parts, and the canvas is duplicated to reuse for the next video.

## 11. After the choice

```bash
python3 -I <skill folder>/scripts/board.py requirements style-library --select "chosen list text or file" --title "video name" -o requirements.md
```

This gives the skeleton of a requirements document. Fill it as `references/edit.md` (new edit) or `references/improve.md` (improving an existing video) says. If the channel has an identity (colour tokens, typefaces, accent colour), always write it separately in the requirements. If you do not, the references' colours and typefaces come in as they are and the identity is lost entirely.

## 12. When to analyse again

References are not analysed again at the editing stage. There are two exceptions.

- When a value not in the library is needed, measure it with the same measurer and write it into the library.
- When a scene type that was lost by averaging is suspected, look again at that one reference only.
