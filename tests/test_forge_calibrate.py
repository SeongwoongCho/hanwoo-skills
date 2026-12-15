"""video-forge calibrate.py: knob map table, the loop with a fake render+measure (convergence, lock and human
picks kept, stand-in picks moved with "was", window rules, sources record), bad input. No render here."""
import argparse
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

from tests import helpers as H

VF = os.path.join(H.REPO, "skills", "video-forge")
SCRIPT = os.path.join(VF, "scripts", "calibrate.py")
SPECS = os.path.join(VF, "engine", "samples", "specs")
TIMELINE = os.path.join(VF, "engine", "samples", "timelines", "sample.json")
INTRO = "/rhythm/knobs/intro_still_s"


def load():
    spec = importlib.util.spec_from_file_location("forge_calibrate", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


C = load()


def run(*args):
    return subprocess.run([sys.executable, "-I", SCRIPT] + [str(a) for a in args], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=120)


def fake_bundle(active3, frozen_total=10.0, duration=9.0):
    return {"probe": {"duration": duration},
            "scan": {"first3s": {"active_share": active3, "events": 4}, "frozen_total": frozen_total}}


class Work:
    """A work folder (sample flat2d spec + sources) and an episode folder (sample timeline) in a temp dir."""

    def __init__(self, sources_patch=None):
        self.d = tempfile.mkdtemp(prefix="vf-cal-test-")
        os.makedirs(os.path.join(self.d, "work", "spec"))
        os.makedirs(os.path.join(self.d, "ep"))
        shutil.copy(os.path.join(SPECS, "flat2d-vertical.json"), os.path.join(self.d, "work", "spec", "format.json"))
        with open(os.path.join(SPECS, "flat2d-vertical.sources.json"), encoding="utf-8") as f:
            src = json.load(f)
        src.update(sources_patch or {})
        with open(os.path.join(self.d, "work", "spec", "sources.json"), "w", encoding="utf-8") as f:
            json.dump(src, f)
        shutil.copy(TIMELINE, os.path.join(self.d, "ep", "timeline.json"))
        self.targets = os.path.join(self.d, "targets.json")
        with open(self.targets, "w") as f:
            json.dump({"targets": {"first3s_active_share": [0.26, 0.46], "frozen_total_s": [14.0, 26.0]}}, f)

    def args(self, **kw):
        a = dict(work=os.path.join(self.d, "work"), episode=os.path.join(self.d, "ep"), targets=self.targets,
                 max_tries=5, max_knobs=2, scale=0.5, window=None, full_metrics=False, scene=None, timeline=None,
                 first_frame=None, out=None)
        a.update(kw)
        return argparse.Namespace(**a)

    def spec(self):
        with open(os.path.join(self.d, "work", "spec", "format.json"), encoding="utf-8") as f:
            return json.load(f)

    def sources(self):
        with open(os.path.join(self.d, "work", "spec", "sources.json"), encoding="utf-8") as f:
            return json.load(f)

    def close(self):
        shutil.rmtree(self.d, ignore_errors=True)


def model(calls):
    """Fake render+measure: the opening's active share falls 0.3 per second of intro still."""
    def go(patch, folder):
        calls.append(patch)
        still = patch.get(INTRO, 0)
        return fake_bundle(round(0.9 - 0.3 * still, 3), frozen_total=20.0)
    return go


class KnobsTest(unittest.TestCase):
    def test_table_for_both_families(self):
        for fam in ("flat2d", "three3d"):
            p = run("knobs", "--family", fam)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn(INTRO, p.stdout)
            p = run("knobs", "--family", fam, "--json")
            self.assertEqual(json.loads(p.stdout)["family"], fam)

    def test_bad_input_is_exit_2(self):
        self.assertEqual(run("run", "--work", "/nonexistent", "--episode", "/nonexistent", "--targets", "/x").returncode, 2)
        w = Work()
        try:
            p = run("run", "--work", os.path.join(w.d, "work"), "--episode", os.path.join(w.d, "ep"),
                    "--targets", w.targets, "--window", "5:50")
            self.assertEqual(p.returncode, 2)
            self.assertIn("--window", p.stderr)
        finally:
            w.close()


class LoopTest(unittest.TestCase):
    def setUp(self):
        self.w = None

    def tearDown(self):
        if self.w:
            self.w.close()

    def go(self, w, **kw):
        calls, out = [], io.StringIO()
        with redirect_stdout(out):
            rec = C.cmd_run(w.args(**kw), render_measure=model(calls))
        return rec, calls, out.getvalue()

    def test_converges_and_records_the_source(self):
        self.w = w = Work()
        rec, calls, out = self.go(w)
        self.assertEqual(rec["remaining_rows"], [])
        self.assertTrue(out.strip().splitlines()[-1].startswith("CALIBRATE done tries="))
        self.assertTrue(out.strip().endswith("outside=0 caution=0 fail=0"))
        still = w.spec()["rhythm"]["knobs"]["intro_still_s"]
        self.assertTrue(0.26 <= 0.9 - 0.3 * still <= 0.46, still)
        e = w.sources()[INTRO]
        self.assertEqual(e["src"], "calibrated")
        self.assertEqual(e["owner"], "calibration")
        self.assertEqual(e["to_hit"], "/rhythm/targets/first3s_active_share")
        self.assertEqual(e["tries"], len(rec["tries"]))
        self.assertEqual(e["was"]["value"], 0)
        self.assertLessEqual(len(calls), 5)
        self.assertEqual(calls[0], {})                        # the first try renders the spec as it is
        cal = os.path.join(w.d, "calib")
        with open(os.path.join(cal, "calibrate.json")) as f:
            saved = json.load(f)
        self.assertEqual(saved["best"], rec["best"])
        self.assertTrue(os.path.isfile(os.path.join(cal, "CALIBRATE.md")))
        # the written spec and sources pass spec.py validate --sources
        p = subprocess.run([sys.executable, "-I", os.path.join(VF, "scripts", "spec.py"), "validate",
                            os.path.join(w.d, "work", "spec", "format.json"), "--sources",
                            os.path.join(w.d, "work", "spec", "sources.json")], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_lock_and_human_pick_are_never_moved(self):
        for entry in ({"kind": "knob", "src": "default", "owner": "calibration", "lock": True},
                      {"kind": "knob", "src": "chosen", "owner": "human", "round": "R05", "by": "human"},
                      {"kind": "knob", "src": "given", "owner": "calibration"},
                      {"kind": "knob", "src": "default", "owner": "human"}):
            w = Work({INTRO: entry})
            try:
                rec, calls, out = self.go(w)
                self.assertTrue(all(INTRO not in c for c in calls), calls)
                self.assertIn(INTRO, rec["protected"])
                self.assertEqual(w.spec()["rhythm"]["knobs"]["intro_still_s"], 0)
                self.assertEqual(w.sources()[INTRO], entry)
                self.assertIn("first3s_active_share", rec["remaining_rows"])
                self.assertTrue(out.strip().endswith("outside=1 caution=0 fail=1"))
            finally:
                w.close()

    def test_lock_or_pick_on_a_group_above_protects_the_knob(self):
        for group in ({"kind": "knob", "src": "default", "owner": "calibration", "lock": True},
                      {"kind": "knob", "src": "chosen", "owner": "calibration", "round": "R05", "by": "human"}):
            w = Work({"/rhythm/knobs": group})
            try:
                rec, calls, _ = self.go(w)
                self.assertTrue(all(INTRO not in c for c in calls), calls)
                self.assertIn(INTRO, rec["protected"])
                self.assertIn("/rhythm/knobs", rec["protected"][INTRO])
                self.assertEqual(w.spec()["rhythm"]["knobs"]["intro_still_s"], 0)
            finally:
                w.close()

    def test_stand_in_pick_is_moved_and_kept_as_was(self):
        self.w = w = Work({INTRO: {"kind": "knob", "src": "chosen", "owner": "stand-in", "round": "R05", "by": "stand-in"}})
        rec, _, _ = self.go(w)
        self.assertEqual(rec["remaining_rows"], [])
        e = w.sources()[INTRO]
        self.assertEqual(e["src"], "calibrated")
        self.assertEqual(e["owner"], "calibration")
        self.assertEqual(e["was"], {"value": 0, "src": "chosen", "by": "stand-in", "round": "R05", "owner": "stand-in"})

    def test_middle_window_does_not_judge_the_first_seconds_and_scales_frozen(self):
        self.w = w = Work()
        rec, calls, _ = self.go(w, window="3:6")
        self.assertIn("first3s_active_share", rec["not_judged"])
        self.assertTrue(all(INTRO not in c for c in calls))   # the opening is not seen: its knob is not moved
        # frozen_total 20 s in a 3 s window of a 9 s video counts as 60 s: out of range
        self.assertEqual(rec["tries"][0]["measured"]["frozen_total_s"], 60.0)
        self.assertEqual(rec["remaining_rows"], ["frozen_total_s"])

    def test_a_worse_try_goes_back_to_the_best_values(self):
        self.w = w = Work()
        calls = []

        def worse(patch, folder):              # any intro still makes the opening busier (a wrong map)
            calls.append(patch)
            return fake_bundle(0.9 + 0.03 * patch.get(INTRO, 0), frozen_total=20.0)
        with redirect_stdout(io.StringIO()):
            rec = C.cmd_run(w.args(max_tries=3), render_measure=worse)
        self.assertEqual(rec["best"], 0)
        self.assertEqual(rec["tries"][1].get("back_to"), 0)
        self.assertEqual(rec["written"], {})
        self.assertEqual(w.spec()["rhythm"]["knobs"]["intro_still_s"], 0)
        self.assertTrue(all("_rows" not in t for t in rec["tries"]))

    def test_step_halves_when_a_knob_overshoots(self):
        km = {"family": "flat2d", "knobs": [{"path": "/k", "metrics": {"m": 1}, "range": [0, 10], "step": 4}]}
        rows = [{"metric": "m", "measured": 0.0, "target": [1.0, 2.0], "verdict": "fail"}]
        state = {}
        moves, _ = C.plan_moves(rows, {"/k": 0.0}, km, {"/k"}, state, 1)
        self.assertEqual(moves, {"/k": 4.0})
        rows = [{"metric": "m", "measured": 3.0, "target": [1.0, 2.0], "verdict": "fail"}]
        moves, _ = C.plan_moves(rows, {"/k": 4.0}, km, {"/k"}, state, 1)
        self.assertEqual(moves, {"/k": 2.0})                  # reversed: half the step


if __name__ == "__main__":
    unittest.main()


class Ordering(unittest.TestCase):
    """Tries compare by (fail + unmeasured, caution, sum of gaps); a gap is the distance out of the range over the
    prediction interval's half width (no or zero interval: the range width; zero range: 1)."""

    def row(self, v, target, verdict, pi_half=None):
        r = {"metric": "m", "measured": v, "target": target, "verdict": verdict}
        if pi_half is not None:
            r["pi_half"] = pi_half
        return r

    def test_gap_units(self):
        self.assertAlmostEqual(C.gap(self.row(5.0, [1, 3], "caution", pi_half=4.0)), 0.5)
        self.assertAlmostEqual(C.gap(self.row(0.0, [1, 3], "fail", pi_half=0.0)), 0.5)   # zero half width: range
        self.assertAlmostEqual(C.gap(self.row(0.0, [1, 3], "fail")), 0.5)                # no interval: range
        self.assertAlmostEqual(C.gap(self.row(2.5, [2, 2], "fail")), 0.5)                # zero range: 1
        self.assertEqual(C.gap(self.row(2.0, [1, 3], "pass")), 0.0)

    def test_order(self):
        one_fail = [self.row(9, [1, 3], "fail", 1.0)]
        two_caution = [self.row(4, [1, 3], "caution", 10.0), self.row(4, [1, 3], "caution", 10.0)]
        one_caution_far = [self.row(30, [1, 3], "caution", 10.0)]
        one_caution_near = [self.row(4, [1, 3], "caution", 10.0)]
        self.assertEqual(C.badness(one_fail), (1, 0, 6.0))
        self.assertEqual(C.badness([], unmeasured=1), (1, 0, 0))
        self.assertLess(C.badness(two_caution), C.badness(one_fail))          # fails first
        self.assertLess(C.badness(one_caution_far), C.badness(two_caution))   # then cautions
        self.assertLess(C.badness(one_caution_near), C.badness(one_caution_far))   # then the gaps
        self.assertLess(C.badness(one_caution_far), C.badness([], unmeasured=1))   # unmeasured counts as a fail
