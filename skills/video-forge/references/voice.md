# Voice: match, tune, clone

Step ⑤ (round R3). A voice is made in up to three stages. The first two work on any reference; the third only on one's own voice or a voice whose owner agreed.

| Stage | Takes | Does | Line |
| --- | --- | --- | --- |
| 1 match | any reference (file or address) | measures pitch, intonation range, rate, pauses, brightness; ranks an engine's voices by distance; a person listens and picks (R3) | numbers only, from any voice |
| 2 tune | the picked voice and the target numbers | moves the voice toward the target within limits | large moves sound unnatural: a knob that wants more than its limit is cut and another candidate is advised |
| 3 clone | one's own voice, or a sample whose owner agreed | makes that voice | no consent record, no start; someone else's video is never taken |

The aim of matching and tuning is a voice with close properties, not one that sounds like that person.

```bash
VF=<skill dir>/scripts; VM=<skill dir>/../video-measure/scripts
```

## 1. Match

```bash
python3 -I $VF/voices.py --sentences sentences.txt --target WORK/refs/ref1/voice.json WORK/refs/ref2/voice.json \
    --out WORK/voice/match [--engine supertonic-3] [--top 5] [--speed 1.0]
```

- `--target`: `sound_kit.py voice` results of the references; with several, the median of each value becomes the target (`target.json`).
- Each voice of the engine says the same sentences in turn, is measured with `sound_kit.py voice` and ranked with `voice-rank`: `rank.json`, `voices.json` (time per voice), `ab.wav` + `ab.json` (the top voices joined, loudness matched, with a cue sheet).
- Put `ab.wav` in an R3 `sound` round. The rank is a help, not the answer: the local engine's pitch moves between runs of the same voice, and a small rank gap can be smaller than that wobble.
- A paid engine shows its price and stops (exit 3) unless `--confirm-paid` after the person agreed.

## 2. Tune

```bash
python3 -I $VF/voice_tune.py --engine supertonic-3 --voice F4 --target WORK/voice/match/target.json \
    --sentences sentences.txt --out WORK/voice/tune [--limits limits.json]
```

- Knobs: `speed` (engine speed from the rate difference), `pitch_st` (semitones after synthesis, length kept), `pause_scale` (gaps between sentences), `tilt_db` (high shelf at 2 kHz for brightness). Each is cut to its limit (module defaults, or `--limits {"pitch_st": [-2, 2], …}`); a cut knob is listed in `over_limit` with the advice to try another voice.
- `tune.json` has before, after and target per dimension, the rank distance before and after, and the patch for the spec (`/voice/knobs/speed`, `/voice/knobs/tune/...`). `ab-tune.wav` joins before and after.
- The person only listens to before and after and decides which to use; the tuning amounts are not hand-set.
- A format may decide to use speed only (no pitch or EQ): then apply `/voice/knobs/speed` and leave `tune` out.
- Known limits: pitch shifting narrows the intonation range; speed is not re-measured after the other knobs.

## 3. Clone

```bash
python3 -I $VF/voice_clone.py --sample my-voice.wav --work WORK \
    --consent-who "…" --consent-when 2026-01-01 --consent-scope "narration of this format" \
    [--own-confirmed --confirmed-by "…"] [--spec WORK/spec/format.json --sources WORK/spec/sources.json]
```

The tool cannot tell whose voice a sample is. It asks, records the answers and refuses what it must, in this order:

| Case | Result |
| --- | --- |
| no consent record (all three of who, when, scope) | exit 3, `REFUSED no_consent` |
| an address without `--own-confirmed` and `--confirmed-by` | exit 3, `REFUSED url_not_confirmed_own` |
| the same input as a reference (path, video id, or the sha256 of a media file under `WORK/refs`, `intake.json`, `refs/*.json`, `--refs`) without the own-voice confirmation | exit 3, `REFUSED same_as_reference` |
| passed, but no clone engine registered | consent appended to `voice/clone/consents.jsonl`; exit 1, `DEFERRED no_clone_engine` |
| passed, an address | exit 1, `DEFERRED url_needs_file` (fetch it with `refs.py`, run again with the file) |
| cloned | exit 0, `CLONED`; with `--spec`/`--sources` the sample goes to `/voice/assets/clone_sample` with `src: given` and the consent |

Every refusal is also written to `voice/clone/refusals.jsonl`. Do not invent a consent record, do not route around a refusal with another tool, and do not clone a voice taken from someone else's video, even one given as a reference. One's own video given as a reference may be a clone input once the person confirms it is their own (recorded). In this version no local clone engine and no paid adapter is registered, so a passed request ends `DEFERRED`.

## 4. Engine adapters

The spec names only the engine, the voice id and the knobs (`voice.knobs.engine`, `voice_id`, `speed`, `steps`, `tune`). One adapter per engine does the synthesis; the adapters live in `voice_engines.py` among the format skill's scripts (template: `skeleton/scripts/voice_engines.py`).

| Slot | Now | Kind |
| --- | --- | --- |
| local free | Kokoro-82M (`kokoro-82m`), run through `uv run --no-project --with kokoro-onnx`; a voice id is one voice or a blend by weight (`bm_fable*0.7+bm_george*0.3`); the two model files are not bundled and not downloaded silently (they sit in `.cache/kokoro-onnx` under the home folder, or `$KOKORO_CACHE_DIR`). Its English reads more naturally than Supertonic-3's; pick by ear | `local-free` |
| local free | Supertonic-3 (the default), run through `uv run --no-project --with supertonic`; the model is never downloaded silently (`doctor` lists it) | `local-free` |
| local clone | empty | `local-clone` |
| paid | empty; price shown and confirmed every time | `paid` |

An adapter carries its licence and its disclosure line (the synthetic-voice notice); `provenance.py` copies both into `PROVENANCE.md`, and the packaging rules put the notice into every upload document, cloned voices included.

## 5. In the format skill

`narrate.py <script.json> <out> --fit` synthesises the episode with the spec's voice, measures characters per second and synthesises once more with a corrected speed when the rate is outside `voice.targets.chars_per_s`. `voice.knobs.tune`, when present, is applied after synthesis. Word times come from the skill's own `measure/scripts/align_words.py` (faster-whisper through `uv run --no-project`).
