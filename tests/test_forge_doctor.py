"""video-forge doctor.py: report shape, exit codes, fix lines. Uses a fake render.js (VIDEO_FORGE_RENDER_JS)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCTOR = ROOT / "skills" / "video-forge" / "scripts" / "doctor.py"
SAMPLE_SPEC = ROOT / "skills" / "video-forge" / "engine" / "samples" / "specs" / "flat2d-vertical.json"

PROBE = {"node": "v22.1.0", "browser": {"path": "/opt/chrome/chrome", "source": "env", "product": "HeadlessChrome/150.0"},
         "webgl": {"enabled": True, "version": "WebGL 2.0", "renderer": "SwiftShader"}, "ffmpeg": "ffmpeg version 7"}


def fake_render(tmp, probe=PROBE, code=0, err=""):
    p = Path(tmp) / "render.js"
    p.write_text("const a=process.argv[2];\nif(a==='probe'){\n" +
                 ("process.stdout.write(%s);process.exit(0);" % json.dumps(json.dumps(probe)) if code == 0
                  else "process.stderr.write(%s+'\\n');process.exit(%d);" % (json.dumps(err), code)) + "\n}\n")
    return str(p)


class DoctorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="vf-doctor-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.node = shutil.which("node")
        self.ff = [shutil.which("ffmpeg"), shutil.which("ffprobe")]

    def bin_dir(self, with_ffmpeg=True, with_node=True):
        d = Path(self.tmp) / "bin"
        d.mkdir(exist_ok=True)
        if with_node and self.node and not (d / "node").exists():
            (d / "node").symlink_to(self.node)
        if with_ffmpeg:
            for f in self.ff:
                if f:
                    (d / Path(f).name).symlink_to(f)
        return str(d)

    def run_doctor(self, *args, render=None, path=None, env=None):
        e = {"PATH": path if path is not None else os.environ["PATH"], "VIDEO_FORGE_RENDER_JS": render or fake_render(self.tmp)}
        e.update(env or {})
        p = subprocess.run([sys.executable, "-I", str(DOCTOR)] + list(args), stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, env=e, timeout=120)
        return p

    def test_json_shape(self):
        p = self.run_doctor("--json")
        rep = json.loads(p.stdout)
        names = [c["name"] for c in rep["checks"]]
        for n in ("ffmpeg", "ffprobe", "node", "browser", "webgl", "uv", "fonts", "three", "machine"):
            self.assertIn(n, names)
        for c in rep["checks"]:
            self.assertEqual(sorted(c), ["fix", "name", "required", "status", "value"])
            self.assertIn(c["status"], ("ok", "missing", "warn"))
            self.assertEqual(c["fix"] is None, c["status"] == "ok", c)
        self.assertEqual(rep["ok"], p.returncode == 0)
        by = {c["name"]: c for c in rep["checks"]}
        self.assertIn("HeadlessChrome/150.0", by["browser"]["value"])
        self.assertIn("VIDEO_FORGE_CHROMIUM", by["browser"]["value"])
        self.assertFalse(by["webgl"]["required"])
        self.assertTrue(by["fonts"]["status"] == "ok" and by["three"]["status"] == "ok", by)
        self.assertIn(rep["machine"]["recommended_renders"], (1, 2))

    def test_text_end_line_ok(self):
        if not all(self.ff) or not self.node:
            self.skipTest("needs ffmpeg and node")
        p = self.run_doctor()
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(p.stdout.strip().splitlines()[-1], "doctor: OK")

    def test_no_ffmpeg_on_path(self):
        p = self.run_doctor("--json", path=self.bin_dir(with_ffmpeg=False))
        self.assertEqual(p.returncode, 1)
        by = {c["name"]: c for c in json.loads(p.stdout)["checks"]}
        for n in ("ffmpeg", "ffprobe"):
            self.assertEqual(by[n]["status"], "missing")
            self.assertIn("Install ffmpeg", by[n]["fix"])
        t = self.run_doctor(path=self.bin_dir(with_ffmpeg=False))
        self.assertRegex(t.stdout.strip().splitlines()[-1], r"^doctor: \d+ problem\(s\)$")

    def test_no_browser_says_how_to_get_one(self):
        p = self.run_doctor("--json", render=fake_render(self.tmp, code=3, err="no Chromium browser found"))
        by = {c["name"]: c for c in json.loads(p.stdout)["checks"]}
        self.assertEqual(by["browser"]["status"], "missing")
        self.assertEqual(p.returncode, 1)
        for word in ("VIDEO_FORGE_CHROMIUM", "Chrome", "playwright install chromium-headless-shell"):
            self.assertIn(word, by["browser"]["fix"])

    def test_webgl_required_for_three3d(self):
        probe = dict(PROBE, webgl={"enabled": False})
        r = fake_render(self.tmp, probe=probe)
        flat = {c["name"]: c for c in json.loads(self.run_doctor("--json", "--family", "flat2d", render=r).stdout)["checks"]}
        self.assertEqual(flat["webgl"]["status"], "warn")
        self.assertFalse(flat["webgl"]["required"])
        p = self.run_doctor("--json", "--family", "three3d", render=r)
        rep = json.loads(p.stdout)
        by = {c["name"]: c for c in rep["checks"]}
        self.assertEqual(by["webgl"]["status"], "missing")
        self.assertTrue(by["webgl"]["required"])
        self.assertFalse(rep["ok"])
        self.assertEqual(p.returncode, 1)

    def test_old_node_fails(self):
        fake = Path(self.tmp) / "bin"
        fake.mkdir()
        n = fake / "node"
        n.write_text("#!/bin/sh\necho v20.1.0\n")
        n.chmod(0o755)
        p = self.run_doctor("--json", path=str(fake))
        by = {c["name"]: c for c in json.loads(p.stdout)["checks"]}
        self.assertEqual(by["node"]["status"], "missing")
        self.assertIn("22", by["node"]["fix"])

    def test_spec_checks_and_measurer(self):
        p = self.run_doctor("--json", "--spec", str(SAMPLE_SPEC))
        by = {c["name"]: c for c in json.loads(p.stdout)["checks"]}
        self.assertEqual(by["spec"]["status"], "ok", by["spec"])
        self.assertIn(by["measurer"]["status"], ("ok", "warn"))
        if by["measurer"]["status"] == "warn" and not (ROOT / "skills" / "video-measure" / "VERSION").exists():
            self.assertIn("measurer not found next to this skill", by["measurer"]["value"])
        bad = Path(self.tmp) / "bad.json"
        bad.write_text("{}")
        p = self.run_doctor("--json", "--spec", str(bad))
        by = {c["name"]: c for c in json.loads(p.stdout)["checks"]}
        self.assertEqual(by["spec"]["status"], "missing")
        self.assertEqual(p.returncode, 1)


if __name__ == "__main__":
    unittest.main()
