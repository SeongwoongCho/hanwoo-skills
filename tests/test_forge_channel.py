"""video-forge channel.py: list -> split -> propose -> confirm -> group on a made-up saved list.
Nothing is downloaded; the URL path runs through a stand-in refs.py (VIDEO_FORGE_REFS_PY)."""
import json
import os
import subprocess
import sys
import unittest

from tests import helpers as H

VF = os.path.join(H.REPO, "skills", "video-forge")
CHANNEL = os.path.join(VF, "scripts", "channel.py")
QUESTIONS = os.path.join(VF, "scripts", "questions.py")
SAVED = os.path.join(H.REPO, "tests", "fixtures", "forge_channel", "channel.jsonl")


def ch(*args, ok=True, env=None):
    full = dict(os.environ, **env) if env else None
    p = subprocess.run([sys.executable, "-I", CHANNEL] + [str(a) for a in args], stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=300, env=full)
    if ok and p.returncode != 0:
        raise AssertionError("exit %d: %s\n%s" % (p.returncode, " ".join(map(str, args)), p.stderr[-2000:]))
    return p


def chj(*args, **kw):
    return json.loads(ch(*args, "--json", **kw).stdout)


def qs(*args):
    p = subprocess.run([sys.executable, "-I", QUESTIONS] + [str(a) for a in args], stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise AssertionError("questions.py exit %d: %s" % (p.returncode, p.stderr[-2000:]))
    return p


# a stand-in refs.py: logs each call, lists a made-up /shorts tab or /videos tab (flat: no duration, views or date)
FAKE_REFS = """import json, sys
with open(%(log)r, 'a') as f:
    f.write(json.dumps(sys.argv[1:]) + '\\n')
url = sys.argv[2]
def item(i, kind, watch):
    return {'id': i, 'title': 'made-up ' + i, 'duration': None, 'view_count': None, 'upload_date': None,
            'url': ('https://www.youtube.com/watch?v=' if watch else 'https://www.youtube.com/shorts/') + i,
            'kind': kind}
if url.endswith('/shorts'):
    items = [item('fakeT01', 'short', False), item('fakeT02', 'short', False), item('fakeT03', 'short', False)]
elif url.endswith('/videos'):
    items = [item('fakeV01', 'long', True), item('fakeT02', 'long', True), item('fakeV02', 'long', True)]
else:
    items = [item('fakeX01', 'long', True)]
print(json.dumps({'source': url, 'count': len(items), 'items': items}))
"""

# a stand-in yt-dlp: logs its arguments, prints one video's metadata (with fields channel.py must not keep)
FAKE_YTDLP = """#!%(py)s -I
import json, sys
with open(%(log)r, 'a') as f:
    f.write(json.dumps(sys.argv[1:]) + '\\n')
vid = sys.argv[-1].rsplit('/', 1)[-1].split('=')[-1]
meta = {'fakeT01': (40.0, 900), 'fakeT02': (55.0, 50000), 'fakeT03': (70.0, 7000), 'fakeV01': (120.0, 3000),
        'fakeV02': (800.0, 400)}
if vid not in meta:
    sys.exit(1)
d, v = meta[vid]
print(json.dumps({'id': vid, 'title': 'made-up ' + vid, 'duration': d, 'view_count': v,
                  'upload_date': '202612%%02d' %% (int(v) %% 28 + 1), 'channel': 'Invented Channel',
                  'uploader': 'Invented Channel', 'description': 'made-up description',
                  'thumbnails': [{'url': 'https://example.invalid/t.jpg'}]}))
"""


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def measured(base, name, width, height, duration):
    d = os.path.join(base, name)
    os.makedirs(d)
    with open(os.path.join(d, "info.json"), "w", encoding="utf-8") as f:
        json.dump({"id": name, "probe": {"width": width, "height": height, "fps": 30, "duration": duration,
                                         "has_audio": True}}, f)
    return d


class Channel(unittest.TestCase):
    def setUp(self):
        self.t = H.tmp(self, "vf-channel-")
        self.work = os.path.join(self.t, "work")
        self.cj = os.path.join(self.work, "refs", "channel.json")

    def listed(self, *extra):
        return chj("list", SAVED, "--work", self.work, *extra)

    def proposed(self):
        self.listed()
        ch("split", "--work", self.work)
        return chj("propose", "--work", self.work)

    # 1 list
    def test_list_saved_keeps_metadata_only(self):
        d = self.listed()
        self.assertEqual(read(self.cj), d)
        self.assertEqual(d["source"], "channel.jsonl")
        self.assertEqual(len(d["entries"]), 10)
        self.assertEqual(sorted(d["entries"][0]),
                         ["duration", "id", "kind", "title", "upload_date", "url", "view_count"])
        kinds = {e["id"]: e["kind"] for e in d["entries"]}
        self.assertEqual(kinds["fakeS07"], "short")                  # no duration, /shorts/ address
        self.assertEqual(kinds["fakeL01"], "long")
        text = json.dumps(d)
        for banned in ("Invented Channel", "thumbnails", "description", "uploader"):
            self.assertNotIn(banned, text)                            # no channel name, art or text
        self.assertEqual(len(self.listed("--limit", "3")["entries"]), 3)

    def test_list_url_goes_through_refs_list(self):
        fake = os.path.join(self.t, "fake_refs.py")
        log = os.path.join(self.t, "argv.json")
        with open(fake, "w", encoding="utf-8") as f:
            f.write("import json, sys\n"
                    "json.dump(sys.argv[1:], open(%r, 'w'))\n"
                    "print(json.dumps({'source': sys.argv[2], 'count': 1, 'items': [{'id': 'fakeU01', 'title': 'x',"
                    " 'duration': 30.0, 'view_count': 5, 'upload_date': '20260101', 'url': None, 'kind': 'short'}],"
                    " 'summary': {'short': 1, 'long': 0}}))\n" % log)
        url = "https://www.youtube.com/@made-up-channel/shorts"
        d = chj("list", url, "--work", self.work, "--limit", "5", env={"VIDEO_FORGE_REFS_PY": fake})
        self.assertEqual(read(log), ["list", url, "--json", "--limit", "5"])
        self.assertEqual(d["source"], url)
        self.assertEqual([e["id"] for e in d["entries"]], ["fakeU01"])

    def test_list_missing_file_is_bad_input(self):
        p = ch("list", os.path.join(self.t, "nope.jsonl"), "--work", self.work, ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertFalse(os.path.exists(self.cj))

    def fakes(self):
        self.refs_log = os.path.join(self.t, "refs-argv.jsonl")
        self.yt_log = os.path.join(self.t, "ytdlp-argv.jsonl")
        refs = os.path.join(self.t, "fake_refs_tabs.py")
        with open(refs, "w", encoding="utf-8") as f:
            f.write(FAKE_REFS % {"log": self.refs_log})
        yt = os.path.join(self.t, "fake-yt-dlp")
        with open(yt, "w", encoding="utf-8") as f:
            f.write(FAKE_YTDLP % {"py": sys.executable, "log": self.yt_log})
        os.chmod(yt, 0o755)
        return {"VIDEO_FORGE_REFS_PY": refs, "VIDEO_FORGE_YTDLP": yt}

    def logged(self, path):
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]

    def test_bare_channel_address_lists_both_tabs(self):
        env = self.fakes()
        for url in ("https://www.youtube.com/channel/UCmadeup000", "https://www.youtube.com/@made-up-channel/",
                    "https://www.youtube.com/c/madeup", "https://www.youtube.com/user/madeup"):
            open(self.refs_log, "w").close()
            d = chj("list", url, "--work", self.work, "--limit", "7", env=env)
            base = url.rstrip("/")
            self.assertEqual(self.logged(self.refs_log), [["list", base + "/shorts", "--json", "--limit", "7"],
                                                          ["list", base + "/videos", "--json", "--limit", "7"]])
            self.assertEqual([e["id"] for e in d["entries"]], ["fakeT01", "fakeT02", "fakeT03", "fakeV01", "fakeV02"])
            self.assertEqual({e["id"]: e["kind"] for e in d["entries"]},
                             {"fakeT01": "short", "fakeT02": "short", "fakeT03": "short", "fakeV01": "long",
                              "fakeV02": "long"})
            self.assertEqual(d["listed_from"], [base + "/shorts", base + "/videos"])
            self.assertEqual(self.logged(self.yt_log), [])          # --enrich defaults to 0
        # an address with a tab, a video or a playlist is listed as it is
        for url in ("https://www.youtube.com/@made-up-channel/shorts", "https://www.youtube.com/playlist?list=PLx",
                    "https://www.youtube.com/channel/UCmadeup000/videos"):
            open(self.refs_log, "w").close()
            chj("list", url, "--work", self.work, env=env)
            self.assertEqual(self.logged(self.refs_log), [["list", url, "--json"]])

    def test_enrich_fills_the_first_n_without_metadata(self):
        env = self.fakes()
        d = chj("list", "https://www.youtube.com/channel/UCmadeup000", "--work", self.work, "--enrich", "3", env=env)
        calls = self.logged(self.yt_log)
        self.assertEqual(len(calls), 3)
        for argv in calls:
            self.assertIn("--skip-download", argv)
            self.assertIn("--dump-json", argv)
            self.assertIn("--ignore-config", argv)
            for bad in ("--cookies", "--cookies-from-browser", "--username", "--password", "--netrc", "-u", "-p"):
                self.assertNotIn(bad, argv)
        self.assertEqual([a[-1] for a in calls], ["https://www.youtube.com/shorts/fakeT01",
                                                  "https://www.youtube.com/shorts/fakeT02",
                                                  "https://www.youtube.com/shorts/fakeT03"])
        e = {x["id"]: x for x in d["entries"]}
        self.assertEqual((e["fakeT02"]["duration"], e["fakeT02"]["view_count"]), (55.0, 50000))
        self.assertTrue(e["fakeT02"]["upload_date"])
        self.assertIsNone(e["fakeV01"]["view_count"])                 # past the first three
        self.assertEqual(d["enrich"]["asked"], 3)
        self.assertEqual(d["enrich"]["filled"], 3)
        self.assertEqual(sorted(e["fakeT01"]), ["duration", "id", "kind", "title", "upload_date", "url", "view_count"])
        text = json.dumps(d)
        for banned in ("Invented Channel", "thumbnails", "description"):
            self.assertNotIn(banned, text)
        # a long-tab video of two minutes stays long (the tab says the format)
        open(self.yt_log, "w").close()
        d = chj("list", "https://www.youtube.com/channel/UCmadeup000", "--work", self.work, "--enrich", "10", env=env)
        self.assertEqual(len(self.logged(self.yt_log)), 5)
        e = {x["id"]: x for x in d["entries"]}
        self.assertEqual((e["fakeV01"]["duration"], e["fakeV01"]["kind"]), (120.0, "long"))
        # split now has duration bins, propose orders by views
        g = chj("split", "--work", self.work)["groups_by_meta"]
        self.assertNotIn("unknown", g["short"]["duration_bins"])
        p = chj("propose", "--work", self.work)
        self.assertEqual(p["proposed"][0]["id"], "fakeT02")
        self.assertIn("views", p["proposed"][0]["reason"])
        self.assertNotIn("list order", p["rule"])

    def test_enrich_failure_is_a_warning(self):
        env = self.fakes()
        env["VIDEO_FORGE_YTDLP"] = os.path.join(self.t, "no-such-yt-dlp")
        d = chj("list", "https://www.youtube.com/channel/UCmadeup000", "--work", self.work, "--enrich", "2", env=env)
        self.assertEqual(d["enrich"]["filled"], 0)
        self.assertTrue(any("enrich" in w for w in d["warnings"]))
        self.assertEqual(ch("list", SAVED, "--work", self.work, "--enrich", "-1", ok=False).returncode, 2)

    def test_propose_without_views_says_it_follows_list_order(self):
        env = self.fakes()
        chj("list", "https://www.youtube.com/channel/UCmadeup000", "--work", self.work, env=env)
        p = ch("propose", "--work", self.work, "--json", env=env)
        d = json.loads(p.stdout)
        self.assertIn("list order", d["rule"])
        self.assertTrue(any("view count" in w and "list order" in w for w in d["warnings"]))
        self.assertIn("list order", p.stderr)
        why = {x["id"]: x["reason"] for x in d["proposed"]}
        self.assertIn("list order", why["fakeT01"])
        self.assertNotIn("by views", why["fakeT01"])
        self.assertEqual([x["id"] for x in d["proposed"]], ["fakeT01", "fakeV01", "fakeT02", "fakeV02"])

    # 2 split
    def test_split_groups_by_kind_and_length(self):
        self.listed()
        g = chj("split", "--work", self.work)["groups_by_meta"]
        self.assertEqual(g["short"]["count"], 7)
        self.assertEqual(g["long"]["count"], 3)
        bins = g["short"]["duration_bins"]
        self.assertEqual(sorted(bins["0-60"]), ["fakeS01", "fakeS02", "fakeS03", "fakeS05"])
        self.assertEqual(sorted(bins["60-180"]), ["fakeS04", "fakeS06"])
        self.assertEqual(bins["unknown"], ["fakeS07"])
        lb = g["long"]["duration_bins"]
        self.assertEqual((lb["180-600"], lb["600-1200"], lb["1200+"]), (["fakeL01"], ["fakeL03"], ["fakeL02"]))

    # 3 propose
    def test_propose_default_rule(self):
        d = self.proposed()
        self.assertIn("top 2 by views", d["rule"])
        self.assertIn("the 1 most recent", d["rule"])
        self.assertEqual(d["rule_params"], {"top": 2, "recent": 1, "min": 3, "max": 8})
        ids = [p["id"] for p in d["proposed"]]
        self.assertEqual(ids, ["fakeS02", "fakeL01", "fakeS04", "fakeL03", "fakeS03", "fakeL02"])
        why = {p["id"]: p["reason"] for p in d["proposed"]}
        self.assertIn("views", why["fakeS02"])
        self.assertIn("recent", why["fakeS03"])
        self.assertTrue(any("order" in n and "target" in n for n in d["notes"]))

    def test_propose_fills_to_min_and_caps_at_max(self):
        self.listed()
        d = chj("propose", "--work", self.work, "--top", "1", "--recent", "0")
        self.assertEqual([p["id"] for p in d["proposed"]], ["fakeS02", "fakeL01", "fakeL03"])
        self.assertIn("--min", d["proposed"][2]["reason"])
        d = chj("propose", "--work", self.work, "--max", "4")
        self.assertEqual([p["id"] for p in d["proposed"]], ["fakeS02", "fakeL01", "fakeS04", "fakeL03"])
        self.assertEqual(ch("propose", "--work", self.work, "--min", "5", "--max", "4", ok=False).returncode, 2)

    def test_steps_out_of_order_are_bad_input(self):
        self.assertEqual(ch("propose", "--work", self.work, ok=False).returncode, 2)
        self.listed()
        self.assertEqual(ch("confirm", "--work", self.work, "--keep", "all", "--by", "human", ok=False).returncode, 2)

    # 4 confirm
    def test_confirm_keep_add_drop(self):
        self.proposed()
        d = chj("confirm", "--work", self.work, "--keep", "all", "--drop", "fakeL02", "--add", "fakeS06",
                "--by", "stand-in", "--note", "made-up note")
        c = d["confirmed"]
        self.assertEqual(c["ids"], ["fakeS02", "fakeL01", "fakeS04", "fakeL03", "fakeS03", "fakeS06"])
        self.assertEqual((c["by"], c["note"]), ("stand-in", "made-up note"))
        self.assertTrue(c["at"])
        self.assertEqual(d.get("warnings", []), [])

    def test_confirm_few_warns_and_unknown_id_fails(self):
        self.proposed()
        p = ch("confirm", "--work", self.work, "--keep", "fakeS02,fakeL01", "--by", "human", "--json")
        d = json.loads(p.stdout)
        self.assertEqual(d["confirmed"]["ids"], ["fakeS02", "fakeL01"])
        self.assertTrue(any("fewer than 3" in w for w in d["warnings"]))
        self.assertIn("fewer than 3", p.stderr)
        self.assertEqual(ch("confirm", "--work", self.work, "--keep", "nope1", "--by", "human", ok=False).returncode, 2)
        self.assertEqual(ch("confirm", "--work", self.work, "--keep", "all", "--by", "robot", ok=False).returncode, 2)

    # 6 group
    def test_group_two_formats_asks_and_warns(self):
        self.proposed()
        ch("confirm", "--work", self.work, "--keep", "all", "--drop", "fakeL02", "--by", "stand-in")
        s2 = measured(self.t, "m-s2", 1080, 1920, 50.0)
        s4 = measured(self.t, "m-s4", 720, 1280, 120.0)
        l1 = measured(self.t, "m-l1", 1920, 1080, 600.0)
        d = chj("group", "--work", self.work, "--measured", "fakeS02=" + s2, "fakeS04=" + s4, "fakeL01=" + l1)
        fm = {f["id"]: f for f in d["formats"]}
        self.assertEqual(sorted(fm), ["landscape-long", "vertical-short"])
        self.assertEqual(fm["vertical-short"]["ids"], ["fakeS02", "fakeS04"])
        self.assertEqual(fm["landscape-long"]["ids"], ["fakeL01"])
        self.assertEqual(sorted(n["id"] for n in d["not_fetched"]), ["fakeL03", "fakeS03"])
        self.assertTrue(all(n["status"] == "not fetched" for n in d["not_fetched"]))
        self.assertEqual(sum("one or two" in w for w in d["warnings"]), 2)
        q = read(os.path.join(self.work, "questions.json"))
        self.assertEqual(q["schema"], "forge-questions/1")             # questions.py's register
        self.assertEqual(len(q["questions"]), 1)
        one = q["questions"][0]
        self.assertEqual((one["trigger"], one["blocking"], one["status"]), ("multi_format", False, "open"))
        self.assertEqual(sorted(o["id"] for o in one["options"]), ["landscape-long", "vertical-short"])
        self.assertEqual((one["recommend"], one["default"]), ("vertical-short", "vertical-short"))
        for k in ("id", "text"):
            self.assertTrue(one[k])
        # questions.py reads it: ask shows the card, answer closes it
        p = qs("ask", self.work)
        self.assertIn(one["id"], p.stdout)
        self.assertIn("vertical-short", p.stdout)
        # running again replaces the open question instead of adding a second one
        chj("group", "--work", self.work, "--measured", "fakeS02=" + s2, "fakeS04=" + s4, "fakeL01=" + l1)
        q2 = read(os.path.join(self.work, "questions.json"))["questions"]
        self.assertEqual(len(q2), 1)
        self.assertEqual(q2[0]["id"], one["id"])
        qs("answer", self.work, one["id"], "landscape-long", "--by", "human")
        qs("add", self.work, "--trigger", "rights", "--text", "made-up?", "--option", "a=A", "--option", "b=B",
           "--recommend", "a", "--default", "a")

    def test_group_appends_to_existing_questions(self):
        self.proposed()
        ch("confirm", "--work", self.work, "--keep", "all", "--by", "human")
        qpath = os.path.join(self.work, "questions.json")
        qs("add", self.work, "--trigger", "rights", "--text", "made-up?", "--option", "a=A", "--option", "b=B",
           "--recommend", "a", "--default", "a", "--blocking")
        other = read(qpath)["questions"][0]
        s2 = measured(self.t, "m-s2", 1080, 1920, 50.0)
        l1 = measured(self.t, "m-l1", 1920, 1080, 600.0)
        chj("group", "--work", self.work, "--measured", "fakeS02=" + s2, "fakeL01=" + l1)
        q = read(qpath)
        self.assertEqual(q["questions"][0], other)
        self.assertEqual([x["trigger"] for x in q["questions"]], ["rights", "multi_format"])
        self.assertEqual([x["id"] for x in q["questions"]], ["Q01", "Q02"])
        self.assertEqual(qs("ask", self.work).returncode, 0)

    def test_group_refuses_a_register_it_cannot_read(self):
        self.proposed()
        ch("confirm", "--work", self.work, "--keep", "all", "--by", "human")
        with open(os.path.join(self.work, "questions.json"), "w", encoding="utf-8") as f:
            f.write("[1, 2]")
        s2 = measured(self.t, "m-s2", 1080, 1920, 50.0)
        l1 = measured(self.t, "m-l1", 1920, 1080, 600.0)
        p = ch("group", "--work", self.work, "--measured", "fakeS02=" + s2, "fakeL01=" + l1, ok=False)
        self.assertEqual(p.returncode, 1)

    def test_group_one_format_no_question(self):
        self.proposed()
        ch("confirm", "--work", self.work, "--keep", "fakeS02,fakeS04,fakeS03", "--by", "human")
        dirs = [measured(self.t, "m%d" % k, 1080, 1920, 40.0 + k) for k in range(3)]
        d = chj("group", "--work", self.work, "--measured", "fakeS02=" + dirs[0], "fakeS04=" + dirs[1],
                "fakeS03=" + dirs[2])
        self.assertEqual([f["id"] for f in d["formats"]], ["vertical-short"])
        self.assertEqual(d["not_fetched"], [])
        self.assertEqual(d.get("warnings", []), [])
        self.assertFalse(os.path.exists(os.path.join(self.work, "questions.json")))

    def test_group_bad_inputs(self):
        self.proposed()
        ch("confirm", "--work", self.work, "--keep", "all", "--by", "human")
        good = measured(self.t, "ok", 1080, 1920, 50.0)
        self.assertEqual(ch("group", "--work", self.work, "--measured", "fakeS06=" + good, ok=False).returncode, 2)
        self.assertEqual(ch("group", "--work", self.work, "--measured", "fakeS02=" + os.path.join(self.t, "none"),
                            ok=False).returncode, 2)
        self.assertEqual(ch("group", "--work", self.work, "--measured", "fakeS02", ok=False).returncode, 2)


if __name__ == "__main__":
    unittest.main()
