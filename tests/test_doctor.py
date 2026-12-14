"""doctor.py: report shape, exit code, and the fix lines when ffmpeg or the skill's files are missing
(plan Task 19). --deep is not run here: it may download packages."""
import json
import os
import shutil
import subprocess
import sys
import unittest

from tests import helpers as H

REQUIRED = ["python", "ffmpeg", "ffprobe", "ffmpeg-filters", "version", "profiles", "scripts"]


def by_name(rep):
    return dict((c["name"], c) for c in rep["checks"])


class DoctorTest(unittest.TestCase):
    def test_json_shape_and_exit_code(self):
        p = H.run_script("doctor.py", "--json", ok=False)
        rep = json.loads(p.stdout)
        self.assertEqual(sorted(rep), ["checks", "deep", "first_use_downloads", "machine", "measurer", "ok"])
        self.assertEqual(rep["measurer"]["name"], "video-measure")
        self.assertIs(rep["deep"], False)
        checks = by_name(rep)
        self.assertEqual([c["name"] for c in rep["checks"]], REQUIRED[:4] + ["uv"] + REQUIRED[4:])
        for c in rep["checks"]:
            self.assertEqual(sorted(c), ["detail", "fix", "name", "ok", "required"])
            self.assertEqual(c["required"], c["name"] != "uv")
            self.assertEqual(c["fix"] is None, c["ok"], c)           # every failed item says how to fix it
        self.assertEqual(rep["ok"], all(checks[n]["ok"] for n in REQUIRED))
        self.assertEqual(p.returncode, 0 if rep["ok"] else 1)
        for n in ("python", "version", "profiles", "scripts"):       # these depend on the repository only
            self.assertTrue(checks[n]["ok"], checks[n])
        self.assertEqual(checks["version"]["detail"], rep["measurer"]["version"])
        m = rep["machine"]
        self.assertGreaterEqual(m["cores"], 1)
        self.assertGreaterEqual(m["heavy_jobs"], 1)
        self.assertLessEqual(m["heavy_jobs"], max(1, m["cores"] // 4))
        self.assertTrue(any("small" in d["what"] for d in rep["first_use_downloads"]))
        self.assertFalse(any(c["name"].startswith("package:") for c in rep["checks"]))

    def test_without_ffmpeg_on_path(self):
        empty = H.tmp(self)
        p = H.run_script("doctor.py", "--json", ok=False, env={"PATH": empty})
        self.assertEqual(p.returncode, 1)
        rep = json.loads(p.stdout)
        self.assertIs(rep["ok"], False)
        checks = by_name(rep)
        for n in ("ffmpeg", "ffprobe", "ffmpeg-filters"):
            self.assertFalse(checks[n]["ok"])
            self.assertIn("Install ffmpeg", checks[n]["fix"])
        self.assertFalse(checks["uv"]["ok"])                         # optional: reported, but not what fails the run
        self.assertIn("Install uv", checks["uv"]["fix"])
        self.assertTrue(checks["scripts"]["ok"])
        p = H.run_script("doctor.py", ok=False, env={"PATH": empty})
        self.assertEqual(p.returncode, 1)
        self.assertIn("MISSING ffmpeg", p.stdout)
        self.assertIn("fix: Install ffmpeg", p.stdout)
        self.assertIn("warn    uv (optional)", p.stdout)
        self.assertIn("result: 3 required item(s) missing: ffmpeg, ffprobe, ffmpeg-filters", p.stdout)
        self.assertNotIn("Traceback", p.stderr)

    def test_broken_install_is_reported(self):
        root = H.tmp(self)
        os.makedirs(os.path.join(root, "scripts"))
        lone = shutil.copy(os.path.join(H.SCRIPTS, "doctor.py"), os.path.join(root, "scripts", "doctor.py"))
        p = subprocess.run([sys.executable, "-I", lone, "--json"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True, timeout=120)
        self.assertEqual(p.returncode, 1, p.stderr)
        rep = json.loads(p.stdout)
        checks = by_name(rep)
        self.assertEqual(rep["measurer"]["version"], "unknown")
        for n in ("version", "profiles", "scripts"):
            self.assertFalse(checks[n]["ok"])
            self.assertIn("tools/install-skills.sh video-measure", checks[n]["fix"])
        self.assertIn("vm_common.py", checks["scripts"]["detail"])
        self.assertNotIn("doctor.py", checks["scripts"]["detail"])

    def test_human_report(self):
        p = H.run_script("doctor.py", ok=False)
        self.assertTrue(p.stdout.startswith("video-measure doctor (version "), p.stdout)
        self.assertIn("machine: ", p.stdout)
        self.assertIn("heavy job(s) at a time", p.stdout)
        self.assertRegex(p.stdout, r"result: (OK|\d+ required item\(s\) missing)")
        self.assertFalse(os.path.exists(os.path.join(H.SCRIPTS, "__pycache__")))


def load_doctor():
    """Import doctor.py without leaving bytecode in the skill folder."""
    import importlib.util
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("vm_doctor_under_test", os.path.join(H.SCRIPTS, "doctor.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class DoctorRobustTest(unittest.TestCase):
    def fake_bin(self, ffmpeg_body):
        d = H.tmp(self)
        path = os.path.join(d, "ffmpeg")
        with open(path, "w") as f:
            f.write("#!/bin/bash\n" + ffmpeg_body + "\n")
        os.chmod(path, 0o755)
        return d

    def test_broken_ffmpeg_output_does_not_crash(self):
        for body in ("echo garbage; exit 3", "exit 0", "head -c 3000 /dev/urandom; exit 0"):
            d = self.fake_bin(body)
            p = H.run_script("doctor.py", "--json", ok=False, env={"PATH": d})
            self.assertEqual(p.returncode, 1, body)
            self.assertNotIn("Traceback", p.stderr)
            checks = by_name(json.loads(p.stdout))
            self.assertFalse(checks["ffmpeg-filters"]["ok"])
            self.assertTrue(checks["ffmpeg-filters"]["fix"])

    def test_one_failing_check_does_not_stop_the_others(self):
        mod = load_doctor()
        def boom():
            raise RuntimeError("boom")
        got = mod.guarded(boom, ["a", "b"])
        self.assertEqual([c["name"] for c in got], ["a", "b"])
        self.assertTrue(all(not c["ok"] and "boom" in c["detail"] and c["fix"] for c in got))

    def test_run_timeout_and_missing_program(self):
        mod = load_doctor()
        self.assertEqual(mod.run(["sleep", "5"], timeout=0.3), (124, ""))
        self.assertEqual(mod.run(["/nonexistent-program-xyz"]), (127, ""))

    def test_unknown_memory_gives_null_and_one_job(self):
        from unittest import mock
        mod = load_doctor()
        real_open = open
        def no_meminfo(path, *a, **k):
            if path == "/proc/meminfo":
                raise OSError("gone")
            return real_open(path, *a, **k)
        with mock.patch("builtins.open", no_meminfo), mock.patch.object(mod.os, "sysconf", side_effect=ValueError("x")):
            m = mod.machine()
        self.assertIsNone(m["memory_gb"])
        self.assertEqual(m["heavy_jobs"], 1)
        json.dumps(m, allow_nan=False)

    def test_odd_meminfo_and_home_path_hidden(self):
        from unittest import mock
        import io
        mod = load_doctor()
        real_open = open
        def odd(path, *a, **k):
            if path == "/proc/meminfo":
                return io.StringIO("MemTotal: lots kB\nMemAvailable:\nx\n")
            return real_open(path, *a, **k)
        with mock.patch("builtins.open", odd):
            total, avail = mod.memory_gb()
        self.assertTrue(total is None or total > 0)
        home = os.path.expanduser("~")
        it = mod.item("x", True, "in " + home + "/cache", None)
        self.assertNotIn(home, it["detail"])
        self.assertIn("~/cache", it["detail"])
