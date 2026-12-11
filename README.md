# hanwoo-skills

세로 숏폼(유튜브 쇼츠·릴스·틱톡) 제작용 [Claude Code](https://claude.com/claude-code) 스킬 모음.

둘 다 한국어로 쓰여 있고, 한 가지 생각을 공유한다 — **편집 품질은 "느낌"이 아니라 잰 숫자에서 나온다.**
잘 되는 쇼츠를 프레임 단위로 재서 숫자로 바꾸고, 그 숫자를 목표로 만든 뒤, 같은 측정기로 다시 재서 나란히 놓는다.

| 스킬 | 하는 일 |
|---|---|
| [`shorts-edit`](skills/shorts-edit) | 세로 영상을 재고·진단하고·편집·검수하는 **범용** 도구. 측정기(컷·리듬·자막 유지·싱크·대비·음량·등장 모션), 자막 생성기, 부품 보드 |
| [`sagungi-short`](skills/sagungi-short) | 대본과 캐릭터로 **질문형 설명 쇼츠** 한 편을 끝까지 만든다. 화면 틀·캐릭터·그림 부품·타임라인·믹스·webm |

## shorts-edit

문제를 두 가지로 갈라 다룬다.

| | 결함 | 스타일 |
|---|---|---|
| 예 | 자막이 말보다 늦다, 글자가 배경에 묻힌다, 컷 사이 검정 프레임, 음량 초과 | 자막이 몇 초마다 바뀌나, 컷 빠르기, 색과 서체, 음악 분위기 |
| 기준 | 취향과 무관. `assets/baseline.json` | 레퍼런스에서 잰 값 |
| 누가 정하나 | 묻지 않고 고친다 | 사람이 고른다 |

```bash
kit() { python3 -I skills/shorts-edit/scripts/shorts_kit.py "$@"; }

kit still 우리영상.mp4 --at 5 --grid -o grid.png          # 자막 띠 좌표를 먼저 읽는다
kit measure 우리영상.mp4 --out m/v1 --label v1 --caption-roi 0:1340:1080:220 --ink-max 90
kit measure 레퍼런스.mp4 --out m/R1 --label R1 --caption-roi 0:1150:1080:250 --ink-min 200
kit score m/v1 --refs m/R1 m/R2 -o m/v1/scorecard.md      # 나란히 놓기
```

명령: `measure` `score` `shots` `layout` `still` `sheet` `strip` `compare` `track` `roi`
`contrast` `colors` `onsets` `sync` `bbox` `probe` `scan` `audio`.
자막은 `captions.py`(묶기·검사·ASS), 부품 라이브러리는 `board.py`, 낱말 시각은 `align_words.py`.

흐름 네 가지(기존 쇼츠 개선 / 레퍼런스 해부 / 새 편집 / 브랜딩)와 규칙·검수·도구 설명이
`references/` 에 나뉘어 있다. 필요한 것만 그때 읽는다.

**ffmpeg와 파이썬 표준 라이브러리만 쓴다**(낱말 시각 뽑는 `align_words.py`만 음성 인식 패키지가 필요하다).
어떤 도구로 만든 영상이든 완성 파일만 있으면 잴 수 있다.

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
cp -r hanwoo-skills/skills/* ~/.claude/skills/
```

프로젝트에만 쓰려면 `<프로젝트>/.claude/skills/` 로 넣는다.

필요한 것: `ffmpeg`, `ffprobe`, `python3`. `align_words.py` 는 `uv run --with faster-whisper` 로 돈다.
`sagungi-short` 의 장면 코드는 헤드리스 브라우저로 프레임을 찍는 렌더 경로를 전제로 한다.

## 레퍼런스에 대해

`sagungi-short` 의 수치는 공개된 한국어 설명 쇼츠 4편을 프레임 단위로 재서 얻었다.
**가져온 것은 숫자뿐이다.** 그 채널의 화면·소리·글꼴·로고·마스코트는 이 저장소에 없고,
결과물에도 넣지 않는다. 캐릭터는 직접 그린다.

내레이터의 실제 목소리도 복제하지 않는다. 잰 성질(음높이 f0, 말 속도, 쉼 비중)만 맞춘다.

## 라이선스

MIT. [LICENSE](LICENSE) 참고.
