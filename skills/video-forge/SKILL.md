---
name: video-forge
description: Use when a request is to build a reusable format skill from reference videos or from a channel or playlist, so that later episodes of that format can be made from a script alone. It measures the references (through video-measure), drafts a format spec with a source for every value, runs choosing rounds with a person, assembles a self-contained format skill (pinned engine, pinned measurer copy, scripts), calibrates its knobs against the measured targets and checks it with five gates. For numbers only (measuring, comparing, scoring a video) use video-measure; for diagnosing, editing or captioning one video use video-edit. Korean triggers - 이 채널 같은 포맷 스킬 만들어 줘, 레퍼런스로 포맷 만들기, 이 영상들 포맷을 스킬로, 같은 틀로 계속 찍어 낼 스킬, 포맷 스킬 조립, 포맷 보정과 검증.
---

# video-forge

Turn 3-5 reference videos (or a channel) into a **format skill**: a folder that makes new episodes of that format from a script, on any machine, with no part of this skill and no `video-measure` next to it. From the references it takes measured numbers and structure only.

| You want to | Use |
| --- | --- |
| Numbers from a video, compare, score | `video-measure` |
| Diagnose, edit, caption or QA one video | `video-edit` |
| A reusable format skill built from references | `video-forge` (this skill) |

## What it makes

A format skill folder (layout in `references/compile.md`): `SKILL.md` in the format's language with fixed sections, `format.json` (every value), `sources.json` (where each value came from), `PROVENANCE.md`, `reference/targets.json` (the targets its scorecard checks), a pinned copy of the engine (`runtime/`) and of the measurer (`measure/`), its own scripts (`doctor`, `bench`, `new_episode`, `narrate`, `build_timeline`, `render.js`, `mix`, `to_webm`, `check`), `assets/`, `evals/` and an approved example episode. Given a script it makes a finished webm, a phone check copy, a scorecard, edit notes and a draft upload document.

## What it cannot do, and what it will not do

- **No live-action editing engine.** It renders narration-driven formats drawn in code: `flat2d` (SVG) and `three3d` (three.js). When the references are live action, game footage, screen recordings or generated clips at their centre, or have no narration, it measures them and drafts the spec, says "no engine to render this" and stops.
- **It never clones someone else's voice.** Matching and tuning take numbers from any voice; cloning takes only the person's own voice or a voice whose owner agreed, with a consent record (`references/voice.md`).
- **Nothing of a reference goes into the result**: no frame, sound, font file, logo, mascot, channel name or transcript sentence. Reference files stay in the work folder's `refs/`; the compiler refuses inputs under a `refs` folder and the gate checks for leaks.
- **Paid generation only after the price is shown and confirmed.** The default budget is 0 credits. A paid voice engine stops with exit 3 until `--confirm-paid`.
- **Not in this version**: `upgrade` (re-assemble on a new engine or measurer), `spec diff`, `palette` (recoloured palettes) and `fonts` (font candidate stills). Make R1 colour and font options by hand as spec patches. No installer: a finished format skill is copied into place by hand after approval.
- It does not upload or publish anything, and does not check facts (the format skill keeps a fact-check step for a person).

## What it needs

- `ffmpeg` and `ffprobe`; Node 22 or newer and a Chromium browser (driven over DevTools, no npm packages); WebGL in the headless browser for `three3d`; `uv` for the optional Python packages (numpy, faster-whisper, the local voice engine).
- The neighbour skill `video-measure` at `<skill dir>/../video-measure`. Every measurement goes through it, and `compile.py` pins a copy of it into the format skill. If it is missing, say so and stop.
- Heavy tools (`bench.py`, `sample.py`, `render.js`, `to_webm.py`) take no machine lock themselves: on a small or shared machine run them one at a time inside your lock runner.
- Check with `python3 -I $VF/doctor.py --family flat2d|three3d` (it only looks; it prints one fix line per missing item; exit 1 when something required is missing).

Paths: `<skill dir>` is the folder of this `SKILL.md`. Commands below use `VF=<skill dir>/scripts` and `VM=<skill dir>/../video-measure/scripts` (set them on the same line as the command; shell state may not carry over). `WORK` is the work folder of one format, `forge/<format id>/` under the folder you were called from (state, rounds, references: never committed to a repository). Every tool prints English, uses exit codes 0 done · 1 failed · 2 bad input · 3 refused, and shows its options with `-h`.

## Flow

Every step is logged with `python3 -I $VF/intake.py time WORK <step> start|end` (step names in the second column). `python3 -I $VF/intake.py status WORK` says what is done and what comes next; after a context reset, read it before anything else.

| Step | Commands (the core ones) | Read | Person |
| --- | --- | --- | --- |
| ⓪ prepare (`prepare`) | `doctor.py --family F`; `bench.py --families F --out forge/bench.json`; `intake.py new WORK`; `estimate.py card --bench forge/bench.json --work WORK` | `references/intake.md` | picks the mode |
| ① intake (`intake`) | `intake.py set` / `missing`; `questions.py ask`; a channel: `channel.py list` → `split` → `propose` → `confirm`; then `$VM/refs.py fetch` per video | `references/intake.md`, `references/measure.md` | answers the interview, confirms the sample |
| ② measure (`measure`) | `$VM/shorts_kit.py measure --fps 30`, `$VM/art_kit.py`, `$VM/sound_kit.py voice`, `$VM/script_kit.py transcribe` / `structure`; a channel: `channel.py group` | `references/measure.md` | picks a format when there are two or more |
| ③ solve (`solve`) | `spec.py draft … --out WORK/spec`; `spec.py validate`; `questions.py add` for engine gaps and split values | `references/spec.md` | told when it stops |
| ④ direction (`direction`, R0) | `questions.py ask` / `answer` / `default` | `references/rounds.md` | R0 |
| ⑤ assets (`assets`, R1-R3) | `sample.py sample --stills auto`; `round.py new` / `record` / `apply`; `voices.py`, `voice_tune.py`, `voice_clone.py` | `references/rounds.md`, `references/voice.md` | R1 frame, R2 character, R3 voice |
| ⑥ assemble (`assemble`) | `compile.py WORK/spec/format.json --sources … --out WORK/build/<id> --measurer-hash H` (H: `compile.py measurer-hash`, taken when the references were measured); `gate.py g1` | `references/compile.md` | — |
| ⑦ test prep (`test_prep`) | inside the format skill: `new_episode.py`, `narrate.py --fit`, `align_words.py`, `build_timeline.py`, scene code | `references/engine.md` | checks the script |
| ⑧ calibrate (`calibrate`) | `calibrate.py knobs --family F`; `calibrate.py run --work WORK --episode EP --targets T` | `references/calibrate.md` | — |
| ⑨ pick (`pick`, R4-R6) | `sample.py variants`; `round.py new --kind sample`; calibrate again after a target moves | `references/rounds.md` | R4 caption speed, R5 motion strength, R6 sound mix (normal mode) |
| ⑩ finish (`finish`, R7) | full render, `mix.py`, `to_webm.py`, the format skill's `check.py measure` / `score`; `gate.py g2`, `gate.py g3`; `round.py new --kind final` | `references/validate.md` | R7: approve or name fixes |
| ⑪ verify (`verify`) | `validate.py prompt`; a fresh agent; `validate.py grade`; `gate.py g4` | `references/validate.md` | — |
| ⑫ package (`package`) | `compile.py --force --example EP`; `provenance.py`; `gate.py all` | `references/compile.md` | approves (G5) |

- Fast mode (the default) turns R4-R6 off: those targets stay at the reference values and ⑧ still runs. Normal turns every round on; custom turns rounds on one by one (`references/intake.md`).
- The trial episode lives in the assembled skill, `<skill>/episodes/<id>/`, where the skill's own commands write (G1 does not read `episodes/`: episodes are output, not parts). ⑫ `compile.py --force --example <skill>/episodes/<id>` copies it to `examples/ep-000/` of the new build and moves the old build, episodes included, to `<skill>.prev-<time>`. When you give a format skill to someone, leave out `episodes/` (episodes are the user's output and hold machine paths).
- Misses of the trial episode while the format is being built go through ⑧ `calibrate.py run` (it owns the motion knobs and records them as `calibrated`); scene code, timeline and narration are fixed by hand. The format skill's own "fix by the rhythm table" step is for its users, on their episodes, after packaging.
- ⑦ comes before ⑨ because rhythm and sound can only be judged on a sample with a real script and real pictures.
- R7 fixes: at most two passes. What still misses is written under known gaps; the standard is not lowered.

## Gates

`python3 -I $VF/gate.py g1|g2|g3|g4|g5|all <format skill> …`. Details and options: `references/validate.md`.

| Gate | Looks at | Passes when | Last line |
| --- | --- | --- | --- |
| G1 structure | required files, spec and sources, reference leaks (file hashes, transcript n-grams), values left at `default`, absolute paths, licences, measurer copy (version and content hash) | no FAIL (defaults, missing leak inputs and missing first-glance differences are WARN lines a person reads) | `G1 PASS|FAIL fail=N warn=M` |
| G2 numbers | the trial episode measured afresh and scored with the skill's own measurer copy | fail rows at most `allowed`, defect fails 0, unmeasured target rows 0 (see below) | `G2 PASS|FAIL fail=<n> allowed=<k> caution=<m> defects=<d> unmeasured=<u>` |
| G3 repeatable | the same frames rendered twice in fresh browsers | every frame hash equal | `G3 PASS|FAIL mismatched=<n>` |
| G4 independent | a fresh agent with only the skill copy and a new script (`validate.json`) | finished video, re-scored by the G2 rule, measurer untouched, no outside tools | `G4 PASS|FAIL fail=<n> allowed=<k> caution=<m> defects=<d> unmeasured=<u>` |
| G5 person | a person's approval record (`by.kind: human`) of the final round | approved by a person; a stand-in's record is `PENDING` | `G5 PASS|PENDING human` |

`gate.py all` writes `gates.json` and ends `ALL PASS|FAIL <passed>/5`. Long formats pass G2, G4 and G5 on a 2-3 minute excerpt (intro + one chapter + closing).

### Reading the scorecard: pass / caution / fail

A target range is the references' min-max, unchanged. Even a real reference falls outside it often when scored against the others, so `check.py score` reads a range row with reference values (`<dim>.samples`, kept by `spec.py draft`) in three levels:

- **pass**: inside the range. **caution**: outside the range, inside the 95% prediction interval of the reference values (the references differ from each other by this much too). **fail**: outside that interval. Interval over n values: mean ± t(0.975, n-1) · s · √(1 + 1/n).
- **allowed**: each reference is left out in turn and scored against the others; `allowed` is the most fail rows any of them gets (0 with fewer than 3 references). G2 and G4 pass when fail ≤ allowed, defects 0 and unmeasured 0. `allowed` depends on which rows have samples and on how the references were measured (caption region, ink threshold): the same four references gave 1 with one caption setting and 3 with another.
- Read as pass / fail only: a target a person picked or gave (its samples no longer span it), one-sided defect rows. With 1-2 reference values outside is caution, and the header says the spread is unknown.
- Gates measure the finished `final.webm`. Encoding moves the numbers a little (one episode scored fail 0 from `mixed.mp4` and fail 1 from `final.webm`), so judge on `final.webm`.
- Header: `레퍼런스 n편 · 범위 밖 N줄(주의 a + 미달 b) · 허용 미달 k줄` and `한 편 빼기: …` (the same leave-one-out `spec.py draft` prints); last line `RESULT pass= caution= fail= allowed= no_target= unmeasured=`.
- Limits: the fewer the references, the larger a difference must be for the numeric gate to catch it. The interval assumes a normal distribution, so on share and count rows it is rough.

## Lines it keeps

- The format id (skill and folder name) carries no channel name, in any spelling or romanisation; put every spelling in the G1 `--deny` file.
- From references: numbers and structure only. A channel's name, logo, mascot, art, music and voice never come along; a format that could be taken for that channel is not packaged. `PROVENANCE.md` names three first-glance differences between the trial episode and the references; without three, do not package.
- Characters are drawn by us or used with rights; compare a draft with the reference mascot (silhouette, props, colours) and write the differences down.
- Voices: matching and tuning use numbers from any voice. Cloning needs a consent record (who, when, scope); someone else's video is never a clone input, even when it was given as a reference. No real person's voice is cloned except one's own or an agreeing owner's.
- Licences: bundled fonts and libraries are checked at assembly (G1); music ships in a format skill only with its rights on record (`compile.py --music` with `music.rights` in the notes; G1 fails a track without one), never a reference's music, and a skill that carries tracks is not pushed to a public repository unless their licence allows redistribution; the voice engine's disclosure ("synthetic voice") goes into every upload document.
- A person chooses targets; calibration sets knobs. A knob has one owner. A value a person picked (`by: human`) or locked (`lock: true`) is never moved by a tool or a stand-in.
- **A number is never bought with a visible defect.** No freezing a motion in mid-scene to add change events, no jitter to lift energy: a row that only such a trick can close is reported as a miss. Watch the trial episode at full speed before calling a row fixed.
- **The hook gets the strong part.** The bed begins at the track's strong part, not its intro (`mix.py --music-start auto`, the default), and the first 3 s of the trial episode are listened to as a viewer would hear them: a bed that arrives after the hook does nothing for retention.
- **Music is asked, not assumed.** Run `$VM/sound_kit.py music` on the references; when they carry a bed under the speech, a stand-in never sets the intake `music` field to `none`.
- **Targets, tolerances and verdict rules are never edited to make a gate pass.** A miss is fixed in knobs, scenes or the engine, or reported as a miss. A target that looks wrong is reported with its evidence, not changed.
- Downloading references is the user's responsibility; local files are accepted the same way.

## Known gaps

- **3D camera measurement is weak.** `art_kit.py camera` caught moving time of 0-0.24 against the rig's real share and named the rig kind in 4 of 10 scenes; field of view, lighting and materials are not measured (they come from stills and R1). Calibration steers 3D motion only through the knob map (`camera_move_share`, `camera_travel`, `intro_still_s`, `punch/scale`), which comes from one sweep of our own test episode at half size, not from 3D references.
- **Long formats are checked on excerpts only.** Section targets are measured in the excerpt's sections; a full-length render is never verified. Section boundaries from `script_kit.py segments` are candidates until a person confirms them.
- **Cloning is deferred.** No local clone engine and no paid engine adapter is registered; `voice_clone.py` records the consent and stops with `DEFERRED no_clone_engine`.
- **Tool output is in English**, whatever the format's language; the picker page follows `meta.lang` (Korean for `ko`, else English; `round.py new --lang` overrides).
- **G3 was confirmed on one machine** with one browser build and software WebGL (SwiftShader). Equality is promised on the same machine and build only.
- Voice: the local engine's output varies between runs of the same input: pitch, and the speaking rate a little (`narrate.py --fit` gave 6.036 and then 6.13 chars/s on the same script). Voice tuning: tuning narrows the intonation range with the pitch shift; speed is not re-measured after tuning.
- No tool writes a reference target file (`targets.json`); `spec.py draft --measures` takes min-max over measure folders itself. No measuring tool records the measurer content hash; take it with `compile.py measurer-hash` when you measure.
- `estimate.py` estimates round renders only; reference times of the other steps from one run are in `references/intake.md`. Machine-time estimates before `bench` are design guesses; 3D render time is known only after `bench`.
- `new_episode.py` starts a script with 8 placeholder sentences, one scene each (`--sentences`); change it to fit the format.
- Caption times are rounded up to the next frame, so a caption can start up to one frame late.
- The engine has no full-screen transition, so landscape formats fall short of the references' energy peaks (`energy_max`).
- `energy_p10` (quiet seconds) is hard to lower: a caption beat spills into the next second, so fully still seconds are rare. Lowering `move_share` lowers it, at the cost of frozen time (scene guide, "Rhythm table").
- Only Korean scripts and voices have been run end to end; other languages are unverified. Tested on one Linux machine.

## Files

| File | Contents | When |
| --- | --- | --- |
| `references/intake.md` | interview, channel intake, questions, modes, time estimates, status | ⓪ ① |
| `references/measure.md` | fetching and measuring references with `video-measure`, the 30 fps grid, measure folders, target files | ① ② |
| `references/spec.md` | the nine dimensions, four kinds of value, sources (`src`, `by`, `lock`), `spec.py draft` and `validate` | ③ and whenever the spec changes |
| `references/rounds.md` | rounds, the three picker routes, `sample.py`, `round.py`, the taste ledger, stop rule | ④ ⑤ ⑨ ⑩ |
| `references/voice.md` | match, tune, clone and where each stops; engine adapters | ⑤ |
| `references/compile.md` | assembly, the format skill layout, the measurer copy and its hash, `provenance.py` | ⑥ ⑫ |
| `references/calibrate.md` | who owns which knob, `knobmap.json`, `calibrate.py`, reporting rows it could not fix | ⑧ ⑨ |
| `references/validate.md` | gates G1-G5, `gate.py`, `validate.py`, the independent run, `regress.py` | ⑥ ⑩ ⑪ ⑫ |
| `references/engine.md` | where the engine contract is and the main points of writing scene code | ⑦ |
| `engine/README.md` | the full engine contract: harness, families, APIs, traps it guards | when writing scene code |
| `schema/format.schema.json` `schema/sources.schema.json` | the spec and sources schema | when a validate line is unclear |
| `skeleton/` | templates of the format skill (`SKILL.*.md.tmpl`, script rules, scene guide, its own scripts) | when a G4 run got lost: fix these, then re-assemble |
| `engine/samples/` | six sample specs (two families x three canvases), standard scenes, a 9 s timeline | bench, rounds without a topic, tests |
| `evals/manhole/` | the test topic's specs, scripts and scenes for the three trial axes (`scene.js`; `scene.hand.js` is old hand-made code kept for regression runs) | tests and demos only, never uploaded |
| `evals/evals.json` | small evals that this skill still works | when the documents or tools change |
| `README.ko.md` | Korean guide | for a Korean reader |
