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
        self.assertIn("RESULT pass=5 caution=0 fail=2 allowed=0 no_target=", p.stdout)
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
        self.assertEqual(p.returncode, 2, p.stdout)         # no height to fit the region to: stop
        p = self.run_py(ck, "measure-sections", os.path.join(self.d, "none.mp4"), "--timeline", self.tl,
                        "--out", out, "--dry-run", "--video-h", "540")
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
        self.assertIn("--caption-roi 0:450:960:60", ms[0])   # half-height source: the region halves
        self.assertIn("chapter at 50 s skipped", p.stderr)

    def test_skill_score_finds_the_measured_sections(self):
        # measure-sections wrote <measure>/sections (sections.json + <kind>-m): score adds the rows by itself
        ck = self.skill()
        self.put("m/sections/sections.json", dict(TIMELINE, skipped=["chapter at 50 s"], measured=["intro", "chapter", "outro"]))
        self.put("m/sections/intro-m/measure.json", INTRO)
        self.put("m/sections/chapter-m/measure.json", CHAPTER)
        js = os.path.join(self.d, "sc.json")
        p = self.run_py(ck, "score", os.path.join(self.d, "m"), "--lang", "en", "--json", js)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("| intro:events_per_10s | 20 | 15 ~ 16 | fail |", p.stdout)
        self.assertIn("- note: one section per kind was measured, the first (skipped: chapter at 50 s)", p.stdout)
        self.assertIn("chapter:calm_share", [r["metric"] for r in H.read_json(js)["rows"]])

    def test_skill_score_without_section_measures_leaves_them_unmeasured(self):
        ck = self.skill()
        js = os.path.join(self.d, "sc.json")
        p = self.run_py(ck, "score", "-o", os.path.join(self.d, "sc.md"), os.path.join(self.d, "m"), "--json", js)
        self.assertEqual(p.returncode, 0, p.stderr)
        rows = {r["metric"]: r for r in H.read_json(js)["rows"]}
        for k in ("intro:cuts_per_min", "intro:events_per_10s", "chapter:cuts_per_min", "chapter:calm_share"):
            self.assertEqual(rows[k]["verdict"], "unmeasured", k)
            self.assertIsNotNone(rows[k]["target"], k)
        self.assertIn("measure-sections", p.stdout)        # the header says how to measure them
        self.assertRegex(p.stdout, r"unmeasured=4\n")
        # --section asks for one section's targets: no section rows are added
        p = self.run_py(ck, "score", os.path.join(self.d, "m"), "--targets", self.spec, "--section", "intro", "--json", js)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertFalse(any(":" in r["metric"] for r in H.read_json(js)["rows"]))

    def test_profile_peak_ceiling_stricter_than_the_target(self):
        prof = self.put("profile.json", {"profile": "landscape", "universal": {"true_peak_max": {"value": -1.0}}})
        spec = self.put("peak.json", {"meta": {}, "audio": {"targets": {"true_peak_dbtp": [-3.0, -0.8]}}})
        for tp, verdict in ((-0.9, "fail"), (-1.5, "pass")):
            with self.subTest(tp=tp):
                m = self.put("pk/measure.json", {"audio": {"true_peak": tp}})
                js = os.path.join(self.d, "pk.json")
                p = self.run_py(CHECK, m, "--targets", spec, "--profile", prof, "--lang", "en", "--json", js)
                self.assertEqual(p.returncode, 0, p.stderr)
                rows = {r["metric"]: r for r in H.read_json(js)["rows"]}
                self.assertEqual(rows["true_peak_dbtp"]["verdict"], "pass")      # the target itself is not changed
                self.assertEqual(rows["true_peak_dbtp:profile_max"]["verdict"], verdict)
                self.assertTrue(rows["true_peak_dbtp:profile_max"]["defect"])
                self.assertIn("profile limit is stricter", p.stdout)
                self.assertIn("| true_peak_dbtp:profile_max | %s | <= -1 | %s |" % (("%.3f" % tp).rstrip("0"), verdict), p.stdout)
        # a target inside the ceiling: no extra row, no note
        tight = self.put("tight.json", {"meta": {}, "audio": {"targets": {"true_peak_dbtp": [-3.0, -1.2]}}})
        p = self.run_py(CHECK, m, "--targets", tight, "--profile", prof, "--lang", "en")
        self.assertNotIn("profile_max", p.stdout)
        self.assertNotIn("stricter", p.stdout)

    def test_skill_score_passes_its_profile(self):
        ck = self.skill()
        s = os.path.dirname(os.path.dirname(ck))
        os.makedirs(os.path.join(s, "measure", "profiles"))
        with open(os.path.join(s, "measure", "profiles", "landscape.json"), "w", encoding="utf-8") as f:
            json.dump({"profile": "landscape", "universal": {"true_peak_max": {"value": -1.0}}}, f)
        with open(os.path.join(s, "reference", "targets.json"), "w", encoding="utf-8") as f:
            json.dump({"profile": "landscape", "targets": {"true_peak_dbtp": [-3.0, -0.8]}}, f)
        self.put("m/measure.json", dict(WHOLE, audio={"true_peak": -0.9}))
        p = self.run_py(ck, "score", os.path.join(self.d, "m"), "--lang", "en")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("| true_peak_dbtp:profile_max | -0.9 | <= -1 | fail |", p.stdout)


if __name__ == "__main__":
    unittest.main()
