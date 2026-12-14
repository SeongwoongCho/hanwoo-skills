"""Docs contract of the video-edit skill (M1 plan 2.7): names, pointers, commands, vocabulary, profiles, rules,
languages, templates and the eval set. Every failure says which file and what is missing."""
import json
import os
import re
import subprocess
import sys
import unittest

from tests import helpers as H
from tests.test_docs import HOME_RE, front_matter, md_files, read, strip_fences

VE = os.path.join(H.REPO, "skills", "video-edit")
VM = H.SKILL
SAGUNGI = os.path.join(H.REPO, "skills", "sagungi-short")
PROFILES = sorted(n[:-5] for n in os.listdir(os.path.join(VM, "profiles")) if n.endswith(".json"))

# plan 2.1
PLAN_FILES = (["SKILL.md", "README.ko.md", "scripts/captions.py", "scripts/board.py", "evals/evals.json",
               "assets/library.template.json", "assets/caption_style.example.json"]
              + ["references/%s.md" % n for n in ("improve", "library", "edit", "captions", "branding", "qa", "tools",
                                                  "rules", "rules-vertical-short")]
              + ["assets/%s.template%s.md" % (n, k) for n in ("diagnosis", "fix_plan", "edit_notes") for k in ("", ".ko")])
# plan 2.3: (English term, the exact Korean string of a Korean report)
VOCABULARY = [("no standard", "기준 없음"), ("none (measure references)", "없음(레퍼런스를 재야 한다)"),
              ("[measured]", "[측정]"), ("[estimated]", "[추정]"), ("[default]", "[기본값]"), ("[proposed]", "[제안]"),
              ("[defect]", "[결함]"), ("[style]", "[스타일]"), ("[live]", "[실사]"), ("[graphic]", "[그래픽]")]
# English references and their numbered sections (DOCS-BRIEF "Structure that must not move")
ENGLISH_REFS = {"improve.md": range(1, 13), "library.md": range(1, 13), "edit.md": range(1, 11),
                "captions.md": range(0, 7), "qa.md": range(1, 6), "tools.md": range(1, 13), "branding.md": None}
HANGUL_SHARE_MAX = 0.05     # Hangul letters among all letters outside code; quoted tool output sits in backticks
TRIGGER_WORDS = ("쇼츠", "릴스", "틱톡", "세로", "가로", "편집", "진단", "자막", "양산형", "밋밋")
KIT_HOME = re.compile(r"<video-measure (?:folder|폴더)>/scripts/shorts_kit\.py")


def rel(path):
    return os.path.relpath(path, H.REPO)


def docs():
    """Every Markdown document of the skill: SKILL.md, README.ko.md, references/, assets/."""
    return md_files(VE)


def code_parts(text):
    """(line number, text) of every fenced code line (comment lines left out) and every inline code span."""
    fence = False
    for n, line in enumerate(text.split("\n"), 1):
        if line.lstrip().startswith("```"):
            fence = not fence
            continue
        if fence:
            if not line.lstrip().startswith("#"):
                yield n, line
        else:
            for span in re.findall(r"`([^`\n]+)`", line):
                yield n, span


def prose(text):
    """Text outside fenced code and outside inline code spans."""
    return re.sub(r"`[^`\n]*`", " ", strip_fences(text))


def hangul_share(text):
    hangul = len(re.findall(r"[가-힣]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return hangul / float(hangul + latin) if hangul + latin else 0.0


def numbered(text):
    return [int(n) for n in re.findall(r"^## (\d+)\. \S", strip_fences(text), re.M)]


def section(text, heading_re):
    """Text under the first '## ' heading matching heading_re (case-insensitive), up to the next '## '."""
    m = re.search(r"^## [^\n]*" + heading_re + r"[^\n]*\n(.*?)(?=^## |\Z)", strip_fences(text), re.S | re.M | re.I)
    return m.group(1) if m else None


def run_help(path, *args):
    p = subprocess.run([sys.executable, "-I", path] + list(args) + ["-h"], stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120)
    return p.returncode, p.stdout + p.stderr


def subcommand_names(path):
    code, text = run_help(path)
    m = re.search(r"\{([a-z0-9][a-z0-9,_\-]*)\}", text)
    return (m.group(1).split(",") if m else []), text


class FrontMatterTest(unittest.TestCase):
    def test_name_and_description(self):
        fm = front_matter(read(os.path.join(VE, "SKILL.md")))
        self.assertEqual(fm.get("name"), "video-edit", "skills/video-edit/SKILL.md: front matter name")
        desc = fm.get("description", "")
        self.assertTrue(desc.startswith("Use when"), "skills/video-edit/SKILL.md: the description starts with 'Use when'")
        self.assertLessEqual(len(desc), 1024, "skills/video-edit/SKILL.md: the description is longer than 1024 characters")
        missing = [w for w in TRIGGER_WORDS + ("video-measure", "video-forge") if w not in desc]
        self.assertEqual(missing, [], "skills/video-edit/SKILL.md: words missing from the description")


class OldNameTest(unittest.TestCase):
    """The old name `shorts-edit` is gone; the only place left is the measurement record of sagungi-short."""

    def hits(self, root):
        found = []
        for base, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in files:
                path = os.path.join(base, name)
                with open(path, encoding="utf-8", errors="replace") as f:
                    for n, line in enumerate(f, 1):
                        if "shorts-edit" in line:
                            found.append("%s:%d" % (rel(path), n))
        return found

    def test_old_name_is_gone(self):
        found = []
        for root in ("skills/video-edit", "skills/video-measure", "tools"):
            found += self.hits(os.path.join(H.REPO, root))
        found += ["README.md:%d" % n for n, line in enumerate(read(os.path.join(H.REPO, "README.md")).split("\n"), 1)
                  if "shorts-edit" in line]
        self.assertEqual(found, [], "places that still say shorts-edit")

    def test_sagungi_keeps_the_old_name_only_in_its_measurement_record(self):
        found = [h for h in self.hits(SAGUNGI) if not h.startswith("skills/sagungi-short/reference/numbers.json:")]
        self.assertEqual(found, [], "skills/sagungi-short: shorts-edit outside reference/numbers.json")


class FilesTest(unittest.TestCase):
    def test_plan_files_exist_and_forwarders_are_gone(self):
        missing = [f for f in PLAN_FILES if not os.path.isfile(os.path.join(VE, f))]
        self.assertEqual(missing, [], "skills/video-edit: files of plan 2.1 that do not exist")
        for gone in ("scripts/shorts_kit.py", "scripts/align_words.py"):
            self.assertFalse(os.path.exists(os.path.join(VE, gone)), "skills/video-edit/%s must not exist" % gone)

    def test_every_pointed_file_exists(self):
        bad = []
        for path in docs():
            text = read(path)
            for p in sorted(set(re.findall(r"`((?:references|assets|scripts|evals)/[A-Za-z0-9_.\-/]+)`", strip_fences(text)))):
                if not os.path.exists(os.path.join(VE, p)):
                    bad.append("%s -> %s" % (rel(path), p))
            for p in sorted(set(re.findall(r"video-measure/((?:references|profiles|assets|scripts|evals)/"
                                           r"[A-Za-z0-9_.\-/]*[A-Za-z0-9_\-])", text))):
                if not os.path.exists(os.path.join(VM, p)):
                    bad.append("%s -> video-measure/%s" % (rel(path), p))
        self.assertEqual(bad, [], "pointers to files that do not exist")


class CommandsTest(unittest.TestCase):
    """Every command example in the documents runs: the subcommand exists and each option is in its -h."""

    CALL = {"kit": re.compile(r"(?:(?<![\w./<-])kit|shorts_kit\.py)\s+([a-z][a-z0-9-]*)([^\n]*)"),
            "captions.py": re.compile(r"(?<![\w-])captions\.py\s+([a-z][a-z0-9-]*)([^\n]*)"),
            "board.py": re.compile(r"(?<![\w-])board\.py\s+([a-z][a-z0-9-]*)([^\n]*)")}
    SCRIPT = {"kit": os.path.join(VM, "scripts", "shorts_kit.py"),
              "captions.py": os.path.join(VE, "scripts", "captions.py"),
              "board.py": os.path.join(VE, "scripts", "board.py")}
    OPT = re.compile(r"(?<![\w-])(--[a-z][a-z0-9-]*|-o)(?![\w-])")

    @classmethod
    def setUpClass(cls):
        cls.subs, cls.helps = {}, {}

    def help_of(self, tool, sub):
        key = (tool, sub)
        if key not in self.helps:
            self.helps[key] = run_help(self.SCRIPT[tool], sub)[1]
        return self.helps[key]

    def check(self, tool):
        if not os.path.isfile(self.SCRIPT[tool]):
            self.fail("%s does not exist" % rel(self.SCRIPT[tool]))
        if tool not in self.subs:
            self.subs[tool] = subcommand_names(self.SCRIPT[tool])[0]
        self.assertTrue(self.subs[tool], "no subcommand found in the -h of " + rel(self.SCRIPT[tool]))
        seen, bad = 0, []
        for path in docs():
            for n, part in code_parts(read(path)):
                for m in self.CALL[tool].finditer(part):
                    sub, rest = m.group(1), re.split(r"\s(?:\||&&|;|#)|;", m.group(2))[0]
                    seen += 1
                    where = "%s:%d %s %s" % (rel(path), n, tool, sub)
                    if sub not in self.subs[tool]:
                        bad.append(where + ": no such subcommand")
                        continue
                    text = self.help_of(tool, sub)
                    for opt in self.OPT.findall(rest):
                        if not re.search(r"(?<![\w-])" + re.escape(opt) + r"(?![\w-])", text):
                            bad.append("%s: no option %s in its -h" % (where, opt))
        return seen, bad

    def test_kit_commands_exist_with_their_options(self):
        seen, bad = self.check("kit")
        self.assertGreater(seen, 30, "the documents show the kit commands of the flows")
        self.assertEqual(bad, [], "kit lines that do not match skills/video-measure/scripts/shorts_kit.py -h")

    def test_captions_and_board_commands_exist_with_their_options(self):
        for tool in ("captions.py", "board.py"):
            with self.subTest(tool=tool):
                seen, bad = self.check(tool)
                self.assertGreater(seen, 2, "the documents show %s commands" % tool)
                self.assertEqual(bad, [], "%s lines that do not match its -h" % tool)

    def test_captions_profile_options_are_documented_and_real(self):
        text = read(os.path.join(VE, "references", "captions.md")) + read(os.path.join(VE, "references", "tools.md"))
        subs, top = subcommand_names(self.SCRIPT["captions.py"])
        helps = top + "".join(run_help(self.SCRIPT["captions.py"], s)[1] for s in subs)
        for opt in ("--canvas", "--profile", "--baseline"):
            with self.subTest(option=opt):
                self.assertIn(opt, text, "references/captions.md and tools.md do not document " + opt)
                self.assertIn(opt, helps, "captions.py -h has no " + opt)

    def test_every_kind_of_kit_example_survives(self):
        # every kind of `kit <command>` example the flow documents had before M1 is still there
        kinds = set()
        for path in [os.path.join(VE, "SKILL.md")] + md_files(os.path.join(VE, "references")):
            kinds.update(re.findall(r'(?:^|[^a-zA-Z_."/-])kit +([a-z]+)', read(path), re.M))
        want = "audio bbox compare contrast measure onsets probe roi score sheet shots still strip sync track".split()
        self.assertEqual(sorted(set(want) - kinds), [], "skills/video-edit: kit examples no document shows any more")


class CallingTheMeasurerTest(unittest.TestCase):
    """Plan 2.4: the documents call the neighbour video-measure directly."""

    def test_kit_is_defined_with_the_video_measure_folder(self):
        count, bad = 0, []
        for path in docs():
            for n, line in enumerate(read(path).split("\n"), 1):
                if "kit() {" in line:
                    count += 1
                    if not KIT_HOME.search(line):
                        bad.append("%s:%d %s" % (rel(path), n, line.strip()[:120]))
        self.assertEqual(bad, [], "kit() lines not defined with <video-measure folder>/scripts/shorts_kit.py")
        self.assertGreaterEqual(count, 6, "the kit() lines of the flow documents stay")

    def test_align_words_runs_from_the_video_measure_folder(self):
        bad = []
        for path in docs():
            text = read(path)
            # a variable that the same document sets to the measurer's scripts folder, e.g. M=<video-measure folder>/scripts
            names = re.findall(r"(?<![\w$])(\w+)=<video-measure (?:folder|폴더)>/scripts(?![\w/])", text)
            home = r"(?:<video-measure (?:folder|폴더)>/scripts" + "".join(r"|\$%s|\$\{%s\}" % (v, v) for v in names) + ")"
            for n, part in code_parts(text):
                if "python" in part and "align_words.py" in part \
                        and not re.search(home + r"/align_words\.py", part):
                    bad.append("%s:%d %s" % (rel(path), n, part.strip()[:120]))
        self.assertEqual(bad, [], "align_words.py run from somewhere other than <video-measure folder>/scripts")

    def test_uv_run_has_no_project_and_no_home_paths(self):
        bad = []
        for base, dirs, files in os.walk(VE):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in files:
                path = os.path.join(base, name)
                with open(path, encoding="utf-8", errors="replace") as f:
                    for n, line in enumerate(f, 1):
                        if "uv run" in line and "--no-project" not in line and name.endswith(".md"):
                            bad.append("%s:%d uv run without --no-project" % (rel(path), n))
                        if "/home/" in line or HOME_RE.search(line):
                            bad.append("%s:%d a home path" % (rel(path), n))
        self.assertEqual(bad, [])


class SkillMdTest(unittest.TestCase):
    def setUp(self):
        self.text = read(os.path.join(VE, "SKILL.md"))

    def test_vocabulary_table(self):
        rows = [line for line in self.text.split("\n") if line.lstrip().startswith("|")]
        missing = ["%s / %s" % pair for pair in VOCABULARY if not any(pair[0] in r and pair[1] in r for r in rows)]
        self.assertEqual(missing, [], "skills/video-edit/SKILL.md: vocabulary pairs (plan 2.3) not on one table row")

    def test_situation_check_names_the_profile_first(self):
        part = section(self.text, "situation")
        self.assertIsNotNone(part, "skills/video-edit/SKILL.md has no '## …situation…' section")
        first = re.search(r"^\s*1\.\s+(.*)$", part, re.M)
        self.assertIsNotNone(first, "skills/video-edit/SKILL.md: the situation check has no numbered item 1")
        self.assertIn("profile", first.group(1).lower(), "skills/video-edit/SKILL.md: item 1 of the situation check")
        for name in ("vertical-short", "landscape", "square"):
            self.assertIn(name, part, "skills/video-edit/SKILL.md: the situation check does not name " + name)

    def test_flow_table_points_to_video_forge(self):
        part = section(self.text, "flow")
        self.assertIsNotNone(part, "skills/video-edit/SKILL.md has no '## …flow…' section")
        rows = [line for line in part.split("\n") if line.lstrip().startswith("|") and "video-forge" in line]
        self.assertTrue(rows, "skills/video-edit/SKILL.md: the flow table has no row pointing to video-forge")


class RulesTest(unittest.TestCase):
    def setUp(self):
        self.common = read(os.path.join(VE, "references", "rules.md"))
        self.vertical = read(os.path.join(VE, "references", "rules-vertical-short.md"))
        self.profile = H.read_json(os.path.join(VM, "profiles", "vertical-short.json"))

    def test_profiles_section_has_one_line_per_profile_file(self):
        m = re.search(r"^#{2,3} [^\n]*Profiles[^\n]*\n(.*?)(?=^#{1,3} |\Z)", strip_fences(self.common), re.S | re.M)
        self.assertIsNotNone(m, "references/rules.md has no 'Profiles' section")
        lines = m.group(1).split("\n")
        for name in PROFILES:
            with self.subTest(profile=name):
                own = [line for line in lines if re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(name), line)]
                self.assertTrue(own, "references/rules.md 'Profiles': no line for profiles/%s.json" % name)
                if name == "vertical-short":
                    self.assertTrue(any("rules-vertical-short.md" in line for line in own),
                                    "references/rules.md 'Profiles': vertical-short does not point to rules-vertical-short.md")
                else:
                    self.assertTrue(any("none (measure references)" in line for line in own),
                                    "references/rules.md 'Profiles': %s is not 'none (measure references)'" % name)

    def test_both_rules_files_keep_sections_1_to_14(self):
        self.assertEqual(numbered(self.common), list(range(1, 15)), "references/rules.md: numbered sections")
        self.assertEqual(numbered(self.vertical), list(range(1, 15)), "references/rules-vertical-short.md: numbered sections")

    def vertical_numbers(self):
        """(label, regex) of each vertical-short value, built from the profile file after checking it."""
        u, sz = self.profile["universal"], self.profile["safe_zone"]
        expect = {"spec": (u["spec"]["width"], u["spec"]["height"], u["spec"]["fps"]), "first_sound": u["first_sound_max"]["value"],
                  "frozen": u["frozen_max"]["value"], "calm": u["calm_max"]["value"],
                  "end_hold": (u["end_hold"]["min"], u["end_hold"]["max"]), "loudness": u["loudness"]["target"],
                  "true_peak": u["true_peak_max"]["value"], "reading": u["reading_speed_max"]["value"],
                  "contrast": u["contrast_min"]["value"], "sync": u["sync_tolerance_frames"]["value"],
                  "cut_gap": u["cut_pair_min_gap"]["value"], "safe": (sz["top"], sz["bottom"], sz["left"], sz["right"])}
        self.assertEqual(expect, {"spec": (1080, 1920, 30), "first_sound": 0.3, "frozen": 2.0, "calm": 3.0,
                                  "end_hold": (1.5, 2.0), "loudness": -15.0, "true_peak": -1.0, "reading": 12,
                                  "contrast": 4.5, "sync": 2, "cut_gap": 0.6, "safe": (0.08, 0.2, 0.04, 0.14)},
                         "video-measure/profiles/vertical-short.json changed: update this test and rules-vertical-short.md")

        def num(v):
            s = re.escape("%g" % abs(v))
            return (r"(?<![\d.])" + s + (r"(?:\.0)?" if float(v).is_integer() else "") + r"(?![\d])")
        sec = r"\s*(?:s\b|sec|seconds?|초)"
        minus = r"[-−–]"
        pct = lambda v: num(round(v * 100, 3)) + r"\s*%"
        return [("1080x1920", None, num(1080) + r"\s*[x×]\s*" + num(1920)), ("30 fps", None, num(30) + r"\s*fps"),
                ("first sound 0.3 s", None, num(0.3) + sec), ("frozen 2 s", "frozen|stopped", num(2.0) + sec),
                ("calm 3 s", "calm|quiet", num(3.0) + sec), ("end hold 1.5-2 s", None, num(1.5) + r"\s*(?:-|–|~|to)\s*" + num(2.0) + sec),
                ("loudness -15 LUFS", None, minus + num(15) + r"\s*LUFS"), ("true peak -1 dBTP", None, minus + num(1) + r"\s*dBTP"),
                ("reading speed 12", "read", num(12)), ("contrast 4.5:1", None, num(4.5) + r"\s*:\s*1"),
                ("sync 2 frames", None, num(2) + r"\s*frames?"), ("cut gap 0.6 s", None, num(0.6) + sec),
                ("safe zone 8/20/4/14 %", None, r".*".join(pct(v) for v in expect["safe"]))]

    def test_vertical_short_values_are_quoted_and_agree_with_the_profile(self):
        lines = strip_fences(self.vertical).split("\n")
        missing = [label for label, word, rx in self.vertical_numbers()
                   if not any(re.search(rx, line) and (word is None or re.search(word, line.lower())) for line in lines)]
        self.assertEqual(missing, [], "references/rules-vertical-short.md does not quote these vertical-short values")

    def test_common_rules_section_14_does_not_restate_vertical_numbers(self):
        m = re.search(r"^## 14\. [^\n]*\n(.*?)(?=^## |\Z)", strip_fences(self.common), re.S | re.M)
        self.assertIsNotNone(m, "references/rules.md has no section 14")
        found = [label for label, word, rx in self.vertical_numbers()
                 if word is None and label not in ("first sound 0.3 s", "cut gap 0.6 s", "sync 2 frames")
                 and re.search(rx, m.group(1))]
        self.assertEqual(found, [], "references/rules.md §14 restates vertical-short values (they belong in "
                                    "rules-vertical-short.md)")


class EnglishReferencesTest(unittest.TestCase):
    def test_references_are_english_and_keep_their_sections(self):
        for name, numbers in ENGLISH_REFS.items():
            with self.subTest(doc=name):
                text = read(os.path.join(VE, "references", name))
                share = hangul_share(prose(text))
                self.assertLessEqual(share, HANGUL_SHARE_MAX, "references/%s is not English: %.0f%% of the letters "
                                     "outside code are Hangul" % (name, share * 100))
                if numbers is not None:
                    self.assertEqual(numbered(text), list(numbers), "references/%s: numbered sections" % name)

    def test_improve_names_both_missing_value_terms(self):
        text = read(os.path.join(VE, "references", "improve.md"))
        for term in ("none (measure references)", "no standard"):
            self.assertIn(term, text, "references/improve.md does not say " + term)


class KoreanDocsAndTemplatesTest(unittest.TestCase):
    def test_readme_ko_is_korean_and_points_to_the_english_docs(self):
        text = read(os.path.join(VE, "README.ko.md"))
        share = hangul_share(prose(text))
        self.assertGreater(share, 0.5, "README.ko.md is not mostly Korean (%.0f%% Hangul)" % (share * 100))
        self.assertGreater(len(re.findall(r"[가-힣]", text)), 300, "README.ko.md is too short")
        for needle in ("`SKILL.md`", "`references/"):
            self.assertIn(needle, text, "README.ko.md does not point to " + needle.strip("`"))

    def test_each_template_has_a_korean_twin_with_the_same_sections(self):
        assets = os.path.join(VE, "assets")
        english = sorted(n for n in os.listdir(assets) if n.endswith(".template.md"))
        self.assertGreaterEqual(len(english), 3, "skills/video-edit/assets: English templates")
        for name in english:
            twin = name[:-3] + ".ko.md"
            with self.subTest(template=name):
                self.assertTrue(os.path.isfile(os.path.join(assets, twin)), "assets/%s has no twin %s" % (name, twin))
                count = lambda n: len(re.findall(r"^## ", strip_fences(read(os.path.join(assets, n))), re.M))
                self.assertEqual(count(name), count(twin), "assets/%s and %s: number of ## sections" % (name, twin))

    def test_korean_diagnosis_template_carries_the_fixed_strings(self):
        text = read(os.path.join(VE, "assets", "diagnosis.template.ko.md"))
        missing = [s for s in ("기준 없음", "없음(레퍼런스를 재야 한다)", "프로필", "캔버스", "fps") if s not in text]
        self.assertEqual(missing, [], "assets/diagnosis.template.ko.md is missing")


class EvalsTest(unittest.TestCase):
    def setUp(self):
        path = os.path.join(VE, "evals", "evals.json")
        with open(path, encoding="utf-8") as f:
            self.raw = f.read()
        self.data = json.loads(self.raw)

    def test_shape(self):
        self.assertEqual(self.data["skill_name"], "video-edit", "evals/evals.json: skill_name")
        evals = self.data["evals"]
        self.assertEqual(len(evals), 4, "evals/evals.json: number of evals")
        self.assertEqual(len({e["id"] for e in evals}), 4, "evals/evals.json: ids are not unique")
        self.assertEqual(len({e["name"] for e in evals}), 4, "evals/evals.json: names are not unique")
        for e in evals:
            with self.subTest(id=e.get("id")):
                for key in ("prompt", "expected_output", "files", "assertions"):
                    self.assertIn(key, e, "evals/evals.json: eval %s has no %s" % (e.get("id"), key))
                self.assertTrue(e["prompt"].strip() and e["expected_output"].strip())
                self.assertIsInstance(e["files"], list)
                self.assertTrue(e["assertions"], "evals/evals.json: eval %s has no assertion" % e.get("id"))
        self.assertNotIn("/home/", self.raw, "evals/evals.json holds a /home/ path")
        self.assertEqual(HOME_RE.findall(self.raw), [])

    def test_landscape_eval(self):
        found = [e for e in self.data["evals"] if "landscape" in e["name"]]
        self.assertEqual(len(found), 1, "evals/evals.json: one eval about a landscape video")
        text = " ".join(found[0]["assertions"])
        for s in ("기준 없음", "없음(레퍼런스를 재야 한다)", "landscape", "1920x1080"):
            self.assertIn(s, text, "evals/evals.json: the landscape eval's assertions do not say " + s)


if __name__ == "__main__":
    unittest.main()
