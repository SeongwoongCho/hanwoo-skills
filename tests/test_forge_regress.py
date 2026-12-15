"""video-forge regress.py: is a new scorecard no worse than the baseline (design 12: no more fails, every row in range or
within +-10 % of the baseline value, same target file)."""
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest

from tests import helpers as H

REGRESS = os.path.join(H.REPO, "skills", "video-forge", "scripts", "regress.py")

# made-up numbers in the shape of a check.py --json scorecard
BASE = {
    "label": "baseline", "measure_folder": "m", "target_file": "targets-30fps.json", "target_set": "targets",
    "measurer": "video-measure 0.1.0",
    "rows": [
        {"metric": "cuts_per_min", "measured": 6.0, "target": [1.0, 8.0], "verdict": "pass"},
        {"metric": "event_gap_max_s", "measured": 2.0, "target": [2.5, 3.5], "verdict": "fail"},
        {"metric": "energy_mean", "measured": 10.0, "target": None, "verdict": "no_target"},
        {"metric": "zoom_share", "measured": 0.0, "target": [0.5, 1.0], "verdict": "fail"},
        {"metric": "lufs", "measured": -16.1, "target": [-20.0, -17.0], "verdict": "fail"},
        {"metric": "length_s", "measured": 60.0, "target": [50.0, 70.0], "verdict": "pass"},
    ],
    "result": {"pass": 2, "fail": 3, "no_target": 1, "unmeasured": 0},
}


def recount(card):
    card["result"] = {k: sum(1 for r in card["rows"] if r["verdict"] == k) for k in ("pass", "caution", "fail", "no_target",
                                                                              "unmeasured")}
    return card


def change(metric, **kw):
    card = copy.deepcopy(BASE)
    for r in card["rows"]:
        if r["metric"] == metric:
            r.update(kw)
    return recount(card)


class RegressTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, card):
        p = os.path.join(self.tmp.name, name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(card, f)
        return p

    def run_pair(self, new, *extra):
        b, n = self.write("base.json", BASE), self.write("new.json", new)
        return subprocess.run([sys.executable, "-I", REGRESS, b, n] + list(extra), stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)

    def test_same_card_passes(self):
        out, js = os.path.join(self.tmp.name, "r.md"), os.path.join(self.tmp.name, "r.json")
        r = self.run_pair(copy.deepcopy(BASE), "-o", out, "--json", js)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("REGRESS PASS fail_base=3 fail_new=3 rows_bad=0", r.stdout)
        with open(out, encoding="utf-8") as f:
            self.assertIn("REGRESS PASS", f.read())
        d = H.read_json(js)
        self.assertTrue(d["pass"])
        self.assertEqual((d["fail_base"], d["fail_new"], d["rows_bad"]), (3, 3, 0))

    def test_one_more_fail(self):
        # 6.0 -> 9.0 leaves the range and is 50 % away
        r = self.run_pair(change("cuts_per_min", measured=9.0, verdict="fail"))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("REGRESS FAIL fail_base=3 fail_new=4 rows_bad=1", r.stdout)

    def test_more_fails_alone_fail(self):
        # within 10 % of the baseline but a fail more than the baseline: rule 1
        r = self.run_pair(change("length_s", measured=63.0, target=[50.0, 62.0], verdict="fail"))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("fail_new=4 rows_bad=0", r.stdout)

    def test_caution_counts_as_outside_the_range(self):
        # a three-level card: caution rows are outside the range, so they count with the fails (rule 1)
        card = change("event_gap_max_s", verdict="caution", pi=[0.5, 5.0])
        r = self.run_pair(card)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("REGRESS PASS fail_base=3 fail_new=3 rows_bad=0", r.stdout)
        r = self.run_pair(change("cuts_per_min", measured=8.5, verdict="caution", pi=[0.0, 12.0]))   # +42 %
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("REGRESS FAIL fail_base=3 fail_new=4 rows_bad=1", r.stdout)
        r = self.run_pair(change("event_gap_max_s", measured=1.5, verdict="caution", pi=[0.5, 5.0]))   # -25 %
        self.assertIn("rows_bad=1", r.stdout)

    def test_out_of_range_within_tol(self):
        r = self.run_pair(change("event_gap_max_s", measured=2.18))  # +9 %
        self.assertEqual(r.returncode, 0, r.stdout)
        r = self.run_pair(change("event_gap_max_s", measured=1.78))  # -11 %
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("rows_bad=1", r.stdout)
        r = self.run_pair(change("event_gap_max_s", measured=2.18), "--tol", "0.05")
        self.assertEqual(r.returncode, 1, r.stdout)

    def test_negative_values(self):
        # |-14.6 - -16.1| = 1.5 <= 0.10 * 16.1 = 1.61: inside; -14.4 is 1.7 away: outside
        r = self.run_pair(change("lufs", measured=-14.6))
        self.assertEqual(r.returncode, 0, r.stdout)
        r = self.run_pair(change("lufs", measured=-14.4))
        self.assertEqual(r.returncode, 1, r.stdout)
        r = self.run_pair(change("lufs", measured=-17.5))
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_zero_baseline(self):
        r = self.run_pair(change("zoom_share", measured=0.0))
        self.assertEqual(r.returncode, 0, r.stdout)
        r = self.run_pair(change("zoom_share", measured=0.01))
        self.assertEqual(r.returncode, 1, r.stdout)
        r = self.run_pair(change("zoom_share", measured=0.6, verdict="pass"))
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_no_target_row(self):
        self.assertEqual(self.run_pair(change("energy_mean", measured=10.9)).returncode, 0)
        self.assertEqual(self.run_pair(change("energy_mean", measured=11.2)).returncode, 1)

    def test_unmeasured_or_missing_row(self):
        r = self.run_pair(change("length_s", measured=None, verdict="unmeasured"))
        self.assertEqual(r.returncode, 1, r.stdout)
        card = copy.deepcopy(BASE)
        card["rows"] = [x for x in card["rows"] if x["metric"] != "energy_mean"]
        self.assertEqual(self.run_pair(recount(card)).returncode, 1)
        card = copy.deepcopy(BASE)
        card["rows"].append({"metric": "true_peak_dbtp", "measured": -1.0, "target": [-3.0, -1.5], "verdict": "fail"})
        r = self.run_pair(card)
        self.assertEqual(r.returncode, 1, r.stdout)  # a new failing row is one more fail
        card["rows"][-1].update(verdict="pass", measured=-2.0)
        r = self.run_pair(recount(card))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("true_peak_dbtp", r.stdout)

    def profile(self, tp_max=-1.5):
        # a made-up profile in the video-measure shape: true_peak_max is a one-sided limit (an upper bound)
        return self.write("profile.json", {"profile": "made-up", "universal": {
            "true_peak_max": {"value": tp_max, "unit": "dBTP"},
            "loudness": {"target": -15.0, "tolerance": 1.0}}})

    def tp_pair(self, base_tp, new_tp, *extra):
        base = copy.deepcopy(BASE)
        base["rows"].append({"metric": "true_peak_dbtp", "measured": base_tp, "target": None, "verdict": "no_target"})
        new = copy.deepcopy(base)
        new["rows"][-1]["measured"] = new_tp
        b, n = self.write("base.json", recount(base)), self.write("new.json", recount(new))
        return subprocess.run([sys.executable, "-I", REGRESS, b, n] + list(extra), stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)

    def test_one_sided_limit_inside(self):
        # -1.1 -> -1.6 is 45 % away (fails the +-10 % rule) but inside the profile's ceiling -1.5
        self.assertEqual(self.tp_pair(-1.1, -1.6).returncode, 1)
        out = os.path.join(self.tmp.name, "r.json")
        r = self.tp_pair(-1.1, -1.6, "--profile", self.profile(), "--json", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("REGRESS PASS", r.stdout)
        self.assertIn("한계 안", r.stdout)
        row = [x for x in H.read_json(out)["rows"] if x["metric"] == "true_peak_dbtp"][0]
        self.assertEqual(row["verdict"], "within_limit")
        self.assertEqual(row["limit"], {"max": -1.5, "from": "true_peak_max"})
        self.assertEqual(H.read_json(out)["profile"], "profile.json")

    def test_one_sided_limit_both_outside(self):
        p = self.profile()
        # both above the ceiling: passes only when the new value is not worse (not higher)
        r = self.tp_pair(-1.1, -1.3, "--profile", p)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("한계 밖, 나빠지지 않음", r.stdout)
        self.assertEqual(self.tp_pair(-1.1, -1.1, "--profile", p).returncode, 0)
        r = self.tp_pair(-1.3, -1.2, "--profile", p)  # within 10 % but worse and outside: bad
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("rows_bad=1", r.stdout)
        # base inside, new outside: bad even within 10 %
        self.assertEqual(self.tp_pair(-1.55, -1.45, "--profile", p).returncode, 1)

    def test_one_sided_limit_only_without_target(self):
        # a row with a target range keeps the old rules
        card = change("lufs", measured=-14.4)
        b, n = self.write("base.json", BASE), self.write("new.json", card)
        r = subprocess.run([sys.executable, "-I", REGRESS, b, n, "--profile", self.profile()],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
        self.assertEqual(r.returncode, 1, r.stdout)

    def test_bad_profile(self):
        self.assertEqual(self.tp_pair(-1.1, -1.6, "--profile", os.path.join(self.tmp.name, "none.json")).returncode, 2)
        bad = self.write("bad-profile.json", {"universal": "x"})
        self.assertEqual(self.tp_pair(-1.1, -1.6, "--profile", bad).returncode, 2)

    def test_real_profile_shape(self):
        # the shipped vertical-short profile names a one-sided true peak ceiling
        p = os.path.join(H.REPO, "skills", "video-measure", "profiles", "vertical-short.json")
        lim = H.read_json(p)["universal"]["true_peak_max"]["value"]
        r = self.tp_pair(lim + 0.4, lim - 0.4, "--profile", p)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_different_target_file(self):
        card = copy.deepcopy(BASE)
        card["target_file"] = "numbers.json"
        self.assertEqual(self.run_pair(card).returncode, 2)
        card = copy.deepcopy(BASE)
        card["target_set"] = "targets_59"
        self.assertEqual(self.run_pair(card).returncode, 2)

    def test_unreadable(self):
        b = self.write("base.json", BASE)
        r = subprocess.run([sys.executable, "-I", REGRESS, b, os.path.join(self.tmp.name, "none.json")],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
        self.assertEqual(r.returncode, 2)
        r = subprocess.run([sys.executable, "-I", REGRESS, b, self.write("bad.json", {"rows": "x"})],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
