"""video-forge: the caption region reaches the measurer (check.py measure, the skill's check.py, calibrate),
scaled to a render smaller than the canvas, so caption_changes_per_sec / caption_hold_median_s are measured.
A video whose height cannot be read stops (exit 2) instead of being measured in canvas pixels."""
import importlib.util
import json
import os
import subprocess
import sys
import unittest

from tests import helpers as H

VF = os.path.join(H.REPO, "skills", "video-forge")
CHECK = os.path.join(VF, "scripts", "check.py")


def load(name, path):
    sp = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


COMPILE = load("t_compile", os.path.join(VF, "scripts", "compile.py"))
SKCHECK = load("t_skcheck", os.path.join(VF, "skeleton", "scripts", "check.py"))
FCHECK = load("t_fcheck", CHECK)

SPEC = {"meta": {"canvas": {"w": 1080, "h": 1920, "fps": 30}},
        "captions": {"knobs": {"size_px": 88, "color": "#1B1B1B", "one_line_y_px": 1437, "two_line_y_px": [1369, 1456]}}}
LAND = {"meta": {"canvas": {"w": 1920, "h": 1080, "fps": 30}},
        "captions": {"knobs": {"size_px": 60, "color": "#FFFFFF", "one_line_y_px": 960, "two_line_y_px": [900, 970]}}}
# top line 1369 - 88 = 1281 -> 1280; bottom 1456 + 88 - 1280 = 264 -> 280
ROI = "0:1280:1080:280"
HALF = "0:640:540:140"


class CaptionsMeasure(unittest.TestCase):
    def test_measure_args_keep_canvas(self):
        ma = COMPILE.measure_args(SPEC)
        self.assertEqual(ma["caption_roi"], ROI)
        self.assertEqual((ma["canvas_w"], ma["canvas_h"]), (1080, 1920))

    def test_region_top_is_the_highest_line(self):
        # the one-line row sits below the first of two lines: the region starts above the higher one
        s = json.loads(json.dumps(SPEC))
        s["captions"]["knobs"]["one_line_y_px"] = 1500
        self.assertEqual(COMPILE.measure_args(s)["caption_roi"].split(":")[1], "1280")
        self.assertEqual(COMPILE.measure_args(LAND)["caption_roi"], "0:840:1920:200")

    def test_scale_roi(self):
        self.assertEqual(COMPILE.scale_roi("0:1340:1080:220", 0.5), "0:670:540:110")
        self.assertEqual(SKCHECK.scale_roi("0:1340:1080:220", 0.5), "0:670:540:110")
        self.assertEqual(COMPILE.scale_roi("0:895:1920:105", 1 / 3), "0:298:640:35")

    def test_measure_argv_scales_and_refuses_an_unknown_height(self):
        ma = COMPILE.measure_args(SPEC)
        self.assertIn(ROI, COMPILE.measure_argv(ma, 1920))
        self.assertIn(HALF, COMPILE.measure_argv(ma, 960))
        with self.assertRaises(ValueError):
            COMPILE.measure_argv(ma, None)            # canvas_h known, height unknown: no canvas-pixel region
        self.assertIn("0:1340:1080:220", COMPILE.measure_argv({"caption_roi": "0:1340:1080:220"}, None))  # no canvas_h
        self.assertIn("--ink-max", COMPILE.measure_argv(ma, 960))
        land = COMPILE.measure_argv(COMPILE.measure_args(LAND), 540)
        self.assertIn("--ink-min", land)
        roi = land[land.index("--caption-roi") + 1]
        self.assertTrue(roi.startswith("0:") and roi.split(":")[2] == "960", roi)

    def test_forge_check_measure_cmd(self):
        cmd = FCHECK.spec_measure_cmd("v.mp4", "m", SPEC, kit="kit.py", video_h=960, extra=["--no-sheet"])
        self.assertEqual(cmd[2:5], ["kit.py", "measure", "v.mp4"])
        self.assertEqual(cmd[cmd.index("--caption-roi") + 1], HALF)
        self.assertEqual(cmd[-1], "--no-sheet")

    def test_forge_check_measure_dry_run_cli(self):
        d = H.tmp(self)
        sp = os.path.join(d, "format.json")
        with open(sp, "w", encoding="utf-8") as f:
            json.dump(SPEC, f)
        args = [sys.executable, "-I", CHECK, "measure", os.path.join(d, "none.mp4"), "--spec", sp,
                "--out", os.path.join(d, "m"), "--dry-run"]
        p = subprocess.run(args, capture_output=True, text=True)
        self.assertEqual(p.returncode, 2, p.stdout)                # unreadable video: stop, not the canvas region
        self.assertIn("height", p.stderr)
        p = subprocess.run(args + ["--video-h", "1920"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("--caption-roi " + ROI, p.stdout)

    def test_skill_check_measure_cmd_scales(self):
        d = H.tmp(self)
        tf = os.path.join(d, "targets.json")
        with open(tf, "w", encoding="utf-8") as f:
            json.dump({"measure_args": COMPILE.measure_args(SPEC)}, f)
        full = SKCHECK.measure_cmd("v.mp4", "m", tf, video_h=1920)
        half = SKCHECK.measure_cmd("v.mp4", "m", tf, video_h=960)
        self.assertEqual(full[full.index("--caption-roi") + 1], ROI)
        self.assertEqual(half[half.index("--caption-roi") + 1], HALF)
        with self.assertRaises(ValueError):
            SKCHECK.measure_cmd(os.path.join(d, "none.mp4"), "m", tf)   # height unreadable
        with open(tf, "w", encoding="utf-8") as f:   # an old targets.json without canvas_h: unchanged
            json.dump({"measure_args": {"caption_roi": "0:1340:1080:220"}}, f)
        old = SKCHECK.measure_cmd("v.mp4", "m", tf, video_h=960)
        self.assertEqual(old[old.index("--caption-roi") + 1], "0:1340:1080:220")

    def test_section_clips_use_the_source_height(self):
        # the clips do not exist when the commands are made: the source video's height fits the region
        d = H.tmp(self)
        tf = os.path.join(d, "targets.json")
        with open(tf, "w", encoding="utf-8") as f:
            json.dump({"measure_args": COMPILE.measure_args(SPEC)}, f)
        old = SKCHECK.TARGETS
        SKCHECK.TARGETS = tf
        try:
            SKCHECK.measure_cmd.__defaults__ = (tf, None)
            tl = {"duration": 20, "sections": [{"kind": "intro", "start": 0}, {"kind": "chapter", "start": 8}]}
            jobs, _ = SKCHECK.section_cmds("half.mp4", tl, os.path.join(d, "sec"), video_h=960)
            for _, _, mc in jobs:
                self.assertEqual(mc[mc.index("--caption-roi") + 1], HALF)
            with self.assertRaises(ValueError):
                SKCHECK.section_cmds(os.path.join(d, "none.mp4"), tl, os.path.join(d, "sec"))
        finally:
            SKCHECK.TARGETS = old
            SKCHECK.measure_cmd.__defaults__ = (old, None)


if __name__ == "__main__":
    unittest.main()
