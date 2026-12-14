"""board.py: no canvas or fps constant, thumbnails sized from the reference's frame shape, optional part categories.

The library under tests/fixtures/board/ is hand-made; its pictures are written at test time (the repository tracks no
images). The goldens under tests/fixtures/board/golden/ were made by the unchanged script (commit 571df2c) with no
ffmpeg on PATH, so the pictures go in as they are; picture bytes are replaced by <IMG> before comparing.
"""
import base64
import copy
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import unittest
import zlib

from tests import helpers as H

BOARD = os.path.join(H.REPO, "skills", "video-edit", "scripts", "board.py")
TEMPLATE = os.path.join(H.REPO, "skills", "video-edit", "assets", "library.template.json")
FIX = os.path.join(H.REPO, "tests", "fixtures", "board")
GOLDEN = os.path.join(FIX, "golden")
ENV = {"LC_ALL": "C.UTF-8", "COLUMNS": "80", "NO_COLOR": "1", "TERM": "dumb"}
OPTIONAL = (("VO", "목소리"), ("SR", "대본"), ("CH", "캐릭터"))
HEADS = "ST TY TM TR CM CL FR RH SC GR SD EN BD VO SR CH"

# name, arguments (cwd = work folder: lib/ is the library, o/ the outputs), files of o/ that are pinned
CASES = [
    ("check_old", ["check", "lib/library.json"], []),
    ("check_old_folder", ["check", "lib"], []),
    ("board_old", ["board", "lib", "-o", "o/board.html"], ["board.html", "board_index.csv"]),
    ("req_old", ["requirements", "lib", "--select", "TM-01 — 메모: 시험\nTY-01", "--title", "시험 영상", "-o", "o/req.md"],
     ["req.md"]),
    ("req_old_bd", ["requirements", "lib", "--select", "BD-01, SC-01", "-o", "o/req_bd.md"], ["req_bd.md"]),
]


def write_png(path, w, h, rgb=(40, 80, 120)):
    """A solid-colour RGB PNG of w x h (standard library only)."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def jpeg_size(data):
    """(width, height) from the SOF marker of a JPEG."""
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        m = data[i + 1]
        if m in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        if m == 0xD8 or 0xD0 <= m <= 0xD7 or m == 0x01:
            i += 2
            continue
        i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    raise AssertionError("no SOF marker")


def pictures(lib):
    """Every picture path a library names, with the frame size of the reference it comes from."""
    size = {r["id"]: (r["width"], r["height"]) for r in lib.get("references") or []}
    out = {}
    for r in lib.get("references") or []:
        for f in r.get("representative_frames") or []:
            out[f] = size[r["id"]]
    for p in lib.get("parts") or []:
        for e in p.get("evidence") or []:
            out[e["image"]] = size.get(e.get("ref"), (9, 16))
    return out


def make_library(folder, lib, full_size=False):
    """Write lib as folder/library.json and a picture for every path it names (tiny ones unless full_size)."""
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "library.json"), "w", encoding="utf-8") as f:
        json.dump(lib, f, ensure_ascii=False, indent=1)
    for rel, (w, h) in pictures(lib).items():
        if not full_size:
            w, h = (9, 16) if h >= w else (16, 9)
        write_png(os.path.join(folder, rel), w, h)
    return folder


def old_library():
    return H.read_json(os.path.join(FIX, "lib_old", "library.json"))


def no_pictures(text):
    return re.sub(r"data:image/[a-z]+;base64,[A-Za-z0-9+/=]*", "data:<IMG>", text)


def run(script, args, cwd, ffmpeg=False):
    """Run a board.py in cwd. Without ffmpeg, PATH is empty so the pictures go in as they are."""
    env = dict(os.environ, **ENV)
    if not ffmpeg:
        env["PATH"] = ""
    p = subprocess.run([sys.executable, "-I", script] + list(args), cwd=cwd, stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300, env=env)
    return p.returncode, p.stdout.decode("utf-8").replace(cwd, "<OUT>"), p.stderr.decode("utf-8").replace(cwd, "<OUT>")


def run_cases(script, base):
    make_library(os.path.join(base, "lib"), old_library())
    os.makedirs(os.path.join(base, "o"))
    res = {}
    for name, args, files in CASES:
        rc, out, err = run(script, args, base)
        got = {"exit.txt": "%d\n" % rc, "stdout.txt": out, "stderr.txt": err}
        for fname in files:
            path = os.path.join(base, "o", fname)
            got[fname] = no_pictures(read(path)) if os.path.exists(path) else "(missing)"
        res[name] = got
    return res


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class OldLibraryIsUnchanged(unittest.TestCase):
    def test_outputs_match_the_goldens(self):
        self.assertTrue(os.path.isdir(GOLDEN), "goldens missing")
        got = run_cases(BOARD, os.path.join(H.tmp(self, "board-"), "w"))
        for name, _, _ in CASES:
            for fname, text in sorted(got[name].items()):
                with self.subTest(case=name, file=fname):
                    self.assertEqual(text, read(os.path.join(GOLDEN, name, fname)))

    def test_template_check_does_not_mention_optional_categories(self):
        p = subprocess.run([sys.executable, "-I", BOARD, "check", TEMPLATE], stdout=subprocess.PIPE, text=True,
                           env=dict(os.environ, **ENV))
        for code, name in OPTIONAL:
            self.assertNotIn("%s(%s)" % (code, name), p.stdout)


class OptionalCategories(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = os.path.join(H.class_tmp(cls, "board-"), "w")
        lib = old_library()
        lib["parts"] += H.read_json(os.path.join(FIX, "optional_parts.json"))
        make_library(os.path.join(cls.base, "lib"), lib)
        make_library(os.path.join(cls.base, "old"), old_library())
        os.makedirs(os.path.join(cls.base, "o"))

    def test_check_accepts_them_and_warns_about_nothing_new(self):
        rc, out, _ = run(BOARD, ["check", "lib"], self.base)
        rc_old, out_old, _ = run(BOARD, ["check", "old"], self.base)
        self.assertEqual((rc, rc_old), (0, 0))
        self.assertEqual(out.splitlines()[1:], out_old.splitlines()[1:])     # only the part count line differs
        self.assertIn("부품 7개", out.splitlines()[0])

    def test_board_shows_them(self):
        rc, out, err = run(BOARD, ["board", "lib", "-o", "o/b.html"], self.base)
        self.assertEqual(rc, 0, err)
        html = read(os.path.join(self.base, "o", "b.html"))
        for code, name in OPTIONAL:
            self.assertIn("<h2>%s · %s <span class='sub'>1개</span></h2>" % (code, name), html)
            self.assertIn("data-id='%s-01'" % code, html)
        self.assertIn("카드 7/7개", out)
        self.assertNotIn("주의", out)
        self.assertIn("VO-01", read(os.path.join(self.base, "o", "b_index.csv")))

    def test_requirements_take_them(self):
        rc, out, err = run(BOARD, ["requirements", "lib", "--select", "VO-01, TM-01", "-o", "o/r.md"], self.base)
        self.assertEqual(rc, 0, err)
        md = read(os.path.join(self.base, "o", "r.md"))
        self.assertIn("| VO-01 | 낮고 빠른 목소리 |", md)
        self.assertIn("- SR 대본: 후보 SR-01", md)
        self.assertIn("- CH 캐릭터: 후보 CH-01", md)
        self.assertNotIn("- VO 목소리", md)
        rc, out_old, _ = run(BOARD, ["requirements", "old", "--select", "TM-01", "-o", "o/r_old.md"], self.base)
        n_old = int(re.search(r"채울 분류 (\d+)개", out_old).group(1))
        n_new = int(re.search(r"채울 분류 (\d+)개", out).group(1))
        self.assertEqual(n_new, n_old + 2)           # VO picked; SR and CH are present and not picked
        self.assertNotIn("VO 목소리", read(os.path.join(self.base, "o", "r_old.md")))
        self.assertNotIn("SR 대본", read(os.path.join(self.base, "o", "r_old.md")))

    def test_bad_prefix_error_lists_every_head(self):
        lib = old_library()
        lib["parts"][0]["id"] = "XX-01"
        make_library(os.path.join(self.base, "bad"), lib)
        rc, out, _ = run(BOARD, ["check", "bad"], self.base)
        self.assertEqual(rc, 1)
        self.assertIn("XX-01: 부품 id 는 분류 머리글-번호 꼴이다(예: TM-01). 머리글: " + HEADS, out)


class FrameShape(unittest.TestCase):
    def test_no_canvas_or_fps_constant(self):
        src = read(BOARD)
        self.assertFalse(re.findall(r"(?<![\w.])(1080|1920|720|1280|540|960|2160|3840)(?![\w.])", src))
        self.assertFalse(re.findall(r"(?<![\w.])(23\.976|29\.97|59\.94)(?![\w.])", src))
        self.assertFalse(re.findall(r"fps\W{0,4}=\s*\d", src))

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
    def test_wide_reference_thumbnails_are_not_upscaled(self):
        base = H.tmp(self, "board-shape-")
        lib = copy.deepcopy(old_library())
        lib["references"][1].update(width=1920, height=1080, fps=59.94)         # R2 is a landscape reference
        make_library(os.path.join(base, "lib"), lib, full_size=True)
        rc, _, err = run(BOARD, ["board", "lib", "-o", "b.html"], base, ffmpeg=True)
        self.assertEqual(rc, 0, err)
        html = read(os.path.join(base, "b.html"))
        imgs = [jpeg_size(base64.b64decode(u)) for u in re.findall(r"data:image/jpeg;base64,([A-Za-z0-9+/=]+)", html)]
        frames = imgs[:3]                                       # one representative frame per reference, in order
        self.assertEqual(frames[0], (360, 640))                 # tall frames: cut to 360 wide, as before
        self.assertEqual(frames[2], (360, 640))
        self.assertEqual(frames[1][1], 640)                     # the wide frame keeps the same height (shown 320 high)
        self.assertGreaterEqual(frames[1][1], 320)
        ty01 = imgs[3:6]                                        # TY-01 evidence: R1, R2, R1 (shown 240 high)
        self.assertEqual(ty01[0], (270, 480))
        self.assertEqual(ty01[1][1], 480)
        self.assertGreater(ty01[1][0], ty01[1][1])


if __name__ == "__main__":
    unittest.main()
