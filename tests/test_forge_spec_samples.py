"""video-forge spec.py draft: reference samples beside the measured targets, the leave-one-out summary,
--samples-only on a base spec, and spec.py validate of the samples shape."""
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest

from tests import helpers as H

FORGE = os.path.join(H.REPO, "skills", "video-forge")
SPEC_PY = os.path.join(FORGE, "scripts", "spec.py")
FIX = os.path.join(H.REPO, "tests", "fixtures", "forge_draft")
REFS = os.path.join(FIX, "refs")


def run(*args):
    return subprocess.run([sys.executable, "-I", SPEC_PY] + [str(a) for a in args], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=60)


class Samples(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.out = os.path.join(self.d, "draft")
        with open(os.path.join(REFS, "ref1", "m30", "measure.json"), encoding="utf-8") as f:
            m1 = json.load(f)
        with open(os.path.join(REFS, "ref2", "m30", "measure.json"), encoding="utf-8") as f:
            m2 = json.load(f)
        m3 = copy.deepcopy(m2)
        m3["scan"]["cuts_per_min"] = 9.0          # far from ref1 and ref2
        m3["audio"].pop("lufs", None)             # a reference with no value is left out
        self.refs = []
        for i, m in enumerate((m1, m2, m3), 1):
            p = os.path.join(self.d, "refs", "ref%d" % i, "m30")
            os.makedirs(p)
            with open(os.path.join(p, "measure.json"), "w", encoding="utf-8") as f:
                json.dump(m, f)
            self.refs.append(p)
        self.m = (m1, m2, m3)

    def tearDown(self):
        self.tmp.cleanup()

    def read(self, name, out=None):
        with open(os.path.join(out or self.out, name), encoding="utf-8") as f:
            return json.load(f) if name.endswith(".json") else f.read()

    def draft(self, *extra, out=None):
        return run("draft", "--id", "t", "--family", "flat2d", "--profile", "vertical-short", "--out", out or self.out,
                   *extra)

    def test_draft_writes_samples_and_summary(self):
        r = self.draft("--measures", *self.refs)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        spec = self.read("format.json")
        cuts = [m["scan"]["cuts_per_min"] for m in self.m]
        self.assertEqual(spec["rhythm"]["samples"]["cuts_per_min"], {"ref1": cuts[0], "ref2": cuts[1], "ref3": 9.0})
        self.assertEqual(spec["rhythm"]["targets"]["cuts_per_min"], [min(cuts), max(cuts)])
        self.assertEqual(sorted(spec["audio"]["samples"]["lufs"]), ["ref1", "ref2"])
        src = self.read("sources.json")
        self.assertFalse([k for k in src if "/samples" in k])         # samples are not leaves
        report = self.read("draft-report.md")
        self.assertIn("## leave one out", report)
        self.assertIn("leave one out: real references are also outside the range on ", r.stdout)
        self.assertIn("(3 references,", r.stdout)
        self.assertIn("the larger a difference must be", report)

    def test_targets_file_refs_give_samples(self):
        t = {"fps": 30, "measurer": {"name": "video-measure", "version": "0.1.0"},
             "refs": {"ref1": {"id": "secret-id", "m30": {"cuts_per_min": 3.0, "caption_changes_per_sec": 0.5}},
                      "ref2": {"m30": {"cuts_per_min": 5.0, "caption_changes_per_sec": 0.5}},
                      "ref3": {"m30": {"cuts_per_min": 4.0, "caption_changes_per_sec": 0.5}}},
             "targets": {"cuts_per_min": [3.0, 5.0], "caption_hold_median_s": [1.4, 2.1],
                         "caption_changes_per_sec": 0.5}}
        tp = os.path.join(self.d, "targets-30fps.json")
        with open(tp, "w", encoding="utf-8") as f:
            json.dump(t, f)
        r = self.draft("--targets", tp, "--measures", *self.refs)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        spec = self.read("format.json")
        self.assertEqual(spec["rhythm"]["samples"]["cuts_per_min"], {"ref1": 3.0, "ref2": 5.0, "ref3": 4.0})
        # a one-number target takes no samples, even when every reference has that value
        self.assertNotIn("changes_per_s", spec["captions"].get("samples", {}))
        # no per-ref values that span the targets file's range: no samples
        self.assertNotIn("hold_s", spec["captions"].get("samples", {}))
        self.assertNotIn("secret-id", json.dumps(spec))

    def test_pick_drops_samples(self):
        pk = os.path.join(self.d, "picks.json")
        with open(pk, "w", encoding="utf-8") as f:
            json.dump({"/rhythm/targets/cuts_per_min": {"value": [1, 2], "src": "given"}}, f)
        r = self.draft("--measures", *self.refs, "--pick", pk)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("cuts_per_min", self.read("format.json")["rhythm"]["samples"])

    def test_samples_only_keeps_the_base(self):
        r = self.draft("--measures", *self.refs[:2])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        base, base_src = os.path.join(self.out, "format.json"), os.path.join(self.out, "sources.json")
        with open(base, encoding="utf-8") as f:
            b = json.load(f)
        for dim in ("rhythm", "captions", "audio"):
            b[dim].pop("samples", None)
        b["audio"]["targets"]["lufs"] = [-30, -1]                    # a person's range: no samples
        b["rhythm"]["knobs"]["move_share"] = 0.123                   # a hand value
        with open(base, "w", encoding="utf-8") as f:
            json.dump(b, f)
        out2 = os.path.join(self.d, "filled")
        r = self.draft("--measures", *self.refs[:2], "--base", base, "--base-sources", base_src, "--samples-only",
                       out=out2)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        got = self.read("format.json", out2)
        samples = {d: got[d].pop("samples", None) for d in ("rhythm", "captions", "audio")}
        self.assertEqual(got, b)                                      # everything else as it was
        self.assertIn("cuts_per_min", samples["rhythm"])
        self.assertNotIn("lufs", samples["audio"])
        self.assertIn("true_peak_dbtp", samples["audio"])
        self.assertEqual(self.read("sources.json", out2), self.read("sources.json"))
        rep = self.read("samples-report.md", out2)
        self.assertIn("/audio/targets/lufs (base [-30, -1]", rep)
        self.assertIn("leave one out:", rep)
        r = self.draft("--measures", *self.refs, "--samples-only", out=out2)
        self.assertEqual(r.returncode, 2)

    def test_validate_knows_samples(self):
        r = self.draft("--measures", *self.refs)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        fs, ss = os.path.join(self.out, "format.json"), os.path.join(self.out, "sources.json")
        spec = self.read("format.json")
        for bad, msg in (({"cuts_per_min": {"ref1": "3"}}, "expected a number"),
                         ({"cuts_per_min": {"ref1": True}}, "expected a number"),
                         ({"cuts_per_min": {"one": 3}}, "bad reference name"),
                         ({"no_such": {"ref1": 3}}, "not a target name"),
                         ({"cuts_per_min": [3, 4]}, "expected {ref1: number"),
                         ({"by_section": {"middle": {}}}, "unknown key")):
            s = copy.deepcopy(spec)
            s["rhythm"]["samples"] = bad
            with open(fs, "w", encoding="utf-8") as f:
                json.dump(s, f)
            v = run("validate", fs, "--sources", ss)
            self.assertEqual(v.returncode, 1, (bad, v.stdout))
            self.assertIn(msg, v.stdout, bad)
        s = copy.deepcopy(spec)
        s["rhythm"]["samples"] = {"cuts_per_min": {"ref1": 1, "ref7": 2.5}}
        with open(fs, "w", encoding="utf-8") as f:
            json.dump(s, f)
        self.assertEqual(run("validate", fs, "--sources", ss).returncode, 0)


if __name__ == "__main__":
    unittest.main()
