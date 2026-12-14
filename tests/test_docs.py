"""Docs of the video-measure skill, and the pointers to it from the other skills (plan tasks 20-22)."""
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
