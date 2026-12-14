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
        self.assertGreaterEqual(m["heavy_jobs"], 1)
        if m["cores"] is not None:                                   # null where the system does not tell
            self.assertGreaterEqual(m["cores"], 1)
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
    def fake_bin(self, ffmpeg_py, name="ffmpeg"):
        """A directory with one fake tool written in Python (absolute shebang, so PATH may be bare)."""
        d = H.tmp(self)
        path = os.path.join(d, name)
        with open(path, "w") as f:
            f.write("#!" + sys.executable + "\nimport sys, os\n" + ffmpeg_py + "\n")
        os.chmod(path, 0o755)
        return d

    def doctor_with(self, bindir):
        p = H.run_script("doctor.py", "--json", ok=False, env={"PATH": bindir})
        self.assertNotIn("Traceback", p.stderr)
        return p, by_name(json.loads(p.stdout))

    def test_broken_ffmpeg_output_does_not_crash(self):
        for body in ("sys.stdout.write('garbage'); sys.exit(3)", "pass",
                     "sys.stdout.buffer.write(os.urandom(3000))"):
            p, checks = self.doctor_with(self.fake_bin(body))
            self.assertEqual(p.returncode, 1, body)
            self.assertFalse(checks["ffmpeg"]["ok"], body)           # not a working ffmpeg, even if it exits 0
            self.assertFalse(checks["ffmpeg-filters"]["ok"])
            self.assertTrue(checks["ffmpeg-filters"]["fix"])

    def test_unreadable_filter_list_is_not_reported_as_missing_filters(self):
        body = ("if '-version' in sys.argv: print('ffmpeg version 9.9 Copyright')\n"
                "else: sys.exit(1)")
        p, checks = self.doctor_with(self.fake_bin(body))
        self.assertTrue(checks["ffmpeg"]["ok"])
        f = checks["ffmpeg-filters"]
        self.assertFalse(f["ok"])
        self.assertIn("could not read the filter list (exit 1)", f["detail"])
        self.assertNotIn("missing", f["detail"])
        self.assertNotIn("libfreetype", f["fix"])
        body = ("if '-version' in sys.argv: print('ffmpeg version 9.9')\n"
                "else: print('Filters:\\n T.. rotate         V->V       Rotate the input')")
        p, checks = self.doctor_with(self.fake_bin(body))
        f = checks["ffmpeg-filters"]
        self.assertFalse(f["ok"])
        self.assertTrue(f["detail"].startswith("missing: signalstats"), f["detail"])
        self.assertNotIn("rotate", f["detail"])
        self.assertIn("libfreetype", f["fix"])

    def make_skill(self, version="0.1.0\n", profile='{"profile": "x"}', script_bytes=b"#\n"):
        root = H.tmp(self)
        os.makedirs(os.path.join(root, "scripts"))
        os.makedirs(os.path.join(root, "profiles"))
        with open(os.path.join(root, "VERSION"), "w") as f:
            f.write(version)
        for n in ("vertical-short.json", "landscape.json", "square.json"):
            with open(os.path.join(root, "profiles", n), "w") as f:
                f.write(profile)
        for n in ("shorts_kit.py", "align_words.py", "vm_common.py", "art_kit.py", "sound_kit.py", "script_kit.py",
                  "refs.py", "selftest.py"):
            with open(os.path.join(root, "scripts", n), "wb") as f:
                f.write(script_bytes)
        shutil.copy(os.path.join(H.SCRIPTS, "doctor.py"), os.path.join(root, "scripts", "doctor.py"))
        return os.path.join(root, "scripts", "doctor.py")

    def run_lone(self, doctor):
        p = subprocess.run([sys.executable, "-I", doctor, "--json"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True, timeout=120)
        return by_name(json.loads(p.stdout)), json.loads(p.stdout)

    def test_hollow_files_are_not_accepted(self):
        checks, rep = self.run_lone(self.make_skill())
        self.assertTrue(checks["profiles"]["ok"] and checks["scripts"]["ok"] and checks["version"]["ok"])
        for bad in ("{}", "[]", "[1]", '{"other": 1}'):
            checks, _ = self.run_lone(self.make_skill(profile=bad))
            self.assertFalse(checks["profiles"]["ok"], bad)
        checks, _ = self.run_lone(self.make_skill(script_bytes=b""))
        self.assertFalse(checks["scripts"]["ok"])
        self.assertIn("empty", checks["scripts"]["detail"])

    def test_version_is_the_first_line_only(self):
        checks, rep = self.run_lone(self.make_skill(version="  0.1.0  \nsecond line\n"))
        self.assertEqual(rep["measurer"]["version"], "0.1.0")
        self.assertEqual(checks["version"]["detail"], "0.1.0")

    def test_text_from_outside_has_no_control_characters(self):
        mod = load_doctor()
        it = mod.item("x", True, "a\x1b[31mb\r\nc\x00", None)
        self.assertFalse(any(ord(ch) < 32 or ord(ch) == 127 for ch in it["detail"]), repr(it["detail"]))
        self.assertIn("31mb", it["detail"])

    def test_model_cache_looks_for_the_real_repository_only(self):
        hub = H.tmp(self)
        for other in ("models--openai--whisper-large-v3-turbo", "models--Systran--faster-whisper-small.en",
                      "models--Systran--faster-whisper-small/snapshots"):
            os.makedirs(os.path.join(hub, other))                    # wrong repositories, or no snapshot inside
        def dl():
            p = H.run_script("doctor.py", "--json", ok=False, env={"HF_HUB_CACHE": hub})
            return dict((d["what"].split("`")[1], d) for d in json.loads(p.stdout)["first_use_downloads"] if "`" in d["what"])
        got = dl()
        self.assertIs(got["small"]["cached"], False)
        self.assertIs(got["large-v3-turbo"]["cached"], False)
        self.assertEqual(got["small"]["looked_for"], "Systran/faster-whisper-small")
        self.assertEqual(got["large-v3-turbo"]["looked_for"], "mobiuslabsgmbh/faster-whisper-large-v3-turbo")
        snap = os.path.join(hub, "models--Systran--faster-whisper-small", "snapshots", "abc123")
        os.makedirs(snap)
        self.assertIs(dl()["small"]["cached"], False)                # an empty snapshot folder is not a model
        with open(os.path.join(snap, "model.bin"), "wb") as f:
            f.write(b"x")
        got = dl()
        self.assertIs(got["small"]["cached"], True)
        self.assertIs(got["large-v3-turbo"]["cached"], False)

    def test_package_checks_skip_when_uv_is_unusable_and_report_timeouts(self):
        from unittest import mock
        mod = load_doctor()
        with mock.patch.object(mod, "run", side_effect=AssertionError("must not start uv")):
            got = mod.check_packages(False)
        self.assertEqual(len(got), 4)
        self.assertTrue(all(not c["ok"] and c["detail"] == "skipped: uv is not usable" for c in got))
        with mock.patch.object(mod, "run", return_value=(124, "")), mock.patch.object(mod.shutil, "which", return_value="/x/uv"):
            got = mod.check_packages(True)
        self.assertTrue(all("timed out after 600s" in c["detail"] for c in got), got)
        with mock.patch.object(mod, "run", return_value=(2, "")), mock.patch.object(mod.shutil, "which", return_value="/x/uv"):
            got = mod.check_packages(True)
        self.assertTrue(all("(exit 2)" in c["detail"] for c in got), got)
        cmds = []
        with mock.patch.object(mod, "run", side_effect=lambda cmd, timeout=30: (cmds.append(cmd), (0, "1.2\n"))[1]), \
                mock.patch.object(mod.shutil, "which", return_value="/x/uv"):
            mod.check_packages(True)
        self.assertEqual(len(cmds), 4)
        self.assertTrue(all("--no-project" in c for c in cmds), cmds)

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

    def test_version_line_after_a_linker_warning(self):
        body = ("if '-version' in sys.argv:\n"
                "    sys.stderr.write('ffmpeg: /lib/libx.so: no version information available\\n')\n"
                "    print('ffmpeg version 9.9 Copyright')\n"
                "else: print('Filters:\\n T.. rotate         V->V       Rotate')")
        p, checks = self.doctor_with(self.fake_bin(body))
        self.assertTrue(checks["ffmpeg"]["ok"], checks["ffmpeg"])
        self.assertEqual(checks["ffmpeg"]["detail"], "9.9")

    def test_filter_check_does_not_call_an_unusable_ffmpeg(self):
        p, checks = self.doctor_with(self.fake_bin("sys.stdout.write('garbage')"))
        self.assertFalse(checks["ffmpeg"]["ok"])
        self.assertEqual(checks["ffmpeg-filters"]["detail"], "skipped: ffmpeg is not usable")
        # ffmpeg is there but broken: the same fix as the ffmpeg line (reinstall or fix PATH), not "Install ffmpeg"
        self.assertEqual(checks["ffmpeg-filters"]["fix"], checks["ffmpeg"]["fix"])
        self.assertIn("did not answer as expected", checks["ffmpeg-filters"]["fix"])

    def test_deep_passes_no_project_to_every_uv_call(self):
        log = os.path.join(H.tmp(self), "argv.txt")
        body = ("open(%r, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
                "print('1.0')" % log)
        d = self.fake_bin(body, name="uv")
        H.run_script("doctor.py", "--deep", "--json", ok=False, env={"PATH": d})
        with open(log) as f:
            lines = f.read().splitlines()
        self.assertEqual(len([ln for ln in lines if ln.startswith("run ")]), 4, lines)
        for ln in lines:
            if ln.startswith("run "):
                self.assertTrue(ln.startswith("run -q --no-project --with "), ln)
