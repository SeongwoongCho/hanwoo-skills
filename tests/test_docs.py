"""Docs of the video-measure skill, and the pointers to it from the other skills (plan tasks 20-22)."""
import json
import os
import re
import unittest

from tests import helpers as H

SKILL = H.SKILL
SHORTS_EDIT = os.path.join(H.REPO, "skills", "shorts-edit")
SAGUNGI = os.path.join(H.REPO, "skills", "sagungi-short")
TOOLS = ["shorts_kit.py", "art_kit.py", "sound_kit.py", "script_kit.py", "refs.py"]
# a skill-relative path written in backticks, e.g. `references/commands.md`
PATH_RE = re.compile(r"`((?:(?:scripts|references|profiles|assets|evals)/[A-Za-z0-9_.\-/]+)|SKILL\.md|README\.ko\.md|VERSION)`")
HOME_RE = re.compile(r"/home/[A-Za-z0-9_.\-]+|/Users/[A-Za-z0-9_.\-]+|[A-Za-z]:\\Users\\")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def strip_fences(text):
    """Drop fenced code blocks, so that example paths inside them are not taken for pointers."""
    out, inside = [], False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            inside = not inside
            continue
        if not inside:
            out.append(line)
    return "\n".join(out)


def linked_paths(text):
    """Skill-relative paths written in backticks outside code blocks."""
    return sorted(set(PATH_RE.findall(strip_fences(text))))


def md_files(root):
    found = []
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        found += [os.path.join(base, f) for f in files if f.endswith(".md")]
    return sorted(found)


def front_matter(text):
    """The 'key: value' lines between the first two '---' lines."""
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    out = {}
    for line in (m.group(1).split("\n") if m else []):
        key, sep, value = line.partition(":")
        if sep and re.match(r"^[a-z][a-z_-]*$", key):
            out[key] = value.strip()
    return out


def subcommands(tool):
    """Subcommand names of SCRIPTS/<tool>, read from its -h output. Returns (names, why_it_failed)."""
    p = H.run_script(tool, "-h", ok=False, timeout=120)
    if p.returncode != 0:
        return None, (p.stderr or p.stdout or "").strip()[-300:]
    m = re.search(r"\{([a-z0-9][a-z0-9,_\-]*)\}", p.stdout)
    if m:
        return [n for n in m.group(1).split(",") if n], ""
    # a parser that hides the {a,b,c} group behind a metavar still lists one subcommand per line
    return sorted(set(re.findall(r"^ {2,6}([a-z][a-z0-9\-]*) {2,}\S", p.stdout, re.M))), ""


def tool_section(doc, tool):
    """Text of the '## `<tool>`' section of commands.md, up to the next '## ' heading."""
    m = re.search(r"^## `" + re.escape(tool) + r"`[^\n]*\n(.*?)(?=^## |\Z)", doc, re.S | re.M)
    return m.group(1) if m else None


class SkillDocsTest(unittest.TestCase):
    def test_skill_md_front_matter(self):
        fm = front_matter(read(os.path.join(SKILL, "SKILL.md")))
        self.assertEqual(fm.get("name"), "video-measure")
        desc = fm.get("description", "")
        self.assertGreaterEqual(len(desc), 200, "the description is too short to trigger on")
        self.assertLessEqual(len(desc), 1024, "a skill description may not be longer than 1024 characters")
        for word in ("measure", "aspect ratio", "shorts-edit", "video-edit", "video-forge"):
            self.assertIn(word, desc)

    def test_readme_ko_is_korean_and_points_to_the_english_docs(self):
        text = read(os.path.join(SKILL, "README.ko.md"))
        self.assertGreater(len(re.findall(r"[가-힣]", text)), 300)
        for needle in ("`SKILL.md`", "`references/commands.md`", "tools/install-skills.sh", "doctor.py"):
            self.assertIn(needle, text)

    def test_commands_md_names_every_subcommand(self):
        doc = read(os.path.join(SKILL, "references", "commands.md"))
        for tool in TOOLS:
            with self.subTest(tool=tool):
                names, why = subcommands(tool)
                if names is None:
                    if "needs " in why:
                        self.skipTest("%s -h needs a package here: run tools/test.sh full" % tool)
                    self.fail("%s -h failed: %s" % (tool, why))
                self.assertTrue(names, "no subcommand found in the -h output of " + tool)
                section = tool_section(doc, tool)
                self.assertIsNotNone(section, "commands.md has no '## `%s`' section" % tool)
                missing = [n for n in names if not re.search("`" + re.escape(n) + "[ `]", section)]
                self.assertEqual(missing, [], "subcommands of %s that commands.md does not name" % tool)

    def test_skill_md_and_readme_point_to_existing_files(self):
        for name in ("SKILL.md", "README.ko.md"):
            paths = linked_paths(read(os.path.join(SKILL, name)))
            self.assertTrue(paths, name + " points to no file at all")
            for rel in paths:
                with self.subTest(doc=name, path=rel):
                    self.assertTrue(os.path.exists(os.path.join(SKILL, rel)), rel + " does not exist")

    def test_every_uv_run_in_docs_has_no_project(self):
        # run from a folder that holds a pyproject.toml, `uv run` without --no-project writes .venv and uv.lock there
        seen = 0
        for path in md_files(SKILL):
            for i, line in enumerate(read(path).split("\n"), 1):
                if "uv run" in line:
                    seen += 1
                    with self.subTest(doc=os.path.relpath(path, H.REPO), line=i):
                        self.assertIn("--no-project", line, line.strip())
        self.assertGreater(seen, 5, "the docs show how to run the numpy tools with uv")

    def test_no_home_paths_in_docs(self):
        docs = md_files(SKILL)
        self.assertGreaterEqual(len(docs), 3)
        for path in docs:
            with self.subTest(doc=os.path.relpath(path, H.REPO)):
                self.assertEqual(HOME_RE.findall(read(path)), [])


def json_keys(value, path=""):
    """Every key name in a JSON value, nested dicts and dicts inside lists included. A key that is data rather than a
    name (a band such as "0-40", a label, a number) is not returned; its parent key still is."""
    found = set()
    if isinstance(value, dict):
        for k, v in value.items():
            if re.match(r"^[a-z_][a-z0-9_.]*$", k):
                found.add(k)
            found |= json_keys(v)
    elif isinstance(value, list):
        for v in value:
            found |= json_keys(v)
    return found


def named_in(doc, key):
    """A key counts as documented when it is a word inside a backtick span, or a quoted name in a JSON example."""
    word = r"(?<![\w-])" + re.escape(key) + r"(?![\w])"   # a dotted path such as `scan.cut_count` names it too
    return any(re.search(word, span) for span in re.findall(r"`([^`\n]+)`", doc)) or ('"%s"' % key) in doc


class EmittedKeysTest(unittest.TestCase):
    """Run every command that writes JSON on a 2 s synthetic clip and check that each key it writes is named in
    references/commands.md (keys that appear only in rare cases are checked by hand against the code)."""

    @classmethod
    def setUpClass(cls):
        cls.d = d = H.class_tmp(cls, "vm-docs-")
        cls.video = os.path.join(d, "v.mp4")
        cap = ("drawbox=x=30:y=340:w=120:h=40:color=white:t=fill:enable='between(t,0.4,1.19)',"
               "drawbox=x=60:y=340:w=160:h=40:color=white:t=fill:enable='gte(t,1.2)'")
        H.lavfi_video(cls.video, "color=c=0x303030:s=270x480:r=30:d=1[a];color=c=0x707070:s=270x480:r=30:d=1[b];"
                      "[a][b]concat=n=2:v=1:a=0," + cap, 2,
                      audio="aevalsrc='(0.3*sin(2*PI*180*t)+0.15*sin(2*PI*360*t))*(between(t,0.1,0.9)+between(t,1.2,1.9))':s=16000:d=2")
        cls.wav = os.path.join(d, "v.wav")
        H.ff("-i", cls.video, "-vn", "-ac", "1", "-ar", "16000", cls.wav)
        cls.words = os.path.join(d, "words.json")
        with open(cls.words, "w", encoding="utf-8") as f:
            json.dump([{"word": "하나", "start": 0.1, "end": 0.9}, {"word": "둘셋.", "start": 1.2, "end": 1.9}], f,
                      ensure_ascii=False)
        cls.doc = read(os.path.join(SKILL, "references", "commands.md"))

    def setUp(self):
        self.keys = {}

    def out(self, name):
        return os.path.join(self.d, name)

    def collect(self, label, path_or_text):
        value = json.loads(path_or_text) if path_or_text.lstrip().startswith(("{", "[")) else H.read_json(path_or_text)
        self.keys[label] = json_keys(value)

    def missing(self):
        # A key must be named somewhere in commands.md. A key that two or more commands write (`text`, `verdict`,
        # `frames` ...) must be named near each of them: on the same table row or in the same paragraph as the command
        # name in backticks, under a heading that names the command, or in the shared part "What the results carry".
        out, seen = [], {}
        for ks in self.keys.values():
            for k in ks:
                seen[k] = seen.get(k, 0) + 1
        for label, ks in sorted(self.keys.items()):
            for k in sorted(ks):
                if not named_in(self.doc, k) or (seen[k] > 1 and not any(named_in(b, k) for b in self.blocks(label))):
                    out.append("%s: %s" % (label, k))
        return out

    def blocks(self, label):
        """Parts of commands.md that speak about one command (see missing())."""
        names = {"measure": ["measure", "measure.json", "ambient"], "score": ["score", "scorecard"], "fetch": ["fetch", "info.json"],
                 "selftest": ["selftest.py"], "doctor": ["doctor.py"], "list": ["list"]}.get(label, [label])
        own = lambda text: any(re.search(r"`%s(?:[ `.]|\.py`)" % re.escape(n), text) for n in names)
        found, heading, para = [], "", []
        for line in self.doc.split("\n") + [""]:
            if line.startswith("#") or re.match(r"^(About|How) .*:$", line):     # "About `zones`:" heads a list
                heading = line
            if line.startswith(("|", "#", "- ")) or not line.strip():         # a list item is a paragraph of its own
                text = "\n".join(para)
                if para and (own(text) or own(heading) or heading.startswith("## What the results carry")):
                    found.append(text)
                para = [line] if line.startswith("- ") else []
                if line.startswith("|") and (own(line) or own(heading)):
                    found.append(line)
            else:
                para.append(line)
        return found

    def test_standard_library_commands(self):
        v, w, o = self.video, self.words, self.out
        H.run_script("shorts_kit.py", "measure", v, "--out", o("m"), "--label", "v1", "--caption-roi", "0:330:270:60",
                     "--ink-min", "200", "--words", w, timeout=300)
        self.collect("measure", o("m/measure.json"))
        H.run_script("shorts_kit.py", "score", o("m"), "-o", o("m/scorecard.md"), timeout=120)
        self.collect("score", o("m/scorecard.json"))
        runs = {"scan": ["scan", v], "audio": ["audio", v], "ambient": ["ambient", v],
                "roi": ["roi", v, "--crop", "0:330:270:60", "--ink-min", "200", "--list"],
                "track": ["track", v, "--at", "0.4", "--crop", "0:330:270:60", "--ink-min", "200"],
                "bbox": ["bbox", v, "--ink-min", "200"],
                "contrast": ["contrast", v, "--at", "0.6,1.5", "--crop", "20:335:220:50"],
                "colors": ["colors", v], "onsets": ["onsets", self.wav, "--words", w]}
        for label, args in runs.items():
            H.run_script("shorts_kit.py", *(args + ["-o", o(label + ".json")]), timeout=120)
            self.collect(label, o(label + ".json"))
        H.run_script("shorts_kit.py", "sync", "--captions", o("roi.json"), "--speech", w, "-o", o("sync.json"))
        self.collect("sync", o("sync.json"))
        H.run_script("shorts_kit.py", "layout", v, "-o", o("layout.png"), "--json", o("layout.json"))
        self.collect("layout", o("layout.json"))
        st = os.path.join(SKILL, "evals", "fixtures", "manhole_short.ko.txt")
        H.run_script("script_kit.py", "structure", st, "-o", o("structure.json"))
        self.collect("structure", o("structure.json"))
        self.collect("slots", H.run_script("script_kit.py", "slots", o("structure.json"), "--json").stdout)
        self.collect("segments", H.run_script("script_kit.py", "segments", w, "--min-seg", "0.5", "--json").stdout)
        self.collect("fetch", H.run_script("refs.py", "fetch", v, "--out", o("refs"), "--id", "r1", "--json").stdout)
        jl = o("list.jsonl")
        with open(jl, "w", encoding="utf-8") as f:
            f.write('{"id": "a1", "title": "t", "duration": 30, "view_count": 1, "upload_date": "20260101", '
                    '"url": "https://example.com/shorts/a1"}\n')
        self.collect("list", H.run_script("refs.py", "list", jl, "--json").stdout)
        self.collect("doctor", H.run_script("doctor.py", "--json").stdout)
        self.collect("selftest", H.run_script("selftest.py", "--only", "cuts", "--json", timeout=300).stdout)
        self.assertEqual(self.missing(), [], "keys the tools write that commands.md does not name")

    @unittest.skipUnless(H.HAVE_NUMPY, "needs numpy: run tools/test.sh full")
    def test_numpy_commands(self):
        v, w, o = self.video, self.words, self.out
        for label, args in {"zones": ["zones", v], "textrows": ["textrows", v, "--at", "0.5", "--ink-min", "200"],
                            "artbox": ["artbox", v, "--at", "0.5", "--roi", "0:300:270:120"],
                            "stroke": ["stroke", v, "--at", "0.5", "--roi", "0:300:270:120"],
                            "camera": ["camera", v, "--cuts", "1.0"]}.items():
            self.collect(label, H.run_script("art_kit.py", *(args + ["--json"]), timeout=120).stdout)
        self.collect("voice", H.run_script("sound_kit.py", "voice", self.wav, "--words", w, "--label", "A", "-o",
                                           o("a.json"), "--json").stdout)
        H.run_script("sound_kit.py", "voice", self.wav, "--label", "B", "-o", o("b.json"))
        self.collect("voice-rank", H.run_script("sound_kit.py", "voice-rank", "--target", o("a.json"), o("b.json"),
                                                "--json").stdout)
        H.run_script("sound_kit.py", "ab", "A=" + self.wav, "B=" + self.wav, "-o", o("ab.wav"))
        self.collect("ab", o("ab.json"))
        self.collect("music", H.run_script("sound_kit.py", "music", self.wav, "-o", o("m.json"), "--json").stdout)
        self.collect("music-rank", H.run_script("sound_kit.py", "music-rank", "--target", o("m.json"), self.wav,
                                                "--json").stdout)
        self.assertEqual(self.missing(), [], "keys the tools write that commands.md does not name")


TOOL_NAMES = ["shorts_kit", "art_kit", "sound_kit", "script_kit", "refs", "align_words", "selftest", "doctor"]


def doc_mismatches(H, docs):
    """Every command line, usage line, option-table row and backticked `sub --opt` span in the docs, checked
    against the -h texts in H ({"tool": text, "tool.sub": text}): unknown subcommands, options that -h does not
    list, and defaults written as [--opt N] that -h does not give. Returns (lines checked, mismatches)."""
    TOOLS = dict.fromkeys(TOOL_NAMES)
    SUBS = {t: sorted(k.split(".", 1)[1] for k in H if k.startswith(t + ".")) for t in TOOLS}
    FUNCS = {"kit": "shorts_kit", "art": "art_kit", "snd": "sound_kit"}
    OPT = re.compile(r"(?<![\w`-])(--[a-z][a-z0-9-]*|-o|-k)(?![\w-])")
    def has_opt(tool, sub, opt):
        text = H.get(tool + "." + sub if sub else tool, "")
        return re.search(r"(?<![\w-])" + re.escape(opt) + r"(?![\w-])", text) is not None
    lines_seen, bad = 0, []
    def check(doc, n, tool, sub, opts, line):
        nonlocal lines_seen
        lines_seen += 1
        if SUBS[tool] and sub not in SUBS[tool]:
            bad.append("%s:%d %s: unknown subcommand %r | %s" % (doc, n, tool, sub, line.strip()[:120])); return
        for o in opts:
            if o in ("-h", "--help", "--version") : continue
            if not has_opt(tool, sub if SUBS[tool] else None, o):
                bad.append("%s:%d %s %s: no option %s | %s" % (doc, n, tool, sub or "", o, line.strip()[:120]))
    def defaults(doc, n, tool, sub, line):
        for o, v in re.findall(r"\[(--[a-z-]+) (-?[0-9.]+)\]", line):
            text = H.get(tool + "." + sub if sub else tool, "")
            m = re.search(r"^\s+(?:-\w, )?" + re.escape(o) + r"\b[^\n]*(?:\n(?!  +-)[^\n]*)*", text, re.M)
            seg = m.group(0) if m else ""
            if not re.search(r"(?:default:?|기본) " + re.escape(v) + r"\b", seg):
                bad.append("%s:%d %s %s: default of %s is not %s in -h" % (doc, n, tool, sub or "", o, v))
    for doc in docs:
        section, fence, keys_table = None, False, False
        for n, line in enumerate(open(doc, encoding="utf-8").read().split("\n"), 1):
            if line.startswith("```"):
                fence = not fence; continue
            m = re.match(r"^## `(\w+)\.py`", line)
            if m: section = m.group(1); continue
            if re.match(r"^## ", line) and not fence: section = None
            if re.match(r"^#{2,3} ", line) and not fence: keys_table = "Keys of" in line
            if fence:
                body = line.split("#", 1)[0] if " # " in line or line.startswith("#") else line
                # explicit tool or helper function
                m = re.search(r"(?:\$S/|^)(\w+)\.py\s+(.*)", body) or None
                tool, rest = None, ""
                if m and m.group(1) in TOOLS:
                    tool, rest = m.group(1), m.group(2)
                else:
                    m = re.match(r"^\s*(?:\S+\(\)\s*\{[^}]*\}\s*;?\s*)?(kit|art|snd)\s+(.*)", body)
                    if m: tool, rest = FUNCS[m.group(1)], m.group(2)
                    elif section and SUBS.get(section):
                        m = re.match(r"^([a-z][a-z-]*)\s+(.*)", body)
                        if m and m.group(1) in SUBS[section]: tool, rest = section, m.group(0)
                    elif section in TOOLS and re.match(r"^\w+\.py\s", body):
                        pass
                if tool is None: continue
                sub = None
                if SUBS[tool]:
                    sub = rest.split()[0] if rest.split() else ""
                    if sub in ("<command>", "…", '"$@";'): continue
                check(doc, n, tool, sub, OPT.findall(rest), line)
                defaults(doc, n, tool, sub, rest)
                continue
            # table row in a tool section: first cell names the subcommand
            if line.startswith("| `") and section and SUBS.get(section) and not keys_table:
                first = re.match(r"\| `([a-z][a-z-]*)", line).group(1)
                if first in SUBS[section]:
                    cells = line.split(" | ")
                    # options are only taken from the usage and options columns, not from key lists
                    txt = " ".join(cells[:3]) if section == "shorts_kit" else cells[0]
                    spans = re.findall(r"`([^`]+)`", txt)
                    rowsubs = [w for w in re.findall(r"`([a-z][a-z-]*)[ `]", cells[0]) if w in SUBS[section]]
                    loose = []
                    for sp in spans:
                        w = sp.split()
                        if len(w) > 1 and w[0] in SUBS[section]:
                            check(doc, n, section, w[0], OPT.findall(sp), line)
                        else:
                            loose += OPT.findall(sp)
                    # an option not tied to a subcommand must exist in one of the row's subcommands
                    for o in loose:
                        if not any(has_opt(section, s_, o) for s_ in rowsubs):
                            bad.append("%s:%d %s %s: no option %s" % (doc, n, section, "/".join(rowsubs), o))
                    lines_seen += 1
                    continue
            # prose: backticked spans that start with a subcommand or a .py tool
            for span in re.findall(r"`([^`]+)`", line):
                words = span.split()
                if words and re.match(r"^--[a-z][a-z0-9-]*$", words[0]):
                    # a bare option in prose: it must exist in the section's tool, or in some tool outside a section
                    pool = [k for k in H if section and (k == section or k.startswith(section + "."))] or list(H)
                    # tools named on the same line (`align_words.py`, `measure`) count too
                    named = [k for k in H if k.split(".")[0] + ".py" in line or any("`%s`" % x in line or "`%s " % x in line for x in k.split(".")[1:])]
                    lines_seen += 1
                    if not any(re.search(r"(?<![\w-])" + re.escape(words[0]) + r"(?![\w-])", H[k]) for k in pool + named):
                        bad.append("%s:%d %s: no option %s anywhere | %s" % (doc, n, section or "any tool", words[0], line.strip()[:100]))
                    continue
                if len(words) < 2 or not any(w.startswith("-") for w in words[1:]): continue
                tool, sub, rest = None, None, words
                if words[0].endswith(".py") and words[0][:-3] in TOOLS:
                    tool, rest = words[0][:-3], words[1:]
                else:
                    cands = [t for t in TOOLS if words[0] in SUBS[t]]
                    if section in cands or (section in TOOLS and not cands): tool = section
                    elif len(cands) == 1: tool = cands[0]
                if tool is None: continue
                if SUBS[tool]:
                    if rest and rest[0] in SUBS[tool]: sub, rest = rest[0], rest[1:]
                    else: continue
                check(doc, n, tool, sub, OPT.findall(" ".join(rest)), span)
    return lines_seen, bad


class OptionsMatchHelpTest(unittest.TestCase):
    def test_commands_options_and_defaults_match_help(self):
        helps = {}
        for tool in TOOL_NAMES:
            names, why = subcommands(tool + ".py") if tool not in ("align_words", "selftest", "doctor") else ([], "")
            if names is None:
                self.skipTest("%s -h needs a package here: run tools/test.sh full" % tool)
            helps[tool] = H.run_script(tool + ".py", "-h", timeout=120).stdout
            for sub in names:
                helps[tool + "." + sub] = H.run_script(tool + ".py", sub, "-h", timeout=120).stdout
        docs = [os.path.join(SKILL, n) for n in ("SKILL.md", "README.ko.md", os.path.join("references", "commands.md"))]
        seen, bad = doc_mismatches(helps, docs)
        self.assertGreater(seen, 100, "the scan found the command lines it is meant to check")
        self.assertEqual(bad, [], "doc lines that do not match the -h of the tools")
