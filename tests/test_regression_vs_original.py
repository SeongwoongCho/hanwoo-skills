"""The moved measurer must give the same answers as the original one (commit 9058302, skills/shorts-edit).

The original shorts_kit.py and baseline.json are taken from git history into a temp folder; both measurers then
measure the same synthetic clips. Every key the original wrote must still be there with the same value, and every
line it printed must still be printed, in the same order. New keys and new lines are allowed.
"""
import os
import re
import subprocess
import sys
import unittest

from tests import helpers as H

ORIGINAL = "9058302"
ORIGINAL_FILES = {"skills/shorts-edit/scripts/shorts_kit.py": "scripts/shorts_kit.py",
                  "skills/shorts-edit/assets/baseline.json": "assets/baseline.json"}


def checkout_original(dest):
    """Write the original measurer and its baseline under dest/ and return the path of its shorts_kit.py."""
    for src, rel in ORIGINAL_FILES.items():
        p = subprocess.run(["git", "-C", H.REPO, "show", "%s:%s" % (ORIGINAL, src)],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if p.returncode != 0:
            raise unittest.SkipTest("commit %s is not in this clone; the regression test needs git history" % ORIGINAL)
        path = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(p.stdout)
    return os.path.join(dest, "scripts", "shorts_kit.py")


def normalize(text, *folders):
    """Hide what may differ between two runs: the output folders and the measurer's own path."""
    for i, folder in enumerate(folders):
        text = text.replace(folder, "<OUT%d>" % i)
    return re.sub(r"[^\s`'\"]*shorts_kit\.py", "<KIT>", text)


def missing_lines(old_text, new_text):
    """Lines of old_text that do not show up, in the same order, in new_text."""
    new_lines = new_text.splitlines()
    pos, missing = 0, []
    for line in old_text.splitlines():
        try:
            pos = new_lines.index(line, pos) + 1
        except ValueError:
            missing.append(line)
    return missing


class Pair(unittest.TestCase):
    """Runs one command with the original and with the moved measurer."""
    SIZE = (270, 480)

    @classmethod
    def setUpClass(cls):
        cls.d = H.class_tmp(cls)
        cls.old_kit = checkout_original(os.path.join(cls.d, "original"))
        cls.new_kit = os.path.join(H.SCRIPTS, "shorts_kit.py")
        cls.clip = os.path.join(cls.d, "story.mp4")
        cls.truth = H.story_clip(cls.clip, size=cls.SIZE)
        cls.ref_clip = os.path.join(cls.d, "ref.mp4")
        H.story_clip(cls.ref_clip, size=cls.SIZE, fps=60)
        cls.dirs = {}
        cls.measure_out = {}
        for side, kit in (("old", cls.old_kit), ("new", cls.new_kit)):
            base = os.path.join(cls.d, side)
            cls.dirs[side] = base
            for name, clip in (("ours", cls.clip), ("ref", cls.ref_clip)):
                p = cls.kit(kit, "measure", clip, "--out", os.path.join(base, name), "--label", name,
                            "--caption-roi", cls.truth["caption_roi"], "--ink-min", cls.truth["ink_min"])
                cls.measure_out[side, name] = p.stdout

    @staticmethod
    def kit(kit, *args, ok=True):
        return H._run([sys.executable, "-I", kit] + [str(a) for a in args], ok, 600)

    def both(self, *args, ok=True):
        """Run the same command with both measurers; the token {out} becomes that side's output folder."""
        res = {}
        for side, kit in (("old", self.old_kit), ("new", self.new_kit)):
            res[side] = self.kit(kit, *[str(a).replace("{out}", self.dirs[side]) for a in args], ok=ok)
        return res["old"], res["new"]

    def norm(self, text):
        return normalize(text, self.dirs["old"], self.dirs["new"]).replace("<OUT1>", "<OUT0>")

    def assert_old_lines_kept(self, old_text, new_text):
        self.assertEqual(missing_lines(self.norm(old_text), self.norm(new_text)), [])

    def assert_json_kept(self, name):
        old, new = os.path.join(self.dirs["old"], name), os.path.join(self.dirs["new"], name)
        p = H.run_tool("compare_measure.py", old, new, "--allow-new", ok=False)
        self.assertEqual(p.returncode, 0, name + "\n" + p.stdout[-1500:])


class VerticalStory(Pair):
    def test_measure_json_keeps_every_old_key(self):
        for name in ("ours", "ref"):
            self.assert_json_kept(os.path.join(name, "measure.json"))

    def test_measure_prints_every_old_line(self):
        for name in ("ours", "ref"):
            self.assert_old_lines_kept(self.measure_out["old", name], self.measure_out["new", name])

    def test_frames_csv_is_identical(self):
        for name in ("ours", "ref"):
            with open(os.path.join(self.dirs["old"], name, "frames.csv"), "rb") as f:
                old = f.read()
            with open(os.path.join(self.dirs["new"], name, "frames.csv"), "rb") as f:
                self.assertEqual(f.read(), old, name)

    def test_scorecard_keeps_every_old_line_and_verdict(self):
        old, new = self.both("score", "{out}/ours", "--refs", "{out}/ref", "-o", "{out}/score.md")
        with open(os.path.join(self.dirs["old"], "score.md"), encoding="utf-8") as f:
            old_md = f.read()
        with open(os.path.join(self.dirs["new"], "score.md"), encoding="utf-8") as f:
            new_md = f.read()
        self.assert_old_lines_kept(old_md, new_md)
        old_js = H.read_json(os.path.join(self.dirs["old"], "score.json"))
        new_js = H.read_json(os.path.join(self.dirs["new"], "score.json"))
        self.assertEqual(new_js["universal"], old_js["universal"])
        self.assertEqual(new_js["eyes"], old_js["eyes"])
        new_rows = {(r["group"], r["name"]): r for r in new_js["compare"]}
        for row in old_js["compare"]:
            self.assertEqual(new_rows.get((row["group"], row["name"])), row)

    def test_scorecard_gains_only_the_profile_line_and_two_keys(self):
        """A short vertical video is judged as before: one new header line and two new JSON keys, nothing else."""
        self.both("score", "{out}/ours", "--refs", "{out}/ref", "-o", "{out}/score-added.md")
        head, js = {}, {}
        for side in ("old", "new"):
            with open(os.path.join(self.dirs[side], "score-added.md"), encoding="utf-8") as f:
                text = self.norm(f.read())
            self.assertIn("\n## 레퍼런스와 나란히", text)
            head[side] = text.split("\n## 레퍼런스와 나란히")[0].splitlines()      # the header and the table of standards
            js[side] = H.read_json(os.path.join(self.dirs[side], "score-added.json"))
        added = [line for line in head["new"] if line not in head["old"]]
        # 151bba5: score warns when ours and --refs were measured on different frame grids (this fixture: 30 vs 60 fps)
        grid = [line for line in added if line.startswith("- **격자가 다르다**: 우리 영상은 30fps 격자로 쟀는데 ref 60fps 격자로")]
        self.assertEqual(len(grid), 1, added)
        added.remove(grid[0])
        self.assertEqual(added, ["- 프로필: vertical-short (화면 크기로 골랐다) · 길이: 짧은 것(180초 이하)"])
        self.assertEqual([line for line in head["new"] if line not in added and line != grid[0]], head["old"])
        self.assertEqual(sorted(set(js["new"]) - set(js["old"])), ["grid", "length", "profile"])  # grid: 151bba5
        self.assertEqual((js["new"]["profile"], js["new"]["length"]), ("vertical-short", "short"))

    def test_scorecard_without_references(self):
        old, new = self.both("score", "{out}/ours")
        self.assert_old_lines_kept(old.stdout, new.stdout)

    def test_other_commands_keep_their_json_and_text(self):
        roi, ink = self.truth["caption_roi"], self.truth["ink_min"]
        commands = [
            ("probe.txt", ["probe", self.clip]),
            ("scan.json", ["scan", self.clip, "-o", "{out}/scan.json"]),
            ("audio.json", ["audio", self.clip, "-o", "{out}/audio.json"]),
            ("roi.json", ["roi", self.clip, "--crop", roi, "--ink-min", ink, "--list", "-o", "{out}/roi.json"]),
            ("bbox.json", ["bbox", self.clip, "--crop", roi, "--ink-min", ink, "-o", "{out}/bbox.json"]),
            ("colors.json", ["colors", self.clip, "--n", 6, "-o", "{out}/colors.json"]),
            ("contrast.json", ["contrast", self.clip, "--at", "1.0,3.0", "--crop", roi, "-o", "{out}/contrast.json"]),
            ("layout.json", ["layout", self.clip, "--json", "{out}/layout.json"]),
            ("shots.json", ["shots", "{out}/ours", "-o", "{out}/shots.md"]),
            ("sync.json", ["sync", "--captions", "{out}/ours/measure.json", "--speech", "{out}/audio.json",
                           "-o", "{out}/sync.json"]),
        ]
        for name, args in commands:
            with self.subTest(command=args[0]):
                old, new = self.both(*args)
                self.assert_old_lines_kept(old.stdout, new.stdout)
                if name.endswith(".json"):
                    self.assert_json_kept(name)

    def test_errors_keep_their_message_and_exit_code(self):
        old, new = self.both("roi", self.clip, "--crop", "0:0:9999:10", ok=False)
        self.assertEqual((new.returncode, new.stderr), (old.returncode, old.stderr))
        self.assertEqual(old.returncode, 2)


class VerticalSafeZoneDefaults(Pair):
    """bbox and still read the safe zone from the vertical-short profile now; the original had it as an option default."""

    def test_bbox_whole_frame_is_the_same(self):
        old, new = self.both("bbox", self.clip, "--ink-min", self.truth["ink_min"], "-o", "{out}/bbox-full.json")
        self.assertEqual(self.norm(new.stdout), self.norm(old.stdout))
        self.assertIn("넘음  아래 띠", new.stdout)
        self.assert_json_kept("bbox-full.json")

    def test_bbox_with_an_explicit_safe_zone_is_the_same(self):
        old, new = self.both("bbox", self.clip, "--ink-min", self.truth["ink_min"], "--safe-zone", "0.1,0.1,0.1,0.1,0.5",
                             "-o", "{out}/bbox-zone.json")
        self.assertEqual(self.norm(new.stdout), self.norm(old.stdout))
        self.assert_json_kept("bbox-zone.json")

    def test_still_with_safe_bands_is_the_same_picture(self):
        old, new = self.both("still", self.clip, "--at", 1.0, "--safe", "--grid", "-o", "{out}/still.png")
        self.assertEqual(self.norm(new.stdout), self.norm(old.stdout))
        with open(os.path.join(self.dirs["old"], "still.png"), "rb") as f:
            old_png = f.read()
        with open(os.path.join(self.dirs["new"], "still.png"), "rb") as f:
            self.assertEqual(f.read(), old_png)



class BlackFirstFrame(unittest.TestCase):
    """'The first frame must not be black' moved from the code into the profile; a short vertical video is judged as before."""

    def test_black_first_frame_is_judged_as_before(self):
        d = H.tmp(self)
        old_kit = checkout_original(os.path.join(d, "original"))
        new_kit = os.path.join(H.SCRIPTS, "shorts_kit.py")
        clip = os.path.join(d, "black-first.mp4")            # 0.5 s of black, then two grey scenes
        H.solid_scenes(clip, [(0.5, "black"), (1.5, "0x808080"), (1.0, "0x4060a0")],
                       audio="sine=frequency=440:sample_rate=48000")
        rows = {}
        for side, kit in (("old", old_kit), ("new", new_kit)):
            out = os.path.join(d, side)
            Pair.kit(kit, "measure", clip, "--out", out, "--no-sheet")
            Pair.kit(kit, "score", out, "-o", os.path.join(out, "score.md"))
            rows[side] = H.read_json(os.path.join(out, "score.json"))["universal"]
        self.assertEqual([r for r in rows["old"] if r["name"] == "첫 프레임"],
                         [{"group": "시작", "name": "첫 프레임", "value": "검정", "standard": "첫 프레임부터 그림이 보인다",
                           "verdict": "fail", "note": ""}])
        self.assertEqual(rows["new"], rows["old"])
        # a standards file made while the rule was in the code has no first_frame item: it judges as before, too
        Pair.kit(new_kit, "score", os.path.join(d, "new"), "--baseline", os.path.join(d, "original", "assets", "baseline.json"),
                 "-o", os.path.join(d, "new", "score-old-file.md"))
        self.assertEqual(H.read_json(os.path.join(d, "new", "score-old-file.json"))["universal"], rows["old"])



if __name__ == "__main__":
    unittest.main()
