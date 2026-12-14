import os
import re
import shutil
import unittest

from tests import helpers as H


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def tree(root):
    out = []
    for base, dirs, files in os.walk(root):
        dirs.sort()
        for name in sorted(files):
            p = os.path.join(base, name)
            with open(p, "rb") as f:
                out.append((os.path.relpath(p, root), f.read()))
    return out


class InstallSkills(unittest.TestCase):
    def setUp(self):
        # A throw-away repository layout: the script finds skills/ next to its own tools/ folder.
        self.root = H.tmp(self)
        os.makedirs(os.path.join(self.root, "tools"))
        self.script = os.path.join(self.root, "tools", "install-skills.sh")
        shutil.copy(os.path.join(H.REPO, "tools", "install-skills.sh"), self.script)
        write(os.path.join(self.root, "skills", "alpha", "SKILL.md"), "alpha v2\n")
        write(os.path.join(self.root, "skills", "alpha", "scripts", "a.py"), "print('a')\n")
        write(os.path.join(self.root, "skills", "alpha", "scripts", "__pycache__", "a.cpython-313.pyc"), "junk")
        write(os.path.join(self.root, "skills", "beta", "SKILL.md"), "beta\n")
        self.target = os.path.join(H.tmp(self), "skills-home")

    def run_install(self, *args, ok=True, env=None):
        return H._run(["bash", self.script] + list(args), ok, 120, None, env)

    def test_copies_every_skill_without_pycache(self):
        p = self.run_install("--target", self.target)
        self.assertIn("installed  alpha", p.stdout)
        self.assertIn("installed  beta", p.stdout)
        names = [rel for rel, _ in tree(self.target)]
        self.assertEqual(names, ["alpha/SKILL.md", "alpha/scripts/a.py", "beta/SKILL.md"])

    def test_existing_install_is_kept_in_trash(self):
        write(os.path.join(self.target, "alpha", "SKILL.md"), "alpha v1\n")
        write(os.path.join(self.target, "alpha", "old-only.txt"), "keep me\n")
        self.run_install("--target", self.target, "alpha")
        with open(os.path.join(self.target, "alpha", "SKILL.md"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "alpha v2\n")
        self.assertFalse(os.path.exists(os.path.join(self.target, "alpha", "old-only.txt")))
        self.assertFalse(os.path.exists(os.path.join(self.target, "beta")))
        saved = os.listdir(os.path.join(self.target, ".trash"))
        self.assertEqual(len(saved), 1)
        self.assertRegex(saved[0], r"^alpha-\d{8}-\d{6}$")
        kept = dict(tree(os.path.join(self.target, ".trash", saved[0])))
        self.assertEqual(kept, {"SKILL.md": b"alpha v1\n", "old-only.txt": b"keep me\n"})

    def test_two_installs_in_a_row_keep_both_copies(self):
        write(os.path.join(self.target, "alpha", "SKILL.md"), "alpha v1\n")
        self.run_install("--target", self.target, "alpha")
        self.run_install("--target", self.target, "alpha")
        saved = sorted(os.listdir(os.path.join(self.target, ".trash")))
        self.assertEqual(len(saved), 2)
        for name in saved:
            self.assertTrue(re.match(r"^alpha-\d{8}-\d{6}(-\d+)?$", name), name)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root can read everything")
    def test_failed_copy_leaves_old_install_and_no_leftovers(self):
        write(os.path.join(self.target, "alpha", "SKILL.md"), "alpha v1\n")
        locked = os.path.join(self.root, "skills", "alpha", "scripts", "a.py")
        os.chmod(locked, 0)
        self.addCleanup(os.chmod, locked, 0o644)
        p = self.run_install("--target", self.target, "alpha", ok=False)
        self.assertEqual(p.returncode, 1)
        with open(os.path.join(self.target, "alpha", "SKILL.md"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "alpha v1\n")
        self.assertEqual(sorted(os.listdir(self.target)), ["alpha"])
        self.assertIn("error:", p.stderr)

    def test_dry_run_changes_nothing(self):
        write(os.path.join(self.target, "alpha", "SKILL.md"), "alpha v1\n")
        before = tree(self.target)
        p = self.run_install("--target", self.target, "--dry-run")
        self.assertEqual(tree(self.target), before)
        self.assertIn("would move", p.stdout)
        self.assertIn("would copy", p.stdout)
        self.assertNotIn("installed", p.stdout)

    def test_unknown_name_is_an_error(self):
        p = self.run_install("--target", self.target, "nope", ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("error: no such skill", p.stderr)
        self.assertFalse(os.path.exists(self.target))

    def test_default_target_comes_from_the_environment(self):
        self.run_install("beta", env={"CLAUDE_SKILLS_DIR": self.target})
        self.assertTrue(os.path.isfile(os.path.join(self.target, "beta", "SKILL.md")))


if __name__ == "__main__":
    unittest.main()
