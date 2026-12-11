#!/bin/bash
# to_webm.sh <mixed.mp4> <out.webm> [scale]   VP9 crf 24 (constant quality) + Vorbis q6 mono 44.1k, bt709 tags
#   VP9 Profile 0, yuv420p, crf 24 -b:v 0, Vorbis q6 mono 44.1k, bt709 colour tags
#   scale: optional "540:960" for the phone check copy
set -euo pipefail
IN="$1"; OUT="$2"; SC="${3:-}"
# the rendered mp4 comes from JPEG frames (BT.601 matrix) and is untagged; convert the matrix to BT.709 so the bt709 tags are true
CM="in_color_matrix=bt601:out_color_matrix=bt709:in_range=tv:out_range=tv"
VF="scale=$CM,format=yuv420p"; [ -n "$SC" ] && VF="scale=$SC:flags=lanczos:$CM,format=yuv420p"
ffmpeg -nostdin -v error -y -i "$IN" -vf "$VF" -c:v libvpx-vp9 -crf 24 -b:v 0 -row-mt 1 -threads 2 -deadline good -cpu-used 2 \
  -colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv \
  -c:a libvorbis -q:a 6 -ac 1 -ar 44100 "$OUT"
ffprobe -v error -show_entries stream=codec_name,width,height,pix_fmt,color_space,color_primaries,color_transfer,sample_rate,channels -show_entries format=duration,bit_rate -of compact "$OUT"
