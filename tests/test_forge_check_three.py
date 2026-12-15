"""video-forge check.py: the three-level reading (pass / caution / fail) with reference samples, allowed fails by
leaving one reference out, the header lines and the RESULT line."""
import importlib.util
import json
import math
import os
import re
import subprocess
import sys
import unittest

from tests import helpers as H

CHECK = os.path.join(H.REPO, "skills", "video-forge", "scripts", "check.py")
_sp = importlib.util.spec_from_file_location("vf_check_three", CHECK)
C = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(C)

RESULT = re.compile(r"^RESULT pass=(\d+) caution=(\d+) fail=(\d+) allowed=(\d+) no_target=(\d+) unmeasured=(\d+)$", re.M)

# the gate-analysis formula, written out on its own (pi.py level()): t values for df 1..7 only
T_PI = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365}


def pi_level(x, vals):
    lo, hi = min(vals), max(vals)
    if lo <= x <= hi:
        return "pass"
    n = len(vals)
    m = sum(vals) / n
    s = math.sqrt(sum((v - m) ** 2 for v in vals) / (n - 1))
    h = T_PI[n - 1] * s * math.sqrt(1 + 1 / n)
    return "caution" if m - h <= x <= m + h else "fail"


class Stats(unittest.TestCase):
    def test_t_table_edges(self):
        for df, t in ((1, 12.706), (2, 4.303), (29, 2.045), (30, 2.042), (31, 2.021), (40, 2.021), (41, 2.000),
                      (60, 2.000), (61, 1.980), (120, 1.980), (121, 1.960), (1000, 1.960)):
            self.assertEqual(C.t975(df), t, df)
        with self.assertRaises(ValueError):
            C.t975(0)

    def test_prediction_interval_by_hand(self):
        # m = 2.5, s = sqrt(5/3) = 1.2909944, h = 3.182 * 1.2909944 * sqrt(1.25) = 4.592822
        lo, hi, h = C.pred_interval([1, 2, 3, 4])
        self.assertAlmostEqual(h, 4.592822, places=5)
        self.assertAlmostEqual(lo, 2.5 - 4.592822, places=5)
        self.assertAlmostEqual(hi, 2.5 + 4.592822, places=5)

    def test_zero_spread_is_a_point(self):
        smp = {"ref1": 2.0, "ref2": 2.0, "ref3": 2.0}
        self.assertEqual(C.pred_interval(list(smp.values()))[2], 0)
        self.assertEqual(C.judge3(2.0, [2.0, 2.0], smp)[0], "pass")
        self.assertEqual(C.judge3(2.1, [2.0, 2.0], smp)[0], "fail")

    def test_levels(self):
        smp = {"ref1": 1, "ref2": 2, "ref3": 3, "ref4": 4}
        v, extra = C.judge3(7.0, [1, 4], smp)
        self.assertEqual(v, "caution")
        self.assertEqual(extra["samples_n"], 4)
        self.assertAlmostEqual(extra["pi"][1], 7.092822, places=5)
        self.assertEqual(C.judge3(7.1, [1, 4], smp)[0], "fail")
        self.assertEqual(C.judge3(-2.0, [1, 4], smp)[0], "caution")
        self.assertEqual(C.judge3(3.5, [1, 4], smp)[0], "pass")

    def test_unusable_samples_read_two_levels(self):
        smp = {"ref1": 1, "ref2": 2, "ref3": 3}
        self.assertIsNone(C.usable_samples([1, 3.5], smp))           # a person's range: not the samples' span
        self.assertIsNone(C.usable_samples(2, smp))                  # one number
        self.assertEqual(C.judge3(3.6, [1, 3.5], smp), ("fail", {}))
        self.assertIsNotNone(C.usable_samples([1, 3 + 5e-7], smp))   # 1e-6
        two = {"ref1": 1, "ref2": 2}
        self.assertEqual(C.judge3(9, [1, 2], two), ("caution", {"samples_n": 2}))

    def test_same_as_gate_analysis_level(self):
        sets = [[0.26, 0.5, 0.71, 0.94], [11, 12, 12], [1.0, 1.001, 5], [3.1, 3.3, 2.9, 4.0, 3.6], [5, 5, 5],
                [-17.2, -15.1, -16.0, -16.4], [0.558, 0.761, 0.6]]
        for vals in sets:
            lo, hi = min(vals), max(vals)
            smp = {"ref%d" % (i + 1): v for i, v in enumerate(vals)}
            span = hi - lo or 1.0
            for k in range(-40, 41):
                x = round(lo - 6 * span + k * 0.3 * span, 6)
                self.assertEqual(C.judge3(x, [lo, hi], smp)[0], pi_level(x, vals), (vals, x))

    def loo_rows(self, *samples):
        return [C.make_row("m%d" % i, None, [min(s.values()), max(s.values())], s) for i, s in enumerate(samples)]

    def test_allowed_three_refs(self):
        rows = self.loo_rows({"ref1": 1.0, "ref2": 1.001, "ref3": 5}, {"ref1": 5, "ref2": 1.0, "ref3": 1.001})
        lo = C.loo(rows)
        self.assertEqual(lo["per_ref"], {"ref1": {"out": 2, "fail": 1}, "ref2": {"out": 1, "fail": 0},
                                         "ref3": {"out": 1, "fail": 1}})
        self.assertEqual((lo["allowed"], lo["out"], lo["fail"]), (1, [1, 2], [0, 1]))
        # the same leave-one-out with the gate-analysis formula
        fails = {}
        for r in rows:
            items = list(r["samples"].items())
            for i, (ref, v) in enumerate(items):
                others = [x for j, (_, x) in enumerate(items) if j != i]
                fails[ref] = fails.get(ref, 0) + (pi_level(v, others) == "fail")
        self.assertEqual(fails, {k: c["fail"] for k, c in lo["per_ref"].items()})

    def test_allowed_four_refs(self):
        a = {"ref1": 10, "ref2": 10.01, "ref3": 10.02, "ref4": 20}
        self.assertEqual(C.loo(self.loo_rows(a))["allowed"], 1)
        self.assertEqual(C.loo(self.loo_rows(a, dict(a)))["allowed"], 2)

    def test_allowed_fewer_than_three(self):
        lo = C.loo(self.loo_rows({"ref1": 1, "ref2": 2}, {"ref1": 5}))
        self.assertEqual((lo["allowed"], lo["refs"]), (0, 0))
        self.assertEqual(C.loo([C.make_row("x", 1, [0, 2])])["allowed"], 0)


MEASURE = {"measurer": {"name": "video-measure", "version": "9.9.9"}, "probe": {"duration": 60.0},
           "scan": {"cuts_per_min": 4.0, "events_per_10s": 30.0, "calm_share": 0.9},
           "caption": {"changes_per_sec": 0.5}, "audio": {"lufs": -16.0}}


class Card(unittest.TestCase):
    def setUp(self):
        self.d = H.tmp(self)
        os.makedirs(os.path.join(self.d, "m"))
        self.put("m/measure.json", MEASURE)

    def put(self, name, obj):
        p = os.path.join(self.d, name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        return p

    def chk(self, targets, *args):
        p = subprocess.run([sys.executable, "-I", CHECK, os.path.join(self.d, "m"), "--targets", targets] + list(args),
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def spec(self):
        return {"meta": {"id": "x"},
                "rhythm": {"targets": {"cuts_per_min": [1, 3], "events_per_10s": [10, 14], "calm_share": [0.4, 0.6],
                                       "by_section": {"intro": {"cuts_per_min": [5, 7]}}},
                           "samples": {"cuts_per_min": {"ref1": 1, "ref2": 2, "ref3": 3},
                                       "events_per_10s": {"ref1": 10, "ref2": 14, "ref3": 12, "ref4": 11},
                                       "calm_share": {"ref1": 0.4, "ref2": 0.6},
                                       "by_section": {"intro": {"cuts_per_min": {"ref1": 5, "ref2": 6.9, "ref3": 7}}}}},
                "captions": {"targets": {"changes_per_s": [0.6, 0.8]}},
                "audio": {"targets": {"lufs": [-17, -15]}, "samples": {"lufs": {"ref1": -17, "ref2": -15, "ref3": -16}}}}

    def test_three_levels_header_and_result(self):
        t = self.put("format.json", self.spec())
        out = self.chk(t)
        rows = {m.group(1): m.group(2) for m in re.finditer(r"^\| (\S+) \| [^|]+ \| [^|]+ \| (.+) \|$", out, re.M)}
        self.assertTrue(rows["cuts_per_min"].startswith("주의 (예측 구간 "), rows)   # 4 vs 1~3: PI to 5.6
        self.assertTrue(rows["events_per_10s"].startswith("미달 (예측 구간 "), rows)  # 30 vs 10~14
        self.assertEqual(rows["calm_share"], "주의")                                 # 2 samples
        self.assertEqual(rows["caption_changes_per_sec"], "미달")                     # no samples: two levels
        self.assertEqual(rows["lufs"], "통과")
        self.assertIn("- 레퍼런스 4편 · 범위 밖 4줄(주의 2 + 미달 2) · 허용 미달 0줄", out)
        self.assertIn("- 한 편 빼기: 진짜 레퍼런스도 범위 밖 0~3줄, 미달 0~0줄", out)
        self.assertIn("레퍼런스가 3편보다 적어 흩어짐을 알 수 없다", out)
        self.assertEqual(RESULT.search(out).groups(), ("1", "2", "2", "0", "20", "0"))
        self.assertEqual(out.strip().splitlines()[-1], "RESULT pass=1 caution=2 fail=2 allowed=0 no_target=20 unmeasured=0")

    def test_english_and_json(self):
        t = self.put("format.json", self.spec())
        j = os.path.join(self.d, "card.json")
        out = self.chk(t, "--lang", "en", "--json", j)
        self.assertIn("- references 4 · outside the range 4 rows (caution 2 + fail 2) · allowed fails 0 rows", out)
        self.assertIn("- leave one out: real references are also outside the range on 0~3 rows, fail on 0~0 rows", out)
        with open(j, encoding="utf-8") as f:
            card = json.load(f)
        self.assertEqual(card["result"], {"pass": 1, "caution": 2, "fail": 2, "allowed": 0, "no_target": 20,
                                          "unmeasured": 0})
        self.assertEqual(card["allowed"], 0)
        self.assertEqual(card["loo"]["out"], [0, 3])
        self.assertEqual(card["loo"]["per_ref"]["ref1"], {"out": 3, "fail": 0})
        r = {x["metric"]: x for x in card["rows"]}
        self.assertEqual(r["cuts_per_min"]["verdict"], "caution")
        self.assertEqual(len(r["cuts_per_min"]["pi"]), 2)
        self.assertEqual(r["cuts_per_min"]["samples_n"], 3)
        self.assertNotIn("pi", r["caption_changes_per_sec"])

    def test_section_rows_use_section_samples(self):
        t = self.put("format.json", self.spec())
        os.makedirs(os.path.join(self.d, "secs", "intro-m"))
        self.put("secs/intro-m/measure.json", {"scan": {"cuts_per_min": 9.0}})
        tl = self.put("tl.json", {"sections": [{"kind": "intro", "start": 0}]})
        j = os.path.join(self.d, "card.json")
        self.chk(t, "--sections-from", tl, "--section-measures", os.path.join(self.d, "secs"), "--json", j)
        with open(j, encoding="utf-8") as f:
            r = {x["metric"]: x for x in json.load(f)["rows"]}
        self.assertEqual(r["intro:cuts_per_min"]["samples_n"], 3)
        self.assertEqual(r["intro:cuts_per_min"]["verdict"], C.judge3(9.0, [5, 7], {"a": 5, "b": 6.9, "c": 7})[0])
        # unmeasured section rows keep their samples for the leave-one-out
        j2 = os.path.join(self.d, "card2.json")
        self.chk(t, "--sections-missing", "--json", j2)
        with open(j2, encoding="utf-8") as f:
            r2 = {x["metric"]: x for x in json.load(f)["rows"]}
        self.assertEqual((r2["intro:cuts_per_min"]["verdict"], r2["intro:cuts_per_min"]["samples_n"]), ("unmeasured", 3))
        # the section row is in the leave-one-out: ref1 (5) left out of 6.9~7 fails there, so allowed is 1
        # (the whole-video rows alone give 0, test_three_levels_header_and_result)
        with open(j2, encoding="utf-8") as f:
            card = json.load(f)
        self.assertEqual(card["loo"]["per_ref"]["ref1"]["fail"], 1)
        self.assertEqual(card["allowed"], 1)
        self.assertEqual(C.level(5, 6.9, 7, [6.9, 7], min_n=2), "fail")

    def test_draft_summary_counts_section_rows(self):
        sp = importlib.util.spec_from_file_location("vf_spec_draft_three", os.path.join(os.path.dirname(CHECK),
                                                                                        "spec_draft.py"))
        D = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(D)
        spec = self.spec()
        self.assertEqual(D.loo_summary(spec, C)[0]["allowed"], 1)
        del spec["rhythm"]["samples"]["by_section"]
        self.assertEqual(D.loo_summary(spec, C)[0]["allowed"], 0)

    def test_fps_samples(self):
        t = self.put("targets.json", {"targets": {"cuts_per_min": [1, 3]},
                                      "samples": {"cuts_per_min": {"ref1": 1, "ref2": 2, "ref3": 3}}})
        out = self.chk(t)
        self.assertRegex(out, r"\| cuts_per_min \| 4 \| 1 ~ 3 \| 주의 \(예측 구간 ")
        self.assertIn("RESULT pass=0 caution=1 fail=0 allowed=0", out)


if __name__ == "__main__":
    unittest.main()
