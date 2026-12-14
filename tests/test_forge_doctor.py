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

    def engine_copy(self, sums):
        """A temporary engine folder: the real font and licence, the given SHA256SUMS text, the real vendor folder."""
        real = ROOT / "skills" / "video-forge" / "engine"
        eng = Path(self.tmp) / "engine"
        (eng / "fonts").mkdir(parents=True)
        for n in ("DoHyeon-Regular.ttf", "OFL.txt"):
            shutil.copy(real / "fonts" / n, eng / "fonts" / n)
        if sums is not None:
            (eng / "fonts" / "SHA256SUMS").write_text(sums)
        (eng / "vendor").symlink_to(real / "vendor")
        return str(eng)

    def test_font_hash_is_checked_against_the_record(self):
        p = self.run_doctor("--json")
        by = {c["name"]: c for c in json.loads(p.stdout)["checks"]}
        self.assertEqual(by["fonts"]["status"], "ok", by["fonts"])
        self.assertIn("sha256 matches", by["fonts"]["value"])
        bad = self.engine_copy("0" * 64 + "  DoHyeon-Regular.ttf\n")
        p = self.run_doctor("--json", env={"VIDEO_FORGE_ENGINE_DIR": bad})
        by = {c["name"]: c for c in json.loads(p.stdout)["checks"]}
        self.assertEqual(by["fonts"]["status"], "missing")
        self.assertIn("sha256 differs", by["fonts"]["value"])
        self.assertEqual(p.returncode, 1)

    def test_spec_font_file_must_exist(self):
        spec = json.loads(SAMPLE_SPEC.read_text())
        spec["layout"]["assets"]["font"] = "fonts/NoSuchFont.ttf"
        f = Path(self.tmp) / "nofont.json"
        f.write_text(json.dumps(spec))
        p = self.run_doctor("--json", "--spec", str(f))
        by = {c["name"]: c for c in json.loads(p.stdout)["checks"]}
        self.assertEqual(by["spec_font"]["status"], "missing")
        self.assertIn("NoSuchFont.ttf", by["spec_font"]["value"])
        self.assertEqual(p.returncode, 1)
        p = self.run_doctor("--json", "--spec", str(SAMPLE_SPEC))
        by = {c["name"]: c for c in json.loads(p.stdout)["checks"]}
        self.assertEqual(by["spec_font"]["status"], "ok", by["spec_font"])

    def test_measurer_inside_the_format_skill_is_found(self):
        d = Path(self.tmp) / "fmt"
        (d / "measure").mkdir(parents=True)
        (d / "measure" / "VERSION").write_text("9.9.9\n")
        spec = json.loads(SAMPLE_SPEC.read_text())
        spec["meta"]["made_with"]["measure"] = "9.9.9"
        (d / "format.json").write_text(json.dumps(spec))
        p = self.run_doctor("--json", "--spec", str(d / "format.json"))
        by = {c["name"]: c for c in json.loads(p.stdout)["checks"]}
        self.assertEqual(by["measurer"]["status"], "ok", by["measurer"])
        self.assertIn("9.9.9", by["measurer"]["value"])

    def test_says_what_it_downloads_and_why_no_playwright(self):
        p = self.run_doctor()
        self.assertIn("none in this stage", p.stdout)
        self.assertIn("playwright-core is not needed", p.stdout)

    def runtime_layout(self):
        """A format-skill-like folder: scripts/ (doctor, spec, render) + runtime/ (the engine) + schema/."""
        vf = ROOT / "skills" / "video-forge"
        d = Path(self.tmp) / "fmt"
        (d / "scripts").mkdir(parents=True)
        for n in ("doctor.py", "spec.py", "spec_draft.py", "render.js"):
            shutil.copy(vf / "scripts" / n, d / "scripts" / n)
        shutil.copytree(vf / "schema", d / "schema")
        shutil.copytree(vf / "engine", d / "runtime", ignore=shutil.ignore_patterns("samples", "README.md"))
        return d

    def test_engine_found_under_runtime(self):
        d = self.runtime_layout()
        e = {"PATH": os.environ["PATH"], "VIDEO_FORGE_RENDER_JS": fake_render(self.tmp)}
        p = subprocess.run([sys.executable, "-I", str(d / "scripts" / "doctor.py"), "--json", "--spec", str(SAMPLE_SPEC)],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, env=e, timeout=120)
        by = {c["name"]: c for c in json.loads(p.stdout)["checks"]}
        self.assertEqual(by["fonts"]["status"], "ok", by["fonts"])
        self.assertEqual(by["spec_font"]["status"], "ok", by["spec_font"])

    @unittest.skipUnless(os.environ.get("VF_RENDER") == "1", "VF_RENDER=1 runs the browser")
    def test_render_probe_finds_engine_under_runtime(self):
        d = self.runtime_layout()
        p = subprocess.run(["node", str(d / "scripts" / "render.js"), "probe", "--json"], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=300)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("browser", json.loads(p.stdout))


if __name__ == "__main__":
    unittest.main()
