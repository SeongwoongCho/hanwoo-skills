"""video-forge questions.py: the question register (design 8.2). Triggers are the eight occasions of 8.2 (plus intake),
each question has 2-4 options, a recommendation, evidence paths, a default and a blocking flag. ask shows at most four
(blocking first); default closes unanswered questions with their default and marks them answered_by "default"."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

from tests import helpers as H

QUESTIONS = os.path.join(H.REPO, "skills", "video-forge", "scripts", "questions.py")


def run(*args, ok=True):
    p = subprocess.run([sys.executable, "-I", QUESTIONS] + [str(a) for a in args], stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
    if ok and p.returncode != 0:
        raise AssertionError("exit %d: %s" % (p.returncode, p.stderr))
    return p


class QuestionsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = os.path.join(self.tmp.name, "work")

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, trigger="refs_disagree", blocking=False, text="Cuts per minute range 2.8-11.7: range or one video?"):
        args = ["add", self.work, "--trigger", trigger, "--text", text, "--option", "range=Keep the range",
                "--option", "one=Follow one video", "--recommend", "range", "--default", "range",
                "--evidence", "refs/sheet.png"]
        if blocking:
            args.append("--blocking")
        return run(*args).stdout.strip()

    def load(self):
        with open(os.path.join(self.work, "questions.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_add_writes_register(self):
        qid = self.add()
        self.assertEqual(qid, "Q01")
        d = self.load()
        self.assertEqual(d["schema"], "forge-questions/1")
        q = d["questions"][0]
        self.assertEqual(q["trigger"], "refs_disagree")
        self.assertEqual([o["id"] for o in q["options"]], ["range", "one"])
        self.assertEqual(q["recommend"], "range")
        self.assertEqual(q["default"], "range")
        self.assertEqual(q["evidence"], ["refs/sheet.png"])
        self.assertFalse(q["blocking"])
        self.assertEqual(q["status"], "open")

    def test_triggers_are_the_eight_of_design(self):
        p = run("triggers", "--json")
        trig = json.loads(p.stdout)
        for t in ("refs_disagree", "refs_opposite", "unmeasured", "engine_gap", "multi_format", "rights",
                  "taste_conflict", "few_refs"):
            self.assertIn(t, trig)

    def test_bad_input_is_exit_2(self):
        base = ["add", self.work, "--text", "x", "--recommend", "a", "--default", "a"]
        self.assertEqual(run(*base, "--trigger", "whim", "--option", "a=A", "--option", "b=B", ok=False).returncode, 2)
        self.assertEqual(run(*base, "--trigger", "unmeasured", "--option", "a=A", ok=False).returncode, 2)
        five = []
        for k in "abcde":
            five += ["--option", "%s=%s" % (k, k.upper())]
        self.assertEqual(run(*base, "--trigger", "unmeasured", *five, ok=False).returncode, 2)
        self.assertEqual(run("add", self.work, "--trigger", "unmeasured", "--text", "x", "--option", "a=A",
                             "--option", "b=B", "--recommend", "z", "--default", "a", ok=False).returncode, 2)

    def test_ask_four_blocking_first(self):
        for _ in range(4):
            self.add()
        self.add(trigger="rights", blocking=True, text="Whose voice sample is this?")
        p = run("ask", self.work, "--json")
        asked = json.loads(p.stdout)
        self.assertEqual(len(asked), 4)
        self.assertEqual(asked[0]["id"], "Q05")
        self.assertTrue(asked[0]["blocking"])
        card = run("ask", self.work).stdout
        self.assertIn("Q05", card)
        self.assertIn("recommended", card)
        self.assertIn("refs/sheet.png", card)
        self.assertIn("if no answer", card)

    def test_ask_puts_other_triggers_before_intake(self):
        for f in ("music", "font", "color"):
            run("add", self.work, "--trigger", "intake", "--text", f + "?", "--option", "a=A", "--option", "b=B",
                "--recommend", "a", "--default", "a", "--field", f)
        self.add()                                   # Q04 refs_disagree
        self.add(trigger="multi_format", text="Which format?")   # Q05
        self.add(trigger="rights", blocking=True, text="Whose voice sample is this?")   # Q06
        asked = json.loads(run("ask", self.work, "--json").stdout)
        self.assertEqual([q["id"] for q in asked], ["Q06", "Q04", "Q05", "Q01"])

    def test_answer_and_default(self):
        self.add()
        self.add()
        self.add(trigger="rights", blocking=True)
        run("answer", self.work, "Q01", "one", "--by", "human")
        self.assertEqual(run("answer", self.work, "Q02", "nope", ok=False).returncode, 2)
        p = run("default", self.work, "--json")
        out = json.loads(p.stdout)
        self.assertEqual([q["id"] for q in out["closed"]], ["Q02"])
        self.assertEqual([q["id"] for q in out["open_blocking"]], ["Q03"])
        d = {q["id"]: q for q in self.load()["questions"]}
        self.assertEqual(d["Q01"]["answer"], "one")
        self.assertEqual(d["Q01"]["answered_by"], "human")
        self.assertEqual(d["Q02"]["answer"], "range")
        self.assertEqual(d["Q02"]["answered_by"], "default")
        self.assertEqual(d["Q03"]["status"], "open")
        # the "values no person chose" list for the provenance file
        self.assertEqual([q["id"] for q in out["unchosen"]], ["Q02"])
        out = json.loads(run("default", self.work, "--include-blocking", "--json").stdout)
        self.assertEqual([q["id"] for q in out["unchosen"]], ["Q02", "Q03"])
        self.assertEqual(json.loads(run("list", self.work, "--open", "--json").stdout), [])

    def test_answered_question_cannot_be_reanswered_by_default(self):
        self.add()
        run("answer", self.work, "Q01", "one", "--by", "stand-in")
        out = json.loads(run("default", self.work, "--json").stdout)
        self.assertEqual(out["closed"], [])
        self.assertEqual(self.load()["questions"][0]["answered_by"], "stand-in")


if __name__ == "__main__":
    unittest.main()
