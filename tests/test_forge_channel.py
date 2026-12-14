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
        self.assertEqual(q["schema"], "questions/1")
        self.assertEqual(len(q["questions"]), 1)
        one = q["questions"][0]
        self.assertEqual((one["trigger"], one["blocking"], one["status"]), ("multiple_formats", False, "open"))
        self.assertEqual(sorted(one["options"]), ["landscape-long", "vertical-short"])
        self.assertEqual((one["recommended"], one["default"]), ("vertical-short", "vertical-short"))
        for k in ("id", "text"):
            self.assertTrue(one[k])
        # running again replaces the open question instead of adding a second one
        chj("group", "--work", self.work, "--measured", "fakeS02=" + s2, "fakeS04=" + s4, "fakeL01=" + l1)
        self.assertEqual(len(read(os.path.join(self.work, "questions.json"))["questions"]), 1)

    def test_group_appends_to_existing_questions(self):
        self.proposed()
        ch("confirm", "--work", self.work, "--keep", "all", "--by", "human")
        qpath = os.path.join(self.work, "questions.json")
        other = {"id": "q-other", "trigger": "conflict", "text": "made-up", "options": ["a", "b"],
                 "recommended": "a", "default": "a", "blocking": True, "status": "open", "extra": 1}
        with open(qpath, "w", encoding="utf-8") as f:
            json.dump({"schema": "questions/1", "questions": [other]}, f)
        s2 = measured(self.t, "m-s2", 1080, 1920, 50.0)
        l1 = measured(self.t, "m-l1", 1920, 1080, 600.0)
        chj("group", "--work", self.work, "--measured", "fakeS02=" + s2, "fakeL01=" + l1)
        q = read(qpath)
        self.assertEqual(q["questions"][0], other)
        self.assertEqual([x["trigger"] for x in q["questions"]], ["conflict", "multiple_formats"])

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
