"""video-forge bench.py with a fake render.js (VIDEO_FORGE_RENDER_JS) and a fake samples tree (VIDEO_FORGE_SAMPLES)."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "skills" / "video-forge" / "scripts" / "bench.py"

# The fake prints render.js's done line (frame loop = frames / 60 s) unless FAKE_NODONE is set.
FAKE = """const a = process.argv[2];
if (a === 'probe') { process.stdout.write(JSON.stringify({node: 'v22.0.0', browser: {product: 'HeadlessChrome/1'}, ffmpeg: 'ffmpeg version 7'})); process.exit(0); }
const i = process.argv.indexOf('--to');
const to = parseFloat(process.argv[i + 1]);
if ((process.env.FAKE_FAIL || '') && process.argv.join(' ').includes(process.env.FAKE_FAIL)) { console.error('boom'); process.exit(1); }
console.log('frames...');
const n = Math.round(to * 30);
if (!process.env.FAKE_NODONE) console.log('done ' + n + ' frames in ' + (n / 60).toFixed(1) + 's (60.0 fps)');
"""


def load_module():
    spec = importlib.util.spec_from_file_location("vf_bench", BENCH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class BenchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="vf-bench-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.render = self.tmp / "render.js"
        self.render.write_text(FAKE)
        self.samples = self.tmp / "samples"
        (self.samples / "specs").mkdir(parents=True)
        (self.samples / "timelines").mkdir()
        (self.samples / "timelines" / "sample.json").write_text(json.dumps({"duration": 9.0, "scenes": [{"end": 9.0}]}))
        self.out = self.tmp / "forge" / "bench.json"

    def add_sample(self, family, canvas, w, h):
        (self.samples / "specs" / ("%s-%s.json" % (family, canvas))).write_text(
            json.dumps({"meta": {"canvas": {"w": w, "h": h, "fps": 30}}}))
        d = self.samples / "scenes" / family
        d.mkdir(parents=True, exist_ok=True)
        (d / "all.js").write_text("// scene")

    def run_bench(self, *args, fail="", nodone=False):
        env = dict(os.environ, VIDEO_FORGE_RENDER_JS=str(self.render), VIDEO_FORGE_SAMPLES=str(self.samples), FAKE_FAIL=fail)
        if nodone:
            env["FAKE_NODONE"] = "1"
        return subprocess.run([sys.executable, "-I", str(BENCH), "--out", str(self.out)] + list(args), stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, env=env, timeout=120)

    def load(self):
        return json.loads(self.out.read_text())

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_whole_sample_both_scales_fixed_cost_apart_merge_and_estimate(self):
        self.add_sample("flat2d", "vertical", 1080, 1920)
        p = self.run_bench("--families", "flat2d,three3d", "--canvases", "vertical")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("skipped: sample scene not found", p.stdout)     # three3d has no samples
        data = self.load()
        self.assertEqual(data["schema"], "video-forge-bench/1")
        self.assertEqual(sorted(data["machine"]), ["browser", "cpu_count", "ffmpeg", "mem_gb", "node", "os_release", "platform"])
        self.assertEqual(data["machine"]["browser"], "HeadlessChrome/1")
        # default: the whole 9 s sample at scale 1 and 0.5
        self.assertEqual(sorted(r["scale"] for r in data["results"]), [0.5, 1.0])
        r = [x for x in data["results"] if x["scale"] == 1.0][0]
        self.assertEqual((r["family"], r["seconds"], r["frames"]), ("flat2d", 9.0, 270))
        self.assertEqual(r["canvas"], {"name": "vertical", "w": 1080, "h": 1920, "fps": 30})
        self.assertAlmostEqual(r["capture_fps"], 60.0)                 # read from the done line
        # per frame from the done line (4.5 s / 270 frames), the rest of the wall time is the fixed cost
        self.assertAlmostEqual(r["per_frame_ms"], 16.7, places=1)
        self.assertAlmostEqual(r["render_s_per_video_s"], 0.5, places=2)
        self.assertGreaterEqual(r["startup_s"], 0)
        self.assertEqual(r["split_by"], "done line")
        # second run: same cell is replaced, another cell is kept
        self.add_sample("flat2d", "square", 1080, 1080)
        self.run_bench("--families", "flat2d", "--canvases", "square", "--scales", "1", "--seconds", "2")
        self.run_bench("--families", "flat2d", "--canvases", "vertical", "--scales", "1", "--seconds", "6")
        res = self.load()["results"]
        self.assertEqual(sorted((x["canvas"]["name"], x["scale"], x["seconds"]) for x in res),
                         [("square", 1.0, 2.0), ("vertical", 0.5, 9.0), ("vertical", 1.0, 6.0)])
        # estimate: startup + per video second x length; unmeasured cells say so
        e = self.run_bench("--estimate", "60", "--families", "flat2d,three3d", "--canvases", "vertical,landscape", "--scales", "1")
        self.assertEqual(e.returncode, 0)
        lines = {" ".join(l.split()[:2]): l for l in e.stdout.splitlines()}
        self.assertRegex(lines["flat2d vertical"], r"\d+ s$")
        self.assertIn("not measured", lines["flat2d landscape"])
        self.assertIn("not measured", lines["three3d vertical"])

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_without_a_done_line_two_lengths_split_the_cost(self):
        self.add_sample("flat2d", "vertical", 1080, 1920)
        p = self.run_bench("--families", "flat2d", "--canvases", "vertical", "--scales", "1", nodone=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        r = self.load()["results"][0]
        self.assertEqual(r["split_by"], "two lengths")
        self.assertIsNone(r["capture_fps"])

    def test_split_cost_is_the_difference_of_two_lengths(self):
        m = load_module()
        startup, per = m.split_cost(3.0, 30, 7.5, 270)
        self.assertAlmostEqual(per, 4.5 / 240)
        self.assertAlmostEqual(startup, 3.0 - 30 * 4.5 / 240)
        self.assertEqual(m.split_cost(5.0, 30, 4.0, 270), (0.0, 4.0 / 270))     # noisy: full run alone
        self.assertAlmostEqual(m.estimate_seconds({"startup_s": 2.0, "render_s_per_video_s": 0.5}, 70), 37.0)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_a_failed_render_exits_1_and_names_the_cell(self):
        self.add_sample("flat2d", "vertical", 1080, 1920)
        self.add_sample("flat2d", "square", 1080, 1080)
        p = self.run_bench("--families", "flat2d", "--canvases", "vertical,square", "--scales", "1", fail="flat2d-vertical")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("flat2d vertical scale 1: render failed", p.stderr)
        # the cell that worked is still written
        self.assertEqual([r["canvas"]["name"] for r in self.load()["results"]], ["square"])

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_nothing_measured_exits_1_and_writes_nothing(self):
        p = self.run_bench("--families", "flat2d", "--canvases", "vertical")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("nothing measured", p.stderr)
        self.assertFalse(self.out.exists())

    def test_estimate_without_bench_file(self):
        p = self.run_bench("--estimate", "30", "--families", "flat2d", "--canvases", "vertical")
        self.assertEqual(p.returncode, 0)
        self.assertIn("not measured", p.stdout)

    def test_bad_family(self):
        p = self.run_bench("--families", "nope")
        self.assertNotEqual(p.returncode, 0)


if __name__ == "__main__":
    unittest.main()
