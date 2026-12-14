"""The measurer lives in skills/video-measure and stamps its results with the measurer version and the canvas."""
import os
import unittest

from tests import helpers as H


class Moved(unittest.TestCase):
    def test_files_are_in_the_new_skill(self):
        for rel in ("scripts/shorts_kit.py", "scripts/align_words.py", "profiles/vertical-short.json",
                    "assets/reference_sheet.template.ko.md", "VERSION"):
            self.assertTrue(os.path.isfile(os.path.join(H.SKILL, rel)), rel)
        old = os.path.join(H.REPO, "skills", "shorts-edit", "assets")
        self.assertFalse(os.path.exists(os.path.join(old, "baseline.json")))
        self.assertFalse(os.path.exists(os.path.join(old, "reference_sheet.template.md")))

    def test_version_flag_prints_the_VERSION_file(self):
        with open(os.path.join(H.SKILL, "VERSION"), encoding="utf-8") as f:
            version = f.read().strip()
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")
        self.assertEqual(H.run_script("shorts_kit.py", "--version").stdout.strip(), version)

    def test_kit_does_not_import_vm_common(self):
        with open(os.path.join(H.SCRIPTS, "shorts_kit.py"), encoding="utf-8") as f:
            self.assertNotIn("vm_common", f.read())


class MeasureStamp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = H.class_tmp(cls)
        cls.truth = H.story_clip(os.path.join(d, "story.mp4"))
        cls.out = os.path.join(d, "m")
        cls.stdout = H.run_script("shorts_kit.py", "measure", os.path.join(d, "story.mp4"), "--out", cls.out,
                                  "--label", "story", "--caption-roi", cls.truth["caption_roi"],
                                  "--ink-min", cls.truth["ink_min"], "--no-sheet").stdout
        cls.bundle = H.read_json(os.path.join(cls.out, "measure.json"))

    def test_measurer_and_canvas(self):
        with open(os.path.join(H.SKILL, "VERSION"), encoding="utf-8") as f:
            version = f.read().strip()
        self.assertEqual(self.bundle["measurer"], {"name": "video-measure", "version": version})
        self.assertEqual(self.bundle["canvas"], {"width": 270, "height": 480, "fps": 30.0, "source_fps": 30.0})
        self.assertEqual(list(self.bundle)[:2], ["measurer", "canvas"])

    def test_planted_answers_are_recovered(self):
        scan, cap, audio = self.bundle["scan"], self.bundle["caption"], self.bundle["audio"]
        self.assertEqual([c["t"] for c in scan["cuts"]], self.truth["cuts"])
        self.assertEqual([e["t"] for e in cap["events"]], self.truth["caption_changes"])
        self.assertEqual(scan["frozen_total"], self.truth["frozen_total"])
        self.assertEqual(audio["first_sound"], self.truth["first_sound"])
        self.assertEqual([[p["start"], p["end"]] for p in audio["pauses"]], [self.truth["pause"]])

    def test_score_reads_the_profile_file_by_default(self):
        text = H.run_script("shorts_kit.py", "score", self.out).stdout
        self.assertIn("# 검수표: story", text)
        self.assertIn("-15.0 LUFS", text)


if __name__ == "__main__":
    unittest.main()
