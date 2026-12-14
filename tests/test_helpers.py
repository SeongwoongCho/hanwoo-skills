import os
import unittest

from tests import helpers as H


class Paths(unittest.TestCase):
    def test_repo_layout(self):
        self.assertTrue(os.path.isdir(os.path.join(H.REPO, "skills")))
        self.assertEqual(H.SKILL, os.path.join(H.REPO, "skills", "video-measure"))
        self.assertEqual(H.SCRIPTS, os.path.join(H.SKILL, "scripts"))
        for flag in (H.HAVE_NUMPY, H.HAVE_PRAAT, H.HEAVY):
            self.assertIsInstance(flag, bool)


class TempAndJson(unittest.TestCase):
    def test_tmp_is_removed_after_the_test(self):
        seen = []

        class Inner(unittest.TestCase):
            def runTest(inner):
                seen.append(H.tmp(inner))
                self.assertTrue(os.path.isdir(seen[0]))

        result = Inner().run()
        self.assertTrue(result.wasSuccessful(), result.failures + result.errors)
        self.assertFalse(os.path.exists(seen[0]))

    def test_read_json(self):
        p = os.path.join(H.tmp(self), "a.json")
        with open(p, "w", encoding="utf-8") as f:
            f.write('{"k": [1, "\\uac00"]}')
        self.assertEqual(H.read_json(p), {"k": [1, "가"]})


class Ffmpeg(unittest.TestCase):
    def test_ff_raises_on_failure(self):
        with self.assertRaises(AssertionError):
            H.ff("-i", os.path.join(H.tmp(self), "missing.mp4"), os.path.join(H.tmp(self), "out.mp4"))

    def test_a_fraction_rate_reaches_ffmpeg_as_it_is(self):
        import subprocess
        clip = os.path.join(H.tmp(self), "ntsc.mp4")
        H.story_clip(clip, size=(64, 112), fps="60000/1001")
        rate = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                               "-of", "csv=p=0", clip], capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(rate, "60000/1001")

    def test_solid_scenes_returns_cut_times(self):
        p = os.path.join(H.tmp(self), "s.mp4")
        cuts = H.solid_scenes(p, [(1, "0x303030"), (0.5, "0x909090"), (1, "white")])
        self.assertEqual(cuts, [1.0, 1.5])
        info = H.probe(p)
        self.assertEqual((info["width"], info["height"], info["frames"]), (270, 480, 75))
        self.assertAlmostEqual(info["fps"], 30.0, places=3)
        self.assertIsNone(info["acodec"])

    def test_solid_scenes_single_scene_and_size(self):
        p = os.path.join(H.tmp(self), "one.mp4")
        self.assertEqual(H.solid_scenes(p, [(1, "gray")], size=(480, 270), fps=60), [])
        info = H.probe(p)
        self.assertEqual((info["width"], info["height"], info["frames"]), (480, 270, 60))

    def test_lavfi_video_audio_codec_follows_extension(self):
        d = H.tmp(self)
        mkv = H.lavfi_video(os.path.join(d, "a.mkv"), "color=c=red:s=64x64:r=30", 1, audio="sine=f=440:r=48000")
        mp4 = H.lavfi_video(os.path.join(d, "a.mp4"), "color=c=red:s=64x64:r=30", 1, audio="sine=f=440:r=48000")
        self.assertEqual(H.probe(mkv)["acodec"], "pcm_s16le")
        self.assertEqual(H.probe(mp4)["acodec"], "aac")
        self.assertEqual(H.probe(mkv)["frames"], 30)


class Runners(unittest.TestCase):
    def test_run_script_runs_from_SCRIPTS_in_isolated_mode(self):
        d = H.tmp(self)
        with open(os.path.join(d, "echo.py"), "w", encoding="utf-8") as f:
            f.write("import sys, json\n"
                    "if '--boom' in sys.argv:\n    sys.stderr.write('boom\\n'); sys.exit(3)\n"
                    "print(json.dumps({'args': sys.argv[1:], 'isolated': bool(sys.flags.isolated)}))\n")
        old = H.SCRIPTS
        H.SCRIPTS = d
        self.addCleanup(setattr, H, "SCRIPTS", old)
        self.assertEqual(H.run_json("echo.py", "a", 1), {"args": ["a", "1", "--json"], "isolated": True})
        p = H.run_script("echo.py", "--boom", ok=False)
        self.assertEqual(p.returncode, 3)
        with self.assertRaises(AssertionError) as cm:
            H.run_script("echo.py", "--boom")
        self.assertIn("boom", str(cm.exception))

    def test_run_tool_picks_interpreter_by_extension(self):
        p = H.run_tool("test.sh", "bogus", ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("usage", p.stderr)

    def test_test_sh_core_runs_one_file(self):
        p = H.run_tool("test.sh", "core", "-p", "test_repo_hygiene.py", ok=False)
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        self.assertIn("OK", p.stderr)


if __name__ == "__main__":
    unittest.main()
