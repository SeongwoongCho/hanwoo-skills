"""video-forge provenance.py: the source document of a compiled format skill."""
import json
import os
import re
import subprocess
import sys
import unittest

from tests import helpers as H

VF = os.path.join(H.REPO, "skills", "video-forge")
SHORT = os.path.join(VF, "evals", "manhole", "short")
SAMPLES = os.path.join(VF, "engine", "samples", "specs")
NOTES = {"refs": [{"id": "ref1", "measured_on": "2026-12-14", "fps": 30}],
         "differs": ["다른 캐릭터", "다른 칩 색", "다른 글꼴"], "music": {"file_role": "bed", "rights": "own"},
         "deliberate": ["끝 화면을 두지 않음"]}


def py(*args):
    return subprocess.run([sys.executable, "-I"] + [str(a) for a in args], stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=300)


def section(text, title):
    m = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(title), text, re.S | re.M)
    return m.group(1) if m else None


class Provenance(unittest.TestCase):
    def setUp(self):
        self.d = H.tmp(self)

    def compile(self, spec, sources, *extra):
        out = os.path.join(self.d, "skill")
        p = py(os.path.join(VF, "scripts", "compile.py"), spec, "--sources", sources, "--out", out, *extra)
        self.assertEqual(p.returncode, 0, p.stderr)
        return out

    def notes(self, obj):
        p = os.path.join(self.d, "notes.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        return p

    def test_compile_writes_it_with_notes_every_default_versions_and_licences(self):
        skill = self.compile(os.path.join(SHORT, "format.json"), os.path.join(SHORT, "format.sources.json"),
                             "--notes", self.notes(NOTES))
        with open(os.path.join(skill, "PROVENANCE.md"), encoding="utf-8") as f:
            t = f.read()
        with open(os.path.join(SHORT, "format.sources.json"), encoding="utf-8") as f:
            src = json.load(f)
        defaults = [p for p, e in src.items() if e.get("src") == "default"]
        sec = section(t, "사람이 안 고른 값")
        listed = re.findall(r"^- `([^`]+)`", sec, re.M)
        self.assertEqual(sorted(listed), sorted(defaults))
        self.assertIn("개수: %d" % len(defaults), sec)
        d = section(t, "레퍼런스와 첫눈에 다른 점 셋")
        self.assertIn("1. 다른 캐릭터", d)
        self.assertNotIn("없음", d)
        self.assertIn("ref1: 잰 날짜 2026-12-14", section(t, "레퍼런스"))
        lic = section(t, "묶어 넣은 글꼴·라이브러리·자산의 라이선스")
        self.assertIn("OFL", lic)
        v = section(t, "판 번호")
        for w in ("포맷 0.1.0", "엔진 0.1.0", "메타 스킬(video-forge) 0.1.0", "측정기(video-measure) 0.1.0"):
            self.assertIn(w, v)
        self.assertIn("고지:", section(t, "권리·허락·고지 의무"))
        self.assertNotIn("/home/", t)
        self.assertNotIn(self.d, t)
        self.assertNotRegex(t, r"/(home|Users|tmp)/")

    def test_two_differs_say_needed_before_packaging(self):
        skill = self.compile(*[os.path.join(SAMPLES, "three3d-vertical" + x) for x in (".json", ".sources.json")])
        out = os.path.join(self.d, "P.md")
        p = py(os.path.join(VF, "scripts", "provenance.py"), skill, "--notes", self.notes(dict(NOTES, differs=["a", "b"])),
               "--out", out, "--lang", "en")
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(out, encoding="utf-8") as f:
            t = f.read()
        self.assertIn("none — needed before packaging", section(t, "Three first-glance differences from the references"))
        lic = section(t, "Licences of bundled fonts, libraries and assets")
        self.assertIn("OFL", lic)
        self.assertIn("MIT", lic)
        for w in ("format 0.1.0", "engine 0.1.0", "meta skill (video-forge) 0.1.0", "measurer (video-measure) "):
            self.assertIn(w, section(t, "Version numbers"))

    def test_rerun_without_notes_keeps_the_compiled_notes(self):
        skill = self.compile(os.path.join(SHORT, "format.json"), os.path.join(SHORT, "format.sources.json"),
                             "--notes", self.notes(NOTES))
        p = py(os.path.join(VF, "scripts", "provenance.py"), skill)
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(os.path.join(skill, "PROVENANCE.md"), encoding="utf-8") as f:
            self.assertIn("1. 다른 캐릭터", f.read())

    def test_voice_engine_licence_and_no_new_sections_without_entries(self):
        skill = self.compile(os.path.join(SHORT, "format.json"), os.path.join(SHORT, "format.sources.json"),
                             "--notes", self.notes(NOTES))
        with open(os.path.join(skill, "PROVENANCE.md"), encoding="utf-8") as f:
            t = f.read()
        r = section(t, "권리·허락·고지 의무")
        self.assertIn("목소리 엔진 라이선스 supertonic-3: model: OpenRAIL-M", r)
        self.assertIsNone(section(t, "허락 기록"))
        self.assertIsNone(section(t, "사람이 고르지 않은 값(대역)"))

    def test_consent_and_stand_in_sections(self):
        skill = self.compile(os.path.join(SHORT, "format.json"), os.path.join(SHORT, "format.sources.json"),
                             "--notes", self.notes(NOTES))
        sp = os.path.join(skill, "sources.json")
        with open(sp, encoding="utf-8") as f:
            src = json.load(f)
        src["/voice/assets/clone_sample"] = {"kind": "asset", "src": "given", "note": "own voice confirmed by owner",
                                             "consent": {"who": "voice owner", "when": "2026-12-15", "scope": "this format"}}
        src["/voice/knobs/speed"] = {"kind": "knob", "src": "chosen", "round": "R03", "by": "stand-in", "owner": "human"}
        src["/audio/knobs/music_gain"] = {"kind": "knob", "src": "chosen", "round": "R05", "by": "human", "owner": "human"}
        with open(sp, "w", encoding="utf-8") as f:
            json.dump(src, f, ensure_ascii=False)
        for lang, title, stand, who in (("ko", "허락 기록", "사람이 고르지 않은 값(대역)", "누가 voice owner, 언제 2026-12-15, 범위 this format"),
                                        ("en", "Consent records", "Values no person picked (stand-in)",
                                         "who voice owner, when 2026-12-15, scope this format")):
            out = os.path.join(self.d, "P-%s.md" % lang)
            p = py(os.path.join(VF, "scripts", "provenance.py"), skill, "--out", out, "--lang", lang)
            self.assertEqual(p.returncode, 0, p.stderr)
            with open(out, encoding="utf-8") as f:
                t = f.read()
            c = section(t, title)
            self.assertIn("`/voice/assets/clone_sample`: " + who, c)
            self.assertIn("own voice confirmed by owner", c)
            s = section(t, stand)
            self.assertIn("`/voice/knobs/speed` = 1.0 (chosen, R03)", s)
            self.assertNotIn("music_gain", s)
        self.assertIn("by stand-in", t)
        self.assertIn("by human", t)

    def test_not_a_skill_exits_2(self):
        self.assertEqual(py(os.path.join(VF, "scripts", "provenance.py"), self.d).returncode, 2)


if __name__ == "__main__":
    unittest.main()
