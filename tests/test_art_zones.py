"""art_kit.py zones: a fixed chip, a drawing that changes, and empty bands, planted in a synthetic video."""
import os
import unittest

from tests import helpers as H

NEEDS = "needs numpy (run tools/test.sh full)"

# (x, y, w, h) in canvas px. The chip covers two thirds of the width, like a real title chip.
CASES = {
    "portrait": {                               # analysed at full size: answers within 2 px
        "size": (270, 480), "tol": 2,
        "chip": (44, 30, 182, 36), "glyphs": [(60, 40, 60, 16), (130, 40, 80, 16)],
        "art": [(60, 160, 100, 80), (100, 200, 120, 100), (40, 180, 180, 60), (90, 150, 90, 180)],
        "never": [[0, 29], [66, 149], [330, 479]],
    },
    "landscape": {                              # 960 wide: analysed at half size, edges sharpened: within 4 px
        "size": (960, 540), "tol": 4,
        "chip": (101, 31, 643, 57), "glyphs": [(131, 43, 201, 31), (371, 43, 301, 31)],
        "art": [(201, 151, 301, 121), (401, 201, 351, 181), (121, 181, 701, 91), (351, 141, 201, 260)],
        "never": [[0, 30], [88, 140], [401, 539]],
    },
}
ART_COLORS = ["0x3070C0", "0xC04040", "0x40A060", "0x808020"]


def make_zones_video(path, case, seconds=8, fps=10):
    """Graded background, a chip that never changes, and a drawing that is replaced every 2 seconds."""
    w, h = case["size"]
    chain = ["color=c=white:s=%dx%d:r=%d" % (w, h, fps), "format=yuv420p", "geq=lum='225-25*Y/H':cb=128:cr=128",
             "drawbox=x=%d:y=%d:w=%d:h=%d:color=0x4A4949:t=fill" % case["chip"]]
    chain += ["drawbox=x=%d:y=%d:w=%d:h=%d:color=0xFFD040:t=fill" % g for g in case["glyphs"]]
    for i, (b, color) in enumerate(zip(case["art"], ART_COLORS)):
        chain.append("drawbox=x=%d:y=%d:w=%d:h=%d:color=%s:t=fill:enable='between(t,%d,%s)'"
                     % (b[0], b[1], b[2], b[3], color, 2 * i, 2 * i + 1.999))
    H.lavfi_video(path, ",".join(chain), seconds, fps=fps)


def union_share(case):
    """Share of the canvas covered at least once by the chip or any drawing."""
    w, h = case["size"]
    used = set()
    for x, y, bw, bh in [case["chip"]] + case["art"]:
        used.update((xx, yy) for xx in range(x, x + bw) for yy in range(y, y + bh))
    return len(used) / float(w * h)


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class ZonesTest(unittest.TestCase):
    def near(self, got, want, tol, msg=""):
        self.assertLessEqual(abs(got - want), tol, "%s: got %s, want %s +-%s" % (msg, got, want, tol))

    def test_fixed_chip_and_empty_bands(self):
        for name, case in CASES.items():
            with self.subTest(canvas=name):
                video = os.path.join(H.tmp(self), name + ".mp4")
                make_zones_video(video, case)
                d = H.run_json("art_kit.py", "zones", video)
                w, h = case["size"]
                tol = case["tol"]
                self.assertEqual(d["measurer"]["name"], "video-measure")
                self.assertEqual(d["canvas"], {"width": w, "height": h, "fps": 2.0})
                self.assertEqual(d["frames_sampled"], 16)
                self.assertEqual(len(d["fixed"]), 1, d["fixed"])
                z = d["fixed"][0]
                for key, want in zip(("x", "y", "w", "h"), case["chip"]):
                    self.near(z[key], want, tol, "chip " + key)
                chip_share = case["chip"][2] * case["chip"][3] / float(w * h)
                self.near(z["share"], chip_share, 0.006, "chip share")
                self.assertEqual(len(d["never_used_rows"]), len(case["never"]), d["never_used_rows"])
                for got, want in zip(d["never_used_rows"], case["never"]):
                    self.near(got[0], want[0], tol, "band top")
                    self.near(got[1], want[1], tol, "band bottom")
                self.near(d["ever_used_share"], union_share(case), 0.01, "ever used")

    def test_nothing_fixed_when_everything_changes(self):
        video = os.path.join(H.tmp(self), "moving.mp4")
        chain = ["color=c=0xE0E0E0:s=270x480:r=10"]
        for i, x in enumerate((20, 80, 140)):          # the same box in three places, 2 seconds each
            chain.append("drawbox=x=%d:y=100:w=80:h=80:color=0x303030:t=fill:enable='between(t,%d,%s)'"
                         % (x, 2 * i, 2 * i + 1.999))
        H.lavfi_video(video, ",".join(chain), 6, fps=10)
        d = H.run_json("art_kit.py", "zones", video)
        self.assertEqual(d["fixed"], [])
        self.assertEqual(d["never_used_rows"], [[0, 99], [180, 479]])

    def test_full_width_band_is_fixed(self):
        video = os.path.join(H.tmp(self), "band.mp4")
        chain = ["color=c=white:s=270x480:r=10", "format=yuv420p", "geq=lum='225-25*Y/H':cb=128:cr=128",
                 "drawbox=x=0:y=30:w=270:h=36:color=0x4A4949:t=fill"]            # a title band from edge to edge
        for i, x in enumerate((20, 80, 140)):
            chain.append("drawbox=x=%d:y=200:w=80:h=80:color=0x3070C0:t=fill:enable='between(t,%d,%s)'"
                         % (x, 2 * i, 2 * i + 1.999))
        H.lavfi_video(video, ",".join(chain), 6, fps=10)
        d = H.run_json("art_kit.py", "zones", video)
        self.assertEqual(len(d["fixed"]), 1, d["fixed"])
        z = d["fixed"][0]
        for key, want in zip(("x", "y", "w", "h"), (0, 30, 270, 36)):
            self.near(z[key], want, 2, "band " + key)

    def test_too_short_is_an_error(self):
        video = os.path.join(H.tmp(self), "short.mp4")
        H.lavfi_video(video, "color=c=gray:s=64x64:r=10", 0.4, fps=10)
        r = H.run_script("art_kit.py", "zones", video, ok=False)
        self.assertEqual(r.returncode, 2)
        self.assertIn("at least 2", r.stderr)
