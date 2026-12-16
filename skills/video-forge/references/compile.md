# Compile: assembling the format skill

Steps ⑥ assemble and ⑫ package. The compiler copies only from fixed places: the spec, the engine, the skeleton, the pinned measurer, the assets you name and the approved example episode. It never reads `WORK/refs/`.

```bash
VF=<skill dir>/scripts
python3 -I $VF/compile.py measurer-hash <video-measure dir> --profile vertical-short   # prints <hash> (or take it from the target file)
python3 -I $VF/compile.py WORK/spec/format.json --sources WORK/spec/sources.json --out WORK/build/my-format \
    --measurer-hash <hash> [--measured-with WORK/refs/targets.json] \
    [--asset host.svg=WORK/assets/host.svg --asset-license host.svg="own drawing"] \
    [--example WORK/pilot/ep-000] [--notes WORK/provenance-notes.json] [--force]
python3 -I $VF/gate.py g1 WORK/build/my-format --refs WORK/refs --transcripts WORK/refs/ref1/transcript.json …
```

## 1. What the compiler refuses

Exit 1, `--out` not created:

- the spec does not validate;
- an input path has a `refs` segment (the compiler never reads `refs/`; a target file under `refs/` is allowed only for `--measured-with`, which reads one key);
- the measurer copy's `VERSION` differs from `meta.made_with.measure` (`null` is accepted only when the spec has no measured target);
- the copy's content hash differs from the expected hash (`--measured-with` record or `--measurer-hash`; both given and different is exit 2);
- `--out` exists and `--force` is not given. With `--force` the old folder is moved to `<out>.prev-<time>`, never deleted.

## 2. The format skill

| Path | What |
| --- | --- |
| `SKILL.md` | from `skeleton/SKILL.<lang>.md.tmpl`, in the format's language, fixed sections: what this format is / what it cannot do / steps 0-9 (situation, script, fact check, narration, timeline, scenes, stills-preview-final, sound, export, scorecard) / known gaps / files |
| `format.json`, `sources.json` | the spec and its sources (absolute paths scrubbed) |
| `PROVENANCE.md` | `provenance.py` (below) |
| `reference/targets.json` | the targets the scorecard checks, the reference values behind them (`samples`, for the three-level reading), `measurer.version` and `measurer.content_sha256` |
| `reference/script-rules.md`, `reference/scene-guide.md` | script frame and how to draw each scene kind |
| `runtime/` | the engine copy for the family: `harness/`, `shared/`, the family folder, `fonts/` (+ `OFL.txt`, `SHA256SUMS`), `vendor/three/` for 3D, `samples/`; `ENGINE` and `SHA256SUMS` |
| `measure/` | the pinned measurer: `VERSION`, `profiles/<profile>.json`, `measure/scripts/shorts_kit.py`, `vm_common.py`, `align_words.py`; `SHA256SUMS`; `SOURCE` |
| `scripts/` | `doctor.py bench.py build_timeline.py render.js mix.py to_webm.py spec.py spec_draft.py scorecard.py` and the skeleton's `check.py new_episode.py narrate.py voice_engines.py` |
| `schema/` | the two schema files (`doctor` and `spec.py` use them) |
| `assets/` | `voice.json`, `music.json` (the shipped tracks and their rights, or where users put their own), `music/` (tracks given with `--music`), `assets.json` (every asset with its licence), `sfx/`, `templates/` (script frame, upload document, edit notes) |
| `examples/ep-000/` | the approved trial episode (`--example`): script, scene code, timeline, words, scorecard, stills |
| `evals/evals.json` | new script → finished video → scorecard with fail ≤ allowed and nothing unmeasured |

The format skill needs only ffmpeg, Node with a Chromium, and uv. It holds no path outside itself; G1 fails on `/home/`, `/Users/`, `C:\` or `~/` in any text file.

## 3. The pinned measurer and its hash

The targets were measured with one measurer; the episodes must be measured with the same one, or the numbers do not compare. So the format skill carries a copy and measures only with it.

- Content hash: sha256 over the lines `<sha256 of the file>  <relative path>`, sorted, for `VERSION`, `profiles/<profile>.json`, and `shorts_kit.py`, `vm_common.py`, `align_words.py` in the measurer's scripts folder. `compile.py measurer-hash <dir> --profile NAME` prints it.
- `measure/SOURCE` records the version, the git commit and whether it had uncommitted changes, one sha256 line per file, `content_sha256 <hex>` of the copy and `expected_sha256 <hex> from <where>` (or `none`).
- G1 recomputes the copy's hash and compares it with `SOURCE` and with the expected hash. A measurer outside git (commit `unknown`) with no expected hash fails G1: record the hash when you measure the references (`references/measure.md`).
- A new measurer version means re-measuring the references and the trial episode together. There is no `upgrade` command in this version.

## 4. Assets and licences

- `--asset NAME=FILE` copies to `assets/<name>`; its licence comes from `--asset-license NAME=TEXT` or from the sources entry of an assets path ending in that name (`license`).
- Fonts are bundled only with a licence that allows it (Do Hyeon, OFL, ships with the engine). A font without a checked licence is not bundled.
- Music ships only with its rights on record: `--music FILE` (repeatable) copies a track to `assets/music/` and lists it in `assets/assets.json` and `assets/music.json` with `music.rights` from `--notes`; without that key the compiler refuses. A music file under `assets/` with no such record fails G1. Never a reference's music. Without `--music` nothing is shipped and users add their own tracks. A skill that carries tracks stays out of a public repository unless the licence allows redistribution.
- Characters: our own drawings or ones the person has rights to.

## 5. `provenance.py`

```bash
python3 -I $VF/provenance.py WORK/build/my-format --notes WORK/provenance-notes.json [--lang en]
```

`notes.json`: `{"refs": [{"id", "measured_on", "fps"}], "differs": ["…", "…", "…"], "music": {"file_role", "rights"}, "deliberate": ["…"]}`. Without `--notes`, `reference/provenance-notes.json` in the skill is used when present.

Sections: references (id, measured on, measurer version, fps) · chosen values (chosen, given, calibrated, with the round) · deliberate differences · three first-glance differences from the references · rights, consent and disclosure duties (voice engine licence and notice, consent of given assets, music rights) · consent records · values a stand-in picked · values no person chose (every `default`) · licences of bundled fonts, libraries and assets · the four version numbers (format, engine, meta skill, measurer).

With fewer than three differences it writes "none — needed before packaging" and G1 warns: do not package until a person names three. The channel name, titles and addresses never go in.

## 6. Packaging (⑫)

1. Re-assemble with the approved episode: `compile.py … --example WORK/pilot/ep-000 --notes … --force`.
2. `provenance.py` with the final notes; read the lists of `default` and stand-in values with the person.
3. `gate.py all` (`references/validate.md`): all five pass, G5 by a person.
4. Report: where the skill is, gate table, estimated against actual time per step, what a person still has to decide.
5. Install only after approval, by copying the folder (there is no installer).
