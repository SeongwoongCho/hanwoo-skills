"""video-forge skeleton: version file, vendored three.js and the bundled font with their licences."""
import hashlib
import os
import re
import unittest

from tests import helpers as H

FORGE = os.path.join(H.REPO, "skills", "video-forge")
THREE = os.path.join(FORGE, "engine", "vendor", "three")
FONTS = os.path.join(FORGE, "engine", "fonts")
FONT_SHA256 = "35644be7f28e0a68a447b1f7af351dcde5674b870f24f7b5f43e26d00b4ab653"


def read(path, mode="r"):
    with open(path, mode) as f:
        return f.read()


class Layout(unittest.TestCase):
    def test_version_shape(self):
        self.assertRegex(read(os.path.join(FORGE, "VERSION")).strip(), r"^\d+\.\d+\.\d+$")

    def test_three_licence(self):
        self.assertIn("MIT", read(os.path.join(THREE, "LICENSE")))

    def test_three_header_and_version(self):
        head = read(os.path.join(THREE, "three.module.min.js"), "rb")[:300].decode("utf-8", "replace")
        self.assertRegex(head, r"Copyright .*Three\.js Authors")
        self.assertEqual(read(os.path.join(THREE, "VERSION")).strip(), "0.169.0")

    def test_font_hash(self):
        digest = hashlib.sha256(read(os.path.join(FONTS, "DoHyeon-Regular.ttf"), "rb")).hexdigest()
        self.assertEqual(digest, FONT_SHA256)

    def test_font_licence(self):
        text = read(os.path.join(FONTS, "OFL.txt"))
        self.assertIn("SIL OPEN FONT LICENSE Version 1.1", text)
        self.assertTrue(text.startswith("Copyright 2018 The Do Hyeon Project Authors"))

    def test_engine_readme(self):
        path = os.path.join(FORGE, "engine", "README.md")
        self.assertTrue(os.path.isfile(path), "engine/README.md is missing")
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertLessEqual(len(lines), 120, "engine/README.md is longer than 120 lines")
        text = "\n".join(lines)
        for word in ("init(THREE, renderer, tl)", "render.js", "doctor.py", "bench.py", "Differences from the hand-made runtime"):
            self.assertIn(word, text)
        self.assertNotIn("/home/", text)


if __name__ == "__main__":
    unittest.main()
