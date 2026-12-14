"""selftest.py: synthetic clips with planted answers; the measurer must give the answers back, and a wrong key must fail."""
import json
import math
import os
import stat
import shutil
import unittest

from tests import helpers as H

ANSWERS = os.path.join(H.SKILL, "evals", "synthetic.json")
ALL = ["cuts", "captions", "frozen", "loudness", "fps-pair", "aspect-trio", "ambient",
       "camera-pan", "camera-zoom", "camera-rotate", "camera-static", "camera-zoom-overlays"]


def selftest(*args, **kw):
    """Run selftest.py --json. Returns (CompletedProcess, report). The exit code is not asserted."""
    p = H.run_script("selftest.py", *args, "--json", ok=False, **kw)
    return p, (json.loads(p.stdout) if p.stdout.strip().startswith("{") else None)


def edited_answers(case, edit):
    """A copy of the answer key in which edit(answers) has changed something; removed with the test."""
    answers = H.read_json(ANSWERS)
    edit(answers)
    path = os.path.join(H.tmp(case), "answers.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(answers, f)
    return path


class FastCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keep = os.path.join(H.class_tmp(cls), "kept")
        cls.proc, cls.report = selftest("--only", "cuts,loudness", "--keep", cls.keep)

    def test_two_fast_cases_pass(self):
        self.assertEqual(self.proc.returncode, 0, self.proc.stderr[-800:])
        self.assertEqual([(c["name"], c["status"]) for c in self.report["cases"]], [("cuts", "PASS"), ("loudness", "PASS")])
        self.assertEqual(self.report["summary"], {"cases": 2, "pass": 2, "fail": 0, "skip": 0, "checks": 5, "info": 0,
                                                  "require_all": False, "ok": True})
        self.assertEqual(self.report["measurer"]["name"], "video-measure")
        self.assertEqual(self.report["size"], "small")

    def test_every_check_names_planted_measured_and_tolerance(self):
        checks = {c["name"]: c["checks"] for c in self.report["cases"]}
        for check in checks["cuts"] + checks["loudness"]:
            self.assertEqual(sorted(check), ["measured", "planted", "status", "tolerance", "what"])
        self.assertEqual([c["what"] for c in checks["cuts"]], ["cut count", "cut times (s)", "cuts per minute"])
        self.assertEqual(checks["cuts"][1]["planted"], [1.5, 3.5, 4.5])
        self.assertEqual(checks["cuts"][1]["measured"], [1.5, 3.5, 4.5])
        self.assertEqual(checks["cuts"][0]["tolerance"], "exact")
        self.assertEqual([c["info"] for c in self.report["cases"]], [[], []])      # readings that are shown, not judged

    def test_loudness_is_expected_from_the_amplitude(self):
        plant = H.read_json(ANSWERS)["cases"]["loudness"]["plant"]
        peak = 20 * math.log10(plant["amplitude"])
        lufs, true_peak = next(c["checks"] for c in self.report["cases"] if c["name"] == "loudness")
        self.assertEqual((lufs["planted"], true_peak["planted"]), (round(peak - 3.01, 2), round(peak, 2)))
        self.assertAlmostEqual(lufs["measured"], lufs["planted"], delta=0.3)
        self.assertAlmostEqual(true_peak["measured"], true_peak["planted"], delta=0.3)

    def test_keep_leaves_the_clips_and_the_results(self):
        for name in ("cuts.mp4", "cuts.scan.json", "loudness.mkv", "loudness.audio.json", "selftest.json"):
            self.assertTrue(os.path.isfile(os.path.join(self.keep, name)), name)
        self.assertEqual(H.probe(os.path.join(self.keep, "loudness.mkv"))["acodec"], "pcm_s16le")
        self.assertEqual(H.read_json(os.path.join(self.keep, "selftest.json")), self.report)
        self.assertEqual(self.report["cases"][0]["files"], ["cuts.mp4", "cuts.scan.json"])
        self.assertEqual(self.report["kept"], self.keep)

    def test_without_keep_nothing_is_left(self):
        d = H.tmp(self)
        p, report = selftest("--only", "cuts", env={"TMPDIR": d})
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        self.assertIsNone(report["kept"])
        self.assertEqual(os.listdir(d), [])

    def test_text_output_is_one_line_per_check_and_a_summary(self):
        p = H.run_script("selftest.py", "--only", "cuts")
        lines = p.stdout.strip().splitlines()
        self.assertEqual(lines[0], "cuts | cut count: 3 | 3 | exact | PASS")
        self.assertEqual(lines[1], "cuts | cut times (s): [1.5, 3.5, 4.5] | [1.5, 3.5, 4.5] | +-0.0333 s | PASS")
        self.assertRegex(lines[-1], r"^selftest: 1 cases - 1 PASS, 0 FAIL, 0 SKIP \(size small, video-measure \d+\.\d+\.\d+\)$")

    def test_a_wrong_answer_key_fails_with_exit_code_1(self):
        def edit(answers):
            answers["cases"]["cuts"]["expect"]["cut_times"][1] += 0.5       # the clip still cuts at 3.5 s
        p, report = selftest("--only", "cuts,loudness", "--answers", edited_answers(self, edit))
        self.assertEqual(p.returncode, 1)
        self.assertEqual([(c["name"], c["status"]) for c in report["cases"]], [("cuts", "FAIL"), ("loudness", "PASS")])
        failed = [c for c in report["cases"][0]["checks"] if c["status"] == "FAIL"]
        self.assertEqual([c["what"] for c in failed], ["cut times (s)"])
        self.assertEqual((failed[0]["planted"], failed[0]["measured"]), ([1.5, 4.0, 4.5], [1.5, 3.5, 4.5]))
        self.assertEqual(report["summary"]["ok"], False)
        text = H.run_script("selftest.py", "--only", "cuts", "--answers", edited_answers(self, edit), ok=False)
        self.assertEqual(text.returncode, 1)
        self.assertIn("| FAIL", text.stdout)
        self.assertIn("1 FAIL", text.stdout.strip().splitlines()[-1])

    def test_a_wrong_loudness_rule_fails_too(self):
        def edit(answers):
            answers["cases"]["loudness"]["expect"]["lufs_below_peak"] = 6.0
        p, report = selftest("--only", "loudness", "--answers", edited_answers(self, edit))
        self.assertEqual(p.returncode, 1)
        self.assertEqual([c["status"] for c in report["cases"][0]["checks"]], ["FAIL", "PASS"])

    def test_usage_errors_exit_with_2(self):
        p, _ = selftest("--only", "cuts,nope")
        self.assertEqual(p.returncode, 2)
        self.assertIn("error: unknown case: nope", p.stderr)
        p, _ = selftest("--only", "cuts", "--answers", os.path.join(H.tmp(self), "missing.json"))
        self.assertEqual(p.returncode, 2)
        self.assertIn("error: cannot use the answer key", p.stderr)
        p, _ = selftest("--size", "huge")
        self.assertEqual(p.returncode, 2)


# ---- part 2: the other cases ----

class StoryCases(unittest.TestCase):
    def test_all_eleven_names_are_cases(self):
        p = H.run_script("selftest.py", "--only", "nope", ok=False)
        self.assertIn("(cases: %s)" % " ".join(ALL), p.stderr)
        self.assertEqual(list(H.read_json(ANSWERS)["cases"]), ALL)

    def test_captions_and_frozen_pass(self):
        keep = os.path.join(H.tmp(self), "kept")
        p, report = selftest("--only", "captions,frozen", "--keep", keep)
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        self.assertEqual([(c["name"], c["status"]) for c in report["cases"]], [("captions", "PASS"), ("frozen", "PASS")])
        whats = [c["what"] for c in report["cases"][0]["checks"]]
        for what in ("caption change count", "caption change times (s)", "caption hold median (s)"):
            self.assertIn(what, whats)
        self.assertEqual([c["what"] for c in report["cases"][1]["checks"]], ["frozen total (s)", "calm share"])
        bundle = H.read_json(os.path.join(keep, "captions.measure", "measure.json"))
        self.assertEqual(bundle["caption"]["change_count"], 5)
        self.assertTrue(os.path.isfile(os.path.join(keep, "captions.mp4")))

    def test_a_wrong_caption_answer_fails(self):
        def edit(answers):
            answers["story"]["expect"]["caption_hold_median"] = 2.0
        p, report = selftest("--only", "captions", "--answers", edited_answers(self, edit))
        self.assertEqual(p.returncode, 1)
        self.assertEqual([c["what"] for c in report["cases"][0]["checks"] if c["status"] == "FAIL"], ["caption hold median (s)"])

    def test_fps_pair_covers_a_rate_the_grid_does_not_divide(self):
        keep = os.path.join(H.tmp(self), "kept")
        p, report = selftest("--only", "fps-pair", "--keep", keep)
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        case = report["cases"][0]
        self.assertEqual((case["status"], len(case["checks"])), ("PASS", 50))
        whats = [c["what"] for c in case["checks"]]
        for what in ("60 vs 30 fps clip: calm share", "59.94 vs 30 fps clip: calm share",
                     "59.94 fps clip on the 30 fps grid: cut times (s)", "59.94 vs 30 fps clip: slow slide: calm share"):
            self.assertIn(what, whats)
        for name in ("fps-pair.60fps.mp4", "fps-pair.5994fps.mp4", "fps-pair.30fps.mp4", "fps-pair.drift.5994fps.mp4"):
            self.assertTrue(os.path.isfile(os.path.join(keep, name)), name)
        self.assertAlmostEqual(H.probe(os.path.join(keep, "fps-pair.5994fps.mp4"))["fps"], 60000 / 1001.0, places=3)
        canvas = H.read_json(os.path.join(keep, "fps-pair.5994fps.measure", "measure.json"))["canvas"]
        self.assertEqual((canvas["fps"], canvas["source_fps"]), (30, 59.94))
        self.assertEqual(H.read_json(os.path.join(keep, "fps-pair.drift.5994fps.scan.json"))["settings"]["fps_filter"], 30)

    def test_fps_pair_shows_own_grid_readings_as_info_lines_that_are_not_judged(self):
        keep = os.path.join(H.tmp(self), "kept")
        p = H.run_script("selftest.py", "--only", "fps-pair", "--keep", keep, ok=False)     # text output
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        lines = p.stdout.strip().splitlines()
        info_lines = [line for line in lines if line.endswith("| INFO")]
        self.assertEqual(len(info_lines), 2, p.stdout[-600:])
        for line in info_lines:                             # how far off the reading is, is not asserted
            self.assertIn("on its own grid (no --fps): slow slide: calm share", line)
            self.assertIn("| not judged |", line)
        self.assertRegex(lines[-1], r"^selftest: 1 cases - 1 PASS, 0 FAIL, 0 SKIP ")
        report = H.read_json(os.path.join(keep, "selftest.json"))
        case, summary = report["cases"][0], report["summary"]
        self.assertEqual([i["status"] for i in case["info"]], ["INFO", "INFO"])
        self.assertEqual({c["status"] for c in case["checks"]}, {"PASS"})           # no INFO among the checks
        self.assertEqual(len(lines), len(case["checks"]) + len(case["info"]) + 1)
        self.assertEqual((summary["checks"], summary["info"], summary["pass"], summary["fail"]), (50, 2, 1, 0))
        for name in ("fps-pair.drift.60fps.own-grid.scan.json", "fps-pair.drift.5994fps.own-grid.scan.json"):
            self.assertTrue(os.path.isfile(os.path.join(keep, name)), name)

    def test_aspect_trio_checks_loudness_and_the_vertical_clip_for_every_shape(self):
        keep = os.path.join(H.tmp(self), "kept")
        p, report = selftest("--only", "aspect-trio", "--keep", keep)
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        case = report["cases"][0]
        self.assertEqual((case["status"], len(case["checks"])), ("PASS", 47))     # 3 x (9 story + 2 tone) + 2 x 7 pair
        self.assertEqual({c["status"] for c in case["checks"]}, {"PASS"})
        checks = {c["what"]: c for c in case["checks"]}
        plant = H.read_json(ANSWERS)["cases"]["loudness"]["plant"]
        peak = 20 * math.log10(plant["amplitude"])
        for shape in ("vertical", "landscape", "square"):
            self.assertEqual(checks[shape + ": loudness (LUFS)"]["planted"], round(peak - 3.01, 2))
            self.assertEqual(checks[shape + ": true peak (dBFS)"]["planted"], round(peak, 2))
            self.assertIn(shape + ": cut count", checks)
            for name in ("aspect-trio.%s.mp4" % shape, "aspect-trio.%s.loudness.mkv" % shape,
                         "aspect-trio.%s.loudness.audio.json" % shape):
                self.assertTrue(os.path.isfile(os.path.join(keep, name)), name)
        for shape in ("landscape", "square"):
            pair = shape + " vs vertical: "
            for what in ("change events per 10 s", "energy per second, median", "quiet seconds share",
                         "normal seconds share", "busy seconds share", "frozen total (s)", "calm share"):
                self.assertIn(pair + what, checks)
        self.assertFalse([w for w in checks if w.startswith("vertical vs ")])
        self.assertTrue(all(f.startswith("aspect-trio.") for f in case["files"]), case["files"])

    def test_a_wrong_loudness_rule_fails_aspect_trio_on_every_shape(self):
        def edit(answers):
            answers["cases"]["loudness"]["expect"]["lufs_below_peak"] += 1.0
        p, report = selftest("--only", "aspect-trio", "--answers", edited_answers(self, edit))
        self.assertEqual(p.returncode, 1, p.stderr[-800:])
        case = report["cases"][0]
        self.assertEqual(case["status"], "FAIL")
        self.assertEqual([c["what"] for c in case["checks"] if c["status"] == "FAIL"],
                         ["vertical: loudness (LUFS)", "landscape: loudness (LUFS)", "square: loudness (LUFS)"])
        story = [c for c in case["checks"] if "loudness" not in c["what"]]
        self.assertTrue(story)
        self.assertEqual({c["status"] for c in story}, {"PASS"})

    def test_aspect_trio_names_a_missing_loudness_filter(self):
        d = H.tmp(self)
        fake = os.path.join(d, "ffmpeg")
        with open(fake, "w", encoding="utf-8") as f:       # the real ffmpeg, but its filter list has no astats
            f.write('#!/bin/sh\nif [ "$2" = "-filters" ]; then "%s" "$@" | grep -v " astats "; else exec "%s" "$@"; fi\n'
                    % (shutil.which("ffmpeg"), shutil.which("ffmpeg")))
        os.chmod(fake, os.stat(fake).st_mode | stat.S_IXUSR)
        p, report = selftest("--only", "aspect-trio", env={"PATH": d + os.pathsep + os.environ["PATH"]})
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        self.assertEqual((report["cases"][0]["status"], report["cases"][0]["reason"]),
                         ("SKIP", "ffmpeg has no filter: astats"))

    def test_a_missing_ffmpeg_filter_skips_the_case_and_names_the_filter(self):
        d = H.tmp(self)
        fake = os.path.join(d, "ffmpeg")
        with open(fake, "w", encoding="utf-8") as f:       # the real ffmpeg, but its filter list has no mandelbrot
            f.write('#!/bin/sh\nif [ "$2" = "-filters" ]; then "%s" "$@" | grep -v " mandelbrot "; else exec "%s" "$@"; fi\n'
                    % (shutil.which("ffmpeg"), shutil.which("ffmpeg")))
        os.chmod(fake, os.stat(fake).st_mode | stat.S_IXUSR)
        env = {"PATH": d + os.pathsep + os.environ["PATH"]}
        p, report = selftest("--only", "cuts,camera-static", env=env)
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        self.assertEqual([(c["name"], c["status"]) for c in report["cases"]], [("cuts", "PASS"), ("camera-static", "SKIP")])
        self.assertEqual(report["cases"][1]["reason"], "ffmpeg has no filter: mandelbrot")
        self.assertEqual(report["summary"]["skip"], 1)
        p, report = selftest("--only", "cuts,camera-static", "--require-all", env=env)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(report["summary"]["ok"], False)
        text = H.run_script("selftest.py", "--only", "camera-static", env=env).stdout
        self.assertIn("camera-static | (skipped) | - | - | SKIP  ffmpeg has no filter: mandelbrot", text)


class WithoutNumpy(unittest.TestCase):
    """The camera cases need numpy. These tests run selftest.py in an interpreter that cannot find numpy."""

    def without_numpy(self, *args):
        target = os.path.join(H.SCRIPTS, "selftest.py")
        launcher = os.path.join(H.tmp(self), "no_numpy.py")
        with open(launcher, "w", encoding="utf-8") as f:
            f.write("import runpy, sys\n"
                    "sys.modules['numpy'] = None      # importlib.util.find_spec('numpy') now answers: not installed\n"
                    "sys.argv[0] = %r\nrunpy.run_path(%r, run_name='__main__')\n" % (target, target))
        p = H.run_script(launcher, *args, "--json", ok=False)
        return p, (json.loads(p.stdout) if p.stdout.strip().startswith("{") else None)

    def test_camera_cases_are_skipped_with_the_run_line(self):
        p, report = self.without_numpy("--only", "cuts,camera-pan")
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        self.assertEqual([(c["name"], c["status"]) for c in report["cases"]], [("cuts", "PASS"), ("camera-pan", "SKIP")])
        self.assertEqual(report["cases"][1]["reason"], "needs numpy. Run: uv run -q --no-project --with numpy python -I selftest.py")
        self.assertEqual(report["cases"][1]["checks"], [])

    def test_require_all_turns_a_skip_into_a_failure(self):
        p, report = self.without_numpy("--only", "cuts,camera-pan", "--require-all")
        self.assertEqual(p.returncode, 1)
        self.assertEqual(report["summary"], {"cases": 2, "pass": 1, "fail": 0, "skip": 1, "checks": 3, "info": 0,
                                             "require_all": True, "ok": False})


@unittest.skipUnless(H.HAVE_NUMPY, "needs numpy (run tools/test.sh full)")
class CameraCases(unittest.TestCase):
    def test_camera_pan_passes(self):
        p, report = selftest("--only", "camera-pan", "--require-all")
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        case = report["cases"][0]
        self.assertEqual((case["name"], case["status"]), ("camera-pan", "PASS"))
        self.assertEqual([c["what"] for c in case["checks"]],
                         ["shots", "kind", "pan dx (frame widths/s)", "pan dy (frame widths/s)"])
        self.assertEqual(case["checks"][1]["measured"], "pan")


# ---- part 3: a malformed answer key, a measured bool, signals ----

class MalformedAnswerKey(unittest.TestCase):
    """A key that cannot be used is a usage error (exit 2, before any clip is made), not a measurer FAIL (exit 1)."""

    def assert_rejected(self, only, edit, where):
        p, report = selftest("--only", only, "--answers", edited_answers(self, edit))
        self.assertEqual(p.returncode, 2, p.stdout[-400:] + p.stderr[-400:])
        self.assertIsNone(report)
        self.assertNotIn("Traceback", p.stderr)
        self.assertIn("error: cannot use the answer key", p.stderr)
        self.assertIn(where, p.stderr)
        text = H.run_script("selftest.py", "--only", only, "--answers", edited_answers(self, edit), ok=False)
        self.assertEqual((text.returncode, text.stdout), (2, ""))       # rejected before the first case ran

    def test_a_tolerance_must_be_a_positive_number(self):
        def text(a): a["tolerance"]["cuts_per_min"] = "0.1"
        def negative(a): a["tolerance"]["calm_share"] = -0.03
        def flag(a): a["tolerance"]["lufs"] = True
        def nan(a): a["tolerance"]["time_frames"] = float("nan")
        for edit, key in ((text, "tolerance.cuts_per_min"), (negative, "tolerance.calm_share"),
                          (flag, "tolerance.lufs"), (nan, "tolerance.time_frames")):
            with self.subTest(key=key):
                self.assert_rejected("cuts", edit, key)

    def test_an_expected_value_must_be_a_number(self):
        def none_in_list(a): a["cases"]["cuts"]["expect"]["cut_times"][1] = None
        def text(a): a["cases"]["cuts"]["expect"]["cuts_per_min"] = "30"
        def story_none(a): a["story"]["expect"]["calm_share"] = None
        def kind(a): a["cases"]["camera-pan"]["expect"]["kind"] = 5
        for only, edit, key in (("cuts", none_in_list, "cases.cuts.expect.cut_times[1]"),
                                ("cuts", text, "cases.cuts.expect.cuts_per_min"),
                                ("captions", story_none, "story.expect.calm_share"),
                                ("camera-pan", kind, "cases.camera-pan.expect.kind")):
            with self.subTest(key=key):
                self.assert_rejected(only, edit, key)

    def test_planted_numbers_must_be_usable(self):
        def silent(a): a["cases"]["loudness"]["plant"]["amplitude"] = 0
        def clipped(a): a["cases"]["loudness"]["plant"]["amplitude"] = 1.5
        def no_fps(a): a["cases"]["cuts"]["plant"]["fps"] = 0
        def no_scene(a): a["cases"]["cuts"]["plant"]["scenes"][0][0] = -1.5
        for only, edit, key in (("cuts,loudness", silent, "cases.loudness.plant.amplitude"),
                                ("loudness", clipped, "cases.loudness.plant.amplitude"),
                                ("cuts", no_fps, "cases.cuts.plant.fps"),
                                ("cuts", no_scene, "cases.cuts.plant.scenes[0][0]")):
            with self.subTest(key=key):
                self.assert_rejected(only, edit, key)

    def test_the_loudness_reference_of_aspect_trio_must_name_a_usable_case(self):
        def missing(a): a["cases"]["aspect-trio"]["loudness_from"] = "nope"
        def number(a): a["cases"]["aspect-trio"]["loudness_from"] = 5
        def clipped(a): a["cases"]["loudness"]["plant"]["amplitude"] = 1.5
        def no_rule(a): a["cases"]["loudness"]["expect"]["lufs_below_peak"] = None
        def no_tone(a): a["cases"]["aspect-trio"]["loudness_from"] = "cuts"          # a case without a loudness plant
        def absent(a): del a["cases"]["aspect-trio"]["loudness_from"]
        def listed(a): a["cases"]["aspect-trio"]["loudness_from"] = ["loudness"]
        def no_hz(a): del a["cases"]["loudness"]["plant"]["hz"]
        def rule_gone(a): del a["cases"]["loudness"]["expect"]["lufs_below_peak"]
        for edit, key in ((missing, "cases.aspect-trio.loudness_from"), (number, "cases.aspect-trio.loudness_from"),
                          (clipped, "cases.loudness.plant.amplitude"),
                          (no_rule, "cases.loudness.expect.lufs_below_peak"),
                          (no_tone, "cases.cuts.plant.amplitude"), (absent, "cases.aspect-trio.loudness_from"),
                          (listed, "cases.aspect-trio.loudness_from"), (no_hz, "cases.loudness.plant.hz"),
                          (rule_gone, "cases.loudness.expect.lufs_below_peak")):
            with self.subTest(key=key):
                self.assert_rejected("aspect-trio", edit, key)


def load_selftest():
    import importlib.util
    import sys
    keep = sys.dont_write_bytecode
    sys.dont_write_bytecode = True                      # no __pycache__ inside the skill folder
    try:
        spec = importlib.util.spec_from_file_location("selftest_under_test", os.path.join(H.SCRIPTS, "selftest.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = keep
    return mod


class MeasuredBool(unittest.TestCase):
    def test_a_bool_is_not_a_number(self):
        S = load_selftest()
        run = S.Run({}, "small", H.tmp(self))
        self.assertFalse(run.near("x", 1.0, True, 0.5))
        run.times("t", [1.0], [True], 0.5)
        self.assertEqual([c["status"] for c in run.checks], ["FAIL", "PASS", "FAIL"])


class Signals(unittest.TestCase):
    """Stopped while it builds a clip, selftest removes its temp folder and exits without a traceback."""

    def stop_with(self, sig):
        import signal
        import subprocess
        import sys
        import time
        d = H.tmp(self)
        p = subprocess.Popen([sys.executable, "-I", os.path.join(H.SCRIPTS, "selftest.py"), "--only", "captions"],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             env=dict(os.environ, TMPDIR=d))
        self.addCleanup(p.kill)
        deadline = time.time() + 60
        while time.time() < deadline:                    # wait until the first clip is being written
            work = [os.path.join(d, n) for n in os.listdir(d) if n.startswith("vm-selftest-")]
            if work and any(os.listdir(w) for w in work if os.path.isdir(w)):
                break
            time.sleep(0.02)
        else:
            self.fail("selftest made no clip in 60 s")
        p.send_signal(getattr(signal, sig))
        out, err = p.communicate(timeout=60)
        time.sleep(0.5)
        self.assertEqual([n for n in os.listdir(d) if n.startswith("vm-selftest-")], [])
        self.assertNotIn("Traceback", err)
        return p.returncode, err

    def test_sigterm_removes_the_temp_folder(self):
        code, _ = self.stop_with("SIGTERM")
        self.assertEqual(code, 143)

    def test_ctrl_c_removes_the_temp_folder_and_says_so_in_one_line(self):
        code, err = self.stop_with("SIGINT")
        self.assertEqual(code, 130)
        self.assertEqual(len(err.strip().splitlines()), 1, err)
        self.assertTrue(err.startswith("error: "), err)


class ChildTempFiles(unittest.TestCase):
    def test_children_write_their_temp_files_in_the_work_folder(self):
        # A late SIGTERM must not leave the measurer's skit_*.txt in the system temp folder: they go to the work
        # folder, which is removed with everything else.
        import importlib.util
        import sys
        from unittest import mock
        spec = importlib.util.spec_from_file_location("st_tmp", os.path.join(H.SCRIPTS, "selftest.py"))
        st = importlib.util.module_from_spec(spec)
        keep = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            spec.loader.exec_module(st)
        finally:
            sys.dont_write_bytecode = keep
        d = H.tmp(self)
        seen = []

        def fake(cmd, **kw):
            seen.append(kw.get("env"))
            return mock.Mock(returncode=0)
        with mock.patch.object(st.subprocess, "run", fake):
            st.Run({}, "small", d)._call(["true"], "x")
        self.assertEqual(seen[0]["TMPDIR"], d)
        self.assertEqual(seen[0]["PATH"], os.environ["PATH"])


if __name__ == "__main__":
    unittest.main()
