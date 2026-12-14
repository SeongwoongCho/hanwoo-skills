"""score warns when the frame grid of --refs/--prev differs from the grid ours was measured on.
The same video measured on another grid gives rhythm values 10 to 20% apart. The warning only adds lines:
with the same grid, or without --refs/--prev, the card is what it was. Grids within 1% are the same
(59.94 and 60: the rounding that fps_grid already lets through)."""
import json
import os
import unittest

from tests import helpers as H

DIFFER = "- **격자가 다르다**:"
UNKNOWN = "- **격자를 알 수 없다**:"


class ScoreGrid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = H.class_tmp(cls)
        clip = os.path.join(cls.d, "story.mp4")
        H.story_clip(clip)
        cls.ours = os.path.join(cls.d, "m")                 # measured on its own 30 fps grid
        H.run_script("shorts_kit.py", "measure", clip, "--out", cls.ours, "--label", "ours", "--no-sheet", "--no-ambient")

    def copy(self, label, change):
        """A copy of the measured bundle under another label, changed by change(bundle)."""
        d = os.path.join(H.tmp(self), label)
        os.makedirs(d)
        b = H.read_json(os.path.join(self.ours, "measure.json"))
        b["label"] = label
        change(b)
        with open(os.path.join(d, "measure.json"), "w", encoding="utf-8") as f:
            json.dump(b, f, ensure_ascii=False)
        return d

    @staticmethod
    def grid(fps):
        def change(b):
            b["canvas"]["fps"] = fps
            b["canvas"]["source_fps"] = fps
            b["probe"]["fps"] = fps
        return change

    @staticmethod
    def no_record(b):
        """An old bundle: no canvas, no fps in the probe, no fps_filter in the scan settings."""
        b.pop("canvas", None)
        b["probe"].pop("fps", None)
        b["scan"]["settings"].pop("fps_filter", None)

    def score(self, *args):
        out = os.path.join(H.tmp(self), "score.md")
        p = H.run_script("shorts_kit.py", "score", self.ours, "-o", out, *args)
        self.assertEqual(p.returncode, 0)
        with open(out, encoding="utf-8") as f:
            md = f.read()
        return md, H.read_json(out[:-3] + ".json"), p.stdout

    def test_same_grid_adds_nothing(self):
        same = self.copy("R1", self.grid(30))
        md, js, _ = self.score("--refs", same, "--prev", same)
        self.assertNotIn("격자", md)
        self.assertNotIn("grid", js)

    def test_no_refs_no_prev_adds_nothing_even_when_ours_has_no_record(self):
        old = self.copy("old", self.no_record)
        out = os.path.join(H.tmp(self), "score.md")
        H.run_script("shorts_kit.py", "score", old, "-o", out)
        with open(out, encoding="utf-8") as f:
            self.assertNotIn("격자", f.read())
        self.assertNotIn("grid", H.read_json(out[:-3] + ".json"))

    def test_a_different_grid_only_adds_the_warning(self):
        same, fast = self.copy("R1", self.grid(30)), self.copy("R1", self.grid(59.94))
        md0, js0, out0 = self.score("--refs", same)
        md1, js1, out1 = self.score("--refs", fast)
        lines = [x for x in md1.splitlines() if x.startswith(DIFFER)]
        self.assertEqual(len(lines), 1)
        self.assertIn("우리 영상은 30fps", lines[0])
        self.assertIn("R1 59.94fps", lines[0])
        self.assertEqual(md1.replace(lines[0] + "\n", ""), md0)
        self.assertEqual(js1.pop("grid"), {"ours": 30, "differ": [{"label": "R1", "fps": 59.94}], "unknown": []})
        self.assertEqual(js1, js0)
        self.assertEqual(out1.split("  ", 1)[1], out0.split("  ", 1)[1])   # same counts: a warning is not a judged row

    def test_prev_on_another_grid_is_named_as_the_previous_version(self):
        md, js, _ = self.score("--prev", self.copy("v1", self.grid(60)))
        self.assertIn("v1(이전 판) 60fps", md)
        self.assertEqual(js["grid"]["differ"], [{"label": "v1(이전 판)", "fps": 60}])

    def test_59_94_and_60_are_the_same_grid(self):
        ours60 = self.copy("ours60", self.grid(60))
        out = os.path.join(H.tmp(self), "score.md")
        H.run_script("shorts_kit.py", "score", ours60, "--refs", self.copy("R1", self.grid(59.94)), "-o", out)
        with open(out, encoding="utf-8") as f:
            self.assertNotIn("격자", f.read())

    def test_a_bundle_without_a_record_is_unknown_with_refs(self):
        md, js, _ = self.score("--refs", self.copy("R1", self.grid(30)), self.copy("R2", self.no_record))
        lines = [x for x in md.splitlines() if x.startswith(UNKNOWN)]
        self.assertEqual(len(lines), 1)
        self.assertIn("R2", lines[0])
        self.assertNotIn(DIFFER, md)
        self.assertEqual(js["grid"], {"ours": 30, "differ": [], "unknown": ["R2"]})

    def test_grid_falls_back_to_the_scan_settings_then_the_probe(self):
        def scan_only(b):                                     # measured with --fps 60 before canvas was stamped
            b.pop("canvas")
            b["probe"]["fps"] = 60
            b["scan"]["settings"]["fps_filter"] = 60
        def probe_only(b):                                    # measured before --fps existed: on the source grid
            b.pop("canvas")
            b["probe"]["fps"] = 30
            b["scan"]["settings"].pop("fps_filter", None)
        md, js, _ = self.score("--refs", self.copy("R1", scan_only), self.copy("R2", probe_only))
        self.assertEqual(js["grid"], {"ours": 30, "differ": [{"label": "R1", "fps": 60}], "unknown": []})


if __name__ == "__main__":
    unittest.main()
