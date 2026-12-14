"""Every `uv run` in the skills' scripts and documents, the repository's tools and README carries --no-project, so measuring a video never
makes uv sync (and write .venv / uv.lock into) a project folder the caller happens to be in."""
import os
import unittest

from tests import helpers as H


def files():
    """Scripts, and the documents whose run lines a reader copies (sagungi-short's included)."""
    yield os.path.join(H.REPO, "README.md")
    for top in (os.path.join(H.REPO, "skills"), os.path.join(H.REPO, "tools")):
        for root, dirs, names in os.walk(top):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for n in names:
                if n.endswith((".py", ".sh", ".md")):
                    yield os.path.join(root, n)


def commands(text):
    """(line number, command) per command: backslash-continued lines are joined onto the line the command
    starts on, so a failure names that line."""
    out, start, parts = [], None, []
    for i, line in enumerate(text.splitlines(), 1):
        if start is None:
            start = i
        if line.endswith("\\"):
            parts.append(line[:-1])
            continue
        out.append((start, " ".join(parts + [line])))
        start, parts = None, []
    if parts:
        out.append((start, " ".join(parts)))
    return out


class NoProjectTest(unittest.TestCase):
    def test_every_uv_run_has_no_project(self):
        seen = 0
        for path in files():
            with open(path, encoding="utf-8") as f:
                for i, line in commands(f.read()):
                    if "uv run" in line or '"uv", "run"' in line or '[uv, "run"' in line:
                        seen += 1
                        self.assertIn("--no-project", line, "%s:%d: %s" % (os.path.relpath(path, H.REPO), i, line.strip()))
        self.assertGreater(seen, 10)             # the scan found the places it is meant to guard

    def test_a_failure_names_the_line_where_a_continued_command_starts(self):
        text = "a\nuv run \\\n  --with x \\\n  --no-project y\nb\n"
        self.assertEqual(commands(text), [(1, "a"), (2, "uv run    --with x    --no-project y"), (5, "b")])

    def test_documents_are_read_too(self):
        got = [os.path.relpath(p, H.REPO) for p in files()]
        self.assertIn("README.md", got)
        self.assertIn(os.path.join("skills", "sagungi-short", "SKILL.md"), got)


if __name__ == "__main__":
    unittest.main()
