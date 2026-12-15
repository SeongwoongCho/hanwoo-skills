"""video-forge check.py: one scorecard for a whole video and its sections (--sections-from a timeline,
--section-measures <dir>/<kind>-m/measure.json, targets from rhythm.targets.by_section), and the compiled skill's
check.py passing it through (score) and cutting the sections (measure-sections --dry-run). No rendering."""
import json
import os
import shutil
import subprocess
import sys
import unittest

from tests import helpers as H

VF = os.path.join(H.REPO, "skills", "video-forge")
CHECK = os.path.join(VF, "scripts", "check.py")
SKCHECK = os.path.join(VF, "skeleton", "scripts", "check.py")

WHOLE = {"measurer": {"name": "video-measure", "version": "9.9.9"}, "probe": {"duration": 100.0},
         "scan": {"cuts_per_min": 6.0, "events_per_10s": 12.0, "calm_share": 0.5}}
INTRO = {"probe": {"duration": 24.0}, "scan": {"cuts_per_min": 5.0, "events_per_10s": 20.0, "calm_share": 0.5}}
CHAPTER = {"probe": {"duration": 56.0}, "scan": {"cuts_per_min": 7.0, "events_per_10s": 9.0, "calm_share": 0.9}}
SPEC = {"meta": {"id": "t", "length": "long", "canvas": {"w": 1920, "h": 1080, "fps": 30}},
        "captions": {"knobs": {"size_px": 60, "color": "#FFFFFF", "one_line_y_px": 960}},
        "rhythm": {"targets": {"cuts_per_min": [5.0, 7.0], "events_per_10s": [10.0, 14.0], "calm_share": [0.4, 0.6],
                               "by_section": {"intro": {"cuts_per_min": [4.0, 6.0], "events_per_10s": [15.0, 16.0]},
                                              "chapter": {"cuts_per_min": [6.0, 8.0], "calm_share": [0.5, 0.6]}}}}}
TIMELINE = {"duration": 110.0, "sections": [{"kind": "intro", "start": 0.0}, {"kind": "chapter", "start": 24.0},
                                            {"kind": "chapter", "start": 50.0}, {"kind": "outro", "start": 80.0}]}


class Sections(unittest.TestCase):
    def setUp(self):
        self.d = H.tmp(self)
        self.put("m/measure.json", WHOLE)
        self.put("sec/intro-m/measure.json", INTRO)
        self.put("sec/chapter-m/measure.json", CHAPTER)
        self.spec = self.put("format.json", SPEC)
        self.tl = self.put("timeline.json", TIMELINE)

    def put(self, name, obj):
        p = os.path.join(self.d, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        return p

    def run_py(self, script, *args):
        return subprocess.run([sys.executable, "-I", script] + [str(a) for a in args], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)

    def test_whole_and_sections_in_one_scorecard(self):
        js = os.path.join(self.d, "sc.json")
        p = self.run_py(CHECK, os.path.join(self.d, "m"), "--targets", self.spec, "--sections-from", self.tl,
                        "--section-measures", os.path.join(self.d, "sec"), "--lang", "en", "--json", js, "--strict")
        rows = {r["metric"]: r for r in H.read_json(js)["rows"]}
        self.assertEqual(rows["cuts_per_min"]["verdict"], "pass")
        self.assertEqual(rows["intro:cuts_per_min"]["verdict"], "pass")
        self.assertEqual(rows["intro:events_per_10s"]["verdict"], "fail")
        self.assertEqual(rows["chapter:calm_share"]["verdict"], "fail")
        self.assertEqual(rows["chapter:cuts_per_min"]["measured"], 7.0)
        self.assertNotIn("intro:calm_share", rows)          # only the names the section lists
        self.assertEqual(rows["outro:*"]["verdict"], "no_target")   # no section targets, no measure needed
        self.assertIn("| intro:events_per_10s | 20 | 15 ~ 16 | fail |", p.stdout)
        self.assertIn("RESULT pass=5 fail=2 no_target=", p.stdout)
        self.assertEqual(p.returncode, 1, p.stderr)          # section fails count with --strict

    def test_missing_section_measure_and_bad_spec(self):
        shutil.move(os.path.join(self.d, "sec", "chapter-m"), os.path.join(self.d, "chapter-away"))
        p = self.run_py(CHECK, os.path.join(self.d, "m"), "--targets", self.spec, "--sections-from", self.tl,
                        "--section-measures", os.path.join(self.d, "sec"))
        self.assertEqual(p.returncode, 2, p.stdout)
        self.assertIn("chapter-m", p.stderr)
        p = self.run_py(CHECK, os.path.join(self.d, "m"), "--targets", self.spec, "--sections-from", self.tl)
        self.assertEqual(p.returncode, 2, p.stdout)   # --sections-from needs --section-measures
        flat = self.put("flat.json", {"targets": {"cuts_per_min": [5, 7]}})
        p = self.run_py(CHECK, os.path.join(self.d, "m"), "--targets", flat, "--sections-from", self.tl,
                        "--section-measures", os.path.join(self.d, "sec"))
        self.assertEqual(p.returncode, 2, p.stdout)   # no spec with by_section to read
        p = self.run_py(CHECK, os.path.join(self.d, "m"), "--targets", flat, "--section-spec", self.spec,
                        "--sections-from", self.tl, "--section-measures", os.path.join(self.d, "sec"), "--lang", "en")
        self.assertEqual(p.returncode, 2, p.stdout)   # chapter-m is still away

    def skill(self):
        s = os.path.join(self.d, "skill")
        os.makedirs(os.path.join(s, "scripts"))
        os.makedirs(os.path.join(s, "reference"))
        shutil.copy(SKCHECK, os.path.join(s, "scripts", "check.py"))
        shutil.copy(CHECK, os.path.join(s, "scripts", "scorecard.py"))
        shutil.copy(self.spec, os.path.join(s, "format.json"))
        with open(os.path.join(s, "reference", "targets.json"), "w", encoding="utf-8") as f:
            json.dump({"targets": {"cuts_per_min": [5.0, 7.0]},
                       "measure_args": {"caption_roi": "0:900:1920:120", "canvas_h": 1080, "ink_min": 165, "fps": 30}}, f)
        return os.path.join(s, "scripts", "check.py")

    def test_skill_score_passes_sections_through(self):
        ck = self.skill()
        p = self.run_py(ck, "score", os.path.join(self.d, "m"), "--sections-from", self.tl,
                        "--section-measures", os.path.join(self.d, "sec"), "--lang", "en")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("| intro:events_per_10s | 20 | 15 ~ 16 | fail |", p.stdout)
        self.assertIn("| cuts_per_min | 6 | 5 ~ 7 | pass |", p.stdout)

    def test_skill_measure_sections_dry_run(self):
        ck = self.skill()
        out = os.path.join(self.d, "cut")
        p = self.run_py(ck, "measure-sections", os.path.join(self.d, "none.mp4"), "--timeline", self.tl,
                        "--out", out, "--dry-run")
        self.assertEqual(p.returncode, 0, p.stderr)
        lines = [l for l in p.stdout.splitlines() if l.strip()]
        ff = [l for l in lines if l.startswith("ffmpeg ")]
        self.assertEqual(len(ff), 3, p.stdout)   # first section of each kind
        self.assertIn("-ss 0 -to 24", ff[0])
        self.assertIn("-ss 24 -to 50", ff[1])
        self.assertIn("-ss 80 -to 110", ff[2])
        self.assertTrue(all("fps=30" in l and " -an " in l for l in ff), ff)
        self.assertIn(os.path.join(out, "chapter.mp4"), ff[1])
        ms = [l for l in lines if " measure " in l and "shorts_kit.py" in l]
        self.assertEqual(len(ms), 3, p.stdout)
        self.assertIn(os.path.join(out, "intro-m"), ms[0])
        self.assertIn("--caption-roi", ms[0])
        self.assertIn("chapter at 50 s skipped", p.stderr)


if __name__ == "__main__":
    unittest.main()
