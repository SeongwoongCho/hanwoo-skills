"""Every `uv run` in the skill's scripts and the repository's tools carries --no-project, so measuring a video never
makes uv sync (and write .venv / uv.lock into) a project folder the caller happens to be in."""
import os
import unittest

from tests import helpers as H


def files():
    for top in (os.path.join(H.REPO, "skills"), os.path.join(H.REPO, "tools")):
        for root, dirs, names in os.walk(top):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for n in names:
                if n.endswith((".py", ".sh")):
                    yield os.path.join(root, n)


class NoProjectTest(unittest.TestCase):
    def test_every_uv_run_has_no_project(self):
        seen = 0
        for path in files():
            with open(path, encoding="utf-8") as f:
                lines = f.read().replace("\\\n", " ").splitlines()   # a backslash continues the command
                for i, line in enumerate(lines, 1):
                    if "uv run" in line or '"uv", "run"' in line or '[uv, "run"' in line:
                        seen += 1
                        self.assertIn("--no-project", line, "%s:%d: %s" % (os.path.relpath(path, H.REPO), i, line.strip()))
        self.assertGreater(seen, 10)             # the scan found the places it is meant to guard


if __name__ == "__main__":
    unittest.main()
