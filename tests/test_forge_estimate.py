"""video-forge estimate.py: the mode card and round table of design 8.4 with time estimates. Without a bench file the
machine times are the design's [estimate] values marked "about"; with one they are computed from the measured speed and
the formula is in --json. custom sums the rounds turned on; --timing scales the remaining estimates by actual/estimate."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

from tests import helpers as H

ESTIMATE = os.path.join(H.REPO, "skills", "video-forge", "scripts", "estimate.py")

# made-up speeds in the shape of forge/bench.json
BENCH = {
    "schema": "video-forge-bench/1",
    "machine": {"cpu_count": 4},
    "results": [
        {"family": "flat2d", "canvas": {"name": "vertical", "w": 1080, "h": 1920, "fps": 30}, "scale": 1.0,
         "per_frame_ms": 100.0, "startup_s": 0.5},
        {"family": "flat2d", "canvas": {"name": "vertical", "w": 1080, "h": 1920, "fps": 30}, "scale": 0.5,
         "per_frame_ms": 50.0, "startup_s": 0.5},
        {"family": "three3d", "canvas": {"name": "vertical", "w": 1080, "h": 1920, "fps": 30}, "scale": 0.5,
         "per_frame_ms": 80.0, "startup_s": 0.5},
    ],
}


def run(*args, ok=True):
    p = subprocess.run([sys.executable, "-I", ESTIMATE] + [str(a) for a in args], stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
    if ok and p.returncode != 0:
        raise AssertionError("exit %d: %s" % (p.returncode, p.stderr))
    return p


class EstimateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = os.path.join(self.tmp.name, "bench.json")
        with open(self.bench, "w", encoding="utf-8") as f:
            json.dump(BENCH, f)

    def tearDown(self):
        self.tmp.cleanup()

    def card(self, *args):
        return json.loads(run("card", "--json", *args).stdout)

    def test_card_without_bench_is_about(self):
        c = self.card()
        self.assertFalse(c["bench"])
        modes = {m["mode"]: m for m in c["modes"]}
        self.assertEqual(set(modes), {"fast", "normal", "custom"})
        self.assertEqual(modes["fast"]["rounds"], ["R0", "R1", "R2", "R3", "R7"])
        self.assertEqual(modes["normal"]["rounds"], ["R0", "R1", "R2", "R3", "R4", "R5", "R6", "R7"])
        self.assertEqual(modes["normal"]["human_min"], [40, 60])
        self.assertEqual(modes["normal"]["answers"], [14, 17])
        self.assertEqual(modes["fast"]["answers"], [7, 9])
        self.assertTrue(modes["normal"]["about"])
        rounds = {r["round"]: r for r in c["rounds"]}
        self.assertEqual(len(rounds), 8)
        self.assertEqual(rounds["R4"]["kind"], "sample")
        self.assertTrue(rounds["R4"]["machine"]["about"])
        self.assertFalse(rounds["R4"]["on"]["fast"])
        self.assertTrue(rounds["R7"]["on"]["fast"])
        text = run("card").stdout
        self.assertIn("about", text)
        self.assertIn("fast", text)

    def test_card_with_bench_computes_machine_time(self):
        c = self.card("--bench", self.bench)
        self.assertTrue(c["bench"])
        r4 = {r["round"]: r for r in c["rounds"]}["R4"]
        self.assertFalse(r4["machine"]["about"])
        # 3 variants x 30 s x 30 fps x 50 ms + 3 x 0.5 s startup = 136.5 s
        self.assertAlmostEqual(r4["machine"]["s"], 136.5, places=1)
        self.assertIn("per_frame_ms", r4["machine"]["formula"])
        text = run("card", "--bench", self.bench, "--mode", "normal").stdout
        line = [x for x in text.splitlines() if x.lstrip().startswith("R4 ")]
        self.assertEqual(len(line), 1)
        self.assertNotIn("about", line[0])

    def test_3d_without_bench_has_no_number(self):
        r4 = {r["round"]: r for r in self.card("--family", "three3d")["rounds"]}["R4"]
        self.assertIsNone(r4["machine"]["s"])
        r4 = {r["round"]: r for r in self.card("--family", "three3d", "--bench", self.bench)["rounds"]}["R4"]
        self.assertAlmostEqual(r4["machine"]["s"], 3 * 30 * 30 * 0.080 + 1.5, places=1)

    def test_custom_sums_rounds(self):
        c = self.card("--bench", self.bench, "--mode", "custom", "--rounds", "R1,R4")
        sel = c["selected"]
        self.assertEqual(sel["mode"], "custom")
        self.assertEqual(sel["rounds"], ["R1", "R4"])
        rounds = {r["round"]: r for r in c["rounds"]}
        want = rounds["R1"]["machine"]["s"] * rounds["R1"]["passes"]["normal"] + rounds["R4"]["machine"]["s"]
        self.assertAlmostEqual(sel["machine_s"], want, places=1)
        h = rounds["R1"]["human_min"]
        self.assertGreaterEqual(sel["human_min"][0], h[0] + rounds["R4"]["human_min"][0])
        self.assertEqual(run("card", "--mode", "custom", ok=False).returncode, 2)
        self.assertEqual(run("card", "--mode", "custom", "--rounds", "R9", ok=False).returncode, 2)

    def state(self, st):
        work = os.path.join(self.tmp.name, "work")
        os.makedirs(work, exist_ok=True)
        with open(os.path.join(work, "state.json"), "w", encoding="utf-8") as f:
            json.dump(st, f)
        return work

    def test_card_reads_mode_and_rounds_from_work(self):
        work = self.state({"schema": "forge-state/1", "mode": "custom", "rounds": ["R1", "R4"]})
        sel = self.card("--work", work)["selected"]
        self.assertEqual((sel["mode"], sel["rounds"]), ("custom", ["R1", "R4"]))
        self.assertEqual(sel["from_work"], True)
        work = self.state({"schema": "forge-state/1", "mode": "normal", "rounds": list(
            ["R0", "R1", "R2", "R3", "R4", "R5", "R6", "R7"])})
        self.assertEqual(self.card("--work", work)["selected"]["mode"], "normal")
        # given options win over the state
        sel = self.card("--work", work, "--mode", "fast")["selected"]
        self.assertEqual(sel["mode"], "fast")
        self.assertIn("custom (R1 R4)", run("card", "--work", self.state({"mode": "custom", "rounds": ["R1", "R4"]}))
                      .stdout)
        # no state.json: fast, as before; a broken one is bad input
        empty = os.path.join(self.tmp.name, "empty")
        os.makedirs(empty)
        self.assertEqual(self.card("--work", empty)["selected"]["mode"], "fast")
        self.assertEqual(run("card", "--work", self.state({"mode": "custom", "rounds": ["R9"]}), ok=False).returncode,
                         2)

    def test_timing_scales_remaining(self):
        tl = os.path.join(self.tmp.name, "timing.jsonl")
        with open(tl, "w", encoding="utf-8") as f:
            f.write(json.dumps({"step": "measure", "start": "a", "end": "b", "est_s": 100, "actual_s": 200}) + "\n")
            f.write(json.dumps({"step": "R0", "start": "a", "end": "b", "est_s": 10, "actual_s": 20}) + "\n")
        base = self.card("--bench", self.bench, "--mode", "normal")
        c = self.card("--bench", self.bench, "--mode", "normal", "--timing", tl)
        self.assertAlmostEqual(c["timing"]["ratio"], 2.0)
        self.assertIn("R0", c["timing"]["done"])
        r4 = lambda d: {r["round"]: r for r in d["rounds"]}["R4"]["machine"]["s"]
        self.assertAlmostEqual(r4(c), 2 * r4(base), places=1)
        self.assertAlmostEqual(c["selected"]["remaining_machine_s"],
                               2 * (base["selected"]["machine_s"] - {r["round"]: r for r in base["rounds"]}["R0"]
                                    ["machine"]["s"]), places=1)

    def test_choices_are_seven(self):
        ch = json.loads(run("choices", "--json").stdout)
        self.assertEqual([c["choice"] for c in ch["choices"]],
                         ["mode", "episodes", "family", "length", "voice", "paid", "references"])
        for c in ch["choices"]:
            self.assertGreaterEqual(len(c["options"]), 2)
        ch = json.loads(run("choices", "--bench", self.bench, "--json").stdout)
        fam = {o["id"]: o for o in ch["choices"][2]["options"]}
        self.assertIsNotNone(fam["three3d"]["machine_s"])
        text = run("choices").stdout
        for name in ("mode", "episodes", "family", "length", "voice", "paid", "references"):
            self.assertIn(name, text)


if __name__ == "__main__":
    unittest.main()
