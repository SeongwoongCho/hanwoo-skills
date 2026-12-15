---
name: sagungi-short
description: 대본과 캐릭터가 주어지면 "사물궁이 잡학지식" 식 한국어 설명 쇼츠(세로 1080×1920)를 끝까지 만든다. 밝은 배경, 영상 내내 고정된 질문 제목 칩, 가운데 평면 2D 그림, 배경 상자 없는 가운데 자막, 끝 화면·구독 유도·출처 띠 없음. 레퍼런스 쇼츠 4편을 프레임 단위로 잰 수치(배치·자막 유지·정지 비율·말 속도·음량)를 그대로 목표로 쓰고, 화면 틀·캐릭터·그림 부품·타임라인·믹스·webm 스크립트가 들어 있다. 다음 경우에 쓴다 — "사물궁이 스타일로 만들어 줘", 질문형 설명 쇼츠 제작, 궁금증 해설 쇼츠, 캐릭터가 나오는 평면 2D 정보 쇼츠, 이 포맷의 새 편 제작이나 기존 편 고치기. Use to produce a Korean explainer short in the "사물궁이 잡학지식" question format from a script and a character.
---

# 사물궁이형 설명 쇼츠 만들기

대본과 캐릭터를 받아 webm까지 간다. 배치·리듬·소리는 **레퍼런스 4편을 잰 숫자**(`reference/numbers.json`)가 정하고, 사람이 정할 것은 소재·대본·캐릭터 모양·그림뿐이다.

## 이 포맷이 다른 쇼츠와 다른 점

| | 흔한 쇼츠 | 이 포맷 |
|---|---|---|
| 배경 | 어둡고 꽉 참 | **거의 흰색** 세로 그라데이션 |
| 제목 | 훅 몇 초만 | **영상 내내 고정된 질문 칩** |
| 움직임 | 쉬지 않음 | **전체의 26~48%가 완전 정지** |
| 자막 | 0.8초마다 | 1.4~2.0초 유지, 배경 상자 없음 |
| 끝 | 구독·댓글 유도 | **없다.** 마지막 자막에서 그냥 끝 |
| 대본 | "이렇게 좋다" | **단서 한 번 반드시**("단/다만/문제는") |

## 못 하는 것 · 안 하는 것

- **그림은 자동으로 안 나온다.** 문장마다 무엇을 그릴지는 사람이 정한다. `runtime/parts.js` 창고에서 골라 조립하고, 없으면 그 편에서 새로 그린다.
- **레퍼런스의 마스코트·글꼴·로고·실제 목소리는 쓰지 않는다.** 가져오는 것은 숫자뿐이다. 실존 내레이터 목소리 복제는 하지 않는다 — 음높이(f0 190Hz)·속도(5.9~6.1자/초)·쉼만 맞춘다.
- 소리를 **듣지는 못한다.** 보고에 "잰 값"이라고 밝히고 들어 볼 시각 목록을 준다.

## 차례

### 0. 상황 파악
렌더 경로가 이미 있으면 그걸 쓴다. 공용 렌더 파일(컴포지터, capture, finish)은 **허락 없이 고치지 않는다** — 이 스킬의 화면 틀은 공용 틀을 숨기고 자기 DOM을 까는 방식이라 공용 파일을 건드릴 필요가 없다. `ffmpeg`·`ffprobe` 확인. 무거운 작업은 한 번에 하나.

### 1. 대본
`reference/script-rules.md` 를 따른다. 8~11문장, 평균 42자, 질문 문장 = 제목 칩, **단서 한 번**, 끝 화면 없음. 숫자는 내레이션용으로 풀어 적는다. 자막 묶음(`caps`)의 낱말 수 합이 문장의 낱말 수와 같아야 한다.

주장마다 근거를 남긴다. 사실 확인이 필요한 소재면 장부를 따로 만든다(이 스킬은 사실 확인 도구를 포함하지 않는다).

### 2. 내레이션
목소리는 **f0 190Hz 근처**인 것을 고른다. 로컬 TTS면 후보를 같은 문장으로 뽑아 f0를 재고 가장 가까운 것을 쓴다(사람이 들어 보고 고르는 자리다 ★).

속도는 **5.9~6.1자/초**가 될 때까지 맞춘다. 한 번 뽑아 재고 `새 speed = 지금 speed × 6.0 / 잰 자수속도` 로 다시 뽑는다. 쉼은 거의 넣지 않는다(쉼 비중 1.7~3.1%).

올릴 때 AI 합성 음성임을 설명란이나 화면에 밝힌다(음성 모델의 라이선스 조건).

### 3. 타임라인
```
python3 -I scripts/build_timeline.py <대본.json> <words.json> <timeline.json> --hold 0.25
```
`words.json` 은 낱말 시각이다(`video-measure` 스킬의 `scripts/align_words.py --script` 로 만든다. 음성 인식이 필요해 `uv run -q --no-project --with faster-whisper python -I <video-measure 스킬 폴더>/scripts/align_words.py <말소리> -o words.json --script <대본.txt>` 로 돌린다. `<video-measure 스킬 폴더>` 는 그 스킬의 `SKILL.md` 가 있는 폴더다). 장면 경계와 자막 묶음이 한 정렬에서 나오므로 싱크가 어긋나지 않는다.

### 4. 장면 코드
`example/example-scene.js` 를 본뜬다.

```js
import { stage, S, g_, clamp, eo, sm, pr, lerp } from '<이 스킬>/runtime/stage.js';
import { character } from '<이 스킬>/runtime/character.js';
import { doc, certificate, building, arrow, question, C } from '<이 스킬>/runtime/parts.js';

export async function init(THREE, renderer, tl) {
  const st = stage(tl, { chip: ['윗줄', ['왼쪽 ', '강조', ' 나머지']] });
  const L = {}, A = {};
  { const p = st.layer(L, 'intro'); /* 그린다. A.intro 에 움직일 조각을 담는다 */ }
  function anim(ev, local) { const p = eo(clamp(local / st.MOVE)); /* ... */ }
  return st.mount(L, anim);
}
```

틀이 알아서 하는 것: 제목 칩, 배경 그라데이션, 자막 두 줄 배치, 낱말 시각으로 자막 고르기, 그림 크기 맞춤, **자막 묶음마다 그림 한 번 '툭'**, 끝 박자.

지켜야 할 것:
- **좌표는 서로의 비율만 맞추면 된다.** 크기 맞춤이 820×1000 칸에 채운다
- 움직임은 `local / st.MOVE` 로 쓴다. 뒤 22%는 저절로 멈춘다
- **SVG `<g>` 에 CSS `transform` 을 주지 않는다.** `transform` 속성을 덮어쓴다. 속성 하나에 다 넣는다
- 멀리서 날아오는 움직임을 만들지 않는다. 크기 맞춤은 상태 7곳의 합집합으로 재지만, 너무 멀면 그림이 작아진다
- 그림이 문장과 맞는지 본다(가로·세로를 말하면 화살표도 가로·세로여야 한다)

### 5. 스틸 → 미리보기 → 최종 (★ 스틸 승인)
정지 화면 몇 장을 먼저 보여 주고, 540×960 저화질로 돌려 보고, 승인 뒤에 1080×1920을 한 번 렌더한다.

### 6. 소리
```
scripts/mix.sh <video.mp4> <narration.wav> <music.mp3> <out.mp4>
```
음악은 **110Hz 아래를 깎는다**(레퍼런스 음악은 40~80Hz가 0.7%뿐이다). 내레이션이 거의 쉬지 않는 포맷이라 덕킹은 약하게(ratio 4). 두 번 재는 loudnorm으로 **−16 LUFS / −1.5 dBTP**에 맞춘다.

음악 고르기는 ★다. 후보 곡들을 레퍼런스의 **말이 쉬는 틈** 스펙트럼과 견줘 가까운 것을 추천하되, 들어 보고 정하라고 밝힌다.

### 7. webm
```
scripts/to_webm.sh <mixed.mp4> <out.webm>            # 올리는 파일
scripts/to_webm.sh <mixed.mp4> <out-phone.webm> 540:960   # 휴대폰 확인용
```

### 8. 재고 검수
`video-measure` 스킬의 `scripts/shorts_kit.py` 로 재고 레퍼런스와 나란히 놓는다(아래의 `kit` 은 `python3 -I <video-measure 스킬 폴더>/scripts/shorts_kit.py` 다. `<video-measure 스킬 폴더>` 는 그 스킬의 `SKILL.md` 가 있는 폴더, 보통 `~/.claude/skills/video-measure`).
```
kit measure <out.webm> --out m/v1 --label v1 --caption-roi 0:1340:1080:220 --ink-max 90
kit score  m/v1 --refs <레퍼런스 측정 폴더들> -o m/v1/scorecard.md
```

맞춰야 할 값(`reference/numbers.json`):

| 항목 | 목표 |
|---|---|
| 길이 | 64~77초 |
| 자막 교체 / 유지 | 초당 0.42~0.70회 / 1.43~2.04초 |
| 멈춘 구간 | 전체의 26~48% |
| 분당 컷 | 2.8~11.7회 |
| 첫 3초 | 변화 2~9회, 움직이는 프레임 12~23% |
| 끝 화면 유지 | 0.72~1.33초 |
| 음량 / 피크 | −17.2~−15.1 LUFS / −4.0~−1.3 dBTP |

## 알려진 격차

**변화 사건이 모자란다.** 레퍼런스는 10초에 14.9~23.0회인데 이 틀로 만들면 11~13회쯤 나온다. 레퍼런스는 그림 전체가 내내 아주 느리게 확대되고(켄 번스) 그 위에 물줄기·반짝임 같은 **작은 되풀이 움직임**이 얹혀 있어서 거의 모든 프레임이 조금씩 달라진다. 우리는 장면마다 한 번 들어오고 자막마다 한 번 '툭' 할 뿐이다.

느린 확대를 넣으면 **정지 비율**(목표 26~48%)이 0으로 깨진다. 두 수치가 서로 당긴다. 메우려면 장면마다 작은 반복 애니메이션을 따로 짜야 한다 — 그게 이 포맷의 남은 숙제다.

## 파일

| 파일 | 내용 |
|---|---|
| `reference/numbers.json` | 레퍼런스 4편 측정값 전부 |
| `reference/script-rules.md` | 대본 틀, 자막 묶기 규칙, 대본 파일 모양 |
| `runtime/stage.js` | 화면 틀: 칩·배경·자막·크기 맞춤·박자·프레임 루프 |
| `runtime/character.js` | 캐릭터(얼굴·팔). 몸통 `sheet`/`scroll`/`book`, 새로 추가 가능 |
| `runtime/parts.js` | 그림 부품: 문서·인증서·건물·봉투·화살표·꼬리표·전후비교·엇갈린 섬유·수조·물음표·부스러기 |
| `example/example-scene.js` | 장면 코드 최소 예제 |
| `scripts/build_timeline.py` | 낱말 시각 → 장면 경계 + 자막 묶음 |
| `scripts/mix.sh` | 내레이션 + 저역 깎은 음악, 약한 덕킹, 두 번 재는 loudnorm |
| `scripts/to_webm.sh` | VP9 crf24 + Vorbis q6, bt709 |

측정·검수 도구는 `video-measure` 스킬에 있다(없으면 먼저 설치한다). 이 스킬은 그 위에 "사물궁이형"이라는 목표값과 틀을 얹은 것이다.
