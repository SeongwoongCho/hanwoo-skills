import contextlib
import importlib.util
import io
import json
import os
import sys
import types
import unittest

from tests import helpers as H


def load_common():
    spec = importlib.util.spec_from_file_location("vm_common", os.path.join(H.SCRIPTS, "vm_common.py"))
    mod = importlib.util.module_from_spec(spec)
    keep = sys.dont_write_bytecode
    sys.dont_write_bytecode = True          # no __pycache__ inside the skill folder
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = keep
    return mod


C = load_common()


class Dies(unittest.TestCase):
    def assert_dies(self, fn, *args, needle="", **kw):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as cm:
            fn(*args, **kw)
        self.assertEqual(cm.exception.code, 2)
        self.assertTrue(err.getvalue().startswith("error: "), err.getvalue())
        self.assertIn(needle, err.getvalue())


class Basics(Dies):
    def test_version_and_measurer(self):
        with open(os.path.join(H.SKILL, "VERSION"), encoding="utf-8") as f:
            version = f.read().strip()
        self.assertEqual(C.VERSION, version)
        self.assertEqual(C.measurer_stamp(), {"name": "video-measure", "version": version})
        self.assertIsNot(C.measurer_stamp(), C.MEASURER)

    def test_standard_library_only(self):
        with open(os.path.join(H.SCRIPTS, "vm_common.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn("import numpy", src)

    def test_die_and_run(self):
        self.assert_dies(C.die, "boom", needle="boom")
        out, _ = C.run(["ffmpeg", "-version"])
        self.assertIn("ffmpeg version", out)
        self.assert_dies(C.run, ["ffmpeg", "-v", "error", "-i", "/nonexistent/x.mp4", "-f", "null", "-"],
                         needle="command failed")
        self.assert_dies(C.run, ["no-such-tool-xyz"], needle="not found")

    def test_need_package(self):
        self.assertIs(C.need_package("json"), json)
        self.assert_dies(C.need_package, "no_such_module_xyz", "some-package",
                         needle="needs some-package. Run: uv run -q --no-project --with some-package python -I")

    def test_write_json_and_emit(self):
        d = H.tmp(self)
        p = os.path.join(d, "sub", "r.json")
        result = {"measurer": C.measurer_stamp(), "값": 1}
        for args, expect_json in ((types.SimpleNamespace(out=p, json=False), False),
                                  (types.SimpleNamespace(out=None, json=True), True)):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                C.emit(result, args, ["line one", "line two"])
            if expect_json:
                self.assertEqual(json.loads(buf.getvalue()), result)
            else:
                self.assertEqual(buf.getvalue(), "line one\nline two\n")
                self.assertEqual(H.read_json(p), result)

    def test_parse_roi(self):
        self.assertEqual(C.parse_roi("10:20:31:41"), (10, 20, 31, 41))
        self.assertEqual(C.parse_roi("10%:50%:80%:25%", 200, 400), (20, 200, 160, 100))
        self.assert_dies(C.parse_roi, "1:2:3", needle="x:y:w:h")
        self.assert_dies(C.parse_roi, "0:0:300:10", 200, 400, needle="leaves the frame")
        self.assert_dies(C.parse_roi, "10%:0:10:10", needle="a % region needs the frame size")


class Words(Dies):
    def put(self, obj):
        p = os.path.join(H.tmp(self), "w.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        return p

    def test_four_shapes_give_the_same_list(self):
        want = [{"word": "가", "start": 0.1, "end": 0.4}, {"word": "나", "start": 0.5, "end": 0.9}]
        shapes = [want,
                  {"words": want},
                  {"segments": [{"words": want[:1]}, {"words": want[1:]}]},
                  [{"w": "가", "s": 0.1, "e": 0.4}, {"w": "나", "s": 0.5, "e": 0.9}]]
        for shape in shapes:
            self.assertEqual(C.load_words(self.put(shape)), want)

    def test_sorts_and_drops_items_without_a_start(self):
        got = C.load_words(self.put([{"word": "b", "start": 2.0}, {"word": "x"}, {"word": " a ", "start": 1, "end": 1.5}]))
        self.assertEqual(got, [{"word": "a", "start": 1.0, "end": 1.5}, {"word": "b", "start": 2.0, "end": 2.0}])

    def test_unusable_files_die(self):
        self.assert_dies(C.load_words, self.put({"text": "no words"}), needle="no word list")
        self.assert_dies(C.load_words, self.put([{"word": "x"}]), needle="no word with a start time")
        self.assert_dies(C.load_words, os.path.join(H.tmp(self), "missing.json"), needle="cannot read")


class Media(Dies):
    @classmethod
    def setUpClass(cls):
        cls.d = H.class_tmp(cls)
        cls.clip = os.path.join(cls.d, "two.mkv")
        # 1 s of dark gray then 1 s of white, with a 440 Hz tone
        H.solid_scenes(cls.clip, [(1, "0x202020"), (1, "white")], size=(64, 48), audio="sine=f=440:r=48000")

    def test_probe_and_canvas(self):
        info = C.probe(self.clip)
        self.assertEqual((info["width"], info["height"], info["fps"], info["frames"]), (64, 48, 30.0, 60))
        self.assertTrue(info["has_video"] and info["has_audio"])
        self.assertEqual(info["acodec"], "pcm_s16le")
        self.assertAlmostEqual(info["duration"], 2.0, places=1)
        self.assertEqual(C.canvas(info), {"width": 64, "height": 48, "fps": 30.0})
        self.assertEqual(C.canvas(info, fps=10)["fps"], 10)
        self.assert_dies(C.probe, os.path.join(self.d, "missing.mp4"), needle="no such file")

    def test_read_gray_frame(self):
        w, h, dark = C.read_gray_frame(self.clip, 0.5)
        self.assertEqual((w, h, len(dark)), (64, 48, 64 * 48))
        self.assertLess(max(dark), 60)
        w, h, white = C.read_gray_frame(self.clip, 1.5, roi=(3, 5, 11, 7))
        self.assertEqual((w, h, len(white)), (11, 7, 77))
        self.assertGreater(min(white), 200)
        w, h, small = C.read_gray_frame(self.clip, 1.5, size=(8, 6))
        self.assertEqual((w, h, len(small)), (8, 6, 48))

    def test_read_rgb_frame(self):
        w, h, data = C.read_rgb_frame(self.clip, 1.5, roi=(0, 0, 4, 2))
        self.assertEqual((w, h, len(data)), (4, 2, 24))
        self.assertGreater(min(data), 200)

    def test_read_gray_frames_picks_frames_at_the_rate(self):
        w, h, frames = C.read_gray_frames(self.clip, 5, size=(8, 6))
        self.assertEqual((w, h), (8, 6))
        self.assertEqual(len(frames), 10)
        self.assertTrue(all(len(f) == 48 for f in frames))
        self.assertLess(max(frames[2]), 60)       # 0.4 s: dark
        self.assertGreater(min(frames[7]), 200)   # 1.4 s: white

    def test_read_audio_bytes(self):
        raw = C.read_audio_bytes(self.clip, sr=16000)
        self.assertAlmostEqual(len(raw) / 2 / 16000.0, 2.0, delta=0.05)
        part = C.read_audio_bytes(self.clip, sr=8000, start=0.5, duration=1.0)
        self.assertAlmostEqual(len(part) / 2 / 8000.0, 1.0, delta=0.05)
        silent = os.path.join(self.d, "silent.mp4")
        H.solid_scenes(silent, [(1, "gray")], size=(64, 48))
        self.assert_dies(C.read_audio_bytes, silent, needle="no audio stream")


if __name__ == "__main__":
    unittest.main()
