import copy
import json
import os
import unittest

from tests import helpers as H

OLD = {"label": "v1", "probe": {"file": "/tmp/a.mp4", "md5": "aa", "fps": 30.0},
       "scan": {"cut_count": 2, "cuts": [{"frame": 60, "t": 2.0}, {"frame": 135, "t": 4.5}],
                "settings": {"calm_eps": 0.25}, "cuts_within_0.6s": []},
       "audio": {"lufs": -15.2, "silent": False}}


class CompareMeasure(unittest.TestCase):
    def setUp(self):
        self.d = H.tmp(self)

    def put(self, name, obj, as_folder=False):
        p = os.path.join(self.d, name)
        if as_folder:
            os.makedirs(p)
            p = os.path.join(p, "measure.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        return os.path.dirname(p) if as_folder else p

    def compare(self, new, *args):
        p = H.run_tool("compare_measure.py", self.put("old.json", OLD), self.put("new.json", new), *args, ok=False)
        return p.returncode, p.stdout

    def test_nan_equals_nan(self):
        old = copy.deepcopy(OLD)
        old["audio"]["lufs"] = float("nan")
        p = H.run_tool("compare_measure.py", self.put("o.json", old), self.put("n.json", copy.deepcopy(old)), ok=False)
        self.assertEqual(p.returncode, 0, p.stdout)
        new = copy.deepcopy(old)
        new["audio"]["lufs"] = -15.2
        p = H.run_tool("compare_measure.py", self.put("o.json", old), self.put("n.json", new), ok=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("audio.lufs", p.stdout)

    def test_same(self):
        code, out = self.compare(copy.deepcopy(OLD))
        self.assertEqual(code, 0)
        self.assertIn("same", out)

    def test_changed_value_is_reported_with_its_path(self):
        new = copy.deepcopy(OLD)
        new["scan"]["cuts"][1]["t"] = 4.533
        new["audio"]["lufs"] = -15.3
        code, out = self.compare(new)
        self.assertEqual(code, 1)
        self.assertIn("scan.cuts[1].t: 4.5 -> 4.533", out)
        self.assertIn("audio.lufs: -15.2 -> -15.3", out)
        self.assertIn("2 difference(s)", out)

    def test_new_keys_need_allow_new(self):
        new = copy.deepcopy(OLD)
        new["measurer"] = {"name": "video-measure", "version": "0.1.0"}
        new["scan"]["settings"]["fps_filter"] = None
        code, out = self.compare(new)
        self.assertEqual(code, 1)
        self.assertIn("measurer: only in NEW", out)
        self.assertIn("scan.settings.fps_filter: only in NEW", out)
        self.assertEqual(self.compare(new, "--allow-new")[0], 0)

    def test_missing_key_and_shorter_list_fail_even_with_allow_new(self):
        new = copy.deepcopy(OLD)
        del new["audio"]["silent"]
        new["scan"]["cuts"].pop()
        code, out = self.compare(new, "--allow-new")
        self.assertEqual(code, 1)
        self.assertIn("audio.silent: missing in NEW", out)
        self.assertIn("scan.cuts: list length 2 -> 1", out)

    def test_ignore_skips_a_path_and_everything_below(self):
        new = copy.deepcopy(OLD)
        new["probe"]["file"] = "/tmp/b.mp4"
        new["scan"]["cuts"][0]["t"] = 2.033
        self.assertEqual(self.compare(new)[0], 1)
        self.assertEqual(self.compare(new, "--ignore", "probe.file,scan.cuts")[0], 0)

    def test_true_is_not_one(self):
        new = copy.deepcopy(OLD)
        new["audio"]["silent"] = 0
        self.assertEqual(self.compare(new)[0], 1)

    def test_folders_and_unreadable_input(self):
        old_dir = self.put("o", OLD, as_folder=True)
        new_dir = self.put("n", OLD, as_folder=True)
        self.assertEqual(H.run_tool("compare_measure.py", old_dir, new_dir).returncode, 0)
        p = H.run_tool("compare_measure.py", old_dir, os.path.join(self.d, "nope"), ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertTrue(p.stderr.startswith("error: "))


if __name__ == "__main__":
    unittest.main()
