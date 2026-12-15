"""video-forge validate.py: prompt builds a clean run folder and TASK.md; grade re-scores with the shipped copy,
scans for out-of-folder tools and writes validate.json. A tiny fake format skill stands in for a real one."""
import json
import os
import subprocess
import sys
import unittest

from tests import helpers as H

VALIDATE = os.path.join(H.REPO, "skills", "video-forge", "scripts", "validate.py")

FAKE_CHECK = '''import json, os, sys
a = sys.argv[1:]
if a[0] == "measure":
    out = a[a.index("--out") + 1]
    os.makedirs(out, exist_ok=True)
    with open(a[1], "rb") as f:
        data = f.read()
    bad, unm, alw, dfc = data.count(b"BAD"), data.count(b"UNM"), data.count(b"ALW"), data.count(b"DEF")
    with open(os.path.join(out, "measure.json"), "w") as f:
        json.dump({"measurer": {"name": "video-measure", "version": "0.1.0"}, "bad": bad, "unm": unm, "alw": alw, "dfc": dfc,
                   "sec": data.count(b"SEC")}, f)
    sys.exit(0)
if a[0] == "measure-sections":
    out = a[a.index("--out") + 1]
    with open(a[a.index("--timeline") + 1]) as f:
        tl = json.load(f)
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "sections.json"), "w") as f:
        json.dump({"sections": tl["sections"], "skipped": [], "measured": [s["kind"] for s in tl["sections"]]}, f)
    print("SECTIONS " + " ".join(a[1:]))
    sys.exit(0)
if a[0] == "score":
    with open(os.path.join(a[1], "measure.json")) as f:
        m = json.load(f)
    bad, unm, alw, dfc = m["bad"], m.get("unm", 0), m.get("alw", 0), m.get("dfc", 0)
    if not os.path.isfile(os.path.join(a[1], "sections", "sections.json")):
        unm += m.get("sec", 0)                  # section rows with no section measurement
    rows = [{"metric": "true_peak_dbtp:profile_max", "verdict": "fail", "defect": True}] * dfc
    bad += dfc                                  # result.fail counts the defect rows too, as check.py does
    res = {"pass": 3 - min(bad, 3), "caution": 0, "fail": bad, "allowed": alw, "no_target": 0, "unmeasured": unm}
    if "--json" in a:
        with open(a[a.index("--json") + 1], "w") as f:
            json.dump({"rows": rows, "result": res}, f)
    print("RESULT pass=%d caution=0 fail=%d allowed=%d no_target=0 unmeasured=%d" % (res["pass"], bad, alw, unm))
    sys.exit(0)
sys.exit(2)
'''


def py(*args):
    return subprocess.run([sys.executable, "-I", VALIDATE] + [str(a) for a in args], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=120)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


class Base(unittest.TestCase):
    def setUp(self):
        self.d = H.tmp(self, "vf-validate-")
        # forbidden words sit in the source path on purpose: TASK.md must not carry them
        self.skill = os.path.join(self.d, "hanwoo-skills", "video-forge", "fake-short")
        write(os.path.join(self.skill, "SKILL.md"), "# fake short\n\nRun scripts/check.py.\n")
        write(os.path.join(self.skill, "PROVENANCE.md"), "measurer copied from skills/video-measure/scripts\n")
        write(os.path.join(self.skill, "reference", "targets.json"), json.dumps({"targets": {"x": [0, 1]}}))
        write(os.path.join(self.skill, "measure", "VERSION"), "0.1.0\n")
        write(os.path.join(self.skill, "scripts", "check.py"), FAKE_CHECK)
        write(os.path.join(self.skill, "scripts", "__pycache__", "check.cpython.pyc"), "x")
        write(os.path.join(self.skill, "episodes", "old", "final.webm"), "OLD")
        self.script = write(os.path.join(self.d, "video-measure", "moon.json"), json.dumps({"title": "moon"}))
        self.run_dir = os.path.join(self.d, "run")

    def prompt(self, *extra, ok=True):
        p = py("prompt", "--skill", self.skill, "--script", self.script, "--out", self.run_dir, *extra)
        if ok:
            self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        return p

    def task(self):
        with open(os.path.join(self.run_dir, "TASK.md"), encoding="utf-8") as f:
            return f.read()


class Prompt(Base):
    def test_makes_run_folder(self):
        self.prompt()
        r = self.run_dir
        self.assertTrue(os.path.isfile(os.path.join(r, "fake-short", "SKILL.md")))
        self.assertTrue(os.path.isfile(os.path.join(r, "fake-short", "scripts", "check.py")))
        self.assertTrue(os.path.isfile(os.path.join(r, "moon.json")))
        self.assertFalse(os.path.exists(os.path.join(r, "fake-short", "scripts", "__pycache__")))
        self.assertFalse(os.path.exists(os.path.join(r, "fake-short", "episodes")))
        with open(os.path.join(r, "prompt.json"), encoding="utf-8") as f:
            pj = json.load(f)
        self.assertEqual(pj["skill"], "fake-short")
        self.assertEqual(pj["script"], "moon.json")
        self.assertIn("fake-short/SKILL.md", pj["hashes"])

    def test_task_text(self):
        self.prompt()
        t = self.task()
        for word in ("video-forge", "video-measure", "hanwoo-skills"):
            self.assertNotIn(word, t)
        self.assertNotIn(self.d + os.sep + "hanwoo", t)
        rest = t.replace(os.path.abspath(self.run_dir), "")
        for root in ("/home/", "/Users/", "/tmp/"):
            self.assertNotIn(root, rest)
        self.assertIn("fake-short/SKILL.md", t)
        self.assertIn("moon.json", t)
        self.assertIn("fake-short/episodes/ep-001/final.webm", t)
        self.assertIn("scorecard.json", t)
        self.assertIn("rm", t)
        self.assertIn("cd", t)
        self.assertIn("heredoc", t)
        self.assertIn("question", t.lower())
        self.assertNotIn("lock runner", t.lower())

    def test_lock_runner(self):
        self.prompt("--lock-runner", "/opt/q/run_locked.sh")
        t = self.task()
        self.assertIn("/opt/q/run_locked.sh", t)
        self.assertIn("render", t)

    def test_refuses_non_empty_out(self):
        write(os.path.join(self.run_dir, "x.txt"), "x")
        p = self.prompt(ok=False)
        self.assertEqual(p.returncode, 3)

    def test_refuses_run_folder_named_after_a_tool(self):
        for name in ("video-forge-run", "video-measure", "hanwoo-skills-g4"):
            out = os.path.join(self.d, "runs", name, "r1")
            p = py("prompt", "--skill", self.skill, "--script", self.script, "--out", out)
            self.assertEqual(p.returncode, 2, name + p.stdout + p.stderr)
            self.assertFalse(os.path.exists(out))

    def test_bad_inputs(self):
        p = py("prompt", "--skill", os.path.join(self.d, "nope"), "--script", self.script, "--out", self.run_dir)
        self.assertEqual(p.returncode, 2)
        p = py("prompt", "--skill", self.skill, "--script", os.path.join(self.d, "nope.json"), "--out", self.run_dir)
        self.assertEqual(p.returncode, 2)


class Grade(Base):
    def setUp(self):
        super().setUp()
        self.prompt()
        self.ep = os.path.join(self.run_dir, "fake-short", "episodes", "ep-001")

    def make_episode(self, video="GOOD", claimed_fail=0, log="python3 -I scripts/check.py measure final.webm\n"):
        write(os.path.join(self.ep, "final.webm"), video)
        write(os.path.join(self.ep, "measure", "measure.json"),
              json.dumps({"measurer": {"name": "video-measure", "version": "0.1.0"}, "bad": claimed_fail}))
        write(os.path.join(self.ep, "scorecard.json"),
              json.dumps({"rows": [], "result": {"pass": 3, "fail": claimed_fail, "no_target": 0, "unmeasured": 0}}))
        write(os.path.join(self.run_dir, "logs", "commands.txt"), log)

    def grade(self, *extra):
        p = py("grade", "--run", self.run_dir, *extra)
        vj = os.path.join(self.run_dir, "validate.json")
        data = None
        if os.path.isfile(vj):
            with open(vj, encoding="utf-8") as f:
                data = json.load(f)
        return p, data

    def checks(self, data):
        return {c["name"]: c["ok"] for c in data["checks"]}

    def test_pass(self):
        self.make_episode()
        p, data = self.grade()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.stdout.strip().splitlines()[-1], "VALIDATE PASS fail=0 allowed=0 caution=0 defects=0 unmeasured=0")
        self.assertIs(data["pass"], True)
        self.assertEqual(data["fail"], 0)
        for c in data["checks"]:
            self.assertIsInstance(c["name"], str)
            self.assertIsInstance(c["ok"], bool)
            self.assertIsInstance(c["detail"], str)
        self.assertTrue(all(self.checks(data).values()))

    def test_rescore_catches_false_claim(self):
        self.make_episode(video="BAD BAD", claimed_fail=0)
        p, data = self.grade()
        self.assertEqual(p.returncode, 1)
        self.assertEqual(p.stdout.strip().splitlines()[-1], "VALIDATE FAIL fail=2 allowed=0 caution=0 defects=0 unmeasured=0")
        self.assertIs(data["pass"], False)
        self.assertEqual(data["fail"], 2)
        self.assertFalse(self.checks(data)["rescore"])

    def test_unmeasured_target_rows_fail_the_rescore(self):
        self.make_episode(video="GOOD UNM")
        p, data = self.grade()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(p.stdout.strip().splitlines()[-1], "VALIDATE FAIL fail=0 allowed=0 caution=0 defects=0 unmeasured=1")
        self.assertFalse(self.checks(data)["rescore"])

    def test_fail_up_to_allowed_passes(self):
        self.make_episode(video="GOOD BAD ALW", claimed_fail=0)
        p, data = self.grade()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.stdout.strip().splitlines()[-1], "VALIDATE PASS fail=1 allowed=1 caution=0 defects=0 unmeasured=0")
        self.assertEqual((data["fail"], data["allowed"], data["defects"]), (1, 1, 0))
        self.make_episode(video="GOOD BAD BAD ALW", claimed_fail=0)
        p, data = self.grade()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(p.stdout.strip().splitlines()[-1], "VALIDATE FAIL fail=2 allowed=1 caution=0 defects=0 unmeasured=0")
        self.assertFalse(self.checks(data)["rescore"])

    def test_defect_row_fails_as_a_defect_not_a_target_fail(self):
        self.make_episode(video="GOOD DEF ALW", claimed_fail=0)
        p, data = self.grade()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(p.stdout.strip().splitlines()[-1], "VALIDATE FAIL fail=0 allowed=1 caution=0 defects=1 unmeasured=0")
        self.assertEqual((data["fail"], data["defects"]), (0, 1))
        self.assertFalse(self.checks(data)["rescore"])

    def test_agents_scorecard_is_counted_like_the_rescore(self):
        # the agent's own scorecard: one defect row in result.fail, allowed 1 -> still not a pass (defect)
        self.make_episode()
        card = os.path.join(self.ep, "scorecard.json")
        with open(card, "w", encoding="utf-8") as f:
            json.dump({"rows": [{"metric": "true_peak_dbtp:profile_max", "verdict": "fail", "defect": True}],
                       "result": {"pass": 3, "fail": 1, "allowed": 1, "no_target": 0, "unmeasured": 0}}, f)
        p, data = self.grade()
        self.assertFalse(self.checks(data)["scorecard"], p.stdout)
        self.assertIn("fail=0 allowed=1 defects=1", p.stdout)
        with open(card, "w", encoding="utf-8") as f:
            json.dump({"rows": [], "result": {"pass": 3, "fail": 1, "allowed": 1, "no_target": 0, "unmeasured": 0}}, f)
        p, data = self.grade()
        self.assertTrue(self.checks(data)["scorecard"], p.stdout)

    def long_skill(self):
        fmt = os.path.join(self.run_dir, "fake-short", "format.json")
        with open(fmt, "w", encoding="utf-8") as f:
            json.dump({"rhythm": {"targets": {"by_section": {"intro": {"calm_share": [0.4, 0.6]}}}}}, f)

    def test_fresh_measure_measures_the_sections(self):
        self.long_skill()
        self.make_episode(video="GOOD SEC")
        write(os.path.join(self.ep, "timeline.json"), json.dumps({"duration": 9, "sections": [{"kind": "intro", "start": 0}]}))
        p, data = self.grade()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.stdout.strip().splitlines()[-1], "VALIDATE PASS fail=0 allowed=0 caution=0 defects=0 unmeasured=0")
        self.assertTrue(os.path.isfile(os.path.join(self.run_dir, ".grade", "measure", "sections", "sections.json")))
        self.assertIn("sections measured from", p.stdout)

    def test_fresh_measure_without_a_timeline_leaves_the_sections_unmeasured(self):
        self.long_skill()
        self.make_episode(video="GOOD SEC")
        p, data = self.grade()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(p.stdout.strip().splitlines()[-1], "VALIDATE FAIL fail=0 allowed=0 caution=0 defects=0 unmeasured=1")
        self.assertIn("no timeline.json beside the video", p.stdout)

    def test_short_format_measures_no_sections(self):
        self.make_episode(video="GOOD")
        write(os.path.join(self.ep, "timeline.json"), json.dumps({"sections": [{"kind": "intro", "start": 0}]}))
        p, data = self.grade()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.run_dir, ".grade", "measure", "sections")))

    def test_copied_example_is_not_the_agents_work(self):
        # the skill ships an approved example episode; a run where the agent made nothing must not pass on it
        write(os.path.join(self.skill, "examples", "ep-000", "final.webm"), "GOOD")
        write(os.path.join(self.skill, "examples", "ep-000", "scorecard.json"),
              json.dumps({"rows": [], "result": {"pass": 3, "fail": 0, "no_target": 0, "unmeasured": 0}}))
        run = os.path.join(self.d, "run2")
        p = py("prompt", "--skill", self.skill, "--script", self.script, "--out", run)
        self.assertEqual(p.returncode, 0, p.stderr)
        p = py("grade", "--run", run)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        with open(os.path.join(run, "validate.json"), encoding="utf-8") as f:
            c = self.checks(json.load(f))
        self.assertFalse(c["video"])
        self.assertFalse(c["scorecard"])

    def test_reuse_measure(self):
        self.make_episode(video="BAD", claimed_fail=0)
        p, data = self.grade("--measure", "reuse")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(data["fail"], 0)

    def test_outside_tool_trace(self):
        self.make_episode(log="python3 -I ~/.claude/skills/video-measure/scripts/shorts_kit.py measure x.webm\n")
        p, data = self.grade()
        self.assertEqual(p.returncode, 1)
        self.assertFalse(self.checks(data)["outside-tools"])
        self.assertTrue(self.checks(data)["rescore"])

    def test_modified_copy_is_scanned(self):
        self.make_episode()
        write(os.path.join(self.run_dir, "fake-short", "scripts", "helper.sh"),
              "python3 /srv/hanwoo-skills/tools/x.py\n")
        p, data = self.grade()
        self.assertEqual(p.returncode, 1)
        self.assertFalse(self.checks(data)["outside-tools"])

    def test_targets_changed(self):
        self.make_episode()
        write(os.path.join(self.run_dir, "fake-short", "reference", "targets.json"), json.dumps({"targets": {}}))
        p, data = self.grade()
        self.assertEqual(p.returncode, 1)
        self.assertFalse(self.checks(data)["measurer-intact"])

    def test_no_video(self):
        p, data = self.grade()
        self.assertEqual(p.returncode, 1)
        self.assertFalse(self.checks(data)["video"])
        self.assertGreater(data["fail"], 0)
        self.assertTrue(p.stdout.strip().splitlines()[-1].startswith("VALIDATE FAIL fail="))

    def test_bad_input(self):
        p = py("grade", "--run", os.path.join(self.d, "nope"))
        self.assertEqual(p.returncode, 2)
        empty = os.path.join(self.d, "empty")
        os.makedirs(empty)
        p = py("grade", "--run", empty)
        self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main()
