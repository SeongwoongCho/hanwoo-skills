"""video-forge gate.py g1 on a compiled skill: clean passes with a default warning; each planted fault fails."""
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
SENTENCE = "옛날 어느 마을에 커다란 우물이 하나 있었는데 아무도 그 바닥을 본 적이 없었다"


def py(*args):
    return subprocess.run([sys.executable, "-I"] + [str(a) for a in args], stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=300)


class Gate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.mkdtemp(prefix="vf-gate-")
        cls.clean = os.path.join(cls.base, "clean")
        p = py(os.path.join(VF, "scripts", "compile.py"), os.path.join(SHORT, "format.json"), "--sources",
               os.path.join(SHORT, "format.sources.json"), "--out", cls.clean,
               "--example", os.path.join(SHORT, "script.json"), os.path.join(SHORT, "scene.hand.js"))
        assert p.returncode == 0, p.stderr
        cls.refs = os.path.join(cls.base, "work", "refs", "ref1")
        os.makedirs(cls.refs)
        with open(os.path.join(cls.refs, "frame.png"), "wb") as f:
            f.write(b"\x89PNG not really a reference frame " + os.urandom(64))
        cls.tr = os.path.join(cls.base, "transcript.json")
        with open(cls.tr, "w", encoding="utf-8") as f:
            json.dump({"segments": [{"start": 0, "end": 3, "text": SENTENCE}]}, f, ensure_ascii=False)
        cls.deny = os.path.join(cls.base, "names.txt")
        with open(cls.deny, "w", encoding="utf-8") as f:
            f.write("zebulon\n")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.base, True)

    def copy(self):
        d = os.path.join(H.tmp(self), "skill")
        shutil.copytree(self.clean, d)
        return d

    def g1(self, skill, *extra):
        return py(GATE, "g1", skill, "--refs", os.path.dirname(self.refs), "--transcripts", self.tr, "--deny", self.deny,
                  *extra)

    def failed(self, skill, item, needle):
        p = self.g1(skill)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        fails = [ln for ln in p.stdout.splitlines() if ln.startswith("FAIL %s " % item)]
        self.assertTrue(any(needle in ln for ln in fails), "%r not in %s\n%s" % (needle, fails, p.stdout))
        self.assertRegex(p.stdout.strip().splitlines()[-1], r"^G1 FAIL fail=\d+ warn=\d+$")

    def append(self, path, text):
        with open(path, "a", encoding="utf-8") as f:
            f.write(text)

    def test_clean_passes_with_default_warning(self):
        out = os.path.join(H.tmp(self), "g1.json")
        p = self.g1(self.clean, "--json", out)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertRegex(p.stdout, r"(?m)^WARN default \d+ values left at default")
        self.assertRegex(p.stdout.strip().splitlines()[-1], r"^G1 PASS fail=0 warn=\d+$")
        with open(out, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["verdict"], "PASS")

    def test_without_refs_or_transcripts_the_leak_checks_warn(self):
        p = py(GATE, "g1", self.clean)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertRegex(p.stdout, r"(?m)^WARN leak-hash .*레퍼런스 누출 검사를 하지 못했다")
        self.assertRegex(p.stdout, r"(?m)^WARN leak-text .*레퍼런스 누출 검사를 하지 못했다")
        self.assertNotRegex(p.stdout, r"(?m)^PASS leak-")
        p = self.g1(self.clean)
        self.assertNotRegex(p.stdout, r"(?m)^WARN leak-")

    def test_missing_file(self):
        s = self.copy()
        shutil.move(os.path.join(s, "reference", "scene-guide.md"), os.path.join(s, "scene-guide.moved"))
        self.failed(s, "files", "reference/scene-guide.md")

    def test_section_order(self):
        s = self.copy()
        p = os.path.join(s, "SKILL.md")
        with open(p, encoding="utf-8") as f:
            t = f.read()
        t = t.replace("## 알려진 격차", "## TMP").replace("## 파일", "## 알려진 격차").replace("## TMP", "## 파일")
        with open(p, "w", encoding="utf-8") as f:
            f.write(t)
        self.failed(s, "files", "fixed order")

    def test_reference_file_copied_into_assets(self):
        s = self.copy()
        shutil.copy(os.path.join(self.refs, "frame.png"), os.path.join(s, "assets", "frame.png"))
        self.failed(s, "leak-hash", "assets/frame.png")

    def test_transcript_sentence_in_script_rules(self):
        s = self.copy()
        self.append(os.path.join(s, "reference", "script-rules.md"), "\n- " + SENTENCE + "\n")
        self.failed(s, "leak-text", "reference/script-rules.md:")

    def test_leak_pattern_line(self):
        s = self.copy()
        pat = os.path.join(H.tmp(self), "leak-patterns.txt")
        with open(pat, "w", encoding="utf-8") as f:
            f.write("궁금한 이야기 채널\n")
        self.append(os.path.join(s, "SKILL.md"), "\n궁금한 이야기 채널\n")
        p = py(GATE, "g1", s, "--leak-patterns", pat)
        self.assertEqual(p.returncode, 1)
        self.assertIn("FAIL leak-text SKILL.md:", p.stdout)

    def test_absolute_path(self):
        s = self.copy()
        self.append(os.path.join(s, "reference", "scene-guide.md"), "\n/home/x/work\n")
        self.failed(s, "abs-path", "reference/scene-guide.md:")

    def test_episodes_are_the_users_output_not_the_skill(self):
        # an episode made in the skill folder (its own check.py measure writes absolute paths) does not fail G1;
        # the packaged example under examples/ still does
        s = self.copy()
        os.makedirs(os.path.join(s, "episodes", "ep-001", "measure"))
        self.append(os.path.join(s, "episodes", "ep-001", "measure", "measure.json"), '{"src": "/' + 'home/x/ep.webm"}\n')
        p = self.g1(s)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertNotIn("episodes/", "\n".join(l for l in p.stdout.splitlines() if l.startswith("FAIL")))
        os.makedirs(os.path.join(s, "examples", "ep-000"), exist_ok=True)
        self.append(os.path.join(s, "examples", "ep-000", "notes.md"), "\n/home/x/work\n")
        self.failed(s, "abs-path", "examples/ep-000/notes.md:")
        # only the absolute-path check skips episodes/: denied words and transcript sentences there still fail
        e = self.copy()
        os.makedirs(os.path.join(e, "episodes", "ep-001"))
        self.append(os.path.join(e, "episodes", "ep-001", "upload.md"), "\nby Zebulon\n")
        self.failed(e, "abs-path", "episodes/ep-001/upload.md:")
        t = self.copy()
        os.makedirs(os.path.join(t, "episodes", "ep-001"))
        self.append(os.path.join(t, "episodes", "ep-001", "script.txt"), "\n" + SENTENCE + "\n")
        self.failed(t, "leak-text", "episodes/ep-001/script.txt:")

    def test_denied_word(self):
        s = self.copy()
        self.append(os.path.join(s, "assets", "templates", "upload.md"), "\nby Zebulon\n")
        self.failed(s, "abs-path", "assets/templates/upload.md:")

    def test_font_byte_changed(self):
        s = self.copy()
        p = os.path.join(s, "runtime", "fonts", "DoHyeon-Regular.ttf")
        with open(p, "r+b") as f:
            b = f.read(1)
            f.seek(0)
            f.write(bytes([b[0] ^ 1]))
        self.failed(s, "licences", "DoHyeon-Regular.ttf")

    def test_measurer_version_changed(self):
        s = self.copy()
        with open(os.path.join(s, "measure", "VERSION"), "w") as f:
            f.write("0.0.9\n")
        self.failed(s, "measurer", "measure/VERSION 0.0.9")

    def resum(self, skill):
        import importlib.util
        sp = importlib.util.spec_from_file_location("vf_compile_g", os.path.join(VF, "scripts", "compile.py"))
        c = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(c)
        ms = os.path.join(skill, "measure")
        with open(os.path.join(ms, "SHA256SUMS"), "w", encoding="utf-8") as f:
            f.write(c.sums_text(ms))

    def test_measurer_copy_changed_after_assembly(self):
        s = self.copy()
        self.append(os.path.join(s, "measure", "scripts", "shorts_kit.py"), "# changed\n")
        self.resum(s)                                   # SHA256SUMS redone: only SOURCE still knows
        self.failed(s, "measurer", "scripts/shorts_kit.py")

    def test_measurer_source_dirty_or_missing(self):
        s = self.copy()
        src = os.path.join(s, "measure", "SOURCE")
        with open(src, encoding="utf-8") as f:
            t = f.read()
        with open(src, "w", encoding="utf-8") as f:
            f.write(t.replace("uncommitted_changes no", "uncommitted_changes yes"))
        self.resum(s)
        self.failed(s, "measurer", "uncommitted")
        os.rename(src, src + ".gone")
        self.resum(s)
        self.failed(s, "measurer", "measure/SOURCE")

    def edit_source(self, skill, fn):
        src = os.path.join(skill, "measure", "SOURCE")
        with open(src, encoding="utf-8") as f:
            lines = f.read().splitlines()
        with open(src, "w", encoding="utf-8") as f:
            f.write("\n".join(fn(lines)) + "\n")
        self.resum(skill)

    def test_measurer_copy_and_its_record_changed_together(self):
        s = self.copy()
        kit = os.path.join(s, "measure", "scripts", "shorts_kit.py")
        self.append(kit, "# changed\n")
        import hashlib
        with open(kit, "rb") as f:
            h = hashlib.sha256(f.read()).hexdigest()
        # per-file record redone too: only content_sha256 still knows
        self.edit_source(s, lambda ls: ["sha256 %s scripts/shorts_kit.py" % h if ln.endswith(" scripts/shorts_kit.py")
                                        and ln.startswith("sha256 ") else ln for ln in ls])
        self.failed(s, "measurer", "content_sha256")

    def test_expected_hash_differs(self):
        s = self.copy()
        self.edit_source(s, lambda ls: [("expected_sha256 %s from --measurer-hash" % ("0" * 64))
                                        if ln.startswith("expected_sha256 ") else ln for ln in ls])
        self.failed(s, "measurer", "expected_sha256")

    def test_source_without_content_hash(self):
        s = self.copy()
        self.edit_source(s, lambda ls: [ln for ln in ls if not ln.startswith("content_sha256 ")])
        self.failed(s, "measurer", "content_sha256")

    def fake_measure(self):
        vm = os.path.join(H.tmp(self), "vm")
        real = os.path.join(H.REPO, "skills", "video-measure")
        shutil.copytree(os.path.join(real, "scripts"), os.path.join(vm, "scripts"))
        shutil.copytree(os.path.join(real, "profiles"), os.path.join(vm, "profiles"))
        shutil.copy(os.path.join(real, "VERSION"), os.path.join(vm, "VERSION"))
        return vm

    def compile_with(self, vm, *extra):
        out = os.path.join(H.tmp(self), "skill")
        p = py(os.path.join(VF, "scripts", "compile.py"), os.path.join(SHORT, "format.json"), "--sources",
               os.path.join(SHORT, "format.sources.json"), "--out", out, "--measure-src", vm, *extra)
        self.assertEqual(p.returncode, 0, p.stderr)
        return out

    def test_unknown_commit_without_expected_hash_fails(self):
        vm = self.fake_measure()                                    # no git: commit unknown
        self.failed(self.compile_with(vm), "measurer", "commit unknown")

    def test_unknown_commit_with_expected_hash_passes_then_one_char_fails(self):
        vm = self.fake_measure()
        h = py(os.path.join(VF, "scripts", "compile.py"), "measurer-hash", vm, "--profile", "vertical-short").stdout.strip()
        s = self.compile_with(vm, "--measurer-hash", h)
        p = self.g1(s)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertRegex(p.stdout, r"(?m)^PASS measurer ")
        # one character of the copy changed, VERSION kept, SHA256SUMS redone, the record of the file redone
        kit = os.path.join(s, "measure", "scripts", "vm_common.py")
        with open(kit, encoding="utf-8") as f:
            t = f.read()
        with open(kit, "w", encoding="utf-8") as f:
            i = t.index("import")
            f.write(t[:i] + "I" + t[i + 1:])
        import hashlib
        with open(kit, "rb") as f:
            fh = hashlib.sha256(f.read()).hexdigest()
        self.edit_source(s, lambda ls: ["sha256 %s scripts/vm_common.py" % fh if ln.startswith("sha256 ")
                                        and ln.endswith(" scripts/vm_common.py") else ln for ln in ls])
        self.failed(s, "measurer", "content_sha256")

    def test_music_file_in_assets(self):
        s = self.copy()
        with open(os.path.join(s, "assets", "x.mp3"), "wb") as f:
            f.write(b"ID3 fake")
        self.failed(s, "licences", "assets/x.mp3")

    def test_music_file_with_a_rights_record_passes(self):
        s = self.copy()
        os.makedirs(os.path.join(s, "assets", "music"))
        with open(os.path.join(s, "assets", "music", "bed.mp3"), "wb") as f:
            f.write(b"ID3 fake")
        p = os.path.join(s, "assets", "assets.json")
        with open(p, encoding="utf-8") as f:
            doc = json.load(f)
        doc["assets"].append({"name": "music:bed", "file": "assets/music/bed.mp3", "license": "made by us", "src": "given"})
        with open(p, "w", encoding="utf-8") as f:
            json.dump(doc, f)
        r = self.g1(s)
        self.assertFalse([ln for ln in r.stdout.splitlines() if ln.startswith("FAIL licences")], r.stdout)

    def test_invalid_spec(self):
        s = self.copy()
        p = os.path.join(s, "format.json")
        with open(p, encoding="utf-8") as f:
            spec = json.load(f)
        spec["captions"]["knobs"]["size_px"] = "88px"
        with open(p, "w", encoding="utf-8") as f:
            json.dump(spec, f)
        self.failed(s, "spec", "validate")

    def test_not_a_skill_exits_2(self):
        self.assertEqual(py(GATE, "g1", H.tmp(self)).returncode, 2)


if __name__ == "__main__":
    unittest.main()
