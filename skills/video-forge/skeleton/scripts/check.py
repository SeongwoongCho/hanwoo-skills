#!/usr/bin/env python3
"""check - measure a finished video with this skill's own measurer copy, and score it against this skill's targets.

  python3 -I scripts/check.py measure <video> [--out DIR] [--video-h N]
  python3 -I scripts/check.py score <measure folder> [--targets FILE] [--set targets] [--section intro|chapter|outro]
                                    [--sections-from timeline.json --section-measures DIR]
                                    [-o scorecard.md] [--json out.json] [--lang ko|en] [--strict]
  python3 -I scripts/check.py measure-sections <video> --timeline timeline.json --out DIR [--video-h N] [--dry-run]

measure runs measure/scripts/shorts_kit.py measure with the arguments in reference/targets.json (measure_args:
caption_roi, ink_max or ink_min, fps; the roi is scaled to a video that is not canvas_h tall, e.g. a half-size render).
A video whose height ffprobe cannot read (and no --video-h) stops with exit 2: the roi is never left in canvas pixels.
score runs the scorecard (scripts/scorecard.py) with reference/targets.json as the default target file and the
measurer profile measure/profiles/<profile>.json (a true peak ceiling stricter than the target adds a row). When
format.json has section targets (rhythm.targets.by_section) and no --sections-from is given, score reads the section
measurements of <measure folder>/sections (written by measure-sections: sections.json and <kind>-m/) and scores rows
<kind>:<metric> with the whole video; without them those rows are unmeasured (a fail in the gates).
The scorecard reads a row with reference samples (reference/targets.json "samples", format.json
rhythm.samples.by_section) in three levels: pass (in range), caution (outside, inside the 95% prediction interval
of the references), fail (outside it); allowed is the most rows a real reference fails when it is left out. Its last
line is RESULT pass= caution= fail= allowed= no_target= unmeasured=; the gates pass when fail <= allowed.
measure-sections cuts the first section of each kind (ffmpeg, 30 fps, no sound) to DIR/<kind>.mp4, measures it into
DIR/<kind>-m (the roi fitted to the source video's height) and writes DIR/sections.json (the sections and the ones
skipped: one clip per kind). Nothing outside this skill folder is used. Standard library only.
Exit codes are those of the measurer and of the scorecard (2 for unreadable input).
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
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
FORMAT = os.path.join(SKILL, "format.json")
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
    gets it scaled by video height / canvas_h (video_h: given, else read with ffprobe when canvas_h is known).
    ValueError when canvas_h is known and the height cannot be read."""
    with open(targets_file, encoding="utf-8") as f:
        ma = json.load(f).get("measure_args") or {}
    cmd = [sys.executable, "-I", KIT, "measure", video, "--out", out]
    if ma.get("caption_roi"):
        roi, ch = str(ma["caption_roi"]), ma.get("canvas_h")
        if ch:
            vh = video_h or video_height(video)
            if not vh:
                raise ValueError("cannot read the height of %s (ffprobe): the caption region is in canvas pixels "
                                 "(canvas_h %s); give --video-h" % (video, ch))
            if int(vh) != int(ch):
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


def section_cmds(video, timeline, out, video_h=None):
    """[(kind, ffmpeg cmd, measurer cmd)] for the first section of each kind of a timeline (sections: [{kind, start}]):
    the clip runs from its start to the next section's start (the last to the timeline duration, else to the end),
    re-encoded at 30 fps without sound into out/<kind>.mp4 and measured into out/<kind>-m. The clip keeps the source
    video's size, so the caption roi is fitted to the source video's height (video_h, else ffprobe on the video:
    the clip does not exist yet). Also the skipped ones."""
    secs = [s for s in (timeline.get("sections") or []) if isinstance(s, dict) and "start" in s and s.get("kind")]
    if not secs:
        raise ValueError("the timeline has no sections with kind and start")
    secs.sort(key=lambda s: float(s["start"]))
    vh = video_h or video_height(video)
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
        jobs.append((s["kind"], ff, measure_cmd(clip, os.path.join(out, "%s-m" % s["kind"]), video_h=vh)))
    return jobs, skipped


def main_sections(argv):
    ap = argparse.ArgumentParser(prog="check.py measure-sections",
                                 description="Cut each section kind of a timeline out of a video and measure each clip.")
    ap.add_argument("video")
    ap.add_argument("--timeline", required=True, help="timeline.json with sections [{kind, start}]")
    ap.add_argument("--out", required=True, help="folder for <kind>.mp4, <kind>-m/ and sections.json "
                                                 "(<measure folder>/sections is what score reads by itself)")
    ap.add_argument("--video-h", type=int, help="video height in pixels (default: read with ffprobe; unreadable: exit 2)")
    ap.add_argument("--dry-run", action="store_true", help="print the commands only")
    a = ap.parse_args(argv)
    try:
        with open(a.timeline, encoding="utf-8") as f:
            tl = json.load(f)
        jobs, skipped = section_cmds(a.video, tl, a.out, a.video_h)
    except (OSError, ValueError, TypeError, AttributeError) as e:
        sys.stderr.write("error: %s\n" % e)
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
    if not a.dry_run:
        with open(os.path.join(a.out, "sections.json"), "w", encoding="utf-8") as f:
            json.dump({"duration": tl.get("duration"), "sections": tl.get("sections"), "skipped": skipped,
                       "measured": [k for k, _, _ in jobs]}, f, ensure_ascii=False, indent=1)
    return 0


VALUE_OPTS = {"--targets", "--set", "--section", "--sections-from", "--section-measures", "--section-spec", "--label",
              "-o", "--out", "--json", "--lang", "--profile", "--note"}


def has_opt(rest, name):
    return name in rest or any(a.startswith(name + "=") for a in rest)


def score_args(rest):
    """The scorecard arguments: this skill's targets, profile and (for a format with section targets) sections."""
    rest = list(rest)
    if not has_opt(rest, "--targets"):
        rest += ["--targets", TARGETS]
    lang = rest[rest.index("--lang") + 1] if "--lang" in rest and rest.index("--lang") + 1 < len(rest) else "ko"
    try:
        with open(TARGETS, encoding="utf-8") as f:
            profile = json.load(f).get("profile")
    except (OSError, ValueError, AttributeError):
        profile = None
    prof = os.path.join(SKILL, "measure", "profiles", "%s.json" % profile) if profile else None
    if prof and os.path.isfile(prof) and not has_opt(rest, "--profile"):
        rest += ["--profile", prof]
    if has_opt(rest, "--sections-from"):
        if not has_opt(rest, "--section-spec"):   # by_section targets live in format.json
            rest += ["--section-spec", FORMAT]
        return rest
    try:
        with open(FORMAT, encoding="utf-8") as f:
            by = ((json.load(f).get("rhythm") or {}).get("targets") or {}).get("by_section")
    except (OSError, ValueError, AttributeError):
        by = None
    if not by or has_opt(rest, "--section"):
        return rest
    folder, skip = None, False
    for x in rest:                                                    # the measure folder (the positional)
        if skip:
            skip = False
        elif x in VALUE_OPTS:
            skip = True
        elif not x.startswith("-"):
            folder = x
            break
    folder =os.path.dirname(folder) if folder and folder.endswith(".json") else folder
    sdir = os.path.join(folder or ".", "sections")
    sj = os.path.join(sdir, "sections.json")
    rest += ["--section-spec", FORMAT]
    if os.path.isfile(sj):
        rest += ["--sections-from", sj, "--section-measures", sdir]
        try:
            with open(sj, encoding="utf-8") as f:
                skipped = json.load(f).get("skipped") or []
        except (OSError, ValueError, AttributeError):
            skipped = []
        if skipped:
            rest += ["--note", ("구간은 종류마다 첫 구간만 쟀다(건너뜀: %s)" if lang == "ko" else
                                "one section per kind was measured, the first (skipped: %s)") % ", ".join(skipped)]
    else:
        rest += ["--sections-missing"]
    return rest


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["score"]:
        spec = importlib.util.spec_from_file_location("scorecard", os.path.join(HERE, "scorecard.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.main(score_args(argv[1:]))
    if argv[:1] == ["measure-sections"]:
        return main_sections(argv[1:])
    ap = argparse.ArgumentParser(description="Measure a video with this skill's measurer copy (see the module text).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("measure", help="measure a finished video")
    m.add_argument("video")
    m.add_argument("--out", default=None, help="measure folder (default: <video name>.measure next to the video)")
    m.add_argument("--video-h", type=int, help="video height in pixels (default: read with ffprobe; unreadable: exit 2)")
    m.add_argument("--dry-run", action="store_true", help="print the measurer command only")
    sub.add_parser("score", help="score a measure folder against reference/targets.json")
    a = ap.parse_args(argv)
    out = a.out or os.path.splitext(a.video)[0] + ".measure"
    try:
        cmd = measure_cmd(a.video, out, video_h=a.video_h)
    except ValueError as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    if a.dry_run:
        print(" ".join(cmd))
        return 0
    return subprocess.run(cmd, stdin=subprocess.DEVNULL).returncode


if __name__ == "__main__":
    sys.exit(main())
