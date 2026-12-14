# hanwoo-skills

영상 측정·편집과 세로 숏폼(유튜브 쇼츠·릴스·틱톡) 제작용 [Claude Code](https://claude.com/claude-code) 스킬 모음.

셋은 한 가지 생각을 공유한다 — **편집 품질은 "느낌"이 아니라 잰 숫자에서 나온다.**
잘 되는 영상을 프레임 단위로 재서 숫자로 바꾸고, 그 숫자를 목표로 만든 뒤, 같은 측정기로 다시 재서 나란히 놓는다.
`sagungi-short`는 한국어로, `video-measure`와 `video-edit`는 영어로 쓰여 있다(한국어 안내는 `skills/video-measure/README.ko.md`, `skills/video-edit/README.ko.md`).

| 스킬 | 하는 일 |
|---|---|
| [`video-measure`](skills/video-measure) | 영상과 레퍼런스의 수치를 **재고 견주기만** 한다. 화면비를 가리지 않는다. 화면 리듬·자막·음량, 그림 문법, 목소리, 대본 틀, 샷별 카메라 움직임을 재고, 프로필의 결함 기준과 레퍼런스에 견준 검수표를 낸다 |
| [`video-edit`](skills/video-edit) | 있는 영상을 진단하고·고치고, 새 편집을 만들고·검수하는 **범용** 도구. 프로필(`vertical-short` `landscape` `square`)을 먼저 정한다. 자막 생성기, 부품 보드. 측정은 `video-measure`를 부른다 |
| [`sagungi-short`](skills/sagungi-short) | 대본과 캐릭터로 **질문형 설명 쇼츠** 한 편을 끝까지 만든다. 화면 틀·캐릭터·그림 부품·타임라인·믹스·webm |

## video-measure

재기만 하는 스킬이다. 편집하지 않고, 합성하거나 생성하지 않는다. 화면 크기와 fps는 영상에서 읽어 `measure.json`과 새 도구의 결과에 적고, 결함 기준은 프로필(`vertical-short` `landscape` `square`)에서 읽는다. 근거가 없는 기준은 지어내지 않고 "기준 없음"으로 둔다.

```bash
S=skills/video-measure/scripts
kit() { python3 -I $S/shorts_kit.py "$@"; }

python3 -I $S/doctor.py                                   # 의존 점검과 고치는 법
kit still 우리영상.mp4 --at 5 --grid -o grid.png          # 자막 띠 좌표를 먼저 읽는다(그 영상의 캔버스 px. 아래 좌표는 예시다)
kit measure 우리영상.mp4 --out m/v1 --label v1 --caption-roi 0:1340:1080:220 --ink-max 90
kit measure 레퍼런스.mp4 --out m/R1 --label R1 --caption-roi 0:1150:1080:250 --ink-min 200
kit score m/v1 --refs m/R1 m/R2 -o m/v1/scorecard.md      # 나란히 놓기
```

fps가 다른 영상끼리는 둘 다 `--fps N`으로 같은 fps에 맞춰 잰 뒤에 견준다.

| 도구 | 명령 |
|---|---|
| `shorts_kit.py` | `measure` `score` `ambient` `shots` `layout` `still` `sheet` `strip` `compare` `track` `roi` `contrast` `colors` `onsets` `sync` `bbox` `probe` `scan` `audio` |
| `art_kit.py` | `zones` `textrows` `artbox` `stroke` `camera` |
| `sound_kit.py` | `voice` `voice-rank` `ab` `music` `music-rank` |
| `script_kit.py` | `transcribe` `structure` `slots` `segments` |
| `refs.py` | `fetch` `list` |
| `align_words.py` `selftest.py` `doctor.py` | 낱말 시각 뽑기, 합성 영상 시험, 의존 점검 |

`shorts_kit.py`는 ffmpeg와 파이썬 표준 라이브러리만 쓴다. 나머지 도구가 쓰는 패키지(numpy, praat-parselmouth, faster-whisper, yt-dlp)는 쓸 때만 `uv run -q --no-project --with …`로 얹는다.
어떤 도구로 만든 영상이든 완성 파일만 있으면 잴 수 있다.
목소리는 수치만 낸다. 복제에 쓸 수 있는 것은 만들지 않는다.

## video-edit

문제를 두 가지로 갈라 다룬다.

| | 결함 | 스타일 |
|---|---|---|
| 예 | 자막이 말보다 늦다, 글자가 배경에 묻힌다, 컷 사이 검정 프레임, 음량 초과 | 자막이 몇 초마다 바뀌나, 컷 빠르기, 색과 서체, 음악 분위기 |
| 기준 | 취향과 무관. 프로필 파일(`video-measure/profiles/<프로필>.json`). 근거가 없는 항목은 "기준 없음" | 레퍼런스에서 잰 값. 기본값은 세로 숏폼 프로필에만 있고, 가로·정사각은 "없음(레퍼런스를 재야 한다)" |
| 누가 정하나 | 묻지 않고 고친다 | 사람이 고른다 |

측정은 `video-measure`가 한다. 전달 스크립트는 없다: `video-edit`의 문서는 옆 폴더 `video-measure`의 `scripts/shorts_kit.py`와 `scripts/align_words.py`를 바로 부른다(`kit() { timeout 300 python3 -I <video-measure 폴더>/scripts/shorts_kit.py "$@"; }`).
자막은 `captions.py`(묶기·검사·ASS), 부품 라이브러리는 `board.py`. 둘 다 ffmpeg와 파이썬 표준 라이브러리만 쓴다.

흐름 네 가지(있는 영상 개선 / 레퍼런스 해부 / 새 편집 / 브랜딩)와 자막 흐름, 규칙(공통 결함 규칙과 세로 숏폼 프로필의 규칙)·검수·도구 설명이
`references/` 에 나뉘어 있다. 필요한 것만 그때 읽는다.

## sagungi-short

한국어 설명 쇼츠의 한 포맷 — 밝은 배경, 영상 내내 고정된 질문 제목 칩, 가운데 평면 2D 그림,
배경 상자 없는 가운데 자막, 끝 화면·구독 유도·출처 띠 없음 — 을 숫자로 재현한다.

```
대본 → 내레이션(5.9~6.1자/초) → 타임라인 → 장면 코드 → 스틸 → 미리보기 → 렌더 → 믹스 → webm → 검수
```

`runtime/stage.js` 가 화면 틀을 전부 맡는다. 제목 칩, 배경 그라데이션, 자막 두 줄 배치,
낱말 시각으로 자막 고르기, 그림 크기 맞춤, 자막 묶음마다 그림 한 번 '툭', 끝 박자.
장면 코드는 **그림과 그 움직임만** 쓰면 된다.

```js
import { stage, clamp, eo } from './runtime/stage.js';
import { character } from './runtime/character.js';
import { doc, certificate, arrow, question } from './runtime/parts.js';

export async function init(THREE, renderer, tl) {
  const st = stage(tl, { chip: ['윗줄', ['왼쪽 ', '강조', ' 나머지']] });
  const L = {}, A = {};
  { const p = st.layer(L, 'intro'); /* 그린다 */ }
  function anim(ev, local) { const p = eo(clamp(local / st.MOVE)); /* ... */ }
  return st.mount(L, anim);
}
```

목표 수치는 `reference/numbers.json` 에 있다 — 배치 좌표, 자막 유지, 정지 비율, 말 속도,
음량, 음악의 주파수 분포까지. 대본 틀은 `reference/script-rules.md`.

**그림은 자동으로 안 나온다.** 문장마다 무엇을 그릴지는 사람이 정한다.
`runtime/parts.js` 창고(문서·인증서·건물·봉투·화살표·꼬리표·전후비교·엇갈린 섬유·수조·물음표)에서
골라 조립하고, 없으면 그 편에서 새로 그린다.

## 까는 법

```bash
git clone https://github.com/SeongwoongCho/hanwoo-skills
cd hanwoo-skills
tools/install-skills.sh                         # skills/ 아래 전부를 ~/.claude/skills/ 로 복사한다(이미 있으면 저장소의 .backups 에 사본을 남긴다)
tools/install-skills.sh video-measure           # 하나만
tools/install-skills.sh --dry-run               # 무엇을 할지만 본다
```

프로젝트에만 쓰려면 `tools/install-skills.sh --target <프로젝트>/.claude/skills` 로 넣는다.
`video-edit` 의 측정 명령은 옆 폴더의 `video-measure` 를 부른다. 둘을 같은 폴더에 설치한다.

필요한 것: `ffmpeg`, `ffprobe`, `python3`. 수치 계산·음성 분석·음성 인식·내려받기에 쓰는 패키지는 `uv run -q --no-project --with …` 로 쓸 때만 얹는다.
무엇이 빠졌는지는 `python3 -I skills/video-measure/scripts/doctor.py` 가 고치는 법과 함께 알려 준다.
시험은 `tools/test.sh core`(표준 라이브러리만), `tools/test.sh full`(numpy·praat 를 `uv` 로 얹고 합성 영상 시험까지)로 돌린다.
`sagungi-short` 의 장면 코드는 헤드리스 브라우저로 프레임을 찍는 렌더 경로를 전제로 한다.

## 레퍼런스에 대해

`sagungi-short` 의 수치는 공개된 한국어 설명 쇼츠 4편을 프레임 단위로 재서 얻었다.
**가져온 것은 숫자뿐이다.** 그 채널의 화면·소리·글꼴·로고·마스코트는 이 저장소에 없고,
결과물에도 넣지 않는다. 캐릭터는 직접 그린다.

내레이터의 실제 목소리도 복제하지 않는다. 잰 성질(음높이 f0, 말 속도, 쉼 비중)만 맞춘다.

## 라이선스

MIT. [LICENSE](LICENSE) 참고.
