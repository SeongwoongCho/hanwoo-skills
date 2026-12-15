"""Docs contract of the video-forge skill (M5 T17): SKILL.md, references/, README.ko.md and evals/evals.json exist,
every script they name exists, every subcommand they name is in that script's -h, no private path or mail address,
and SKILL.md points at every file of references/. Every failure says which file and what is wrong."""
import json
import os
import re
import subprocess
import sys
import unittest

from tests import helpers as H

VF = os.path.join(H.REPO, "skills", "video-forge")
SCRIPTS = os.path.join(VF, "scripts")
SKELETON_SCRIPTS = os.path.join(VF, "skeleton", "scripts")
VM_SCRIPTS = os.path.join(H.REPO, "skills", "video-measure", "scripts")
REFERENCES = ["intake", "measure", "spec", "rounds", "voice", "compile", "calibrate", "validate", "engine"]
HOME_RE = re.compile(r"(?<![\w.~-])/(?:home|Users)/[A-Za-z0-9._-]+|[A-Za-z]:\\Users\\")
MAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
# a forge script written with its folder: $VF/x.py, <skill dir>/scripts/x.py or a bare scripts/x.py (not measure/scripts/,
# not <format skill>/scripts/), optionally followed by a subcommand word
PREFIXED = re.compile(r"(?:\$VF/|<skill dir>/scripts/|(?<![\w/.<>$-])scripts/)([A-Za-z0-9_]+\.(?:py|js|mjs))"
                      r"(?:[ \t]+([a-z][a-z0-9_-]*)(?=[\s`|)]|$))?")
# a bare script name in code, `intake.py set`: checked against the forge script or the skeleton script of that name
BARE = re.compile(r"(?<![\w/.<>$-])([a-z][a-z0-9_]*\.(?:py|js|mjs))(?:[ \t]+([a-z][a-z0-9_-]*)(?=[\s`|)]|$))?")
ANY_SCRIPT = re.compile(r"\b([a-z][a-z0-9_]*\.(?:py|mjs)|render\.js)\b")
SKILL_PATH = re.compile(r"`((?:references|engine|schema|evals|skeleton|scripts|picker)/[A-Za-z0-9_./-]*)`")
EXTRA_SCRIPTS = {"scorecard.py"}   # written into every compiled format skill by compile.py, not a file of this skill

_HELP = {}


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def rel(path):
    return os.path.relpath(path, H.REPO)


def doc_files():
    return ([os.path.join(VF, "SKILL.md"), os.path.join(VF, "README.ko.md")]
            + [os.path.join(VF, "references", n + ".md") for n in REFERENCES])


def code_text(text):
    """Fenced code lines and inline code spans, one per line."""
    out, fence = [], False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            fence = not fence
            continue
        if fence:
            out.append(line)
        else:
            out += re.findall(r"`([^`\n]+)`", line)
    return "\n".join(out)


def run(cmd):
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                       timeout=120)
    return p.returncode, p.stdout + p.stderr


def help_of(path, *words):
    key = (path,) + words
    if key not in _HELP:
        if path.endswith(".py"):
            _HELP[key] = run([sys.executable, "-I", "-B", path] + list(words) + ["-h"])
        else:
            _HELP[key] = (0, read(path))   # node scripts: their header comment lists the commands
    return _HELP[key]


def has_subcommand(path, word):
    name = os.path.basename(path)
    if not path.endswith(".py"):
        return re.search(r"node %s %s\b" % (re.escape(name), re.escape(word)), help_of(path)[1]) is not None
    code, text = help_of(path)
    groups = re.findall(r"^\s+\{([a-z0-9][a-z0-9,_\-]*)\}\s*$", text, re.M)
    if any(word in g.split(",") for g in groups):
        return True
    code, text = help_of(path, word)   # a subcommand outside the {a,b} group, e.g. compile.py measurer-hash
    return code == 0 and re.search(r"usage: %s %s\b" % (re.escape(name), re.escape(word)), text) is not None


class FilesTest(unittest.TestCase):
    def test_docs_exist(self):
        missing = [rel(p) for p in doc_files() + [os.path.join(VF, "evals", "evals.json")] if not os.path.isfile(p)]
        self.assertEqual(missing, [], "video-forge docs missing")

    def test_lengths(self):
        self.assertLessEqual(len(read(os.path.join(VF, "SKILL.md")).split("\n")), 400, "SKILL.md: over 400 lines")
        self.assertLessEqual(len(read(os.path.join(VF, "README.ko.md")).split("\n")), 150, "README.ko.md: over 150 lines")
        for n in REFERENCES:
            lines = len(read(os.path.join(VF, "references", n + ".md")).split("\n"))
            self.assertTrue(60 <= lines <= 150, "references/%s.md: %d lines (60-150 expected)" % (n, lines))

    def test_front_matter(self):
        text = read(os.path.join(VF, "SKILL.md"))
        m = re.match(r"---\nname: (.+)\ndescription: (.+)\n---\n", text)
        self.assertIsNotNone(m, "SKILL.md: front matter with name and description")
        self.assertEqual(m.group(1).strip(), "video-forge", "SKILL.md: front matter name")
        desc = m.group(2)
        self.assertTrue(desc.startswith("Use when"), "SKILL.md: the description starts with 'Use when'")
        self.assertLessEqual(len(desc), 1024, "SKILL.md: the description is longer than 1024 characters")
        for word in ("video-measure", "video-edit"):
            self.assertIn(word, desc, "SKILL.md: the description names the boundary with " + word)
        self.assertRegex(desc, r"[가-힣]", "SKILL.md: Korean triggers in the description")

    def test_skill_points_at_every_reference(self):
        text = read(os.path.join(VF, "SKILL.md"))
        on_disk = sorted(n for n in os.listdir(os.path.join(VF, "references")) if n.endswith(".md"))
        missing = [n for n in on_disk if "`references/%s`" % n not in text]
        self.assertEqual(missing, [], "SKILL.md does not point at these references/ files")


class ScriptsTest(unittest.TestCase):
    def mentions(self):
        """(doc, script path or None, subcommand or None, how it was written) of every script a doc names in code."""
        for path in doc_files():
            code = code_text(read(path))
            for m in PREFIXED.finditer(code):
                yield rel(path), [os.path.join(SCRIPTS, m.group(1))], m.group(2), m.group(0)
            for m in BARE.finditer(code):
                cands = [os.path.join(d, m.group(1)) for d in (SCRIPTS, SKELETON_SCRIPTS)
                         if os.path.isfile(os.path.join(d, m.group(1)))]
                if cands:
                    yield rel(path), cands, m.group(2), m.group(0)

    def test_named_scripts_exist(self):
        known = set(os.listdir(SCRIPTS)) | set(os.listdir(SKELETON_SCRIPTS)) | set(os.listdir(VM_SCRIPTS)) | EXTRA_SCRIPTS
        bad = []
        for path in doc_files() + [os.path.join(VF, "evals", "evals.json")]:
            for name in sorted(set(ANY_SCRIPT.findall(read(path)))):
                if name not in known:
                    bad.append("%s: %s" % (rel(path), name))
        for doc, cands, sub, how in self.mentions():
            if not all(os.path.isfile(c) for c in cands[:1]):
                bad.append("%s: %s (no %s)" % (doc, how, rel(cands[0])))
        self.assertEqual(bad, [], "scripts named in the docs that do not exist")

    def test_named_subcommands_are_in_the_help(self):
        bad = []
        for doc, cands, sub, how in self.mentions():
            if sub and os.path.isfile(cands[0]) and not any(has_subcommand(c, sub) for c in cands):
                bad.append("%s: %s" % (doc, how))
        self.assertEqual(sorted(set(bad)), [], "subcommands named in the docs that the script's -h does not show")

    def test_skill_paths_exist(self):
        bad = []
        for path in doc_files():
            for p in SKILL_PATH.findall(read(path)):
                if "<" in p or "*" in p:
                    continue
                if not os.path.exists(os.path.join(VF, p)):
                    bad.append("%s: %s" % (rel(path), p))
        self.assertEqual(bad, [], "skill paths named in the docs that do not exist")


class PrivacyTest(unittest.TestCase):
    def test_no_home_paths_or_mail(self):
        bad = []
        for path in doc_files() + [os.path.join(VF, "evals", "evals.json")]:
            text = read(path)
            bad += ["%s: %s" % (rel(path), x) for x in HOME_RE.findall(text)]
            bad += ["%s: %s" % (rel(path), x) for x in MAIL_RE.findall(text)]
        self.assertEqual(bad, [], "private paths or mail addresses in the docs")


class LockRunnerTest(unittest.TestCase):
    def test_validate_doc_warns_against_a_second_lock_around_validate(self):
        text = read(os.path.join(VF, "references", "validate.md"))
        g4 = text.split("## 4. G4", 1)[1].split("\n## ", 1)[0]
        self.assertIn("--lock-runner", g4)
        self.assertRegex(g4, r"Do not wrap `validate\.py`[^\n]*same lock runner",
                         "references/validate.md G4: say not to wrap validate.py in the lock runner it already calls")


class EvalsTest(unittest.TestCase):
    def test_shape(self):
        d = json.loads(read(os.path.join(VF, "evals", "evals.json")))
        self.assertEqual(d.get("skill_name"), "video-forge", "evals/evals.json: skill_name")
        evals = d.get("evals", [])
        self.assertTrue(4 <= len(evals) <= 6, "evals/evals.json: 4-6 evals, got %d" % len(evals))
        self.assertEqual([e.get("id") for e in evals], list(range(1, len(evals) + 1)), "evals/evals.json: ids 1..n")
        for e in evals:
            for key in ("prompt", "expected_output"):
                self.assertTrue(isinstance(e.get(key), str) and len(e[key]) > 40,
                                "evals/evals.json: eval %s has no %s" % (e.get("id"), key))
            self.assertIsInstance(e.get("files"), list, "evals/evals.json: eval %s files" % e.get("id"))

    def test_named_inputs_exist(self):
        """Inputs the evals name under <skill dir> are real files of the repository."""
        bad = []
        for e in json.loads(read(os.path.join(VF, "evals", "evals.json")))["evals"]:
            for p in re.findall(r"<skill dir>/([A-Za-z0-9_./-]+[A-Za-z0-9_])", e["prompt"]):
                if not os.path.exists(os.path.normpath(os.path.join(VF, p))):
                    bad.append("eval %d: %s" % (e["id"], p))
        self.assertEqual(bad, [], "inputs named by the evals that do not exist")


if __name__ == "__main__":
    unittest.main()
