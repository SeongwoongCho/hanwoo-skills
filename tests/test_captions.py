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
        for canvas in ("1920x1080", "1080x1080", "720x1280"):     # a table made for that canvas (it records it)
            rc, _, err = run(CAPTIONS, ["plan", "in/words.json", "-o", "o/plan_%s.json" % canvas, "--emphasis", "둥근",
                                        "--canvas", canvas] + LandscapeWithAStyle.GROUPING, cls.base)
            assert rc == 0, err

    def test_ass_stops_without_style_values(self):
        for canvas, name in (("1920x1080", "landscape"), ("1080x1080", "square")):
            with self.subTest(canvas=canvas):
                rc, out, err = run(CAPTIONS, ["ass", "o/plan_%s.json" % canvas, "-o", "o/x.ass", "--canvas", canvas], self.base)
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
        rc, _, err = run(CAPTIONS, ["ass", "o/plan_720x1280.json", "-o", "o/z.ass", "--canvas", "720x1280"], self.base)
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


NOT_APPLIED = "없음(레퍼런스를 재야 한다)"
LONG_LINE, HALF_LINE = "한 줄이 길다", "반쪽 줄("
LANDSCAPE_GROUPING = ["--fps", "30", "--max-words", "5", "--gap-break", "0.35", "--lead-frames", "0", "--min-hold", "0.3"]


def issues_of(path, prefix):
    return [i["i"] for i in H.read_json(path)["issues"] if i["issue"].startswith(prefix)]


class VerticalRulesDoNotLeak(unittest.TestCase):
    """The four values born in the vertical format (screen joining gap, lone-word merge slack, long-line slack, half-line
    ratio) are vertical-short 1080x1920 values only. Elsewhere they apply only when given."""

    @classmethod
    def setUpClass(cls):
        cls.base = work_folder(os.path.join(H.class_tmp(cls, "cap-"), "w"))
        # two screens 0.4 s apart (gap_break 0.35 splits them): with the vertical join gap the first stays until the second
        write_json(os.path.join(cls.base, "in", "join.json"),
                   [{"word": "가나다라", "start": 0.0, "end": 0.5}, {"word": "마바사아", "start": 0.9, "end": 1.4}])
        # a lone particle that fits on the previous screen only with the merge slack (cap 2x2 = 4, needs 6)
        write_json(os.path.join(cls.base, "in", "lone.json"),
                   [{"word": "가나다라", "start": 0.0, "end": 0.4}, {"word": "는", "start": 0.45, "end": 0.6}])
        write_json(os.path.join(cls.base, "in", "lines.json"),
                   [{"text": "가나다라마바사아자차카타", "start": 0.0, "end": 3.0},
                    {"text": "가<br>나다라마바사", "start": 3.5, "end": 6.0}])

    def plan(self, words, out, *extra):
        rc, stdout, err = run(CAPTIONS, ["plan", "in/" + words, "-o", "o/" + out] + list(extra), self.base)
        self.assertEqual(rc, 0, err)
        return H.read_json(os.path.join(self.base, "o", out)), stdout

    def test_join_gap_is_vertical_only(self):
        land = ["--canvas", "1920x1080", "--max-chars-per-line", "20", "--max-lines", "2", "--tail", "0.1"] + LANDSCAPE_GROUPING
        table, out = self.plan("join.json", "j_land.json", *land)
        self.assertEqual(table["groups"][0]["end_frame"], 18)            # (0.5 + tail 0.1) x 30: not joined
        self.assertIn(NOT_APPLIED, out)
        self.assertIn("--join-gap", out)
        self.assertNotIn("join_gap", table["settings"])
        table, out = self.plan("join.json", "j_land_given.json", *land, "--join-gap", "0.6")
        self.assertEqual(table["groups"][0]["end_frame"], 27)            # held until the next screen at 0.9 s
        self.assertEqual(table["settings"]["join_gap"], 0.6)
        self.assertNotIn("--join-gap", out.split(NOT_APPLIED)[0] if NOT_APPLIED in out else "")
        table, out = self.plan("join.json", "j_vert.json", "--tail", "0.1")
        self.assertEqual(table["groups"][0]["end_frame"], 27)            # the vertical-short default
        self.assertNotIn(NOT_APPLIED, out)
        self.assertNotIn("join_gap", table["settings"])
        table, _ = self.plan("join.json", "j_vert_given.json", "--tail", "0.1", "--join-gap", "0.2")
        self.assertEqual(table["groups"][0]["end_frame"], 18)            # a given value applies on vertical-short too
        self.assertEqual(table["settings"]["join_gap"], 0.2)

    def test_merge_slack_is_vertical_only(self):
        land = ["--canvas", "1920x1080", "--max-chars-per-line", "2", "--max-lines", "2", "--tail", "0.25"] + LANDSCAPE_GROUPING
        table, out = self.plan("lone.json", "m_land.json", *land)
        self.assertEqual(len(table["groups"]), 2)
        self.assertIn("--merge-slack", out)
        self.assertIn(NOT_APPLIED, out)
        table, _ = self.plan("lone.json", "m_land_given.json", *land, "--merge-slack", "3")
        self.assertEqual(len(table["groups"]), 1)
        self.assertEqual(table["settings"]["merge_slack"], 3)
        table, _ = self.plan("lone.json", "m_vert.json", "--max-chars-per-line", "2", "--max-lines", "2")
        self.assertEqual(len(table["groups"]), 1)                        # the vertical-short default
        table, _ = self.plan("lone.json", "m_vert_given.json", "--max-chars-per-line", "2", "--max-lines", "2",
                             "--merge-slack", "0")
        self.assertEqual(len(table["groups"]), 2)

    def test_line_break_slack_is_vertical_only(self):
        # the line re-break may pass the line standard by one character on vertical-short only
        write_json(os.path.join(self.base, "in", "w13.json"),
                   [{"word": "가나다라마", "start": 0.0, "end": 0.3}, {"word": "바사아자차카,", "start": 0.35, "end": 0.6},
                    {"word": "파하", "start": 0.62, "end": 0.9}])
        common = ["--max-chars-per-line", "12", "--max-lines", "2", "--tail", "0.25"]
        table, out = self.plan("w13.json", "b_land.json", "--canvas", "1920x1080", *common, *LANDSCAPE_GROUPING)
        lines = [" ".join(ln) for ln in table["groups"][0]["lines"]]
        self.assertTrue(all(len(ln) <= 12 for ln in lines), lines)
        self.assertIn("줄바꿈", out.split(NOT_APPLIED)[0])          # named in the "not applied" line
        self.assertNotIn("--line-slack 도", out)                    # plan has no such option: it points to check instead
        self.assertIn("check --line-slack", out)
        self.assertNotIn("한 줄 길이: 기준 없음", out)              # the given line limit is the standard (slack 0)
        self.assertIn("반쪽 줄: 기준 없음", out)
        table, out = self.plan("w13.json", "b_vert.json", *common)
        self.assertEqual(max(len(" ".join(ln)) for ln in table["groups"][0]["lines"]), 13)   # vertical-short as before
        self.assertNotIn(NOT_APPLIED, out)

    def test_line_slack_and_half_line_are_vertical_only(self):
        values = ["--fps", "30", "--min-hold", "0.3", "--max-lines", "2", "--max-chars-per-line", "5"]
        rc, out, err = run(CAPTIONS, ["check", "in/lines.json", "-o", "o/v.json"] + values, self.base)
        self.assertEqual(rc, 0, err)
        self.assertEqual(issues_of(os.path.join(self.base, "o", "v.json"), LONG_LINE), [1])
        self.assertEqual(issues_of(os.path.join(self.base, "o", "v.json"), HALF_LINE), [2])
        rc, out, err = run(CAPTIONS, ["check", "in/lines.json", "-o", "o/l.json", "--profile", "landscape"] + values, self.base)
        self.assertEqual(rc, 0, err)
        # the line limit the person gave is a standard: without --line-slack it is judged with slack 0 (vertical slack 2 not used)
        self.assertEqual(issues_of(os.path.join(self.base, "o", "l.json"), LONG_LINE), [1, 2])
        self.assertEqual(issues_of(os.path.join(self.base, "o", "l.json"), HALF_LINE), [])
        self.assertNotIn("한 줄 길이: 기준 없음", out)
        self.assertIn("반쪽 줄: 기준 없음", out)
        rep = H.read_json(os.path.join(self.base, "o", "l.json"))
        self.assertNotIn("line_slack", rep["no_standard"])
        self.assertIn("half_line", rep["no_standard"])
        self.assertEqual(rep["settings"]["line_slack"], 0)
        rc, out, err = run(CAPTIONS, ["check", "in/lines.json", "-o", "o/lg.json", "--profile", "landscape",
                                      "--line-slack", "2", "--half-line", "0.35"] + values, self.base)
        self.assertEqual(rc, 0, err)
        self.assertEqual(issues_of(os.path.join(self.base, "o", "lg.json"), LONG_LINE), [1])
        self.assertEqual(issues_of(os.path.join(self.base, "o", "lg.json"), HALF_LINE), [2])
        self.assertNotIn("한 줄 길이: 기준 없음", out)
        rc, out, err = run(CAPTIONS, ["check", "in/lines.json", "-o", "o/vg.json", "--line-slack", "20", "--half-line", "0.1"]
                           + values, self.base)
        self.assertEqual(rc, 0, err)                                     # given values apply on vertical-short too
        self.assertEqual(issues_of(os.path.join(self.base, "o", "vg.json"), LONG_LINE), [])
        self.assertEqual(issues_of(os.path.join(self.base, "o", "vg.json"), HALF_LINE), [])

    def test_check_reads_line_slack_and_half_line_from_the_table_settings(self):
        table = {"fps": 30, "profile": "landscape", "canvas": [1920, 1080],
                 "settings": {"max_chars_per_line": 5, "max_lines": 2, "min_hold": 0.3, "line_slack": 2, "half_line": 0.35},
                 "groups": [{"i": 1, "start": 0.0, "end": 3.0, "start_frame": 0, "end_frame": 90, "text": "가나다라마바사아자차카타",
                             "lines": [["가나다라마바사아자차카타"]], "chars": 12},
                            {"i": 2, "start": 3.5, "end": 6.0, "start_frame": 105, "end_frame": 180, "text": "가 나다라마바사",
                             "lines": [["가"], ["나다라마바사"]], "chars": 7}]}
        write_json(os.path.join(self.base, "o", "set.json"), table)
        rc, out, err = run(CAPTIONS, ["check", "o/set.json", "-o", "o/set_check.json"], self.base)
        self.assertEqual(rc, 0, err)
        self.assertEqual(issues_of(os.path.join(self.base, "o", "set_check.json"), LONG_LINE), [1])
        self.assertEqual(issues_of(os.path.join(self.base, "o", "set_check.json"), HALF_LINE), [2])

    def test_vertical_short_values_live_in_the_profile_table(self):
        spec = importlib.util.spec_from_file_location("captions_rules", CAPTIONS)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        rules = mod.PROFILE_TABLES["vertical-short"]["rules"]
        self.assertEqual(set(rules), {"join_gap", "merge_slack", "line_slack", "half_line", "line_break_slack"})
        for k in rules:
            self.assertNotIn(k, mod.GROUP_DEFAULTS)                      # the settings block of a vertical table is unchanged


class LineLimitIsHardOutsideVerticalShort(unittest.TestCase):
    """Outside vertical-short 1080x1920, --max-chars-per-line is a hard limit: plan puts a word into a screen only if the
    screen still splits into --max-lines lines of at most that many characters, and check judges the line length against
    that limit (slack 0) when no --line-slack is given. A word longer than the limit is never cut: it gets its own line."""

    LAND = ["--canvas", "1920x1080", "--fps", "30", "--max-chars-per-line", "12", "--max-lines", "2", "--max-words", "8",
            "--gap-break", "0.5", "--lead-frames", "0", "--min-hold", "0.5", "--tail", "0.3"]

    @classmethod
    def setUpClass(cls):
        cls.base = work_folder(os.path.join(H.class_tmp(cls, "cap-"), "w"))
        # 2 + 10 + 2 characters: 16 fit the screen (12 x 2) but every split into two lines has a line of 13
        write_json(os.path.join(cls.base, "in", "tight.json"),
                   [{"word": "가나", "start": 0.0, "end": 0.3}, {"word": "다라마바사아자차카타", "start": 0.35, "end": 1.0},
                    {"word": "파하", "start": 1.05, "end": 1.3}, {"word": "거너더러", "start": 1.35, "end": 1.7}])
        # one word of 14 characters between two short words
        write_json(os.path.join(cls.base, "in", "longword.json"),
                   [{"word": "가나", "start": 0.0, "end": 0.3}, {"word": "다라마바사아자차카타파하거너", "start": 0.35, "end": 1.2},
                    {"word": "더러", "start": 1.25, "end": 1.5}])

    def plan(self, words, out, *extra):
        rc, stdout, err = run(CAPTIONS, ["plan", "in/" + words, "-o", "o/" + out] + list(extra), self.base)
        self.assertEqual(rc, 0, err)
        return H.read_json(os.path.join(self.base, "o", out)), stdout

    @staticmethod
    def line_lengths(table):
        return [[len(" ".join(ln)) for ln in g["lines"]] for g in table["groups"]]

    def test_plan_keeps_every_line_within_the_limit(self):
        table, out = self.plan("tight.json", "tight.json", *self.LAND)
        lens = self.line_lengths(table)
        self.assertTrue(all(n <= 12 for ls in lens for n in ls), lens)
        self.assertTrue(all(len(ls) <= 2 for ls in lens), lens)
        self.assertEqual(sum(len(g["words"]) for g in table["groups"]), 4)          # no word lost or cut
        self.assertNotIn(LONG_LINE, out)
        rc, out, err = run(CAPTIONS, ["check", "o/tight.json", "-o", "o/tight_check.json"], self.base)
        self.assertEqual(rc, 0, err)
        self.assertEqual(issues_of(os.path.join(self.base, "o", "tight_check.json"), LONG_LINE), [])
        self.assertNotIn("한 줄 길이: 기준 없음", out)

    def test_three_lines_when_three_are_allowed(self):
        table, _ = self.plan("tight.json", "tight3.json", *[v if v != "2" else "3" for v in self.LAND])
        lens = self.line_lengths(table)
        self.assertTrue(all(n <= 12 for ls in lens for n in ls), lens)
        self.assertTrue(all(len(ls) <= 3 for ls in lens), lens)

    def test_an_over_long_word_gets_its_own_line_and_a_note(self):
        table, out = self.plan("longword.json", "long.json", *self.LAND)
        word = "다라마바사아자차카타파하거너"
        own = [g for g in table["groups"] if any(w["w"] == word for w in g["words"])]
        self.assertEqual(len(own), 1)
        self.assertEqual(own[0]["lines"], [[word]])                                 # alone, not cut
        self.assertTrue(all(n <= 12 for g in table["groups"] if g is not own[0]
                            for n in (len(" ".join(ln)) for ln in g["lines"])))
        self.assertIn(word, out)
        self.assertIn("자르지 않", out)                                             # plan says so in a note
        self.assertIn(LONG_LINE, out)                                               # and its check flags that line

    def test_check_judges_a_given_limit_with_slack_zero(self):
        table = {"fps": 30, "profile": "landscape", "canvas": [1920, 1080],
                 "settings": {"max_chars_per_line": 12, "max_lines": 2, "min_hold": 0.3},
                 "groups": [{"i": 1, "start": 0.0, "end": 3.0, "start_frame": 0, "end_frame": 90, "text": "가나 다라마바사아자차카타",
                             "lines": [["가나", "다라마바사아자차카타"]], "chars": 12},
                            {"i": 2, "start": 3.5, "end": 6.0, "start_frame": 105, "end_frame": 180, "text": "가나다 라마",
                             "lines": [["가나다"], ["라마"]], "chars": 5}]}
        write_json(os.path.join(self.base, "o", "given.json"), table)
        rc, out, err = run(CAPTIONS, ["check", "o/given.json", "-o", "o/given_check.json"], self.base)
        self.assertEqual(rc, 0, err)
        self.assertEqual(issues_of(os.path.join(self.base, "o", "given_check.json"), LONG_LINE), [1])
        self.assertNotIn("한 줄 길이: 기준 없음", out)
        self.assertIn("반쪽 줄: 기준 없음", out)
        rc, out, err = run(CAPTIONS, ["check", "o/given.json", "-o", "o/given_slack.json", "--line-slack", "1"], self.base)
        self.assertEqual(rc, 0, err)                                                # a given slack still applies
        self.assertEqual(issues_of(os.path.join(self.base, "o", "given_slack.json"), LONG_LINE), [])
        rc, out, err = run(CAPTIONS, ["check", "o/given.json", "-o", "o/given_opt.json", "--max-chars-per-line", "14"],
                           self.base)
        self.assertEqual(rc, 0, err)                                                # the option is the limit then
        self.assertEqual(issues_of(os.path.join(self.base, "o", "given_opt.json"), LONG_LINE), [])


class TableCarriesItsCanvas(unittest.TestCase):
    """A caption table made for another profile or canvas records them; check and ass take them from the table."""
    GROUPING = ["--fps", "30", "--max-chars-per-line", "20", "--max-lines", "2", "--max-words", "7", "--gap-break", "0.4",
                "--lead-frames", "0", "--min-hold", "0.3", "--tail", "0.3"]

    @classmethod
    def setUpClass(cls):
        cls.base = work_folder(os.path.join(H.class_tmp(cls, "cap-"), "w"))
        rc, _, err = run(CAPTIONS, ["plan", "in/words.json", "-o", "o/land.json", "--canvas", "1920x1080", "--emphasis", "둥근"]
                         + cls.GROUPING, cls.base)
        assert rc == 0, err
        rc, _, err = run(CAPTIONS, ["plan", "in/words.json", "-o", "o/land_plain.json", "--canvas", "1920x1080"]
                         + cls.GROUPING, cls.base)
        assert rc == 0, err
        rc, _, err = run(CAPTIONS, ["plan", "in/words.json", "-o", "o/sq.json", "--profile", "square"] + cls.GROUPING, cls.base)
        assert rc == 0, err

    def test_plan_records_canvas_and_profile(self):
        table = H.read_json(os.path.join(self.base, "o", "land.json"))
        self.assertEqual((table["canvas"], table["profile"]), ([1920, 1080], "landscape"))
        table = H.read_json(os.path.join(self.base, "o", "sq.json"))
        self.assertEqual(table["profile"], "square")
        self.assertNotIn("canvas", table)                                # no canvas was given: none is invented

    def test_check_takes_the_profile_from_the_table(self):
        rc, out, err = run(CAPTIONS, ["check", "o/land.json"], self.base)
        self.assertEqual(rc, 0, err)
        self.assertIn(NO_STANDARD, out)                                  # not the vertical-short reading speed

    def test_ass_takes_the_canvas_from_the_table(self):
        rc, _, err = run(CAPTIONS, ["ass", "o/land.json", "-o", "o/a.ass"], self.base)
        self.assertEqual(rc, 2)
        self.assertIn(NO_STYLE, err)
        self.assertIn("landscape", err)
        self.assertFalse(os.path.exists(os.path.join(self.base, "o", "a.ass")))
        rc, _, err = run(CAPTIONS, ["ass", "o/land.json", "-o", "o/b.ass", "--style", "in/style_landscape.json"], self.base)
        self.assertEqual(rc, 0, err)
        self.assertIn("PlayResX: 1920\nPlayResY: 1080\n", read(os.path.join(self.base, "o", "b.ass")))

    def test_contradicting_canvas_or_profile_stops(self):
        for cmd in (["check", "o/land.json"], ["ass", "o/land.json", "-o", "o/c.ass"]):
            for extra in (["--canvas", "1080x1920"], ["--profile", "vertical-short"], ["--profile", "square"]):
                with self.subTest(cmd=cmd[0], extra=extra):
                    rc, _, err = run(CAPTIONS, cmd + extra, self.base)
                    self.assertEqual(rc, 2, err)
                    self.assertIn("자막 표", err)
                    self.assertNotIn("Traceback", err)
        rc, _, err = run(CAPTIONS, ["check", "o/land.json", "--canvas", "1920x1080", "--profile", "landscape"], self.base)
        self.assertEqual(rc, 0, err)                                     # agreeing options are fine
        vert = write_json(os.path.join(self.base, "o", "vert_style.json"),
                          dict(H.read_json(os.path.join(self.base, "in", "style_landscape.json")), play_res=[1080, 1920]))
        rc, _, err = run(CAPTIONS, ["ass", "o/land.json", "-o", "o/d.ass", "--style", vert], self.base)
        self.assertEqual(rc, 2, err)                                     # a style canvas that contradicts the table
        self.assertIn("자막 표", err)

    def test_table_without_frame_keys_is_vertical_short(self):
        rc, _, err = run(CAPTIONS, ["plan", "in/words.json", "-o", "o/vert.json"], self.base)
        self.assertEqual(rc, 0, err)
        for cmd in (["check", "o/vert.json"], ["ass", "o/vert.json", "-o", "o/v.ass"]):
            for extra in (["--canvas", "1920x1080"], ["--canvas", "720x1280"], ["--profile", "landscape"],
                          ["--profile", "square"]):
                with self.subTest(cmd=cmd[0], extra=extra):
                    rc, _, err = run(CAPTIONS, cmd + extra, self.base)
                    self.assertEqual(rc, 2, err)
                    self.assertIn("자막 표", err)
                    self.assertIn("vertical-short", err)
            with self.subTest(cmd=cmd[0], extra="vertical"):
                rc, _, err = run(CAPTIONS, cmd + ["--canvas", "1080x1920", "--profile", "vertical-short"], self.base)
                self.assertEqual(rc, 0, err)
        rc, out, err = run(CAPTIONS, ["check", "in/list_hold.json", "--canvas", "1920x1080"]
                           + ReadingSpeedStandard.VALUES, self.base)
        self.assertEqual(rc, 0, err)                                     # a plain list takes the profile from --canvas
        self.assertIn(NO_STANDARD, out)

    def test_style_without_emphasis_or_enter_does_not_crash(self):
        style = H.read_json(os.path.join(self.base, "in", "style_landscape.json"))
        no_emph = write_json(os.path.join(self.base, "o", "no_emph.json"), {k: v for k, v in style.items() if k != "emphasis"})
        rc, _, err = run(CAPTIONS, ["ass", "o/land_plain.json", "-o", "o/e.ass", "--style", no_emph], self.base)
        self.assertEqual(rc, 0, err)
        hl = dict({k: v for k, v in style.items() if k != "enter"}, mode="highlight", highlight={"color": "#00FF00"})
        hl = write_json(os.path.join(self.base, "o", "hl_no_enter.json"), hl)
        rc, _, err = run(CAPTIONS, ["ass", "o/land.json", "-o", "o/f.ass", "--style", hl], self.base)
        self.assertEqual(rc, 0, err)
        self.assertNotIn("Traceback", err)
        rc, _, err = run(CAPTIONS, ["ass", "o/land.json", "-o", "o/g.ass", "--style", no_emph], self.base)
        self.assertEqual(rc, 2)                                          # the table has emphasis: the style must say how
        self.assertIn("emphasis", err)
        self.assertNotIn("Traceback", err)


class PlanReadsTheDefectStandard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = work_folder(os.path.join(H.class_tmp(cls, "cap-"), "w"))

    def plan(self, out, *extra, script=CAPTIONS):
        return run(script, ["plan", "in/words.json", "-o", "o/" + out] + list(extra), self.base)

    def test_plan_honours_the_profile_file_and_baseline(self):
        rc, out_p, err = self.plan("p.json")
        self.assertEqual(rc, 0, err)
        self.assertEqual(H.read_json(os.path.join(self.base, "o", "p.json"))["settings"]["reading_cps"], 12.0)
        rc, out_b, err = self.plan("b.json", "--baseline", "in/baseline_cps8.json")
        self.assertEqual(rc, 0, err)
        self.assertEqual(H.read_json(os.path.join(self.base, "o", "b.json"))["settings"]["reading_cps"], 8.0)
        rc, out_n, err = self.plan("n.json", "--baseline", "in/baseline_null.json")
        self.assertEqual(rc, 0, err)
        self.assertIsNone(H.read_json(os.path.join(self.base, "o", "n.json"))["settings"]["reading_cps"])
        self.assertIn(NO_STANDARD, out_n)
        self.assertNotIn(NO_STANDARD, out_p)
        rc, _, err = self.plan("r.json", "--baseline", "in/baseline_cps8.json", "--reading-cps", "10")
        self.assertEqual(rc, 0, err)
        self.assertEqual(H.read_json(os.path.join(self.base, "o", "r.json"))["settings"]["reading_cps"], 10.0)

    def test_plan_and_check_stop_without_the_neighbour(self):
        lone = os.path.join(H.tmp(self, "cap-lone-"), "skills", "video-edit", "scripts")
        os.makedirs(lone)
        script = shutil.copy(CAPTIONS, lone)
        for args in (["plan", "in/words.json", "-o", "o/lone.json"], ["check", "in/list_hold.json"]):
            with self.subTest(cmd=args[0]):
                rc, out, err = run(script, args, self.base)
                self.assertEqual(rc, 2)
                self.assertIn("video-measure", err)
                self.assertIn("설치", err)
                self.assertNotIn("Traceback", err)
        rc, _, err = self.plan("lone_b.json", "--baseline", "in/baseline_cps8.json", script=script)
        self.assertEqual(rc, 0, err)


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
