#!/bin/bash
# 사물궁이형 믹스: 내레이션 + 저역 깎은 음악, 약한 덕킹, 두 번 재는 loudnorm.
#   mix.sh <video.mp4> <narration.wav> <music.mp3> <out.mp4>
# 레퍼런스(사물궁이 4편) 목표: −15~−17 LUFS, 피크 −1~−4 dBTP, LRA 2.1
# 음악은 레퍼런스처럼 저역이 거의 없다(40~80Hz 0.7%). 그래서 110Hz 아래를 깎는다.
# 내레이션이 거의 쉬지 않는 포맷이라 덕킹은 약하게(ratio 4) — 세게 걸면 음악이 내내 사라진다.
set -euo pipefail
V="$1"; NAR="$2"; MUS="$3"; OUT="$4"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
DUR=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$V")
FADE=$(python3 -c "print(max(0, $DUR - 1.4))")

# 1단계: 내레이션 + 덕킹한 음악 (정규화 전)
ffmpeg -nostdin -v error -y -i "$NAR" -stream_loop -1 -i "$MUS" -filter_complex \
  "[0:a]aresample=44100,apad,asplit=2[nar][key];\
   [1:a]aresample=44100,highpass=f=110:p=2,highpass=f=110:p=2,volume=0.34[m];\
   [m][key]sidechaincompress=threshold=0.04:ratio=4:attack=20:release=300[md];\
   [md]afade=t=out:st=$FADE:d=1.4[mf];\
   [nar][mf]amix=inputs=2:normalize=0[a]" \
  -map "[a]" -t "$DUR" -c:a pcm_s16le "$TMP/pre.wav"

# 2단계: 두 번 재는 loudnorm 으로 −16 LUFS / −1.5 dBTP 에 맞춘다
# (loudnorm 의 json 은 info 수준으로 나온다. -v error 를 주면 안 보인다.)
MEAS=$(ffmpeg -nostdin -hide_banner -i "$TMP/pre.wav" -af loudnorm=I=-16:TP=-1.5:LRA=7:print_format=json -f null - 2>&1 | python3 -c "
import sys,json
t=sys.stdin.read(); j=json.loads(t[t.index('{'):t.rindex('}')+1])
print(':'.join(j[k] for k in ('input_i','input_tp','input_lra','input_thresh')))")
IFS=: read -r I TP LRA TH <<<"$MEAS"
ffmpeg -nostdin -v error -y -i "$TMP/pre.wav" \
  -af "loudnorm=I=-16:TP=-1.5:LRA=7:measured_I=$I:measured_TP=$TP:measured_LRA=$LRA:measured_thresh=$TH:linear=true,aresample=44100" \
  -c:a pcm_s16le "$TMP/mix.wav"

ffmpeg -nostdin -v error -y -i "$V" -i "$TMP/mix.wav" -map 0:v -map 1:a \
  -c:v copy -c:a aac -b:a 192k -t "$DUR" "$OUT"
echo "재기 전 $MEAS"
ffmpeg -nostdin -hide_banner -i "$OUT" -af loudnorm=I=-16:TP=-1.5:LRA=7:print_format=summary -f null - 2>&1 | grep -E "Input (Integrated|True Peak|LRA)"
echo "$OUT"
