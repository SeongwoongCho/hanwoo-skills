# Rounds: choosing with samples

Steps ④ (R0), ⑤ (R1-R3), ⑨ (R4-R6) and ⑩ (R7). A person picks what is a matter of taste, never defects (sync, contrast, loudness, things off screen: fix those without asking). Ask with samples, not words. One round changes one thing; the rest is held fixed. Wide first (three far-apart options), then narrow around the pick.

```bash
VF=<skill dir>/scripts
```

## 1. The rounds

| Round | Picks (one at a time) | Kind | Held fixed | fast | normal |
| --- | --- | --- | --- | --- | --- |
| R0 direction | split values, unmeasured properties, engine gaps | question | — | recommendations confirmed in one batch | on |
| R1 frame | colour and font sets (3D: lights, materials, floor, background too) | stills | measured layout coordinates | on, same sitting as R2 | on |
| R2 character | 1 shape, 2 face and proportions | stills + 5 s motion | line width, colour structure | once | twice |
| R3 voice | 1 voice, 2 speaking-rate target | sound | the same sentences | part 1 only | twice |
| R4 caption speed | caption hold target | sample | script, art, voice, motion | off (reference value) | on |
| R5 motion strength | how calm (weak, mid, strong) | sample | script, art, voice, captions | off | on |
| R6 sound mix | 1 music (and where in the track the bed begins: `mix.py --music-start`), 2 music level against speech and effects | sample (sound) | picture | off (measured values) | twice |
| R7 final | approve, or fixes with times | final | — | on | on |

R1-R3 run on the engine's standard sample scenes (`engine/samples/`) and standard sentences; R4 on, they run on the trial episode of ⑦. R0 is the question register (`questions.py ask`, `answer`, `default`; `references/intake.md`).

## 2. Making the options

An option is a small patch laid over the spec: `{"/captions/targets/hold_s": [1.3, 1.5]}` or `{"/rhythm/knobs/move_share": 0.5}`. `{}` is the current value as an option; picking it ends the dimension and changes nothing.

- R2 shapes: `/character/knobs/body` is one of the engine's bodies, `round`, `sheet`, `scroll`, `book` (`engine/shared/character.js`, `BODY`); another name throws.

```bash
python3 -I $VF/sample.py sample --spec WORK/spec/format.json --patch A.json --timeline EP/timeline.json --scene EP/scene.js \
    --out WORK/rounds-prep/R01/A --stills auto                         # four stills, canvas size
python3 -I $VF/sample.py variants --spec WORK/spec/format.json --patch A=a.json B=b.json C=c.json \
    --timeline EP/timeline.json --scene EP/scene.js --out WORK/rounds-prep/R05 --narration EP/voice/narration_raw.wav
python3 -I $VF/sample.py side-by-side stills --out sheet.png A=WORK/rounds-prep/R01/A B=… C=…
```

- A sample video is half the canvas, 28 s from the middle of the timeline, moved so that at least two scene cuts fall inside (`--window`, or `--from`/`--to`). With `--narration` the window of the narration (and of `--music`) is mixed in. `--dry-run` prints the commands.
- `sample.json` records the window, the commands and the seconds each step took: use them for the card's estimate.
- In this version a sample option changes the knob directly; calibrate the picked value afterwards (⑧).
- Heavy renders one at a time. `sample.py`, `bench.py` and `render.js` take no machine lock themselves: wrap them in the machine's lock runner when it has one.

## 3. A round from card to spec

```bash
python3 -I $VF/round.py new WORK --id R05 --slug motion --kind sample --dimension motion_strength \
    --fixed script art voice captions --variant weak=a.json:WORK/rounds-prep/R05/A/sample.mp4 \
    --variant mid=b.json:… --variant strong=c.json:… --route local-html --overview auto \
    --step 1 --est-human-min 4 --ask "How calm should the picture be?"
python3 -I $VF/round.py record WORK R05 --paste 'VF-ANSWER {…}' --by human --reason "mid reads calm but alive"
python3 -I $VF/round.py apply WORK R05
python3 -I $VF/round.py same WORK/rounds/R05-motion/record.json other/record.json     # two routes, one record?
```

1. **Card** (`card.json`, `card.md`): what is chosen, what is fixed, how many options, how long it takes (human and machine).
2. **Hidden options**: labels A, B, C are dealt by `--seed`; `key.json` is the only place that says which is which. Say which dimension differs; reveal which option was which only after the pick.
3. **Overview**: `--overview auto` makes one file in A, B, C order (stills: `sheet.png`, one row per option; samples: `side.mp4`, left to right; sound: `ab.wav`, one after another). A file made elsewhere needs `--overview-order-ok`.
4. **Answer**: one pick, a rank, a mix ("A's this + C's that", `--mix A:WHAT`), `--none` with a note on what is wrong, or `--as-is`.
5. **Record**: `answer.json`, `record.json` (dimension, fixed, options, pick, reason, card time, answer time), one line of `taste/ledger.jsonl`, the stop rule in `state.json`. It prints `chosen <label> = <option name> <patch>`: the hidden label the person picked, then which of your options it was.
6. **Apply**: the chosen patch goes into the spec, `src: chosen` with `round` and `by` into the sources, then `spec.py validate`; on failure both files are put back. A mix, `none` and `as_is` change nothing (a mix is made as a new option and confirmed once more).
7. **A value already given** (for example the person named the voice, so R3 is not run): put it in the spec as `given` with a pick file `{"/voice/knobs/voice_id": {"value": "F4", "src": "given", "by": "human"}}` and `spec.py draft --base WORK/spec/format.json --base-sources WORK/spec/sources.json --pick picks.json [--measures … as before] --out WORK/spec2`, check that earlier chosen values stayed, then move `spec2` over `spec`. `intake.py status` counts R3 closed.

Refusals (exit 3, nothing written): a reference file on a picker (under `WORK/refs`, under a place `intake.json` or `refs/*.json` names, under `--ref-deny`, or the same bytes); a dimension that is done or has had two rounds (unless `--force`); `apply` over a locked value or a stand-in's pick over a person's.

## 4. Three picker routes, one record

| Route | When | Where the options go | How the answer comes back |
| --- | --- | --- | --- |
| `artifact` | an artifact tool is available | upload the round's `page/` folder as a private page | the page saves to its store; read it and `round.py record --db-json F` |
| `local-html` | no artifact tool | open `page/index.html` in a browser | the page shows a `VF-ANSWER {…}` line; the person pastes it; `--paste` |
| `terminal` | no browser | give the file paths; the person opens them | `--pick B`, `--rank B,A,C`, `--mix`, `--none`, `--as-is` |

The page is the same in every route. Only our samples go on it, never a reference. Upload limits of the artifact tool may apply; a final episode that is too big goes up as the phone check copy. `node $VF/picker_drive.mjs page/index.html --shot shot.png` opens a page headless and screenshots it (with `--answer` it clicks an answer; `--fake-db` stands in for the artifact store in tests).

## 5. Stop rule

Each dimension has a step (`--step`): caption hold 0.2 s, motion strength one level, music level 3 dB, speaking rate 0.3 chars/s. Picking the same value or the one next to it twice, or `as_is`, ends the dimension. Two rounds at most per dimension; two `none` answers set `needs_value`: a person states the value, or the recommended value stays and goes to the format skill's known gaps.

## 6. Taste ledger and stand-ins

- `taste/ledger.jsonl` keeps every pick and its reason, including words that are not values ("captions too big feel cheap"); they go to the format skill's taste notes.
- "The rest as recommended" is always allowed; the skipped values are listed as values no person chose.
- An agent answering for an absent person records `--by stand-in`. A stand-in's pick is not a person's: it can be replaced, calibration may move it (keeping it as `was`), and a stand-in's final round leaves G5 `PENDING`.
- R7: at most two fix passes; put "times to listen to" on the R7 card when R6 was off.
