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
        self.backups = os.path.join(H.tmp(self), "backups")

    def run_install(self, *args, ok=True, env=None):
        args = list(args)
        if "--backups" not in args:
            args = ["--backups", self.backups] + args
        return H._run(["bash", self.script] + args, ok, 120, None, env)

    def stub_bin(self, name, body):
        d = H.tmp(self)
        path = os.path.join(d, name)
        write(path, "#!/bin/bash\n" + body)
        os.chmod(path, 0o755)
        real = shutil.which(name)
        return {"PATH": d + os.pathsep + os.environ["PATH"], "REAL": real}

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
        self.assertFalse(os.path.exists(os.path.join(self.target, ".trash")))
        saved = os.listdir(self.backups)
        self.assertEqual(len(saved), 1)
        self.assertRegex(saved[0], r"^alpha-\d{8}-\d{6}$")
        kept = dict(tree(os.path.join(self.backups, saved[0])))
        self.assertEqual(kept, {"SKILL.md": b"alpha v1\n", "old-only.txt": b"keep me\n"})

    def test_two_installs_in_a_row_keep_both_copies(self):
        write(os.path.join(self.target, "alpha", "SKILL.md"), "alpha v1\n")
        self.run_install("--target", self.target, "alpha")
        self.run_install("--target", self.target, "alpha")
        saved = sorted(os.listdir(self.backups))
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
        self.assertFalse(os.path.exists(self.backups))

    def test_moved_line_names_the_backup_folder(self):
        write(os.path.join(self.target, "alpha", "SKILL.md"), "alpha v1\n")
        p = self.run_install("--target", self.target, "alpha")
        saved = os.listdir(self.backups)[0]
        self.assertIn("moved  %s -> %s" % (os.path.join(self.target, "alpha"), os.path.join(self.backups, saved)),
                      p.stdout)

    def test_default_backup_folder_is_the_repo_backups_folder(self):
        write(os.path.join(self.target, "alpha", "SKILL.md"), "alpha v1\n")
        p = H._run(["bash", self.script, "--target", self.target, "--dry-run", "alpha"], True, 120)
        expected = os.path.join(self.root, ".backups")
        self.assertRegex(p.stdout, r"would move .* -> " + re.escape(expected) + r"/alpha-\d{8}-\d{6}")
        self.assertFalse(os.path.exists(expected))
        self.assertIn("--backups", H._run(["bash", self.script, "--help"], True, 120).stdout)

    def test_diff_mismatch_leaves_old_install_untouched(self):
        write(os.path.join(self.target, "alpha", "SKILL.md"), "alpha v1\n")
        env = self.stub_bin("diff", "exit 1\n")
        p = self.run_install("--target", self.target, "alpha", ok=False, env=env)
        self.assertEqual(p.returncode, 1)
        self.assertIn("error:", p.stderr)
        self.assertEqual(sorted(os.listdir(self.target)), ["alpha"])
        self.assertFalse(os.path.exists(self.backups))

    def test_failed_final_move_puts_the_old_install_back(self):
        write(os.path.join(self.target, "alpha", "SKILL.md"), "alpha v1\n")
        env = self.stub_bin("mv", 'case "$1" in *.staging-*) exit 1;; esac\nexec "$REAL" "$@"\n')
        p = self.run_install("--target", self.target, "alpha", ok=False, env=env)
        self.assertEqual(p.returncode, 1)
        self.assertIn("error:", p.stderr)
        self.assertEqual(dict(tree(self.target)), {"alpha/SKILL.md": b"alpha v1\n"})

    def test_unusable_backup_folder_is_a_clean_error(self):
        write(os.path.join(self.target, "alpha", "SKILL.md"), "alpha v1\n")
        blocker = os.path.join(H.tmp(self), "file")
        write(blocker, "x")
        p = self.run_install("--target", self.target, "--backups", blocker, "alpha", ok=False)
        self.assertEqual(p.returncode, 1)
        self.assertTrue(p.stderr.startswith("error: "), p.stderr)
        self.assertEqual(dict(tree(self.target)), {"alpha/SKILL.md": b"alpha v1\n"})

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
