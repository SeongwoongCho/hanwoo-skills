"""video-forge mix.py and to_webm.py: filter string from spec knobs, loudness on a 2 s synthetic clip, no-music path."""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import unittest

from tests import helpers as H

SCRIPTS = os.path.join(H.REPO, "skills", "video-forge", "scripts")
HAVE_FF = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS, name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


MIX = load("mix")


class Filter(unittest.TestCase):
    def test_defaults_match_hand_script(self):
        g = MIX.filter_graph(MIX.knobs_from_spec(None), 10.0, True)
        self.assertIn("volume=0.34", g)
        self.assertIn("highpass=f=110:p=2,highpass=f=110:p=2", g)
        self.assertIn("sidechaincompress=threshold=0.04:ratio=4:attack=20:release=300", g)
        self.assertIn("afade=t=out:st=8.6:d=1.4", g)

    def test_whole_filter_equals_the_hand_script(self):
        with open(os.path.join(H.REPO, "skills", "sagungi-short", "scripts", "mix.sh"), encoding="utf-8") as f:
            sh = f.read()
        m = re.search(r'-filter_complex \\\n\s*"(.*?)"', sh, re.S)
        self.assertIsNotNone(m, "no -filter_complex string in mix.sh")
        # inside double quotes bash drops backslash-newline; the indentation left behind is not part of the graph
        hand = re.sub(r"\\\n\s*", "", m.group(1))
        self.assertEqual(hand.count("$FADE"), 1)
        for dur in (10.0, 37.25):
            fade = "%s" % max(0, dur - 1.4)       # what mix.sh's python3 -c "print(...)" prints
            self.assertEqual(MIX.filter_graph(MIX.knobs_from_spec(None), dur, True), hand.replace("$FADE", fade))

    def test_spec_values_reach_the_filter(self):
        spec = {"audio": {"knobs": {"music_gain": 0.2, "highpass_hz": 150, "fade_out_s": 2,
                                    "duck": {"threshold": 0.1, "ratio": 6, "attack_s": 0.05, "release_s": 0.5},
                                    "target_lufs": -14, "target_tp_dbtp": -2}}}
        k = MIX.knobs_from_spec(spec)
        g = MIX.filter_graph(k, 10.0, True)
        self.assertIn("volume=0.2", g)
        self.assertIn("highpass=f=150", g)
        self.assertIn("threshold=0.1:ratio=6:attack=50:release=500", g)
        self.assertIn("afade=t=out:st=8:d=2", g)
        self.assertIn("I=-14:TP=-2:LRA=7", MIX.loudnorm_args(k))

    def test_partial_duck_keeps_other_defaults(self):
        k = MIX.knobs_from_spec({"audio": {"knobs": {"duck": {"ratio": 8}}}})
        self.assertEqual(k["duck"]["ratio"], 8)
        self.assertEqual(k["duck"]["threshold"], 0.04)

    def test_bed_starts_at_the_strong_part(self):
        quiet_intro = [-50.0] * 20 + [-15.0, -25.0, -30.0, -40.0] * 10 + [-70.0, -90.0, -100.0]
        t, e = MIX.hot_span(quiet_intro)
        self.assertEqual((t, e), (20, 60))
        self.assertEqual(MIX.hot_span([-18.0] * 60), (0, 60))
        self.assertEqual(MIX.hot_span([-18.0] * 10), (0, 10))
        g = MIX.filter_graph(MIX.knobs_from_spec(None), 90.0, True, 20.0, 60.0)
        self.assertIn("atrim=start=20:end=60,asetpts=N/SR/TB,afade=t=in:d=0.03,aloop=loop=-1:size=1764000,highpass", g)
        self.assertNotIn("atrim", MIX.filter_graph(MIX.knobs_from_spec(None), 90.0, True))

    def test_no_music_graph(self):
        g = MIX.filter_graph(MIX.knobs_from_spec(None), 5.0, False)
        self.assertNotIn("sidechain", g)
        self.assertTrue(g.endswith("[a]"))

    def test_fade_never_negative(self):
        self.assertIn("afade=t=out:st=0:", MIX.filter_graph(MIX.knobs_from_spec(None), 1.0, True))


class LoudnessTarget(unittest.TestCase):
    """The mix lands on the video-measure profile's loudness target named by the spec (meta.profile)."""

    def test_vertical_profile_target_wins_over_a_knob_outside_its_tolerance(self):
        spec = {"meta": {"profile": "vertical-short"}, "audio": {"knobs": {"target_lufs": -18, "target_tp_dbtp": -1.5}}}
        t = MIX.loudness_target(spec)
        with open(os.path.join(H.REPO, "skills", "video-measure", "profiles", "vertical-short.json"), encoding="utf-8") as f:
            prof = json.load(f)
        self.assertEqual(t["lufs"], prof["universal"]["loudness"]["target"])
        self.assertLessEqual(t["tp"], prof["universal"]["true_peak_max"]["value"])
        self.assertLessEqual(t["tp"], -1.5)                      # the stricter of knob and profile
        self.assertIn("vertical-short", t["source"])

    def test_explicit_knob_inside_profile_tolerance_is_used(self):
        t = MIX.loudness_target({"meta": {"profile": "vertical-short"}, "audio": {"knobs": {"target_lufs": -15.5}}})
        self.assertEqual(t["lufs"], -15.5)
        self.assertIn("inside profile vertical-short", t["source"])

    def test_explicit_knob_outside_profile_tolerance_takes_the_profile(self):
        t = MIX.loudness_target({"meta": {"profile": "vertical-short"}, "audio": {"knobs": {"target_lufs": -18}}})
        self.assertEqual(t["lufs"], -15.0)

    def test_no_knob_takes_the_profile(self):
        t = MIX.loudness_target({"meta": {"profile": "vertical-short"}, "audio": {"knobs": {"music_gain": 0.3}}})
        self.assertEqual(t["lufs"], -15.0)
        self.assertIn("universal.loudness.target", t["source"])

    def test_profile_without_standard_keeps_the_knob(self):
        spec = {"meta": {"profile": "landscape"}, "audio": {"knobs": {"target_lufs": -16, "target_tp_dbtp": -1.5}}}
        t = MIX.loudness_target(spec)
        self.assertEqual(t["lufs"], -16)
        self.assertIn("no loudness standard", t["source"])
        self.assertLessEqual(t["tp"], -1.0)

    def test_no_spec_uses_defaults(self):
        t = MIX.loudness_target(None)
        self.assertEqual(t["lufs"], MIX.DEFAULTS["target_lufs"])
        self.assertEqual(t["tp"], MIX.DEFAULTS["target_tp_dbtp"])

    def test_unknown_profile_is_an_error(self):
        with self.assertRaises(MIX.MixError):
            MIX.loudness_target({"meta": {"profile": "nope-profile"}})

    def test_correction_gain(self):
        # gain (dB) that moves the measured loudness onto the target; a limiter when the peak would pass the ceiling
        g, lim = MIX.correction(measured_i=-16.1, measured_tp=-1.5, target=-15.0, tp_max=-1.5)
        self.assertAlmostEqual(g, 1.1, places=6)
        self.assertTrue(lim)
        g, lim = MIX.correction(measured_i=-14.2, measured_tp=-6.0, target=-15.0, tp_max=-1.5)
        self.assertAlmostEqual(g, -0.8, places=6)
        self.assertFalse(lim)


@unittest.skipUnless(HAVE_FF, "ffmpeg not installed")
class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        cls.d = tempfile.mkdtemp(prefix="forge-mixtest-")
        cls.addClassCleanup(shutil.rmtree, cls.d, ignore_errors=True)
        cls.video = os.path.join(cls.d, "v.mp4")
        cls.nar = os.path.join(cls.d, "n.wav")
        cls.mus = os.path.join(cls.d, "m.wav")
        H.ff("-f", "lavfi", "-i", "color=c=white:s=160x90:r=10:d=2", "-pix_fmt", "yuv420p", cls.video)
        H.ff("-f", "lavfi", "-i", "sine=frequency=300:duration=2:sample_rate=22050", "-ac", "1", cls.nar)
        H.ff("-f", "lavfi", "-i", "sine=frequency=600:duration=1:sample_rate=44100", "-ac", "2", cls.mus)

    def mix(self, *args, name="o.mp4"):
        out = os.path.join(self.d, name)
        p = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "mix.py"), self.video, self.nar, out] + list(args),
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr)
        m = re.search(r"mixed: I=(-?[\d.]+) TP=(-?[\d.]+) LRA=(-?[\d.]+)", p.stdout)
        self.assertIsNotNone(m, p.stdout)
        self.assertIn(out, p.stdout)
        self.assertTrue(os.path.getsize(out) > 0)
        return float(m.group(1)), float(m.group(2))

    def test_music_mix_hits_target(self):
        i, tp = self.mix("--music", self.mus)
        self.assertAlmostEqual(i, -16.0, delta=1.0)
        self.assertLessEqual(tp, -1.0)

    def test_without_music(self):
        i, _ = self.mix(name="nomusic.mp4")
        self.assertAlmostEqual(i, -16.0, delta=1.0)

    def test_spec_target_is_used(self):
        spec = os.path.join(self.d, "f.json")
        with open(spec, "w") as f:
            json.dump({"audio": {"knobs": {"target_lufs": -20, "target_tp_dbtp": -2}}}, f)
        i, tp = self.mix("--music", self.mus, "--spec", spec, name="spec.mp4")
        self.assertAlmostEqual(i, -20.0, delta=1.0)
        self.assertLessEqual(tp, -1.5)

    def test_profile_target_is_hit_within_half_a_lu(self):
        spec = os.path.join(self.d, "prof.json")
        with open(spec, "w") as f:
            json.dump({"meta": {"profile": "vertical-short"},
                       "audio": {"knobs": {"target_lufs": -18, "target_tp_dbtp": -1.5}}}, f)  # outside -15+-1
        i, tp = self.mix("--music", self.mus, "--spec", spec, name="prof.mp4")
        self.assertLessEqual(abs(i - (-15.0)), 0.5)
        self.assertLessEqual(tp, -1.0)

    def test_missing_input_exits_2(self):
        p = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "mix.py"), self.video, os.path.join(self.d, "nope.wav"),
                            os.path.join(self.d, "x.mp4")], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(p.returncode, 2)
        self.assertIn("error:", p.stderr)


class WebmFilter(unittest.TestCase):
    def test_filter_strings(self):
        w = load("to_webm")
        self.assertIn("in_color_matrix=bt601:out_color_matrix=bt709", w.video_filter())
        self.assertTrue(w.video_filter("540:960").startswith("scale=540:960:flags=lanczos:"))


@unittest.skipUnless(HAVE_FF, "ffmpeg not installed")
class Webm(unittest.TestCase):
    def test_encode_tiny(self):
        d = H.tmp(self)
        src, out = os.path.join(d, "a.mp4"), os.path.join(d, "a.webm")
        H.ff("-f", "lavfi", "-i", "color=c=blue:s=128x72:r=10:d=1", "-f", "lavfi", "-i", "sine=duration=1", "-shortest",
             "-pix_fmt", "yuv420p", src)
        p = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "to_webm.py"), src, out],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("vp9", p.stdout)
        self.assertIn("vorbis", p.stdout)
        self.assertIn("bt709", p.stdout)


if __name__ == "__main__":
    unittest.main()
