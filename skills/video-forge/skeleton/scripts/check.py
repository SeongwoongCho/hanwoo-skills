#!/usr/bin/env python3
"""check - measure a finished video with this skill's own measurer copy, and score it against this skill's targets.

  python3 -I scripts/check.py measure <video> [--out DIR]
  python3 -I scripts/check.py score <measure folder> [--targets FILE] [--set targets] [--section intro|chapter|outro]
                                    [--sections-from timeline.json --section-measures DIR]
                                    [-o scorecard.md] [--json out.json] [--lang ko|en] [--strict]
  python3 -I scripts/check.py measure-sections <video> --timeline timeline.json --out DIR [--dry-run]

measure runs measure/scripts/shorts_kit.py measure with the arguments in reference/targets.json (measure_args:
caption_roi, ink_max or ink_min, fps; the roi is scaled to a video that is not canvas_h tall, e.g. a half-size render). score runs the scorecard (scripts/scorecard.py) with reference/targets.json
as the default target file; --sections-from adds rows <kind>:<metric> scored against format.json
rhythm.targets.by_section, from DIR/<kind>-m/measure.json. measure-sections cuts the first section of each kind
(ffmpeg, 30 fps, no sound) to DIR/<kind>.mp4 and measures it into DIR/<kind>-m. Nothing outside this skill folder is used. Standard library only.
Exit codes are those of the measurer and of the scorecard.
"""
import argparse
import importlib.util
import json
import math
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
TARGETS = os.path.join(SKILL, "reference", "targets.json")
KIT = os.path.join(SKILL, "measure", "scripts", "shorts_kit.py")


def video_height(video):
    """Frame height of a video by ffprobe, or None (no ffprobe, unreadable file)."""
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=height",
                            "-of", "csv=p=0", video], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        return int(p.stdout.strip().splitlines()[0].strip(" ,")) if p.returncode == 0 and p.stdout.strip() else None
    except (OSError, ValueError, IndexError):
        return None


def scale_roi(roi, k):
    """caption_roi "x:y:w:h" of the canvas scaled by k (a render at k x the canvas): x, y down, w, h up."""
    x, y, w, h = (float(v) for v in str(roi).split(":"))
    return "%d:%d:%d:%d" % (math.floor(x * k), math.floor(y * k), math.ceil(w * k), math.ceil(h * k))


def measure_cmd(video, out, targets_file=TARGETS, video_h=None):
    """The measurer command. The caption roi is in canvas pixels; a video of another height (a half-size render)
    gets it scaled by video height / canvas_h (video_h: given, else read with ffprobe when canvas_h is known)."""
    with open(targets_file, encoding="utf-8") as f:
        ma = json.load(f).get("measure_args") or {}
    cmd = [sys.executable, "-I", KIT, "measure", video, "--out", out]
    if ma.get("caption_roi"):
        roi, ch = str(ma["caption_roi"]), ma.get("canvas_h")
        if ch:
            vh = video_h or video_height(video)
            if vh and int(vh) != int(ch):
                roi = scale_roi(roi, float(vh) / float(ch))
        cmd += ["--caption-roi", roi]
    if ma.get("ink_max") is not None:
        cmd += ["--ink-max", str(ma["ink_max"])]
    elif ma.get("ink_min") is not None:
        cmd += ["--ink-min", str(ma["ink_min"])]
    if ma.get("fps"):
        cmd += ["--fps", str(ma["fps"])]
    return cmd


def _t(x):
    return ("%.3f" % float(x)).rstrip("0").rstrip(".")


def section_cmds(video, timeline, out):
    """[(kind, ffmpeg cmd, measurer cmd)] for the first section of each kind of a timeline (sections: [{kind, start}]):
    the clip runs from its start to the next section's start (the last to the timeline duration, else to the end),
    re-encoded at 30 fps without sound into out/<kind>.mp4 and measured into out/<kind>-m. Also the skipped ones."""
    secs = [s for s in (timeline.get("sections") or []) if isinstance(s, dict) and "start" in s and s.get("kind")]
    if not secs:
        raise ValueError("the timeline has no sections with kind and start")
    secs.sort(key=lambda s: float(s["start"]))
    jobs, seen, skipped = [], set(), []
    for i, s in enumerate(secs):
        if s["kind"] in seen:
            skipped.append("%s at %s s" % (s["kind"], _t(s["start"])))
            continue
        seen.add(s["kind"])
        end = secs[i + 1]["start"] if i + 1 < len(secs) else timeline.get("duration")
        clip = os.path.join(out, "%s.mp4" % s["kind"])
        ff = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", _t(s["start"])] + (["-to", _t(end)] if end else []) + [
            "-i", video, "-vf", "fps=30", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-an", clip]
        jobs.append((s["kind"], ff, measure_cmd(clip, os.path.join(out, "%s-m" % s["kind"]))))
    return jobs, skipped


def main_sections(argv):
    ap = argparse.ArgumentParser(prog="check.py measure-sections",
                                 description="Cut each section kind of a timeline out of a video and measure each clip.")
    ap.add_argument("video")
    ap.add_argument("--timeline", required=True, help="timeline.json with sections [{kind, start}]")
    ap.add_argument("--out", required=True, help="folder for <kind>.mp4 and <kind>-m/ (score with --section-measures)")
    ap.add_argument("--dry-run", action="store_true", help="print the commands only")
    a = ap.parse_args(argv)
    try:
        with open(a.timeline, encoding="utf-8") as f:
            jobs, skipped = section_cmds(a.video, json.load(f), a.out)
    except (OSError, ValueError, TypeError, AttributeError) as e:
        sys.stderr.write("error: cannot read the timeline %s: %s\n" % (a.timeline, e))
        return 2
    for s in skipped:
        sys.stderr.write("note: %s skipped (one clip per kind: the first)\n" % s)
    for _, ff, mc in jobs:
        if a.dry_run:
            print(" ".join(ff))
            print(" ".join(mc))
            continue
        os.makedirs(a.out, exist_ok=True)
        for cmd in (ff, mc):
            rc = subprocess.run(cmd, stdin=subprocess.DEVNULL).returncode
            if rc:
                return rc
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["score"]:
        spec = importlib.util.spec_from_file_location("scorecard", os.path.join(HERE, "scorecard.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        rest = argv[1:]
        if "--targets" not in rest and not any(a.startswith("--targets=") for a in rest):
            rest = rest + ["--targets", TARGETS]
        if "--sections-from" in rest and "--section-spec" not in rest:   # by_section targets live in format.json
            rest = rest + ["--section-spec", os.path.join(SKILL, "format.json")]
        return mod.main(rest)
    if argv[:1] == ["measure-sections"]:
        return main_sections(argv[1:])
    ap = argparse.ArgumentParser(description="Measure a video with this skill's measurer copy (see the module text).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("measure", help="measure a finished video")
    m.add_argument("video")
    m.add_argument("--out", default=None, help="measure folder (default: <video name>.measure next to the video)")
    m.add_argument("--dry-run", action="store_true", help="print the measurer command only")
    sub.add_parser("score", help="score a measure folder against reference/targets.json")
    a = ap.parse_args(argv)
    out = a.out or os.path.splitext(a.video)[0] + ".measure"
    cmd = measure_cmd(a.video, out)
    if a.dry_run:
        print(" ".join(cmd))
        return 0
    return subprocess.run(cmd, stdin=subprocess.DEVNULL).returncode


if __name__ == "__main__":
    sys.exit(main())
