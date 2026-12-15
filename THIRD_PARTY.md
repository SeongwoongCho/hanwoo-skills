# Third-party software, models and assets

The repository's own code is MIT ([LICENSE](LICENSE)). The items below are not ours. Licences were checked only from files available locally (licence files and headers in this repository, package metadata in the uv cache, licence files in the model and browser caches). "not verified" means no local file confirmed it; it is not a claim either way.

## Bundled in this repository

| Name | Version | Where | Used for | Licence | Conditions | How checked |
|---|---|---|---|---|---|---|
| three.js (`three.module.min.js`) | 0.169.0 | `skills/video-forge/engine/vendor/three/` | 3D render family of `video-forge` and the format skills it builds | MIT | keep the copyright notice and licence text (`LICENSE` next to it) | `LICENSE` and the `@license` header of the file |
| Do Hyeon font (`DoHyeon-Regular.ttf`) | not recorded | `skills/video-forge/engine/fonts/` | caption and title text in rendered videos | SIL Open Font License 1.1 | ship `OFL.txt` with the font; the font may not be sold by itself; modified versions may not use a Reserved Font Name; the font stays under OFL (the repository's MIT does not apply to it) | `OFL.txt` next to it; sha256 recorded in `SHA256SUMS` |

No other third-party code, font or media file is tracked (searched for licence files, font files, minified and vendored code).

## Fetched on first use (not in this repository)

| Name | Used by | Licence | Conditions | How checked |
|---|---|---|---|---|
| numpy (2.4.6 in the local cache) | `art_kit.py`, `sound_kit.py`, `selftest.py`, `video-forge` tools, through `uv run --no-project --with numpy` | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | notices | uv cache metadata |
| praat-parselmouth (0.4.7) | `sound_kit.py voice` (pitch and voice measures) | GPLv3 or later | used as a separate package at run time, not bundled or modified here; redistributing it would bring GPL terms | uv cache metadata |
| faster-whisper (1.2.1) | `script_kit.py transcribe`, `align_words.py` | MIT | notice | uv cache metadata |
| ctranslate2 (4.9.1), huggingface_hub (2.5.0) | pulled in by faster-whisper | MIT; Apache-2.0 | notices | uv cache metadata |
| speech model `Systran/faster-whisper-small` | `script_kit.py transcribe` | not verified | not verified | no licence file in the local Hugging Face cache |
| speech model `mobiuslabsgmbh/faster-whisper-large-v3-turbo` | `align_words.py` (default model) | not verified | not verified | no licence file in the local Hugging Face cache |
| yt-dlp (2026.11.23) | `refs.py` with a URL, `video-forge` `channel.py` (metadata only) | Unlicense | downloading other people's videos is the user's responsibility | uv cache metadata |
| supertonic (Python package, 1.3.1) | narration in format skills (`voice_engines.py`), through `uv run --no-project --with supertonic` | MIT | notice | uv cache metadata |
| onnxruntime (1.32.0) | pulled in by supertonic | MIT | notice | uv cache metadata |
| Supertonic-3 speech model | default narration voice (`supertonic-3`) | BigScience Open RAIL-M (OpenRAIL-M) | use-based restrictions (Attachment A), passed on to every user. Among them (e): content may not be disseminated "without expressly and intelligibly disclaiming that the information and/or content is machine generated" — so every upload must say the narration is a synthetic (AI-generated) voice; (g): no impersonation without consent | `LICENSE` and `README.md` in the local model folder (`~/.cache/supertonic3`) |
| Node.js 22+ | `video-forge` render, JS tests | not verified | — | not checked (system program) |
| ffmpeg, ffprobe | every skill | not verified (depends on the build: LGPL or GPL) | — | not checked (system program) |
| Chromium `chromium-headless-shell` (Playwright build) or a system Chrome/Chromium | `video-forge` render | Chromium: BSD-3-Clause style (headless shell build's `LICENSE.headless_shell`); Google Chrome: Google's terms | — | licence file in the local Playwright cache; Chrome not checked |
| playwright (npm, 1.62.1 in the local cache) | only to install the browser (`npx playwright install chromium-headless-shell`); not used at render time | Apache-2.0 | notice | `package.json` in the local npm cache |
| uv | starts the package-using tools | not verified | — | not checked (system program) |

## Notes

- The root `LICENSE` grants MIT for "the Software" without naming exceptions; the two bundled items above keep their own licences (MIT for three.js, OFL 1.1 for the font).
- Music is never bundled; users add their own.
