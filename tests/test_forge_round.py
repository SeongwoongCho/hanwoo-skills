"""video-forge rounds: scripts/round.py (new, record, apply, same), the picker page and scripts/picker_drive.mjs.

Everything is synthetic: tiny PNG stills and WAV clips written with the standard library. The browser tests
(picker_drive.mjs on the page) run only with VF_RENDER=1.
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import unittest
import wave
import zlib

from tests import helpers as H

FORGE = os.path.join(H.REPO, "skills", "video-forge")
ROUND = os.path.join(FORGE, "scripts", "round.py")
SPEC_PY = os.path.join(FORGE, "scripts", "spec.py")
DRIVE = os.path.join(FORGE, "scripts", "picker_drive.mjs")
SAMPLES = os.path.join(FORGE, "engine", "samples", "specs")
CARD_AT = "2026-12-15T10:00:00Z"
NAMES = {"weak": 0.42, "mid": 0.62, "strong": 0.82}


def run(*args, ok=None):
    p = subprocess.run([sys.executable, "-I", ROUND] + [str(a) for a in args], stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120)
    if ok is not None and p.returncode != ok:
        raise AssertionError("round.py %s: exit %d (want %d)\n%s\n%s" % (args[:1], p.returncode, ok, p.stdout,
                                                                        p.stderr))
    return p


def png(path, rgb=(200, 80, 40), size=(16, 28)):
    w, h = size
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def wav(path, n=800, level=0):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(struct.pack("<%dh" % n, *([level] * n)))


def rb(path):
    with open(path, "rb") as f:
        return f.read()


def rt(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def put(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f)


class Base(unittest.TestCase):
    def setUp(self):
        self.d = H.tmp(self, "vf-round-")
        self.inp = os.path.join(self.d, "in")
        os.makedirs(self.inp)
        for i, (name, v) in enumerate(sorted(NAMES.items())):
            put(os.path.join(self.inp, name + ".json"), {"/rhythm/knobs/move_share": v,
                                                         "/captions/knobs/stroke_px": 4 + 2 * i})
            png(os.path.join(self.inp, name + "-still.png"), (40 * i, 90, 200))
            wav(os.path.join(self.inp, name + ".wav"), level=10 * i)
        png(os.path.join(self.inp, "sheet.png"), (1, 2, 3))

    def work(self, name="W"):
        w = os.path.join(self.d, name)
        os.makedirs(os.path.join(w, "spec"))
        shutil.copy(os.path.join(SAMPLES, "flat2d-vertical.json"), os.path.join(w, "spec", "format.json"))
        shutil.copy(os.path.join(SAMPLES, "flat2d-vertical.sources.json"), os.path.join(w, "spec", "sources.json"))
        return w

    def variants(self, names=("weak", "mid", "strong"), files=True):
        out = []
        for n in names:
            v = "%s=%s" % (n, os.path.join(self.inp, n + ".json"))
            if files:
                v += ":%s,%s" % (os.path.join(self.inp, n + "-still.png"), os.path.join(self.inp, n + ".wav"))
            out += ["--variant", v]
        return out

    def new(self, w, rid="R05", route="local-html", seed=7, extra=(), ok=0, names=("weak", "mid", "strong"),
            files=True):
        return run("new", w, "--id", rid, "--slug", "motion", "--kind", "sample", "--dimension", "move_share",
                   "--fixed", "script", "art", "voice", *self.variants(names, files), "--route", route,
                   "--seed", seed, "--step", "0.2", "--est-human-min", 3, "--est-machine-min", 2,
                   "--overview", os.path.join(self.inp, "sheet.png"), "--overview-order-ok", "--card-at", CARD_AT,
                   *extra, ok=ok)

    def rdir(self, w, rid="R05"):
        return os.path.join(w, "rounds", rid + "-motion")

    def key(self, w, rid="R05"):
        return H.read_json(os.path.join(self.rdir(w, rid), "key.json"))

    def label_of(self, w, name, rid="R05"):
        return [l for l, v in self.key(w, rid)["labels"].items() if v["name"] == name][0]


class TestNew(Base):
    def test_layout_and_hidden_values(self):
        w = self.work()
        self.new(w)
        r = self.rdir(w)
        for f in ("card.json", "card.md", "key.json", "page/index.html", "page/data.json"):
            self.assertTrue(os.path.isfile(os.path.join(r, f)), f)
        key = self.key(w)
        self.assertEqual(sorted(key["labels"]), ["A", "B", "C"])
        self.assertEqual(sorted(v["name"] for v in key["labels"].values()), ["mid", "strong", "weak"])
        for lab in "ABC":
            self.assertTrue(os.path.isfile(os.path.join(r, "variants", lab, "01.png")))
            self.assertTrue(os.path.isfile(os.path.join(r, "variants", lab, "02.wav")))
            self.assertTrue(os.path.isfile(os.path.join(r, "page", "variants", lab, "01.png")))
        data_txt = rt(os.path.join(r, "page", "data.json"))
        page_txt = rt(os.path.join(r, "page", "index.html"))
        for txt in (data_txt, page_txt):
            for name, v in NAMES.items():
                self.assertNotIn(name, txt)
                self.assertNotIn(str(v), txt)
            self.assertNotIn("move_share\":", txt.replace(" ", ""))  # no patch pointer either
        data = json.loads(data_txt)
        self.assertEqual(data["route"], "local-html")
        self.assertEqual([v["label"] for v in data["variants"]], ["A", "B", "C"])
        self.assertEqual(data["card"]["n"], 3)
        self.assertEqual(data["card"]["est"], {"human_min": 3, "machine_min": 2})
        self.assertEqual(data["overview"]["path"], "sheet.png")
        self.assertTrue(os.path.isfile(os.path.join(r, "page", "sheet.png")))
        self.assertTrue(os.path.isfile(os.path.join(r, "sheet.png")))
        # the data block sits in the page, with < escaped, and the page loads nothing from outside
        self.assertIn('<script type="application/json" id="vf-data">', page_txt)
        block = page_txt.split('id="vf-data">', 1)[1].split("</script>", 1)[0]
        self.assertNotIn("<", block)
        self.assertEqual(json.loads(block), data)
        for bad in ("http://", "https://", "alert(", "confirm(", "prompt(", "download", "<link", " src=\"http"):
            self.assertNotIn(bad, page_txt)
        # the page does not promise to reveal the values (it never does); it says how the overview is laid out
        self.assertNotIn("shown only after you answer", page_txt)
        self.assertIn('id="vf-overview-note"', page_txt)
        self.assertIn("DATA.overview.note", page_txt)

    def test_page_language_follows_the_spec(self):
        # the page's fixed words follow meta.lang of WORK/spec/format.json; English when there is none; --lang wins
        def page_data(w):
            return H.read_json(os.path.join(self.rdir(w), "page", "data.json"))

        w = self.work("L-ko")                        # the sample spec says meta.lang ko
        self.new(w)
        data = page_data(w)
        self.assertEqual(data["lang"], "ko")
        self.assertIn("A, B, C", data["overview"]["note"])
        self.assertIn("위에서 아래로", data["overview"]["note"])
        self.assertIn("A, B, C", H.read_json(os.path.join(self.rdir(w), "card.json"))["overview_note"])
        page_txt = rt(os.path.join(self.rdir(w), "page", "index.html"))
        for words in ("답 저장", "Save answer", "document.documentElement.lang"):
            self.assertIn(words, page_txt)
        w = self.work("L-ask")
        run("new", w, "--id", "R05", "--slug", "motion", "--kind", "sample", "--dimension", "move_share",
            *self.variants(), "--route", "local-html", ok=0)
        self.assertEqual(page_data(w)["card"]["ask"], "가장 마음에 드는 움직임 비중")

        w = self.work("L-en")
        spec = H.read_json(os.path.join(w, "spec", "format.json"))
        spec["meta"]["lang"] = "en"
        put(os.path.join(w, "spec", "format.json"), spec)
        self.new(w)
        self.assertEqual(page_data(w)["lang"], "en")
        self.assertIn("top to bottom", page_data(w)["overview"]["note"])

        w = self.work("L-none")
        os.remove(os.path.join(w, "spec", "format.json"))
        self.new(w)
        self.assertEqual(page_data(w)["lang"], "en")

        w = self.work("L-flag")
        self.new(w, extra=("--lang", "en"))
        self.assertEqual(page_data(w)["lang"], "en")
        p = self.new(self.work("L-bad"), extra=("--lang", "fr"), ok=2)
        self.assertIn("--lang", p.stderr)

    def test_seed_reproduces_the_shuffle(self):
        maps = []
        for i, seed in enumerate((7, 7, 8, 9, 10, 11)):
            w = self.work("W%d" % i)
            self.new(w, seed=seed)
            maps.append({l: v["name"] for l, v in self.key(w)["labels"].items()})
        self.assertEqual(maps[0], maps[1])
        self.assertGreater(len({json.dumps(m, sort_keys=True) for m in maps}), 1)

    def test_terminal_route_makes_no_page(self):
        w = self.work()
        p = self.new(w, route="terminal")
        self.assertFalse(os.path.exists(os.path.join(self.rdir(w), "page")))
        self.assertIn("variants/A/01.png", p.stdout)

    def test_reference_files_are_refused(self):
        w = self.work()
        refs = os.path.join(self.d, "refs")
        os.makedirs(refs)
        shutil.copy(os.path.join(self.inp, "mid-still.png"), os.path.join(refs, "frame.png"))  # same bytes
        p = self.new(w, extra=("--ref-deny", refs), ok=3)
        self.assertIn("reference", p.stderr)
        self.assertFalse(os.path.exists(self.rdir(w)))
        # a file under the denied folder itself
        w2 = self.work("W2")
        png(os.path.join(refs, "own.png"), (9, 9, 9))
        p = run("new", w2, "--id", "R05", "--slug", "motion", "--kind", "stills", "--dimension", "d",
                "--variant", "a=%s:%s" % (os.path.join(self.inp, "weak.json"), os.path.join(refs, "own.png")),
                "--variant", "b=%s" % os.path.join(self.inp, "mid.json"), "--route", "local-html",
                "--ref-deny", refs, ok=3)
        self.assertIn("reference", p.stderr)

    def test_bad_input(self):
        w = self.work()
        run("new", w, "--id", "R5", "--slug", "x", "--kind", "sample", "--dimension", "d", *self.variants(),
            "--route", "terminal", ok=2)
        run("new", w, "--id", "R05", "--slug", "x", "--kind", "sample", "--dimension", "d",
            *self.variants(("weak",)), "--route", "terminal", ok=2)

    def stills_round(self, w, file, rid="R06", extra=()):
        return run("new", w, "--id", rid, "--slug", "x", "--kind", "stills", "--dimension", "d" + rid,
                   "--variant", "a=%s:%s" % (os.path.join(self.inp, "weak.json"), file),
                   "--variant", "b=%s" % os.path.join(self.inp, "mid.json"), "--route", "local-html", *extra)

    def test_work_refs_are_always_refused(self):
        w = self.work()
        os.makedirs(os.path.join(w, "refs", "r1"))
        png(os.path.join(w, "refs", "r1", "frame.png"), (7, 7, 7))
        p = self.stills_round(w, os.path.join(w, "refs", "r1", "frame.png"))
        self.assertEqual(p.returncode, 3, p.stderr)
        self.assertIn("reference", p.stderr)
        cp = os.path.join(self.d, "copy.png")
        shutil.copy(os.path.join(w, "refs", "r1", "frame.png"), cp)
        self.assertEqual(self.stills_round(w, cp).returncode, 3)
        self.assertFalse(os.path.exists(os.path.join(w, "rounds")))

    def test_intake_and_channel_reference_paths_are_refused(self):
        outside = os.path.join(self.d, "outside")
        os.makedirs(os.path.join(outside, "m1"))
        png(os.path.join(outside, "m1", "f.png"), (11, 12, 13))
        png(os.path.join(outside, "given.png"), (21, 22, 23))
        w = self.work()
        os.makedirs(os.path.join(w, "own"))
        png(os.path.join(w, "own", "rel.png"), (31, 32, 33))
        put(os.path.join(w, "intake.json"), {"fields": {"references": {"state": "given", "value": [
            os.path.join(outside, "given.png"), {"path": "own/rel.png"}, "https://example.invalid/v"]}}})
        os.makedirs(os.path.join(w, "refs"))
        put(os.path.join(w, "refs", "channel.json"), {"formats": [{"id": "vertical-short", "videos": [
            {"id": "x", "folder": os.path.join(outside, "m1")}]}]})
        for i, src in enumerate((os.path.join(outside, "m1", "f.png"), os.path.join(outside, "given.png"),
                                 os.path.join(w, "own", "rel.png"))):
            cp = os.path.join(self.d, "c%d.png" % i)
            shutil.copy(src, cp)
            p = self.stills_round(w, cp)
            self.assertEqual(p.returncode, 3, "%s: %s" % (src, p.stderr))

    def test_symlinked_subfolder_of_a_denied_folder_is_followed(self):
        w = self.work()
        real = os.path.join(self.d, "realrefs")
        os.makedirs(real)
        png(os.path.join(real, "f.png"), (1, 2, 3))
        deny = os.path.join(self.d, "denyroot")
        os.makedirs(deny)
        os.symlink(real, os.path.join(deny, "sub"))
        cp = os.path.join(self.d, "copy.png")
        shutil.copy(os.path.join(real, "f.png"), cp)
        self.assertEqual(self.stills_round(w, cp, extra=("--ref-deny", deny)).returncode, 3)
        self.assertEqual(self.stills_round(w, os.path.join(real, "f.png"), extra=("--ref-deny", deny)).returncode, 3)

    def test_overview_file_needs_order_confirmation(self):
        w = self.work()
        p = run("new", w, "--id", "R05", "--slug", "motion", "--kind", "sample", "--dimension", "move_share",
                *self.variants(), "--route", "local-html", "--overview", os.path.join(self.inp, "sheet.png"))
        self.assertEqual(p.returncode, 2)
        self.assertIn("--overview-order-ok", p.stderr)
        self.assertFalse(os.path.exists(self.rdir(w)))
        self.new(w)
        note = H.read_json(os.path.join(self.rdir(w), "page", "data.json"))["overview"]["note"]
        self.assertIn("A, B, C", note)

    def test_overview_auto_bad_kinds(self):
        w = self.work()
        # kind sample needs one video per option; these options have stills and sound only
        p = run("new", w, "--id", "R05", "--slug", "motion", "--kind", "sample", "--dimension", "move_share",
                *self.variants(), "--route", "terminal", "--overview", "auto")
        self.assertEqual(p.returncode, 2, p.stderr)
        self.assertFalse(os.path.exists(self.rdir(w)))
        p = run("new", w, "--id", "R05", "--slug", "motion", "--kind", "question", "--dimension", "move_share",
                *self.variants(), "--route", "terminal", "--overview", "auto")
        self.assertEqual(p.returncode, 2, p.stderr)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs ffmpeg")
class TestOverviewAuto(Base):
    def test_stills_sheet_rows_follow_the_labels(self):
        w = self.work()
        p = run("new", w, "--id", "R05", "--slug", "motion", "--kind", "stills", "--dimension", "move_share",
                *self.variants(), "--route", "local-html", "--seed", 3, "--overview", "auto", "--json", ok=0)
        out = json.loads(p.stdout)
        self.assertEqual(out["overview"], "sheet.png")
        r = self.rdir(w)
        self.assertTrue(os.path.isfile(os.path.join(r, "sheet.png")))
        self.assertTrue(os.path.isfile(os.path.join(r, "page", "sheet.png")))
        rows = H.read_json(os.path.join(r, "sheet.json"))["rows"]
        self.assertEqual([x["label"] for x in rows], ["A", "B", "C"])
        for x in rows:
            self.assertEqual([os.path.relpath(f, r) for f in x["files"]],
                             [os.path.join("variants", x["label"], "01.png")])
        key = self.key(w)
        data = H.read_json(os.path.join(r, "page", "data.json"))
        self.assertIn("위에서 아래로: A, B, C", data["overview"]["note"])       # meta.lang ko: the page says it in Korean
        self.assertIn("top to bottom: A, B, C", rt(os.path.join(r, "card.md")))
        for txt in (rt(os.path.join(r, "page", "data.json")), rt(os.path.join(r, "page", "index.html"))):
            for name in NAMES:
                self.assertNotIn(name, txt)
        self.assertEqual(sorted(v["name"] for v in key["labels"].values()), ["mid", "strong", "weak"])

    def test_video_side_by_side_columns_follow_the_labels(self):
        clips = []
        for i, n in enumerate(sorted(NAMES)):
            f = os.path.join(self.inp, n + ".mp4")
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
                            "color=c=0x%02x5050:s=32x64:d=0.4:r=10" % (60 * i), "-pix_fmt", "yuv420p", f],
                           check=True, timeout=60)
            clips.append(f)
        w = self.work()
        args = []
        for n, f in zip(sorted(NAMES), clips):
            args += ["--variant", "%s=%s:%s" % (n, os.path.join(self.inp, n + ".json"), f)]
        run("new", w, "--id", "R05", "--slug", "motion", "--kind", "sample", "--dimension", "move_share", *args,
            "--route", "terminal", "--seed", 5, "--overview", "auto", ok=0)
        cols = H.read_json(os.path.join(self.rdir(w), "side.json"))["columns"]
        self.assertEqual([c["label"] for c in cols], ["A", "B", "C"])
        self.assertEqual([os.path.relpath(c["file"], self.rdir(w)) for c in cols],
                         [os.path.join("variants", l, "01.mp4") for l in "ABC"])
        self.assertIn("left to right: A, B, C", rt(os.path.join(self.rdir(w), "card.md")))


class TestRecord(Base):
    def answered(self, route, w, label):
        if route == "terminal":
            return run("record", w, "R05", "--pick", label, "--note", "calmer", "--by", "stand-in",
                       "--basis", "saw the stills", "--answered-at", "2026-12-15T10:0%d:00Z" % 1, ok=0)
        ans = {"schema": "round-answer/1", "round": "R05", "type": "pick", "pick": label, "note": "calmer",
               "answered_at": "2026-12-15T10:05:00.123Z"}
        if route == "local-html":
            return run("record", w, "R05", "--paste", "VF-ANSWER " + json.dumps(ans), "--by", "stand-in",
                       "--basis", "saw the stills", ok=0)
        f = os.path.join(self.d, "db.json")
        put(f, {"path": "rounds/R05", "data": ans})
        return run("record", w, "R05", "--db-json", f, "--by", "stand-in", "--basis", "saw the stills",
                   "--answered-at", "2026-12-15T11:00:00Z", ok=0)

    def test_three_routes_give_the_same_record(self):
        recs = []
        for route in ("terminal", "local-html", "artifact"):
            w = self.work("W-" + route)
            self.new(w, route=route)
            self.answered(route, w, self.label_of(w, "mid"))
            recs.append(os.path.join(self.rdir(w), "record.json"))
            rec = H.read_json(recs[-1])
            self.assertEqual(rec["route"], route)
            self.assertEqual(rec["chosen_patch"], {"/rhythm/knobs/move_share": 0.62, "/captions/knobs/stroke_px": 4})
            self.assertEqual(rec["by"], {"kind": "stand-in", "name": None, "basis": "saw the stills"})
            self.assertEqual(rec["reason"], "calmer")
            self.assertEqual(rec["card_at"], CARD_AT)
            self.assertEqual(rec["est"], {"human_min": 3, "machine_min": 2})
            ans = H.read_json(os.path.join(self.rdir(w), "answer.json"))
            self.assertEqual(ans["schema"], "round-answer/1")
            led = [json.loads(l) for l in rt(os.path.join(w, "taste", "ledger.jsonl")).splitlines()]
            self.assertEqual(len(led), 1)
            self.assertEqual(sorted(led[0]), ["at", "by", "chosen", "dimension", "reason", "round"])
        self.assertEqual(run("same", *recs).returncode, 0)
        self.assertEqual(H.read_json(recs[0])["answered_at"], "2026-12-15T10:01:00Z")
        self.assertEqual(H.read_json(recs[2])["answered_at"], "2026-12-15T11:00:00Z")
        # another pick differs
        w = self.work("W-other")
        self.new(w, route="terminal")
        self.answered("terminal", w, self.label_of(w, "weak"))
        p = run("same", recs[0], os.path.join(self.rdir(w), "record.json"))
        self.assertEqual(p.returncode, 1)
        self.assertIn("chosen_patch", p.stdout)

    def test_answer_for_another_round_is_refused(self):
        w = self.work()
        self.new(w)
        ans = {"schema": "round-answer/1", "round": "R09", "type": "pick", "pick": "A", "note": "",
               "answered_at": "2026-12-15T10:05:00Z"}
        run("record", w, "R05", "--paste", "VF-ANSWER " + json.dumps(ans), "--by", "human", ok=2)
        run("record", w, "R05", "--paste", json.dumps(ans), "--by", "human", ok=2)
        run("record", w, "R05", "--pick", "Z", "--by", "human", ok=2)
        run("record", w, "R05", "--none", "--by", "human", ok=2)  # "none" needs a one-line note

    def state(self, w):
        return H.read_json(os.path.join(w, "state.json"))["dimensions"]["move_share"]

    def test_stop_rule_adjacent_twice(self):
        w = self.work()
        put(os.path.join(w, "state.json"), {"mode": "normal"})
        self.new(w, rid="R05")
        run("record", w, "R05", "--pick", self.label_of(w, "mid", "R05"), "--by", "human", ok=0)
        st = self.state(w)
        self.assertEqual((st["rounds_run"], st["done"]), (1, False))
        self.new(w, rid="R06")
        run("record", w, "R06", "--pick", self.label_of(w, "strong", "R06"), "--by", "human", ok=0)
        st = self.state(w)
        self.assertEqual((st["rounds_run"], st["done"], st["needs_value"]), (2, True, False))
        self.assertEqual(H.read_json(os.path.join(w, "state.json"))["mode"], "normal")  # other keys kept
        self.new(w, rid="R07", ok=3)  # the dimension is done

    def test_stop_rule_as_is_and_none_twice(self):
        w = self.work()
        self.new(w, rid="R05")
        run("record", w, "R05", "--as-is", "--by", "human", ok=0)
        self.assertTrue(self.state(w)["done"])
        w = self.work("W2")
        self.new(w, rid="R05")
        run("record", w, "R05", "--none", "--note", "all too busy", "--by", "human", ok=0)
        self.assertFalse(self.state(w)["done"])
        self.new(w, rid="R06")
        run("record", w, "R06", "--none", "--note", "still busy", "--by", "human", ok=0)
        st = self.state(w)
        self.assertEqual((st["rounds_run"], st["done"], st["needs_value"]), (2, True, True))

    def test_needs_value_only_when_both_rounds_are_none(self):
        w = self.work()
        self.new(w, rid="R05")
        run("record", w, "R05", "--pick", self.label_of(w, "weak", "R05"), "--by", "human", ok=0)
        self.new(w, rid="R06")
        run("record", w, "R06", "--none", "--note", "bad", "--by", "human", ok=0)
        st = self.state(w)
        self.assertEqual((st["rounds_run"], st["done"], st["needs_value"]), (2, True, False))

    def test_far_picks_go_two_rounds_then_stop(self):
        w = self.work()
        self.new(w, rid="R05")
        run("record", w, "R05", "--pick", self.label_of(w, "weak", "R05"), "--by", "human", ok=0)
        self.new(w, rid="R06")
        run("record", w, "R06", "--rank", ",".join([self.label_of(w, n, "R06") for n in ("strong", "mid", "weak")]),
            "--by", "human", ok=0)
        st = self.state(w)
        self.assertEqual((st["rounds_run"], st["done"], st["needs_value"]), (2, True, False))


class TestApply(Base):
    def validate(self, w):
        return subprocess.run([sys.executable, "-I", SPEC_PY, "validate", os.path.join(w, "spec", "format.json"),
                               "--sources", os.path.join(w, "spec", "sources.json")], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, timeout=60)

    def test_apply_pick(self):
        w = self.work()
        self.new(w)
        run("record", w, "R05", "--pick", self.label_of(w, "mid"), "--reason", "calmer", "--by", "stand-in",
            "--basis", "measured numbers only, not heard", ok=0)
        p = run("apply", w, "R05", "--json", ok=0)
        self.assertTrue(json.loads(p.stdout)["applied"])
        spec = H.read_json(os.path.join(w, "spec", "format.json"))
        self.assertEqual(spec["rhythm"]["knobs"]["move_share"], 0.62)
        self.assertEqual(spec["captions"]["knobs"]["stroke_px"], 4)
        src = H.read_json(os.path.join(w, "spec", "sources.json"))
        e = src["/rhythm/knobs/move_share"]
        self.assertEqual(e, {"kind": "knob", "src": "chosen", "owner": "calibration", "round": "R05",
                             "by": "stand-in", "over": [0.42, 0.82] if self.label_of(w, "weak") <
                             self.label_of(w, "strong") else [0.82, 0.42], "note": "calmer"})
        e = src["/captions/knobs/stroke_px"]  # no entry before: kind from the path; a stand-in's pick is owned by stand-in
        self.assertEqual((e["kind"], e["owner"], e["src"], e["by"]), ("knob", "stand-in", "chosen", "stand-in"))
        self.assertEqual(self.validate(w).returncode, 0)

    def test_mix_and_none_are_not_applied(self):
        w = self.work()
        self.new(w)
        before = rb(os.path.join(w, "spec", "format.json"))
        run("record", w, "R05", "--mix", "A:the start", "--mix", "C:the end", "--by", "human", ok=0)
        out = json.loads(run("apply", w, "R05", "--json", ok=0).stdout)
        self.assertFalse(out["applied"])
        self.assertIn("mix", out["reason"])
        self.assertEqual(rb(os.path.join(w, "spec", "format.json")), before)

    def test_current_value_option_is_an_empty_patch(self):
        # "keep it as it is" as an option: {} (sample.py renders it the same way); picking it ends the dimension
        w = self.work()
        put(os.path.join(self.inp, "now.json"), {})
        self.new(w, names=("now", "mid"), files=False)
        before = rb(os.path.join(w, "spec", "format.json"))
        run("record", w, "R05", "--pick", self.label_of(w, "now"), "--by", "human", ok=0)
        st = H.read_json(os.path.join(w, "state.json"))["dimensions"]["move_share"]
        self.assertTrue(st["done"])
        self.assertEqual(st["why"], "kept the current value")
        run("apply", w, "R05", ok=0)
        self.assertEqual(rb(os.path.join(w, "spec", "format.json")), before)
        put(os.path.join(self.inp, "bad.json"), [])
        self.new(self.work("W-bad"), names=("bad", "mid"), files=False, ok=2)

    def test_bad_patch_is_rolled_back(self):
        w = self.work()
        put(os.path.join(self.inp, "bad.json"), {"/rhythm/knobs/move_share": "fast"})
        self.new(w, names=("bad", "mid"), files=False)
        spec_before = rb(os.path.join(w, "spec", "format.json"))
        src_before = rb(os.path.join(w, "spec", "sources.json"))
        run("record", w, "R05", "--pick", self.label_of(w, "bad"), "--by", "human", ok=0)
        run("apply", w, "R05", ok=1)
        self.assertEqual(rb(os.path.join(w, "spec", "format.json")), spec_before)
        self.assertEqual(rb(os.path.join(w, "spec", "sources.json")), src_before)

    def with_entry(self, w, entry):
        p = os.path.join(w, "spec", "sources.json")
        src = H.read_json(p)
        src["/rhythm/knobs/move_share"] = entry
        put(p, src)

    def test_locked_value_is_refused(self):
        w = self.work()
        self.with_entry(w, {"kind": "knob", "src": "given", "owner": "human", "lock": True, "note": "keep"})
        self.new(w)
        before = (rb(os.path.join(w, "spec", "format.json")), rb(os.path.join(w, "spec", "sources.json")))
        run("record", w, "R05", "--pick", self.label_of(w, "mid"), "--by", "human", ok=0)
        p = run("apply", w, "R05", ok=3)
        self.assertIn("lock", p.stderr)
        self.assertEqual((rb(os.path.join(w, "spec", "format.json")), rb(os.path.join(w, "spec", "sources.json"))),
                         before)

    def test_locked_group_covers_its_leaves(self):
        w = self.work()
        p = os.path.join(w, "spec", "sources.json")
        src = H.read_json(p)
        src.pop("/rhythm/knobs/move_share", None)
        src["/rhythm/knobs"] = {"kind": "knob", "src": "given", "owner": "human", "lock": True}
        put(p, src)
        self.new(w)
        run("record", w, "R05", "--pick", self.label_of(w, "mid"), "--by", "human", ok=0)
        run("apply", w, "R05", ok=3)

    def test_stand_in_does_not_replace_a_person(self):
        w = self.work()
        self.with_entry(w, {"kind": "knob", "src": "chosen", "owner": "human", "round": "R03", "by": "human",
                            "note": "person picked"})
        self.new(w)
        before = rb(os.path.join(w, "spec", "sources.json"))
        run("record", w, "R05", "--pick", self.label_of(w, "weak"), "--by", "stand-in", ok=0)
        p = run("apply", w, "R05", ok=3)
        self.assertIn("human", p.stderr)
        self.assertEqual(rb(os.path.join(w, "spec", "sources.json")), before)

    def test_owner_follows_who_picked(self):
        # a stand-in-owned knob that a person picks becomes the person's
        w = self.work()
        self.with_entry(w, {"kind": "knob", "src": "chosen", "owner": "stand-in", "round": "M3-draft",
                            "by": "stand-in", "note": "draft pick"})
        self.assertEqual(self.validate(w).returncode, 0)
        self.new(w)
        run("record", w, "R05", "--pick", self.label_of(w, "strong"), "--reason", "livelier", "--by", "human", ok=0)
        run("apply", w, "R05", ok=0)
        e = H.read_json(os.path.join(w, "spec", "sources.json"))["/rhythm/knobs/move_share"]
        self.assertEqual((e["round"], e["by"], e["owner"]), ("R05", "human", "human"))
        self.assertEqual(self.validate(w).returncode, 0)

    def test_person_replaces_a_stand_in_and_other_fields_stay(self):
        w = self.work()
        self.with_entry(w, {"kind": "knob", "src": "chosen", "owner": "calibration", "round": "R03",
                            "by": "stand-in", "lock": False, "range": [0.4, 0.9], "note": "stand-in picked"})
        self.new(w)
        run("record", w, "R05", "--pick", self.label_of(w, "strong"), "--reason", "livelier", "--by", "human", ok=0)
        run("apply", w, "R05", ok=0)
        e = H.read_json(os.path.join(w, "spec", "sources.json"))["/rhythm/knobs/move_share"]
        self.assertEqual((e["src"], e["round"], e["by"], e["owner"], e["note"]),
                         ("chosen", "R05", "human", "calibration", "livelier"))
        self.assertEqual((e["lock"], e["range"]), (False, [0.4, 0.9]))
        self.assertEqual(self.validate(w).returncode, 0)

    def test_spec_and_sources_elsewhere(self):
        w = self.work()
        self.new(w)
        other = os.path.join(self.d, "other")
        shutil.copytree(os.path.join(w, "spec"), other)
        run("record", w, "R05", "--pick", self.label_of(w, "strong"), "--by", "human", ok=0)
        run("apply", w, "R05", "--spec", os.path.join(other, "format.json"),
            "--sources", os.path.join(other, "sources.json"), ok=0)
        self.assertEqual(H.read_json(os.path.join(other, "format.json"))["rhythm"]["knobs"]["move_share"], 0.82)
        self.assertEqual(H.read_json(os.path.join(w, "spec", "format.json"))["rhythm"]["knobs"]["move_share"], 0.78)


class TestSourcesBy(unittest.TestCase):
    def test_by_enum(self):
        s = H.read_json(os.path.join(FORGE, "schema", "sources.schema.json"))
        self.assertEqual(s["entry"]["keys"]["by"]["enum"], ["human", "stand-in"])
        d = H.tmp(self, "vf-by-")
        src = H.read_json(os.path.join(SAMPLES, "flat2d-vertical.sources.json"))
        src["/rhythm/knobs/move_share"] = {"kind": "knob", "src": "chosen", "owner": "human", "round": "R05",
                                           "by": "robot"}
        put(os.path.join(d, "s.json"), src)
        p = subprocess.run([sys.executable, "-I", SPEC_PY, "validate", os.path.join(SAMPLES, "flat2d-vertical.json"),
                            "--sources", os.path.join(d, "s.json")], stdout=subprocess.PIPE, text=True, timeout=60)
        self.assertEqual(p.returncode, 1)
        self.assertIn("by", p.stdout)
        src["/rhythm/knobs/move_share"]["by"] = "stand-in"
        put(os.path.join(d, "s.json"), src)
        p = subprocess.run([sys.executable, "-I", SPEC_PY, "validate", os.path.join(SAMPLES, "flat2d-vertical.json"),
                            "--sources", os.path.join(d, "s.json")], stdout=subprocess.PIPE, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stdout)


@unittest.skipUnless(os.environ.get("VF_RENDER") == "1", "browser tests: set VF_RENDER=1")
class TestPickerBrowser(Base):
    def drive(self, page, *args, ok=0):
        p = subprocess.run(["node", DRIVE, page] + [str(a) for a in args], stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=180)
        if p.returncode != ok:
            raise AssertionError("picker_drive: exit %d\n%s\n%s" % (p.returncode, p.stdout, p.stderr))
        return p

    def test_local_and_artifact_routes_match_the_terminal(self):
        recs = []
        shots = os.environ.get("VF_PICKER_SHOTS") or self.d
        for route in ("local-html", "artifact", "terminal"):
            w = self.work("B-" + route)
            self.new(w, route=route)
            lab = self.label_of(w, "mid")
            page = os.path.join(self.rdir(w), "page", "index.html")
            answer = json.dumps({"type": "pick", "pick": lab, "note": "calmer"})
            if route == "local-html":
                out = os.path.join(self.d, "line.txt")
                p = self.drive(page, "--shot", os.path.join(shots, "picker-local.png"), "--answer", answer,
                               "--out", out)
                line = rt(out).strip()
                self.assertTrue(line.startswith("VF-ANSWER {"), line)
                self.assertIn(line, p.stdout)
                run("record", w, "R05", "--paste", line, "--by", "stand-in", "--basis", "saw the stills", ok=0)
            elif route == "artifact":
                out = os.path.join(self.d, "db.json")
                self.drive(page, "--shot", os.path.join(shots, "picker-artifact.png"), "--answer", answer,
                           "--fake-db", "--out", out)
                doc = H.read_json(out)
                self.assertEqual(doc["path"], "rounds/R05")
                self.assertEqual(doc["data"]["schema"], "round-answer/1")
                run("record", w, "R05", "--db-json", out, "--by", "stand-in", "--basis", "saw the stills", ok=0)
            else:
                run("record", w, "R05", "--pick", lab, "--note", "calmer", "--by", "stand-in",
                    "--basis", "saw the stills", ok=0)
            recs.append(os.path.join(self.rdir(w), "record.json"))
        p = run("same", *recs)
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_korean_default_ask_uses_korean_dimension_words(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("round_mod", ROUND)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual(mod.default_ask("ko", "caption_hold"), "가장 마음에 드는 자막 유지 시간")
        self.assertEqual(mod.default_ask("ko", "unlisted_dim"), "가장 마음에 드는 unlisted_dim")
        self.assertEqual(mod.default_ask("en", "caption_hold"), "the caption_hold you like best")

    def test_korean_page_speaks_korean(self):
        w = self.work()                              # meta.lang ko
        self.new(w)
        page = os.path.join(self.rdir(w), "page", "index.html")
        p = self.drive(page, "--answer", json.dumps({"type": "none", "note": ""}), ok=1)
        self.assertIn("무엇이 문제인지", p.stderr)

    def test_rank_mix_none_and_mobile_width(self):
        w = self.work()
        self.new(w)
        page = os.path.join(self.rdir(w), "page", "index.html")
        for ans, check in ((({"type": "rank", "rank": ["C", "A", "B"], "note": ""}),
                            lambda a: self.assertEqual(a["rank"], ["C", "A", "B"])),
                           ({"type": "mix", "mix": [{"from": "A", "what": "the start"},
                                                    {"from": "C", "what": "the end"}], "note": "x"},
                            lambda a: self.assertEqual(a["mix"], [{"from": "A", "what": "the start"},
                                                                  {"from": "C", "what": "the end"}])),
                           ({"type": "none", "note": "all too busy"},
                            lambda a: self.assertEqual(a["note"], "all too busy")),
                           ({"type": "as_is", "note": ""}, lambda a: self.assertEqual(a["type"], "as_is"))):
            out = os.path.join(self.d, "line.txt")
            self.drive(page, "--shot", os.path.join(self.d, "m.png"), "--width", 390, "--height", 844,
                       "--answer", json.dumps(ans), "--out", out)
            got = json.loads(rt(out).strip()[len("VF-ANSWER "):])
            self.assertEqual(got["type"], ans["type"])
            self.assertEqual(got["round"], "R05")
            check(got)
        self.assertTrue(os.path.getsize(os.path.join(self.d, "m.png")) > 1000)


if __name__ == "__main__":
    unittest.main()
