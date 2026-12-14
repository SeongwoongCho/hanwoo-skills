"""Nothing private or heavy may be tracked: no absolute home paths, no mail addresses, no media files."""
import os
import re
import subprocess
import unittest

from tests import helpers as H

HOME_PATH = re.compile(r"(?<![\w.~-])/(?:home|Users)/[A-Za-z0-9._-]+")
MAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
ALLOWED_MAIL = {"noreply@anthropic.com"}
MEDIA_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".flv",
             ".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus",
             ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff",
             ".srt", ".vtt", ".ass", ".ssa"}
SKIP_CONTENT = {"LICENSE"}


def tracked_files():
    p = subprocess.run(["git", "-C", H.REPO, "ls-files", "-z"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        raise unittest.SkipTest("not a git checkout")
    return [f for f in p.stdout.decode("utf-8").split("\0") if f]


def find_home_paths(text):
    return HOME_PATH.findall(text)


def find_mails(text):
    return [m for m in MAIL.findall(text) if m.lower() not in ALLOWED_MAIL]


class Scanners(unittest.TestCase):
    def test_home_path_pattern(self):
        bad = "/" + "home" + "/alice/x.py and /" + "Users" + "/bob"
        self.assertEqual(len(find_home_paths(bad)), 2)
        self.assertEqual(find_home_paths("~/.claude/skills $HOME/x https://example.com/home/page"), [])

    def test_mail_pattern(self):
        self.assertEqual(find_mails("a" + "@" + "example.org, noreply@anthropic.com"), ["a" + "@" + "example.org"])
        self.assertEqual(find_mails("color=red@0.28:t=fill  @unittest.skip  pkg@1.2.3"), [])


class MediaList(unittest.TestCase):
    def test_source_code_extensions_are_not_media(self):
        self.assertFalse({".ts", ".mts", ".tsx"} & MEDIA_EXT)


class TrackedFiles(unittest.TestCase):
    def test_no_media_files(self):
        bad = [f for f in tracked_files() if os.path.splitext(f)[1].lower() in MEDIA_EXT]
        self.assertEqual(bad, [], "media files are tracked (tests must build their own with ffmpeg)")

    def test_no_home_paths_and_no_mail_addresses(self):
        problems = []
        for rel in tracked_files():
            if rel in SKIP_CONTENT:
                continue
            path = os.path.join(H.REPO, rel)
            if not os.path.isfile(path):
                continue                      # removed in the work tree but not committed yet
            with open(path, encoding="utf-8", errors="replace") as f:
                for n, line in enumerate(f, 1):
                    for hit in find_home_paths(line):
                        problems.append("%s:%d absolute home path %s" % (rel, n, hit))
                    for hit in find_mails(line):
                        problems.append("%s:%d mail address %s" % (rel, n, hit))
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
