"""video-forge intake.py: the eleven input fields of design 6.1 (given | recommend | none | empty), questions for the
empty ones (references missing stops with exit 1), the "one or two videos" warning, status from state.json,
timing.jsonl and rounds/, and timing rows."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

from tests import helpers as H

INTAKE = os.path.join(H.REPO, "skills", "video-forge", "scripts", "intake.py")
FIELDS = ["references", "test_topics", "character", "voice", "music", "font", "color", "sfx", "budget", "mode",
          "likeness"]


def run(*args, ok=True):
    p = subprocess.run([sys.executable, "-I", INTAKE] + [str(a) for a in args], stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
    if ok and p.returncode != 0:
        raise AssertionError("exit %d: %s" % (p.returncode, p.stderr))
    return p


class IntakeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = os.path.join(self.tmp.name, "work")

    def tearDown(self):
        self.tmp.cleanup()

    def answers(self, d):
        p = os.path.join(self.tmp.name, "answers.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f)
        return p

    def load(self, name):
        with open(os.path.join(self.work, name), encoding="utf-8") as f:
            return json.load(f)

    def test_new_makes_eleven_fields(self):
        a = self.answers({"references": ["a.mp4", "b.mp4", "c.mp4"], "test_topics": ["Why manhole covers are round"],
                          "music": {"state": "none"}, "character": {"state": "recommend"}, "mode": "normal"})
        run("new", self.work, "--answers", a, "--by", "stand-in")
        d = self.load("intake.json")
        self.assertEqual(sorted(d["fields"]), sorted(FIELDS))
        f = d["fields"]
        self.assertEqual(f["references"]["state"], "given")
        self.assertEqual(f["references"]["by"], "stand-in")
        self.assertEqual(f["music"]["state"], "none")
        self.assertEqual(f["character"]["state"], "recommend")
        self.assertEqual(f["font"]["state"], "empty")
        self.assertIn("at", f["references"])
        st = self.load("state.json")
        self.assertEqual(st["mode"], "normal")
        self.assertEqual(st["rounds"], ["R0", "R1", "R2", "R3", "R4", "R5", "R6", "R7"])

    def test_new_rejects_unknown_field(self):
        a = self.answers({"refs": ["a.mp4"]})
        self.assertEqual(run("new", self.work, "--answers", a, ok=False).returncode, 2)

    def test_missing_without_references_stops(self):
        run("new", self.work)
        p = run("missing", self.work, ok=False)
        self.assertEqual(p.returncode, 1)
        self.assertIn("references", p.stderr + p.stdout)

    def test_missing_registers_questions_with_defaults(self):
        a = self.answers({"references": ["a.mp4", "b.mp4", "c.mp4"], "font": "x.ttf"})
        run("new", self.work, "--answers", a)
        out = json.loads(run("missing", self.work, "--json").stdout)
        fields = [q["field"] for q in out["questions"]]
        self.assertNotIn("references", fields)
        self.assertNotIn("font", fields)
        for name in ("test_topics", "budget", "mode", "likeness", "music"):
            self.assertIn(name, fields)
        reg = {q["field"]: q for q in self.load("questions.json")["questions"]}
        self.assertEqual(reg["mode"]["default"], "fast")
        self.assertEqual(reg["budget"]["default"], "default")
        self.assertEqual(reg["likeness"]["default"], "default")
        self.assertEqual(reg["mode"]["trigger"], "intake")
        for q in reg.values():
            self.assertTrue(2 <= len(q["options"]) <= 4)
        # running again does not duplicate
        run("missing", self.work, "--json")
        self.assertEqual(len(self.load("questions.json")["questions"]), len(reg))

    def test_one_or_two_references_warn(self):
        a = self.answers({"references": ["a.mp4", "b.mp4"]})
        p = run("new", self.work, "--answers", a)
        self.assertIn("one or two", p.stderr + p.stdout)
        self.assertTrue(self.load("intake.json")["warnings"])
        out = json.loads(run("missing", self.work, "--json").stdout)
        self.assertIn("few_refs", [q["trigger"] for q in out["questions"]])

    def test_set_and_clear(self):
        run("new", self.work)
        run("set", self.work, "voice", "--value", '{"engine": "supertonic"}', "--by", "human")
        f = self.load("intake.json")["fields"]["voice"]
        self.assertEqual((f["state"], f["value"], f["by"]), ("given", {"engine": "supertonic"}, "human"))
        run("set", self.work, "voice", "--none")
        self.assertEqual(self.load("intake.json")["fields"]["voice"]["state"], "none")
        run("set", self.work, "mode", "--value", '"custom"', "--rounds", "R1,R4")
        self.assertEqual(self.load("state.json")["rounds"], ["R1", "R4"])
        self.assertEqual(run("set", self.work, "mode", "--value", '"slow"', ok=False).returncode, 2)
        run("set", self.work, "voice", "--clear")
        self.assertEqual(self.load("intake.json")["fields"]["voice"]["state"], "empty")

    def test_refused_set_writes_nothing(self):
        def files():
            out = {}
            for n in ("intake.json", "state.json"):
                with open(os.path.join(self.work, n), "rb") as f:
                    out[n] = f.read()
            return out
        run("new", self.work)
        before = files()
        p = run("set", self.work, "mode", "--value", '"custom"', ok=False)    # custom needs --rounds
        self.assertEqual(p.returncode, 2)
        self.assertEqual(files(), before)
        self.assertEqual(self.load("intake.json")["fields"]["mode"]["state"], "empty")
        a = self.answers({"references": ["a.mp4", "b.mp4", "c.mp4"], "mode": "custom"})
        other = os.path.join(self.tmp.name, "w2")
        self.assertEqual(run("new", other, "--answers", a, ok=False).returncode, 2)
        self.assertFalse(os.path.exists(os.path.join(other, "intake.json")))

    def test_time_and_status(self):
        a = self.answers({"references": ["a.mp4", "b.mp4", "c.mp4"]})
        run("new", self.work, "--answers", a)
        run("time", self.work, "prepare", "start", "--est-s", "60", "--at", "2026-12-15T10:00:00+09:00")
        run("time", self.work, "prepare", "end", "--at", "2026-12-15T10:02:00+09:00")
        run("time", self.work, "intake", "start", "--est-s", "300", "--at", "2026-12-15T10:02:00+09:00")
        with open(os.path.join(self.work, "timing.jsonl"), encoding="utf-8") as f:
            rows = [json.loads(x) for x in f]
        done = [r for r in rows if r["step"] == "prepare" and r.get("end")][-1]
        self.assertEqual(done["actual_s"], 120)
        self.assertEqual(done["est_s"], 60)
        self.assertEqual(run("time", self.work, "measure", "end", ok=False).returncode, 2)
        os.makedirs(os.path.join(self.work, "rounds", "R00-direction"))
        with open(os.path.join(self.work, "rounds", "R00-direction", "record.json"), "w") as f:
            json.dump({"round": "R00"}, f)
        os.makedirs(os.path.join(self.work, "rounds", "R01-frame"))
        st = json.loads(run("status", self.work, "--json").stdout)
        self.assertEqual(st["done_steps"], ["prepare"])
        self.assertEqual(st["running_steps"], ["intake"])
        self.assertEqual(st["next_step"], "intake")
        self.assertEqual(st["rounds_done"], ["R0"])
        self.assertEqual(st["next_round"], "R1")
        self.assertEqual(st["mode"], "fast")
        self.assertIn("next", run("status", self.work).stdout)

    def test_status_counts_rounds_closed_without_a_round_and_steps_not_logged(self):
        # R0 closed by questions.py answer/default (no record.json), R3 closed by a given voice in the sources;
        # a step never logged before a later logged one is "not logged", not the next step
        a = self.answers({"references": ["a.mp4", "b.mp4", "c.mp4"]})
        run("new", self.work, "--answers", a)
        for step in ("prepare", "measure", "solve"):
            run("time", self.work, step, "start")
            run("time", self.work, step, "end")
        with open(os.path.join(self.work, "state.json"), encoding="utf-8") as f:
            state = json.load(f)
        state["rounds"] = ["R0", "R1", "R3"]
        with open(os.path.join(self.work, "state.json"), "w", encoding="utf-8") as f:
            json.dump(state, f)
        with open(os.path.join(self.work, "questions.json"), "w", encoding="utf-8") as f:
            json.dump({"questions": [{"id": "Q01", "status": "default"}, {"id": "Q02", "status": "answered"}]}, f)
        os.makedirs(os.path.join(self.work, "spec"))
        with open(os.path.join(self.work, "spec", "sources.json"), "w", encoding="utf-8") as f:
            json.dump({"/voice/knobs/voice_id": {"kind": "knob", "src": "given", "by": "human"}}, f)
        st = json.loads(run("status", self.work, "--json").stdout)
        self.assertEqual(st["next_step"], "direction")
        self.assertEqual(st["not_logged_steps"], ["intake"])
        self.assertEqual(st["rounds_closed"], {"R0": "questions", "R3": "voice given"})
        self.assertEqual(st["next_round"], "R1")
        out = run("status", self.work).stdout
        self.assertIn("not logged: intake", out)
        self.assertIn("R0 (questions)", out)


if __name__ == "__main__":
    unittest.main()
