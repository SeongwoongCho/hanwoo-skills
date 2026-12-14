# video-measure (한국어 안내)

영상과 레퍼런스의 수치를 재고 견주는 스킬이다. **재기만 한다.** 편집하지 않고, 렌더하지 않고, 합성하거나 생성하지 않는다.

- 화면비를 가리지 않는다(세로·가로·정사각). 화면 크기와 fps는 영상에서 읽고, `measure.json`과 새 도구의 결과에 `canvas`(폭·높이·fps)로 같이 적는다.
- 좌표는 그 영상의 캔버스 px, 프레임 수는 그 영상의 fps 기준이다.
- 있는 영상을 진단하고 편집하는 흐름은 `video-edit`에 있고, 레퍼런스에서 포맷 스킬을 만드는 일은 `video-forge`(만드는 중)의 몫이다. 두 스킬 모두 측정은 이 스킬을 부른다.

문서는 영어가 기본이다. 이 파일은 한국어로 길을 잡아 주는 안내이고, 자세한 것은 아래 "영어 문서"의 파일에 있다.

## 설치

저장소 루트에서:

```bash
tools/install-skills.sh video-measure          # 기본 설치 폴더(~/.claude/skills)로 복사한다. 이미 있으면 저장소의 .backups 에 사본을 남기고 덮어쓴다
tools/install-skills.sh --dry-run              # 무엇을 할지만 본다
tools/install-skills.sh --target <폴더>        # 다른 폴더(프로젝트의 .claude/skills 등)에 설치한다
```

`video-edit`를 같이 쓰려면 둘을 같은 폴더에 설치한다. `video-edit`의 문서는 측정 명령을 옆 폴더의 `video-measure`(`<video-edit 폴더>/../video-measure`)에서 바로 부른다.

필요한 것은 `ffmpeg`, `ffprobe`, `python3`다. 수치 계산·음성 분석·음성 인식·내려받기에 쓰는 패키지(numpy, praat-parselmouth, faster-whisper, yt-dlp)는 설치하지 않고 쓸 때만 `uv run -q --no-project --with …`로 얹는다. `--no-project`를 빼면 `pyproject.toml`이 있는 폴더에서 돌릴 때 uv가 그 프로젝트에 `.venv`와 `uv.lock`을 만든다. 무엇이 빠졌는지는 `doctor.py`가 고치는 법과 함께 알려 준다. 필수 항목(Python, ffmpeg와 ffprobe와 그 필터, 스킬 자체 파일)이 빠지면 종료 코드 1이다. 이 패키지들은 `doctor.py --deep`으로만 점검하는데, 이때 패키지를 내려받을 수 있으니 돌리기 전에 그렇게 말해 둔다.

## 빠른 시작

`<스킬 폴더>`는 `SKILL.md`가 있는 폴더다.

```bash
S=<스킬 폴더>/scripts; kit() { timeout 300 python3 -I $S/shorts_kit.py "$@"; }
python3 -I $S/doctor.py                                                   # 1. 의존 점검. 빠진 것마다 고치는 법이 한 줄씩 나온다
kit still 영상.mp4 --at 5 --grid -o grid.png                              #    자막 띠의 좌표를 측정선에서 읽는다(그 영상의 캔버스 px)
kit measure 영상.mp4 --out m/v1 --label v1 --caption-roi X:Y:W:H --ink-min 200 --fps 30   # 2. 한 편을 통째로 잰다(밝은 글자 --ink-min, 어두운 글자 --ink-max)
kit measure 레퍼런스.mp4 --out m/R1 --label R1 --caption-roi X:Y:W:H --ink-min 200 --fps 30   #    견줄 영상은 모두 같은 --fps(가장 낮은 fps, 보통 프로필의 30)로 잰다
kit score m/v1 --refs m/R1 -o m/v1/scorecard.md                           # 3. 기준·레퍼런스와 나란히 놓은 검수표
python3 -I $S/selftest.py                                                 # 측정기가 정답을 되찾는지(합성 영상 시험)
```

- 명령 전체를 변수에 담아 `$KIT measure …`처럼 쓰지 않는다(zsh에서 실패한다). 함수로 두거나 매번 전체를 적는다.
- `shorts_kit.py`가 내는 글과 검수표는 한국어이고, 새 도구(`art_kit.py` `sound_kit.py` `script_kit.py` `refs.py` `selftest.py` `doctor.py`)가 내는 글은 영어다.
- fps가 다른 두 영상의 리듬 값(멈춘 구간, 잔잔한 프레임, 변화 사건, 분당 컷)은 그대로 견주지 않는다. 둘 다 `--fps N`(둘 가운데 낮은 fps)으로 잰다. 같은 영상도 59.94fps로 잰 값과 30fps로 내려 잰 값이 10~20% 다르다. 원본보다 높은 `--fps`는 종료 코드 2로 멈춘다. `score`는 `--refs`/`--prev`의 격자가 우리 측정과 다르면 `격자가 다르다` 줄을, fps 기록이 없는 측정이 있으면 `격자를 알 수 없다` 줄을 더한다(경고만. 1% 안, 곧 59.94와 60은 같은 격자로 본다).
- 종료 코드 0은 "돌았다"는 뜻이지 값이 다 있다는 뜻이 아니다. 값을 쓰기 전에 결과의 `unmeasured`(못 잰 까닭, 값은 `null`)와 `warnings`, 명령별 깃발 키(`suspect` `partial` `clipped` 등)를 먼저 본다. 1은 점검 실패(`doctor.py`, `selftest.py`), 2는 잘못된 인자·입력이다. 명령별 표는 `references/commands.md`의 "When a tool cannot measure" 절에 있다.

## 명령 표

| 도구 | 필요한 것 | 명령 | 재는 것 |
| --- | --- | --- | --- |
| `shorts_kit.py` | ffmpeg, 표준 라이브러리 | `measure` `score` `ambient` `shots` `layout` `still` `sheet` `strip` `compare` `track` `roi` `bbox` `contrast` `colors` `onsets` `sync` `probe` `scan` `audio` | 컷·변화 간격·멈춘 구간·자막 교체와 유지·싱크·대비·색·배치·등장 모션·음량과 피크·초당 변화 에너지와 느린 확대, 프로필 기준과 레퍼런스에 견준 검수표 |
| `art_kit.py` | numpy | `zones` `textrows` `artbox` `stroke` `camera` | 영상 내내 고정된 구역, 글자 행, 그림 범위, 선 굵기와 색 구조, 샷별 카메라 움직임(정지·밀기·확대·회전) |
| `sound_kit.py` | numpy (praat-parselmouth는 고르면) | `voice` `voice-rank` `ab` `music` `music-rank` | 목소리의 높이·억양 폭·빠르기·쉼·밝기, 후보를 목표와의 거리 순으로, 받은 견본을 이어 붙인 비교 파일, 말이 쉬는 틈의 음악 대역 분포 |
| `script_kit.py` | 표준 라이브러리 (`transcribe`만 faster-whisper) | `transcribe` `structure` `slots` `segments` | 받아쓰기와 낱말 시각, 문장 수·길이·말투·숫자 위치, 문장별 자리 표, 긴 포맷의 구간 경계 후보 |
| `refs.py` | 표준 라이브러리 (주소는 yt-dlp) | `fetch` `list` | 레퍼런스 한 편을 빈 폴더에 정해진 꼴로 받기, 채널·재생목록의 목록(메타데이터만) |
| `align_words.py` | faster-whisper | (명령 없음) | 말소리에서 낱말 시각 뽑기 |
| `selftest.py` `doctor.py` | 표준 라이브러리 (`camera-*` 시험은 numpy) | (명령 없음) | 합성 영상 시험, 의존 점검 |

프로필은 셋이다: `vertical-short`(세로 숏폼), `landscape`(가로), `square`(정사각). `score --profile`로 고르고, 안 주면 영상의 가로세로로 정한다. 가로와 정사각은 화면비와 무관한 기준 셋(글자 대비, 싱크 허용, 최대 피크)만 갖고, 나머지는 검수표에 "기준 없음"으로 나온다. 값을 지어내 채우지 않았다. 길이도 가른다. 180초를 넘는 영상(또는 `score --length long`)에는 숏폼에서 온 기준(첫 프레임, 첫 소리, 멈춘·잔잔한 구간, 끝 유지, 음량 목표, 읽기 속도, 짧은 간격의 컷 두 번)을 걸지 않고 "기준 없음"으로 낸다. 검수표의 `- 프로필: … · 길이: …` 줄에 어느 프로필과 어느 길이로 채점했는지가 적힌다.

## 한계

- 실사나 그레인이 있는 영상에서는 "멈춘 구간"과 "잔잔한 구간"이 잡히지 않는다.
- "멈춘 구간"은 변화량이 문턱 아래라는 뜻이지 프레임이 똑같다는 뜻이 아니다. 압축 잡음과 아주 느린 움직임을 가르지 못한다.
- 글자는 밝기로만 가린다. 배경이 글자만큼 밝거나 색으로만 구별되는 요소는 틀리게 잡힌다. `strip`으로 눈으로 확인한다.
- 카메라가 계속 움직이는 화면(3D)에서는 멈춘 구간과 변화 사건이 뜻을 잃는다. `ambient`와 `camera`를 쓴다. `camera`가 `unknown`으로 낸 샷은 사람이 적는다. 화각·조명·재질은 재지 못한다.
- 목소리: 사람인지 합성인지는 판정하지 못한다. 음악이 섞인 소리에서는 낱말 구간의 높이만 믿을 만하고, 포먼트·지터·시머는 부풀어 나온다. 센 음악이 깔리면 음악의 공통 주기가 높이로 나올 수 있다(경고가 붙는다). 50ms보다 짧은 유성음은 재지 않는다. 받아쓰기는 틀릴 수 있고, 구간 경계는 후보일 뿐이라 사람이 후보(`candidates`)와 그 신호를 하나씩 보며 경계마다 확인하거나 옮기거나 지운다.
- 음악 빠르기: `--words`를 주면 양끝에서 `--pad`를 깎고도 4초 이상 남는 틈에서만 잰다. 쇼츠에는 그런 틈이 드물어 대개 `null`이다. 박이 없으면 숫자를 내지 않는다.
- `camera`는 0.4초보다 짧은 진짜 움직임을 튐으로 보고 뺄 수 있다. `ambient`는 컷이 든 1초를 바쁜 초로 센다.
- 목소리는 수치만 낸다. 복제에 쓸 수 있는 것은 만들지 않는다.
- 그림이 문장과 맞는지, 한 화면만 보고 뜻이 통하는지, 소리가 어떻게 들리는지는 어떤 명령도 판단하지 못한다.
- 지금까지 Linux 기기 한 대에서만 돌려 봤다. 목소리와 대본 도구는 한국어로만 돌려 봤다.

한계에 걸린 값은 지어내지 않고 "재지 못함"이나 "눈으로 확인"이라고 적는다.

## 영어 문서

| 파일 | 내용 |
| --- | --- |
| `SKILL.md` | 무엇을 재고 무엇을 못 재나, 프로필과 캔버스, 명령 표, 기본 순서, 같은 fps로 재는 규칙, 알려진 한계 |
| `references/commands.md` | 도구별 명령 설명과 보기, 결과 키, 낱말 시각 얻기, 도구의 한계 |
| `references/criteria.md` | 재는 기준 15개와 재는 규칙 |
| `references/voice-and-script.md` | 목소리와 대본을 재는 법과 한계 |
| `references/profiles.md` | 프로필 셋의 항목별 값과 근거, 다른 프로필과 긴 영상에 그대로 쓰는지, "기준 없음"인 까닭 |

레퍼런스 한 편 시트의 틀은 `assets/reference_sheet.template.ko.md`(한국어)와 `assets/reference_sheet.template.md`(영어)다. 둘 다 15칸이다.
