"""Format-skill narrate.py (Supertonic-3 adapter, one speed fit) and new_episode.py, run inside a compiled skill."""
import json
import os
import subprocess
import sys
import unittest

from tests import helpers as H

VF = os.path.join(H.REPO, "skills", "video-forge")
SHORT = os.path.join(VF, "evals", "manhole", "short")


def run(args, env=None, ok=None):
    e = dict(os.environ)
    e.pop("VF_NARRATE_FAKE", None)
    e.update(env or {})
    return subprocess.run([sys.executable, "-I"] + [str(x) for x in args], stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, env=e, timeout=600)


class Narrate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        cls.tmp = tempfile.mkdtemp(prefix="vf-narrate-")
        with open(os.path.join(SHORT, "format.json"), encoding="utf-8") as f:
            spec = json.load(f)
        spec["voice"]["knobs"].update({"voice_id": "F4", "speed": 0.96, "steps": 24})
        cls.spec_in = os.path.join(cls.tmp, "format.json")
        with open(cls.spec_in, "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False)
        cls.skill = os.path.join(cls.tmp, "skill")
        p = run([os.path.join(VF, "scripts", "compile.py"), cls.spec_in, "--sources", os.path.join(SHORT, "format.sources.json"),
                 "--out", cls.skill])
        assert p.returncode == 0, p.stderr

    @classmethod
    def tearDownClass(cls):
        import shutil
        shutil.rmtree(cls.tmp, True)

    def setUp(self):
        self.d = H.tmp(self)

    def s(self, *p):
        return os.path.join(self.skill, *p)

    def test_dry_run_carries_voice_speed_steps(self):
        p = run([self.s("scripts", "narrate.py"), os.path.join(SHORT, "script.json"), os.path.join(self.d, "v"), "--dry-run"])
        self.assertEqual(p.returncode, 0, p.stderr)
        cmd = p.stdout.splitlines()[0]
        for w in ("--voice F4", "--speed 0.96", "--steps 24", "--with supertonic", "--no-project", "HF_HUB_OFFLINE=1"):
            self.assertIn(w, cmd)
        vals = json.loads(p.stdout.splitlines()[1])
        self.assertEqual((vals["voice_id"], vals["speed"], vals["steps"]), ("F4", 0.96, 24))
        self.assertFalse(os.path.exists(os.path.join(self.d, "v")))

    def test_other_engine_exits_2(self):
        with open(self.s("format.json"), encoding="utf-8") as f:
            spec = json.load(f)
        spec["voice"]["knobs"]["engine"] = "other-tts"
        sp = os.path.join(self.d, "f.json")
        with open(sp, "w", encoding="utf-8") as f:
            json.dump(spec, f)
        p = run([self.s("scripts", "narrate.py"), os.path.join(SHORT, "script.json"), os.path.join(self.d, "v"), "--spec", sp])
        self.assertEqual(p.returncode, 2)
        self.assertIn("supertonic-3", p.stderr)

    def test_fit_corrects_the_speed_once(self):
        out = os.path.join(self.d, "v")
        p = run([self.s("scripts", "narrate.py"), os.path.join(SHORT, "script.json"), out, "--fit"],
                env={"VF_NARRATE_FAKE": "1", "VF_NARRATE_FAKE_CPS": "5"})
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(os.path.join(out, "narrate.json"), encoding="utf-8") as f:
            r = json.load(f)
        self.assertEqual(len(r["runs"]), 2)
        self.assertAlmostEqual(r["runs"][0]["chars_per_s"], 4.8, delta=0.05)
        self.assertAlmostEqual(r["speed_used"], 0.96 * 6.0 / r["runs"][0]["chars_per_s"], delta=0.01)
        self.assertTrue(r["in_target"])
        for n in ("narration_raw.wav", "sentences.json"):
            self.assertTrue(os.path.isfile(os.path.join(out, n)))
        # no --fit: one run, speed untouched
        out2 = os.path.join(self.d, "v2")
        run([self.s("scripts", "narrate.py"), os.path.join(SHORT, "script.json"), out2], env={"VF_NARRATE_FAKE": "1"})
        with open(os.path.join(out2, "narrate.json"), encoding="utf-8") as f:
            r = json.load(f)
        self.assertEqual([x["speed"] for x in r["runs"]], [0.96])

    def test_new_episode_frame_passes_build_timeline(self):
        ep = os.path.join(self.d, "episodes", "ep-001")
        p = run([self.s("scripts", "new_episode.py"), ep, "--title", "맨홀 뚜껑은|왜 둥글까?", "--sentences", "3"])
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(os.path.join(ep, "script.json"), encoding="utf-8") as f:
            sc = json.load(f)
        self.assertEqual(sc["title"], ["맨홀 뚜껑은", "왜 둥글까?"])
        with open(os.path.join(ep, "scene.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn("stage(tl)", js)
        self.assertIn("../runtime/stage.js", js)
        n = sum(len(s["n"].split()) for s in sc["scenes"])
        words = [{"word": "w%d" % i, "start": round(0.4 * i, 3), "end": round(0.4 * i + 0.3, 3)} for i in range(n)]
        wp = os.path.join(ep, "words.json")
        with open(wp, "w", encoding="utf-8") as f:
            json.dump({"words": words}, f)
        tl = os.path.join(ep, "timeline.json")
        p = run([self.s("scripts", "build_timeline.py"), os.path.join(ep, "script.json"), wp, tl, "--spec", self.s("format.json")])
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(tl, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["title"], ["맨홀 뚜껑은", "왜 둥글까?"])
        p = run([self.s("scripts", "new_episode.py"), ep, "--title", "a|b"])
        self.assertEqual(p.returncode, 1)

    def test_voice_json_records_the_choice_and_disclosure(self):
        with open(self.s("assets", "voice.json"), encoding="utf-8") as f:
            v = json.load(f)
        self.assertEqual((v["engine"], v["voice_id"], v["speed"], v["steps"]), ("supertonic-3", "F4", 0.96, 24))
        with open(self.s("format.json"), encoding="utf-8") as f:
            self.assertEqual(v["disclosure"], json.load(f)["packaging"]["rules"])

    def fake_spec(self, tune=None):
        with open(self.s("format.json"), encoding="utf-8") as f:
            spec = json.load(f)
        spec["voice"]["knobs"].update({"engine": "fake", "voice_id": "f220"})
        if tune is not None:
            spec["voice"]["knobs"]["tune"] = tune
        sp = os.path.join(self.d, "f-%d.json" % len(os.listdir(self.d)))
        with open(sp, "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False)
        return sp

    def narrate_fake(self, tune=None):
        out = os.path.join(self.d, "v-%d" % len(os.listdir(self.d)))
        sp = self.fake_spec(tune)
        p = run([self.s("scripts", "narrate.py"), os.path.join(SHORT, "script.json"), out, "--spec", sp],
                env={"VF_VOICE_FAKE": "1"})
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(os.path.join(out, "sentences.json"), encoding="utf-8") as f:
            sents = json.load(f)
        with open(os.path.join(out, "narrate.json"), encoding="utf-8") as f:
            rep = json.load(f)
        return out, sents, rep, sp

    @staticmethod
    def samples(out):
        import array
        import wave
        with wave.open(os.path.join(out, "narration_raw.wav"), "rb") as w:
            sr = w.getframerate()
            a = array.array("h")
            a.frombytes(w.readframes(w.getnframes()))
        return a, sr

    def test_tune_keeps_length_scales_pauses_and_moves_sentence_times(self):
        base, s0, r0, _ = self.narrate_fake()
        self.assertNotIn("tune", r0)
        out, s1, r1, sp = self.narrate_fake({"pitch_st": 2, "tilt_db": -3, "pause_scale": 1.5})
        self.assertEqual(r1["tune"]["pause_scale"], 1.5)
        self.assertEqual(r1["tune"]["pitch_st"], 2)
        self.assertIn(r1["tune"]["pitch_method"], ("rubberband", "asetrate+aresample+atempo"))
        self.assertEqual(len(s0), len(s1))
        self.assertGreater(len(s1), 1)
        # sentence lengths unchanged; every gap between two sentences x1.5; the lead unchanged
        self.assertAlmostEqual(s1[0]["start"], s0[0]["start"], delta=0.002)
        for a, b in zip(s0, s1):
            self.assertAlmostEqual(b["end"] - b["start"], a["end"] - a["start"], delta=0.002)
        for i in range(1, len(s0)):
            self.assertAlmostEqual(s1[i]["start"] - s1[i - 1]["end"], 1.5 * (s0[i]["start"] - s0[i - 1]["end"]), delta=0.002)
        a0, sr = self.samples(base)
        a1, _ = self.samples(out)
        added = sum(0.5 * (s0[i]["start"] - s0[i - 1]["end"]) for i in range(1, len(s0)))
        self.assertAlmostEqual(len(a1) / sr - len(a0) / sr, added, delta=0.01)
        # the sound sits where sentences.json says: loud inside each sentence, quiet in the middle of each gap
        for i, s in enumerate(s1):
            mid = int((s["start"] + s["end"]) / 2 * sr)
            self.assertGreater(max(abs(x) for x in a1[mid - 400: mid + 400]), 1000, s)
            if i:
                g = int((s1[i - 1]["end"] + s["start"]) / 2 * sr)
                self.assertLess(max(abs(x) for x in a1[g - 200: g + 200]), 300, s)
        # the spec with the tune still validates
        p = run([self.s("scripts", "spec.py"), "validate", sp])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    @unittest.skipUnless(H.HAVE_NUMPY, "needs numpy (run tools/test.sh full)")
    def test_tuned_pitch_is_measured_up_two_semitones(self):
        out, s1, _, _ = self.narrate_fake({"pitch_st": 2})
        words = os.path.join(self.d, "w.json")
        with open(words, "w", encoding="utf-8") as f:
            json.dump([{"word": "x" * max(1, s["chars"]), "start": s["start"], "end": s["end"]} for s in s1], f)
        p = subprocess.run([sys.executable, "-I", os.path.join(H.SCRIPTS, "sound_kit.py"), "voice",
                            os.path.join(out, "narration_raw.wav"), "--words", words, "--json"],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=600)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertAlmostEqual(json.loads(p.stdout)["f0"]["median_hz"], 220 * 2 ** (2 / 12), delta=4)

    def test_tune_out_of_bounds_fails_validation(self):
        sp = self.fake_spec({"pitch_st": 5})
        p = run([self.s("scripts", "spec.py"), "validate", sp])
        self.assertEqual(p.returncode, 1)
        self.assertIn("/voice/knobs/tune/pitch_st", p.stdout)

    def test_voice_engines_ships_with_the_skill(self):
        self.assertTrue(os.path.isfile(self.s("scripts", "voice_engines.py")))
        out, _, rep, _ = self.narrate_fake()
        self.assertEqual(rep["engine"], "fake")

    @unittest.skipUnless(os.environ.get("VM_HEAVY") == "1", "VM_HEAVY=1 runs the real speech engine")
    def test_real_synthesis_of_one_sentence(self):
        sp = os.path.join(self.d, "script.json")
        with open(sp, "w", encoding="utf-8") as f:
            json.dump({"id": "x", "scenes": [{"ev": "a", "n": "맨홀 뚜껑은 둥글다.", "caps": [[3, "맨홀 뚜껑은 둥글다."]]}]}, f,
                      ensure_ascii=False)
        out = os.path.join(self.d, "v")
        p = run([self.s("scripts", "narrate.py"), sp, out])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertGreater(os.path.getsize(os.path.join(out, "narration_raw.wav")), 10000)


if __name__ == "__main__":
    unittest.main()
