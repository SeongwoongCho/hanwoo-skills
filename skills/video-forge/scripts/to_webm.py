#!/usr/bin/env python3
"""Encode an mp4 to webm: VP9 (crf 24, constant quality) + Vorbis q6 mono 44.1 kHz, bt709 tags.

  python3 -I to_webm.py <in.mp4> <out.webm> [--scale W:H]

The rendered mp4 comes from JPEG frames (BT.601 matrix) and is untagged, so the matrix is converted to BT.709
to make the bt709 tags true. Exit 3 when ffmpeg/ffprobe are missing, 2 when the encode fails.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import shutil
import subprocess
import sys

CM = "in_color_matrix=bt601:out_color_matrix=bt709:in_range=tv:out_range=tv"


def video_filter(scale=None):
    if scale:
        return "scale=%s:flags=lanczos:%s,format=yuv420p" % (scale, CM)
    return "scale=%s,format=yuv420p" % CM


def main(argv=None):
    ap = argparse.ArgumentParser(description="Encode an mp4 to webm (VP9 + Vorbis).")
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--scale", help="optional W:H, e.g. 540:960 for a phone check copy")
    a = ap.parse_args(argv)
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        sys.stderr.write("error: ffmpeg and ffprobe are required\n")
        return 3
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", a.src, "-vf", video_filter(a.scale),
           "-c:v", "libvpx-vp9", "-crf", "24", "-b:v", "0", "-row-mt", "1", "-threads", "2", "-deadline", "good", "-cpu-used", "2",
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
           "-c:a", "libvorbis", "-q:a", "6", "-ac", "1", "-ar", "44100", a.out]
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode != 0:
        sys.stderr.write("error: ffmpeg failed: %s\n" % p.stderr.strip()[-600:])
        return 2
    q = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "stream=codec_name,width,height,pix_fmt,color_space,color_primaries,color_transfer,sample_rate,channels",
                        "-show_entries", "format=duration,bit_rate", "-of", "compact", a.out],
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    print(" ".join(q.stdout.split("\n")).strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
