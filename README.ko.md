# hanwoo-skills (한국어 안내)

영상을 재고, 고치고, 만드는 [Claude Code](https://claude.com/claude-code) 스킬 모음이다(유튜브 쇼츠·릴스·틱톡 같은 세로 숏폼, 가로, 정사각). 영어 안내는 [README.md](README.md).

네 스킬은 한 가지 생각을 같이 쓴다 — **편집 품질은 "느낌"이 아니라 잰 숫자에서 나온다.** 잘 되는 영상을 프레임 단위로 재서 숫자로 바꾸고, 그 숫자를 목표로 만든 뒤, 같은 측정기로 다시 재서 나란히 놓는다.

| 스킬 | 하는 일 | 언제 쓰나 |
|---|---|---|
| [`video-measure`](skills/video-measure) | 재고 견주기만 한다: 리듬·자막·음량·배치·그림 문법·목소리·대본 틀·샷별 카메라 움직임. 프로필(`vertical-short` `landscape` `square`)의 결함 기준과 레퍼런스에 견준 검수표를 낸다. 편집·렌더는 하지 않는다. | 영상의 수치, 레퍼런스나 이전 판과의 비교, 검수표가 필요할 때 |
| [`video-edit`](skills/video-edit) | 화면비를 가리지 않고 영상을 진단·수정·편집·자막·검수한다. 문제를 결함(묻지 않고 고친다)과 스타일(사람이 고른다)로 가른다. 자막 도구 `captions.py`, 부품 보드 `board.py`. | 있는 영상의 진단·개선, 새 편집, 자막, 레퍼런스에서 스타일 부품 라이브러리를 만들 때 |
| [`video-forge`](skills/video-forge) | 메타 스킬. 레퍼런스 영상·캐릭터·목소리로 새 **포맷 스킬**(사양·렌더 엔진·내레이션·믹스·검수)을 만들고 견본 편으로 확인한다. | 한 포맷으로 여러 편을 만드는 재사용 스킬이 필요할 때 |
| [`sagungi-short`](skills/sagungi-short) | 포맷 스킬의 예(한국어). 고정 제목 칩, 평면 2D 그림, 가운데 자막의 질문형 설명 쇼츠를 레퍼런스 쇼츠 4편에서 잰 수치를 목표로 만든다. | 그 포맷의 한 편을 만들 때, 포맷 스킬이 어떻게 생겼는지 볼 때 |

관계: `video-measure`는 다른 스킬이 부르는 측정기다. `video-edit`는 옆 폴더(`<스킬 폴더>/../video-measure`)에서 바로 부른다. `video-forge`는 레퍼런스를 이것으로 재고, 만드는 포맷 스킬마다 사본(`measure/`)을 넣어 그 스킬이 자기 편을 다시 잴 수 있게 한다. `sagungi-short`는 `video-forge`보다 먼저 손으로 만든 것이고, 낱말 시각과 검수에 `video-measure`를 가리킨다.

## 필요한 것

| 쓰는 곳 | 무엇 |
|---|---|
| 전부 | `python3`(3.9 이상), PATH에 `ffmpeg`와 `ffprobe` |
| 패키지가 필요한 도구 | [`uv`](https://docs.astral.sh/uv/). 패키지를 전역에 설치하지 않고 실행마다 `uv run -q --no-project --with …`로 얹는다 |
| `video-forge` 렌더 | Node.js 22 이상(브라우저를 Node 내장 WebSocket으로 DevTools 프로토콜로 직접 몬다. 실행 때 npm 패키지는 필요 없다)과 Chromium 브라우저: `VIDEO_FORGE_CHROMIUM=/브라우저/경로`, 시스템의 Google Chrome·Chromium, 또는 Playwright의 `chromium-headless-shell`(`npx playwright install chromium-headless-shell`). 3D 계열은 그 브라우저에 WebGL도 있어야 한다. |
| `sagungi-short` | 장면 코드는 헤드리스 브라우저로 프레임을 찍는 렌더 경로를 전제로 한다(`SKILL.md` 참고) |

### 처음 쓸 때 내려받는 것

설치할 때는 아무것도 내려받지 않는다. 도구가 처음 필요로 할 때 uv 캐시, Hugging Face 캐시, Playwright 캐시로 받는다.

| 무엇 | 언제 | 어디 |
|---|---|---|
| 파이썬 패키지 `numpy`, `praat-parselmouth`, `faster-whisper`, `yt-dlp`, `supertonic` | 그 패키지가 필요한 첫 `uv run --no-project --with <패키지>` | uv 캐시 |
| 음성 인식 모델 `small`(faster-whisper, `Systran/faster-whisper-small`, 약 0.5 GB) | 첫 `script_kit.py transcribe` | Hugging Face 캐시 |
| 음성 인식 모델 `large-v3-turbo`(`mobiuslabsgmbh/faster-whisper-large-v3-turbo`, 약 1.6 GB) | 기본 모델로 부른 첫 `align_words.py` | Hugging Face 캐시 |
| 음성 엔진 모델 Supertonic-3(포맷 스킬의 기본 내레이션 목소리) | 스킬이 직접 받지 않는다. 합성은 `HF_HUB_OFFLINE=1`로 돌아서 모델이 미리 그 폴더에 있어야 한다(`supertonic` 패키지가 네트워크가 있을 때 받는다) | `~/.cache/supertonic3`(또는 `SUPERTONIC_CACHE_DIR`) |
| npm 패키지 `playwright`와 `chromium-headless-shell` 브라우저 | `npx playwright install chromium-headless-shell`을 고른 경우에만 | npm 캐시, Playwright 캐시 |

라이선스와 조건은 [THIRD_PARTY.md](THIRD_PARTY.md)에 있다. 내레이션 목소리(Supertonic-3, OpenRAIL-M)에는 표시 조건이 있다: 내레이션이 합성(AI 생성) 목소리라고 밝힌다.

## 설치

```bash
git clone <이 저장소 주소> hanwoo-skills
cd hanwoo-skills
tools/install-skills.sh                              # skills/ 아래 전부를 ~/.claude/skills 로
tools/install-skills.sh video-measure video-edit     # 이름 준 것만
tools/install-skills.sh --dry-run                    # 무엇을 할지만 본다
tools/install-skills.sh --target <프로젝트>/.claude/skills   # 다른 폴더(한 프로젝트에만 등)
tools/install-skills.sh --backups <폴더>             # 바꿔 넣을 때 옛 설치를 둘 곳(기본: 이 저장소의 .backups/)
```

설치 폴더의 기본값은 `${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}`다. 다른 HOME이나 다른 Claude 설정에 설치하려면 `--target`(또는 `CLAUDE_SKILLS_DIR`)을 준다. 예: `tools/install-skills.sh --target /다른/홈/.claude/skills`. 이미 있는 `<대상>/<이름>`은 먼저 백업 폴더로 옮기므로 잃지 않는다. `__pycache__`와 `*.pyc`는 복사하지 않고, 복사한 뒤 `diff -r`로 확인한다.

`video-edit`와 `video-forge`는 옆 폴더의 `video-measure`를 부르므로 같은 폴더에 설치한다.

### 설치 뒤 확인

```bash
python3 -I ~/.claude/skills/video-measure/scripts/doctor.py          # ffmpeg 필터·파이썬·uv, 처음 쓸 때 받을 것
python3 -I ~/.claude/skills/video-measure/scripts/doctor.py --deep   # 선택 패키지마다 uv로 import 해 본다(내려받을 수 있다)
python3 -I ~/.claude/skills/video-forge/scripts/doctor.py            # node 22+, 브라우저, WebGL, 묶어 넣은 글꼴과 three.js
```

빠진 것마다 고치는 법을 알려 준다. 저장소에서는 `skills/` 아래의 같은 스크립트를 돌리면 된다.

video-forge doctor가 브라우저가 없다고 하면(예: Playwright 캐시가 없는 새 HOME) `VIDEO_FORGE_CHROMIUM=/브라우저/경로`를 주거나, Google Chrome을 설치하거나, `npx playwright install chromium-headless-shell`을 돌린다.

## 빠르게 보기: video-measure

```bash
S=skills/video-measure/scripts
kit() { python3 -I $S/shorts_kit.py "$@"; }
kit still ours.mp4 --at 5 --grid -o grid.png                     # 자막 띠를 캔버스 픽셀로 먼저 읽는다
kit measure ours.mp4 --out m/v1 --label v1 --caption-roi 0:1340:1080:220 --ink-max 90
kit measure ref.mp4 --out m/R1 --label R1 --caption-roi 0:1150:1080:250 --ink-min 200
kit score m/v1 --refs m/R1 -o m/v1/scorecard.md                  # 나란히 견준다
```

`shorts_kit.py`는 ffmpeg와 파이썬 표준 라이브러리만 쓴다. 다른 도구(`art_kit.py`, `sound_kit.py`, `script_kit.py`, `refs.py`)는 실행마다 `uv run -q --no-project --with …`로 numpy, praat-parselmouth, faster-whisper, yt-dlp를 얹는다. 목소리는 숫자로만 재고, 목소리를 복제할 수 있는 것은 만들지 않는다.

## video-edit

결함(자막이 늦음, 배경에 묻힌 글자, 컷 사이 검은 프레임, 한계를 넘은 음량)은 프로필 파일 `video-measure/profiles/<프로필>.json`에 견주어 판정하고 묻지 않고 고친다. 스타일(자막 속도, 컷 속도, 색, 음악 분위기)은 레퍼런스에서 잰 값으로 정하고 사람이 고른다. 진단의 결함 목록은 `score` 검수표에서 그대로 옮기고, 도구가 내지 않은 것은 따로 둔 관찰 절에 적는다. 흐름(있는 영상 개선, 레퍼런스 해체, 새 편집, 자막, 브랜딩)은 `skills/video-edit/references/`에 있다.

## 시험

```bash
tools/test.sh core     # 표준 라이브러리만, 이어서 JS 시험(node --test tests/js/*.test.mjs)
tools/test.sh full     # uv로 numpy·praat-parselmouth를 얹고 합성 영상 시험과 브라우저 시험까지
tools/test.sh heavy    # faster-whisper까지(처음에는 음성 모델을 내려받는다)
tools/test.sh js       # JS 시험만
tools/test.sh core -p 'test_docs.py'   # 뒤의 인자는 unittest discover로 간다
```

`.github/workflows/tests.yml`이 push와 pull request마다 `tools/test.sh core`를 돌린다(ubuntu-latest). 이 워크플로는 아직 한 번도 돌려 보지 못했다.

## 레퍼런스에 대해

`sagungi-short`의 수치는 공개된 한국어 설명 쇼츠 4편을 프레임 단위로 재서 얻었다. **가져온 것은 숫자뿐이다.** 그 채널의 화면·소리·글꼴·로고·마스코트는 이 저장소에도 결과물에도 없다. 내레이터의 실제 목소리는 복제하지 않고, 잰 성질(음높이 f0, 말 속도, 쉼 비중)만 맞춘다.

## 라이선스

MIT. [LICENSE](LICENSE) 참고. 묶어 넣은 남의 파일(three.js, Do Hyeon 글꼴)은 각자의 라이선스를 따른다: [THIRD_PARTY.md](THIRD_PARTY.md).
