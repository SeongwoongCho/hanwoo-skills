"""refs.py fetch / list. Nothing is downloaded: a synthetic video for the local path, --dry-run for the
URL path, a made-up .jsonl for the list path (plan Task 17)."""
import json
import os
import unittest
import wave

from tests import helpers as H

URL = "https://www.youtube.com/watch?v=AbCdEfGhIjK"


class FetchTest(unittest.TestCase):
    def video(self, audio="sine=f=440:r=44100"):
        path = os.path.join(H.tmp(self), "clip one.mp4")
        H.lavfi_video(path, "testsrc2=s=270x480:r=30", 2, fps=30, audio=audio)
        return path

    def test_local_file_becomes_a_reference_folder(self):
        src, out = self.video(), H.tmp(self)
        info = H.run_json("refs.py", "fetch", src, "--out", out, "--id", "ref1")
        d = os.path.join(out, "ref1")
        self.assertEqual(sorted(os.listdir(d)), ["audio.16k.wav", "info.json", "source.mp4"])
        self.assertFalse(os.path.islink(os.path.join(d, "source.mp4")))
        self.assertEqual(os.path.getsize(os.path.join(d, "source.mp4")), os.path.getsize(src))
        with wave.open(os.path.join(d, "audio.16k.wav")) as w:
            self.assertEqual((w.getframerate(), w.getnchannels(), w.getsampwidth()), (16000, 1, 2))
            self.assertAlmostEqual(w.getnframes() / 16000.0, 2.0, delta=0.15)
        self.assertEqual(info, H.read_json(os.path.join(d, "info.json")))
        self.assertEqual(info["measurer"]["name"], "video-measure")
        self.assertEqual((info["id"], info["origin"], info["source"], info["audio"], info["linked"], info["original_name"]),
                         ("ref1", "local", "source.mp4", "audio.16k.wav", False, "clip one.mp4"))
        self.assertEqual(sorted(info["probe"]), ["duration", "fps", "has_audio", "height", "width"])   # no path
        self.assertEqual((info["probe"]["width"], info["probe"]["height"], info["probe"]["has_audio"]), (270, 480, True))
        self.assertAlmostEqual(info["probe"]["duration"], 2.0, delta=0.15)

    def test_folder_that_is_not_empty_is_refused(self):
        src, out = self.video(), H.tmp(self)
        H.run_script("refs.py", "fetch", src, "--out", out, "--id", "ref1")
        p = H.run_script("refs.py", "fetch", src, "--out", out, "--id", "ref1", ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("is not empty", p.stderr)
        p = H.run_script("refs.py", "fetch", URL, "--out", out, "--id", "ref1", "--dry-run", ok=False)
        self.assertEqual(p.returncode, 2)                      # the check comes before any download
        os.makedirs(os.path.join(out, "ref2"))                 # an empty folder is fine
        H.run_script("refs.py", "fetch", src, "--out", out, "--id", "ref2")
        self.assertTrue(os.path.isfile(os.path.join(out, "ref2", "info.json")))

    def test_link_and_default_id_and_no_audio(self):
        src, out = self.video(audio=None), H.tmp(self)
        p = H.run_script("refs.py", "fetch", src, "--out", out, "--link")
        d = os.path.join(out, "clip-one")                      # id from the file name, made safe
        self.assertTrue(os.path.islink(os.path.join(d, "source.mp4")))
        self.assertEqual(sorted(os.listdir(d)), ["info.json", "source.mp4"])
        info = H.read_json(os.path.join(d, "info.json"))
        self.assertEqual((info["linked"], info["audio"], info["probe"]["has_audio"]), (True, None, False))
        self.assertIn("no audio stream", p.stdout)

    def test_local_dry_run_writes_nothing(self):
        src, out = self.video(audio=None), H.tmp(self)
        p = H.run_script("refs.py", "fetch", src, "--out", out, "--id", "x", "--dry-run")
        self.assertIn("copy", p.stdout)
        self.assertEqual(os.listdir(out), [])

    def test_url_dry_run_shows_the_yt_dlp_command(self):
        out = H.tmp(self)
        plan = H.run_json("refs.py", "fetch", URL, "--out", out, "--dry-run")
        cmd = plan["command"]
        self.assertEqual(cmd[:7], ["uv", "run", "-q", "--no-project", "--with", "yt-dlp", "yt-dlp"])
        self.assertEqual((plan["dry_run"], plan["id"], plan["dest"]), (True, "AbCdEfGhIjK", os.path.join(out, "AbCdEfGhIjK")))
        fmt = cmd[cmd.index("-f") + 1]
        self.assertEqual(fmt, "bv*[height<=1080]+ba[language^=ko]/bv*[height<=1080]+ba/b[height<=1080]/b")
        for flag in ("--no-playlist", "--write-subs", "--write-auto-subs", "--write-info-json"):
            self.assertIn(flag, cmd)
        self.assertEqual(cmd[cmd.index("--sub-langs") + 1], "ko")
        self.assertEqual(cmd[cmd.index("-o") + 1], os.path.join(out, "AbCdEfGhIjK", "source.%(ext)s"))
        self.assertEqual(cmd[-2:], ["--", URL])
        self.assertEqual(os.listdir(out), [])                  # dry run: no folder, no download
        text = H.run_script("refs.py", "fetch", URL, "--out", out, "--id", "r", "--audio-lang", "en",
                            "--max-height", "720", "--dry-run").stdout
        self.assertTrue(text.startswith("uv run -q --no-project --with yt-dlp yt-dlp "), text)
        self.assertIn("height<=720", text)
        self.assertIn("language^=en", text)
        self.assertIn("--sub-langs en", text)

    def test_bad_arguments(self):
        out = H.tmp(self)
        p = H.run_script("refs.py", "fetch", os.path.join(out, "nope.mp4"), "--out", out, ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertTrue(p.stderr.startswith("error: no such file"), p.stderr)
        p = H.run_script("refs.py", "fetch", URL, "--out", out, "--audio-lang", "ko]+x", "--dry-run", ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("--audio-lang", p.stderr)


SAVED = [
    {"id": "aaa111", "title": "Test short one", "duration": None, "view_count": 5000,
     "url": "https://www.youtube.com/shorts/aaa111"},
    {"id": "bbb222", "title": "Test short two", "duration": 45, "view_count": 120000, "upload_date": "20260101",
     "url": "https://www.youtube.com/watch?v=bbb222"},
    {"id": "ccc333", "title": "Exactly three minutes", "duration": 180.0, "view_count": 900},
    {"id": "ddd444", "title": "Just over\tthree minutes", "duration": 181, "view_count": 70000, "timestamp": 1767225600,
     "webpage_url": "https://www.youtube.com/watch?v=ddd444"},
    {"id": "eee555", "title": "Long talk", "duration": 1260, "view_count": None,
     "url": "https://www.youtube.com/watch?v=eee555"},
]


class ListTest(unittest.TestCase):
    def saved(self):
        path = os.path.join(H.tmp(self), "channel.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            for k, e in enumerate(SAVED):
                f.write(json.dumps(e, ensure_ascii=False) + ("\tmanual=NONE" if k == 1 else "") + "\n")
            f.write("\nnot json at all\n")
        return path

    def test_saved_list_gets_kinds(self):
        d = H.run_json("refs.py", "list", self.saved())
        self.assertEqual(sorted(d), ["count", "items", "measurer", "source", "summary"])
        self.assertEqual(d["measurer"]["name"], "video-measure")
        self.assertEqual((d["source"], d["count"], d["summary"]), ("channel.jsonl", 5, {"short": 3, "long": 2}))
        rows = d["items"]
        self.assertIsInstance(rows, list)
        self.assertEqual([sorted(r) for r in rows], [["duration", "id", "kind", "title", "upload_date", "url", "view_count"]] * 5)
        self.assertEqual([r["id"] for r in rows], ["aaa111", "bbb222", "ccc333", "ddd444", "eee555"])
        self.assertEqual([r["kind"] for r in rows], ["short", "short", "short", "long", "long"])
        self.assertEqual([r["duration"] for r in rows], [None, 45.0, 180.0, 181.0, 1260.0])
        self.assertEqual([r["upload_date"] for r in rows], [None, "20260101", None, "20260101", None])
        self.assertEqual(rows[2]["url"], None)
        self.assertEqual(rows[3]["url"], "https://www.youtube.com/watch?v=ddd444")
        self.assertEqual(rows[4]["view_count"], None)

    def test_summary_tsv_out_and_limit(self):
        src, t = self.saved(), H.tmp(self)
        out, tsv = os.path.join(t, "list.json"), os.path.join(t, "list.tsv")
        p = H.run_script("refs.py", "list", src)
        self.assertIn("list: 5 entries", p.stdout)
        self.assertIn("short 3, duration median 112 s (45-180), 1 without a duration, views median 5000 (max 120000)", p.stdout)
        self.assertIn("long  2, duration median 720 s (181-1260), views median 70000 (max 70000)", p.stdout)
        self.assertIn("skipped 1 lines", p.stdout)
        H.run_script("refs.py", "list", src, "-o", out, "--tsv", tsv)
        saved = H.read_json(out)
        self.assertEqual(saved, H.run_json("refs.py", "list", src))               # -o and --json: the same object
        self.assertEqual([r["kind"] for r in saved["items"]], ["short", "short", "short", "long", "long"])
        with open(tsv, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertEqual(lines[0], "id\ttitle\tduration\tview_count\tupload_date\turl\tkind")
        self.assertEqual(len(lines), 6)
        self.assertTrue(all(len(ln.split("\t")) == 7 for ln in lines), lines)   # the tab inside a title is flattened
        self.assertEqual(lines[4].split("\t")[1], "Just over three minutes")
        few = H.run_json("refs.py", "list", src, "--limit", "2")
        self.assertEqual([r["id"] for r in few["items"]], ["aaa111", "bbb222"])
        self.assertEqual((few["count"], few["summary"]), (2, {"short": 2, "long": 0}))

    def test_url_dry_run_shows_the_metadata_command(self):
        url = "https://www.youtube.com/@some-channel/shorts"
        plan = H.run_json("refs.py", "list", url, "--limit", "30", "--dry-run")
        self.assertEqual(plan["command"], ["uv", "run", "-q", "--no-project", "--with", "yt-dlp", "yt-dlp", "--flat-playlist",
                                           "--dump-json", "--no-warnings", "--playlist-items", ":30", "--", url])
        text = H.run_script("refs.py", "list", url, "--dry-run").stdout.strip()
        self.assertEqual(text, "uv run -q --no-project --with yt-dlp yt-dlp --flat-playlist --dump-json --no-warnings -- " + url)

    def test_bad_arguments(self):
        t = H.tmp(self)
        p = H.run_script("refs.py", "list", os.path.join(t, "nope.jsonl"), ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertTrue(p.stderr.startswith("error: no such file"), p.stderr)
        empty = os.path.join(t, "empty.jsonl")
        open(empty, "w").close()
        p = H.run_script("refs.py", "list", empty, ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("no entries", p.stderr)
        self.assertFalse(os.path.exists(os.path.join(H.SCRIPTS, "__pycache__")))


class SafetyTest(unittest.TestCase):
    """Extra checks beyond the plan: odd names, no half-made folders, nothing overwritten silently."""

    def video(self, name, audio="sine=f=440:r=44100"):
        path = os.path.join(H.tmp(self), name)
        H.lavfi_video(path, "testsrc2=s=270x480:r=30", 1, fps=30, audio=audio)
        return path

    def test_odd_file_names_stay_inside_the_folder(self):
        out = H.tmp(self)
        for k, name in enumerate(["한글 \"따옴표\" 'q'.MP4", "..x.mp4"]):
            src = self.video(name)
            info = H.run_json("refs.py", "fetch", src, "--out", out, "--id", "../../escape %d" % k)
            self.assertEqual(info["original_name"], name)
            self.assertNotIn("..", info["id"])
            d = os.path.join(out, info["id"])
            self.assertEqual(sorted(os.listdir(d)), ["audio.16k.wav", "info.json", "source.mp4"])
        self.assertEqual(len(os.listdir(out)), 2)                       # nothing left beside them, no .partial

    def test_failure_leaves_no_folder(self):
        out, bad = H.tmp(self), os.path.join(H.tmp(self), "not-a-video.mp4")
        with open(bad, "w") as f:
            f.write("this is text")
        p = H.run_script("refs.py", "fetch", bad, "--out", out, "--id", "r", ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertNotIn("Traceback", p.stderr)
        self.assertEqual(os.listdir(out), [])

    def test_out_is_a_file(self):
        src = self.video("a.mp4")
        p = H.run_script("refs.py", "fetch", src, "--out", src, ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertNotIn("Traceback", p.stderr)

    def test_percent_in_out_is_escaped_for_yt_dlp(self):
        out = os.path.join(H.tmp(self), "50%(x)s")
        plan = H.run_json("refs.py", "fetch", URL, "--out", out, "--dry-run")
        cmd = plan["command"]
        self.assertEqual(cmd[cmd.index("-o") + 1], os.path.join(out.replace("%", "%%"), "AbCdEfGhIjK", "source.%(ext)s"))

    def test_list_does_not_overwrite_outputs(self):
        t = H.tmp(self)
        src = os.path.join(t, "c.jsonl")
        with open(src, "w") as f:
            f.write(json.dumps({"id": "a1", "title": "t", "duration": 5}) + "\n")
        for flag in ("-o", "--tsv"):
            target = os.path.join(t, "keep.txt")
            with open(target, "w") as f:
                f.write("mine")
            p = H.run_script("refs.py", "list", src, flag, target, ok=False)
            self.assertEqual(p.returncode, 2)
            self.assertIn("already exists", p.stderr)
            with open(target) as f:
                self.assertEqual(f.read(), "mine")
        H.run_script("refs.py", "list", src, "-o", os.path.join(t, "sub", "new.json"))
        self.assertTrue(os.path.isfile(os.path.join(t, "sub", "new.json")))


FAKE_UV = r'''#!/bin/bash
# fake "uv run -q --no-project --with yt-dlp yt-dlp ...": no network. FAKEMODE picks what it does.
out=""; while [ $# -gt 0 ]; do [ "$1" = "-o" ] && out="$2"; shift; done
d="${out%/*}"
case "$FAKEMODE" in
 partial) echo '{}' > "$d/source.info.json"; echo x > "$d/source.f1.mp4.part"; exit 1;;
 good) ffmpeg -v error -y -f lavfi -i testsrc2=s=64x64:r=10 -t 1 -pix_fmt yuv420p "$d/source.mp4"; echo '{}' > "$d/source.info.json"; exit 0;;
 listpart) echo '{"id":"a","duration":10}'; echo "ERROR: rate limited" >&2; exit 1;;
esac
exit 3
'''


def fake_env(testcase, mode):
    """An environment whose PATH starts with a folder that holds the fake uv."""
    bindir = H.tmp(testcase)
    path = os.path.join(bindir, "uv")
    with open(path, "w") as f:
        f.write(FAKE_UV)
    os.chmod(path, 0o755)
    env = dict(os.environ)
    env["PATH"] = bindir + os.pathsep + env.get("PATH", "")
    env["FAKEMODE"] = mode
    return env


def load_refs():
    import importlib.util
    import sys
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("refs_under_test", os.path.join(H.SCRIPTS, "refs.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class RobustnessTest(unittest.TestCase):
    def test_failed_download_leaves_nothing_and_can_be_retried(self):
        out = H.tmp(self)
        p = H.run_script("refs.py", "fetch", URL, "--out", out, "--id", "r", ok=False, env=fake_env(self, "partial"))
        self.assertEqual(p.returncode, 2)
        self.assertNotIn("Traceback", p.stderr)
        self.assertEqual(os.listdir(out), [])
        H.run_script("refs.py", "fetch", URL, "--out", out, "--id", "r", env=fake_env(self, "good"))
        self.assertEqual(sorted(os.listdir(out)), ["r"])
        info = H.read_json(os.path.join(out, "r", "info.json"))
        self.assertEqual((info["origin"], info["source"], info["url"]), ("url", "source.mp4", URL))
        self.assertTrue(os.path.isfile(os.path.join(out, "r", "source.info.json")))

    def test_timeout_kills_the_whole_downloader(self):
        refs = load_refs()
        t = H.tmp(self)
        pidfile, tool = os.path.join(t, "pid"), os.path.join(t, "tool.sh")
        with open(tool, "w") as f:
            f.write("#!/bin/bash\nsleep 300 &\necho $! > '%s'\nwait\n" % pidfile)
        os.chmod(tool, 0o755)
        with self.assertRaises(SystemExit) as cm:
            refs.run_ytdlp([tool], 3)          # time for a slow machine to start bash and write the pid file
        self.assertEqual(cm.exception.code, 2)
        with open(pidfile) as f:
            pid = int(f.read())
        import time
        for _ in range(50):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(0.1)
        os.kill(pid, 9)
        self.fail("the child of the downloader survived the timeout")

    @unittest.skipIf(os.geteuid() == 0, "root can write anywhere")
    def test_unwritable_out_is_a_clean_error(self):
        src = os.path.join(H.tmp(self), "a.mp4")
        H.lavfi_video(src, "testsrc2=s=64x64:r=10", 1, fps=10)
        locked = H.tmp(self)
        os.chmod(locked, 0o555)
        self.addCleanup(os.chmod, locked, 0o755)
        for args in (["fetch", src, "--out", locked], ["fetch", URL, "--out", locked]):
            p = H.run_script("refs.py", *args, ok=False)
            self.assertEqual(p.returncode, 2, args)
            self.assertNotIn("Traceback", p.stderr)
        jl = os.path.join(H.tmp(self), "c.jsonl")
        with open(jl, "w") as f:
            f.write('{"id": "a"}\n')
        p = H.run_script("refs.py", "list", jl, "-o", os.path.join(locked, "x.json"), ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertNotIn("Traceback", p.stderr)

    def test_list_reads_bytes_line_by_line(self):
        t = H.tmp(self)
        path = os.path.join(t, "mixed.jsonl")
        with open(path, "wb") as f:
            f.write(b'\xff\xfe not utf-8\n{"id": "ok1", "title": "caf\xc3\xa9", "duration": 5}\n')
        d = H.run_json("refs.py", "list", path)
        self.assertEqual([r["id"] for r in d["items"]], ["ok1"])
        self.assertIn("skipped 1", H.run_script("refs.py", "list", path).stdout)
        only = os.path.join(t, "only.jsonl")
        with open(only, "wb") as f:
            f.write(b"\xff\xfe\n\x80\n")
        p = H.run_script("refs.py", "list", only, ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertNotIn("Traceback", p.stderr)

    def test_a_still_picture_is_not_a_reference(self):
        t = H.tmp(self)
        png = os.path.join(t, "still.png")
        H.ff("-f", "lavfi", "-i", "testsrc2=s=64x64", "-frames:v", "1", png)
        out = os.path.join(t, "out")
        p = H.run_script("refs.py", "fetch", png, "--out", out, ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("not a video or sound", p.stderr)
        self.assertFalse(os.path.exists(os.path.join(out, "still")))
        wav = os.path.join(t, "tone.wav")
        H.ff("-f", "lavfi", "-i", "sine=f=440:d=1", wav)
        info = H.run_json("refs.py", "fetch", wav, "--out", out)
        self.assertEqual((info["probe"]["width"], info["audio"]), (None, "audio.16k.wav"))

    def test_non_finite_durations_become_null(self):
        path = os.path.join(H.tmp(self), "odd.jsonl")
        with open(path, "w") as f:
            f.write('{"id": "n", "duration": NaN}\n{"id": "i", "duration": Infinity}\n{"id": "o", "duration": 9}\n')
        p = H.run_script("refs.py", "list", path, "--json")

        def refuse(x):
            raise AssertionError("not valid JSON: " + x)
        d = json.loads(p.stdout, parse_constant=refuse)
        self.assertEqual([r["duration"] for r in d["items"]], [None, None, 9.0])
        self.assertNotIn("nan", H.run_script("refs.py", "list", path).stdout.replace(path, "").lower())

    def test_empty_id_is_refused(self):
        src = os.path.join(H.tmp(self), "a.mp4")
        H.lavfi_video(src, "testsrc2=s=64x64:r=10", 1, fps=10)
        p = H.run_script("refs.py", "fetch", src, "--out", H.tmp(self), "--id", "", ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("--id", p.stderr)

    def test_partial_list_from_yt_dlp_is_reported(self):
        p = H.run_script("refs.py", "list", "https://www.youtube.com/@x/shorts", "--json", env=fake_env(self, "listpart"))
        d = json.loads(p.stdout)
        self.assertEqual(d["count"], 1)
        self.assertEqual(len(d["warnings"]), 1)
        self.assertIn("exit 1", d["warnings"][0])
        self.assertIn("warning", p.stderr)
