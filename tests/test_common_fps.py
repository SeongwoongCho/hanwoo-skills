"""--fps N measures on a common frame grid, so the same content gives the same numbers whatever its source fps."""
import os
import unittest

from tests import helpers as H

FRAME = 1.0 / 30


class FpsPair(unittest.TestCase):
    """The same story and the same slow slide rendered at 30 and 60 fps, measured natively and with --fps 30."""

    @classmethod
    def setUpClass(cls):
        cls.d = H.class_tmp(cls)
        cls.clip, cls.m = {}, {}
        for fps in (30, 60):
            cls.clip["story", fps] = os.path.join(cls.d, "story%d.mp4" % fps)
            cls.truth = H.story_clip(cls.clip["story", fps], fps=fps)
            cls.clip["drift", fps] = os.path.join(cls.d, "drift%d.mp4" % fps)
            H.drift_clip(cls.clip["drift", fps], fps=fps)
        for (kind, fps), clip in sorted(cls.clip.items()):
            roi = ["--caption-roi", cls.truth["caption_roi"], "--ink-min", cls.truth["ink_min"]] if kind == "story" else []
            for grid in ("native", "common"):
                out = os.path.join(cls.d, "%s%d-%s" % (kind, fps, grid))
                H.run_script("shorts_kit.py", "measure", clip, "--out", out, "--no-sheet", *roi,
                             *(["--fps", 30] if grid == "common" else []))
                cls.m[kind, fps, grid] = H.read_json(os.path.join(out, "measure.json"))

    def test_native_grids_disagree_on_the_same_slow_motion(self):
        a, b = self.m["drift", 30, "native"]["scan"], self.m["drift", 60, "native"]["scan"]
        self.assertGreater(abs(a["calm_share"] - b["calm_share"]), 0.1)
        self.assertGreater(a["mean_ydif"] / b["mean_ydif"], 1.7)

    def test_common_grid_agrees_within_the_tolerances(self):
        for kind in ("story", "drift"):
            a, b = self.m[kind, 30, "common"], self.m[kind, 60, "common"]
            sa, sb = a["scan"], b["scan"]
            self.assertEqual(sa["cut_count"], sb["cut_count"], kind)
            for ca, cb in zip(sa["cuts"], sb["cuts"]):
                self.assertAlmostEqual(ca["t"], cb["t"], delta=FRAME + 1e-6)
            self.assertAlmostEqual(sa["cuts_per_min"], sb["cuts_per_min"], delta=0.1)
            self.assertAlmostEqual(sa["frozen_total"], sb["frozen_total"], delta=0.25)
            self.assertAlmostEqual(sa["calm_share"], sb["calm_share"], delta=0.03)
            self.assertAlmostEqual(sa["events_per_10s"], sb["events_per_10s"],
                                   delta=0.10 * max(sa["events_per_10s"], sb["events_per_10s"]))
            if kind == "story":
                ea, eb = a["caption"]["events"], b["caption"]["events"]
                self.assertEqual(len(ea), len(eb))
                for x, y in zip(ea, eb):
                    self.assertAlmostEqual(x["t"], y["t"], delta=FRAME + 1e-6)
                self.assertAlmostEqual(a["caption"]["hold"]["median"], b["caption"]["hold"]["median"], delta=FRAME + 1e-6)

    def test_common_grid_recovers_the_planted_story(self):
        b = self.m["story", 60, "common"]
        self.assertEqual([c["t"] for c in b["scan"]["cuts"]], self.truth["cuts"])
        self.assertEqual([c["frame"] for c in b["scan"]["cuts"]], [60, 135, 180])
        self.assertEqual([e["t"] for e in b["caption"]["events"]], self.truth["caption_changes"])
        self.assertEqual(b["scan"]["frozen_total"], self.truth["frozen_total"])

    def test_grid_is_recorded_and_probe_keeps_the_source_fps(self):
        b = self.m["story", 60, "common"]
        self.assertEqual(b["scan"]["settings"]["fps_filter"], 30)
        self.assertEqual(b["caption"]["fps_filter"], 30)
        self.assertEqual(b["canvas"], {"width": 270, "height": 480, "fps": 30, "source_fps": 60.0})
        self.assertEqual(b["probe"]["fps"], 60.0)
        self.assertEqual(b["scan"]["frames_read"], 240)
        self.assertEqual(b["scan"]["coverage"], 1.0)
        native = self.m["story", 60, "native"]
        self.assertIsNone(native["scan"]["settings"]["fps_filter"])
        self.assertIsNone(native["caption"]["fps_filter"])
        self.assertEqual(native["canvas"]["fps"], 60.0)
        self.assertEqual(native["scan"]["frames_read"], 480)

    def test_picking_the_native_fps_changes_no_value(self):
        for kind in ("story", "drift"):
            native = os.path.join(self.d, "%s30-native" % kind)
            common = os.path.join(self.d, "%s30-common" % kind)
            p = H.run_tool("compare_measure.py", native, common,
                           "--ignore", "scan.settings.fps_filter,caption.fps_filter", ok=False)
            self.assertEqual(p.returncode, 0, p.stdout[-1500:])

    def test_scan_and_roi_take_the_same_option(self):
        clip, d = self.clip["story", 60], H.tmp(self)
        H.run_script("shorts_kit.py", "scan", clip, "--fps", 30, "-o", os.path.join(d, "scan.json"))
        text = H.run_script("shorts_kit.py", "roi", clip, "--crop", self.truth["caption_roi"], "--ink-min", 200,
                            "--fps", 30, "--list", "-o", os.path.join(d, "roi.json")).stdout
        want = self.m["story", 60, "common"]
        self.assertEqual(H.read_json(os.path.join(d, "scan.json")), want["scan"])
        roi = H.read_json(os.path.join(d, "roi.json"))
        self.assertEqual(roi["events"], want["caption"]["events"])
        self.assertEqual(roi["hold"], want["caption"]["hold"])
        self.assertIn("프레임 204", text)                     # 6.8 s on the 30 fps grid

    def test_fraction_and_bad_values(self):
        clip, d = self.clip["drift", 60], H.tmp(self)
        H.run_script("shorts_kit.py", "scan", clip, "--fps", "30000/1001", "-o", os.path.join(d, "ntsc.json"))
        self.assertEqual(H.read_json(os.path.join(d, "ntsc.json"))["settings"]["fps_filter"], 29.97)
        for bad in ("0", "abc"):
            p = H.run_script("shorts_kit.py", "scan", clip, "--fps", bad, ok=False)
            self.assertEqual(p.returncode, 2, bad)
            self.assertIn("--fps 는 0보다 큰 수다", p.stderr)

    def test_measure_says_which_grid_it_used(self):
        out = os.path.join(H.tmp(self), "m")
        text = H.run_script("shorts_kit.py", "measure", self.clip["drift", 60], "--out", out, "--no-sheet", "--fps", 30).stdout
        self.assertIn("공통 fps 30 로 프레임을 골라 쟀다(원본 60.0fps)", text)


class FpsNtscPair(unittest.TestCase):
    """59.94 fps (60000/1001) against 30 fps: the case that went wrong in practice."""

    @classmethod
    def setUpClass(cls):
        cls.d = H.class_tmp(cls)
        cls.m = {}
        for name, fps in (("a", 30), ("b", "60000/1001")):
            clip = os.path.join(cls.d, name + ".mp4")
            cls.truth = H.story_clip(clip, fps=fps)
            out = os.path.join(cls.d, name)
            H.run_script("shorts_kit.py", "measure", clip, "--out", out, "--no-sheet", "--fps", 30,
                         "--caption-roi", cls.truth["caption_roi"], "--ink-min", cls.truth["ink_min"])
            cls.m[name] = H.read_json(os.path.join(out, "measure.json"))

    def test_common_grid_agrees_within_the_tolerances(self):
        a, b = self.m["a"], self.m["b"]
        sa, sb = a["scan"], b["scan"]
        self.assertAlmostEqual(b["probe"]["fps"], 59.94, delta=0.01)
        self.assertEqual(sa["cut_count"], sb["cut_count"])
        for ca, cb in zip(sa["cuts"], sb["cuts"]):
            self.assertAlmostEqual(ca["t"], cb["t"], delta=FRAME + 1e-6)
        self.assertAlmostEqual(sa["cuts_per_min"], sb["cuts_per_min"], delta=0.1)
        self.assertAlmostEqual(sa["frozen_total"], sb["frozen_total"], delta=0.25)
        self.assertAlmostEqual(sa["calm_share"], sb["calm_share"], delta=0.03)
        self.assertAlmostEqual(sa["events_per_10s"], sb["events_per_10s"],
                               delta=0.10 * max(sa["events_per_10s"], sb["events_per_10s"]))
        ea, eb = a["caption"]["events"], b["caption"]["events"]
        self.assertEqual(len(ea), len(eb))
        for x, y in zip(ea, eb):
            self.assertAlmostEqual(x["t"], y["t"], delta=FRAME + 1e-6)
        self.assertAlmostEqual(a["caption"]["hold"]["median"], b["caption"]["hold"]["median"], delta=FRAME + 1e-6)


class FpsGuards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = H.class_tmp(cls)
        cls.clip = {}
        for fps in (24, 29.97, 30):
            cls.clip[fps] = os.path.join(cls.d, "d%g.mp4" % fps)
            H.drift_clip(cls.clip[fps], fps=fps)

    def test_grid_above_the_source_is_refused_on_all_three_commands(self):
        extra = {"measure": ["--out", os.path.join(self.d, "m"), "--no-sheet"], "scan": [],
                 "roi": ["--crop", "0:0:100:100", "--ink-min", 200]}
        for cmd, more in extra.items():
            p = H.run_script("shorts_kit.py", cmd, self.clip[24], *more, "--fps", 30, ok=False)
            self.assertEqual(p.returncode, 2, cmd)
            self.assertIn("원본 24", p.stderr)
            self.assertIn("--fps 30", p.stderr)
            self.assertIn("--fps 를 빼거나", p.stderr)
            self.assertNotIn("Traceback", p.stderr)

    def test_ntsc_source_with_30_and_equal_values_pass(self):
        for fps, grid in ((29.97, 30), (30, 30), (24, 24), (24, "24")):
            out = os.path.join(self.d, "s.json")
            H.run_script("shorts_kit.py", "scan", self.clip[fps], "--fps", grid, "-o", out)
            self.assertEqual(H.read_json(out)["settings"]["fps_filter"], int(grid))

    def test_non_finite_and_non_positive_values_are_plain_errors(self):
        for bad in ("nan", "inf", "-inf", "0", "-5", "abc", "1/0"):
            p = H.run_script("shorts_kit.py", "scan", self.clip[30], "--fps=" + bad, ok=False)
            self.assertEqual(p.returncode, 2, bad)
            self.assertIn("--fps 는 0보다 큰 수다", p.stderr, bad)
            self.assertNotIn("Traceback", p.stderr, bad)


if __name__ == "__main__":
    unittest.main()
