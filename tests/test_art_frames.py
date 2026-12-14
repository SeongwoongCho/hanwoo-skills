"""art_kit.py: textrows, artbox, stroke on synthetic frames with planted coordinates."""
import os
import shutil
import tempfile
import unittest

from tests import helpers as H

NEEDS = "needs numpy (run tools/test.sh full)"

# Planted layout per canvas. All boxes are (x, y, w, h) in canvas px, on even coordinates.
LAYOUTS = {
    "portrait": {
        "size": (270, 480),
        "chip": (40, 30, 190, 40), "chip_glyphs": [(60, 40, 40, 20), (110, 40, 40, 20), (160, 40, 40, 20)],
        "art_a": (70, 120, 120, 100), "outline": 6,          # outlined box, shown for t < 3
        "art_b": (80, 130, 110, 60),                         # plain box, shown for t >= 3
        "art_band": (0, 100, 270, 140), "stroke_roi": (60, 110, 140, 120),
        "caption_rows": [[(60, 340, 20, 20), (90, 340, 20, 20), (120, 340, 20, 20), (150, 340, 20, 20), (180, 340, 30, 20)],
                         [(80, 370, 20, 20), (110, 370, 20, 20), (140, 370, 50, 20)]],
        "caption_roi": (0, 320, 270, 100),
    },
    "landscape": {
        "size": (480, 270),
        "chip": (20, 10, 200, 40), "chip_glyphs": [(40, 20, 40, 20), (90, 20, 40, 20), (140, 20, 60, 20)],
        "art_a": (270, 20, 110, 120), "outline": 4,
        "art_b": (250, 40, 100, 60),
        "art_band": (230, 10, 250, 150), "stroke_roi": (260, 10, 130, 140),
        "caption_rows": [[(100, 190, 30, 24), (140, 190, 30, 24), (180, 190, 30, 24), (220, 190, 160, 24)],
                         [(130, 226, 30, 24), (170, 226, 180, 24)]],
        "caption_roi": (0, 180, 480, 90),
    },
    "square": {
        "size": (270, 270),
        "chip": (40, 10, 190, 30), "chip_glyphs": [(60, 15, 40, 20), (110, 15, 40, 20), (160, 15, 40, 20)],
        "art_a": (70, 60, 120, 90), "outline": 6,
        "art_b": (80, 70, 110, 50),
        "art_band": (0, 50, 270, 110), "stroke_roi": (60, 50, 140, 110),
        "caption_rows": [[(60, 190, 20, 20), (90, 190, 20, 20), (120, 190, 50, 20)],
                         [(80, 220, 20, 20), (110, 220, 40, 20)]],
        "caption_roi": (0, 180, 270, 80),
    },
}
FILL = (0xF0, 0xC0, 0x40)        # fill colour of art_a


def box(b, color, extra=""):
    return "drawbox=x=%d:y=%d:w=%d:h=%d:color=%s:t=fill%s" % (b[0], b[1], b[2], b[3], color, extra)


def make_page(path, layout, seconds=6):
    """Light vertical gradient + dark chip with light glyphs + art box (A then B) + two rows of dark glyph boxes."""
    w, h = layout["size"]
    ax, ay, aw, ah = layout["art_a"]
    t = layout["outline"]
    early, late = ":enable='lt(t,3)'", ":enable='gte(t,3)'"
    chain = ["color=c=white:s=%dx%d:r=30" % (w, h), "format=yuv420p", "geq=lum='225-25*Y/H':cb=128:cr=128",
             box(layout["chip"], "0x4A4949")]
    chain += [box(g, "0xFFFFFF") for g in layout["chip_glyphs"]]
    chain += [box((ax, ay, aw, ah), "0x202020", early),
              box((ax + t, ay + t, aw - 2 * t, ah - 2 * t), "0x%02X%02X%02X" % FILL, early),
              box(layout["art_b"], "0x707070", late)]
    chain += [box(g, "0x101010") for row in layout["caption_rows"] for g in row]
    H.lavfi_video(path, ",".join(chain), seconds, fps=30)


def roi(b):
    return "%d:%d:%d:%d" % b


class CliTest(unittest.TestCase):
    def test_help_lists_commands_without_numpy(self):
        r = H.run_script_blocking("art_kit.py", ["numpy"], "--help")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("textrows", r.stdout)

    def test_missing_numpy_is_explained(self):
        r = H.run_script_blocking("art_kit.py", ["numpy"], "textrows", "x.mp4", "--at", "1")
        self.assertEqual(r.returncode, 2)
        self.assertTrue(r.stderr.startswith("error: needs numpy."), r.stderr)
        self.assertIn("uv run -q --no-project --with numpy python -I art_kit.py textrows", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_no_command_is_an_error(self):
        r = H.run_script("art_kit.py", ok=False)
        self.assertEqual(r.returncode, 2)

    @unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
    def test_missing_file_is_an_error(self):
        r = H.run_script("art_kit.py", "textrows", "no-such.mp4", "--at", "1", ok=False)
        self.assertEqual(r.returncode, 2)
        self.assertTrue(r.stderr.startswith("error: "), r.stderr)


PAGES = {}                       # canvas name -> video path, made once per module


def setUpModule():
    if not H.HAVE_NUMPY:
        return
    d = tempfile.mkdtemp(prefix="vm-art-")
    unittest.addModuleCleanup(shutil.rmtree, d, True)
    for name, layout in LAYOUTS.items():
        PAGES[name] = os.path.join(d, name + ".mp4")
        make_page(PAGES[name], layout)


class PageCase(unittest.TestCase):
    def near(self, got, want, tol=1, msg=""):
        self.assertLessEqual(abs(got - want), tol, "%s: got %s, want %s +-%s" % (msg, got, want, tol))


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class TextrowsTest(PageCase):
    def test_textrows_dark_rows(self):
        for name, layout in LAYOUTS.items():
            with self.subTest(canvas=name):
                d = H.run_json("art_kit.py", "textrows", PAGES[name], "--at", "1", "4",
                               "--roi", roi(layout["caption_roi"]))
                w, h = layout["size"]
                self.assertEqual(d["measurer"]["name"], "video-measure")
                self.assertEqual(d["canvas"], {"width": w, "height": h, "fps": 30.0})
                rows = layout["caption_rows"]
                x0 = min(g[0] for row in rows for g in row)
                x1 = max(g[0] + g[2] - 1 for row in rows for g in row)
                self.assertEqual(len(d["frames"]), 2)
                for f in d["frames"]:
                    self.assertEqual(len(f["bands"]), len(rows))
                    for band, row in zip(f["bands"], rows):
                        self.near(band[0], row[0][1], msg="band top")
                        self.near(band[1], row[0][1] + row[0][3] - 1, msg="band bottom")
                    self.near(f["x"][0], x0, msg="x0")
                    self.near(f["x"][1], x1, msg="x1")
                    self.near(f["width"], x1 - x0 + 1, 2, "width")
                    self.near(f["center_x"], (x0 + x1) / 2.0, msg="centre")
                self.near(d["summary"]["max_width"], x1 - x0 + 1, 2, "max width")
                self.near(d["summary"]["line_pitch"], rows[1][0][1] - rows[0][0][1], msg="pitch")
                self.near(d["summary"]["glyph_h"], rows[0][0][3], msg="glyph height")

    def test_textrows_light_text_and_output_file(self):
        layout = LAYOUTS["portrait"]
        cx, cy, cw, ch = layout["chip"]
        inner = (cx + 2, cy + 2, cw - 4, ch - 4)
        out = os.path.join(H.tmp(self), "chip.json")
        H.run_script("art_kit.py", "textrows", PAGES["portrait"], "--at", "2",
                     "--roi", roi(inner), "--ink-min", "200", "-o", out)
        d = H.read_json(out)
        g = layout["chip_glyphs"]
        f = d["frames"][0]
        self.assertEqual(len(f["bands"]), 1)
        self.near(f["bands"][0][0], g[0][1], msg="glyph top")
        self.near(f["bands"][0][1], g[0][1] + g[0][3] - 1, msg="glyph bottom")
        self.near(f["x"][0], g[0][0], msg="x0")
        self.near(f["x"][1], g[-1][0] + g[-1][2] - 1, msg="x1")
        self.assertIsNone(d["summary"]["line_pitch"])

    def test_textrows_ink_options_exclude_each_other(self):
        r = H.run_script("art_kit.py", "textrows", PAGES["portrait"], "--at", "1",
                         "--ink-max", "90", "--ink-min", "200", ok=False)
        self.assertEqual(r.returncode, 2)


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class ArtboxTest(PageCase):
    def test_artbox_two_times(self):
        for name, layout in LAYOUTS.items():
            with self.subTest(canvas=name):
                d = H.run_json("art_kit.py", "artbox", PAGES[name], "--at", "1", "4.5",
                               "--roi", roi(layout["art_band"]))
                for f, b in zip(d["frames"], (layout["art_a"], layout["art_b"])):
                    self.near(f["x0"], b[0], msg="x0")
                    self.near(f["x1"], b[0] + b[2] - 1, msg="x1")
                    self.near(f["y0"], b[1], msg="y0")
                    self.near(f["y1"], b[1] + b[3] - 1, msg="y1")
                    self.near(f["w"], b[2], 2, "w")
                    self.near(f["h"], b[3], 2, "h")
                    self.near(f["cx"], b[0] + (b[2] - 1) / 2.0, msg="cx")
                ws = sorted((layout["art_a"][2], layout["art_b"][2]))
                hs = sorted((layout["art_a"][3], layout["art_b"][3]))
                for got, want in zip(d["summary"]["w_range"] + d["summary"]["h_range"], ws + hs):
                    self.near(got, want, 2, "range")

    def test_artbox_empty_region(self):
        d = H.run_json("art_kit.py", "artbox", PAGES["portrait"], "--at", "1", "--roi", "0:240:270:60")
        self.assertIsNone(d["frames"][0]["w"])
        self.assertIsNone(d["summary"]["w_range"])


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class StrokeTest(PageCase):
    def test_stroke_width_and_fill(self):
        for name, layout in LAYOUTS.items():
            with self.subTest(canvas=name):
                d = H.run_json("art_kit.py", "stroke", PAGES[name], "--at", "1",
                               "--roi", roi(layout["stroke_roi"]))
                t = layout["outline"]
                ax, ay, aw, ah = layout["art_a"]
                self.near(d["run_median"], t, msg="median run")
                self.near(d["run_mode"], t, msg="mode run")
                self.near(d["run_q25"], t, msg="q25")
                self.near(d["run_q75"], t, msg="q75")
                self.near(d["samples"], 2 * (ah - 2 * t), 8, "runs: two per row of the box")
                sr = layout["stroke_roi"]
                fill_share = float((aw - 2 * t) * (ah - 2 * t)) / (sr[2] * sr[3])
                top = d["colors"][0]
                rgb = tuple(int(top["hex"][i:i + 2], 16) for i in (1, 3, 5))
                for got, want in zip(rgb, FILL):
                    self.near(got, want, 6, "fill colour channel of %s" % top["hex"])
                self.near(top["share"], fill_share, 0.03, "fill share")
                self.assertLessEqual(len(d["colors"]), 8)


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class UnmeasuredTest(PageCase):
    """Frames the method cannot read are reported as unmeasured (null values, exit code 0), never as wrong numbers."""

    def clip(self, source):
        path = os.path.join(H.tmp(self), "c.mp4")
        H.lavfi_video(path, source, 3, fps=30)
        return path

    def test_artbox_uneven_background(self):
        path = self.clip("color=c=white:s=270x480:r=30,format=yuv420p,geq=lum='30+190*X/W':cb=128:cr=128")
        d = H.run_json("art_kit.py", "artbox", path, "--at", "1", "--roi", "0:100:270:140")
        self.assertIn("unmeasured", d)
        self.assertIsNone(d["frames"][0]["w"])
        self.assertIsNone(d["summary"]["w_range"])
        r = H.run_script("art_kit.py", "artbox", path, "--at", "1", "--roi", "0:100:270:140")
        self.assertIn("unmeasured:", r.stdout)

    def test_artbox_normal_page_has_no_unmeasured_key(self):
        layout = LAYOUTS["portrait"]
        d = H.run_json("art_kit.py", "artbox", PAGES["portrait"], "--at", "1", "--roi", roi(layout["art_band"]))
        self.assertNotIn("unmeasured", d)

    def test_textrows_dark_background(self):
        path = self.clip("color=c=0x202020:s=270x480:r=30,format=yuv420p")
        d = H.run_json("art_kit.py", "textrows", path, "--at", "1", "--roi", "0:320:270:100")
        self.assertIn("unmeasured", d)
        self.assertIsNone(d["frames"][0]["bands"])
        self.assertIsNone(d["summary"]["max_width"])
        r = H.run_script("art_kit.py", "textrows", path, "--at", "1", "--roi", "0:320:270:100")
        self.assertIn("unmeasured:", r.stdout)

    def test_textrows_normal_page_has_no_unmeasured_key(self):
        layout = LAYOUTS["portrait"]
        d = H.run_json("art_kit.py", "textrows", PAGES["portrait"], "--at", "1", "--roi", roi(layout["caption_roi"]))
        self.assertNotIn("unmeasured", d)

    def test_stroke_roi_narrower_than_max_run(self):
        layout = LAYOUTS["portrait"]
        ax, ay, aw, ah = layout["art_a"]
        # a 30 px wide slice of the top outline: every dark row is the full roi width
        d = H.run_json("art_kit.py", "stroke", PAGES["portrait"], "--at", "1", "--roi", "%d:%d:30:6" % (ax + 40, ay))
        self.assertIn("unmeasured", d)
        self.assertIsNone(d["run_median"])
        self.assertEqual(d["samples"], 0)

    def test_stroke_normal_page_has_no_unmeasured_key(self):
        layout = LAYOUTS["portrait"]
        d = H.run_json("art_kit.py", "stroke", PAGES["portrait"], "--at", "1", "--roi", roi(layout["stroke_roi"]))
        self.assertNotIn("unmeasured", d)

    def test_negative_time_is_refused(self):
        for args in (("textrows", "--at", "-3", "--roi", "0:320:270:100"),
                     ("artbox", "--at=-3", "--roi", "0:100:270:140"),
                     ("stroke", "--at=-3", "--roi", "60:110:140:120")):
            with self.subTest(cmd=args[0]):
                argv = [args[0], PAGES["portrait"]] + list(args[1:])
                if args[1] == "--at" and args[2] == "-3":
                    argv = [args[0], PAGES["portrait"], "--at=-3"] + list(args[3:])
                r = H.run_script("art_kit.py", *argv, ok=False)
                self.assertEqual(r.returncode, 2)
                self.assertIn("--at must be 0 or more", r.stderr)


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class ClippedTest(PageCase):
    """Values that touch the roi edge are kept but flagged: they may be cut off by the roi."""

    def clip(self, source):
        path = os.path.join(H.tmp(self), "c.mp4")
        H.lavfi_video(path, source, 3, fps=30)
        return path

    def test_textrows_band_touching_roi_edge_is_clipped(self):
        path = self.clip("color=c=0x202020:s=270x480:r=30,format=yuv420p,"
                         "drawbox=x=60:y=340:w=40:h=20:color=white:t=fill")
        out = os.path.join(H.tmp(self), "o.json")
        d = H.run_json("art_kit.py", "textrows", path, "--at", "1", "--roi", "0:340:270:20", "--ink-min", "200")
        self.assertEqual(d["frames"][0]["bands"], [[340, 359]])
        self.assertTrue(d["frames"][0]["clipped"])
        self.assertTrue(d["summary"]["clipped"])
        r = H.run_script("art_kit.py", "textrows", path, "--at", "1", "--roi", "0:340:270:20", "--ink-min", "200")
        self.assertIn("roi", [l for l in r.stdout.splitlines() if l.startswith("clipped:")][0])

    def test_textrows_loose_roi_has_no_clipped_key(self):
        layout = LAYOUTS["portrait"]
        d = H.run_json("art_kit.py", "textrows", PAGES["portrait"], "--at", "1", "--roi", roi(layout["caption_roi"]))
        for f in d["frames"]:
            self.assertNotIn("clipped", f)
        self.assertFalse(d["summary"]["clipped"])
        r = H.run_script("art_kit.py", "textrows", PAGES["portrait"], "--at", "1", "--roi", roi(layout["caption_roi"]))
        self.assertNotIn("clipped", r.stdout)

    def test_artbox_noise_below_gives_clipped_sides(self):
        path = self.clip("color=c=gray:s=270x480:r=30,format=yuv420p,"
                         "geq=lum='if(gt(Y,380),random(1)*255,128)':cb=128:cr=128")
        d = H.run_json("art_kit.py", "artbox", path, "--at", "1", "--roi", "0:300:270:140")
        self.assertNotIn("unmeasured", d)
        self.assertEqual(sorted(d["frames"][0]["clipped_sides"]), ["bottom", "left", "right"])
        self.assertTrue(d["summary"]["clipped"])
        r = H.run_script("art_kit.py", "artbox", path, "--at", "1", "--roi", "0:300:270:140")
        self.assertTrue(any(l.startswith("clipped:") for l in r.stdout.splitlines()), r.stdout)

    def test_artbox_inside_roi_has_no_clipped_key(self):
        layout = LAYOUTS["portrait"]
        d = H.run_json("art_kit.py", "artbox", PAGES["portrait"], "--at", "1", "--roi", roi(layout["art_band"]))
        self.assertNotIn("clipped_sides", d["frames"][0])
        self.assertFalse(d["summary"]["clipped"])
