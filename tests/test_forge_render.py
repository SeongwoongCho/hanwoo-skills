"""Render harness (skills/video-forge/scripts/render.js) end to end in a real headless browser.

Runs only with VF_RENDER=1 (tools/test.sh full/heavy set it). Small canvas: 270x480@30.
"""
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RENDER = ROOT / "skills" / "video-forge" / "scripts" / "render.js"
FIX = ROOT / "tests" / "js" / "fixtures"
TL = FIX / "timeline.json"
FLAT = FIX / "spec-flat.json"
THREE = FIX / "spec-3d.json"


def frame_color(f):
    """Mirror of tests/js/fixtures/frame-color.js."""
    return ((f * 8) % 256, 255 - ((f * 8) % 256), 200 if f % 2 else 40)


def alive(pid):
    """True while pid runs (a zombie waiting to be reaped counts as gone)."""
    try:
        with open("/proc/%d/stat" % pid) as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return not os.path.isdir("/proc")


def pixel(png, x, y):
    """RGB of one pixel through ffmpeg (no imaging packages needed)."""
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(png), "-vf", "crop=1:1:%d:%d" % (x, y), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True, check=True).stdout
    return tuple(out[:3])


@unittest.skipUnless(os.environ.get("VF_RENDER") == "1", "browser tests: set VF_RENDER=1")
class RenderHarnessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="vf-render-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def render(self, *args, env=None):
        e = dict(os.environ)
        if env:
            e.update(env)
        return subprocess.run(["node", str(RENDER), *map(str, args)], capture_output=True, text=True, env=e, timeout=300)

    def job(self, spec, scene):
        return ["--spec", spec, "--timeline", TL, "--scene", FIX / scene]

    def test_still_is_not_blank(self):
        r = self.render("stills", *self.job(FLAT, "scene-flat.js"), "--at", "0.5", "--png", "--out", self.tmp / "s")
        self.assertEqual(r.returncode, 0, r.stderr)
        png = self.tmp / "s" / "t000.50.png"
        self.assertGreater(png.stat().st_size, 1500)
        colours = {pixel(png, 5, 300), pixel(png, 70, 195), pixel(png, 135, 345)}
        self.assertGreaterEqual(len(colours), 2, "still looks like a single flat colour")
        self.assertEqual(pixel(png, 5, 300), (0xF4, 0xEF, 0xE3))

    def test_video_one_second_has_30_frames(self):
        out = self.tmp / "v.mp4"
        r = self.render("video", *self.job(FLAT, "scene-flat.js"), "--from", "0", "--to", "1", "--out", out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("done 30 frames", r.stdout)
        probe = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                                "stream=nb_read_frames,width,height,r_frame_rate", "-of", "json", str(out)],
                               capture_output=True, text=True, check=True)
        s = json.loads(probe.stdout)["streams"][0]
        self.assertEqual(int(s["nb_read_frames"]), 30)
        self.assertEqual((s["width"], s["height"], s["r_frame_rate"]), (270, 480, "30/1"))

    def check_frame_colours(self, spec, scene, x, y):
        frames = self.tmp / "frames"
        r = self.render("hash", *self.job(spec, scene), "--from", "0", "--to", "1", "--out", self.tmp / "h.sha256",
                        "--frames-dir", frames)
        self.assertEqual(r.returncode, 0, r.stderr)
        for f in range(30):
            got = pixel(frames / ("f%05d.png" % f), x, y)
            want = frame_color(f)
            self.assertTrue(all(abs(a - b) <= 3 for a, b in zip(got, want)),
                            "frame %d shows %s, expected %s (capture lags setFrame?)" % (f, got, want))

    def test_capture_shows_the_frame_just_set_flat(self):
        self.check_frame_colours(FLAT, "scene-flat.js", 135, 20)

    def test_capture_shows_the_frame_just_set_3d(self):
        self.check_frame_colours(THREE, "scene-3d.js", 4, 4)

    def g3(self, spec, scene, name):
        r = self.render("g3", *self.job(spec, scene), "--from", "0", "--to", "1", "--out", self.tmp / name)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("G3 PASS", r.stdout)
        self.assertIn("frames=30 mismatched=0", r.stdout)
        return r.stdout

    def test_g3_flat(self):
        self.assertIn("family=flat2d canvas=270x480@30", self.g3(FLAT, "scene-flat.js", "g3flat"))

    def test_g3_3d(self):
        self.assertIn("family=three3d", self.g3(THREE, "scene-3d.js", "g3three"))

    def test_g3_random_and_clock(self):
        self.g3(FLAT, "scene-random.js", "g3rand")
        a = (self.tmp / "g3rand" / "run1.sha256").read_text().split("\n")
        self.assertGreater(len(set(l.split(" ")[1] for l in a if l)), 1, "random scene should change between frames")

    def test_page_error_exits_1(self):
        r = self.render("video", *self.job(FLAT, "scene-error.js"), "--out", self.tmp / "e.mp4")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("deliberate", r.stderr)

    def test_missing_module_exits_1(self):
        r = self.render("stills", *self.job(FLAT, "scene-missing.js"), "--at", "0", "--out", self.tmp / "m")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("404", r.stderr)

    def test_no_browser_exits_3_with_how_to(self):
        r = self.render("stills", *self.job(FLAT, "scene-flat.js"), "--at", "0", "--out", self.tmp / "n",
                        env={"VIDEO_FORGE_CHROMIUM": str(self.tmp / "no-such-chrome"), "VIDEO_FORGE_NO_SEARCH": "1"})
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        lines = [l for l in r.stderr.splitlines() if l.strip()]
        self.assertEqual(len(lines), 1, r.stderr)
        self.assertIn("playwright install chromium-headless-shell", lines[0])

    def test_scene_that_never_settles_times_out(self):
        r = self.render("hash", *self.job(FLAT, "scene-hang.js"), "--from", "0", "--to", "1", "--timeout", "3",
                        "--out", self.tmp / "h.sha256")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("timed out", r.stderr)
        self.assertIn("setFrame", r.stderr)

    def test_outside_url_is_blocked(self):
        r = self.render("stills", *self.job(FLAT, "scene-external.js"), "--at", "0", "--out", self.tmp / "x")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("blocked", r.stderr)
        self.assertIn("example.invalid", r.stderr)

    def test_web_animations_are_refused(self):
        r = self.render("stills", *self.job(FLAT, "scene-animate.js"), "--at", "0", "--out", self.tmp / "a")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("use setFrame(t) only", r.stderr)

    def test_g3_crypto_randomness_is_seeded(self):
        self.g3(FLAT, "scene-crypto.js", "g3crypto")

    def test_unknown_option_exits_2(self):
        r = self.render("stills", *self.job(FLAT, "scene-flat.js"), "--at", "0", "--scael", "0.5", "--out", self.tmp / "u")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("--scael", r.stderr)

    def test_browser_that_cannot_start_exits_3(self):
        fake = self.tmp / "fake-chrome"
        fake.write_text("#!/bin/sh\necho broken >&2\nexit 7\n")
        fake.chmod(0o755)
        r = self.render("stills", *self.job(FLAT, "scene-flat.js"), "--at", "0", "--out", self.tmp / "n",
                        env={"VIDEO_FORGE_CHROMIUM": str(fake), "VIDEO_FORGE_NO_SEARCH": "1"})
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("fix:", r.stderr)

    def test_term_closes_the_browser_and_its_folder(self):
        tl = self.tmp / "long.json"
        tl.write_text(json.dumps({"fps": 30, "duration": 600, "caps": [],
                                  "scenes": [{"ev": "a", "start": 0, "end": 300, "caption": "a"},
                                             {"ev": "b", "start": 300, "end": 600, "caption": "b"}]}))
        env = dict(os.environ, VIDEO_FORGE_DEBUG="1")
        p = subprocess.Popen(["node", str(RENDER), "hash", "--spec", str(FLAT), "--timeline", str(tl), "--scene",
                              str(FIX / "scene-flat.js"), "--out", str(self.tmp / "h.sha256")],
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, env=env)
        try:
            pid = folder = None
            for line in p.stderr:
                m = re.search(r"debug: browser pid=(\d+) user-data-dir=(\S+)", line)
                if m:
                    pid, folder = int(m.group(1)), m.group(2)
                    break
            self.assertIsNotNone(pid, "no debug line from render.js")
            self.assertTrue(os.path.isdir(folder))
            time.sleep(3)
            self.assertIsNone(p.poll(), "render ended before it was stopped")
            p.send_signal(signal.SIGTERM)
            rest = p.stderr.read()
            self.assertEqual(p.wait(timeout=30), 143, rest)
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            p.stderr.close()
        deadline = time.time() + 10
        while time.time() < deadline and alive(pid):
            time.sleep(0.2)
        self.assertFalse(alive(pid), "browser %d still running after TERM" % pid)
        self.assertFalse(os.path.exists(folder), "profile folder %s left behind" % folder)

    def test_bad_input_exits_2(self):
        r = self.render("stills", "--timeline", TL, "--scene", FIX / "scene-flat.js", "--at", "0", "--out", self.tmp / "b")
        self.assertEqual(r.returncode, 2, r.stderr)
        r = self.render("stills", "--legacy-runtime", FIX, "--canvas", "big", "--timeline", TL, "--scene", FIX / "scene-flat.js",
                        "--at", "0", "--out", self.tmp / "b")
        self.assertEqual(r.returncode, 2, r.stderr)


SAMPLE_VERTICAL = ROOT / "skills" / "video-forge" / "engine" / "samples" / "specs" / "flat2d-vertical.json"

SPRITE_SCENE = """import { stage } from '../runtime/stage.js';
import { rig } from '../runtime/character.js';
export async function init(THREE, renderer, tl) {
  const st = stage(tl, { chip: ['sprite', 'test'] });
  const L = {}, R = {};
  for (const ev of ['one', 'two']) R[ev] = rig(st.layer(L, ev), {});
  await Promise.all(Object.values(R).map((r) => r.ready));
  return st.mount(L, (ev) => { R[ev].pose(ev === 'one' ? 'point' : 'think'); });
}
"""


@unittest.skipUnless(os.environ.get("VF_RENDER") == "1", "browser tests: set VF_RENDER=1")
class FlatEngineInBrowserTest(unittest.TestCase):
    """flat2d engine guards and picture files, on the vertical sample spec at half size."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="vf-engine-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def render(self, *args):
        return subprocess.run(["node", str(RENDER), *map(str, args)], capture_output=True, text=True, timeout=300)

    def test_css_transform_from_a_style_rule_stops_the_render(self):
        r = self.render("stills", "--spec", SAMPLE_VERTICAL, "--timeline", TL, "--scene", FIX / "scene-css-transform.js",
                        "--at", "0.5", "--scale", "0.25", "--out", self.tmp / "c")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('scene "two"', r.stderr)
        self.assertIn("<g.slid>", r.stderr)
        self.assertIn("CSS transform", r.stderr)

    def test_a_scene_whose_first_frame_is_empty_stops_the_render(self):
        r = self.render("stills", "--spec", SAMPLE_VERTICAL, "--timeline", TL, "--scene", FIX / "scene-first-frame-empty.js",
                        "--at", "0.5", "--scale", "0.25", "--out", self.tmp / "f")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('scene "two"', r.stderr)
        self.assertIn("first frame", r.stderr)
        self.assertNotIn('scene "one"', r.stderr)

    def first_frame_warn(self, spec, scene, name):
        out = self.tmp / name
        r = self.render("stills", "--spec", spec, "--timeline", TL, "--scene", FIX / scene, "--at", "0.5",
                        "--scale", "0.25", "--out", out, "--first-frame", "warn")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("first-frame warn", r.stderr)
        self.assertTrue(any(out.glob("*.jpg")) or any(out.glob("*.png")), list(out.iterdir()))
        rec = json.loads((out / "render.json").read_text(encoding="utf-8"))
        self.assertEqual(rec["first_frame"]["mode"], "warn")
        self.assertTrue(any('scene "two"' in i for i in rec["first_frame"]["issues"]), rec)
        self.assertFalse(any('scene "one"' in i for i in rec["first_frame"]["issues"]), rec)
        self.assertIn("--first-frame", rec["argv"])

    def test_first_frame_warn_lets_the_empty_first_frame_through_and_records_it(self):
        self.first_frame_warn(SAMPLE_VERTICAL, "scene-first-frame-empty.js", "fw")

    def test_first_frame_warn_lets_the_empty_3d_first_frame_through_and_records_it(self):
        spec = ROOT / "skills" / "video-forge" / "engine" / "samples" / "specs" / "three3d-vertical.json"
        self.first_frame_warn(spec, "scene-3d-first-frame-empty.js", "fw3")

    def test_first_frame_bad_value_exits_2(self):
        r = self.render("stills", "--spec", SAMPLE_VERTICAL, "--timeline", TL, "--scene", FIX / "scene-first-frame-empty.js",
                        "--at", "0.5", "--out", self.tmp / "b", "--first-frame", "off")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("--first-frame", r.stderr)

    def test_a_3d_scene_whose_first_frame_is_empty_stops_the_render(self):
        spec = ROOT / "skills" / "video-forge" / "engine" / "samples" / "specs" / "three3d-vertical.json"
        r = self.render("stills", "--spec", spec, "--timeline", TL, "--scene", FIX / "scene-3d-first-frame-empty.js",
                        "--at", "0.5", "--scale", "0.25", "--out", self.tmp / "f3")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('scene "two"', r.stderr)
        self.assertIn("first frame", r.stderr)
        self.assertNotIn('scene "one"', r.stderr)

    def test_a_body_the_engine_does_not_have_stops_the_render(self):
        # a format body (e.g. "hardhat") that only the example episode's scene code registers: an episode
        # scene without that registration must fail the render with exit 1, not slip through as exit 0
        spec = json.loads((ROOT / "skills" / "video-forge" / "engine" / "samples" / "specs" / "three3d-vertical.json").read_text(encoding="utf-8"))
        spec.setdefault("character", {}).setdefault("knobs", {})["body"] = "hardhat"
        sp = self.tmp / "spec-hardhat.json"
        sp.write_text(json.dumps(spec), encoding="utf-8")
        r = self.render("stills", "--spec", sp, "--timeline", TL, "--scene", FIX / "scene-3d-unknown-body.js",
                        "--at", "0.5", "--scale", "0.25", "--out", self.tmp / "ub")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('unknown body "hardhat"', r.stderr)
        self.assertIn("page error", r.stderr)

    def test_l1_picture_files_and_the_base_picture_for_a_missing_pose(self):
        job = self.tmp / "job"
        job.mkdir()
        for name, colour in (("base", "red"), ("point", "blue")):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=%s:s=40x40" % colour,
                            "-frames:v", "1", str(job / (name + ".png"))], check=True)
        (job / "scene.js").write_text(SPRITE_SCENE, encoding="utf-8")
        spec = json.loads(SAMPLE_VERTICAL.read_text(encoding="utf-8"))
        spec["character"]["knobs"]["level"] = "L1"
        spec["character"].setdefault("assets", {})["sprites"] = {"base": "base.png", "point": "point.png"}
        (self.tmp / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
        r = self.render("stills", "--spec", self.tmp / "spec.json", "--timeline", TL, "--scene", job / "scene.js",
                        "--at", "0.5,1.5", "--scale", "0.5", "--png", "--out", self.tmp / "s")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # the picture sits in the middle of the art fit box: (540, 430 + 415) at full size
        one = pixel(self.tmp / "s" / "t000.50.png", 270, 422)
        two = pixel(self.tmp / "s" / "t001.50.png", 270, 422)
        self.assertTrue(one[2] > 200 and one[0] < 60, "pose point should show point.png (blue), got %s" % (one,))
        self.assertTrue(two[0] > 200 and two[2] < 60, "pose think has no picture: base.png (red), got %s" % (two,))


if __name__ == "__main__":
    unittest.main()
