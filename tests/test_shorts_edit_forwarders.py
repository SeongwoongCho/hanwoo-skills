"""shorts-edit keeps scripts/shorts_kit.py and scripts/align_words.py as thin forwarders to the video-measure skill."""
import os
import shutil
import sys
import unittest

from tests import helpers as H

EDIT_SCRIPTS = os.path.join(H.REPO, "skills", "shorts-edit", "scripts")


def forward(name, *args, ok=True, script_dir=EDIT_SCRIPTS):
    return H._run([sys.executable, "-I", os.path.join(script_dir, name)] + [str(a) for a in args], ok, 300)


class Forwarders(unittest.TestCase):
    def test_forwarders_are_small_and_the_real_files_are_gone(self):
        for name in ("shorts_kit.py", "align_words.py"):
            with open(os.path.join(EDIT_SCRIPTS, name), encoding="utf-8") as f:
                src = f.read()
            self.assertLess(len(src.splitlines()), 50, name)
            self.assertIn("video-measure", src)

    def test_arguments_and_exit_codes_pass_through(self):
        version = H.run_script("shorts_kit.py", "--version").stdout
        self.assertEqual(forward("shorts_kit.py", "--version").stdout, version)
        clip = os.path.join(H.tmp(self), "c.mp4")
        H.solid_scenes(clip, [(1, "0x303030"), (1, "0xC0C0C0")])
        direct = H.run_script("shorts_kit.py", "probe", clip)
        via = forward("shorts_kit.py", "probe", clip)
        self.assertEqual(via.stdout, direct.stdout)
        bad = forward("shorts_kit.py", "probe", clip + ".missing", ok=False)
        self.assertEqual(bad.returncode, 2)
        self.assertIn("파일이 없다", bad.stderr)

    def test_align_words_forwarder_reaches_the_real_script(self):
        p = forward("align_words.py", "-h")
        self.assertIn("--script", p.stdout)
        self.assertIn("--from-words", p.stdout)

    def test_missing_neighbor_says_how_to_install_and_exits_2(self):
        lonely = os.path.join(H.tmp(self), "skills", "shorts-edit", "scripts")
        os.makedirs(lonely)
        for name in ("shorts_kit.py", "align_words.py"):
            shutil.copy(os.path.join(EDIT_SCRIPTS, name), lonely)
            p = forward(name, "probe", "x.mp4", ok=False, script_dir=lonely)
            self.assertEqual(p.returncode, 2, name)
            self.assertIn("video-measure", p.stderr)
            self.assertIn("install-skills.sh", p.stderr)
            # the install line names the folder the forwarder looks in, so a project install lands in the right place,
            # quoted so that a folder with a space in its name can be copied as it is
            self.assertIn("install-skills.sh --target \"" + os.path.dirname(os.path.dirname(lonely)) + "\" video-measure",
                          p.stderr, name)
            self.assertEqual(p.stdout, "")


if __name__ == "__main__":
    unittest.main()
