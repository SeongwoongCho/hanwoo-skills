# Validate: the five gates, the independent run, regressions

Steps ⑥ (G1), ⑩ (G2, G3, G5), ⑪ (G4) and ⑫ (all). Every gate reads a compiled format skill (`<skill>`) and ends with one verdict line.

```bash
VF=<skill dir>/scripts
python3 -I $VF/gate.py g1 <skill> --refs WORK/refs --transcripts WORK/refs/ref1/transcript.json WORK/refs/ref2/transcript.json [--leak-patterns F] [--deny F] [--ngram 6] [--json g1.json]
python3 -I $VF/gate.py g2 <skill> --episode EP [--reuse --measure EP/measure] [--video EP/final.webm] [--out EP/g2]
python3 -I $VF/gate.py g3 <skill> --episode EP [--frames 0:90] [--timeline F] [--scene F] [--out EP/g3]
python3 -I $VF/gate.py g4 RUN
python3 -I $VF/gate.py g5 <skill> --approval WORK/rounds/R07-final/record.json
python3 -I $VF/gate.py all <skill> --episode EP --run RUN --approval F [g1 options] [--json gates.json]
```

Exit 0 pass; 1 fail (or G5 pending); 2 not a skill folder, unreadable input, or a run that could not be made.

## 1. G1 structure

One line per check, `PASS|FAIL|WARN <item> <what>`, then `G1 PASS|FAIL fail=N warn=M`.

| Item | Checks |
| --- | --- |
| `files` | every required file; `SKILL.md` headings in the fixed order for `meta.lang` |
| `spec` | `spec.py validate format.json --sources sources.json` |
| `leak-hash` | no file of the skill has the sha256 of a file under `--refs` (links followed). Without `--refs`: WARN, never a silent pass |
| `leak-text` | no run of `--ngram` words of a text file appears in a `--transcripts` sentence or a `--leak-patterns` line. Without either: WARN |
| `defaults` | sources entries still at `default`: WARN with the count and the paths (a person checks them). This counts entries, including group entries; `spec.py validate --sources` counts leaves, so the two numbers differ |
| `abs-path` | no `/home/`, `/Users/`, `C:\` or `~/` in a text file; no `--deny` word (channel name, titles: one per line, case ignored) |
| `licences` | fonts match their `SHA256SUMS` and `OFL.txt` is there; every vendor folder has a `LICENSE`; every asset is in `assets.json` with a licence; a music file passes only with its rights recorded there |
| `measurer` | one version in `measure/VERSION`, `format.json` and `reference/targets.json`; `SHA256SUMS` of `measure/` and `runtime/` match; `SOURCE` says the measurer had no uncommitted changes; the copy's content hash equals `SOURCE` and the expected hash; commit `unknown` with no expected hash fails |
| `differs` | `PROVENANCE.md` names three first-glance differences (WARN otherwise; packaging needs them) |

For the real check pass `--refs` and every transcript, and a `--deny` file with the channel name and titles. WARN lines are not failures, but each one goes to the person.

## 2. G2 numbers

Measures the episode afresh with the format skill's own `check.py measure` (from `EP/final.webm` or `final.mp4`, or `--video`, into `OUT/measure`), scores it against `reference/targets.json` with its `check.py score`, and scores defects with `measure/scripts/shorts_kit.py score --profile <meta.profile>`. Evidence in `--out`. `--reuse` scores an existing measurement instead (`--measure`, default `EP/measure`); its `measure.json` must name the copy's measurer version (and content hash, when it records one), else exit 2. Rows are read pass / caution / fail (`SKILL.md`, "Reading the scorecard"); `allowed` is the leave-one-out count the scorecard computes from the spec's samples. `G2 PASS|FAIL fail=<target fail rows> allowed=<k> caution=<caution rows> defects=<defect fails> unmeasured=<target rows with no value>`; pass means fail ≤ allowed, defects 0 and unmeasured 0. Caution rows never fail the gate; read them anyway.

Long formats: measure each section of the excerpt and score it against that section's targets (`check.py --section intro|chapter|outro` with the spec as the target file).

## 3. G3 repeatable

Renders frames `a..b-1` of `EP/timeline.json` and `EP/scene.js` twice with the skill's `scripts/render.js hash`, each in a fresh browser, and compares the sha256 of every captured frame before encoding. `G3 PASS|FAIL mismatched=<n>`. The promise holds on one machine with one browser build (and for 3D one WebGL backend), not across machines.

## 4. G4 independent run

A fresh agent that knows nothing of this conversation gets an empty folder with a copy of the format skill and a new script, and must make one finished episode from the skill alone, without this skill and without `video-measure`.

```bash
python3 -I $VF/validate.py prompt --skill WORK/build/my-format --script new-script.json --out RUN [--lock-runner <path>]
# start a fresh agent: its only input is RUN/TASK.md (read it, work only in RUN)
python3 -I $VF/validate.py grade --run RUN [--measure fresh|reuse] [--lock-runner <path>] [--timeout S]
python3 -I $VF/gate.py g4 RUN
```

- `prompt` refuses (exit 3) a folder that exists and is not empty. It copies the skill (without `__pycache__` and `episodes/`) and the script, and writes `TASK.md` and `prompt.json` (sha256 of every copied file). `TASK.md` names no path outside the run folder: not the repository, not this skill, not `video-measure` (only the lock runner, when given).
- The agent's rules in `TASK.md`: save the episode at `<skill id>/episodes/ep-001/` (`final.webm`, `measure/`, `scorecard.json`), log every command to `logs/commands.txt`, write where it got stuck to `NOTES.md`, fix the episode and never the targets, `reference/`, `measure/`, `check.py` or `scorecard.py`, use no tool outside the folder, ask nothing.
- Give the fresh agent the task only: never your notes, the trial episode's scene code or hints on where things are.
- `grade` checks, one line each: `video` (a finished webm), `scorecard` (the agent's card passes the G2 rule below), `measurer-intact` (the copy's check, scorecard, `reference/` and `measure/` unchanged), `rescore` (the copy measures the webm again, and for a format with section targets also the sections of the `timeline.json` beside it with its `check.py measure-sections` (no timeline: the section rows stay unmeasured, a fail, and the output says why); or with `--measure reuse` re-scores the agent's measure; the same rule), `outside-tools` (no file the agent made names a path of `video-measure`, `video-forge` or the repository). It writes `validate.json` and ends `VALIDATE PASS|FAIL fail=<n>`.
- Counts in `scorecard` and `rescore` follow the G2 rule: pass when fail ≤ allowed, defects 0 and unmeasured 0 (`validate.py grade -h`). The full last line is `VALIDATE PASS|FAIL fail=<n> allowed=<k> caution=<m> defects=<d> unmeasured=<u>`; `gate.py g4` ends `G4 PASS|FAIL` with the same counts.
- With `--lock-runner`, `validate.py` calls that runner itself around its heavy steps. Do not wrap `validate.py` (or a script that runs it) in the same lock runner as well: the same lock taken twice waits for itself forever.
- Where the agent got lost, fix the skeleton documents (`skeleton/*.tmpl`), re-assemble, and run again (one retry per format).

## 5. G5 person

Passes on the `record.json` of a final round (`round-record/1`) with `by.kind: human` and an answer that is not `none`, or `{"by": {"kind": "human"}, "approved": true}`. No record, or a stand-in's record: `G5 PENDING human` (exit 1). A stand-in's approval is never a pass.

## 6. `gate.py all`

Runs G1 to G5 into one table (gate, verdict, last line), writes `gates.json` (default `EP/gates.json`, else `RUN/gates.json`) and ends `ALL PASS|FAIL <passed>/5`; exit 0 only when all five pass.

## 7. Regressions: `regress.py`

Is a new scorecard no worse than a baseline scorecard? Both are `check.py --json` cards scored against the same target file and set (else exit 2).

```bash
python3 -I $VF/regress.py base.json new.json [--tol 0.10] [--profile <video-measure dir>/profiles/vertical-short.json] [-o regress.md] [--json regress.json]
```

The new card passes when (1) it has no more rows outside their range than the baseline (`fail_base`, `fail_new` count caution and fail rows alike: regress ignores the three-level reading) and (2) every row the baseline measured is, in the new card, inside its range or within `tol x |baseline|` of the baseline (a baseline of 0 needs exactly 0). Rows without a target are held to the same `±tol`, except under `--profile`: a row without a target whose metric has a one-sided defect limit in the profile (true peak at most `universal.true_peak_max`) is judged by that limit: inside passes (`한계 안`); outside passes only when the baseline was outside too and the new value is not worse. A measured baseline row that is unmeasured or missing in the new card is bad. Last line `REGRESS PASS|FAIL fail_base=N fail_new=M rows_bad=K`.

Use it when the engine, a knob or the measurer changes and an earlier episode must not get worse. Like every verdict here, the tolerance is not widened to pass.
