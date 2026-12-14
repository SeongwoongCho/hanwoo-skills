"""Docs of the video-measure skill, and the pointers to it from the other skills (plan tasks 20-22)."""
import json
import os
import re
import unittest

from tests import helpers as H

SKILL = H.SKILL
SHORTS_EDIT = os.path.join(H.REPO, "skills", "video-edit")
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
        docs = md_files(SKILL) + md_files(SHORTS_EDIT) + [os.path.join(H.REPO, "README.md")]
        for path in docs:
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


# A key line of a result section: "- ", one or more keys in backticks (joined by ", ", " / " or " and "), then the end
# of the line, ":", or ": " / " — " and the description. Lines indented under a key line hold its sub-keys; keys joined
# on one line share them. A dotted key (`scan.cuts`) is a path. A key in angle brackets (`<band>`) takes any name at
# that place, where the name is data (an axis, a band, a label, a file), not a fixed key. Backticked words after the
# key part (values, options) are description, not keys.
KEY_LINE = re.compile(r"^( *)- (`[^`]+`(?:(?:, and |, | / | and )`[^`]+`)*)(?:$|:$|: | — )")


def json_paths(value, path=()):
    """Every key path in a JSON value. A list adds no step: `series.cx.easing[0].name` is ("series", "cx", "easing",
    "name")."""
    found = set()
    if isinstance(value, dict):
        for k, v in value.items():
            found.add(path + (k,))
            found |= json_paths(v, path + (k,))
    elif isinstance(value, list):
        for v in value:
            found |= json_paths(v, path)
    return found


def key_paths(lines):
    """The key paths that the indented key lines of a part of commands.md describe (see KEY_LINE), with every
    prefix of a path. A bullet without a key passes its parent on to the lines under it; any other line ends the list."""
    paths, stack = set(), []
    for line in lines:
        bullet = re.match(r"^( *)- ", line)
        if not bullet:
            stack = []
            continue
        indent = len(bullet.group(1))
        while stack and stack[-1][0] >= indent:
            stack.pop()
        parents = stack[-1][1] if stack else [()]
        m = KEY_LINE.match(line)
        mine = [p + tuple(re.split(r"\.(?=[a-z_<])", k)) for p in parents for k in re.findall(r"`([^`]+)`", m.group(2))] \
            if m else parents
        for p in mine:
            paths |= {p[:i] for i in range(1, len(p) + 1)}
        stack.append((indent, mine))
    return paths


def documented(path, docs):
    """True when a documented path has the same steps, a placeholder `<…>` taking any name."""
    return any(len(d) == len(path) and all(a == b or a.startswith("<") for a, b in zip(d, path)) for d in docs)


SHARED = ["scan", "audio", "ambient"]   # commands whose result is also a block of measure.json, under that key


class EmittedKeysTest(unittest.TestCase):
    """Run every command that writes JSON on a 2 s synthetic clip and check that each key path it writes is described,
    under the same parent, in the key lines of that command's part of references/commands.md (keys that appear only
    in rare cases are checked by hand against the code)."""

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
        shared = cls.doc.split("## What the results carry", 1)[1].split("\n#", 1)[0].split("\n")
        cls.shared = key_paths(shared)

    def setUp(self):
        self.keys = {}

    def out(self, name):
        return os.path.join(self.d, name)

    def collect(self, label, path_or_text):
        value = json.loads(path_or_text) if path_or_text.lstrip().startswith(("{", "[")) else H.read_json(path_or_text)
        self.keys[label] = self.keys.get(label, set()) | json_paths(value)      # a second run of a command adds its keys

    def missing(self):
        return ["%s: %s" % (label, ".".join(p)) for label, ps in sorted(self.keys.items()) for p in sorted(ps)
                if not documented(p, self.doc_paths(label))]

    def doc_paths(self, label):
        """Key paths described for one command: its own part of commands.md (see section()), plus the top-level
        keys of the shared part "What the results carry". `scan -o`, `audio -o` and `ambient -o` write the same
        blocks that sit under those keys of `measure.json`, so each of them also takes the sub-tree under its key
        in the `measure` part, and `measure` takes their parts under the key."""
        paths = key_paths(self.section(label)) | self.shared
        if label in SHARED:
            paths |= {p[1:] for p in key_paths(self.section("measure")) if p[0] == label and len(p) > 1}
        if label == "measure":
            paths |= {(k,) + p for k in SHARED for p in key_paths(self.section(k)) | self.shared}
        return paths

    def section(self, label):
        """Lines of commands.md that belong to one command: the text under a heading (`##`, `###`, or a line such
        as "About `zones`:") whose first name in backticks is the command, up to the next heading."""
        names = {"measure": ["measure", "measure.json"], "selftest": ["selftest.py"], "doctor": ["doctor.py"]}.get(label, [label])
        found, own = [], False
        for line in self.doc.split("\n"):
            if line.startswith("#") or re.match(r"^(About|How) .*:$", line):
                first = re.search(r"`([^`]+)`", line)
                own = bool(first) and first.group(1) in names
            elif own:
                found.append(line)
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
        # keys that appear only in some cases: a silent solid clip, a speech-only track, a word fix
        silent = H.lavfi_video(o("silent.mp4"), "color=c=gray:s=270x480:r=30:d=2", 2, audio="anullsrc=r=16000:cl=mono")
        for label, args in {"audio": [["audio", silent], ["audio", v, "--speech-only"]], "scan": [["scan", silent]],
                            "ambient": [["ambient", silent]],
                            "onsets": [["onsets", self.wav, "--words", w, "--fix", o("fixed.json"), "--allow-mix"]]}.items():
            for k, more in enumerate(args):
                H.run_script("shorts_kit.py", *(more + ["-o", o("%s.%d.json" % (label, k))]), timeout=120)
                self.collect(label, o("%s.%d.json" % (label, k)))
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
        self.assertEqual(self.missing(), [], "key paths the tools write that commands.md does not describe under the same parent")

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
        self.assertEqual(self.missing(), [], "key paths the tools write that commands.md does not describe under the same parent")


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
        helps, skipped = {}, []
        for tool in TOOL_NAMES:
            names, why = subcommands(tool + ".py") if tool not in ("align_words", "selftest", "doctor") else ([], "")
            if names is None:               # this tool's -h needs a package here: check the others
                skipped.append(tool)
                continue
            helps[tool] = H.run_script(tool + ".py", "-h", timeout=120).stdout
            for sub in names:
                helps[tool + "." + sub] = H.run_script(tool + ".py", sub, "-h", timeout=120).stdout
        docs = [os.path.join(SKILL, n) for n in ("SKILL.md", "README.ko.md", os.path.join("references", "commands.md"),
                                                 os.path.join("references", "criteria.md"),
                                                 os.path.join("references", "voice-and-script.md"),
                                                 os.path.join("references", "profiles.md"),
                                                 os.path.join("assets", "reference_sheet.template.md"),
                                                 os.path.join("assets", "reference_sheet.template.ko.md"))]
        seen, bad = doc_mismatches(helps, docs)
        bad = [b for b in bad if not any(" %s " % t in b or " %s:" % t in b for t in skipped)]
        self.assertGreater(seen, 100, "the scan found the command lines it is meant to check")
        self.assertEqual(bad, [], "doc lines that do not match the -h of the tools")


class ReferenceDocsTest(unittest.TestCase):
    def numbered(self, path):
        return [int(n) for n in re.findall(r"^## (\d+)\. \S", read(path), re.M)]

    def test_criteria_has_15_numbered_headings(self):
        self.assertEqual(self.numbered(os.path.join(SKILL, "references", "criteria.md")), list(range(1, 16)))

    def test_both_sheets_have_15_slots(self):
        for name in ("reference_sheet.template.md", "reference_sheet.template.ko.md"):
            with self.subTest(sheet=name):
                self.assertEqual(self.numbered(os.path.join(SKILL, "assets", name)), list(range(1, 16)))

    def test_korean_sheet_was_moved_and_has_all_15_slots(self):
        text = read(os.path.join(SKILL, "assets", "reference_sheet.template.ko.md"))
        for heading in ("## 1. 틀 나누기", "## 2. 구성", "## 3. 리듬·밀도", "## 4. 디자인", "## 5. 글자", "## 6. 움직임",
                        "## 7. 전환·카메라", "## 8. 소재", "## 9. 연속 요소", "## 10. 소리", "## 11. 시작과 끝",
                        "## 12. 특히 볼 장면 (6곳 이상)", "## 13. 목소리", "## 14. 대본 틀", "## 15. 캐릭터·그림 문법",
                        "## 이 영상이 잘 되는 이유", "## 고친 값"):
            self.assertIn("\n" + heading + "\n", text)
        self.assertLess(text.index("## 15. 캐릭터·그림 문법"), text.index("## 이 영상이 잘 되는 이유"))
        old = os.path.join(SHORTS_EDIT, "assets", "reference_sheet.template.md")
        self.assertFalse(os.path.exists(old), "the sheet is moved to video-measure, not copied")

    def test_english_and_korean_sheets_have_the_same_slots(self):
        def slots(name):
            text = read(os.path.join(SKILL, "assets", name))
            parts = re.split(r"^## ", text, flags=re.M)[1:]
            # (slot number or None for the two closing sections, number of tables in it)
            return [(int(m.group(1)) if m else None, len(re.findall(r"^\| --- ", part, re.M)))
                    for part in parts for m in [re.match(r"(\d+)\. \S", part)]]
        en, ko = slots("reference_sheet.template.md"), slots("reference_sheet.template.ko.md")
        self.assertEqual(len(en), 17)
        self.assertEqual(en, ko)

    def test_profiles_md_items_are_the_profile_keys(self):
        text = read(os.path.join(SKILL, "references", "profiles.md"))
        items = set(re.findall(r"^\| `([a-z_]+)` \|", text, re.M))
        for name in ("vertical-short", "landscape", "square"):
            with self.subTest(profile=name):
                prof = H.read_json(os.path.join(SKILL, "profiles", name + ".json"))
                self.assertIn("safe_zone", prof)
                self.assertEqual(items, set(prof["universal"]) | {"safe_zone"})

    def test_profiles_md_carries_over_exactly_what_the_files_carry(self):
        text = read(os.path.join(SKILL, "references", "profiles.md"))
        carried = set(re.findall(r"^\| `([a-z_]+)` \|[^\n]*\| Carried over", text, re.M))
        self.assertEqual(carried, {"contrast_min", "sync_tolerance_frames", "true_peak_max"})
        for name in ("landscape", "square"):
            prof = H.read_json(os.path.join(SKILL, "profiles", name + ".json"))
            entries = dict(prof["universal"], safe_zone=prof["safe_zone"])
            with_value = {k for k, v in entries.items() if v.get("standard", "has a value") is not None}
            with self.subTest(profile=name):
                self.assertEqual(with_value, carried)

    def test_profiles_md_quotes_the_vertical_short_values(self):
        text = read(os.path.join(SKILL, "references", "profiles.md"))
        prof = H.read_json(os.path.join(SKILL, "profiles", "vertical-short.json"))
        entries = dict(prof["universal"], safe_zone=prof["safe_zone"])
        for item, entry in entries.items():
            row = re.search(r"^\| `" + item + r"` \|[^\n]*$", text, re.M)
            self.assertIsNotNone(row, item)
            numbers = [v for v in entry.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
            words = [entry["standard"]] if isinstance(entry.get("standard"), str) else []
            self.assertTrue(numbers or words, item + " has no value in vertical-short.json")
            for v in numbers:
                with self.subTest(item=item, value=v):
                    self.assertIn("%g" % abs(v), row.group(0))
            for w in words:
                with self.subTest(item=item, value=w):
                    self.assertIn("`%s`" % w, row.group(0))

    def test_profiles_md_length_split_is_the_one_in_the_profiles(self):
        text = read(os.path.join(SKILL, "references", "profiles.md"))
        length = H.read_json(os.path.join(SKILL, "profiles", "vertical-short.json"))["length"]
        self.assertIn("(%g)" % length["long_over_s"], text)
        short_only = set(re.findall(r"^\| `([a-z_]+)` \|[^\n]*\| Short only \|", text, re.M))
        any_length = set(re.findall(r"^\| `([a-z_]+)` \|[^\n]*\| Any length \|", text, re.M))
        self.assertEqual(short_only, set(length["short_only"]))
        self.assertEqual(any_length, set(length["any_length"]))
        for name in ("landscape", "square"):
            other = H.read_json(os.path.join(SKILL, "profiles", name + ".json"))["length"]
            with self.subTest(profile=name):
                self.assertEqual(other["long_over_s"], length["long_over_s"])
                self.assertEqual(other["short_only"], {})
                self.assertLessEqual(set(other["any_length"]), any_length)
        for cell in ("긴 영상이라 숏폼 기준을 걸지 않았다", "이 프로필에 기준이 없다", "--length"):
            self.assertIn(cell, text)

    def test_profiles_md_lists_the_checks_that_have_no_profile_item(self):
        text = read(os.path.join(SKILL, "references", "profiles.md"))
        for row in ("프레임레이트 일정", "측정 범위", "컷 사이 검정 끼임", "끝이 뚝 끊김", "깜빡임", "소리"):
            with self.subTest(row=row):
                self.assertIsNotNone(re.search(r"^\| `" + row + r"` \(", text, re.M))

    def test_evals_json(self):
        data = H.read_json(os.path.join(SKILL, "evals", "evals.json"))
        self.assertEqual(data["skill_name"], "video-measure")
        self.assertGreaterEqual(len(data["evals"]), 9)
        ids = [e["id"] for e in data["evals"]]
        self.assertEqual(len(ids), len(set(ids)))
        for e in data["evals"]:
            with self.subTest(id=e["id"]):
                self.assertEqual(sorted(e), ["expected_output", "files", "id", "prompt"])
                self.assertTrue(e["prompt"].strip() and e["expected_output"].strip())
                self.assertEqual(e["files"], [])
                self.assertEqual(HOME_RE.findall(e["prompt"] + e["expected_output"]), [])
                for name in re.findall(r"evals/fixtures/([A-Za-z0-9_.\-]+)", e["prompt"]):
                    self.assertTrue(os.path.isfile(os.path.join(SKILL, "evals", "fixtures", name)), name)
                    self.assertNotIn("pause", name)     # a fixture name must not give the answer away
        self.assertTrue(any("selftest.py" in e["prompt"] and "--keep" in e["prompt"] for e in data["evals"]))
        text = " ".join(e["prompt"] + " " + e["expected_output"] for e in data["evals"])
        for covered in ("shorts_kit.py measure", "`score`", "--fps 30", "doctor.py", "sound_kit.py voice", "script_kit.py structure",
                        "art_kit.py camera", "`unmeasured`", "`needs_human_confirmation`", "script_kit.py segments"):
            self.assertIn(covered, text, "no eval covers " + covered)

    def test_every_doc_points_to_existing_files(self):
        for path in md_files(SKILL):
            for rel in linked_paths(read(path)):
                with self.subTest(doc=os.path.relpath(path, SKILL), path=rel):
                    self.assertTrue(os.path.exists(os.path.join(SKILL, rel)), rel + " does not exist")

    def test_skill_md_and_readme_list_the_new_docs(self):
        new = ("references/criteria.md", "references/voice-and-script.md", "references/profiles.md")
        skill_md = read(os.path.join(SKILL, "SKILL.md"))
        for rel in new + ("assets/reference_sheet.template.md", "assets/reference_sheet.template.ko.md", "evals/evals.json"):
            self.assertIn("`" + rel + "`", skill_md)
        readme = read(os.path.join(SKILL, "README.ko.md"))
        for rel in new:
            self.assertIn("`" + rel + "`", readme)


class AnswerRulesTest(unittest.TestCase):
    """What an answer has to tell the user is written where a reader of each kind of task lands: in SKILL.md, which
    every reader reads in full, and next to the command in references/commands.md."""

    def setUp(self):
        self.skill = read(os.path.join(SKILL, "SKILL.md"))
        self.doc = read(os.path.join(SKILL, "references", "commands.md"))

    def part(self, heading):
        """Text under one heading of commands.md, up to the next heading of any level."""
        m = re.search(r"^#+ " + re.escape(heading) + r"\n(.*?)(?=^#|\Z)", self.doc, re.S | re.M)
        self.assertIsNotNone(m, "commands.md has no heading " + heading)
        return m.group(1)

    # one bullet of the SKILL.md checklist per kind of answer: its bold label, and what that bullet alone must say
    CHECKLIST = {
        "Any measured file": ("canvas", "frame grid"),
        "Anything not measured": ("why", "what would make it measurable"),
        "Scorecard": ("profile", "length class", "`기준 없음`", "not counted as fails or warnings",
                      "defect standards only", "measured reference"),
        "Comparing videos": ("same set of values", "median energy per second", "consecutive frames", "common grid"),
        "Camera motion": ("unit", "`pan.dx_per_s`", "content slides to the left", "field of view, lighting and materials"),
        "Segment boundaries": ("candidates", "next step", "`candidates`", "one by one", "confirms, moves or removes"),
        "A script without timings": ("`chars_per_s`", "`null`"),
        "Numbers in a script": ("digits only", "look at the text", "spells its numbers out"),
        "Dependencies": ("Required", "Optional", "exit with 1", "also when everything is ok", "--deep", "download"),
        "A voice that was not measured": ("exported", "muted", "--words"),
    }

    def checklist(self):
        heading = "## What an answer tells the user"
        m = re.search("^" + heading + r"\n(.*?)(?=^## |\Z)", self.skill, re.S | re.M)
        self.assertIsNotNone(m, "SKILL.md has no section '%s'" % heading)
        self.assertLess(self.skill.index("## Reading the results"), self.skill.index(heading))
        return m.group(1)

    def test_skill_md_opens_the_checklist_with_how_to_use_it(self):
        intro = self.checklist().strip().split("\n- ")[0]
        for needle in ("before you answer", "without opening a JSON file", "also when nothing went wrong"):
            with self.subTest(needle=needle):
                self.assertIn(needle, intro)

    def test_skill_md_checklist_says_each_thing_in_its_own_line(self):
        bullets = dict(re.findall(r"^- \*\*([^*]+)\*\*:? (.*)$", self.checklist(), re.M))
        for label, needles in self.CHECKLIST.items():
            self.assertIn(label, bullets, "the checklist has no line '%s'" % label)
            for needle in needles:
                with self.subTest(line=label, needle=needle):
                    self.assertIn(needle, bullets[label])

    def test_skill_md_names_deep_with_its_download_warning(self):
        lines = [line for line in self.skill.split("\n") if "--deep" in line]
        self.assertTrue(lines, "SKILL.md does not name doctor.py --deep")
        for line in lines:
            with self.subTest(line=line[:80]):
                self.assertIn("download", line)

    def test_camera_result_says_unit_sign_and_what_is_not_measured(self):
        text = self.part("`camera` result")
        for needle in ("frame width per second", "content slides to the left", "field of view, lighting and materials"):
            with self.subTest(needle=needle):
                self.assertIn(needle, text.lower() if needle.startswith("field") else text)

    def test_doctor_opens_with_required_optional_and_the_deep_download(self):
        first = self.part("`doctor.py`").strip().split("\n\n")[0]
        for needle in ("Required:", "Optional:", "exits with 1", "`--with`", "--deep", "download",
                       "also when everything is ok"):
            with self.subTest(needle=needle):
                self.assertIn(needle, first)

    def test_score_says_it_judges_defect_standards_only(self):
        text = self.part("Profiles and `score`")
        for needle in ("defect standards only", "measured reference", "not counted as fails or warnings"):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)

    def test_common_frame_rate_says_to_give_the_same_values_for_every_video(self):
        text = self.part("Measuring on a common frame rate (`--fps`)")
        for needle in ("same set of values", "median energy per second", "consecutive frames"):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)

    def test_segments_says_what_a_person_does_with_the_candidates(self):
        text = self.part("`segments` result")
        for needle in ("confirms, moves or removes each one", "`candidates`", "one by one", "next step"):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)

    def test_structure_says_numbers_are_found_by_digits_only(self):
        text = self.part("`structure` result")
        for needle in ("digits only", "spells its numbers out", "look at the text", "without timings has no speed"):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)

    def test_cannot_measure_says_what_to_check(self):
        text = self.part("When a tool cannot measure")
        for needle in ("exported", "muted", "--words", "`unknown`"):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)
        # a file with no audio stream stops transcribe with exit code 2; the other audio commands give `unmeasured`
        rows = [line for line in text.split("\n") if line.startswith("| ") and "no audio stream" in line.lower()]
        self.assertTrue(rows, "the table has no row for a file with no audio stream")
        for row in rows:
            if "`transcribe`" in row:
                self.assertIn("exit code 2", row)
        # a transcript with no timed word stops structure, slots and segments with exit code 2
        rows = [line for line in text.split("\n") if line.startswith("| ") and "no timed word" in line]
        self.assertTrue(rows, "the table has no row for a transcript with no timed word")
        self.assertIn("stops `structure`, `slots` and `segments` with exit code 2", rows[0])

    def test_score_says_where_the_qa_md_note_of_the_scorecard_points(self):
        # the scorecard's closing note names references/qa.md, a document of the editing skill, not of this one
        self.assertTrue(os.path.isfile(os.path.join(SHORTS_EDIT, "references", "qa.md")))
        text = self.part("Profiles and `score`")
        for needle in ('"references/qa.md"', "`shorts-edit/references/qa.md`", "not part of `video-measure`"):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)


class NoAudioExitCodesTest(unittest.TestCase):
    """commands.md says which commands exit with 0 and which with 2 when there is no audio or no timed word, and why
    (M1 A3: the behaviour is documented, not changed)."""

    HEADING = "No audio, or no timed words: exit 0 or exit 2"
    WANT = {"voice": {"0"}, "music": {"0"}, "transcribe": {"0", "2"}, "structure": {"2"}, "slots": {"2"},
            "segments": {"2"}}

    def setUp(self):
        doc = read(os.path.join(SKILL, "references", "commands.md"))
        m = re.search(r"^## " + re.escape(self.HEADING) + r"\n(.*?)(?=^## |\Z)", doc, re.S | re.M)
        self.assertIsNotNone(m, "commands.md has no section '## %s'" % self.HEADING)
        self.section = m.group(1)
        self.contents = doc.split("## Contents", 1)[1].split("\n## ", 1)[0]

    def test_table_names_the_six_commands_with_their_exit_codes(self):
        found = {}
        for line in self.section.split("\n"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if line.startswith("| `") and len(cells) >= 4:
                found.setdefault(cells[0].strip("`"), set()).add(cells[2])
        self.assertEqual(found, self.WANT, "commands.md '%s': command -> exit codes in the table" % self.HEADING)

    def test_section_says_why_and_how_to_tell_them_apart(self):
        for needle in ("`unmeasured`", "stderr", "batch", "Exit code 0", "Exit code 2", "no result was written",
                       "Why the two groups differ", "How a caller tells them apart"):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.section, "commands.md '%s' does not say %r" % (self.HEADING, needle))

    def test_contents_and_skill_md_point_to_the_section(self):
        self.assertIn("- " + self.HEADING + "\n", self.contents, "the Contents list of commands.md misses the section")
        skill = read(os.path.join(SKILL, "SKILL.md"))
        lines = [line for line in skill.split("\n") if self.HEADING in line]
        self.assertTrue(lines, "SKILL.md has no line pointing to the section '%s'" % self.HEADING)
        self.assertIn("`references/commands.md`", lines[0])


class PointerTest(unittest.TestCase):
    """shorts-edit, sagungi-short and the repository README point to video-measure."""

    def shorts_edit_docs(self):
        return [os.path.join(SHORTS_EDIT, "SKILL.md")] + md_files(os.path.join(SHORTS_EDIT, "references"))

    def test_moved_files_are_gone_from_shorts_edit(self):
        for rel in ("assets/baseline.json", "assets/reference_sheet.template.md"):
            self.assertFalse(os.path.exists(os.path.join(SHORTS_EDIT, rel)), rel + " moved to video-measure")

    def test_shorts_edit_docs_do_not_name_the_moved_files(self):
        for path in self.shorts_edit_docs():
            with self.subTest(doc=os.path.relpath(path, SHORTS_EDIT)):
                text = read(path)
                self.assertNotIn("baseline.json", text)
                self.assertNotIn("assets/reference_sheet.template.md", text)

    def test_shorts_edit_points_to_files_that_exist_in_video_measure(self):
        seen = set()
        for path in self.shorts_edit_docs():
            for rel in re.findall(r"video-measure/([A-Za-z0-9_.\-/]+\.[a-z]+)", read(path)):
                seen.add(rel)
                with self.subTest(doc=os.path.relpath(path, SHORTS_EDIT), path=rel):
                    self.assertTrue(os.path.exists(os.path.join(SKILL, rel)), "video-measure/" + rel + " does not exist")
        for rel in ("references/commands.md", "references/criteria.md", "profiles/vertical-short.json",
                    "assets/reference_sheet.template.ko.md"):
            self.assertIn(rel, seen)

    def test_pointer_targets_have_the_headings_the_pointers_name(self):
        commands = read(os.path.join(SKILL, "references", "commands.md"))
        for heading in ("\n## Getting word timings\n", "\n## Limits of the tools\n", "\n### Corrections\n"):
            self.assertIn(heading, commands)
        self.assertIn("\n## Measuring rules\n", read(os.path.join(SKILL, "references", "criteria.md")))

    def test_every_named_part_of_a_video_measure_doc_exists(self):
        # a pointer written as `video-measure/references/commands.md`의 "Heading" names a doc and a heading that
        # must be there, whatever the pointer is (so a part newly pointed to is checked too, not only the four
        # above); a misspelt doc name fails instead of being skipped
        docs = self.shorts_edit_docs() + md_files(SAGUNGI) + [os.path.join(H.REPO, "README.md")]
        seen = 0
        for path in docs:
            for name, heading in re.findall(r'video-measure/references/([a-z\-]+\.md)`의 "([^"]+)"', read(path)):
                target = os.path.join(SKILL, "references", name)
                seen += 1
                with self.subTest(doc=os.path.relpath(path, H.REPO), heading=heading):
                    self.assertTrue(os.path.isfile(target), "video-measure/references/%s does not exist" % name)
                    self.assertRegex(read(target), r"\n#+ %s\n" % re.escape(heading))
        self.assertGreaterEqual(seen, 8)

    def test_shorts_edit_skill_md_says_where_measuring_lives(self):
        text = read(os.path.join(SHORTS_EDIT, "SKILL.md"))
        self.assertIn("전달 스크립트", text)
        self.assertGreaterEqual(text.count("video-measure"), 5)

    def test_kit_lines_point_to_a_script_in_the_repo(self):
        count = 0
        for path in self.shorts_edit_docs():
            for line in read(path).split("\n"):
                if "kit() {" not in line:
                    continue
                count += 1
                with self.subTest(doc=os.path.relpath(path, SHORTS_EDIT)):
                    self.assertRegex(line, r"(<스킬 폴더>/scripts|\$S)/shorts_kit\.py")
        self.assertGreaterEqual(count, 6, "the kit() lines of the flow documents stay as they were")
        self.assertTrue(os.path.isfile(os.path.join(SHORTS_EDIT, "scripts", "shorts_kit.py")))
        self.assertTrue(os.path.isfile(os.path.join(SHORTS_EDIT, "scripts", "align_words.py")))

    def test_flow_documents_keep_their_command_examples(self):
        # every kind of `kit <command>` example the flow documents had before the move is still there
        kinds = set()
        for path in self.shorts_edit_docs():
            kinds.update(re.findall(r'(?:^|[^a-zA-Z_."/-])kit +([a-z]+)', read(path), re.M))
        want = "audio bbox compare contrast measure onsets probe roi score sheet shots still strip sync track".split()
        self.assertEqual(sorted(set(want) - kinds), [], "a command example was removed from the flow documents")

    def test_sagungi_short_points_to_video_measure(self):
        text = read(os.path.join(SAGUNGI, "SKILL.md"))
        self.assertNotIn("shorts-edit", text)
        self.assertGreaterEqual(text.count("video-measure"), 3)

    def test_sagungi_measurement_record_is_untouched(self):
        numbers = H.read_json(os.path.join(SAGUNGI, "reference", "numbers.json"))
        self.assertEqual(numbers["_measured"], "2026-12-08, shorts-edit/scripts/shorts_kit.py measure")

    def test_repo_readme(self):
        text = read(os.path.join(H.REPO, "README.md"))
        for needle in ("(skills/video-measure)", "tools/install-skills.sh", "skills/video-measure/scripts"):
            self.assertIn(needle, text)
        self.assertNotIn("baseline.json", text)
        self.assertNotIn("skills/shorts-edit/scripts/shorts_kit.py", text)
