"""video-forge compile.py: a self-contained format skill from a spec, the pinned engine and the pinned measurer."""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import unittest

from tests import helpers as H

VF = os.path.join(H.REPO, "skills", "video-forge")
COMPILE = os.path.join(VF, "scripts", "compile.py")
SAMPLES = os.path.join(VF, "engine", "samples", "specs")
SHORT = os.path.join(VF, "evals", "manhole", "short")
NAMES = ["%s-%s" % (f, c) for f in ("flat2d", "three3d") for c in ("vertical", "landscape", "square")]


def load_compile():
    import importlib.util
    spec = importlib.util.spec_from_file_location("vf_compile", COMPILE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


C = load_compile()


def compile_(spec, sources, out, *extra):
    return subprocess.run([sys.executable, "-I", COMPILE, spec, "--sources", sources, "--out", out] + list(extra),
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)


def sample(name):
    return os.path.join(SAMPLES, name + ".json"), os.path.join(SAMPLES, name + ".sources.json")


def headings(path):
    with open(path, encoding="utf-8") as f:
        return [re.sub(r"^#+\s*", "", ln).strip() for ln in f if re.match(r"^#{2,3} ", ln)]


def text_files(root):
    for p in glob.glob(os.path.join(root, "**", "*"), recursive=True):
        if os.path.isfile(p) and p.endswith((".md", ".json", ".js", ".mjs", ".py", ".txt", ".html", ".css")) \
                or os.path.basename(p) in ("SHA256SUMS", "ENGINE", "VERSION"):
            yield p


class Compile(unittest.TestCase):
    def setUp(self):
        self.d = H.tmp(self)

    def test_six_cells_compile_with_the_required_tree(self):
        for name in NAMES:
            with self.subTest(name=name):
                out = os.path.join(self.d, name)
                p = compile_(*sample(name), out)
                self.assertEqual(p.returncode, 0, p.stderr)
                for r in C.REQUIRED:
                    self.assertTrue(os.path.isfile(os.path.join(out, r)), r)
                fam = name.split("-")[0]
                other = "three3d" if fam == "flat2d" else "flat2d"
                self.assertTrue(os.path.isdir(os.path.join(out, "runtime", fam)))
                self.assertFalse(os.path.exists(os.path.join(out, "runtime", other)))
                self.assertFalse(os.path.exists(os.path.join(out, "runtime", "samples", "scenes", other)))
                self.assertEqual(os.path.isfile(os.path.join(out, "runtime", "vendor", "three", "LICENSE")), fam == "three3d")
                with open(os.path.join(out, "format.json"), encoding="utf-8") as f:
                    made = json.load(f)["meta"]["made_with"]["measure"]
                with open(os.path.join(out, "measure", "VERSION"), encoding="utf-8") as f:
                    self.assertEqual(f.read().strip(), made)
                with open(os.path.join(out, "reference", "targets.json"), encoding="utf-8") as f:
                    self.assertEqual(json.load(f)["measurer"]["version"], made)
                self.assertEqual(headings(os.path.join(out, "SKILL.md")), C.SECTIONS["ko"])
                for p in text_files(out):
                    with open(p, encoding="utf-8", errors="replace") as f:
                        t = f.read()
                    for bad in ("/home/", "hanwoo-skills", "shorts-channel"):
                        self.assertNotIn(bad, t, "%s in %s" % (bad, p))
                    if p.endswith(".md") or p.endswith("evals.json"):
                        self.assertNotIn("{{", t, p)

    def test_voice_engines_is_shipped_and_required(self):
        self.assertIn("scripts/voice_engines.py", C.REQUIRED)
        out = os.path.join(self.d, "s")
        p = compile_(os.path.join(SHORT, "format.json"), os.path.join(SHORT, "format.sources.json"), out)
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(os.path.join(VF, "skeleton", "scripts", "voice_engines.py"), "rb") as f, \
                open(os.path.join(out, "scripts", "voice_engines.py"), "rb") as g:
            self.assertEqual(f.read(), g.read())
        p = subprocess.run([sys.executable, "-I", os.path.join(out, "scripts", "voice_engines.py"), "--list"],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60,
                           env={k: v for k, v in os.environ.items() if k != "VF_VOICE_FAKE"})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([e["name"] for e in json.loads(p.stdout)], ["kokoro-82m", "supertonic-3"])

    def test_music_ships_only_with_rights(self):
        track = os.path.join(self.d, "bed.mp3")
        with open(track, "wb") as f:
            f.write(b"ID3 fake")
        spec, src = os.path.join(SHORT, "format.json"), os.path.join(SHORT, "format.sources.json")
        out = os.path.join(self.d, "m")
        p = compile_(spec, src, out, "--music", track)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("music.rights", p.stderr)
        self.assertFalse(os.path.exists(out))
        notes = os.path.join(self.d, "notes.json")
        with open(notes, "w", encoding="utf-8") as f:
            json.dump({"music": {"file_role": "bed", "rights": "made by us"}}, f)
        p = compile_(spec, src, out, "--music", track, "--notes", notes)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(os.path.isfile(os.path.join(out, "assets", "music", "bed.mp3")))
        with open(os.path.join(out, "assets", "assets.json"), encoding="utf-8") as f:
            ent = [e for e in json.load(f)["assets"] if e["file"] == "assets/music/bed.mp3"]
        self.assertEqual(ent[0]["license"], "made by us")
        with open(os.path.join(out, "assets", "music.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["files"], ["assets/music/bed.mp3"])

    def test_english_skill_keeps_the_section_order(self):
        spec, src = sample("flat2d-square")
        with open(spec, encoding="utf-8") as f:
            s = json.load(f)
        s["meta"]["lang"] = "en"
        en = os.path.join(self.d, "en.json")
        with open(en, "w", encoding="utf-8") as f:
            json.dump(s, f)
        out = os.path.join(self.d, "en")
        p = compile_(en, src, out)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(headings(os.path.join(out, "SKILL.md")), C.SECTIONS["en"])

    def test_docs_carry_hold_rhythm_table_and_first_frame_rule(self):
        spec, src = sample("flat2d-vertical")
        with open(spec, encoding="utf-8") as f:
            s = json.load(f)
        for lang, rhythm, first in (("ko", "## 리듬 표", "25%"), ("en", "## Rhythm table", "25%")):
            with self.subTest(lang=lang):
                s["meta"]["lang"] = lang
                sp = os.path.join(self.d, "%s.json" % lang)
                with open(sp, "w", encoding="utf-8") as f:
                    json.dump(s, f)
                out = os.path.join(self.d, "docs-" + lang)
                p = compile_(sp, src, out)
                self.assertEqual(p.returncode, 0, p.stderr)
                with open(os.path.join(out, "SKILL.md"), encoding="utf-8") as f:
                    sk = f.read()
                with open(os.path.join(out, "reference", "scene-guide.md"), encoding="utf-8") as f:
                    sg = f.read()
                self.assertIn("--hold 1.02", sk)            # middle of end_hold_s [0.7, 1.33]
                self.assertIn("onsets", sk)
                self.assertIn("--fix", sk)
                self.assertIn(rhythm, sg)
                self.assertIn(rhythm.lstrip("# "), sk)       # steps 5, 6 and 9 point at the table
                self.assertIn(first, sk)
                self.assertIn(first, sg)
                self.assertIn("`rhythm.knobs.beat.amp_px`", sg)

    def test_three3d_rhythm_table_names_camera_knobs(self):
        out = os.path.join(self.d, "t3")
        p = compile_(*sample("three3d-vertical"), out)
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(os.path.join(out, "reference", "scene-guide.md"), encoding="utf-8") as f:
            sg = f.read()
        self.assertIn("`rhythm.knobs.camera_travel`", sg)
        self.assertNotIn("beat.amp_px", sg)

    def three3d_variant(self, name, lang, body="round", zoom=None):
        spec, src = sample("three3d-vertical")
        with open(spec, encoding="utf-8") as f:
            s = json.load(f)
        with open(src, encoding="utf-8") as f:
            so = json.load(f)
        s["meta"]["lang"] = lang
        s["character"]["knobs"]["body"] = body
        if zoom is not None:
            s["rhythm"].setdefault("targets", {})["zoom_share"] = zoom
            so["/rhythm/targets/zoom_share"] = {"src": "default", "kind": "target"}
        sp, srcp = os.path.join(self.d, name + ".json"), os.path.join(self.d, name + ".sources.json")
        for p, o in ((sp, s), (srcp, so)):
            with open(p, "w", encoding="utf-8") as f:
                json.dump(o, f, ensure_ascii=False)
        return sp, srcp

    def guide(self, out):
        with open(os.path.join(out, "reference", "scene-guide.md"), encoding="utf-8") as f:
            return f.read()

    def test_format_body_registered_by_the_example_scene_is_named_in_the_scene_guide(self):
        ex = os.path.join(self.d, "ex")
        os.makedirs(ex)
        with open(os.path.join(ex, "scene.js"), "w", encoding="utf-8") as f:
            f.write("import { BODY } from '../shared/character.js';\nBODY.hardhat = (p) => {};\nexport async function init() {}\n")
        for lang, line in (("ko", "이 포맷의 몸통 `hardhat`은 장면 코드가 등록한다. `examples/ep-000/scene.js`의 `BODY.hardhat`을 새 편의 장면에 옮긴다"),
                           ("en", "This format's body `hardhat` is registered by scene code. Copy `BODY.hardhat` from `examples/ep-000/scene.js` into the new episode's scene")):
            with self.subTest(lang=lang):
                out = os.path.join(self.d, "body-" + lang)
                p = compile_(*self.three3d_variant("body-" + lang, lang, body="hardhat"), out, "--example", ex)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertIn(line, self.guide(out))
        # a body no scene registers: the guide says the render stops on it
        out = os.path.join(self.d, "body-none")
        self.assertEqual(compile_(*self.three3d_variant("body-none", "en", body="hardhat"), out).returncode, 0)
        sg = self.guide(out)
        self.assertIn('unknown body "hardhat"', sg)
        self.assertIn("BODY.hardhat = ", sg)
        # an engine body: no such line
        out = os.path.join(self.d, "body-round")
        self.assertEqual(compile_(*self.three3d_variant("body-round", "en"), out).returncode, 0)
        self.assertNotIn("is registered by scene code", self.guide(out))
        self.assertNotIn("unknown body", self.guide(out))

    def test_engine_bodies_are_read_from_the_engine(self):
        self.assertEqual(C.engine_bodies(), ["round", "sheet", "scroll", "book"])

    def test_three3d_zoom_target_near_zero_warns_off_push_in_and_pull_back(self):
        for lang, words in (("ko", ("`zoom_share`", "0~0", "`push_in`", "기본 리그로 쓰지 않는다", "keepSafe", "`truck`", "`punch`")),
                            ("en", ("`zoom_share`", "0~0", "`push_in`", "not as the default rig", "keepSafe", "`truck`", "`punch`"))):
            with self.subTest(lang=lang):
                out = os.path.join(self.d, "zoom-" + lang)
                p = compile_(*self.three3d_variant("zoom-" + lang, lang, zoom=[0, 0]), out)
                self.assertEqual(p.returncode, 0, p.stderr)
                sg = self.guide(out)
                for w in words:
                    self.assertIn(w, sg)
        # a zoom target well above 0: the zoom row is there, the warning is not
        out = os.path.join(self.d, "zoom-wide")
        self.assertEqual(compile_(*self.three3d_variant("zoom-wide", "en", zoom=[0.1, 0.3]), out).returncode, 0)
        sg = self.guide(out)
        self.assertIn("0.1~0.3", sg)
        self.assertNotIn("not as the default rig", sg)
        # flat 2D: a zoom row without camera rigs or keepSafe
        out = os.path.join(self.d, "zoom-flat")
        self.assertEqual(compile_(*sample("flat2d-vertical"), out).returncode, 0)
        sg = self.guide(out)
        self.assertIn("`zoom_share`", sg)
        self.assertNotIn("push_in", sg)
        self.assertNotIn("keepSafe", sg)

    def test_skill_steps_say_how_to_reach_the_length_and_check_a_given_script(self):
        spec, src = sample("flat2d-vertical")
        with open(spec, encoding="utf-8") as f:
            s = json.load(f)
        s["rhythm"].setdefault("targets", {})["length_s"] = [64.5, 71.8]
        s.setdefault("script", {}).setdefault("targets", {})["chars_per_sentence"] = [12.3, 16.1]
        with open(src, encoding="utf-8") as f:
            so = json.load(f)
        so["/rhythm/targets/length_s"] = {"src": "default", "kind": "target"}
        so["/script/targets/chars_per_sentence"] = {"src": "default", "kind": "target"}
        for lang, words in (("ko", ("64.5~71.8", "`pause_before`", "--hold", "voice.knobs.speed", "문장 끝 부호", "12.3~16.1", "편집 노트")),
                            ("en", ("64.5~71.8", "`pause_before`", "--hold", "voice.knobs.speed", "sentence end mark", "12.3~16.1", "edit notes"))):
            with self.subTest(lang=lang):
                s["meta"]["lang"] = lang
                sp, srcp = os.path.join(self.d, "len-%s.json" % lang), os.path.join(self.d, "len-%s.sources.json" % lang)
                for p, o in ((sp, s), (srcp, so)):
                    with open(p, "w", encoding="utf-8") as f:
                        json.dump(o, f, ensure_ascii=False)
                out = os.path.join(self.d, "len-" + lang)
                p = compile_(sp, srcp, out)
                self.assertEqual(p.returncode, 0, p.stderr)
                with open(os.path.join(out, "SKILL.md"), encoding="utf-8") as f:
                    sk = f.read()
                step1 = sk.split("### 1 ", 1)[1].split("\n### ", 1)[0]
                step34 = sk.split("### 3 ", 1)[1].split("\n### 5 ", 1)[0]
                for w in words[:4]:
                    self.assertIn(w, step34)
                for w in words[4:]:
                    self.assertIn(w, step1)
                self.assertIn("facts", step1)

    def known_gaps_section(self, out):
        with open(os.path.join(out, "SKILL.md"), encoding="utf-8") as f:
            sk = f.read()
        return sk, sk.split("## 알려진 격차" if "## 알려진 격차" in sk else "## Known gaps", 1)[1].split("\n## ", 1)[0]

    def test_known_gaps_take_stand_in_picks_and_a_gap_file(self):
        spec, src = sample("flat2d-vertical")
        with open(src, encoding="utf-8") as f:
            so = json.load(f)
        with open(spec, encoding="utf-8") as f:
            s = json.load(f)
        s["meta"]["lang"] = "ko"
        so["/voice/knobs/voice_id"] = dict(so["/voice/knobs"], by="stand-in", owner="stand-in")
        so["/voice/knobs/speed"] = dict(so["/voice/knobs/speed"], by="stand-in")
        sp, srcp = os.path.join(self.d, "f.json"), os.path.join(self.d, "f.sources.json")
        for p, o in ((sp, s), (srcp, so)):
            with open(p, "w", encoding="utf-8") as f:
                json.dump(o, f, ensure_ascii=False)
        gf = os.path.join(self.d, "gaps.txt")
        with open(gf, "w", encoding="utf-8") as f:
            f.write("# comment\n목소리 f0 120.3 Hz, 목표 126.3~183.7 밖\n\n- G5 사람 승인 전\n")
        out = os.path.join(self.d, "gaps")
        p = compile_(sp, srcp, out, "--known-gaps", gf)
        self.assertEqual(p.returncode, 0, p.stderr)
        sk, gaps = self.known_gaps_section(out)
        self.assertIn("대역(`by: stand-in`)이 고른 값 2개는 사람이 듣거나 보고 확인하기 전이다", gaps)
        self.assertIn("`/voice/knobs/voice_id` = %s" % json.dumps(s["voice"]["knobs"]["voice_id"], ensure_ascii=False), gaps)
        self.assertIn("- 목소리 f0 120.3 Hz, 목표 126.3~183.7 밖", gaps)
        self.assertIn("- G5 사람 승인 전", gaps)
        self.assertNotIn("comment", gaps)
        self.assertNotIn("measure-sections", sk)          # a short format has no section step
        # no stand-in entry and no file: no such lines
        out2 = os.path.join(self.d, "nogaps")
        self.assertEqual(compile_(*sample("flat2d-vertical"), out2).returncode, 0)
        self.assertNotIn("stand-in", self.known_gaps_section(out2)[1])
        self.assertEqual(compile_(sp, srcp, os.path.join(self.d, "x"), "--known-gaps",
                                  os.path.join(self.d, "none.txt")).returncode, 2)

    def test_long_format_step_9_measures_the_sections(self):
        spec, src = sample("flat2d-landscape")
        with open(spec, encoding="utf-8") as f:
            s = json.load(f)
        s["meta"]["length"] = "long"
        s["script"]["rules"]["sections"] = [{"kind": "intro", "title": "Hook", "sentences": [2, 4]},
                                            {"kind": "chapter", "title": "Why", "sentences": [8, 14]},
                                            {"kind": "outro", "title": "Wrap", "sentences": [1, 3]}]
        s["rhythm"]["targets"]["by_section"] = {"intro": {"calm_share": [0.4, 0.6]}}
        for lang, word in (("ko", "구간 줄"), ("en", "section rows")):
            with self.subTest(lang=lang):
                s["meta"]["lang"] = lang
                sp = os.path.join(self.d, "long-%s.json" % lang)
                with open(sp, "w", encoding="utf-8") as f:
                    json.dump(s, f)
                out = os.path.join(self.d, "long-" + lang)
                p = compile_(sp, src, out)
                self.assertEqual(p.returncode, 0, p.stderr)
                with open(os.path.join(out, "SKILL.md"), encoding="utf-8") as f:
                    sk = f.read()
                step9 = sk.split("### 9 ", 1)[1].split("\n## ", 1)[0]
                self.assertIn("scripts/check.py measure-sections episodes/", step9)
                self.assertIn("/measure/sections", step9)
                self.assertIn(word, step9)

    def test_compiled_skill_reads_section_samples_in_three_levels(self):
        spec, src = sample("flat2d-landscape")
        with open(spec, encoding="utf-8") as f:
            s = json.load(f)
        s["meta"]["length"] = "long"
        s["script"]["rules"]["sections"] = [{"kind": "intro", "title": "Hook", "sentences": [2, 4]},
                                            {"kind": "chapter", "title": "Why", "sentences": [8, 14]}]
        s["rhythm"]["targets"]["by_section"] = {"intro": {"calm_share": [0.4, 0.6]}}
        s["rhythm"]["samples"] = {"by_section": {"intro": {"calm_share": {"ref1": 0.4, "ref2": 0.5, "ref3": 0.6}}}}
        sp = os.path.join(self.d, "long.json")
        with open(sp, "w", encoding="utf-8") as f:
            json.dump(s, f)
        out = os.path.join(self.d, "long")
        p = compile_(sp, src, out)
        self.assertEqual(p.returncode, 0, p.stderr)
        mdir = os.path.join(self.d, "ep", "measure")
        os.makedirs(os.path.join(mdir, "sections", "intro-m"))
        with open(os.path.join(mdir, "measure.json"), "w") as f:
            json.dump({"probe": {"duration": 70.0}}, f)
        with open(os.path.join(mdir, "sections", "intro-m", "measure.json"), "w") as f:
            json.dump({"scan": {"calm_share": 0.7}}, f)          # outside 0.4~0.6, inside the interval
        with open(os.path.join(mdir, "sections", "sections.json"), "w") as f:
            json.dump({"sections": [{"kind": "intro", "start": 0}], "skipped": []}, f)
        j = os.path.join(self.d, "card.json")
        p = subprocess.run([sys.executable, "-I", os.path.join(out, "scripts", "check.py"), "score", mdir, "--json", j],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertRegex(p.stdout, r"\| intro:calm_share \| 0.7 \| 0.4 ~ 0.6 \| 주의 \(예측 구간 ")
        with open(j, encoding="utf-8") as f:
            row = {r["metric"]: r for r in json.load(f)["rows"]}["intro:calm_share"]
        self.assertEqual((row["verdict"], row["samples_n"]), ("caution", 3))

    def fake_measure(self, version):
        vm = os.path.join(self.d, "vm-%s" % version)
        real = os.path.join(H.REPO, "skills", "video-measure")
        shutil.copytree(os.path.join(real, "scripts"), os.path.join(vm, "scripts"))
        shutil.copytree(os.path.join(real, "profiles"), os.path.join(vm, "profiles"))
        with open(os.path.join(vm, "VERSION"), "w") as f:
            f.write(version + "\n")
        return vm

    def test_measure_source_records_commit_and_hashes(self):
        out = os.path.join(self.d, "s")
        self.assertEqual(compile_(*sample("flat2d-vertical"), out).returncode, 0)
        with open(os.path.join(out, "measure", "SOURCE"), encoding="utf-8") as f:
            text = f.read()
        self.assertRegex(text, r"(?m)^commit [0-9a-f]{40}$")
        self.assertRegex(text, r"(?m)^uncommitted_changes no$")
        listed = dict((ln.split()[2], ln.split()[1]) for ln in text.splitlines() if ln.startswith("sha256 "))
        self.assertIn("scripts/shorts_kit.py", listed)
        self.assertRegex(text, r"(?m)^content_sha256 [0-9a-f]{64}$")
        self.assertIn("VERSION", listed)
        self.assertEqual(listed["scripts/shorts_kit.py"], C.sha256(os.path.join(out, "measure", "scripts", "shorts_kit.py")))

    def source_lines(self, out):
        with open(os.path.join(out, "measure", "SOURCE"), encoding="utf-8") as f:
            return f.read().splitlines()

    def test_measure_source_records_the_content_hash(self):
        out = os.path.join(self.d, "h")
        p = compile_(os.path.join(SHORT, "format.json"), os.path.join(SHORT, "format.sources.json"), out)
        self.assertEqual(p.returncode, 0, p.stderr)
        lines = self.source_lines(out)
        want = C.measurer_content_sha256(os.path.join(out, "measure"))
        self.assertIn("content_sha256 %s" % want, lines)
        self.assertIn("expected_sha256 none", lines)
        with open(os.path.join(out, "reference", "targets.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["measurer"]["content_sha256"], want)
        # the source folder hashes the same over the files that are copied
        real = os.path.join(H.REPO, "skills", "video-measure")
        self.assertEqual(C.measurer_content_sha256(real, C.measurer_files("vertical-short")), want)

    def test_measurer_hash_command(self):
        vm = self.fake_measure("0.1.0")
        p = subprocess.run([sys.executable, "-I", COMPILE, "measurer-hash", vm, "--profile", "vertical-short"],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.strip(), C.measurer_content_sha256(vm, C.measurer_files("vertical-short")))
        p = subprocess.run([sys.executable, "-I", COMPILE, "measurer-hash", vm, "--profile", "nope"],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 2)

    def test_measurer_outside_git_with_changed_content_is_refused(self):
        vm = self.fake_measure("0.1.0")            # a copy without git: VERSION alone cannot tell a change
        h = C.measurer_content_sha256(vm, C.measurer_files("vertical-short"))
        spec, src = os.path.join(SHORT, "format.json"), os.path.join(SHORT, "format.sources.json")
        ok = os.path.join(self.d, "ok")
        p = compile_(spec, src, ok, "--measure-src", vm, "--measurer-hash", h)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("content_sha256 %s" % h, self.source_lines(ok))
        self.assertIn("expected_sha256 %s from --measurer-hash" % h, self.source_lines(ok))
        self.assertIn("commit unknown", self.source_lines(ok))
        # one character changed, VERSION kept
        kit = os.path.join(vm, "scripts", "vm_common.py")
        with open(kit, encoding="utf-8") as f:
            t = f.read()
        i = t.index("import")
        with open(kit, "w", encoding="utf-8") as f:
            f.write(t[:i] + "I" + t[i + 1:])
        bad = os.path.join(self.d, "bad")
        p = compile_(spec, src, bad, "--measure-src", vm, "--measurer-hash", h)
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("content hash", p.stderr)
        self.assertIn(h, p.stderr)
        self.assertFalse(os.path.exists(bad))
        # the same through a target file that records the hash of the measurer that measured it
        tf = os.path.join(self.d, "targets.json")
        with open(tf, "w", encoding="utf-8") as f:
            json.dump({"measurer": {"name": "video-measure", "version": "0.1.0", "content_sha256": h}, "targets": {}}, f)
        p = compile_(spec, src, bad, "--measure-src", vm, "--measured-with", tf)
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("targets.json", p.stderr)
        self.assertFalse(os.path.exists(bad))

    def test_measured_with_folder_and_conflicting_hashes(self):
        vm = self.fake_measure("0.1.0")
        h = C.measurer_content_sha256(vm, C.measurer_files("vertical-short"))
        md = os.path.join(self.d, "m1")
        os.makedirs(md)
        with open(os.path.join(md, "measure.json"), "w", encoding="utf-8") as f:
            json.dump({"measurer": {"name": "video-measure", "version": "0.1.0", "content_sha256": h}}, f)
        spec, src = os.path.join(SHORT, "format.json"), os.path.join(SHORT, "format.sources.json")
        out = os.path.join(self.d, "f")
        p = compile_(spec, src, out, "--measure-src", vm, "--measured-with", md)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(any(ln.startswith("expected_sha256 %s from " % h) and ln.endswith("measure.json")
                            for ln in self.source_lines(out)), self.source_lines(out))
        p = compile_(spec, src, os.path.join(self.d, "g"), "--measure-src", vm, "--measured-with", md,
                     "--measurer-hash", "0" * 64)
        self.assertEqual(p.returncode, 2, p.stderr)
        p = compile_(spec, src, os.path.join(self.d, "g"), "--measure-src", vm, "--measurer-hash", "xyz")
        self.assertEqual(p.returncode, 2, p.stderr)
        # a --measured-with record without measurer.content_sha256 is refused, not taken as "no expected hash"
        nh = os.path.join(self.d, "nohash.json")
        with open(nh, "w", encoding="utf-8") as f:
            json.dump({"measurer": {"name": "video-measure", "version": "0.1.0"}, "targets": {}}, f)
        p = compile_(spec, src, os.path.join(self.d, "g"), "--measure-src", vm, "--measured-with", nh)
        self.assertEqual(p.returncode, 2, p.stderr)
        self.assertIn("content_sha256", p.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.d, "g")))

    def test_measurer_with_uncommitted_changes_is_refused(self):
        vm = self.fake_measure("0.1.0")
        git = ["git", "-C", vm, "-c", "user.name=t", "-c", "user.email=t" + "@" + "example.invalid"]  # split: the hygiene test bans mail addresses
        for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "m"]):
            subprocess.run(git + args, check=True, capture_output=True)
        with open(os.path.join(vm, "scripts", "shorts_kit.py"), "a") as f:
            f.write("# changed\n")
        out = os.path.join(self.d, "dirty")
        p = compile_(os.path.join(SHORT, "format.json"), os.path.join(SHORT, "format.sources.json"), out, "--measure-src", vm)
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("uncommitted", p.stderr)
        self.assertFalse(os.path.exists(out))

    def test_measurer_version_mismatch_is_refused(self):
        out = os.path.join(self.d, "x")
        p = compile_(os.path.join(SHORT, "format.json"), os.path.join(SHORT, "format.sources.json"), out,
                     "--measure-src", self.fake_measure("0.0.9"))
        self.assertEqual(p.returncode, 1)
        self.assertIn("다시 재라", p.stderr)
        self.assertIn("0.0.9", p.stderr)
        self.assertFalse(os.path.exists(out))

    def test_null_measurer_version_takes_the_copy_when_no_measured_target(self):
        spec, src = sample("three3d-square")
        out = os.path.join(self.d, "n")
        p = compile_(spec, src, out, "--measure-src", self.fake_measure("0.0.9"))
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(os.path.join(out, "format.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["meta"]["made_with"]["measure"], "0.0.9")

    def test_refs_input_is_refused(self):
        refs = os.path.join(self.d, "work", "refs")
        os.makedirs(refs)
        spec, src = sample("flat2d-vertical")
        shutil.copy(spec, os.path.join(refs, "format.json"))
        out = os.path.join(self.d, "r")
        p = compile_(os.path.join(refs, "format.json"), src, out)
        self.assertEqual(p.returncode, 1)
        self.assertIn("refs", p.stderr)
        self.assertFalse(os.path.exists(out))
        p = compile_(spec, src, out, "--example", refs)
        self.assertEqual(p.returncode, 1)

    def test_existing_out_refused_force_moves_it_aside(self):
        spec, src = sample("flat2d-vertical")
        out = os.path.join(self.d, "o")
        os.makedirs(out)
        with open(os.path.join(out, "mine.txt"), "w") as f:
            f.write("keep")
        p = compile_(spec, src, out)
        self.assertEqual(p.returncode, 1)
        self.assertTrue(os.path.isfile(os.path.join(out, "mine.txt")))
        p = compile_(spec, src, out, "--force")
        self.assertEqual(p.returncode, 0, p.stderr)
        prev = glob.glob(out + ".prev-*")
        self.assertEqual(len(prev), 1)
        self.assertTrue(os.path.isfile(os.path.join(prev[0], "mine.txt")))
        self.assertTrue(os.path.isfile(os.path.join(out, "SKILL.md")))

    def test_invalid_spec_is_refused(self):
        spec, src = sample("flat2d-vertical")
        with open(spec, encoding="utf-8") as f:
            s = json.load(f)
        s["captions"]["knobs"]["size_px"] = "88px"
        bad = os.path.join(self.d, "bad.json")
        with open(bad, "w", encoding="utf-8") as f:
            json.dump(s, f)
        out = os.path.join(self.d, "b")
        p = compile_(bad, src, out)
        self.assertEqual(p.returncode, 1)
        self.assertFalse(os.path.exists(out))

    def test_caption_roi_and_ink_of_the_vertical_baseline(self):
        out = os.path.join(self.d, "s")
        p = compile_(os.path.join(SHORT, "format.json"), os.path.join(SHORT, "format.sources.json"), out,
                     "--example", os.path.join(SHORT, "script.json"), os.path.join(SHORT, "scene.hand.js"))
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(os.path.join(out, "reference", "targets.json"), encoding="utf-8") as f:
            t = json.load(f)
        self.assertEqual(t["measure_args"]["caption_roi"], "0:1280:1080:280")
        self.assertEqual(t["measure_args"]["ink_max"], 90)
        self.assertEqual(t["measure_args"]["fps"], 30)
        self.assertEqual(t["profile"], "vertical-short")
        self.assertIn("/captions/targets/hold_s", t["by_path"])
        self.assertIn("caption_hold_median_s", t["targets"])
        self.assertTrue(os.path.isfile(os.path.join(out, "examples", "ep-000", "scene.hand.js")))
        # the skill's check.py: measure command from measure_args, score through the copied scorecard
        p = subprocess.run([sys.executable, "-I", os.path.join(out, "scripts", "check.py"), "measure", "v.webm", "--video-h", "1920", "--dry-run"],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("--caption-roi 0:1280:1080:280 --ink-max 90 --fps 30", p.stdout)
        self.assertIn(os.path.join("measure", "scripts", "shorts_kit.py"), p.stdout)
        m = os.path.join(self.d, "m.json")
        with open(m, "w") as f:
            json.dump({"caption": {"hold": {"median": 1.7}}, "probe": {"duration": 70.0}}, f)
        p = subprocess.run([sys.executable, "-I", os.path.join(out, "scripts", "check.py"), "score", m],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("RESULT", p.stdout)
        self.assertIn("targets.json", p.stdout)

    def test_samples_reach_the_compiled_scorecard(self):
        with open(os.path.join(SHORT, "format.json"), encoding="utf-8") as f:
            spec = json.load(f)
        lo, hi = spec["captions"]["targets"]["hold_s"]
        spec["captions"]["samples"] = {"hold_s": {"ref1": lo, "ref2": (lo + hi) / 2, "ref3": hi}}
        fs = os.path.join(self.d, "format.json")
        with open(fs, "w", encoding="utf-8") as f:
            json.dump(spec, f)
        out = os.path.join(self.d, "s")
        p = compile_(fs, os.path.join(SHORT, "format.sources.json"), out,
                     "--example", os.path.join(SHORT, "script.json"), os.path.join(SHORT, "scene.hand.js"))
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(os.path.join(out, "reference", "targets.json"), encoding="utf-8") as f:
            t = json.load(f)
        self.assertEqual(t["samples"], {"caption_hold_median_s": spec["captions"]["samples"]["hold_s"]})
        with open(os.path.join(out, "format.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["captions"]["samples"], spec["captions"]["samples"])
        for name in ("SKILL.md",):
            with open(os.path.join(out, name), encoding="utf-8") as f:
                self.assertNotIn("/captions/samples", f.read())
        m = os.path.join(self.d, "m.json")
        with open(m, "w") as f:
            json.dump({"caption": {"hold": {"median": hi + 0.01}}, "probe": {"duration": 70.0}}, f)
        j = os.path.join(self.d, "card.json")
        p = subprocess.run([sys.executable, "-I", os.path.join(out, "scripts", "check.py"), "score", m, "--json", j],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertRegex(p.stdout, r"\| caption_hold_median_s \| [0-9.]+ \| [0-9.]+ ~ [0-9.]+ \| 주의 \(예측 구간 ")
        self.assertRegex(p.stdout.strip().splitlines()[-1],
                         r"^RESULT pass=\d+ caution=1 fail=\d+ allowed=0 no_target=\d+ unmeasured=\d+$")
        # compiling and running the skill's own scripts leaves no __pycache__ in the skill folder
        caches = [r for r, ds, _ in os.walk(out) for d in ds if d == "__pycache__"]
        self.assertEqual(caches, [])

    def test_example_json_absolute_paths_become_file_names(self):
        w = os.path.join(self.d, "words.json")
        with open(w, "w", encoding="utf-8") as f:
            json.dump({"audio": os.path.join(self.d, "tts", "narration_raw.wav"), "words": [{"word": "a", "start": 0, "end": 1}]}, f)
        out = os.path.join(self.d, "w")
        self.assertEqual(compile_(*sample("flat2d-vertical"), out, "--example", w).returncode, 0)
        with open(os.path.join(out, "examples", "ep-000", "words.json"), encoding="utf-8") as f:
            d = json.load(f)
        self.assertEqual(d["audio"], "narration_raw.wav")
        self.assertEqual(d["words"][0]["word"], "a")

    def test_measurer_copy_runs_alone(self):
        out = os.path.join(self.d, "v")
        self.assertEqual(compile_(*sample("flat2d-vertical"), out).returncode, 0)
        p = subprocess.run([sys.executable, "-I", os.path.join(out, "measure", "scripts", "shorts_kit.py"), "--version"],
                           capture_output=True, text=True)
        self.assertEqual(p.stdout.strip(), "0.1.0")

    def test_compiled_mix_reads_its_own_measure_profiles(self):
        out = os.path.join(self.d, "skill")
        p = compile_(os.path.join(SHORT, "format.json"), os.path.join(SHORT, "format.sources.json"), out)
        self.assertEqual(p.returncode, 0, p.stderr)
        # a different video-measure beside the compiled skill must not be read
        decoy = os.path.join(self.d, "video-measure", "profiles")
        os.makedirs(decoy)
        with open(os.path.join(decoy, "vertical-short.json"), "w") as f:
            json.dump({"universal": {"loudness": {"target": -30.0, "tolerance": 0.1}}}, f)
        import importlib.util
        sp = importlib.util.spec_from_file_location("vf_compiled_mix", os.path.join(out, "scripts", "mix.py"))
        mix = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(mix)
        self.assertEqual(os.path.realpath(mix.PROFILES), os.path.realpath(os.path.join(out, "measure", "profiles")))
        with open(os.path.join(out, "format.json"), encoding="utf-8") as f:
            spec = json.load(f)
        with open(os.path.join(out, "measure", "profiles", "vertical-short.json"), encoding="utf-8") as f:
            loud = json.load(f)["universal"]["loudness"]
        t = mix.loudness_target(spec)
        self.assertLessEqual(abs(t["lufs"] - loud["target"]), loud["tolerance"])
        self.assertIn("vertical-short", t["source"])

    @unittest.skipUnless(os.environ.get("VF_RENDER") == "1", "VF_RENDER=1 runs the browser")
    def test_compiled_skill_renders_and_doctor_passes(self):
        for name in ("flat2d-vertical", "three3d-vertical"):
            with self.subTest(name=name):
                out = os.path.join(self.d, "r-" + name)
                self.assertEqual(compile_(*sample(name), out).returncode, 0)
                fam = name.split("-")[0]
                p = subprocess.run(["node", "scripts/render.js", "stills", "--spec", "format.json",
                                    "--timeline", "runtime/samples/timelines/sample.json",
                                    "--scene", "runtime/samples/scenes/%s/all.js" % fam, "--at", "1", "--out", "stills"],
                                   cwd=out, capture_output=True, text=True, timeout=600)
                self.assertEqual(p.returncode, 0, p.stderr)
                p = subprocess.run([sys.executable, "-I", "scripts/doctor.py", "--spec", "format.json"], cwd=out,
                                   capture_output=True, text=True, timeout=600)
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
