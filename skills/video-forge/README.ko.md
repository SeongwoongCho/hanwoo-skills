# video-forge (한국어 안내)

레퍼런스 영상 3~5편(또는 채널·재생목록)을 재서 **포맷 스킬**을 만드는 메타 스킬이다. 포맷 스킬은 대본 한 편을 받아 그 포맷의 완성 영상(webm), 휴대폰 확인용, 검수표, 편집 노트, 업로드 문서 초안을 끝까지 만드는 폴더다. 그 폴더만 있으면 이 스킬도 `video-measure`도 없는 기기에서 돈다.

- 레퍼런스에서 가져오는 것은 잰 숫자와 구조뿐이다. 화면·소리·글꼴 파일·로고·마스코트·채널 이름·받아쓰기 문장은 가져오지 않는다.
- 숫자만 필요하면 `video-measure`, 영상 한 편의 진단·편집·자막이면 `video-edit`을 쓴다.

문서는 영어가 기본이다. 이 파일은 길잡이이고, 자세한 것은 `SKILL.md`와 `references/`에 있다. 도구가 내는 글도 영어다(검수표는 한국어, 고르는 화면은 포맷의 언어 `meta.lang`).

## 못 하는 것·안 하는 것

- 실사 편집 엔진이 없다. 코드로 그리는 평면 2D(`flat2d`)와 3D(`three3d`)만 렌더한다. 실사·게임 화면·화면 녹화·생성 클립이 중심이거나 내레이션이 없으면 재고 명세 초안까지만 쓰고 "렌더할 엔진 없음"으로 멈춘다.
- 남의 목소리를 복제하지 않는다. 맞추기·다듬기는 어떤 목소리의 수치로도 되고, 복제는 본인 목소리나 주인이 허락한 목소리만(허락 기록이 있어야) 된다.
- 유료 생성은 값을 보이고 확인받은 뒤에만 한다. 기본 예산은 0이다.
- 곡 파일은 권리 기록이 있을 때만 묶는다(`compile.py --music`, 노트의 `music.rights`). 레퍼런스의 곡은 넣지 않는다. 곡이 든 포맷 스킬은 재배포 조건을 확인하기 전에는 공개 저장소에 올리지 않는다.
- 곡은 조용한 도입부가 아니라 센 대목부터 깐다(`mix.py --music-start auto`, 기본값).
- 수치를 눈에 보이는 결함과 맞바꾸지 않는다: 사건 수를 채우려고 장면 가운데서 움직임을 멈췄다 잇지 않는다.
- 이번 판에 없는 것: `upgrade`, `spec diff`, `palette`, `fonts`, 설치 명령.

## 필요한 것

- `ffmpeg`, `ffprobe`, Node 22 이상과 Chromium(3D면 머리 없는 브라우저의 WebGL), `uv`.
- 이웃 스킬 `video-measure`가 같은 폴더에 있어야 한다(`<이 스킬 폴더>/../video-measure`). 재기는 전부 그쪽이 하고, 조립할 때 그 고정판 사본이 포맷 스킬에 들어간다.
- 점검: `python3 -I <이 스킬 폴더>/scripts/doctor.py --family flat2d`(보기만 하고 설치하지 않는다. 빠진 것마다 고치는 법 한 줄).

## 빠른 시작

```bash
VF=<이 스킬 폴더>/scripts
python3 -I $VF/doctor.py --family flat2d
python3 -I $VF/intake.py new forge/my-format                     # 작업 폴더와 면담 칸 열하나
python3 -I $VF/estimate.py card --work forge/my-format           # 모드별 예상 시간
# 레퍼런스를 받아 30fps 격자로 잰다(references/measure.md)
python3 -I $VF/spec.py draft --id my-format --family flat2d --profile vertical-short \
    --measures forge/my-format/refs/ref1 forge/my-format/refs/ref2 forge/my-format/refs/ref3 --out forge/my-format/spec
python3 -I $VF/compile.py forge/my-format/spec/format.json --sources forge/my-format/spec/sources.json \
    --out forge/my-format/build/my-format --measurer-hash <해시>
python3 -I $VF/gate.py g1 forge/my-format/build/my-format
```

## 흐름 요약

| 단계 | 하는 일 | 사람 |
| --- | --- | --- |
| ⓪ 준비 | `doctor`, `bench`, 작업 폴더, 예산, 모드(빠르게·보통·직접 고르기) | 모드를 고른다 |
| ① 받기 | 면담(`intake.py`), 채널이면 목록 → 표본 제안 → 확정(`channel.py`), 레퍼런스 받기 | 답하고 표본을 확정한다 |
| ② 재기 | `video-measure`로 화면·소리·목소리·대본을 30fps 격자에서 잰다 | 포맷이 둘 이상이면 고른다 |
| ③ 풀기 | `spec.py draft`로 명세 초안과 값마다의 출처, 엔진 격차와 질문 | 멈출 때 알린다 |
| ④~⑤ 방향·소재 | 질문(R0), 화면 틀·캐릭터(R1·R2), 목소리(R3: `voices.py`·`voice_tune.py`) | 견본을 보고 고른다 |
| ⑥ 조립 | `compile.py` → 포맷 스킬, `gate.py g1` | — |
| ⑦ 시험 편 준비 | 포맷 스킬로 대본·내레이션·타임라인·장면 코드 | 대본 확인 |
| ⑧ 보정 | `calibrate.py run`: 절반 크기 견본 → 재기 → 손잡이 조정(5번까지) | — |
| ⑨ 고르기 | 자막 빠르기·움직임 세기·소리 섞기(R4~R6, 보통 모드) | 고른다 |
| ⑩ 시험 편 완성 | 전체 렌더, 믹스, webm, 검수표, `gate.py g2`·`g3`, R7 | 승인 또는 고칠 곳 |
| ⑪ 독립 검증 | `validate.py prompt` → 새 에이전트 → `validate.py grade` → `gate.py g4` | — |
| ⑫ 포장 | 다시 조립, `provenance.py`, `gate.py all` | 승인(G5) |

문 다섯: G1 구조(누출·절대 경로·라이선스·측정기 사본), G2 수치(미달 ≤ 허용, 결함 0, 측정 안 됨 0), G3 재현(두 번 렌더한 프레임 해시가 같다), G4 독립 실행(G2와 같은 규칙으로 다시 채점), G5 사람의 승인. 목표·허용 폭·판정 규칙을 고쳐서 통과시키지 않는다. 못 채운 줄은 그대로 적는다.

## 검수표 읽기: 통과 / 주의 / 미달

목표 범위는 레퍼런스의 최솟값~최댓값 그대로다. 진짜 레퍼런스도 나머지와 견주면 자주 그 밖으로 나가므로, 레퍼런스별 값(`<차원>.samples`, `spec.py draft`가 남긴다)이 3개 이상인 줄은 세 단계로 읽는다.

- **통과**: 범위 안. **주의**: 범위 밖이지만 레퍼런스 값들의 95% 예측 구간 안(레퍼런스끼리도 이만큼은 다르다). **미달**: 예측 구간 밖.
- **허용 미달 수**: 레퍼런스를 한 편씩 빼고 나머지로 채점했을 때 가장 많이 나온 미달 줄 수(레퍼런스가 3편보다 적으면 0). G2·G4는 미달 ≤ 허용, 결함 0, 측정 안 됨 0이면 통과다. 허용 미달 수는 표본이 있는 줄의 집합과 레퍼런스를 잰 설정(자막 영역·잉크 문턱 등)에 따라 달라진다(같은 레퍼런스 4편이 자막 설정에 따라 1과 3이 나왔다).
- 사람이 고르거나 준 목표와 한쪽 한계 결함 줄은 통과 / 미달 두 단계다. 값이 1~2개뿐인 줄은 범위 밖을 주의로 적고 머리에 "흩어짐을 알 수 없다"고 알린다.
- 머리 두 줄: `레퍼런스 n편 · 범위 밖 N줄(주의 a + 미달 b) · 허용 미달 k줄`, `한 편 빼기: 진짜 레퍼런스도 범위 밖 x~y줄, 미달 p~q줄`. 끝줄 `RESULT pass= caution= fail= allowed= no_target= unmeasured=`.
- 한계: 레퍼런스 편 수가 적을수록 수치 문은 큰 차이만 잡는다. 예측 구간은 정규 분포 가정이라 비율·횟수 줄에는 거칠다.

## 한계

- 3D 카메라 움직임은 잘 못 잰다(화각·조명·재질은 못 잰다). 보정이 쓰는 3D 손잡이 대응표(`camera_move_share`·`camera_travel`·`intro_still_s`·`punch/scale`)는 우리 시험 편 한 편의 절반 크기 견본에서 잰 것이다.
- 긴 포맷은 2~3분 발췌로만 검증한다. 구간 경계는 사람이 확인하기 전까지 후보다.
- 복제는 미뤘다. 등록된 복제 엔진이 없어 허락 기록만 남기고 `DEFERRED`로 멈춘다.
- 도구 출력은 영어다. 고르는 화면은 `meta.lang`을 따른다(`ko`면 한국어, 아니면 영어, `round.py new --lang`으로 바꾼다).
- `new_episode.py`의 대본 틀은 8문장(장면 8개)이다(`--sentences`). 포맷에 맞게 고친다.
- 자막 시각은 다음 프레임으로 올림하므로 자막이 1프레임까지 늦게 나올 수 있다.
- 엔진에 전면 화면 전환이 없어 가로 포맷은 레퍼런스의 에너지 봉우리(`energy_max`)에 못 닿는다.
- `energy_p10`(조용한 초)은 잘 안 내려간다. 자막 박자가 다음 초로 넘어가 완전히 멈춘 초가 드물다. `move_share`를 내리면 내려가지만 멈춤 비율과 맞바꾼다.
- G3는 한 기기, 한 브라우저 빌드, 소프트웨어 WebGL에서만 확인했다.
- 목표 파일을 쓰는 도구와 측정기 해시를 적는 측정 도구가 없다(`compile.py measurer-hash`로 따로 잰다).
- 끝까지 돌려 본 것은 한국어 대본·목소리, Linux 기기 한 대뿐이다.

## 문서 지도

| 파일 | 내용 |
| --- | --- |
| `SKILL.md` | 무엇을 만드나, 못 하는 것, 필요한 것, 흐름 ⓪~⑫, 문, 지키는 선, 알려진 격차, 파일 |
| `references/intake.md` | 면담, 채널 받기, 질문, 모드, 예상 시간, 상태 |
| `references/measure.md` | 레퍼런스 받기와 재기, 30fps 격자, 측정 폴더, 목표 파일 |
| `references/spec.md` | 아홉 차원, 값의 종류 넷, 출처(`src`·`by`·`lock`), `spec.py draft`·`validate` |
| `references/rounds.md` | 라운드, 고르는 화면 세 길, `sample.py`, `round.py`, 취향 기록, 멈추는 규칙 |
| `references/voice.md` | 맞추기·다듬기·복제와 거절, 엔진 끼우개 |
| `references/compile.md` | 조립, 포맷 스킬의 구조, 측정기 사본과 해시, `provenance.py`, 포장 |
| `references/calibrate.md` | 손잡이의 주인, `knobmap.json`, `calibrate.py`, 못 채운 줄 |
| `references/validate.md` | G1~G5, `gate.py`, `validate.py`, 독립 실행, `regress.py` |
| `references/engine.md` | 엔진 요점과 장면 코드 쓰는 법(전체는 `engine/README.md`) |
| `evals/evals.json` | 스킬이 살아 있는지 보는 시험 |
