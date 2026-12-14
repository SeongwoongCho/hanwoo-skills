#!/usr/bin/env python3
"""check - measure a finished video with this skill's own measurer copy, and score it against this skill's targets.

  python3 -I scripts/check.py measure <video> [--out DIR]
  python3 -I scripts/check.py score <measure folder> [--targets FILE] [--set targets] [--section intro|chapter|outro]
                                    [-o scorecard.md] [--json out.json] [--lang ko|en] [--strict]

measure runs measure/scripts/shorts_kit.py measure with the arguments in reference/targets.json (measure_args:
caption_roi, ink_max or ink_min, fps). score runs the scorecard (scripts/scorecard.py) with reference/targets.json
as the default target file. Nothing outside this skill folder is used. Standard library only.
Exit codes are those of the measurer and of the scorecard.
"""
import argparse
import importlib.util
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
TARGETS = os.path.join(SKILL, "reference", "targets.json")
KIT = os.path.join(SKILL, "measure", "scripts", "shorts_kit.py")


def measure_cmd(video, out, targets_file=TARGETS):
    with open(targets_file, encoding="utf-8") as f:
        ma = json.load(f).get("measure_args") or {}
    cmd = [sys.executable, "-I", KIT, "measure", video, "--out", out]
    if ma.get("caption_roi"):
        cmd += ["--caption-roi", str(ma["caption_roi"])]
    if ma.get("ink_max") is not None:
        cmd += ["--ink-max", str(ma["ink_max"])]
    elif ma.get("ink_min") is not None:
        cmd += ["--ink-min", str(ma["ink_min"])]
    if ma.get("fps"):
        cmd += ["--fps", str(ma["fps"])]
    return cmd


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["score"]:
        spec = importlib.util.spec_from_file_location("scorecard", os.path.join(HERE, "scorecard.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        rest = argv[1:]
        if "--targets" not in rest and not any(a.startswith("--targets=") for a in rest):
            rest = rest + ["--targets", TARGETS]
        return mod.main(rest)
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
