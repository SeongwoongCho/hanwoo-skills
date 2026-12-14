"""captions.py reads the canvas and the profile.

Vertical short-form input without any new option gives byte for byte what the script gave before: the goldens under
tests/fixtures/captions/golden/ were made by the unchanged script (commit 571df2c) from our own small fixtures. Landscape
and square have no built-in style default (the tool stops and names what is missing), the reading-speed standard comes
from the neighbouring video-measure profile file, and vertical-short default frame counts keep their length in seconds
at another fps.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import unittest

from tests import helpers as H

EDIT = os.path.join(H.REPO, "skills", "video-edit")
CAPTIONS = os.path.join(EDIT, "scripts", "captions.py")
FIX = os.path.join(H.REPO, "tests", "fixtures", "captions")
GOLDEN = os.path.join(FIX, "golden")
PROFILES = os.path.join(H.SKILL, "profiles")
NO_STYLE = "스타일 기본값이 없다(레퍼런스를 재야 한다)"
NO_STANDARD = "읽기 속도: 기준 없음"
SHORT_HOLD = "유지 시간 부족"
ENV = {"LC_ALL": "C.UTF-8", "COLUMNS": "80", "NO_COLOR": "1", "TERM": "dumb"}

# name, arguments (cwd = work folder: in/ holds the fixtures, o/ the outputs), files of o/ that are pinned
CASES = [
    ("plan_default", ["plan", "in/words.json", "-o", "o/plan.json"], ["plan.json", "plan.screens.txt"]),
    ("plan_fps60", ["plan", "in/words.json", "-o", "o/plan60.json", "--fps", "60"], ["plan60.json", "plan60.screens.txt"]),
    ("plan_emph", ["plan", "in/words.json", "-o", "o/emph.json", "--emphasis", "맨홀 뚜껑,둥근"], ["emph.json"]),
    ("check_plan", ["check", "o/plan.json", "-o", "o/check.json", "--md", "o/check.md"], ["check.json", "check.md"]),
    ("check_plan60", ["check", "o/plan60.json"], []),
    ("check_list", ["check", "in/list_hold.json", "-o", "o/check_list.json"], ["check_list.json"]),
    ("ass_default", ["ass", "o/emph.json", "-o", "o/default.ass"], ["default.ass", "default.times.json"]),
    ("ass_style", ["ass", "o/emph.json", "-o", "o/styled.ass", "--style", "in/style_vertical.json"], ["styled.ass"]),
    ("ass_highlight", ["ass", "o/emph.json", "-o", "o/hl.ass", "--mode", "highlight"], ["hl.ass"]),
    ("ass_print_style", ["ass", "o/plan.json", "-o", "o/ps.ass", "--print-style"], []),
    ("ass_list", ["ass", "in/list_hold.json", "-o", "o/list.ass"], ["list.ass"]),
    ("ass_plan60_style", ["ass", "o/plan60.json", "-o", "o/p60s.ass", "--style", "in/style_vertical.json"], ["p60s.ass"]),
]


def golden_name(fname):
    """.ass files are kept as .ass.txt (the repository tracks no subtitle files)."""
    return fname + ".txt" if fname.endswith(".ass") else fname


def run(script, args, cwd, env=None):
    """Run a captions.py as [python -I script *args] in cwd. Returns (exit code, stdout, stderr) with cwd -> <OUT>."""
    p = subprocess.run([sys.executable, "-I", script] + [str(a) for a in args], cwd=cwd, stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
                       env=dict(os.environ, **ENV, **(env or {})))
    out = p.stdout.decode("utf-8").replace(cwd, "<OUT>")
    err = p.stderr.decode("utf-8").replace(cwd, "<OUT>")
    return p.returncode, out, err


def work_folder(base):
    """base/in = every fixture file (not the goldens), base/o = empty."""
    os.makedirs(os.path.join(base, "o"))
    shutil.copytree(FIX, os.path.join(base, "in"), ignore=shutil.ignore_patterns("golden"))
    return base


def run_cases(script, base):
    """Run CASES in order in one work folder. Returns {case: {"exit.txt", "stdout.txt", "stderr.txt", pinned files}}."""
    res = {}
    for name, args, files in CASES:
        rc, out, err = run(script, args, base)
        got = {"exit.txt": "%d\n" % rc, "stdout.txt": out, "stderr.txt": err}
        for fname in files:
            path = os.path.join(base, "o", fname)
            got[golden_name(fname)] = read(path) if os.path.exists(path) else "(missing)"
        res[name] = got
    return res


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return path


class VerticalShortIsUnchanged(unittest.TestCase):
    """No new option: plan, check and ass give what the unchanged script gave."""

    @classmethod
    def setUpClass(cls):
        cls.base = work_folder(os.path.join(H.class_tmp(cls, "cap-"), "w"))
        cls.got = run_cases(CAPTIONS, cls.base)

    def test_outputs_match_the_goldens(self):
        self.assertTrue(os.path.isdir(GOLDEN), "goldens missing")
        for name, _, _ in CASES:
            for fname, text in sorted(self.got[name].items()):
                with self.subTest(case=name, file=fname):
                    self.assertEqual(text, read(os.path.join(GOLDEN, name, fname)))

    def test_vertical_canvas_and_profile_options_change_nothing(self):
        for extra in (["--canvas", "1080x1920"], ["--profile", "vertical-short"], ["--canvas", "1080x1920", "--profile", "auto"]):
            with self.subTest(extra=extra):
                rc, out, _ = run(CAPTIONS, ["plan", "in/words.json", "-o", "o/plan_v.json"] + extra, self.base)
                self.assertEqual(rc, 0)
                self.assertEqual(read(os.path.join(self.base, "o", "plan_v.json")),
                                 read(os.path.join(GOLDEN, "plan_default", "plan.json")))
                self.assertEqual(out.replace("plan_v", "plan"), read(os.path.join(GOLDEN, "plan_default", "stdout.txt")))
                rc, out, _ = run(CAPTIONS, ["check", "o/plan.json", "-o", "o/check_v.json", "--md", "o/check.md"] + extra,
                                 self.base)
                self.assertEqual((rc, out), (0, read(os.path.join(GOLDEN, "check_plan", "stdout.txt"))))
                self.assertEqual(read(os.path.join(self.base, "o", "check_v.json")),
                                 read(os.path.join(GOLDEN, "check_plan", "check.json")))
                rc, out, _ = run(CAPTIONS, ["ass", "o/emph.json", "-o", "o/default_v.ass"] + extra, self.base)
                self.assertEqual(rc, 0)
                self.assertEqual(read(os.path.join(self.base, "o", "default_v.ass")),
                                 read(os.path.join(GOLDEN, "ass_default", "default.ass.txt")))

    def test_check_with_vertical_options_matches_golden(self):
        rc, out, _ = run(CAPTIONS, ["check", "in/list_hold.json", "--profile", "vertical-short"], self.base)
        rc0, out0, _ = run(CAPTIONS, ["check", "in/list_hold.json"], self.base)
        self.assertEqual((rc, out), (rc0, out0))
        self.assertIn(SHORT_HOLD, out)


class NoStyleDefaultOutsideVerticalShort(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = work_folder(os.path.join(H.class_tmp(cls, "cap-"), "w"))
        rc, _, err = run(CAPTIONS, ["plan", "in/words.json", "-o", "o/plan.json", "--emphasis", "둥근"], cls.base)
        assert rc == 0, err

    def test_ass_stops_without_style_values(self):
        for canvas, name in (("1920x1080", "landscape"), ("1080x1080", "square")):
            with self.subTest(canvas=canvas):
                rc, out, err = run(CAPTIONS, ["ass", "o/plan.json", "-o", "o/x.ass", "--canvas", canvas], self.base)
                self.assertEqual(rc, 2)
                self.assertIn(NO_STYLE, err)
                self.assertIn(name, err)
                for key in ("font_size", "x", "y", "anchor", "mode", "enter", "emphasis"):
                    self.assertIn(key, err)
                self.assertFalse(os.path.exists(os.path.join(self.base, "o", "x.ass")))

    def test_style_with_only_play_res_stops(self):
        for res in ([1920, 1080], [1080, 1080]):
            with self.subTest(res=res):
                st = write_json(os.path.join(self.base, "o", "res.json"), {"play_res": res})
                rc, _, err = run(CAPTIONS, ["ass", "o/plan.json", "-o", "o/y.ass", "--style", st], self.base)
                self.assertEqual(rc, 2)
                self.assertIn(NO_STYLE, err)
                self.assertIn("font_size", err)
                self.assertNotIn("play_res", err.split("빠진 값")[-1])

    def test_vertical_values_are_not_scaled_to_another_vertical_canvas(self):
        rc, _, err = run(CAPTIONS, ["ass", "o/plan.json", "-o", "o/z.ass", "--canvas", "720x1280"], self.base)
        self.assertEqual(rc, 2)
        self.assertIn(NO_STYLE, err)
        self.assertIn("vertical-short", err)

    def test_plan_stops_without_fps_and_grouping_values(self):
        for canvas in ("1920x1080", "1080x1080"):
            with self.subTest(canvas=canvas):
                rc, _, err = run(CAPTIONS, ["plan", "in/words.json", "-o", "o/p.json", "--canvas", canvas], self.base)
                self.assertEqual(rc, 2)
                self.assertIn(NO_STYLE, err)
                for opt in ("--fps", "--max-chars-per-line", "--max-lines", "--max-words", "--gap-break", "--lead-frames",
                            "--min-hold", "--tail"):
                    self.assertIn(opt, err)
                self.assertNotIn("--reading-cps", err)     # a defect standard, read from the profile file

    def test_check_stops_without_fps_and_values(self):
        rc, _, err = run(CAPTIONS, ["check", "in/list_hold.json", "--profile", "landscape"], self.base)
        self.assertEqual(rc, 2)
        self.assertIn(NO_STYLE, err)
        self.assertIn("fps", err)
        rc, _, err = run(CAPTIONS, ["check", "in/list_hold.json", "--profile", "square", "--fps", "30"], self.base)
        self.assertEqual(rc, 2)
        self.assertIn(NO_STYLE, err)
        for opt in ("--min-hold", "--max-lines", "--max-chars-per-line"):
            self.assertIn(opt, err)


class LandscapeWithAStyle(unittest.TestCase):
    GROUPING = ["--fps", "25", "--max-chars-per-line", "20", "--max-lines", "2", "--max-words", "7", "--gap-break", "0.4",
                "--lead-frames", "0", "--min-hold", "0.4", "--tail", "0.3"]

    @classmethod
    def setUpClass(cls):
        cls.base = work_folder(os.path.join(H.class_tmp(cls, "cap-"), "w"))
        cls.plan = run(CAPTIONS, ["plan", "in/words.json", "-o", "o/plan.json", "--canvas", "1920x1080", "--emphasis", "둥근"]
                       + cls.GROUPING, cls.base)

    def test_plan_uses_the_given_values(self):
        rc, out, err = self.plan
        self.assertEqual(rc, 0, err)
        table = H.read_json(os.path.join(self.base, "o", "plan.json"))
        self.assertEqual(table["fps"], 25.0)
        self.assertEqual(table["settings"]["max_chars_per_line"], 20)
        self.assertIsNone(table["settings"]["reading_cps"])
        self.assertIn(NO_STANDARD, out)

    def test_ass_bakes_the_canvas_and_the_style_positions(self):
        for extra in (["--canvas", "1920x1080"], []):          # --canvas, or the style's play_res alone
            with self.subTest(extra=extra):
                rc, out, err = run(CAPTIONS, ["ass", "o/plan.json", "-o", "o/l.ass", "--style", "in/style_landscape.json"]
                                   + extra, self.base)
                self.assertEqual(rc, 0, err)
                ass = read(os.path.join(self.base, "o", "l.ass"))
                self.assertIn("PlayResX: 1920\nPlayResY: 1080\n", ass)
                self.assertIn("Style: Cap,Noto Sans CJK KR,60,", ass)
                self.assertIn("\\pos(960.0,1000.0)", ass)
                self.assertNotIn("\\pos(540.0,1290.0)", ass)
                self.assertIn("scale=960:540,", out)
                self.assertNotIn("540:960", out)
                self.assertIn("25fps", out)

    def test_canvas_and_play_res_must_agree(self):
        rc, _, err = run(CAPTIONS, ["ass", "o/plan.json", "-o", "o/c.ass", "--style", "in/style_landscape.json",
                                    "--canvas", "1280x720"], self.base)
        self.assertEqual(rc, 2)
        self.assertIn("play_res", err)

    def test_highlight_mode_needs_its_colour(self):
        rc, _, err = run(CAPTIONS, ["ass", "o/plan.json", "-o", "o/h.ass", "--style", "in/style_landscape.json",
                                    "--mode", "highlight"], self.base)
        self.assertEqual(rc, 2)
        self.assertIn(NO_STYLE, err)
        self.assertIn("highlight.color", err)


class ReadingSpeedStandard(unittest.TestCase):
    VALUES = ["--fps", "30", "--min-hold", "0.3", "--max-lines", "2", "--max-chars-per-line", "20"]

    @classmethod
    def setUpClass(cls):
        cls.base = work_folder(os.path.join(H.class_tmp(cls, "cap-"), "w"))

    def check(self, *args, script=CAPTIONS):
        return run(script, ["check", "in/list_hold.json"] + list(args), self.base)

    def test_landscape_has_no_reading_speed_standard(self):
        rc, out, err = self.check("--profile", "landscape", "-o", "o/l.json", *self.VALUES)
        self.assertEqual(rc, 0, err)
        self.assertIn(NO_STANDARD, out)
        self.assertNotIn(SHORT_HOLD, out)
        rep = H.read_json(os.path.join(self.base, "o", "l.json"))
        self.assertIsNone(rep["settings"]["reading_cps"])
        self.assertFalse([i for i in rep["issues"] if i["issue"].startswith(SHORT_HOLD)])
        self.assertTrue(all(r["cps"] for r in rep["rows"]))           # characters per second are still measured

    def test_vertical_short_reads_the_profile_file(self):
        rc, out, _ = self.check("-o", "o/v.json")
        self.assertEqual(rc, 0)
        self.assertNotIn(NO_STANDARD, out)
        self.assertIn(SHORT_HOLD, out)
        self.assertEqual(H.read_json(os.path.join(self.base, "o", "v.json"))["settings"]["reading_cps"], 12.0)

    def test_profile_is_picked_from_the_canvas(self):
        for canvas, none in (("1920x1080", True), ("1080x1080", True), ("1080x1920", False)):
            with self.subTest(canvas=canvas):
                rc, out, err = self.check("--canvas", canvas, *self.VALUES)
                self.assertEqual(rc, 0, err)
                self.assertEqual(NO_STANDARD in out, none)
                self.assertEqual(SHORT_HOLD in out, not none)

    def test_baseline_file(self):
        rc, out, _ = self.check("--baseline", "in/baseline_null.json")
        self.assertEqual(rc, 0)
        self.assertIn(NO_STANDARD, out)
        self.assertNotIn(SHORT_HOLD, out)
        rc, _, _ = self.check("--baseline", "in/baseline_cps8.json", "-o", "o/b8.json")
        flagged = [i["i"] for i in H.read_json(os.path.join(self.base, "o", "b8.json"))["issues"] if i["issue"].startswith(SHORT_HOLD)]
        self.assertEqual(flagged, [1, 2])                # 9 chars in 1 s passes 12/s but not 8/s
        rc, _, _ = self.check("--baseline", "in/baseline_cps8.json", "--reading-cps", "12", "-o", "o/b12.json")
        flagged = [i["i"] for i in H.read_json(os.path.join(self.base, "o", "b12.json"))["issues"] if i["issue"].startswith(SHORT_HOLD)]
        self.assertEqual(flagged, [2])                   # the option wins over the file

    def test_missing_neighbour_skill(self):
        lone = os.path.join(H.tmp(self, "cap-lone-"), "skills", "video-edit", "scripts")
        os.makedirs(lone)
        script = shutil.copy(CAPTIONS, lone)
        rc, _, err = self.check(script=script)
        self.assertEqual(rc, 2)
        self.assertIn("video-measure", err)
        self.assertIn("설치", err)
        rc, out, err = self.check("--baseline", "in/baseline_cps8.json", script=script)
        self.assertEqual(rc, 0, err)
        rc, _, err = run(script, ["ass", "in/list_hold.json", "-o", "o/lone.ass"], self.base)
        self.assertEqual(rc, 0, err)                     # ass needs no defect standard


class DefaultFramesKeepTheirLength(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = work_folder(os.path.join(H.class_tmp(cls, "cap-"), "w"))
        for fps in ("30", "60"):
            rc, _, err = run(CAPTIONS, ["plan", "in/words.json", "-o", "o/p%s.json" % fps, "--fps", fps], cls.base)
            assert rc == 0, err

    def ass(self, table, out, *extra):
        rc, stdout, err = run(CAPTIONS, ["ass", table, "-o", out] + list(extra), self.base)
        self.assertEqual(rc, 0, err)
        return read(os.path.join(self.base, out)), stdout

    def test_print_style_converts_frames(self):
        _, out = self.ass("o/p60.json", "o/a.ass", "--print-style")
        style = json.loads(out[out.index("{"):])
        self.assertEqual((style["enter"]["frames"], style["enter"]["fade_frames"]), (8, 4))
        _, out = self.ass("o/p30.json", "o/b.ass", "--print-style")
        style = json.loads(out[out.index("{"):])
        self.assertEqual((style["enter"]["frames"], style["enter"]["fade_frames"]), (4, 2))

    def test_default_at_60_equals_the_doubled_frames(self):
        default, _ = self.ass("o/p60.json", "o/d60.ass")
        doubled = write_json(os.path.join(self.base, "o", "dbl.json"), {"enter": {"frames": 8, "fade_frames": 4}})
        given, _ = self.ass("o/p60.json", "o/g60.ass", "--style", doubled)
        self.assertEqual(default, given)
        kept = write_json(os.path.join(self.base, "o", "kept.json"), {"enter": {"frames": 4, "fade_frames": 2}})
        explicit, _ = self.ass("o/p60.json", "o/k60.ass", "--style", kept)
        self.assertNotEqual(default, explicit)          # frames written in a style are frames of that video

    def test_explicit_frames_at_30_equal_default(self):
        default, _ = self.ass("o/p30.json", "o/d30.ass")
        kept = write_json(os.path.join(self.base, "o", "kept30.json"), {"enter": {"frames": 4, "fade_frames": 2}})
        explicit, _ = self.ass("o/p30.json", "o/k30.ass", "--style", kept)
        self.assertEqual(default, explicit)


class ProfileTable(unittest.TestCase):
    def module(self):
        spec = importlib.util.spec_from_file_location("captions_under_test", CAPTIONS)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_vertical_short_table_matches_the_profile_file(self):
        mod = self.module()
        spec = H.read_json(os.path.join(PROFILES, "vertical-short.json"))["universal"]
        table = mod.PROFILE_TABLES["vertical-short"]
        self.assertEqual(tuple(table["canvas"]), (spec["spec"]["width"], spec["spec"]["height"]))
        self.assertEqual(table["fps"], spec["spec"]["fps"])
        self.assertEqual(tuple(table["style"]["play_res"]), tuple(table["canvas"]))
        # the help text shows the reading-speed default; the value used is the profile file's
        self.assertEqual(mod.GROUP_DEFAULTS["reading_cps"], float(spec["reading_speed_max"]["value"]))
        self.assertEqual(set(mod.PROFILE_TABLES), {"vertical-short"})

    def test_profile_choice_follows_video_measure(self):
        mod = self.module()
        for w, h, name in ((1080, 1920, "vertical-short"), (1920, 1080, "landscape"), (1080, 1080, "square"),
                           (720, 1280, "vertical-short")):
            self.assertEqual(mod.auto_profile(w, h), name)

    def test_help_lists_the_new_options(self):
        for cmd, opts in (("plan", ["--canvas", "--profile", "--baseline"]), ("check", ["--canvas", "--profile", "--baseline"]),
                          ("ass", ["--canvas", "--profile"])):
            p = subprocess.run([sys.executable, "-I", CAPTIONS, cmd, "-h"], stdout=subprocess.PIPE, text=True,
                               env=dict(os.environ, **ENV))
            for opt in opts:
                self.assertIn(opt, p.stdout, cmd)


if __name__ == "__main__":
    unittest.main()
