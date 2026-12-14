"""video-forge build_timeline.py: byte-identical to the hand script at 30 fps, excerpts, fps from a spec, error exit."""
import json
import os
import subprocess
import sys
import unittest

from tests import helpers as H

NEW = os.path.join(H.REPO, "skills", "video-forge", "scripts", "build_timeline.py")
OLD = os.path.join(H.REPO, "skills", "sagungi-short", "scripts", "build_timeline.py")

SCRIPT = {
    "id": "t1", "series": "S", "title": "맨홀 뚜껑은 왜 둥글까?", "stamp": "x", "accent": "#e9b949", "base": {"a": 1},
    "scenes": [
        {"n": "맨홀 뚜껑은 왜 둥글까요", "ev": "intro", "caps": [[2, "맨홀 뚜껑은"], [2, "왜 둥글까요"]], "facts": ["f"]},
        {"n": "네모나면 구멍에 빠져요", "ev": "square", "caps": [[4, "네모나면 구멍에 빠져요"]]},
        {"n": "둥글면 안 빠져요", "ev": "round", "caps": [[1, "둥글면"], [2, "안 빠져요"]]},
    ],
}
WORDS = ["맨홀", "뚜껑은", "왜", "둥글까요", "네모나면", "구멍에", "빠져요", "그래서", "둥글면", "안", "빠져요"]
# the scene 1 text above has 4 words: fix the script to match the 11-word list
SCRIPT["scenes"][1]["n"] = "네모나면 구멍에 빠져요 그래서"
SCRIPT["scenes"][1]["caps"] = [[4, "네모나면 구멍에 빠져요 그래서"]]
STARTS = [0.011, 0.5, 0.93, 1.21, 2.04, 2.5, 2.95, 3.31, 4.02, 4.37, 4.8]


def words(offset=0.0):
    return {"words": [{"word": w, "start": round(s + offset, 4), "end": round(s + offset + 0.3, 4)}
                      for w, s in zip(WORDS, STARTS)]}


def run(script, args, ok=True):
    p = subprocess.run([sys.executable, "-I", script] + [str(a) for a in args], stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
    if ok and p.returncode != 0:
        raise AssertionError(p.stderr)
    return p


class Timeline(unittest.TestCase):
    def setUp(self):
        self.d = H.tmp(self)

    def put(self, name, obj):
        p = os.path.join(self.d, name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        return p

    def load(self, p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def test_byte_identical_to_hand_script(self):
        s, w = self.put("s.json", SCRIPT), self.put("w.json", words())
        for i, extra in enumerate(([], ["--hold", "0.4", "--lead-frames", "2", "--end-lead", "0.3"])):
            a, b = os.path.join(self.d, "a%d.json" % i), os.path.join(self.d, "b%d.json" % i)
            run(OLD, [s, w, a] + extra)
            run(NEW, [s, w, b] + extra)
            with open(a, "rb") as fa, open(b, "rb") as fb:
                self.assertEqual(fa.read(), fb.read())

    def test_plain_word_list_and_no_canvas_without_spec(self):
        s = self.put("s.json", SCRIPT)
        w = self.put("w.json", words()["words"])
        out = os.path.join(self.d, "o.json")
        run(NEW, [s, w, out])
        self.assertNotIn("canvas", self.load(out))

    def test_optional_header_keys(self):
        sc = {k: v for k, v in SCRIPT.items() if k not in ("series", "title", "base")}
        out = os.path.join(self.d, "o.json")
        run(NEW, [self.put("s.json", sc), self.put("w.json", words()), out])
        tl = self.load(out)
        for k in ("series", "title", "base"):
            self.assertNotIn(k, tl)
        self.assertEqual(len(tl["scenes"]), 3)

    def test_spec_sets_fps_and_canvas(self):
        spec = self.put("f.json", {"meta": {"canvas": {"w": 1920, "h": 1080, "fps": 60}}})
        out = os.path.join(self.d, "o.json")
        run(NEW, [self.put("s.json", SCRIPT), self.put("w.json", words()), out, "--spec", spec])
        tl = self.load(out)
        self.assertEqual(tl["fps"], 60)
        self.assertEqual(tl["canvas"], {"w": 1920, "h": 1080, "fps": 60})

    def test_fps_60_snaps_to_sixtieth(self):
        out = os.path.join(self.d, "o.json")
        run(NEW, [self.put("s.json", SCRIPT), self.put("w.json", words()), out, "--fps", 60])
        tl = self.load(out)
        self.assertEqual(tl["fps"], 60)
        # scene 1 starts at the word at 2.04 s, snapped to 1/60 s, minus one frame
        self.assertAlmostEqual(tl["scenes"][1]["start"], round(2.04 * 60) / 60 - 1 / 60, places=4)
        self.assertEqual(tl["caps"][1]["t"], round(round(0.93 * 60) / 60, 4))

    def test_excerpt_shifts_times(self):
        # take the last two scenes: words 4.. (start 2.04 s) to the end
        sc = {**SCRIPT, "scenes": SCRIPT["scenes"][1:]}
        out = os.path.join(self.d, "o.json")
        run(NEW, [self.put("s.json", sc), self.put("w.json", words()), out, "--from", "2.0", "--to", "9"])
        tl = self.load(out)
        self.assertEqual(len(tl["scenes"]), 2)
        self.assertAlmostEqual(tl["scenes"][0]["speech"][0], 0.04, places=4)
        self.assertEqual(tl["caps"][0]["words"], "네모나면 구멍에 빠져요 그래서")
        self.assertAlmostEqual(tl["lastWordEnd"], 4.8 + 0.3 - 2.0, places=4)

    def test_word_count_mismatch_exits_2(self):
        sc = {**SCRIPT, "scenes": SCRIPT["scenes"][1:]}
        out = os.path.join(self.d, "o.json")
        p = run(NEW, [self.put("s.json", sc), self.put("w.json", words()), out], ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("error:", p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        self.assertFalse(os.path.exists(out))

    def test_excerpt_mismatch_exits_2(self):
        out = os.path.join(self.d, "o.json")
        p = run(NEW, [self.put("s.json", SCRIPT), self.put("w.json", words()), out, "--from", "2.0"], ok=False)
        self.assertEqual(p.returncode, 2)

    def test_caps_mismatch_exits_2(self):
        sc = json.loads(json.dumps(SCRIPT))
        sc["scenes"][0]["caps"] = [[1, "x"]]
        p = run(NEW, [self.put("s.json", sc), self.put("w.json", words()), os.path.join(self.d, "o.json")], ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("scene 0", p.stderr)

    def test_output_hash_pinned_without_sections(self):
        import hashlib
        out = os.path.join(self.d, "o.json")
        run(NEW, [self.put("s.json", SCRIPT), self.put("w.json", words()), out])
        with open(out, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(),
                             "8808062ae000696cc4ca1f4599860b65ffa62c5c1facaa4a72ad15f7c617d836")

    def test_title_carried_for_the_chip(self):
        sc = dict(SCRIPT, title=["맨홀 뚜껑은", "왜 둥글까?"])
        out = os.path.join(self.d, "o.json")
        run(NEW, [self.put("s.json", sc), self.put("w.json", words()), out])
        self.assertEqual(self.load(out)["title"], ["맨홀 뚜껑은", "왜 둥글까?"])

    def test_sections_carried_with_start_times(self):
        sc = dict(SCRIPT, sections=[{"kind": "intro", "first_scene": 0},
                                    {"kind": "chapter", "title": "빠지지 않는 모양", "first_scene": 2}])
        out = os.path.join(self.d, "o.json")
        run(NEW, [self.put("s.json", sc), self.put("w.json", words()), out])
        tl = self.load(out)
        self.assertEqual([s["kind"] for s in tl["sections"]], ["intro", "chapter"])
        self.assertEqual(tl["sections"][1]["title"], "빠지지 않는 모양")
        self.assertEqual(tl["sections"][0]["start"], 0.0)
        self.assertEqual(tl["sections"][1]["start"], tl["scenes"][2]["start"])
        self.assertEqual(list(tl).index("sections"), list(tl).index("scenes") - 1)

    def test_section_pointing_past_the_scenes_exits_2(self):
        sc = dict(SCRIPT, sections=[{"kind": "intro", "first_scene": 9}])
        p = run(NEW, [self.put("s.json", sc), self.put("w.json", words()), os.path.join(self.d, "o.json")], ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("section", p.stderr)


if __name__ == "__main__":
    unittest.main()
