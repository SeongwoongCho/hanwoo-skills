"""video-forge bench.py with a fake render.js (VIDEO_FORGE_RENDER_JS) and a fake samples tree (VIDEO_FORGE_SAMPLES)."""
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

FAKE = """const a = process.argv[2];
if (a === 'probe') { process.stdout.write(JSON.stringify({node: 'v22.0.0', browser: {product: 'HeadlessChrome/1'}, ffmpeg: 'ffmpeg version 7'})); process.exit(0); }
const i = process.argv.indexOf('--to');
const to = parseFloat(process.argv[i + 1]);
if ((process.env.FAKE_FAIL || '') && process.argv.join(' ').includes(process.env.FAKE_FAIL)) { console.error('boom'); process.exit(1); }
console.log('frames...');
console.log('done ' + Math.round(to * 30) + ' frames in 2.0s (' + (to * 15).toFixed(1) + ' fps)');
"""


class BenchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="vf-bench-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.render = self.tmp / "render.js"
        self.render.write_text(FAKE)
        self.samples = self.tmp / "samples"
        (self.samples / "specs").mkdir(parents=True)
        (self.samples / "timelines").mkdir()
        (self.samples / "timelines" / "sample.json").write_text("{}")
        self.out = self.tmp / "forge" / "bench.json"

    def add_sample(self, family, canvas, w, h):
        (self.samples / "specs" / ("%s-%s.json" % (family, canvas))).write_text(
            json.dumps({"meta": {"canvas": {"w": w, "h": h, "fps": 30}}}))
        d = self.samples / "scenes" / family
        d.mkdir(parents=True, exist_ok=True)
        (d / "all.js").write_text("// scene")

    def run_bench(self, *args, fail=""):
        env = dict(os.environ, VIDEO_FORGE_RENDER_JS=str(self.render), VIDEO_FORGE_SAMPLES=str(self.samples), FAKE_FAIL=fail)
        return subprocess.run([sys.executable, "-I", str(BENCH), "--out", str(self.out)] + list(args), stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, env=env, timeout=120)

    def load(self):
        return json.loads(self.out.read_text())

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_measure_merge_skip_and_estimate(self):
        self.add_sample("flat2d", "vertical", 1080, 1920)
        p = self.run_bench("--families", "flat2d,three3d", "--canvases", "vertical", "--seconds", "4")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("skipped: sample scene not found", p.stdout)     # three3d has no samples
        data = self.load()
        self.assertEqual(data["schema"], "video-forge-bench/1")
        self.assertEqual(sorted(data["machine"]), ["browser", "cpu_count", "ffmpeg", "mem_gb", "node", "platform"])
        self.assertEqual(data["machine"]["browser"], "HeadlessChrome/1")
        self.assertEqual(len(data["results"]), 1)                      # skipped cells are not recorded
        r = data["results"][0]
        self.assertEqual((r["family"], r["scale"], r["seconds"], r["frames"]), ("flat2d", 1.0, 4.0, 120))
        self.assertEqual(r["canvas"], {"name": "vertical", "w": 1080, "h": 1920, "fps": 30})
        self.assertAlmostEqual(r["capture_fps"], 60.0)                 # read from the done line
        self.assertGreater(r["wall_s"], 0)
        self.assertAlmostEqual(r["render_s_per_video_s"], r["wall_s"] / 4, places=2)
        # second run: same cell is replaced, another cell is kept
        self.add_sample("flat2d", "square", 1080, 1080)
        self.run_bench("--families", "flat2d", "--canvases", "square", "--seconds", "2")
        self.run_bench("--families", "flat2d", "--canvases", "vertical", "--seconds", "6")
        res = self.load()["results"]
        self.assertEqual(sorted((x["canvas"]["name"], x["seconds"]) for x in res), [("square", 2.0), ("vertical", 6.0)])
        # estimate: measured cell gets a number, the others say not measured
        e = self.run_bench("--estimate", "60", "--families", "flat2d,three3d", "--canvases", "vertical,landscape")
        self.assertEqual(e.returncode, 0)
        lines = {" ".join(l.split()[:2]): l for l in e.stdout.splitlines()}
        self.assertRegex(lines["flat2d vertical"], r"\d+ s$")
        self.assertIn("not measured", lines["flat2d landscape"])
        self.assertIn("not measured", lines["three3d vertical"])

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_failed_render_is_skipped_and_nothing_written_when_empty(self):
        self.add_sample("flat2d", "vertical", 1080, 1920)
        p = self.run_bench("--families", "flat2d", "--canvases", "vertical", fail="flat2d-vertical")
        self.assertEqual(p.returncode, 0)
        self.assertIn("skipped: render failed", p.stdout)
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
