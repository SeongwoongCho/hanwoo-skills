"""ambient: change energy per second, sampled at a fixed rate so that the source fps does not matter."""
import os
import unittest

from tests import helpers as H


def ambient(clip, *args, out=None):
    out = out or clip + ".ambient.json"
    text = H.run_script("shorts_kit.py", "ambient", clip, "-o", out, *args).stdout
    return H.read_json(out), text


class Energy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = H.class_tmp(cls)
        cls.clip, cls.res, cls.text = {}, {}, {}
        for key, fps, size in (("v30", 30, (270, 480)), ("v60", 60, (270, 480)),
                               ("land", 30, (480, 270)), ("square", 30, (360, 360))):
            cls.clip[key] = os.path.join(cls.d, key + ".mp4")
            cls.truth = H.ambient_clip(cls.clip[key], fps=fps, size=size)
            cls.res[key], cls.text[key] = ambient(cls.clip[key])

    def test_result_has_the_contract_keys(self):
        res = self.res["v60"]
        self.assertEqual(list(res), ["measurer", "canvas", "settings", "seconds", "energy", "share", "zoom"])
        self.assertEqual(res["measurer"]["name"], "video-measure")
        self.assertEqual(res["canvas"], {"width": 270, "height": 480, "fps": 10, "source_fps": 60.0})
        self.assertEqual(res["settings"], {"rate": 10, "analysis_height": 480, "quiet_max": 1.0, "busy_min": 10.0,
                                           "zoom_min_rate": 0.3})
        self.assertEqual(sorted(res["seconds"][0]), ["class", "energy", "t"])
        self.assertEqual(sorted(res["energy"]), ["max", "mean", "p10", "p50", "p90"])
        self.assertEqual(sorted(res["share"]), ["busy", "normal", "quiet"])
        self.assertEqual(sorted(res["zoom"]), ["method", "segments", "share", "total_s"])
        self.assertEqual(res["zoom"]["method"], "radial-fit")

    def test_planted_classes_are_recovered_in_every_frame_shape(self):
        for key, res in self.res.items():
            self.assertEqual([s["t"] for s in res["seconds"]], list(range(8)), key)
            self.assertEqual([s["class"] for s in res["seconds"]], self.truth["classes"], key)
            self.assertEqual(res["share"], self.truth["share"], key)
            for sec in res["seconds"]:
                lo, hi = {"quiet": (0, 1.0), "normal": (1.0, 10.0), "busy": (10.0, 1e9)}[sec["class"]]
                self.assertTrue(lo <= sec["energy"] < hi, (key, sec))

    def test_energy_does_not_depend_on_the_source_fps(self):
        a, b = self.res["v30"], self.res["v60"]
        self.assertAlmostEqual(a["energy"]["p50"], b["energy"]["p50"], delta=0.10 * b["energy"]["p50"])
        for cls_name in ("quiet", "normal", "busy"):
            self.assertAlmostEqual(a["share"][cls_name], b["share"][cls_name], delta=0.05)
        for x, y in zip(a["seconds"], b["seconds"]):
            self.assertAlmostEqual(x["energy"], y["energy"], delta=max(0.2, 0.10 * y["energy"]))

    def test_thresholds_and_rate_are_options(self):
        res, _ = ambient(self.clip["v30"], "--quiet-max", 8, "--busy-min", 40, "--rate", 5,
                         out=os.path.join(H.tmp(self), "a.json"))
        self.assertEqual((res["settings"]["quiet_max"], res["settings"]["busy_min"], res["settings"]["rate"]), (8.0, 40.0, 5))
        self.assertEqual(res["canvas"]["fps"], 5)
        self.assertEqual([s["class"] for s in res["seconds"]],
                         ["quiet", "quiet", "quiet", "quiet", "normal", "normal", "quiet", "quiet"])

    def test_quiet_max_must_be_below_busy_min(self):
        for q, b in (("10", "10"), ("12", "5")):
            p = H.run_script("shorts_kit.py", "ambient", self.clip["v30"], "--quiet-max", q, "--busy-min", b, ok=False)
            self.assertEqual(p.returncode, 2, (q, b))
            self.assertIn("--quiet-max", p.stderr)
            self.assertNotIn("Traceback", p.stderr)

    def test_a_bad_rate_is_refused_naming_its_own_option(self):
        for bad in ("0", "-3", "nan", "inf"):
            p = H.run_script("shorts_kit.py", "ambient", self.clip["v30"], "--rate", bad, ok=False)
            self.assertEqual(p.returncode, 2, bad)
            self.assertIn("--rate", p.stderr, bad)
            self.assertNotIn("--fps", p.stderr, bad)

    def test_a_rate_above_the_source_fps_is_allowed_and_changes_nothing(self):
        clip = os.path.join(H.tmp(self), "slow.mp4")
        H.ambient_clip(clip, fps=5)
        base, _ = ambient(clip, out=os.path.join(H.tmp(self), "base.json"))
        res, _ = ambient(clip, "--rate", 10, out=os.path.join(H.tmp(self), "r10.json"))
        self.assertEqual([s["energy"] for s in res["seconds"]], [s["energy"] for s in base["seconds"]])

    def test_summary_line(self):
        self.assertIn("조용한 초 50% · 보통 25% · 바쁜 초 25%", self.text["v30"])
        self.assertIn("8초를 10fps 로 봄", self.text["v30"])

    def test_a_trailing_half_second_is_scaled_and_a_shorter_scrap_is_dropped(self):
        d = H.tmp(self)
        for seconds, want in ((2.7, [0, 1, 2]), (2.3, [0, 1])):
            clip = os.path.join(d, "t%g.mp4" % seconds)
            H.solid_scenes(clip, [(seconds, "0x505050")])
            res, _ = ambient(clip)
            self.assertEqual([s["t"] for s in res["seconds"]], want)


    def test_a_clip_shorter_than_half_a_second_has_no_share(self):
        clip = os.path.join(H.tmp(self), "short.mp4")
        H.solid_scenes(clip, [(0.4, "0x505050")])
        res, text = ambient(clip)
        self.assertEqual(res["seconds"], [])
        self.assertEqual(res["share"], {"quiet": None, "normal": None, "busy": None})
        self.assertIn("측정할 초 없음", text)


class InMeasureAndScore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = H.class_tmp(cls)
        cls.clip = os.path.join(cls.d, "a.mp4")
        H.ambient_clip(cls.clip)
        cls.other = os.path.join(cls.d, "b.mp4")
        H.drift_clip(cls.other)
        cls.out = {}
        for name, clip, extra in (("ours", cls.clip, []), ("ref", cls.other, []), ("bare", cls.clip, ["--no-ambient"])):
            cls.out[name] = os.path.join(cls.d, name)
            p = H.run_script("shorts_kit.py", "measure", clip, "--out", cls.out[name], "--label", name, "--no-sheet", *extra)
            setattr(cls, "text_" + name, p.stdout)

    def test_measure_carries_ambient_unless_switched_off(self):
        bundle = H.read_json(os.path.join(self.out["ours"], "measure.json"))
        alone, _ = ambient(self.clip)
        self.assertEqual(bundle["ambient"], alone)
        self.assertIn("초당 변화 에너지 중앙값", self.text_ours)
        bare = H.read_json(os.path.join(self.out["bare"], "measure.json"))
        self.assertNotIn("ambient", bare)
        self.assertNotIn("초당 변화 에너지", self.text_bare)

    def test_measure_with_common_fps_keeps_the_same_ambient(self):
        out = os.path.join(H.tmp(self), "m")
        H.run_script("shorts_kit.py", "measure", self.clip, "--out", out, "--no-sheet", "--fps", 15)
        self.assertEqual(H.read_json(os.path.join(out, "measure.json"))["ambient"],
                         H.read_json(os.path.join(self.out["ours"], "measure.json"))["ambient"])

    def test_score_shows_the_three_rows_when_values_exist(self):
        text = H.run_script("shorts_kit.py", "score", self.out["ours"], "--refs", self.out["ref"]).stdout
        row = next(x for x in text.splitlines() if x.startswith("| 리듬 | 초당 변화 에너지 중앙값 |"))
        ours, ref = [float(c) for c in row.split("|")[3:5]]
        self.assertTrue(1.0 <= ours < 10.0, row)            # the planted clip's median second is 'normal'
        self.assertGreater(ref, 2 * ours, row)              # the busier reference clip
        self.assertIn("| 리듬 | 조용한 초 비율 | 0.5 | 0.333 |", text)
        self.assertIn("| 리듬 | 바쁜 초 비율 | 0.25 | 0.333 |", text)

    def test_score_has_no_such_rows_without_ambient(self):
        text = H.run_script("shorts_kit.py", "score", self.out["bare"]).stdout
        self.assertNotIn("초당 변화 에너지", text)
        self.assertNotIn("조용한 초 비율", text)


if __name__ == "__main__":
    unittest.main()
