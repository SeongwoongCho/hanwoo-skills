"""video-forge check.py: three target-file shapes, four verdicts, RESULT line, --json, single-value targets."""
import json
import os
import re
import subprocess
import sys
import unittest

from tests import helpers as H

CHECK = os.path.join(H.REPO, "skills", "video-forge", "scripts", "check.py")

MEASURE = {
    "measurer": {"name": "video-measure", "version": "9.9.9"},
    "probe": {"duration": 60.0},
    "scan": {"cuts_per_min": 4.0, "events_per_10s": 12.0, "frozen_total": 15.0,
             "event_gap": {"median": 0.4, "max": 3.0}, "calm_share": 0.6, "shot_len": {"median": 9.0},
             "first3s": {"events": 3, "active_share": 0.3}, "end": {"hold": 1.0}},
    "caption": {"changes_per_sec": 0.5, "hold": {"median": 1.8}},
    "audio": {"lufs": -16.0, "true_peak": -2.0},
}
# ambient.* is left out on purpose: those metrics are "unmeasured"


class Check(unittest.TestCase):
    def setUp(self):
        self.d = H.tmp(self)
        os.makedirs(os.path.join(self.d, "m30"))
        self.put("m30/measure.json", MEASURE)

    def put(self, name, obj):
        p = os.path.join(self.d, name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        return p

    def run_check(self, targets, *args, ok=True):
        p = subprocess.run([sys.executable, "-I", CHECK, os.path.join(self.d, "m30"), "--targets", targets] + list(args),
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
        if ok:
            self.assertEqual(p.returncode, 0, p.stderr)
        return p

    def rows(self, out):
        r = {}
        for line in out.splitlines():
            m = re.match(r"\| (\w+) \| (.*) \| (.*) \| (.*) \|$", line)
            if m and m.group(1) != "---":
                r[m.group(1)] = m.groups()[1:]
        return r

    def result(self, out):
        m = re.search(r"^RESULT pass=(\d+) caution=(\d+) fail=(\d+) allowed=(\d+) no_target=(\d+) unmeasured=(\d+)$",
                      out, re.M)
        self.assertIsNotNone(m, out)
        p, c, f, al, nt, u = (int(x) for x in m.groups())
        self.assertEqual((c, al), (0, 0))      # no samples in these target files: two levels
        return p, f, nt, u

    def test_fps_shape_four_verdicts(self):
        t = self.put("t.json", {"targets": {"cuts_per_min": [1, 8], "events_per_10s": [20, 30], "calm_share": [0.5, 0.7],
                                            "energy_p50": [5, 9], "frozen_share": [0.2, 0.3], "lufs": None}})
        out = self.run_check(t).stdout
        r = self.rows(out)
        self.assertEqual(r["cuts_per_min"][2], "통과")
        self.assertEqual(r["events_per_10s"][2], "미달")
        self.assertEqual(r["energy_p50"][2], "잰 값 없음")
        self.assertEqual(r["shot_len_median_s"][2], "목표 없음")
        self.assertEqual(r["lufs"][2], "목표 없음")
        self.assertEqual(r["frozen_share"][1], "0.2 ~ 0.3")
        self.assertEqual(r["frozen_share"][0], "0.25")  # derived: frozen_total / duration
        self.assertEqual(self.result(out), (3, 1, 20, 1))
        self.assertIn("t.json", out)
        self.assertNotIn(self.d, out)
        self.assertIn("video-measure 9.9.9", out)

    def test_set_selects_targets_59(self):
        t = self.put("t.json", {"targets": {"cuts_per_min": [1, 2]}, "targets_59": {"cuts_per_min": [3, 5]}})
        self.assertEqual(self.rows(self.run_check(t).stdout)["cuts_per_min"][2], "미달")
        out = self.run_check(t, "--set", "targets_59").stdout
        self.assertEqual(self.rows(out)["cuts_per_min"][2], "통과")
        self.assertIn("targets_59", out)

    def test_numbers_shape(self):
        t = self.put("n.json", {"length_s": [50, 70], "rhythm": {"cuts_per_min": [2.8, 3.5], "event_gap_median_s": [0.2, 0.5]},
                                "captions": {"changes_per_sec": [0.4, 0.7], "hold_median_s": [1.4, 2.0], "change_frames": 1},
                                "hook_first_3s": {"events": [2, 9], "active_share": [0.12, 0.23], "cut": False},
                                "ending": {"hold_s": [0.7, 1.3], "end_card": False},
                                "audio": {"lufs": [-17.2, -15.1], "true_peak_dbtp": [-4.0, -1.3], "lra": [2, 3]}})
        out = self.run_check(t).stdout
        r = self.rows(out)
        self.assertEqual(r["length_s"][2], "통과")
        self.assertEqual(r["cuts_per_min"][2], "미달")
        self.assertEqual(r["event_gap_median_s"][2], "통과")
        self.assertEqual(r["caption_hold_median_s"][2], "통과")
        self.assertEqual(r["first3s_active_share"][2], "미달")
        self.assertEqual(r["end_hold_s"][2], "통과")
        self.assertEqual(r["lufs"][2], "통과")
        self.assertEqual(r["true_peak_dbtp"][2], "통과")
        self.assertEqual(r["energy_mean"][2], "목표 없음")

    def test_spec_shape_and_single_value(self):
        t = self.put("f.json", {"meta": {"id": "x"},
                                "rhythm": {"knobs": {}, "targets": {"length_s": [55, 65], "end_hold_s": 1.0, "cuts_per_min": 4}},
                                "captions": {"targets": {"hold_s": [1.5, 2.0], "changes_per_s": [0.6, 0.7]}},
                                "audio": {"targets": {"lufs": [-17, -15], "true_peak_dbtp": [-4, -1.5]}}})
        out = self.run_check(t).stdout
        r = self.rows(out)
        self.assertEqual(r["length_s"][2], "통과")
        self.assertEqual(r["end_hold_s"][1], "1")
        self.assertEqual(r["end_hold_s"][2], "통과")  # one number: equal passes
        self.assertEqual(r["cuts_per_min"][2], "통과")
        self.assertEqual(r["caption_hold_median_s"][2], "통과")
        self.assertEqual(r["caption_changes_per_sec"][2], "미달")
        self.assertEqual(r["lufs"][2], "통과")
        self.assertEqual(r["true_peak_dbtp"][2], "통과")
        self.assertEqual(r["events_per_10s"][2], "목표 없음")
        self.assertEqual(self.result(out)[:2], (6, 1))

    def test_every_schema_target_has_a_spec_column(self):
        sys.path.insert(0, os.path.dirname(CHECK))
        try:
            import check as C
        finally:
            sys.path.pop(0)
        with open(os.path.join(H.REPO, "skills", "video-forge", "schema", "format.schema.json"), encoding="utf-8") as f:
            tree = json.load(f)["tree"]
        cols = {m[3] for m in C.METRICS if m[3]}
        for dim in ("rhythm", "captions", "audio"):
            for name in tree[dim]["keys"]["targets"]["keys"]:
                if name != "by_section":
                    self.assertIn((dim, name), cols, "%s/targets/%s has no spec column in check.py" % (dim, name))

    def test_spec_shape_scores_frozen_and_energy(self):
        m = dict(MEASURE, ambient={"energy": {"mean": 5.0, "p10": 1.0, "p50": 4.0, "p90": 9.0, "max": 20.0}})
        self.put("m30/measure.json", m)
        t = self.put("f.json", {"meta": {}, "rhythm": {"targets": {
            "frozen_total_s": [10, 20], "energy_mean": [4, 6], "energy_p10": [2, 3], "energy_p90": [8, 10],
            "energy_max": [10, 30]}}})
        r = self.rows(self.run_check(t).stdout)
        self.assertEqual([r[k][2] for k in ("frozen_total_s", "energy_mean", "energy_p10", "energy_p90", "energy_max")],
                         ["통과", "통과", "미달", "통과", "통과"])

    def test_section_uses_by_section_targets(self):
        t = self.put("f.json", {"meta": {}, "rhythm": {"targets": {"cuts_per_min": [1, 2], "by_section": {
            "intro": {"cuts_per_min": [3, 5]}}}}, "audio": {"targets": {"lufs": [-17, -15]}}})
        out = self.run_check(t, "--section", "intro").stdout
        r = self.rows(out)
        self.assertEqual(r["cuts_per_min"][2], "통과")
        self.assertEqual(r["events_per_10s"][2], "목표 없음")
        self.assertEqual(r["lufs"][2], "통과")  # captions and audio stay whole-video targets
        self.assertIn("spec section intro", out)
        self.assertEqual(self.rows(self.run_check(t).stdout)["cuts_per_min"][2], "미달")
        p = self.run_check(t, "--section", "outro", ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("section", p.stderr)
        fps = self.put("t.json", {"targets": {"cuts_per_min": [1, 8]}})
        self.assertEqual(self.run_check(fps, "--section", "intro", ok=False).returncode, 2)

    def test_single_value_mismatch_fails(self):
        t = self.put("f.json", {"meta": {}, "rhythm": {"targets": {"end_hold_s": 2}}})
        self.assertEqual(self.rows(self.run_check(t).stdout)["end_hold_s"][2], "미달")

    def test_english_words_and_label(self):
        t = self.put("t.json", {"targets": {"cuts_per_min": [1, 8], "events_per_10s": [20, 30]}})
        out = self.run_check(t, "--lang", "en", "--label", "mine").stdout
        r = self.rows(out)
        self.assertEqual((r["cuts_per_min"][2], r["events_per_10s"][2], r["calm_share"][2]), ("pass", "fail", "no target"))
        self.assertEqual(r["energy_p50"][2], "no target")
        self.assertIn("mine", out)

    def test_json_and_markdown_outputs(self):
        t = self.put("t.json", {"targets": {"cuts_per_min": [1, 8], "events_per_10s": [20, 30]}})
        md, js = os.path.join(self.d, "o.md"), os.path.join(self.d, "o.json")
        out = self.run_check(t, "-o", md, "--json", js).stdout
        with open(md, encoding="utf-8") as f:
            self.assertEqual(f.read(), out)
        with open(js, encoding="utf-8") as f:
            j = json.load(f)
        self.assertEqual(j["result"], {"pass": 1, "caution": 0, "fail": 1, "allowed": 0, "no_target": 23,
                                       "unmeasured": 0})
        row = [x for x in j["rows"] if x["metric"] == "cuts_per_min"][0]
        self.assertEqual((row["measured"], row["target"], row["verdict"]), (4.0, [1, 8], "pass"))

    def test_accepts_measure_json_file(self):
        t = self.put("t.json", {"targets": {"cuts_per_min": [1, 8]}})
        p = subprocess.run([sys.executable, "-I", CHECK, os.path.join(self.d, "m30", "measure.json"), "--targets", t],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_strict_exit_and_unreadable_input(self):
        t = self.put("t.json", {"targets": {"events_per_10s": [20, 30]}})
        self.assertEqual(self.run_check(t, "--strict", ok=False).returncode, 1)
        self.assertEqual(self.run_check(t).returncode, 0)
        self.assertEqual(self.run_check(os.path.join(self.d, "nope.json"), ok=False).returncode, 2)
        bad = os.path.join(self.d, "empty")
        os.makedirs(bad)
        p = subprocess.run([sys.executable, "-I", CHECK, bad, "--targets", t], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(p.returncode, 2)
        self.assertIn("error:", p.stderr)

    def test_unrecognised_target_file_exits_2(self):
        t = self.put("t.json", {"hello": 1})
        self.assertEqual(self.run_check(t, ok=False).returncode, 2)


if __name__ == "__main__":
    unittest.main()
