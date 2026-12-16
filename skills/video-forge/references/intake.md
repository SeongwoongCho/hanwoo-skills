# Intake: interview, channel, questions, mode, time, status

Steps ⓪ prepare and ① intake. Everything goes to files in `WORK` so the work can resume from them alone:
`state.json`, `intake.json`, `questions.json`, `timing.jsonl`, `refs/channel.json`.

```bash
VF=<skill dir>/scripts
python3 -I $VF/doctor.py --family flat2d                        # three3d also checks WebGL; exit 1 = fix first
python3 -I $VF/bench.py --families flat2d --out forge/bench.json # once per machine (and after a browser update)
python3 -I $VF/intake.py new WORK                               # intake.json + state.json, 11 empty fields
python3 -I $VF/intake.py time WORK prepare start --est-s 600
```

## 1. The eleven fields

`references`, `test_topics`, `character`, `voice`, `music`, `font`, `color`, `sfx`, `budget`, `mode`, `likeness`.
`music`: a stand-in does not answer `none` before `$VM/sound_kit.py music` has been run on the references; when they carry a bed under the speech, the answer is `recommend` or the person's tracks (shipped with `compile.py --music` and their rights).
Each holds `{state, value, by, at}`; the state is `given` (a file or value), `recommend` (make proposals and pick), `none` (this format has none) or `empty` (not asked yet). Required: references, test topics, budget, mode, likeness.

```bash
python3 -I $VF/intake.py set WORK references --value '["https://…", "clip2.mp4", "clip3.mp4"]' --by human
python3 -I $VF/intake.py set WORK budget --value '{"credits": 0, "machine_h": null, "max_rounds": null}' --by human
python3 -I $VF/intake.py set WORK likeness --value '{"frame": "same", "rhythm": "same", "script_frame": "same", "sound_numbers": "same", "character": "ours", "voice": "ours", "color": "ours", "font": "ours", "name": "ours"}' --by human
python3 -I $VF/intake.py set WORK character --recommend --by human
python3 -I $VF/intake.py set WORK sfx --none --by human
python3 -I $VF/intake.py missing WORK          # one question per empty field -> questions.json
```

- `--value` is JSON. `--by human` when a person answered, `--by stand-in` when an agent filled it in a person's place.
- `missing` exits 1 when `references` is empty: the interview stops there. Ask for 3-5 videos, local files, or a channel or playlist address.
- One or two references give the "one or two videos" warning and a `few_refs` question: with so few, a habit cannot be told from a rule.
- Ask only for empty fields. Likeness (as-is / variation / ours, per dimension) is asked once, here. The default keeps frame, rhythm, script frame and sound numbers as-is and makes character, voice, colour, font and name ours.
- Test topics are the topics this format will really be tested on (1-3). If none are given, propose three plain topics in the references' genre.

## 2. A channel or playlist as references

The person still chooses the references; the tool only narrows the list.

```bash
python3 -I $VF/channel.py list <channel url | saved.jsonl> --work WORK [--limit 60] [--enrich 20]   # metadata only
python3 -I $VF/channel.py split --work WORK                     # kind (short/long) and duration bins
python3 -I $VF/channel.py propose --work WORK --top 2 --recent 1 # states the rule, proposes 3-8 videos
python3 -I $VF/channel.py confirm --work WORK --keep all --drop id1 --add id9 --by human --note "why"
# … fetch and measure the confirmed videos (references/measure.md) …
python3 -I $VF/channel.py group --work WORK --measured id1=refs/id1 id2=refs/id2 id3=refs/id3
```

- `list` downloads no video; only the address and per-video metadata are kept (no channel name, logo or thumbnails).
- View counts only order the candidates. They are never a target value.
- `group` groups measured videos by aspect and length. Two or more formats raise a `multi_format` question ("which one do we build?"); a format with one or two videos gets a warning: fetch more of that format.
- Each step clears the steps after it. Channel-level signals (title pattern, upload interval) become packaging rules only.

## 3. Questions

```bash
python3 -I $VF/questions.py triggers                             # the eight occasions a question may be raised
python3 -I $VF/questions.py add WORK --trigger engine_gap --text "Word-by-word coloured captions: drop, approximate or build?" \
    --option drop=Drop --option near="Bold the key word" --option build="New caption mode (cost)" \
    --recommend near --default near --evidence WORK/refs/ref1/m30/sheet.png
python3 -I $VF/questions.py ask WORK --max 4                     # next batch: blocking first, intake last
python3 -I $VF/questions.py answer WORK Q03 near --by human --note "keep it simple"
python3 -I $VF/questions.py default WORK --json                  # close the rest with their defaults
```

- Triggers: `refs_disagree`, `refs_opposite`, `unmeasured`, `engine_gap`, `multi_format`, `rights`, `taste_conflict`, `few_refs` (plus `intake`).
- Every question carries 2-4 options, a recommended one, evidence pictures and the value used when nobody answers. Ask at stage changes, four at a time. Ask blocking ones (rights, budget overrun) at once.
- Questions closed by `default` are listed as values no person chose and go to `PROVENANCE.md`.
- A frame kind the engine does not have (live action at the centre, no narration) is not a question: say "no engine to render this" and stop after the draft spec.

## 4. Mode and time estimates

```bash
python3 -I $VF/estimate.py card --bench forge/bench.json --work WORK            # mode card, rounds, totals
python3 -I $VF/estimate.py card --mode custom --rounds R0,R1,R3,R5,R7 --family three3d --length-s 120
python3 -I $VF/estimate.py choices --bench forge/bench.json --family flat2d --length-s 60
python3 -I $VF/intake.py set WORK mode --value '"normal"' --by human
```

| Mode | Rounds on | Answers | Human time [estimated] |
| --- | --- | --- | --- |
| fast (the default when nobody picks) | R0 (recommendations in one batch), R1 and R2 in one sitting, R3 part 1, R7 | 7-9 | about 15 min |
| normal | R0-R7 | 14-17 | 40-60 min |
| custom | the rounds turned on | as many as turned on | sum of those rounds |

- Show the card before the person picks. Without `bench.json` machine times are design guesses marked "about" and 3D gets no number; with it, round times come from the measured speed of the family, canvas and scale.
- `--timing WORK/timing.jsonl` scales the remaining machine estimates by actual/estimated of the finished steps.
- Machine time on the card counts round renders only; measuring, the test episode, calibration and verification are not in it (no tool estimates them; log them with `--est-s` from the table below, or none). Human time always comes from the design (a bench cannot measure people).
- `choices` lists the seven costly choices (mode, number of test episodes, family, length, voice depth, free or paid engine, videos or channel) with an estimate per option. Put the estimate next to every such choice.

Reference times from one run (12-core, 15 GB machine, vertical, 4 references, fast mode; a person's choosing time not included; other machines differ):

| Step | Time |
| --- | --- |
| ⓪ prepare | 3 min (bench 2.1 min) |
| ② measure 4 references | 3 min |
| ③ solve, R0-R2 by a stand-in | 2 min |
| ⑥ assemble + G1 | 0.3 min |
| one half-size episode | 7-14 min (`to_webm.py` 1.4-4.4 of them) |

## 5. Status and timing

- `intake.py time WORK <step> start|end [--est-s N]` appends to `timing.jsonl`. Steps: `prepare intake measure solve direction assets assemble test_prep calibrate pick finish verify package`.
- `intake.py status WORK` prints the mode and rounds on, steps done and running, steps not logged (no end row before a later logged step), rounds done (a round is done when its folder has `record.json`; R0 also when every question is answered or closed by default, R3 also when `sources.json` gives `/voice/knobs/voice_id` as `given` or `chosen` by a person), the next step and round, empty fields and open questions.
- Log each step's `start` before its `end` (`end` without an open `start` is refused). Field answers given during ⓪ still belong to the `intake` step: log it too, or leave it as not logged.
- The final report gives estimated against actual time per step (from `timing.jsonl`).

## 6. Budget

The default is 0 credits, no machine-time cap, no round cap. With 0 credits nothing paid runs: write the list of needed assets and an estimate instead. A paid engine shows its price and stops (exit 3) until the person confirms (`--confirm-paid`).
