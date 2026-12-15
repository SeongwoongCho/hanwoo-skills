# hanwoo-skills

[Claude Code](https://claude.com/claude-code) skills for measuring, editing and making videos (vertical short-form such as YouTube Shorts, Reels and TikTok, landscape and square). Korean: [README.ko.md](README.ko.md).

The skills share one idea: **editing quality comes from measured numbers, not from feel.** Measure videos that work frame by frame, turn them into numbers, use the numbers as targets, then measure the result with the same measurer and put the two side by side.

| Skill | What it does | Use it when |
|---|---|---|
| [`video-measure`](skills/video-measure) | Measures and compares only: rhythm, captions, loudness, layout, drawing grammar, voice, script structure, camera motion per shot. Scores a video against a profile's defect standards (`vertical-short`, `landscape`, `square`) and against references. Never edits or renders. | You need numbers from a video, a comparison with references or with a previous version, or a scorecard. |
| [`video-edit`](skills/video-edit) | Diagnoses, fixes, edits, captions and checks a video of any aspect ratio. Splits problems into defects (fixed without asking) and style (a person chooses). Caption tool `captions.py`, part-library board `board.py`. | You want an existing video diagnosed or improved, a new edit, captions, or a style part library from references. |
| [`video-forge`](skills/video-forge) | A meta skill: from reference videos, a character and a voice it builds a new **format skill** (spec, render engine, narration, mix, checks) and validates it on sample episodes. | You want a reusable skill that makes many videos in one measured format. |
| [`sagungi-short`](skills/sagungi-short) | An example format skill (Korean): a question-style explainer short with a fixed title chip, flat 2D drawings and centred captions, aimed at numbers measured on four reference shorts. | You want to make an episode in that format, or see what a format skill looks like. |

How they relate: `video-measure` is the measurer the others call. `video-edit` calls it from the neighbouring folder (`<skill folder>/../video-measure`). `video-forge` measures references with it and copies it into each format skill it builds (`measure/`), so a built format skill re-measures its own episodes. `sagungi-short` was made by hand before `video-forge` and points to `video-measure` for word timings and checks.

## Requirements

| Needed by | What |
|---|---|
| all | `python3` (3.9+), `ffmpeg` and `ffprobe` on PATH |
| tools that need packages | [`uv`](https://docs.astral.sh/uv/). Packages are never installed globally; they are added per run with `uv run -q --no-project --with …` |
| `video-forge` rendering | Node.js 22 or newer (the browser is driven over the DevTools protocol with Node's built-in WebSocket; no npm package is needed at run time) and a Chromium browser: `VIDEO_FORGE_CHROMIUM=/path/to/chrome`, a system Google Chrome / Chromium, or Playwright's `chromium-headless-shell` (`npx playwright install chromium-headless-shell`). The 3D family also needs WebGL in that browser. |
| `sagungi-short` | its scene code assumes a headless-browser render path that takes frames; see its `SKILL.md` |

### Downloaded on first use

Nothing is downloaded at install time. These are fetched the first time a tool needs them (into the uv cache, the Hugging Face cache, or the Playwright cache):

| What | When | Where |
|---|---|---|
| Python packages `numpy`, `praat-parselmouth`, `faster-whisper`, `yt-dlp`, `supertonic` | the first `uv run --no-project --with <package>` that needs each | uv cache |
| speech-recognition model `small` (faster-whisper, `Systran/faster-whisper-small`, about 0.5 GB) | first `script_kit.py transcribe` | Hugging Face cache |
| speech-recognition model `large-v3-turbo` (`mobiuslabsgmbh/faster-whisper-large-v3-turbo`, about 1.6 GB) | first `align_words.py` with its default model | Hugging Face cache |
| speech engine model Supertonic-3 (default narration voice of format skills) | the skills never fetch it themselves: synthesis runs with `HF_HUB_OFFLINE=1`, so the model must already be in its folder (fetched by the `supertonic` package when it runs with network access) | `~/.cache/supertonic3` (or `SUPERTONIC_CACHE_DIR`) |
| npm package `playwright` and the `chromium-headless-shell` browser | only if you choose `npx playwright install chromium-headless-shell` | npm cache, Playwright cache |

Licences and conditions of these are listed in [THIRD_PARTY.md](THIRD_PARTY.md). The narration voice (Supertonic-3, OpenRAIL-M) carries a disclosure condition: say that the narration is a synthetic (AI-generated) voice.

## Install

```bash
git clone <this repository's URL> hanwoo-skills
cd hanwoo-skills
tools/install-skills.sh                              # every skill under skills/ into ~/.claude/skills
tools/install-skills.sh video-measure video-edit     # only the ones named
tools/install-skills.sh --dry-run                    # show what it would do
tools/install-skills.sh --target <project>/.claude/skills   # another folder, e.g. one project only
tools/install-skills.sh --backups <folder>           # where replaced installs are kept (default: .backups/ in this repository)
```

The target folder defaults to `${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}`. To install for another home folder or another Claude setup, set `--target` (or `CLAUDE_SKILLS_DIR`), e.g. `tools/install-skills.sh --target /path/to/other-home/.claude/skills`. An existing `<target>/<name>` is first moved to the backups folder, so nothing is lost; `__pycache__` and `*.pyc` are not copied, and the copy is checked with `diff -r`.

Install `video-measure` in the same folder as `video-edit` and `video-forge`: they call it from the neighbouring folder.

### Check the install

```bash
python3 -I ~/.claude/skills/video-measure/scripts/doctor.py          # ffmpeg filters, Python, uv; what downloads on first use
python3 -I ~/.claude/skills/video-measure/scripts/doctor.py --deep   # also imports each optional package through uv (may download)
python3 -I ~/.claude/skills/video-forge/scripts/doctor.py            # node 22+, browser, WebGL, bundled font and three.js
```

Each prints what is missing and how to fix it. From a clone you can run the same scripts under `skills/`.

If the video-forge doctor reports no browser (for example a fresh HOME without the Playwright cache), set `VIDEO_FORGE_CHROMIUM=/path/to/chrome`, install Google Chrome, or run `npx playwright install chromium-headless-shell`.

## Quick look: video-measure

```bash
S=skills/video-measure/scripts
kit() { python3 -I $S/shorts_kit.py "$@"; }
kit still ours.mp4 --at 5 --grid -o grid.png                     # read the caption band in canvas px first
kit measure ours.mp4 --out m/v1 --label v1 --caption-roi 0:1340:1080:220 --ink-max 90
kit measure ref.mp4 --out m/R1 --label R1 --caption-roi 0:1150:1080:250 --ink-min 200
kit score m/v1 --refs m/R1 -o m/v1/scorecard.md                  # side by side
```

`shorts_kit.py` uses only ffmpeg and the Python standard library. The other tools (`art_kit.py`, `sound_kit.py`, `script_kit.py`, `refs.py`) add numpy, praat-parselmouth, faster-whisper or yt-dlp per run with `uv run -q --no-project --with …`. Voice is measured as numbers only; nothing that could clone a voice is produced.

## video-edit

Defects (captions late, text lost in the background, black frames between cuts, loudness over the limit) are judged against the profile file `video-measure/profiles/<profile>.json` and fixed without asking. Style (caption pace, cut speed, colours, music mood) comes from values measured on references, and a person chooses. A diagnosis copies its defect list from the `score` scorecard unchanged; what the tool did not print goes into a separate Observations section. Flows (improve an existing video, reference teardown, new edit, captions, branding) are in `skills/video-edit/references/`.

## Tests

```bash
tools/test.sh core     # standard library only, then the JS tests (node --test tests/js/*.test.mjs)
tools/test.sh full     # adds numpy and praat-parselmouth through uv, the synthetic-video selftest and browser tests
tools/test.sh heavy    # adds faster-whisper (downloads a speech model on first run)
tools/test.sh js       # only the JS tests
tools/test.sh core -p 'test_docs.py'   # extra arguments go to unittest discover
```

`.github/workflows/tests.yml` runs `tools/test.sh core` on push and pull request (ubuntu-latest). That workflow has not been run yet; it was written without a CI run to check it.

## About references

`sagungi-short`'s numbers were measured frame by frame on four public Korean explainer shorts. **Only numbers were taken.** No frames, sound, fonts, logos or mascots of that channel are in this repository or in the results. The narrator's real voice is not cloned; only measured properties (pitch f0, speaking rate, share of pauses) are matched.

## Licence

MIT, see [LICENSE](LICENSE). Bundled third-party files (three.js, the Do Hyeon font) keep their own licences: see [THIRD_PARTY.md](THIRD_PARTY.md).
