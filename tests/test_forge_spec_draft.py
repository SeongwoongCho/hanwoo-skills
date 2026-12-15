"""video-forge spec.py draft: measure folders (+ a base spec and hand picks) to a draft format.json with a source per value."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

from tests import helpers as H

FORGE = os.path.join(H.REPO, "skills", "video-forge")
SPEC_PY = os.path.join(FORGE, "scripts", "spec.py")
FIX = os.path.join(H.REPO, "tests", "fixtures", "forge_draft")
REFS = os.path.join(FIX, "refs")
BASE = os.path.join(FORGE, "evals", "manhole", "short", "format.json")
BASE_SRC = os.path.join(FORGE, "evals", "manhole", "short", "format.sources.json")


def run(*args):
    return subprocess.run([sys.executable, "-I", SPEC_PY] + [str(a) for a in args], stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)


def dig(d, path):
    for k in path.strip("/").split("/"):
        d = d[int(k)] if isinstance(d, list) else d[k]
    return d


class DraftTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.tmp.name, "draft")

    def tearDown(self):
        self.tmp.cleanup()

    def draft(self, *extra, family="flat2d", profile="vertical-short"):
        return run("draft", "--id", "test-draft", "--family", family, "--profile", profile, "--out", self.out, *extra)

    def read(self, name):
        with open(os.path.join(self.out, name), encoding="utf-8") as f:
            return json.load(f) if name.endswith(".json") else f.read()

    def test_two_measure_folders_give_min_max_and_refs(self):
        r = self.draft("--measures", os.path.join(REFS, "ref1", "m30"), os.path.join(REFS, "ref2", "m30"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        spec, src = self.read("format.json"), self.read("sources.json")
        self.assertEqual(dig(spec, "/captions/targets/hold_s"), [1.5, 2.0])
        self.assertEqual(dig(spec, "/rhythm/targets/length_s"), [60.5, 70.0])
        self.assertEqual(dig(spec, "/audio/targets/lufs"), [-16.0, -15.0])
        e = src["/captions/targets/hold_s"]
        self.assertEqual((e["kind"], e["src"], e["refs"]), ("target", "measured", ["ref1", "ref2"]))
        self.assertIn("caption.hold.median", e["note"])
        self.assertEqual(spec["meta"]["made_with"]["measure"], "0.1.0")
        self.assertIn("OK test-draft (flat2d, 1080x1920@30", r.stdout)

    def test_targets_file_structure_and_voice(self):
        r = self.draft("--targets", os.path.join(FIX, "targets-30fps.json"),
                       "--measures", os.path.join(REFS, "ref1"), os.path.join(REFS, "ref2"),
                       "--structure", os.path.join(REFS, "ref1", "structure.json"), os.path.join(REFS, "ref2", "structure.json"),
                       "--voice", os.path.join(REFS, "ref1", "voice.json"), os.path.join(REFS, "ref2", "voice.json"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        spec, src = self.read("format.json"), self.read("sources.json")
        # the targets file wins over the measure folders for the metrics it lists
        self.assertEqual(dig(spec, "/captions/targets/hold_s"), [1.4, 2.1])
        self.assertIn("targets-30fps.json", src["/captions/targets/hold_s"]["note"])
        # metrics the targets file lacks come from the measure folders (a parent of m30 is found too)
        self.assertEqual(dig(spec, "/rhythm/targets/events_per_10s"), [12.0, 14.0])
        self.assertEqual(dig(spec, "/script/targets/sentences"), [10, 12])
        self.assertEqual(dig(spec, "/script/targets/chars_per_sentence"), [40.0, 45.0])
        self.assertEqual(dig(spec, "/voice/targets/f0_median_hz"), [190.0, 200.0])
        self.assertEqual(dig(spec, "/voice/targets/chars_per_s"), [6.0, 6.2])
        self.assertEqual(dig(spec, "/voice/targets/pause_share"), [0.04, 0.05])
        self.assertEqual(src["/voice/targets/f0_median_hz"]["refs"], ["ref1", "ref2"])
        # no transcript text and no input paths in the draft
        for name in ("format.json", "sources.json", "draft-report.md"):
            text = self.read(name) if name.endswith(".md") else json.dumps(self.read(name), ensure_ascii=False)
            self.assertNotIn("가나다라", text, name)
            self.assertNotIn(FIX, text, name)
            self.assertNotIn("/home/", text, name)

    def test_base_and_pick(self):
        picks = os.path.join(self.tmp.name, "picks.json")
        with open(picks, "w", encoding="utf-8") as f:
            json.dump({"/captions/knobs/size_px": {"value": 77, "src": "chosen", "round": "R01", "note": "bigger"},
                       "/captions/targets/hold_s": {"value": [1.6, 1.9], "src": "chosen", "round": "R02"}}, f)
        r = self.draft("--measures", os.path.join(REFS, "ref1", "m30"), os.path.join(REFS, "ref2", "m30"),
                       "--base", BASE, "--base-sources", BASE_SRC, "--pick", picks)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        spec, src = self.read("format.json"), self.read("sources.json")
        base, bsrc = H.read_json(BASE), H.read_json(BASE_SRC)
        self.assertEqual(dig(spec, "/captions/knobs/size_px"), 77)
        # a draft pick without by is a stand-in's: a draft round name that no real round (R01..) shares, owner stand-in
        e = src["/captions/knobs/size_px"]
        self.assertEqual((e["src"], e["round"], e["by"], e["owner"]), ("chosen", "draft", "stand-in", "stand-in"))
        self.assertEqual(src["/captions/targets/hold_s"]["round"], "draft")
        self.assertNotIn("owner", src["/captions/targets/hold_s"])
        # a picked target keeps the measured range next to it
        self.assertEqual(dig(spec, "/captions/targets/hold_s"), [1.6, 1.9])
        self.assertEqual(src["/captions/targets/hold_s"]["range"], [1.5, 2.0])
        # other knobs keep the base value and the base source
        self.assertEqual(dig(spec, "/captions/knobs/stroke_px"), dig(base, "/captions/knobs/stroke_px"))
        self.assertEqual(src["/captions/knobs/stroke_px"]["src"], bsrc["/captions/knobs"]["src"])
        self.assertEqual(src["/rhythm/knobs/beat/dur_s"]["src"], "calibrated")
        self.assertEqual(src["/rhythm/knobs/beat/dur_s"]["to_hit"], "/rhythm/targets/events_per_10s")
        self.assertEqual(dig(spec, "/audio/knobs"), dig(base, "/audio/knobs"))
        # measured targets win over the base targets; the difference is in the report
        self.assertEqual(dig(spec, "/audio/targets/lufs"), [-16.0, -15.0])
        report = self.read("draft-report.md")
        self.assertIn("/audio/targets/lufs", report)
        v = run("validate", os.path.join(self.out, "format.json"), "--sources", os.path.join(self.out, "sources.json"))
        self.assertEqual(v.returncode, 0, v.stdout)

    def test_pick_round_name_and_person_pick(self):
        picks = os.path.join(self.tmp.name, "picks.json")
        with open(picks, "w", encoding="utf-8") as f:
            json.dump({"/captions/knobs/size_px": {"value": 77, "src": "chosen", "round": "R01"},
                       "/captions/knobs/stroke_px": {"value": 5, "src": "chosen", "round": "R02", "by": "human"}}, f)
        r = self.draft("--measures", os.path.join(REFS, "ref1", "m30"), "--base", BASE, "--base-sources", BASE_SRC,
                       "--pick", picks, "--pick-round", "M3-draft")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        src = self.read("sources.json")
        e = src["/captions/knobs/size_px"]
        self.assertEqual((e["round"], e["by"], e["owner"]), ("M3-draft", "stand-in", "stand-in"))
        e = src["/captions/knobs/stroke_px"]  # a person's pick keeps its round
        self.assertEqual((e["round"], e["by"], e["owner"]), ("R02", "human", "human"))
        v = run("validate", os.path.join(self.out, "format.json"), "--sources", os.path.join(self.out, "sources.json"))
        self.assertEqual(v.returncode, 0, v.stdout)
        # a draft round name must not look like a real round
        r = self.draft("--measures", os.path.join(REFS, "ref1", "m30"), "--pick", picks, "--pick-round", "R01")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_no_base_leaves_defaults(self):
        r = self.draft("--measures", os.path.join(REFS, "ref1", "m30"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        src = self.read("sources.json")
        e = src["/captions/knobs/size_px"]
        self.assertEqual((e["kind"], e["src"], e["owner"]), ("knob", "default", "human"))
        self.assertIn("사람 확인 필요", e["note"])
        v = run("validate", os.path.join(self.out, "format.json"), "--sources", os.path.join(self.out, "sources.json"))
        self.assertEqual(v.returncode, 0, v.stdout)
        self.assertIn("0 without an entry", v.stdout)
        report = self.read("draft-report.md")
        self.assertIn("/captions/knobs/size_px", report.split("default")[-1])
        # one measure folder: a range of one value
        self.assertEqual(dig(self.read("format.json"), "/captions/targets/hold_s"), [1.5, 1.5])

    def test_nothing_measured(self):
        r = self.draft()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        spec, src = self.read("format.json"), self.read("sources.json")
        self.assertIsNone(spec["meta"]["made_with"]["measure"])
        self.assertEqual(spec["captions"].get("targets", {}), {})
        self.assertFalse([k for k, e in src.items() if e["src"] != "default"])

    def test_mixed_measurer_versions(self):
        r = self.draft("--measures", os.path.join(REFS, "ref1", "m30"), os.path.join(REFS, "ref3", "m30"))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("판이 섞임", r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.out, "format.json")))

    def test_three3d_and_long_landscape(self):
        r = self.draft("--measures", os.path.join(REFS, "ref1", "m30"), family="three3d", profile="vertical-short")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        spec = self.read("format.json")
        self.assertIn("camera", spec["art"]["knobs"])
        self.assertIn("view", spec["layout"]["knobs"])
        self.assertIn("camera_move_share", spec["rhythm"]["knobs"])
        r = run("draft", "--id", "test-long", "--family", "flat2d", "--profile", "landscape", "--length", "long",
                "--out", self.out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        spec, src = self.read("format.json"), self.read("sources.json")
        self.assertEqual((spec["meta"]["length"], spec["meta"]["canvas"]["w"], spec["meta"]["canvas"]["h"]),
                         ("long", 1920, 1080))
        self.assertTrue(spec["script"]["rules"]["sections"])
        self.assertEqual(src["/script/rules/sections"]["src"], "default")
        r = run("draft", "--id", "test-sq", "--family", "three3d", "--profile", "square", "--canvas", "1080x1080@25",
                "--out", self.out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.read("format.json")["meta"]["canvas"], {"w": 1080, "h": 1080, "fps": 25})
        # px knobs are not rescaled: a smaller canvas than the sample's is a schema failure, said line by line
        r = run("draft", "--id", "test-sq", "--family", "three3d", "--profile", "square", "--canvas", "720x720@25",
                "--out", self.out)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("past the canvas width 720", r.stdout)

    def sections_file(self):
        p = os.path.join(self.tmp.name, "sections.json")
        part = lambda kind, cpm, calm, hold: {"kind": kind, "start": 0.0, "end": 20.0, "cuts_per_min": cpm,
                                              "events_per_10s": 10.0, "calm_share": calm, "energy_p50": 8.0,
                                              "energy_mean": 20.0, "share_busy": 0.4,
                                              "caption_changes_per_sec": 0.5, "caption_hold_median_s": hold}
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"lref1": {"parts": [part("intro", 4.0, 0.5, 2.0), part("chapter", 6.0, 0.6, 1.9)]},
                       "lref2": {"parts": [part("intro", 5.0, 0.55, 2.2), part("chapter", 7.5, 0.58, 1.8)]}}, f)
        return p

    def test_sections_give_by_section_targets(self):
        r = run("draft", "--id", "test-long", "--family", "flat2d", "--profile", "landscape", "--length", "long",
                "--measures", os.path.join(REFS, "ref1", "m30"), "--sections", self.sections_file(), "--out", self.out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        spec, src = self.read("format.json"), self.read("sources.json")
        self.assertEqual(dig(spec, "/rhythm/targets/by_section/intro/cuts_per_min"), [4.0, 5.0])
        self.assertEqual(dig(spec, "/rhythm/targets/by_section/chapter/calm_share"), [0.58, 0.6])
        self.assertEqual(dig(spec, "/rhythm/targets/by_section/chapter/energy_mean"), [20.0, 20.0])
        # caption metrics have no place under rhythm by_section: left out
        self.assertNotIn("caption_hold_median_s", spec["rhythm"]["targets"]["by_section"]["intro"])
        self.assertNotIn("outro", spec["rhythm"]["targets"]["by_section"])
        e = src["/rhythm/targets/by_section/intro/cuts_per_min"]
        self.assertEqual((e["kind"], e["src"], e["refs"]), ("target", "measured", ["ref1", "ref2"]))
        self.assertEqual(e["note"], "min~max of sections.json parts of kind intro over 2 refs")
        self.assertNotIn(self.tmp.name, json.dumps(src))
        v = run("validate", os.path.join(self.out, "format.json"), "--sources", os.path.join(self.out, "sources.json"))
        self.assertEqual(v.returncode, 0, v.stdout)
        # a short format has no sections
        r = self.draft("--sections", self.sections_file())
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_sections_onto_base_in_place(self):
        r = run("draft", "--id", "test-long", "--family", "flat2d", "--profile", "landscape", "--length", "long",
                "--measures", os.path.join(REFS, "ref1", "m30"), "--out", self.out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        fs, ss = os.path.join(self.out, "format.json"), os.path.join(self.out, "sources.json")
        r = run("draft", "--id", "test-long", "--family", "flat2d", "--profile", "landscape", "--base", fs,
                "--base-sources", ss, "--sections", self.sections_file(), "--out", self.out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        spec, src = self.read("format.json"), self.read("sources.json")
        self.assertEqual(dig(spec, "/rhythm/targets/by_section/intro/cuts_per_min"), [4.0, 5.0])
        self.assertEqual(dig(spec, "/rhythm/targets/cuts_per_min"), [3.0, 3.0])   # base target kept
        self.assertEqual(src["/rhythm/targets/cuts_per_min"]["src"], "measured")

    def test_bad_input(self):
        r = self.draft("--measures", os.path.join(self.tmp.name, "nowhere"))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        r = self.draft("--base", BASE, family="three3d")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
