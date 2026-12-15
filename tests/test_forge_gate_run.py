"""video-forge gate.py g2 g3 g4 g5 all: on a compiled skill with synthetic episodes, run folders and approval records."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from tests import helpers as H

VF = os.path.join(H.REPO, "skills", "video-forge")
SHORT = os.path.join(VF, "evals", "manhole", "short")
GATE = os.path.join(VF, "scripts", "gate.py")

# a measurement with no defect under the vertical-short profile and no metric the targets score
CLEAN = {"probe": {"width": 1080, "height": 1920, "fps": 30, "duration": 70.0},
         "scan": {"coverage": 1.0, "first3s": {"first_frame_black": False}, "black_inserts": []},
         "audio": {"has_audio": True, "first_sound": 0.1, "lufs": -16.0, "true_peak": -2.0}}

# a fake render.js: writes "<frame> <hash>" lines for frames round(from*fps)..round(to*fps); frame 5 of the second
# run differs when FAKE_G3_FLIP is set
FAKE_RENDER = r'''
import os, sys
a = sys.argv[1:]
o = {a[i][2:]: a[i + 1] for i in range(1, len(a) - 1, 2) if a[i].startswith("--")}
assert a[0] == "hash", a
fps = 30
f0, f1 = round(float(o["from"]) * fps), round(float(o["to"]) * fps)
k = 2 if "run2" in os.path.basename(o["out"]) else 1
flip = os.environ.get("FAKE_G3_FLIP") == "1"
with open(o["out"], "w") as f:
    for i in range(f0, f1):
        f.write("%d %064x\n" % (i, i + (1 if flip and k == 2 and i == 5 else 0)))
with open(os.path.join(os.path.dirname(o["out"]), "args%d.txt" % k), "w") as f:
    f.write(" ".join(a))
'''


def py(*args, env=None):
    e = dict(os.environ, **env) if env else None
    return subprocess.run([sys.executable, "-I"] + [str(x) for x in args], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=300, env=e)


def last(p):
    return p.stdout.strip().splitlines()[-1]


def full_measure(skill):
    """CLEAN plus every metric the skill's targets score, set to the middle of its target (values CLEAN already has
    are kept: they sit inside both the targets and the defect standards)."""
    sp = importlib.util.spec_from_file_location("vf_gate_scorecard", os.path.join(skill, "scripts", "scorecard.py"))
    ck = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(ck)
    with open(os.path.join(skill, "reference", "targets.json"), encoding="utf-8") as f:
        t = json.load(f)
    tg, _ = ck.targets_for(t, ck.kind_of(t), "targets")
    m = json.loads(json.dumps(CLEAN))
    for key, path, _, _ in ck.METRICS:
        v = tg.get(key)
        if v is None or not isinstance(path, str):
            continue
        d = m
        parts = path.split(".")
        for p in parts[:-1]:
            d = d.setdefault(p, {})
        d.setdefault(parts[-1], (v[0] + v[1]) / 2 if isinstance(v, list) else v)
    return m


class GateRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.mkdtemp(prefix="vf-gate-run-")
        cls.skill = os.path.join(cls.base, "skill")
        args = [os.path.join(VF, "scripts", "compile.py"), os.path.join(SHORT, "format.json"), "--sources",
                os.path.join(SHORT, "format.sources.json"), "--out", cls.skill]
        p = py(*args)
        if p.returncode != 0 and "uncommitted" in p.stderr:
            # the repo measurer is being edited: pin a copy of it by its content hash instead
            vm = os.path.join(cls.base, "video-measure")
            shutil.copytree(os.path.join(H.REPO, "skills", "video-measure"), vm,
                            ignore=shutil.ignore_patterns("__pycache__"))
            h = py(os.path.join(VF, "scripts", "compile.py"), "measurer-hash", vm, "--profile", "vertical-short")
            assert h.returncode == 0, h.stderr
            p = py(*args, "--measure-src", vm, "--measurer-hash", h.stdout.strip())
        assert p.returncode == 0, p.stderr
        with open(os.path.join(cls.skill, "measure", "VERSION"), encoding="utf-8") as f:
            cls.version = f.read().strip()
        cls.full = full_measure(cls.skill)
        cls.fake = os.path.join(cls.base, "fake_render.py")
        with open(cls.fake, "w") as f:
            f.write(FAKE_RENDER)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.base, True)

    def episode(self, measure=None, version=None):
        measure = json.loads(json.dumps(self.full if measure is None else measure))
        measure.setdefault("measurer", {"name": "video-measure", "version": version or self.version})
        ep = os.path.join(H.tmp(self), "ep")
        os.makedirs(os.path.join(ep, "measure"))
        with open(os.path.join(ep, "measure", "measure.json"), "w", encoding="utf-8") as f:
            json.dump(measure, f)
        for n in ("timeline.json", "scene.js"):
            with open(os.path.join(ep, n), "w") as f:
                f.write("{}" if n.endswith(".json") else "// scene\n")
        return ep

    # ---- g2
    def test_g2_clean_passes(self):
        ep = self.episode()
        p = py(GATE, "g2", self.skill, "--episode", ep, "--reuse")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(last(p), "G2 PASS fail=0 allowed=0 caution=0 defects=0 unmeasured=0")
        self.assertTrue(os.path.isfile(os.path.join(ep, "g2", "scorecard.json")))
        self.assertTrue(os.path.isfile(os.path.join(ep, "g2", "defects.json")))

    def test_g2_defect_and_target_fail(self):
        m = json.loads(json.dumps(self.full))
        m["scan"]["first3s"]["first_frame_black"] = True
        m["caption"]["hold"]["median"] = 99.0
        p = py(GATE, "g2", self.skill, "--episode", self.episode(m), "--reuse")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(last(p), "G2 FAIL fail=1 allowed=0 caution=0 defects=1 unmeasured=0")
        self.assertRegex(p.stdout, r"(?m)^FAIL target caption_hold_median_s ")
        self.assertRegex(p.stdout, r"(?m)^FAIL defect ")

    def test_g2_fail_up_to_allowed_passes(self):
        def samples(d):
            lo, hi = d["targets"]["caption_hold_median_s"]
            clo, chi = d["targets"]["caption_changes_per_sec"]
            # leaving ref3 out of the hold samples fails it on one row: allowed 1
            d["samples"] = {"caption_hold_median_s": {"ref1": lo, "ref2": lo + (hi - lo) * 1e-3, "ref3": hi},
                            "caption_changes_per_sec": {"ref1": clo, "ref2": (clo + chi) / 2, "ref3": chi}}
        sk = self.skill_copy(edit_targets=samples)
        m = json.loads(json.dumps(self.full))
        m["caption"]["hold"]["median"] = 99.0
        p = py(GATE, "g2", sk, "--episode", self.episode(m), "--reuse")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(last(p), "G2 PASS fail=1 allowed=1 caution=0 defects=0 unmeasured=0")
        self.assertRegex(p.stdout, r"(?m)^ALLOWED target caption_hold_median_s 99.0 not in .* prediction interval")
        m["caption"]["changes_per_sec"] = 99.0
        p = py(GATE, "g2", sk, "--episode", self.episode(m), "--reuse")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(last(p), "G2 FAIL fail=2 allowed=1 caution=0 defects=0 unmeasured=0")
        self.assertRegex(p.stdout, r"(?m)^FAIL target caption_changes_per_sec ")
        # a caution row does not fail the gate
        m = json.loads(json.dumps(self.full))
        with open(os.path.join(sk, "reference", "targets.json"), encoding="utf-8") as f:
            clo, chi = json.load(f)["targets"]["caption_changes_per_sec"]
        m["caption"]["changes_per_sec"] = chi + (chi - clo) * 0.5
        p = py(GATE, "g2", sk, "--episode", self.episode(m), "--reuse")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(last(p), "G2 PASS fail=0 allowed=1 caution=1 defects=0 unmeasured=0")
        self.assertRegex(p.stdout, r"(?m)^CAUTION target caption_changes_per_sec ")

    def test_g2_target_rows_left_unmeasured_fail(self):
        # CLEAN measures length, loudness and peak only: every other target row is unmeasured, which is not a pass
        p = py(GATE, "g2", self.skill, "--episode", self.episode(CLEAN), "--reuse")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertRegex(last(p), r"^G2 FAIL fail=0 allowed=0 caution=0 defects=0 unmeasured=([1-9]\d*)$")
        self.assertRegex(p.stdout, r"(?m)^FAIL unmeasured caption_hold_median_s ")

    def skill_copy(self, edit_format=None, edit_targets=None):
        s = os.path.join(H.tmp(self), "skill")
        shutil.copytree(self.skill, s)
        for name, edit in (("format.json", edit_format), (os.path.join("reference", "targets.json"), edit_targets)):
            if edit:
                p = os.path.join(s, name)
                with open(p, encoding="utf-8") as f:
                    d = json.load(f)
                edit(d)
                with open(p, "w", encoding="utf-8") as f:
                    json.dump(d, f)
        return s

    def test_g2_counts_section_rows_of_a_long_format(self):
        by = {"intro": {"cuts_per_min": [4.0, 6.0]}, "chapter": {"calm_share": [0.5, 0.6]}}
        sk = self.skill_copy(lambda d: d["rhythm"]["targets"].__setitem__("by_section", by))
        ep = self.episode()
        p = py(GATE, "g2", sk, "--episode", ep, "--reuse")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(last(p), "G2 FAIL fail=0 allowed=0 caution=0 defects=0 unmeasured=2")   # sections not measured: they fail
        self.assertRegex(p.stdout, r"(?m)^FAIL unmeasured intro:cuts_per_min ")
        sec = os.path.join(ep, "measure", "sections")
        for k, m in (("intro", {"scan": {"cuts_per_min": 5.0}}), ("chapter", {"scan": {"calm_share": 0.9}})):
            os.makedirs(os.path.join(sec, k + "-m"))
            with open(os.path.join(sec, k + "-m", "measure.json"), "w", encoding="utf-8") as f:
                json.dump(m, f)
        with open(os.path.join(sec, "sections.json"), "w", encoding="utf-8") as f:
            json.dump({"sections": [{"kind": "intro", "start": 0}, {"kind": "chapter", "start": 20}], "skipped": []}, f)
        p = py(GATE, "g2", sk, "--episode", ep, "--reuse")
        self.assertEqual(last(p), "G2 FAIL fail=1 allowed=0 caution=0 defects=0 unmeasured=0", p.stdout + p.stderr)
        self.assertRegex(p.stdout, r"(?m)^FAIL target chapter:calm_share 0.9 ")

    def test_g2_profile_peak_row_counts_as_a_defect_once(self):
        # a target that allows -0.8 dBTP; the profile ceiling is -1.0: a -0.9 peak is one defect, not a target miss
        sk = self.skill_copy(edit_targets=lambda d: d["targets"].__setitem__("true_peak_dbtp", [-3.0, -0.8]))
        m = json.loads(json.dumps(self.full))
        m["audio"]["true_peak"] = -0.9
        ep = self.episode(m)
        p = py(GATE, "g2", sk, "--episode", ep, "--reuse")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(last(p), "G2 FAIL fail=0 allowed=0 caution=0 defects=1 unmeasured=0")
        self.assertIn("INFO profile row true_peak_dbtp:profile_max -0.9", p.stdout)
        with open(os.path.join(ep, "g2", "scorecard.md"), encoding="utf-8") as f:
            self.assertIn("profile limit is stricter", f.read())

    def test_g2_measures_afresh_unless_reuse(self):
        # a measure.json is there but no video: without --reuse it is not used, so there is nothing to measure
        ep = self.episode()
        p = py(GATE, "g2", self.skill, "--episode", ep)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("final video", p.stderr)
        # --reuse refuses a measurement made by another measurer version, or one that records none
        p = py(GATE, "g2", self.skill, "--episode", self.episode(version="0.0.0-other"), "--reuse")
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("0.0.0-other", p.stderr)
        m = json.loads(json.dumps(self.full))
        m["measurer"] = None
        p = py(GATE, "g2", self.skill, "--episode", self.episode(m), "--reuse")
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        m["measurer"] = {"name": "video-measure", "version": self.version, "content_sha256": "0" * 64}
        p = py(GATE, "g2", self.skill, "--episode", self.episode(m), "--reuse")
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("content", p.stderr)

    def test_g2_without_measurement_or_video_exits_2(self):
        ep = os.path.join(H.tmp(self), "empty")
        os.makedirs(ep)
        self.assertEqual(py(GATE, "g2", self.skill, "--episode", ep).returncode, 2)
        self.assertEqual(py(GATE, "g2", self.skill, "--episode", ep, "--reuse").returncode, 2)
        self.assertEqual(py(GATE, "g2", H.tmp(self), "--episode", ep).returncode, 2)

    # ---- g3
    def test_g3_same_hashes_pass_with_frame_range(self):
        ep = self.episode()
        p = py(GATE, "g3", self.skill, "--episode", ep, "--frames", "3:9",
               env={"VF_G3_RENDER": "%s -I %s" % (sys.executable, self.fake)})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(last(p), "G3 PASS mismatched=0")
        with open(os.path.join(ep, "g3", "args1.txt")) as f:
            args = f.read()
        self.assertIn("--from 0.1 ", args)
        self.assertIn("--to 0.3 ", args)
        self.assertIn(os.path.join(ep, "timeline.json"), args)
        with open(os.path.join(ep, "g3", "run1.sha256")) as f:
            self.assertEqual(len(f.read().split("\n")) - 1, 6)

    def test_g3_one_frame_differs(self):
        p = py(GATE, "g3", self.skill, "--episode", self.episode(),
               env={"VF_G3_RENDER": "%s -I %s" % (sys.executable, self.fake), "FAKE_G3_FLIP": "1"})
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(last(p), "G3 FAIL mismatched=1")
        self.assertIn("frame 5", p.stdout)

    def test_g3_compare_function(self):
        import importlib.util
        sp = importlib.util.spec_from_file_location("vf_gate", GATE)
        g = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(g)
        self.assertEqual(g.compare_hashes(["0 a", "1 b"], ["0 a", "1 b"]), [])
        self.assertEqual(g.compare_hashes(["0 a", "1 b", "2 c"], ["0 a", "1 x"]), ["1", "2"])
        self.assertEqual(g.frames_arg("0:90"), (0, 90))
        with self.assertRaises(g.BadInput):
            g.frames_arg("9:3")

    def test_g3_bad_frames_exit_2(self):
        p = py(GATE, "g3", self.skill, "--episode", self.episode(), "--frames", "x",
               env={"VF_G3_RENDER": "%s -I %s" % (sys.executable, self.fake)})
        self.assertEqual(p.returncode, 2)

    @unittest.skipUnless(os.environ.get("VF_RENDER") == "1", "VF_RENDER=1 runs the browser")
    def test_g3_real_render_of_the_sample(self):
        ep = os.path.join(H.tmp(self), "ep")
        os.makedirs(ep)
        shutil.copy(os.path.join(self.skill, "runtime", "samples", "timelines", "sample.json"),
                    os.path.join(ep, "timeline.json"))
        p = py(GATE, "g3", self.skill, "--episode", ep, "--frames", "0:10",
               "--scene", os.path.join(self.skill, "runtime", "samples", "scenes", "flat2d", "all.js"))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(last(p), "G3 PASS mismatched=0")

    # ---- g4
    def run_dir(self, doc):
        d = os.path.join(H.tmp(self), "run")
        os.makedirs(d)
        if doc is not None:
            with open(os.path.join(d, "validate.json"), "w", encoding="utf-8") as f:
                f.write(doc if isinstance(doc, str) else json.dumps(doc))
        return d

    def test_g4(self):
        ok = {"pass": True, "fail": 0, "checks": [{"name": "video", "ok": True, "detail": "final.webm"}]}
        p = py(GATE, "g4", self.run_dir(ok))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(last(p), "G4 PASS fail=0 allowed=0 caution=0 defects=0 unmeasured=0")
        bad = {"pass": False, "fail": 1, "checks": [{"name": "scorecard", "ok": False, "detail": "fail=2"}]}
        p = py(GATE, "g4", self.run_dir(bad))
        self.assertEqual(p.returncode, 1)
        self.assertEqual(last(p), "G4 FAIL fail=1 allowed=0 caution=0 defects=0 unmeasured=0")
        self.assertIn("FAIL check scorecard fail=2", p.stdout)
        liar = {"pass": True, "fail": 0, "checks": [{"name": "x", "ok": False, "detail": ""}]}
        self.assertEqual(py(GATE, "g4", self.run_dir(liar)).returncode, 1)
        self.assertEqual(py(GATE, "g4", self.run_dir(None)).returncode, 2)
        self.assertEqual(py(GATE, "g4", self.run_dir("{not json")).returncode, 2)
        self.assertEqual(py(GATE, "g4", self.run_dir({"fail": 0})).returncode, 2)

    # ---- g5
    def approval(self, by, kind="final", answer="as_is", schema="round-record/1"):
        p = os.path.join(H.tmp(self), "record.json")
        rec = {"schema": schema, "round": "R07", "kind": kind, "answer": {"type": answer, "note": "ok"},
               "by": {"kind": by, "name": None, "basis": None}}
        with open(p, "w", encoding="utf-8") as f:
            json.dump(rec, f)
        return p

    def test_g5(self):
        p = py(GATE, "g5", self.skill)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(last(p), "G5 PENDING human")
        p = py(GATE, "g5", self.skill, "--approval", self.approval("stand-in"))
        self.assertEqual(p.returncode, 1)
        self.assertEqual(last(p), "G5 PENDING human")
        p = py(GATE, "g5", self.skill, "--approval", self.approval("human"))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(last(p), "G5 PASS")
        p = py(GATE, "g5", self.skill, "--approval", self.approval("human", answer="none"))
        self.assertEqual(p.returncode, 1)
        self.assertEqual(last(p), "G5 FAIL")
        p = py(GATE, "g5", self.skill, "--approval", self.approval("human", kind="stills"))
        self.assertEqual(p.returncode, 1)
        self.assertEqual(py(GATE, "g5", self.skill, "--approval", os.path.join(H.tmp(self), "no.json")).returncode, 2)

    # ---- all
    def test_all_writes_gates_json(self):
        ep = self.episode()
        run = self.run_dir({"pass": True, "fail": 0, "checks": []})
        out = os.path.join(H.tmp(self), "gates.json")
        env = {"VF_G3_RENDER": "%s -I %s" % (sys.executable, self.fake)}
        p = py(GATE, "all", self.skill, "--episode", ep, "--reuse", "--run", run, "--approval", self.approval("human"),
               "--json", out, env=env)
        # g1 has no --refs here but only WARNs; the repo measurer is in git, so every gate passes
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        with open(out, encoding="utf-8") as f:
            d = json.load(f)
        self.assertEqual([g["gate"] for g in d["gates"]], ["g1", "g2", "g3", "g4", "g5"])
        self.assertTrue(d["pass"])
        self.assertEqual(last(p), "ALL PASS 5/5")
        # without approval and run: g4 not run, g5 pending
        p = py(GATE, "all", self.skill, "--episode", ep, "--reuse", "--json", out, env=env)
        self.assertEqual(p.returncode, 1)
        with open(out, encoding="utf-8") as f:
            d = json.load(f)
        v = {g["gate"]: g["verdict"] for g in d["gates"]}
        self.assertEqual(v["g4"], "NOT RUN")
        self.assertEqual(v["g5"], "PENDING")
        self.assertEqual(last(p), "ALL FAIL 3/5")
        self.assertRegex(p.stdout, r"(?m)^g5 +PENDING +G5 PENDING human")
        # an unreadable input (here: no measurement to reuse) is an ERROR row and exit 2, not a plain fail
        empty = os.path.join(H.tmp(self), "empty")
        os.makedirs(empty)
        p = py(GATE, "all", self.skill, "--episode", empty, "--reuse", "--json", out, env=env)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertRegex(p.stdout, r"(?m)^g2 +ERROR ")
        self.assertRegex(last(p), r"^ALL FAIL \d/5$")


if __name__ == "__main__":
    unittest.main()
