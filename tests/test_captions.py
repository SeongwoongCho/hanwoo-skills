"""captions.py reads the canvas and the profile.

Vertical short-form input without any new option gives byte for byte what the script gave before: the goldens under
tests/fixtures/captions/golden/ were made by the unchanged script (commit 571df2c) from our own small fixtures. Landscape
and square have no built-in style default (the tool stops and names what is missing), the reading-speed standard comes
from the neighbouring video-measure profile file, and vertical-short default frame counts keep their length in seconds
at another fps.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import unittest

from tests import helpers as H

EDIT = os.path.join(H.REPO, "skills", "video-edit")
CAPTIONS = os.path.join(EDIT, "scripts", "captions.py")
FIX = os.path.join(H.REPO, "tests", "fixtures", "captions")
GOLDEN = os.path.join(FIX, "golden")
PROFILES = os.path.join(H.SKILL, "profiles")
NO_STYLE = "스타일 기본값이 없다(레퍼런스를 재야 한다)"
NO_STANDARD = "읽기 속도: 기준 없음"
SHORT_HOLD = "유지 시간 부족"
ENV = {"LC_ALL": "C.UTF-8", "COLUMNS": "80", "NO_COLOR": "1", "TERM": "dumb"}

# name, arguments (cwd = work folder: in/ holds the fixtures, o/ the outputs), files of o/ that are pinned
CASES = [
    ("plan_default", ["plan", "in/words.json", "-o", "o/plan.json"], ["plan.json", "plan.screens.txt"]),
    ("plan_fps60", ["plan", "in/words.json", "-o", "o/plan60.json", "--fps", "60"], ["plan60.json", "plan60.screens.txt"]),
    ("plan_emph", ["plan", "in/words.json", "-o", "o/emph.json", "--emphasis", "맨홀 뚜껑,둥근"], ["emph.json"]),
    ("check_plan", ["check", "o/plan.json", "-o", "o/check.json", "--md", "o/check.md"], ["check.json", "check.md"]),
    ("check_plan60", ["check", "o/plan60.json"], []),
    ("check_list", ["check", "in/list_hold.json", "-o", "o/check_list.json"], ["check_list.json"]),
    ("ass_default", ["ass", "o/emph.json", "-o", "o/default.ass"], ["default.ass", "default.times.json"]),
    ("ass_style", ["ass", "o/emph.json", "-o", "o/styled.ass", "--style", "in/style_vertical.json"], ["styled.ass"]),
    ("ass_highlight", ["ass", "o/emph.json", "-o", "o/hl.ass", "--mode", "highlight"], ["hl.ass"]),
    ("ass_print_style", ["ass", "o/plan.json", "-o", "o/ps.ass", "--print-style"], []),
    ("ass_list", ["ass", "in/list_hold.json", "-o", "o/list.ass"], ["list.ass"]),
    ("ass_plan60_style", ["ass", "o/plan60.json", "-o", "o/p60s.ass", "--style", "in/style_vertical.json"], ["p60s.ass"]),
]


def golden_name(fname):
    """.ass files are kept as .ass.txt (the repository tracks no subtitle files)."""
    return fname + ".txt" if fname.endswith(".ass") else fname


def run(script, args, cwd, env=None):
    """Run a captions.py as [python -I script *args] in cwd. Returns (exit code, stdout, stderr) with cwd -> <OUT>."""
    p = subprocess.run([sys.executable, "-I", script] + [str(a) for a in args], cwd=cwd, stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
                       env=dict(os.environ, **ENV, **(env or {})))
    out = p.stdout.decode("utf-8").replace(cwd, "<OUT>")
    err = p.stderr.decode("utf-8").replace(cwd, "<OUT>")
    return p.returncode, out, err


def work_folder(base):
    """base/in = every fixture file (not the goldens), base/o = empty."""
    os.makedirs(os.path.join(base, "o"))
    shutil.copytree(FIX, os.path.join(base, "in"), ignore=shutil.ignore_patterns("golden"))
    return base


def run_cases(script, base):
    """Run CASES in order in one work folder. Returns {case: {"exit.txt", "stdout.txt", "stderr.txt", pinned files}}."""
    res = {}
    for name, args, files in CASES:
        rc, out, err = run(script, args, base)
        got = {"exit.txt": "%d\n" % rc, "stdout.txt": out, "stderr.txt": err}
        for fname in files:
            path = os.path.join(base, "o", fname)
            got[golden_name(fname)] = read(path) if os.path.exists(path) else "(missing)"
        res[name] = got
    return res


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return path


class VerticalShortIsUnchanged(unittest.TestCase):
    """No new option: plan, check and ass give what the unchanged script gave."""

    @classmethod
    def setUpClass(cls):
        cls.base = work_folder(os.path.join(H.class_tmp(cls, "cap-"), "w"))
        cls.got = run_cases(CAPTIONS, cls.base)

    def test_outputs_match_the_goldens(self):
        self.assertTrue(os.path.isdir(GOLDEN), "goldens missing")
        for name, _, _ in CASES:
            for fname, text in sorted(self.got[name].items()):
                with self.subTest(case=name, file=fname):
                    self.assertEqual(text, read(os.path.join(GOLDEN, name, fname)))


if __name__ == "__main__":
    unittest.main()
