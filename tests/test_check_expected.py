import json
import os
import unittest

from tests import helpers as H

MEASURE = {"scan": {"cuts_per_min": 2.8, "cuts": [{"t": 1.0}, {"t": 2.5}]},
           "caption": {"hold": {"share_le_0.3s": 0.25}},
           "f0": {"median_hz": 196.0}, "summary": {"sentences": 12}, "label": "ref4",
           "fixed": [{"x": 183, "y": 92}]}


class CheckExpected(unittest.TestCase):
    def setUp(self):
        self.base = H.tmp(self)
        os.makedirs(os.path.join(self.base, "m"))
        with open(os.path.join(self.base, "m", "measure.json"), "w", encoding="utf-8") as f:
            json.dump(MEASURE, f)

    def table(self, checks):
        p = os.path.join(self.base, "expected.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"_about": "test", "checks": checks}, f)
        return p

    def check(self, **kw):
        row = {"name": kw.pop("name", "c"), "file": kw.pop("file", "m/measure.json")}
        row.update(kw)
        return row

    def run_table(self, checks, *extra):
        p = H.run_tool("check_expected.py", self.table(checks), "--base", self.base, "--json", *extra, ok=False)
        return p.returncode, (json.loads(p.stdout) if p.stdout.strip() else None), p

    def test_all_pass(self):
        code, res, _ = self.run_table([
            self.check(path="scan.cuts_per_min", expect=2.8),
            self.check(path="scan.cuts_per_min", expect=2.84, tol_abs=0.05),
            self.check(path="f0.median_hz", expect=190, tol_rel=0.05),
            self.check(path="summary.sentences", range=[8, 11], tol_abs=1),
            self.check(path="fixed[0].x", expect=179, tol_abs=6),
            self.check(path="scan.cuts[1].t", expect=2.5),
            self.check(path="caption.hold.share_le_0.3s", expect=0.25),
            self.check(path="label", expect="ref4")])
        self.assertEqual(code, 0)
        self.assertEqual((res["passed"], res["failed"]), (8, 0))
        self.assertEqual(res["checks"][0]["value"], 2.8)

    def test_failures_set_exit_code_1(self):
        code, res, _ = self.run_table([
            self.check(name="exact", path="scan.cuts_per_min", expect=2.9),
            self.check(name="abs", path="scan.cuts_per_min", expect=2.9, tol_abs=0.05),
            self.check(name="rel", path="f0.median_hz", expect=180, tol_rel=0.05),
            self.check(name="range", path="summary.sentences", range=[8, 10], tol_abs=1),
            self.check(name="text", path="label", expect="ref1"),
            self.check(name="type", path="summary.sentences", expect="12"),
            self.check(name="ok", path="summary.sentences", expect=12)])
        self.assertEqual(code, 1)
        self.assertEqual([c["status"] for c in res["checks"]], ["FAIL"] * 6 + ["PASS"])

    def test_larger_of_abs_and_rel_tolerance_wins(self):
        code, _, _ = self.run_table([self.check(path="f0.median_hz", expect=190, tol_abs=1, tol_rel=0.05)])
        self.assertEqual(code, 0)

    def test_missing_file_and_path_fail_that_line(self):
        code, res, _ = self.run_table([
            self.check(name="nofile", file="nope.json", path="a", expect=1),
            self.check(name="nopath", path="scan.nope", expect=1),
            self.check(name="noindex", path="fixed[3].x", expect=1)])
        self.assertEqual(code, 1)
        self.assertEqual([c["reason"] for c in res["checks"]], ["missing file", "missing path", "missing path"])

    def test_text_output_and_markdown(self):
        md = os.path.join(self.base, "out.md")
        p = H.run_tool("check_expected.py", self.table([
            self.check(name="cuts", path="scan.cuts_per_min", expect=2.8),
            self.check(name="gone", path="scan.nope", expect=1)]), "--base", self.base, "--md", md, ok=False)
        self.assertEqual(p.returncode, 1)
        self.assertRegex(p.stdout, r"PASS\s+cuts")
        self.assertRegex(p.stdout, r"FAIL\s+gone\s+value missing path")
        self.assertIn("1 passed, 1 failed", p.stdout)
        with open(md, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("| cuts | 2.8 | 2.8 | exact | PASS |", text)
        self.assertIn("| gone | missing path | 1 | exact | FAIL |", text)

    def test_bad_table_is_exit_code_2(self):
        for checks in ([], [{"name": "x", "file": "m/measure.json", "path": "label"}],
                       [{"name": "x", "file": "m/measure.json", "path": "label", "expect": 1, "range": [0, 1]}]):
            code, _, p = self.run_table(checks)
            self.assertEqual(code, 2, checks)
            self.assertTrue(p.stderr.startswith("error: "))

    def test_unusable_tables_are_exit_code_2(self):
        bad = ([self.check(path="label", range=[1, 2], tol_rel=0.1)],
               [self.check(path="label", expect=1, tol_abs=float("inf"))],
               [self.check(path="label", expect=1, tol_rel=float("nan"))],
               [self.check(path="label", range=[5, 1])])
        for checks in bad:
            code, _, p = self.run_table(checks)
            self.assertEqual(code, 2, checks)
            self.assertTrue(p.stderr.startswith("error: "), p.stderr)

    def test_unwritable_md_is_exit_code_2(self):
        md = os.path.join(self.base, "no-such-dir", "out.md")
        p = H.run_tool("check_expected.py", self.table([self.check(path="label", expect="ref4")]),
                       "--base", self.base, "--md", md, ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertTrue(p.stderr.startswith("error: "), p.stderr)

    def test_reasons_tell_the_real_cause(self):
        with open(os.path.join(self.base, "m", "broken.json"), "w", encoding="utf-8") as f:
            f.write("{not json")
        with open(os.path.join(self.base, "m", "nul.json"), "w", encoding="utf-8") as f:
            f.write('{"v": null}')
        code, res, _ = self.run_table([
            self.check(name="a", file="nope.json", path="v", expect=1),
            self.check(name="b", file="m/broken.json", path="v", expect=1),
            self.check(name="c", file="m/nul.json", path="v", expect=1),
            self.check(name="d", file="m/nul.json", path="w", expect=1)])
        self.assertEqual(code, 1)
        self.assertEqual([c["reason"] for c in res["checks"]],
                         ["missing file", "unreadable JSON", "value is null", "missing path"])
        self.assertTrue(all(c["status"] == "FAIL" for c in res["checks"]))


if __name__ == "__main__":
    unittest.main()
