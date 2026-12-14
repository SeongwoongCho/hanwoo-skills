# 도구와 구현 요령

## 차례

1. 실행 방법
2. `shorts_kit.py` 명령(`video-measure`로 옮김)
3. `captions.py` 명령
4. `board.py`와 `align_words.py`
5. 도구의 한계(`video-measure`로 옮김)
6. 낱말 시각 얻기(`video-measure`로 옮김)
7. 렌더 경로 고르기
8. 저화질 미리보기
9. ffmpeg 요령(돌려 본 명령)
10. 이징 이름과 공식
11. 코드로 만드는 화면에서 지킬 것
12. 느린 기기에서

## 1. 실행 방법

```bash
S=<스킬 폴더>/scripts
python3 -I $S/shorts_kit.py <명령> …      # ffmpeg, ffprobe, 파이썬 표준 라이브러리
python3 -I $S/captions.py   <명령> …
python3 -I $S/board.py      <명령> …
uv run -q --no-project --with faster-whisper python -I $S/align_words.py …   # 음성 인식만 추가 패키지가 필요하다

kit() { timeout 300 python3 -I $S/shorts_kit.py "$@"; }           # 줄여 쓰려면 함수로
```

- 명령 전체를 변수에 담아(`KIT="python3 -I …"; $KIT measure …`) 쓰지 않는다. zsh는 변수 속 빈칸을 나누지 않아 실패한다. 경로만 변수에 담거나 함수로 둔다. 무거운 명령에는 `timeout`을 건다.

- `-I`는 작업 폴더의 다른 파이썬 파일이 끼어들지 않게 한다. 내려받은 파일을 다룰 때는 꼭 붙인다.
- 옵션은 `<명령> -h`로 본다. 좌표는 `x:y:w:h`(px, 또는 `%`를 붙인 비율).
- 결과 폴더와 이미지는 작업 폴더의 버전 폴더나 임시 폴더에 둔다. 스킬 폴더 안에 쓰지 않는다.
- `shorts_kit.py`와 `align_words.py`는 전달 스크립트다. 이웃 스킬 `video-measure`의 같은 이름 스크립트를 찾아 인자를 그대로 넘긴다. 찾지 못하면 설치하는 법을 말하고 멈춘다. `video-measure`를 직접 부르려면 `S`를 `<스킬 폴더>/../video-measure/scripts`로 둔다.

## 2. `shorts_kit.py` 명령

측정 명령(`measure` `score` `shots` `layout` `still` `sheet` `strip` `compare` `track` `roi` `bbox` `contrast` `colors` `onsets` `sync` `probe` `scan` `audio`)의 설명은 이웃 스킬 `video-measure`로 옮겼다. `video-measure/references/commands.md`(영어)의 `shorts_kit.py` 절을 읽는다. 거기에 있는 것:

- 명령 표와 자주 쓰는 옵션
- 읽는 법(변화 사건, 잔잔한 프레임, 멈춘 구간, `borderline`, 그리고 `track` `contrast` `layout` `shots` `sync` `roi --list` `onsets` `bbox`를 쓸 때 볼 것)
- 고친 값(`corrections.json`, 가짜 컷을 시각으로 빼는 `_drop_cuts`): "Corrections"
- 새로 생긴 것: 같은 fps로 내려 재는 `--fps`, 초당 변화 에너지 `ambient`, 프로필(`score --profile`)

이 스킬의 문서에 있는 `kit` 명령 보기는 그대로 돈다. `<스킬 폴더>/scripts/shorts_kit.py`가 `video-measure`로 넘겨주기 때문이다. 옵션은 지금도 `<명령> -h`로 본다.

## 3. `captions.py` 명령

| 명령 | 쓰임 |
| --- | --- |
| `plan 낱말.json -o 자막표.json` | 낱말 시각을 화면 묶음으로 나눈다. 화면 나눔 초안(`*.screens.txt`)이 같이 나온다 |
| `plan … --screens 고친파일.txt` | 사람이(또는 직접) 뜻 단위로 고친 화면 나눔을 낱말 시각에 다시 입힌다 |
| `check 자막표.json` | 읽기 규칙 검사. `[{text,start,end}]` 목록이나 장면 타임라인(`scenes[].caption`)도 받는다. `--md`로 자막 표를 낸다. 한 줄 길이 기준은 자막 표를 만들 때 쓴 값(없으면 12자)이고 2자 넘게 길면 걸린다 |
| `ass 자막표.json -o 자막.ass --style 스타일.json` | 낱말마다 등장 모션이 있는 ASS 자막과, 글자가 화면에 뜨는 시각표(`자막.times.json`). 굽는 ffmpeg 명령을 같이 출력한다(경로의 특수 글자를 처리한 꼴이니 그대로 쓴다. 원래 크기용과 작은 미리보기용 두 줄) |

- 프레임레이트는 자막 표의 `fps`가 기준이다(`plan --fps`로 정한다). 스타일 파일에는 fps를 적지 않는다. 표에 fps가 없는 단순 목록·타임라인은 `check --fps`, `ass --fps`로 준다.

- 묶음 옵션: `--max-chars-per-line`, `--max-lines`, `--max-words`, `--gap-break`(이 쉼 이상이면 화면을 바꾼다), `--lead-frames`(말보다 먼저 뜨는 프레임), `--min-hold`, `--reading-cps`, `--tail`, `--emphasis "낱말,낱말"`.
- 화면 나눔 파일: 한 줄 = 한 화면, ` / ` = 줄바꿈, `{…}` = 강조. 낱말 수는 그대로 둔다(틀린 글자는 고쳐도 된다). 낱말 여러 개를 한 토막으로 쓰려면 뒤에 `<개수>`를 붙인다(`쉰다섯 경기를` → `55경기를<2>`). 말을 그대로 옮기지 않는 요약 자막은 줄 앞에 `@시작초-끝초 `를 붙이고, 그 시간대에 말한 낱말은 파일에서 지운다(그 줄이 대신한다). 초안의 줄 끝에 붙는 `# 시작-끝초`는 그 화면의 말 시간이다(참고용. `@` 줄의 시각을 정할 때 본다). 전체 낱말 수가 같아도 중간에서 빠지고 늘어난 곳이 있으면 거절한다(`--trust-order`로 끈다). 낱말 수가 안 맞으면 파일의 몇 번째 줄에서 어느 낱말이 남거나 모자라는지 알려 준다.
- `check`는 낱말이 쌓이는 자막에서 "다 뜬 뒤 남는 시간"(마지막 낱말이 뜨고 화면이 바뀌기까지)이 `--min-hold`보다 짧은 화면도 잡는다. 묶음이 한 번에 뜨는 방식이면 `--mode group`(또는 `highlight`)을 줘서 이 검사를 끈다. 겹침은 바로 앞 묶음만이 아니라 그때까지 떠 있는 모든 묶음과 견준다. 문장 부호가 없는 자막은 끝이 뚜렷한 종결 어미인 화면만 문장 끝으로 어림하고 말투 결과를 "참고"로만 낸다. 말투 섞임은 "걸린 것"과 따로 알린다(대본의 일이라 화면 나눔으로는 못 고친다).
- 자막 방식(`--mode`): `stack`(낱말이 제 시각에 쌓이고 묶음이 끝날 때까지 남는다), `group`(묶음이 한 번에 뜬다), `highlight`(묶음이 다 떠 있고 말하는 낱말만 색이 바뀐다).
- 스타일 값은 `assets/caption_style.example.json`. 등장 모션은 `enter`에 프레임 수, 이징 이름, 시작 크기, 이동 px, 불투명도 프레임, 넘침(`overshoot`, 끝 크기 대비 비율)으로 적는다. 값의 뜻과 고르는 법은 `references/captions.md` 3절.
- `font_size`는 서체의 줄 높이 기준이다. 한글 한 글자의 실제 높이는 그 65%쯤이다(Noto Sans CJK KR에서 108 → 약 70px). 글자 높이로 받은 목표는 시험 굽기 뒤 `bbox`로 재서 맞춘다.
- 강조를 색 박스에 담으면(`emphasis.box`) 박스 안 글자는 외곽선 없이 그려진다. 글자색을 박스 색과 대비가 나게 준다. 세 방식 모두에서 박스가 그려진다(`highlight`에서는 박스 안 낱말에 짚는 색을 입히지 않는다).
- `"blur"`(외곽선 번짐)와 `"outline_alpha"`(외곽선 불투명도 0~1)로 검은 번짐 자막을 만든다. `--max-lines 1`이면 모든 화면이 한 줄로 나온다.
- 프로젝트에 자막을 그리는 렌더러가 따로 있으면 ASS로 굽지 말고 자막 표(JSON)를 그 렌더러가 읽게 한다. 표에는 묶음과 낱말의 프레임 번호, 줄, 강조 범위가 들어 있다.
- ASS는 박스의 둥근 모서리, 글자별 그라디언트, 서체 혼합의 세밀한 기준선 조정을 못 한다. 그런 부품은 HTML 같은 렌더러로 만든다.

## 4. `board.py`와 `align_words.py`

- `board.py check 폴더` / `board 폴더 -o board.html` / `requirements 폴더 --select "…" -o 요구사항.md`: `references/library.md` 9~11절. `check`는 미달이 있으면 종료 코드 1을 내고, `board`는 미달이 있으면 만들지 않는다(`--force`는 미리 보기용).
- `align_words.py 말소리 -o words.json [--script 대본.txt] [--lang ko] [--model small]`: `video-measure/references/commands.md`의 "Getting word timings".

## 5. 도구의 한계

도구의 한계는 `video-measure/references/commands.md`의 "Limits of the tools"로 옮겼다. 숫자를 쓰기 전에 읽는다. 한계에 걸린 값은 보고에 "재지 못함"이나 "눈으로 확인"이라고 적는다.

자주 걸리는 것만 다시 적는다. 실사나 그레인이 있는 영상에서는 "잔잔한 구간"과 "멈춘 구간"이 잡히지 않는다. 밝기로만 글자를 가리는 명령(`roi` `track` `bbox`)은 배경이 글자만큼 밝으면 배경을 글자로 센다. 음악이 섞인 트랙에서는 `onsets`가 고치기를 거절한다. 그림이 문장과 맞는지, 한 화면만 보고 뜻이 통하는지, 소리가 어떻게 들리는지는 어떤 명령도 판단하지 못한다.

## 6. 낱말 시각 얻기

낱말 시각을 얻는 법은 `video-measure/references/commands.md`의 "Getting word timings"로 옮겼다. 거기에 있는 것: 얻는 순서(합성 도구가 주는 시각 → 프로젝트의 정렬 결과 → 음성 인식), `align_words.py` 쓰는 법, `onsets`로 확인하고 고치기, 음성 인식의 되풀이되는 오류. 명령은 그대로다.

```bash
uv run -q --no-project --with faster-whisper python -I $S/align_words.py narration.wav -o words.json --lang ko --script script.txt
python3 -I $S/shorts_kit.py onsets narration.wav --words words.json --spectro onsets/ -o onsets.json
python3 -I $S/shorts_kit.py onsets narration.wav --words words.json --fix words.fixed.json     # 판정대로 고친 새 파일(전체 밀림 → 쉼 뒤 낱말)
```

`onsets`의 판정 표와 `--fix`가 하는 일은 `references/captions.md` 1절에 그대로 있다. 한 번 뽑은 낱말 시각을 자막, 컷, 효과음에 모두 쓴다.

## 7. 렌더 경로 고르기

| 상황 | 경로 |
| --- | --- |
| 프로젝트에 렌더러가 있다 | 그것을 쓴다. 문서를 먼저 읽는다 |
| 원본 클립에 자막·카메라 움직임·전환·소리만 입힌다 | ffmpeg만으로 된다: `captions.py ass` + 9절의 요령 |
| 글자 타이포, 도형, 마이크로 모션이 많다 | HTML을 프레임 단위로 캡처하는 렌더러(타임라인 애니메이션 라이브러리 + 헤드리스 브라우저) 또는 React 기반 영상 렌더러 |
| 3D 그래픽 | 3D 라이브러리로 프레임마다 같은 결과가 나오게(시간을 프레임 번호로 계산) |
| 흐림, 색, 크롭, 흔들림처럼 화소에 들어가는 효과 | ffmpeg로 굽는다 |

새 도구를 설치해야 하는 경로는 사용자에게 먼저 말한다.

## 8. 저화질 미리보기

내용은 최종과 같고 화소만 줄인다. 길이, 프레임 수, 타이밍이 달라지면 안 된다.

| 렌더 방식 | 방법 |
| --- | --- |
| 헤드리스 브라우저 캡처 | 화면 크기는 1080×1920 그대로 두고 장치 배율을 0.5로(`deviceScaleFactor: 0.5`). 배치가 그대로인 채 540×960이 나온다 |
| React 기반 렌더러 | 출력 배율 옵션(예: `--scale=0.5`) |
| ffmpeg 필터 그래프 | 마지막에 `scale=540:960:flags=area`, 빠른 프리셋과 높은 CRF |
| 다시 렌더할 수 없다 | 완성본을 줄인다(아래 명령). 이것은 미리보기가 아니라 확인용 사본이다 |

```bash
ffmpeg -i 완성본.mp4 -vf "scale=540:960:flags=area" -c:v libx264 -preset veryfast -crf 28 -c:a aac -b:a 96k 미리보기.mp4
```

프로젝트 렌더러에 저화질 방식이 없고 공용 파일을 고쳐야 하면, 환경 변수나 옵션으로 켜는 방식을 제안하고 허락을 받는다. 허락 전에는 (1) 그 영상 전용으로 렌더 스크립트를 복사해 배율만 바꾸거나, (2) 장면별 정지 화면과 문제 구간만 최종 화질로 짧게 렌더해서 본다. 어느 쪽이든 공용 파일은 그대로 둔다.

## 9. ffmpeg 요령(돌려 본 명령)

아래는 ffmpeg 8에서 돌려 확인한 꼴이다. 숫자는 예시이니 라이브러리 값으로 바꾼다. 스크립트에서 돌릴 때는 `-nostdin`을 붙이고 시간 제한을 건다.

**정지 그림에 카메라 움직임** — 100%→106%, 90프레임, 가운데 기준. 먼저 2배로 키워야 떨림이 없다.

```bash
ffmpeg -loop 1 -i 그림.png -vf "scale=2160:3840:flags=lanczos,zoompan=z='1+0.06*on/89':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=90:s=1080x1920:fps=30" \
  -frames:v 90 -c:v libx264 -crf 18 -pix_fmt yuv420p out.mp4
# 감속하며 확대(power2.out, 30프레임, 10%):  z='1+0.10*(1-pow(1-on/29,3))'
# 이동: x='(iw-iw/zoom)*(0.3+0.4*on/89)' 처럼 시작 비율과 끝 비율 사이를 잇는다
```

**전환** — 두 조각의 크기·프레임레이트가 같아야 한다. `offset`은 앞 조각 길이 − 전환 길이. 결과 프레임 수 = 앞 + 뒤 − 전환 프레임.

```bash
ffmpeg -i a.mp4 -i b.mp4 -filter_complex "[0:v][1:v]xfade=transition=slideleft:duration=0.2:offset=1.8,format=yuv420p[v]" -map "[v]" out.mp4
```

쓸 만한 종류: `fade` `fadeblack` `fadewhite` `dissolve` `wipeleft/right/up/down` `slideleft/right/up/down` `smoothleft/right/up/down` `coverleft/…` `revealleft/…` `circleopen` `circleclose` `zoomin` `hblur` `pixelize` `radial` `squeezeh/v`. 레퍼런스의 전환과 층별 값이 맞는 것을 고르고, 맞는 것이 없으면 HTML 렌더러에서 만든다.

**규격이 다른 클립을 하드 컷으로 잇기** — 크기·화소 비율·프레임레이트를 먼저 맞춘다(`setsar=1`이 빠지면 `concat`이 거절한다). 결과 프레임 수 = 조각 프레임 수의 합. 컷이 계획한 프레임에 났는지는 `scan`으로 확인한다.

```bash
N="scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30"
ffmpeg -i a.mp4 -i b.mp4 -filter_complex "[0:v]trim=0:1.2,setpts=PTS-STARTPTS,${N}[v0];[1:v]trim=2.0:3.1,setpts=PTS-STARTPTS,${N}[v1];[v0][v1]concat=n=2:v=1:a=0[v]" -map "[v]" -an video_only.mp4
```

zsh에서는 `$N[v0]`가 배열 첨자로 풀려 필터가 빈 문자열이 된다. `${N}[v0]`처럼 중괄호로 감싼다.

**자막 굽기**

```bash
ffmpeg -i in.mp4 -vf "fps=30,ass=자막.ass" -c:a copy out.mp4        # 서체 폴더를 따로 줄 때: ass=자막.ass:fontsdir=fonts
```

**끝 화면 유지와 소리 마무리** — 마지막 프레임을 1.5초 붙이고 소리를 0.8초에 걸쳐 줄인다(전체 3.5초가 되는 예).

```bash
ffmpeg -i in.mp4 -filter_complex "[0:v]tpad=stop_mode=clone:stop_duration=1.5[v];[0:a]apad=whole_dur=3.5,afade=t=out:st=2.7:d=0.8[a]" -map "[v]" -map "[a]" out.mp4
```

`apad`에는 전체 길이(`whole_dur`)를 준다. 길이를 정하지 않은 `apad`는 끝나지 않는다.

**최종 음량 맞추기** — 두 번에 나눠서 한다. 먼저 재고, 잰 값을 넣어 곧게(`linear`) 맞춘다. 인코딩 뒤 피크가 오르므로 목표 피크는 −1.5로 준다.

```bash
ffmpeg -i in.mp4 -af "loudnorm=I=-15:TP=-1.5:LRA=11:print_format=json" -vn -f null - 2>&1 | sed -n '/^{/,/^}/p' > ln.json
ffmpeg -i in.mp4 -c:v copy -ar 48000 -c:a aac -b:a 192k \
  -af "loudnorm=I=-15:TP=-1.5:LRA=11:measured_I=<input_i>:measured_TP=<input_tp>:measured_LRA=<input_lra>:measured_thresh=<input_thresh>:offset=<target_offset>:linear=true" out.mp4
python3 -I $S/shorts_kit.py audio out.mp4        # 다시 잰다
```

**말할 때 음악 낮추기**

```bash
ffmpeg -i 말.wav -i 음악.wav -filter_complex "[0:a]asplit=2[v1][v2];[1:a][v1]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=300[duck];[v2][duck]amix=inputs=2:normalize=0[out]" -map "[out]" mix.wav
```

**조용한 틈에서 자르고 잇기** — 쉼 목록은 `shorts_kit.py audio 말.wav --speech-only`. 그림은 그대로 붙이고 소리만 3프레임(0.1초) 겹친다. 겹치는 구간 전체가 쉼 안에 있어야 한다.

```bash
ffmpeg -i in.mp4 -filter_complex "[0:v]trim=0:3.4,setpts=PTS-STARTPTS[v0];[0:v]trim=4.0:7.0,setpts=PTS-STARTPTS[v1];[0:a]atrim=0:3.45,asetpts=PTS-STARTPTS[a0];[0:a]atrim=3.95:7.0,asetpts=PTS-STARTPTS[a1];[v0][v1]concat=n=2:v=1:a=0[v];[a0][a1]acrossfade=d=0.1:c1=tri:c2=tri[a]" -map "[v]" -map "[a]" out.mp4
```

**휴대폰 확인용(30MB 이하)** — 비트레이트(kbps) = 30 × 8000 × 0.93 ÷ 길이(초) − 소리 128.

```bash
ffmpeg -i 최종.mp4 -c:v libx264 -preset veryfast -b:v 4300k -maxrate 4800k -bufsize 9600k -c:a aac -b:a 128k -movflags +faststart 확인용.mp4
```

**그 밖에**

- 프레임레이트가 일정하지 않은 원본: `-vf fps=30`으로 먼저 고른다.
- 프레임 수 세기: `ffprobe -v error -count_frames -select_streams v -show_entries stream=nb_read_frames -of csv=p=0 파일`.
- 컷 사이 검정 방지: 조각을 이을 때 바탕에 뒤 조각의 첫 프레임(또는 같은 그림)을 깔아 둔다. 이은 뒤 `measure`의 "컷 사이 검정 끼임"이 0인지 본다.
- 가로·세로는 짝수로.
- `overlay`의 좌표식에서 프레임 번호로 움직임을 만들 때는 `n` 대신 `t`로 계산한다(`floor(t*30+0.5)`). 시험한 ffmpeg에서 `n`은 첫 프레임에 1부터 시작해 움직임이 한 프레임 앞서 나왔다 `[측정]`. `eval=frame`을 같이 준다. 구운 뒤 `strip`으로 첫 프레임의 위치를 확인한다.

## 10. 이징 이름과 공식

t는 0→1의 진행, 값 = 시작 + (끝 − 시작) × f(t). `captions.py`와 `track`이 쓰는 이름이다. 다른 도구로 옮길 때 이 공식으로 맞춘다.

| 이름 | f(t) | 느낌 |
| --- | --- | --- |
| `linear` | t | 일정하게 |
| `power1.out` | 1 − (1−t)² | 살짝 감속 |
| `power2.out` | 1 − (1−t)³ | 감속 |
| `power3.out` | 1 − (1−t)⁴ | 강한 감속 |
| `power4.out` | 1 − (1−t)⁵ | 아주 강한 감속 |
| `expo.out` | 1 − 2^(−10t) | 튀어나와 멈춤 |
| `sine.out` | sin(tπ/2) | 부드러운 감속 |
| `back.out(s)` | 1 + (s+1)(t−1)³ + s(t−1)² | 끝값을 넘었다가 돌아옴. s=1.7이면 넘침 약 10% |
| `power2.in` | t³ | 가속(퇴장에) |
| `power2.inOut` | t<0.5: 4t³, 아니면 1 − (−2t+2)³/2 | 가속 뒤 감속 |

n프레임짜리 움직임은 j번째 프레임(0부터)에 f(j/n)을 쓰고 n번째 프레임에 끝값이 된다.

## 11. 코드로 만드는 화면에서 지킬 것

- 시간은 벽시계가 아니라 프레임 번호에서 계산한다. 같은 프레임은 언제 그려도 같은 그림이어야 한다(무작위 값은 씨앗 고정, 스프링은 프레임 번호의 함수로).
- `display`나 `visibility`를 애니메이션하지 않는다. 불투명도와 변형(이동, 크기)으로 한다.
- 조각마다 프레임 수를 고정하고, 합친 뒤 전체 프레임 수를 센다.
- 쌓는 순서를 정해 둔다: 배경 → 소재 → 그래픽 → 자막 → 위쪽 고정 요소.
- 웹 서체는 다 불러온 뒤에 캡처한다. 서체가 없으면 다른 서체로 조용히 바뀐다.
- 화소 효과(흐림, 색 보정, 흔들림)는 CSS 필터 대신 ffmpeg로 굽는다.
- 글자 위치는 기준선으로 맞춘다. 서체를 섞으면 기준선 차이를 값으로 보정한다.
- 한국어 문장으로 정지 렌더해 본다. 영문 자리표시 글로 맞춘 줄 틈과 박스는 한글에서 어긋난다.

## 12. 느린 기기에서

- 렌더, 음성 인식, 큰 영상 인코딩은 한 번에 하나씩 돌린다. 프로젝트에 잠금 스크립트가 있으면 그것을 거친다.
- 긴 명령은 시간 제한을 걸고, 끝난 뒤 남은 프로세스가 없는지 본다.
- `measure`는 480px 높이로 줄여 재므로 가볍다. 여러 편을 잴 때도 차례로 돌린다.
- 최종 렌더가 오래 걸리면 구간만 렌더해서 확인하고, 전체 렌더는 승인 뒤 한 번만 한다.
