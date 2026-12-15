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

    def test_common_rules_section_14_exists(self):
        m = re.search(r"^## 14\. [^\n]*\n(.*?)(?=^## |\Z)", strip_fences(self.common), re.S | re.M)
        self.assertIsNotNone(m, "references/rules.md has no section 14")


def _n(v):
    """A number as written in the docs: 2 also matches 2.0, and never inside a longer number."""
    s = re.escape("%g" % abs(v))
    return r"(?<![\d.])" + s + (r"(?:\.0)?" if float(v).is_integer() else "") + r"(?![\d])"


_SEC = r"\s*(?:s\b|sec|seconds?|초)"
_PM = r"[±]\s*"
_MINUS = r"[-−–]\s*"
_TO = r"\s*(?:-|–|~|to)\s*"

# Rows of the numeric-standards table (rules-vertical-short.md §14) that are working method, not a property of the
# format: how many references to measure and when a rule counts, how many evidence frames, how often to fix after QA,
# the size of the phone check copy, the starting generation budget, how many strips calibrate a verdict, and how
# `score` compares with references.
# The flows give them for every profile, so they are not vertical-short values and other docs may state them.
METHOD_ROWS = {"File for checking on a phone", "Number of references", "Condition for accepting a rule",
               "When to settle the context", "Starting generation budget", "Fixing after QA", "Evidence frames",
               "Check of \"instant entrance\"", "Calibrating an automatic verdict",
               "Verdict against the references' range"}


def _vertical_short_patterns(profile):
    """{§14 item: [(label, regex)]}, each a number with its unit, from the profile file values (checked by
    RulesTest.vertical_numbers) and the §14 table. A number whose unit alone also means other things needs its topic
    word close before it (the "last 2 s" strip or the "first 3 s" hook are not the stopped or calm limits)."""
    u, sz = profile["universal"], profile["safe_zone"]
    side = r"(?:top|bottom|left|right)"
    safe = "|".join(r"%s\W{0,3}%s\s*%%|%s\s*%%\s*%s" % (side, _n(round(v * 100, 3)), _n(round(v * 100, 3)), side)
                    for v in (sz["top"], sz["bottom"], sz["left"], sz["right"]))
    return {
        "Output format": [("30 fps", _n(u["spec"]["fps"]) + r"\s*fps")],
        "Low-quality preview": [("540x960 preview", _n(540) + r"\s*[x×]\s*" + _n(960))],
        "Caption start error": [("±2 frames", _PM + _n(u["sync_tolerance_frames"]["value"]) + r"\s*frames?")],
        "Speech alignment check": [("8 anchor points", _n(8) + r"\s*(?:or more\s*)?anchor")],
        "Cut interval on a face": [("0.6 s", _n(u["cut_pair_min_gap"]["value"]) + _SEC)],
        "Text contrast": [("4.5:1", _n(u["contrast_min"]["value"]) + r"\s*:\s*1(?![\d])")],
        "Kinds of transition": [("5 or more kinds", _n(5) + r"\s*or more\s*(?:kinds|other)"),
                                ("3 or more in the intro", _n(3) + r"\s*or more[^.|]{0,40}intro"),
                                ("intro 4-5 s", _n(4) + _TO + _n(5) + _SEC)],
        "End screen": [("end hold 1.5-2 s", _n(u["end_hold"]["min"]) + _TO + _n(u["end_hold"]["max"]) + _SEC)],
        "Picture and graph position check": [("±10 px", _PM + _n(10) + r"\s*px")],
        "Tolerance when matching a reference": [("±4 px", _PM + _n(4) + r"\s*px"),
                                                ("±1 frame", _PM + _n(1) + r"\s*frames?"),
                                                ("ΔE 5", r"ΔE\s*" + _n(5))],
        "Sound effect position": [("1 frame after", _n(1) + r"\s*frames?\s*after")],
        "Final loudness": [("-15 LUFS", _MINUS + _n(abs(u["loudness"]["target"])) + r"\s*LUFS"),
                           ("-1 dBTP", _MINUS + _n(abs(u["true_peak_max"]["value"])) + r"\s*dBTP")],
        "Until the first sound": [("0.3 s", _n(u["first_sound_max"]["value"]) + _SEC)],
        "Stopped stretch (pixels barely change)": [("stopped 2 s", r"(?i:stopped|frozen)[^|\n]{0,60}?"
                                                   + _n(u["frozen_max"]["value"]) + _SEC)],
        "Calm stretch": [("calm 3 s", r"(?i:calm|quiet)[^|\n]{0,60}?" + _n(u["calm_max"]["value"]) + _SEC)],
        "Reading speed": [("÷ 12", r"÷\s*" + _n(u["reading_speed_max"]["value"]))],
        "Loudness tolerance": [("LUFS ±1", r"LUFS\s*" + _PM + _n(u["loudness"]["tolerance"]) + r"(?!\s*dB)")],
        "Safe area (covered bands)": [("safe-zone %", safe)],
        "Sample counts for contrast and entrance motion": [("5 places", r"(?<![-–~])" + _n(5) + r"\s*(?:or more\s*)?places")],
    }


# Built-in vertical-short defaults of captions.py outside §14: line length 12 characters (GROUP_DEFAULTS), font size
# 84 and the large step 168 (its built-in style).
EXTRA_PATTERNS = [("12 characters", _n(12) + r"\s*(?:characters?|chars?|자)"),
                  ("84 px", _n(84) + r"\s*px"), ("168 px", _n(168) + r"\s*px")]
# A line that names the profile it speaks of may quote its values.
VERTICAL_LABEL = re.compile(r"vertical-short|vertical short-form|1080\s*[x×]\s*1920|세로 숏폼", re.I)
# Lines that state such a number with another meaning, each with its reason. Keep this list short.
# (document, pattern label, text on that line): reason.
ALLOWED = {
    ("skills/video-edit/references/improve.md", "0.3 s", "Where the change interval is shorter than 0.3 s"):
        "a measuring hint (a caption change this short may be a bright picture behind a semi-transparent box; "
        "open it with `strip`), not a standard the video is judged against",
}


def _allowed(path, label, line):
    return any(path == p and label == lab and text in line for (p, lab, text) in ALLOWED)


class VerticalShortValuesStayInTheirFileTest(unittest.TestCase):
    """Plan 2.6: the vertical-short values live in rules-vertical-short.md only. Every other document of the skill
    names the profile key (e.g. "the profile's `contrast_min`") or points to that file, unless the same line says
    it speaks of vertical short-form; so a vertical number is never read as a rule for landscape or square."""

    def setUp(self):
        self.profile = H.read_json(os.path.join(VM, "profiles", "vertical-short.json"))
        self.vertical = read(os.path.join(VE, "references", "rules-vertical-short.md"))

    def table_14(self):
        m = re.search(r"^## 14\. [^\n]*\n(.*?)(?=^## |\Z)", self.vertical, re.S | re.M)
        self.assertIsNotNone(m, "references/rules-vertical-short.md has no section 14")
        rows = {}
        for line in m.group(1).split("\n"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if line.lstrip().startswith("|") and len(cells) >= 3 and cells[0] not in ("Item", "---", ""):
                rows[cells[0]] = cells[1]
        return rows

    def test_every_section_14_row_is_classified_and_its_patterns_match_it(self):
        rows, patterns = self.table_14(), _vertical_short_patterns(self.profile)
        self.assertEqual(sorted(set(rows) - set(patterns) - METHOD_ROWS), [],
                         "rules-vertical-short.md §14 rows with neither patterns nor a METHOD_ROWS entry in this test")
        self.assertEqual(sorted((set(patterns) | METHOD_ROWS) - set(rows)), [],
                         "this test names §14 rows that rules-vertical-short.md does not have")
        stale = ["%s: %s" % (item, label) for item, pats in patterns.items() for label, rx in pats
                 if not re.search(rx, "%s: %s" % (item, rows[item]))]
        self.assertEqual(stale, [], "patterns that no longer match their §14 row")

    def test_no_other_document_states_a_vertical_short_value(self):
        self.maxDiff = None
        pats = [p for ps in _vertical_short_patterns(self.profile).values() for p in ps] + EXTRA_PATTERNS
        bad = []
        for path in docs():
            if os.path.basename(path) == "rules-vertical-short.md":
                continue
            fence = False
            for n, line in enumerate(read(path).split("\n"), 1):
                if line.lstrip().startswith("```"):
                    fence = not fence
                    continue
                if fence or VERTICAL_LABEL.search(line):
                    continue
                for label, rx in pats:
                    if re.search(rx, line) and not _allowed(rel(path), label, line):
                        bad.append("%s:%d states %s" % (rel(path), n, label))
        self.assertEqual(bad, [], "vertical-short values outside rules-vertical-short.md: name the profile key "
                                  "(e.g. \"the profile's `contrast_min`\"), point to rules-vertical-short.md, or label "
                                  "the line as vertical-short")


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


# The step-3 checks of improve.md as the Korean diagnosis template names them, in the same order.
KO_CHECK_NAMES = {"Whole flow": "전체 흐름", "Repeated screen composition": "반복되는 화면 구성",
                  "Repeated layout": "반복되는 배치", "Text on one screen": "한 화면의 글자", "Start": "시작",
                  "End": "끝", "Places the scorecard flags": "검수표가 짚은 곳", "Text contrast": "글자 대비",
                  "Covered by the platform's interface": "플랫폼 화면에 가리는 곳", "Text entry": "글자 등장",
                  "Caption sync": "자막 싱크", "Reading": "읽기", "Transitions": "전환"}


def first_table_names(text):
    """First cells of the body rows of the first Markdown table in text (header and separator left out)."""
    rows = []
    for line in text.split("\n"):
        if line.lstrip().startswith("|"):
            rows.append(line.strip().strip("|").split("|")[0].strip())
        elif rows:
            break
    return [r for r in rows[1:] if not re.fullmatch(r":?-{3,}:?", r)]


class ChecksRunTest(unittest.TestCase):
    """A dropped step-3 check must show: the diagnosis ends in a "Checks run" table with one row per check."""

    def step3_names(self):
        body = section(read(os.path.join(VE, "references", "improve.md")), r"3\. Look with your own eyes")
        self.assertIsNotNone(body, "references/improve.md has no section 3")
        names = first_table_names(body)
        self.assertGreaterEqual(len(names), 10, "references/improve.md §3: table rows")
        return names

    def test_templates_have_one_row_per_step3_check(self):
        names = self.step3_names()
        self.assertEqual(sorted(set(names) - set(KO_CHECK_NAMES)), [],
                         "improve.md §3 rows without a Korean name in KO_CHECK_NAMES of this test")
        for name, heading, expected, statuses in (
                ("diagnosis.template.md", r"7\. Checks run", names,
                 ("`done`", "`not applicable: <why>`", "`no standard`", "`still --safe`", "px")),
                ("diagnosis.template.ko.md", r"7\. 한 점검", [KO_CHECK_NAMES[n] for n in names],
                 ("`함`", "`해당 없음: <까닭>`", "`기준 없음`", "`still --safe`", "px"))):
            with self.subTest(template=name):
                text = read(os.path.join(VE, "assets", name))
                body = section(text, heading)
                self.assertIsNotNone(body, "assets/%s has no section '%s'" % (name, heading.replace("\\", "")))
                self.assertEqual(first_table_names(body), expected,
                                 "assets/%s: checks table rows must match improve.md §3 one to one" % name)
                self.assertEqual(numbered(text)[-1], 7, "assets/%s: the checks table is the last section" % name)
                missing = [s for s in statuses if s not in text]
                self.assertEqual(missing, [], "assets/%s is missing" % name)

    def test_improve_asks_for_the_checks_table_and_px(self):
        text = read(os.path.join(VE, "references", "improve.md"))
        s3 = section(text, r"3\. Look with your own eyes")
        for s in ("Checks run", "`done`", "`not applicable: <why>`", "`no standard`", "not finished"):
            self.assertIn(s, s3, "references/improve.md §3 does not say " + s)
        s5 = section(text, r"5\. Diagnosis report")
        for s in ("Checks run", "complete", "px", "canvas"):
            self.assertIn(s, s5, "references/improve.md §5 does not say " + s)

    def test_layout_rows_ask_for_the_bands_in_px_of_the_canvas(self):
        s3 = section(read(os.path.join(VE, "references", "improve.md")), r"3\. Look with your own eyes")
        for where, text, start, words in (
                ("references/improve.md §3", s3, "| Repeated layout |", ("band", "px of the canvas")),
                ("assets/diagnosis.template.md", read(os.path.join(VE, "assets", "diagnosis.template.md")),
                 "| Layout (`layout`)", ("bands", "px of the canvas")),
                ("assets/diagnosis.template.ko.md", read(os.path.join(VE, "assets", "diagnosis.template.ko.md")),
                 "| 배치(`layout`)", ("띠", "캔버스 px"))):
            with self.subTest(where=where):
                rows = [ln for ln in text.splitlines() if ln.startswith(start)]
                self.assertEqual(len(rows), 1, "%s: one layout row starting %r" % (where, start))
                for w in words:
                    self.assertIn(w, rows[0], "%s: the layout row does not say %r" % (where, w))



class DefectListRuleTest(unittest.TestCase):
    """The defect list of a diagnosis is the scorecard's output copied as it is; the rest goes to Observations."""

    def test_skill_and_improve_pin_the_rule(self):
        for where, text in (("SKILL.md", read(os.path.join(VE, "SKILL.md"))),
                            ("references/improve.md §5",
                             section(read(os.path.join(VE, "references", "improve.md")), r"5\. Diagnosis report") or "")):
            with self.subTest(doc=where):
                for s in ("`score`", "`## 보편 기준`", "`미달`", "`주의`", "same defect list", "Observations",
                          "add or drop rows"):
                    self.assertIn(s, text, "%s does not say %s" % (where, s))

    def test_templates_copy_the_scorecard_columns_and_have_observations(self):
        for name, header, obs in (
                ("diagnosis.template.md", "| # | Group | Item | Our value | Standard | Verdict | Where (`어디`) |",
                 r"3\. Observations"),
                ("diagnosis.template.ko.md", "| # | 묶음 | 항목 | 우리 값 | 기준 | 판정 | 어디 |", r"3\. 관찰")):
            with self.subTest(template=name):
                text = read(os.path.join(VE, "assets", name))
                defects = section(text, r"1\. ") or ""
                self.assertIn(header, defects, "assets/%s: the defect table carries the scorecard's columns" % name)
                self.assertIn("`## 보편 기준`", defects, "assets/%s: the defect section names the scorecard table" % name)
                self.assertIsNotNone(section(text, obs), "assets/%s has no Observations section 3" % name)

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
        for s in ("기준 없음", "없음(레퍼런스를 재야 한다)", "landscape", "1920x1080", "long(", "180"):
            self.assertIn(s, text, "evals/evals.json: the landscape eval's assertions do not say " + s)

    def test_landscape_eval_asks_for_the_checks_table(self):
        found = [e for e in self.data["evals"] if e["name"] == "diagnose-landscape-video"]
        self.assertEqual(len(found), 1, "evals/evals.json: eval diagnose-landscape-video")
        hits = [a for a in found[0]["assertions"] if "한 점검" in a]
        self.assertEqual(len(hits), 1, "evals/evals.json: diagnose-landscape-video has no '한 점검' assertion")
        for s in ("함", "해당 없음", "기준 없음", "플랫폼 화면에 가리는 곳"):
            self.assertIn(s, hits[0], "evals/evals.json: the '한 점검' assertion does not say " + s)


if __name__ == "__main__":
    unittest.main()
