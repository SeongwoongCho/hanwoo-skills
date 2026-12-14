"""ambient zoom: slow zooms are found with their direction and rate; still, sliding and cutting clips give none."""
import os
import unittest

from tests import helpers as H


def zoom_of(clip, *args):
    out = clip + ".ambient.json"
    text = H.run_script("shorts_kit.py", "ambient", clip, "-o", out, *args).stdout
    return H.read_json(out)["zoom"], text


class SlowZoom(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = H.class_tmp(cls)

    def clip(self, name):
        return os.path.join(self.d, name + ".mp4")

    def assert_one_segment(self, zoom, direction, rate, start=None, end=None):
        self.assertEqual(zoom["method"], "radial-fit")
        self.assertEqual(len(zoom["segments"]), 1, zoom)
        seg = zoom["segments"][0]
        self.assertEqual(sorted(seg), ["direction", "end", "r2", "rate_pct_per_s", "start"])
        self.assertEqual(seg["direction"], direction)
        self.assertAlmostEqual(seg["rate_pct_per_s"], rate, delta=0.25 * rate)
        self.assertGreaterEqual(seg["r2"], 0.8)
        if start is not None:
            self.assertAlmostEqual(seg["start"], start, delta=0.3)
        if end is not None:
            self.assertAlmostEqual(seg["end"], end, delta=0.3)
        return seg

    def test_zoom_in_is_found_with_its_rate(self):
        truth = H.zoom_clip(self.clip("in3"), 3.0)
        zoom, text = zoom_of(self.clip("in3"))
        seg = self.assert_one_segment(zoom, "in", 3.0, start=0.0, end=truth["seconds"])
        self.assertAlmostEqual(zoom["total_s"], seg["end"] - seg["start"], places=2)
        self.assertGreater(zoom["share"], 0.9)
        self.assertIn("느린 확대 1구간", text)
        self.assertIn("안으로(커짐)", text)

    def test_zoom_out_is_found_with_its_rate(self):
        H.zoom_clip(self.clip("out2"), 2.0, direction="out")
        zoom, text = zoom_of(self.clip("out2"))
        self.assert_one_segment(zoom, "out", 2.0)
        self.assertIn("밖으로(작아짐)", text)

    def test_a_very_slow_zoom_is_found(self):
        H.zoom_clip(self.clip("in1"), 1.0, seconds=8.0)
        self.assert_one_segment(zoom_of(self.clip("in1"))[0], "in", 1.0)

    def test_only_the_zooming_part_is_reported(self):
        H.zoom_clip(self.clip("mid"), 2.0, seconds=7.0, window=(2.0, 5.0))
        zoom, _ = zoom_of(self.clip("mid"))
        self.assert_one_segment(zoom, "in", 2.0, start=2.0, end=5.0)
        self.assertAlmostEqual(zoom["total_s"], 3.0, delta=0.5)
        self.assertAlmostEqual(zoom["share"], 3.0 / 7.0, delta=0.08)

    def test_fixed_title_and_changing_captions_do_not_hide_the_zoom(self):
        H.zoom_clip(self.clip("ui"), 3.0, overlays=True)
        zoom, _ = zoom_of(self.clip("ui"))
        self.assert_one_segment(zoom, "in", 3.0)

    def test_source_fps_and_frame_shape_do_not_matter(self):
        H.zoom_clip(self.clip("in3-30"), 3.0, fps=30)
        H.zoom_clip(self.clip("in3-60"), 3.0, fps=60)
        a = self.assert_one_segment(zoom_of(self.clip("in3-30"))[0], "in", 3.0)
        b = self.assert_one_segment(zoom_of(self.clip("in3-60"))[0], "in", 3.0)
        self.assertAlmostEqual(a["rate_pct_per_s"], b["rate_pct_per_s"], delta=0.3)
        H.zoom_clip(self.clip("wide"), 2.0, size=(480, 270))
        self.assert_one_segment(zoom_of(self.clip("wide"))[0], "in", 2.0)

    def test_still_sliding_and_cutting_clips_have_no_zoom(self):
        H.zoom_clip(self.clip("still"), 0.0)
        H.pan_clip(self.clip("pan"))
        H.story_clip(self.clip("story"))
        H.ambient_clip(self.clip("ambient"))
        H.drift_clip(self.clip("drift"))
        for name in ("still", "pan", "story", "ambient", "drift"):
            zoom, text = zoom_of(self.clip(name))
            self.assertEqual(zoom, {"method": "radial-fit", "segments": [], "total_s": 0.0, "share": 0.0}, name)
            self.assertIn("느린 확대 0구간", text)

    def test_min_rate_and_no_zoom_options(self):
        H.zoom_clip(self.clip("opt"), 3.0)
        zoom, _ = zoom_of(self.clip("opt"), "--zoom-min-rate", 5)
        self.assertEqual(zoom["segments"], [])
        zoom, text = zoom_of(self.clip("opt"), "--no-zoom")
        self.assertEqual(zoom, {"method": "none", "segments": [], "total_s": 0.0, "share": 0.0})
        self.assertIn("느린 확대는 재지 않음", text)

    def test_energy_is_the_same_with_and_without_zoom(self):
        H.zoom_clip(self.clip("energy"), 3.0)
        with_zoom = os.path.join(self.d, "with.json")
        without = os.path.join(self.d, "without.json")
        H.run_script("shorts_kit.py", "ambient", self.clip("energy"), "-o", with_zoom)
        H.run_script("shorts_kit.py", "ambient", self.clip("energy"), "-o", without, "--no-zoom")
        a, b = H.read_json(with_zoom), H.read_json(without)
        self.assertEqual(a["seconds"], b["seconds"])
        self.assertEqual(a["energy"], b["energy"])

    def test_measure_and_score_carry_the_zoom(self):
        H.zoom_clip(self.clip("m"), 3.0)
        out = os.path.join(self.d, "m")
        text = H.run_script("shorts_kit.py", "measure", self.clip("m"), "--out", out, "--no-sheet").stdout
        zoom = H.read_json(os.path.join(out, "measure.json"))["ambient"]["zoom"]
        self.assert_one_segment(zoom, "in", 3.0)
        self.assertIn("느린 확대 1구간", text)
        card = H.run_script("shorts_kit.py", "score", out, "--refs", out).stdout
        self.assertIn("| 리듬 | 느린 확대 비율 | %s |" % zoom["share"], card)


if __name__ == "__main__":
    unittest.main()
