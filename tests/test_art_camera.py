"""art_kit.py camera: a textured still that ffmpeg pans, zooms, rotates or holds; cuts; a flat drawing."""
import contextlib
import importlib.util
import io
import json
import math
import os
import sys
import unittest
from unittest import mock

from tests import helpers as H

NEEDS = "needs numpy (run tools/test.sh full)"
CANVASES = {"portrait": (270, 480), "landscape": (480, 270)}
HOLD = "loop=loop=-1:size=1:start=0,setpts=N/(30*TB)"        # repeat one frame forever, 30 fps timestamps
PAN_PX_PER_S = 30.0         # 1 px per frame at 30 fps, so the planted speed has no rounding error
ZOOM_PER_S = 1.05           # scale factor per second: +5 %/s
ROTATE_DEG_PER_S = 6.0      # clockwise on screen


def still(w, h):
    """One frame of the Mandelbrot set: texture everywhere, no flat bars, no fine lines that alias when rotated."""
    return "mandelbrot=s=%dx%d:r=30,trim=end_frame=1" % (w, h)


def camera_source(kind, w, h, seconds, sign=1):
    """lavfi graph for a w x h, 30 fps clip with one planted whole-frame motion. sign=-1 reverses it."""
    if kind == "static":
        return "%s,%s,crop=%d:%d:x=200:y=200" % (still(w + 400, h + 400), HOLD, w, h)
    if kind == "pan":       # the crop window slides right, so the content slides left (sign=1)
        x = "40+%g*t" % PAN_PX_PER_S if sign > 0 else "360-%g*t" % PAN_PX_PER_S
        return "%s,%s,crop=%d:%d:x='%s':y=200" % (still(w + 400, h + 400), HOLD, w, h, x)
    if kind == "tilt":      # the crop window slides down, so the content slides up (sign=1)
        y = "40+%g*t" % PAN_PX_PER_S if sign > 0 else "360-%g*t" % PAN_PX_PER_S
        return "%s,%s,crop=%d:%d:x=200:y='%s'" % (still(w + 400, h + 400), HOLD, w, h, y)
    if kind == "zoom":      # zoompan cannot go below zoom 1, so zooming out starts at 1.3
        z = "pow(%g,on/30)" % ZOOM_PER_S if sign > 0 else "1.3*pow(%g,on/30)" % (2.0 - ZOOM_PER_S)
        return ("%s,zoompan=z='%s':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=%d:s=%dx%d:fps=30"
                % (still(4 * w, 4 * h), z, int(round(seconds * 30)), w, h))
    if kind == "rotate":
        side = int(math.hypot(w, h)) // 2 * 2 + 40          # big enough that no corner of the output is empty
        return "%s,%s,rotate=a='%g*PI/180*t':ow=%d:oh=%d" % (still(side, side), HOLD, sign * ROTATE_DEG_PER_S, w, h)
    raise ValueError(kind)


def make_clip(case, kind, w, h, seconds=4, sign=1):
    path = os.path.join(H.tmp(case), "%s.mp4" % kind)
    H.lavfi_video(path, camera_source(kind, w, h, seconds, sign), seconds, fps=30)
    return path


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class CameraTest(unittest.TestCase):
    def within(self, got, want, rel=0.25, msg=""):
        self.assertLessEqual(abs(got - want), rel * abs(want), "%s: got %s, want %s +-%d%%" % (msg, got, want, rel * 100))

    def one_shot(self, d):
        self.assertEqual(len(d["shots"]), 1)
        s = d["shots"][0]
        self.assertGreaterEqual(s["confidence"], 0.4, s)
        return s

    def test_kind_and_size_on_both_canvases(self):
        for name, (w, h) in CANVASES.items():
            with self.subTest(canvas=name, kind="static"):
                d = H.run_json("art_kit.py", "camera", make_clip(self, "static", w, h))
                self.assertEqual(d["measurer"]["name"], "video-measure")
                self.assertEqual(d["canvas"], {"width": w, "height": h, "fps": 5.0})
                s = self.one_shot(d)
                self.assertEqual(s["kind"], "static")
                self.assertLessEqual(s["moving_share"], 0.05)
                self.assertEqual(d["summary"]["kinds"], {"static": 1.0})
                self.assertEqual(d["summary"]["unknown_shots"], 0)
            with self.subTest(canvas=name, kind="pan"):
                s = self.one_shot(H.run_json("art_kit.py", "camera", make_clip(self, "pan", w, h)))
                self.assertEqual(s["kind"], "pan")
                self.within(s["pan"]["dx_per_s"], -PAN_PX_PER_S / w, msg="pan dx (widths/s)")
                self.assertLess(abs(s["pan"]["dy_per_s"]), 0.01)
                self.assertGreaterEqual(s["moving_share"], 0.9)
            with self.subTest(canvas=name, kind="zoom"):
                s = self.one_shot(H.run_json("art_kit.py", "camera", make_clip(self, "zoom", w, h)))
                self.assertEqual(s["kind"], "zoom")
                self.within(s["zoom_pct_per_s"], (ZOOM_PER_S - 1.0) * 100.0, msg="zoom %/s")
            with self.subTest(canvas=name, kind="rotate"):
                s = self.one_shot(H.run_json("art_kit.py", "camera", make_clip(self, "rotate", w, h)))
                self.assertEqual(s["kind"], "rotate")
                self.within(s["rotate_deg_per_s"], ROTATE_DEG_PER_S, msg="rotate deg/s")

    def test_signs(self):
        w, h = CANVASES["portrait"]
        s = self.one_shot(H.run_json("art_kit.py", "camera", make_clip(self, "pan", w, h, sign=-1)))
        self.within(s["pan"]["dx_per_s"], PAN_PX_PER_S / w, msg="content moving right is +x")
        s = self.one_shot(H.run_json("art_kit.py", "camera", make_clip(self, "tilt", w, h, sign=-1)))
        self.within(s["pan"]["dy_per_s"], PAN_PX_PER_S / w, msg="content moving down is +y, in frame widths")
        s = self.one_shot(H.run_json("art_kit.py", "camera", make_clip(self, "zoom", w, h, sign=-1)))
        self.assertEqual(s["kind"], "zoom")
        self.within(s["zoom_pct_per_s"], -(ZOOM_PER_S - 1.0) * 100.0, msg="zooming out is negative")
        s = self.one_shot(H.run_json("art_kit.py", "camera", make_clip(self, "rotate", w, h, sign=-1)))
        self.within(s["rotate_deg_per_s"], -ROTATE_DEG_PER_S, msg="counter-clockwise is negative")

    def test_cuts_split_the_video_into_shots(self):
        w, h = CANVASES["portrait"]
        d = H.tmp(self)
        video = os.path.join(d, "three-shots.mp4")
        # 0-2 s pan left, jump, 2-4 s hold, jump, 4-6 s the content slides up
        x = "if(lt(t,2),40+30*t,if(lt(t,4),300,120))"
        y = "if(lt(t,4),200,40+30*(t-4))"
        H.lavfi_video(video, "%s,%s,crop=%d:%d:x='%s':y='%s'" % (still(w + 400, h + 400), HOLD, w, h, x, y), 6, fps=30)
        with open(os.path.join(d, "measure.json"), "w", encoding="utf-8") as f:
            json.dump({"scan": {"cuts": [{"t": 2.0}, {"t": 4.0}]}}, f)
        for how in (["--cuts", "2,4"], ["--measure", os.path.join(d, "measure.json")], ["--measure", d]):
            with self.subTest(how=how[0] + " " + os.path.basename(how[1])):
                r = H.run_json("art_kit.py", "camera", video, *how)
                self.assertEqual([s["kind"] for s in r["shots"]], ["pan", "static", "pan"])
                self.assertEqual([(s["start"], s["end"]) for s in r["shots"]], [(0.0, 2.0), (2.0, 4.0), (4.0, 6.0)])
                self.within(r["shots"][0]["pan"]["dx_per_s"], -PAN_PX_PER_S / w, msg="shot 0 dx")
                self.within(r["shots"][2]["pan"]["dy_per_s"], -PAN_PX_PER_S / w, msg="shot 2 dy")
                self.assertAlmostEqual(r["summary"]["kinds"]["pan"], 0.667, places=2)
                self.assertAlmostEqual(r["summary"]["kinds"]["static"], 0.333, places=2)
                self.assertAlmostEqual(r["summary"]["moving_share"], 0.667, delta=0.05)
        whole = H.run_json("art_kit.py", "camera", video)           # no cuts: the whole video is one shot
        self.assertEqual(len(whole["shots"]), 1)
        self.assertAlmostEqual(whole["shots"][0]["moving_share"], 0.667, delta=0.1)

    def test_flat_drawing_is_unknown(self):
        video = os.path.join(H.tmp(self), "flat.mp4")
        chain = ["color=c=0xE8E8E8:s=270x480:r=30", "drawbox=x=60:y=160:w=100:h=80:color=0x3070C0:t=fill",
                 "drawbox=x=40:y=320:w=180:h=20:color=0x202020:t=fill", "drawbox=x=120:y=60:w=60:h=60:color=0xC04040:t=fill"]
        H.lavfi_video(video, ",".join(chain), 3, fps=30)
        d = H.run_json("art_kit.py", "camera", video)
        s = d["shots"][0]
        self.assertEqual(s["kind"], "unknown")
        self.assertIsNone(s["pan"]["dx_per_s"])
        self.assertIsNone(s["moving_share"])
        self.assertEqual(d["summary"]["unknown_shots"], 1)
        self.assertEqual(d["summary"]["kinds"], {"unknown": 1.0})
        self.assertIsNone(d["summary"]["moving_share"])
        text = H.run_script("art_kit.py", "camera", video).stdout
        self.assertIn("by hand", text)

    def test_bad_options(self):
        r = H.run_script("art_kit.py", "camera", "nope.mp4", ok=False)
        self.assertEqual(r.returncode, 2)


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class CameraUnmeasuredTest(unittest.TestCase):
    """What camera cannot measure is said, not guessed: unmeasured reasons, jumps, bad cut times."""

    def test_jump_cuts_inside_a_shot_are_not_a_pan(self):
        w, h = CANVASES["portrait"]
        video = os.path.join(H.tmp(self), "jumps.mp4")
        # a still shot with three hard cuts that each jump the picture 30 px, all the same way, and no --cuts
        H.lavfi_video(video, "%s,%s,crop=%d:%d:x='200+30*floor(t)':y=200" % (still(w + 400, h + 400), HOLD, w, h), 4, fps=30)
        d = H.run_json("art_kit.py", "camera", video)
        s = d["shots"][0]
        self.assertEqual(s["kind"], "static", s)
        self.assertEqual(s["jumps"], 3)
        self.assertEqual(s["moving_share"], 0.0)
        self.assertIn("suspect", s)
        text = H.run_script("art_kit.py", "camera", video).stdout
        self.assertIn("jump", text)
        self.assertIn("one shot", text)        # the "no cuts given" note comes with the jumps
        cut = H.run_json("art_kit.py", "camera", video, "--cuts", "1,2,3")   # given the cuts, nothing is suspect
        self.assertEqual([s["kind"] for s in cut["shots"]], ["static"] * 4)
        self.assertEqual([s["jumps"] for s in cut["shots"]], [0] * 4)
        self.assertNotIn("suspect", cut["shots"][0])

    def test_dark_and_too_short_videos_say_why(self):
        d = H.tmp(self)
        black = os.path.join(d, "black.mp4")
        H.lavfi_video(black, "color=c=black:s=270x480:r=30", 2, fps=30)
        one = os.path.join(d, "one.mp4")
        H.lavfi_video(one, camera_source("static", 270, 480, 1), 1 / 30.0, fps=30)
        for video, reason in ((black, "texture"), (one, "no frame pair")):
            with self.subTest(video=os.path.basename(video)):
                r = H.run_json("art_kit.py", "camera", video)
                s = r["shots"][0]
                self.assertEqual(s["kind"], "unknown")
                self.assertIsNone(s["moving_share"])
                self.assertIn(reason, s["unmeasured"])
                self.assertIn("unmeasured", r)
                self.assertIsNone(r["summary"]["moving_share"])

    def test_flat_drawing_gives_a_reason(self):
        video = os.path.join(H.tmp(self), "flat.mp4")
        H.lavfi_video(video, "color=c=0xE8E8E8:s=270x480:r=30,drawbox=x=60:y=160:w=100:h=80:color=0x3070C0:t=fill", 2, fps=30)
        s = H.run_json("art_kit.py", "camera", video)["shots"][0]
        self.assertEqual(s["kind"], "unknown")
        self.assertIn("texture", s["unmeasured"])

    def test_negative_cut_times_are_refused(self):
        video = os.path.join(H.tmp(self), "still.mp4")
        H.lavfi_video(video, camera_source("static", 270, 480, 1), 1, fps=30)
        for bad in (["--cuts=-1,0.5"], ["--step", "0"], ["--grid", "2"]):
            with self.subTest(args=bad):
                r = H.run_script("art_kit.py", "camera", video, *bad, ok=False)
                self.assertEqual(r.returncode, 2)
                self.assertIn("error:", r.stderr)

    def test_unreadable_pairs_do_not_make_a_pan_jumpy(self):
        """A pair counts as a jump only when both neighbours are readable and still; unreadable ones say nothing."""
        spec = importlib.util.spec_from_file_location("art_kit_inproc", os.path.join(H.SCRIPTS, "art_kit.py"))
        A = importlib.util.module_from_spec(spec)
        keep = sys.dont_write_bytecode
        sys.dont_write_bytecode = True          # no __pycache__ inside the skill folder
        try:
            spec.loader.exec_module(A)
        finally:
            sys.dont_write_bytecode = keep
        w, h = CANVASES["portrait"]
        video = make_clip(self, "pan", w, h)
        real = A.pair_motion

        def run(unreadable, text=False):
            calls = [0]

            def flaky(*a):
                n = calls[0]
                calls[0] += 1
                return None if unreadable(n) else real(*a)
            buf = io.StringIO()
            with mock.patch.object(A, "pair_motion", flaky), contextlib.redirect_stdout(buf):
                A.main(["camera", video] + ([] if text else ["--json"]))
            return buf.getvalue() if text else json.loads(buf.getvalue())["shots"][0]

        for label, bad in (("R R U R U", lambda n: n % 5 in (2, 4)), ("R U alternating", lambda n: n % 2 == 1)):
            with self.subTest(pattern=label):
                s = run(bad)
                self.assertEqual(s["kind"], "pan", s)
                self.assertEqual(s["jumps"], 0)
                self.assertNotIn("suspect", s)
                self.assertLessEqual(abs(s["pan"]["dx_per_s"] + PAN_PX_PER_S / w), 0.25 * PAN_PX_PER_S / w, s)
        s = run(lambda n: n % 4 != 0)                 # only one pair in four can be read
        self.assertEqual(s["kind"], "unknown")
        self.assertIn("readable", s["unmeasured"])
        self.assertNotIn("jump", s["unmeasured"])
        self.assertNotIn("note:", run(lambda n: False, text=True))    # a plain pan: no "one shot" note
