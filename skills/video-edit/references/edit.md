# Flow C: new edit

This flow edits one video from scratch out of source clips or a script and narration. Read the chosen parts and the requirements, carry the work from start to finish, and stop only once: "stills approved before rendering".

Every requirements document, scene table and caption table in this flow states the canvas (WxH) and the fps it was made for. Coordinates are px of that canvas; times are frames at that fps (plus seconds). Rules are "`rules.md` (common defect rules) + the profile's rule file, if there is one" (`rules-vertical-short.md` for vertical short-form).

## Contents

1. What to check before you start
2. The requirements document
3. Word times and the caption table
4. The scene table
5. Assets
6. Sound
7. ★ Stills approved before rendering
8. Low-resolution preview and feedback
9. Final render and what to keep
10. When there is no library

## 1. What to check before you start

- **Source**: resolution, frame rate (is it constant?), language, length, speech rate (words per second). Measure them with `kit probe` and the word times. Do not use an already edited video as the source.
- **Canvas and profile**: the canvas (WxH) and fps of the video you will make. Take them from the project's render path or the request, and the source's from `kit probe`; never assume 1080x1920 or 30 fps. The shape of the canvas decides the profile (`SKILL.md`, "Before you start"), and with it which defect standards apply and whether style defaults exist.
- **Quality ceiling**: fitting a source into a canvas of a different shape already enlarges it (example: filling a 1080x1920 canvas from the middle of a 1920x1080 source is 1.78x). That factor times any directed zoom must stay within what the source pixels can hold. Decide beforehand which framings can be made inside that limit.
- **Edit frame** and the directions to mix in. If the speech rate differs from the reference, convert the rhythm target to "per spoken word". If the reference's fps differs from this video's, compare rhythm on a common grid (`kit measure --fps`, "Measuring on a common frame rate (`--fps`)" in `video-measure/references/commands.md`) and say that you converted.
- **Library and identity**: the parts and notes the person chose, the channel's colour tokens, typeface and accent colour. Identity drops out entirely unless written down separately.
- **Render path**: the project's, if it has one. Otherwise choose one from `references/tools.md`.
- **Generation tools and budget**: what is connected and what its input rules are, whether there is a list of usable sound effects, how large the budget is. If something is blocked, write down the cause and use the proper substitute. With a budget of 0, generate nothing; write only the list of needed assets and the estimate.
- Do not analyse the references again (exception: `references/library.md` §12). Align the speech of the source afresh.

## 2. The requirements document

Do not pick, combine and edit in one go. First write the "requirements of the video to make" as a document.

```bash
python3 -I <skill folder>/scripts/board.py requirements style-library --select "the person's picks" --title "video name" -o v1/requirements.md
```

Fill in the skeleton it produces.

- Write the canvas (WxH), the fps and the profile at the top. Every coordinate in the document is px of that canvas; every time is frames at that fps.
- Copy the parts and notes the person chose as they are. Do not copy values; point to them by id.
- Fill categories the person did not choose (for example transitions) with library parts that go with the chosen ones, one line of reason each. Look at the "parts that must not be used together" of the set (BD) card first.
- Write the identity: colour tokens, typeface, accent colour ("accent colour on emphasised keywords only").
- Write what differs from the references and why.
- Write the generation budget.

Make the requirements apart from the conversation that does the editing (a separate conversation or a subagent), so that no trace of picking and combining mixes into the editing conversation. The job is long: once the requirements are complete, tidy up the context, so that the edit can be done from this document and the library alone.

## 3. Word times and the caption table

One set of word times serves captions, cuts and sound effects.

```bash
kit() { timeout 300 python3 -I <video-measure folder>/scripts/shorts_kit.py "$@"; }; cap() { python3 -I <skill folder>/scripts/captions.py "$@"; }
kit onsets narration.wav --words words.json --n 8 --spectro v1/onsets      # read the verdict (whole shift / words after pauses / cannot tell / drifting apart / track with music / boundaries do not match / within tolerance)
kit onsets narration.wav --words words.json --fix v1/words.fixed.json      # a new file fixed as the verdict says; from here on use only this file
#   if --fix refuses, it prints why. cannot tell → look at the spectrogram and add --shift <ms> or --shift 0.
#   boundaries do not match / drifting apart / track with music → extract the word times again. If that fails, use the original and write the sync as "not checked against the sound"
cap plan v1/words.fixed.json -o v1/captions.json --max-chars-per-line 11
#   → v1/captions.screens.txt comes with it. One line = one screen, ' / ' = line break, {…} = emphasis, '# start-end s' at the line end is a time for reference
#   fix it by units of meaning (keep the word count; wrong letters may be corrected). Put { } around the emphasised words.
cap plan v1/words.fixed.json -o v1/captions.json --screens v1/captions.screens.txt --max-chars-per-line 11
cap check v1/captions.json --md v1/captions.md
```

- The example is for a 1080x1920 canvas at 30 fps (vertical short-form, `captions.py` with no canvas options). For any other fps give `onsets --fps` and `plan --fps` the video's fps (from `kit probe`). For any other canvas give `plan` `--canvas WxH` too, and every grouping value yourself; `captions.py` stops and lists what is missing (`references/captions.md` §3, `references/tools.md` §3).
- The details of this step (correcting word times, writing the screen file, style values, test burns, caption QA) are in `references/captions.md`. How to get word times: "Getting word timings" in `video-measure/references/commands.md`.
- The automatic grouping is a draft. Read it as a person would and fix the places where the meaning breaks, and screens that make no sense on their own. This step decides most of the caption quality.
- For a summary caption that does not repeat the speech, put `@start-end ` (seconds) at the front of the line in the screen file, and delete the words spoken in that span from the file (the line stands in for them).
- If the groups will be burned to appear all at once, run `cap check … --mode group` (it turns off the "time left after everything has appeared" check, which only means something when words pile up).
- Characters per line, number of lines and lead frames (`--lead-frames`) come from the library. Without a measured lead, give none (default 0).
- Even when `check` flags nothing, read for yourself "does one screen make sense on its own" and "are the emphasised words right".
- [live] Decide where to cut: only the junk at the very start, stumbles before a sentence, and pauses longer than the standard. Make joins only in quiet gaps and keep a join list (source time, length, how it is covered). A sentence pulled forward as the hook is taken out of the body.

## 4. The scene table

One line per scene. This table is the blueprint of the edit and later becomes the "part implementation table". Write the canvas (WxH) and fps above it.

| Scene | Time (frames at the video's fps) | Speech | Screen type | What the picture shows (one line) | Caption group | Part id | Incoming transition | Camera | Sound effect |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |

- If "what the picture shows" cannot be written in one line, change the picture.
- Do not let the same screen layout come twice in a row; spread the library's means of filling the screen at their measured frequencies.
- Make the intro (first 4-5 s) the most spectacular part: 3 or more kinds of transition, the strongest picture from the first frame. (Vertical-short style rule, `rules-vertical-short.md` §1; other profiles: from the library or the person's choice.)
- Mix 5 or more kinds of transition besides the cut (vertical-short style rule, `rules-vertical-short.md` §9; other profiles: from the library or the person's choice). Person to person is a cut; going in and out of pictures and graphics is different every time.
- One element per screen that says "look at me".

## 5. Assets

- Decide candidate supporting shots for each metaphor and object in the speech. Material the source lacks is filled with other framings, generated pictures and videos, and graphics.
- Generate within the budget. Follow the asset (SC) part's prescription (selection criteria, prompt template, banned words), make several candidates and pick by three tests: does it fit the sentence, is the caption area dark and simple, is it free of frames and lettering.
- Keep one drawing style per video. Make the first scene and 2-3 key metaphors short videos; give the rest a camera move over an image.
- The status display of generation tools updates late. Check progress by whether the result file actually exists.
- Images gathered during the branding research that you have the right to use (made by you, or licensed for it) are reused as background and texture assets.
- Keep a generated-assets table: model, prompt, chosen candidate, usage.
- Do not generate the faces of real people.

## 6. Sound

- Prepare 2-3 music candidates and compare them. Pick the one closest to what was measured in the references (level against the speech, genre, BPM). Fit the ending of the piece to the end of the video.
- Lower the music while someone speaks.
- Sound effects only at the moments and of the kinds the references have, chosen from the fixed list. No pitched sounds. Place the peak where the profile's rule file says (vertical-short, `rules-vertical-short.md` §11: 1 frame after the change in the picture).
- Final loudness: the profile's `loudness`; maximum peak: the profile's `true_peak_max` (the vertical short-form values are in `rules-vertical-short.md` §11). Where the profile has `no standard`, set no target from another profile; report the measured value. The commands to set it are in `references/tools.md`.

## 7. ★ Stills approved before rendering

Rendering first throws away all the waiting when the result is not liked. Get approval on one still per scene first.

- For each scene, mark the caption group, transition kind, picture, sound effect and music section on one still, and hand them over as one board or list.
- Look yourself before sending: is the text buried in the picture (`contrast`), is it inside the safe area (`still --safe`; where the profile has no safe zone this is `no standard`), is there a single hierarchy, do line spacing, boxes and typeface pairing hold up with sentences in the video's language.
- Do not send while placeholders remain.

## 8. Low-resolution preview and feedback

- Render at half the canvas (540x960 for 1080x1920). Say "the content is the same as the final, only the quality is lower".
- Look yourself before sending: the first 3 s, consecutive frames at every transition (`strip`), consecutive frames of words appearing, the end screen. Run `measure` and `score` on the preview too, to catch defects first (the preview is low resolution, so ignore the delivery-spec items).
- Take feedback by part id and time. Number the version that takes it in like `v1.1` and write "feedback → what changed" in the version history.
- Repeat until it is liked. Spending time on polishing is normal.

## 9. Final render and what to keep

After approval, render once at final quality and run the QA in `references/qa.md`.

What to keep:

- The final-quality edit, a phone check copy (30 MB or less, same content), the render project and scripts
- The edit notes (`assets/edit_notes.template.md`): scene table, join list, caption table, generated-assets table, music and sound-effect list, QA results, what differs from the references, version history
- The list of times to check by ear
- The measurement folder and the scorecard

So that the next video can be made in the same style, keep this video's part choices and requirements in the channel folder. A process that repeats (this channel's render order, caption standards, chosen parts) can be saved as a channel-specific document or skill and called as it is for the next video. Moving the finished edit into an editing program for a person to fix by hand is not recommended (the source material tried it; effects dropped out in the move and each had to be redone). Fix things through instructions and the source.

## 10. When there is no library

If the person says "just make it for now", build it from the defect standards (`rules.md` and the profile file) and the defaults. Defaults exist only for vertical short-form (`rules-vertical-short.md`). Write "made with defaults, without references" at the very top of the requirements document and mark every value `[default]`. If the result feels ordinary, that is the limit of the defaults. Suggest flow B, measuring 3-5 references.

For any other profile the style defaults are `none (measure references)`. Build the edit from the person's choices and the defect rules. At the very top of the requirements document write "no references; style values chosen by the person", and say for each style value that the person chose it rather than it being measured (mark it `[proposed]`, with the person's reason). Report style gaps as "cannot be stated until references are measured" and suggest flow B. Never scale or reuse a vertical-short value for another canvas. In a Korean report use the Korean terms listed in `SKILL.md`.
