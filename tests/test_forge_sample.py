"""video-forge sample.py: patch over a spec, window choice, dry-run command lines, side-by-side on synthetic clips.

The real render test runs only with VF_RENDER=1 (engine sample spec, timeline and scene; 1-2 s at scale 0.25).
"""
import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import unittest

from tests import helpers as H

VF = os.path.join(H.REPO, "skills", "video-forge")
SCRIPT = os.path.join(VF, "scripts", "sample.py")
SAMPLES = os.path.join(VF, "engine", "samples")
SPEC = os.path.join(SAMPLES, "specs", "flat2d-vertical.json")
TIMELINE = os.path.join(SAMPLES, "timelines", "sample.json")
SCENE = os.path.join(SAMPLES, "scenes", "flat2d", "all.js")
HAVE_FF = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
HAVE_NUMPY = importlib.util.find_spec("numpy") is not None
HAVE_UV = shutil.which("uv") is not None


def load():
    spec = importlib.util.spec_from_file_location("forge_sample", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


S = load()


def run(*args, env=None, timeout=600):
    e = dict(os.environ, **env) if env else None
    return subprocess.run([sys.executable, "-I", SCRIPT] + [str(a) for a in args], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, env=e, timeout=timeout)


def write_json(folder, name, obj):
    p = os.path.join(folder, name)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f)
    return p


def probe(path, entries):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", entries, "-of", "json", path],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


class Patch(unittest.TestCase):
    def test_replace_nested_and_array(self):
        spec = {"a": {"b": 1, "c": [1, 2, 3]}, "x~y": {"p/q": 0}}
        out = S.apply_patch(spec, {"/a/b": 5, "/a/c/1": 9, "/x~0y/p~1q": 7})
        self.assertEqual(out, {"a": {"b": 5, "c": [1, 9, 3]}, "x~y": {"p/q": 7}})
        self.assertEqual(spec["a"]["b"], 1, "the base spec must not change")

    def test_new_leaf_under_existing_object_is_added(self):
        self.assertEqual(S.apply_patch({"a": {}}, {"/a/n": 2}), {"a": {"n": 2}})

    def test_missing_parent_and_bad_pointers(self):
        for bad in ({"/nope/x": 1}, {"a/b": 1}, {"/a/c/7": 1}, {"/a/c/x": 1}, {"/a/b/z": 1}, {"": 1}):
            with self.assertRaises(S.SampleError, msg=bad):
                S.apply_patch({"a": {"b": 1, "c": [1]}}, bad)

    def test_cli_missing_path_and_failed_check_exit_2(self):
        d = H.tmp(self, "vf-sample-")
        common = ["sample", "--spec", SPEC, "--timeline", TIMELINE, "--scene", SCENE, "--dry-run"]
        r = run(*common, "--patch", write_json(d, "p1.json", {"/rhythm/nope/x": 1}), "--out", os.path.join(d, "o1"))
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("/rhythm/nope/x", r.stderr)
        r = run(*common, "--patch", write_json(d, "p2.json", {"/rhythm/knobs/move_share": 7}), "--out", os.path.join(d, "o2"))
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("move_share", r.stdout + r.stderr)
        r = run(*common, "--patch", write_json(d, "p3.json", [1, 2]), "--out", os.path.join(d, "o3"))
        self.assertEqual(r.returncode, 2, r.stderr)

    def test_patched_spec_is_written_and_valid(self):
        d = H.tmp(self, "vf-sample-")
        out = os.path.join(d, "o")
        args = S.parse(["sample", "--spec", SPEC, "--timeline", TIMELINE, "--scene", SCENE, "--out", out,
                        "--patch", write_json(d, "p.json", {"/rhythm/knobs/move_share": 0.5})])
        spec = S.prepare_spec(args.spec, S.read_patch(args.patch), out, dry=False)
        with open(os.path.join(out, "format.json"), encoding="utf-8") as f:
            written = json.load(f)
        self.assertEqual(written["rhythm"]["knobs"]["move_share"], 0.5)
        self.assertEqual(spec, written)


class Window(unittest.TestCase):
    def tl(self, cuts, dur, fps=30):
        edges = [0.0] + cuts + [dur]
        return {"fps": fps, "duration": dur,
                "scenes": [{"start": a, "end": b} for a, b in zip(edges, edges[1:])]}

    def test_middle_window_with_two_cuts_is_kept(self):
        w = S.choose_window(self.tl([20, 30, 40, 50], 70), 28)
        self.assertEqual((w["from"], w["to"]), (21.0, 49.0))
        self.assertEqual(w["chosen_by"], "middle")
        self.assertEqual(w["cuts_inside"], [30, 40])
        self.assertEqual(w["warnings"], [])

    def test_window_moves_to_take_two_cuts(self):
        # middle window 31-59 holds one cut (40); cuts 5, 14 and 40 -> the nearest window holding two takes 14 and 40
        w = S.choose_window(self.tl([5, 14, 40], 90), 28)
        self.assertEqual(w["chosen_by"], "moved")
        self.assertGreaterEqual(len(w["cuts_inside"]), 2)
        self.assertAlmostEqual(w["to"] - w["from"], 28.0, places=6)
        self.assertLess(w["from"], 14 - 0.4)
        self.assertGreater(w["to"], 40 + 0.4)
        self.assertEqual(w["warnings"], [])

    def test_no_window_with_two_cuts_falls_back_to_middle_with_warning(self):
        w = S.choose_window(self.tl([10, 80], 90), 28)
        self.assertEqual((w["from"], w["to"], w["chosen_by"]), (31.0, 59.0, "middle"))
        self.assertTrue(w["warnings"])

    def test_short_timeline_is_taken_whole(self):
        w = S.choose_window(self.tl([3, 6], 9), 28)
        self.assertEqual((w["from"], w["to"]), (0.0, 9.0))
        self.assertEqual(w["cuts_inside"], [3, 6])

    def test_window_snaps_to_frames(self):
        w = S.choose_window(self.tl([5, 14.01, 40], 90.5, fps=30), 28)
        self.assertAlmostEqual(w["from"] * 30, round(w["from"] * 30), places=6)

    def test_given_window_is_checked(self):
        t = self.tl([3, 6], 9)
        self.assertEqual(S.given_window(t, 2, 5)["cuts_inside"], [3])
        for a, b in ((5, 2), (-1, 3), (2, 12)):
            with self.assertRaises(S.SampleError):
                S.given_window(t, a, b)

    def test_auto_stills_are_four_inside_the_window(self):
        self.assertEqual(S.auto_stills({"from": 10.0, "to": 18.0}), [11.0, 13.0, 15.0, 17.0])


class DryRun(unittest.TestCase):
    def setUp(self):
        self.d = H.tmp(self, "vf-sample-")

    def lines(self, r):
        self.assertEqual(r.returncode, 0, r.stderr)
        return [shlex.split(x) for x in r.stdout.splitlines() if x.strip()]

    def test_video_command(self):
        out = os.path.join(self.d, "o")
        cmds = self.lines(run("sample", "--spec", SPEC, "--timeline", TIMELINE, "--scene", SCENE, "--out", out,
                              "--engine-dir", "/x/engine", "--first-frame", "warn", "--dry-run"))
        self.assertEqual(len(cmds), 1)
        c = cmds[0]
        self.assertEqual(c[:3], ["node", os.path.join(VF, "scripts", "render.js"), "video"])
        opt = dict(zip(c[3::2], c[4::2]))
        self.assertEqual(opt["--spec"], os.path.join(out, "format.json"))
        self.assertEqual(opt["--out"], os.path.join(out, "sample.mp4"))
        self.assertEqual((opt["--from"], opt["--to"], opt["--scale"]), ("0", "9", "0.5"))
        self.assertEqual((opt["--engine-dir"], opt["--first-frame"]), ("/x/engine", "warn"))
        self.assertFalse(os.path.exists(out), "a dry run writes nothing")

    def test_stills_auto_and_given(self):
        out = os.path.join(self.d, "o")
        c = self.lines(run("sample", "--spec", SPEC, "--timeline", TIMELINE, "--scene", SCENE, "--out", out,
                           "--from", "1", "--to", "5", "--stills", "auto", "--dry-run"))[0]
        opt = dict(zip(c[3::2], c[4::2]))
        self.assertEqual(c[2], "stills")
        self.assertEqual(opt["--at"], "1.5,2.5,3.5,4.5")
        self.assertEqual(opt["--out"], os.path.join(out, "stills"))
        self.assertEqual(opt["--scale"], "1")
        c = self.lines(run("sample", "--spec", SPEC, "--timeline", TIMELINE, "--scene", SCENE, "--out", out,
                           "--stills", "1,2.5,4,8", "--scale", "0.25", "--dry-run"))[0]
        opt = dict(zip(c[3::2], c[4::2]))
        self.assertEqual((opt["--at"], opt["--scale"]), ("1,2.5,4,8", "0.25"))
        r = run("sample", "--spec", SPEC, "--timeline", TIMELINE, "--scene", SCENE, "--out", out,
                "--stills", "1,x", "--dry-run")
        self.assertEqual(r.returncode, 2)

    def test_narration_adds_cut_and_mix(self):
        out = os.path.join(self.d, "o")
        nar, mus = write_json(self.d, "n.wav", {}), write_json(self.d, "m.mp3", {})
        cmds = self.lines(run("sample", "--spec", SPEC, "--timeline", TIMELINE, "--scene", SCENE, "--out", out,
                              "--from", "2", "--to", "6", "--narration", nar, "--music", mus, "--dry-run"))
        self.assertEqual([c[0] for c in cmds[1:3]], ["ffmpeg", "ffmpeg"])
        self.assertIn(nar, cmds[1])
        self.assertIn("2", cmds[1])
        self.assertIn(mus, cmds[2])
        mix = cmds[3]
        self.assertEqual(mix[2], os.path.join(VF, "scripts", "mix.py"))
        self.assertEqual(mix[3:6], [os.path.join(out, "sample.mp4"), os.path.join(out, "narration.window.wav"),
                                    os.path.join(out, "sample.mixed.mp4")])
        self.assertIn("--music", mix)
        self.assertEqual(mix[mix.index("--spec") + 1], os.path.join(out, "format.json"))

    def test_bad_inputs(self):
        out = os.path.join(self.d, "o")
        base = ["sample", "--spec", SPEC, "--timeline", TIMELINE, "--out", out, "--dry-run"]
        self.assertEqual(run(*base, "--scene", os.path.join(self.d, "none.js")).returncode, 2)
        self.assertEqual(run(*base, "--scene", SCENE, "--from", "1").returncode, 2)
        self.assertEqual(run(*base, "--scene", SCENE, "--music", SCENE).returncode, 2)
        self.assertEqual(run(*base, "--scene", SCENE, "--from", "1", "--to", "30").returncode, 2)

    def test_variants_run_one_after_another(self):
        out = os.path.join(self.d, "v")
        pa = write_json(self.d, "a.json", {"/rhythm/knobs/move_share": 0.3})
        pb = write_json(self.d, "b.json", {"/rhythm/knobs/move_share": 0.9})
        cmds = self.lines(run("variants", "--spec", SPEC, "--timeline", TIMELINE, "--scene", SCENE, "--out", out,
                              "--patch", "A=" + pa, "B=" + pb, "--stills", "auto", "--dry-run"))
        self.assertEqual(len(cmds), 2)
        self.assertEqual([dict(zip(c[3::2], c[4::2]))["--out"] for c in cmds],
                         [os.path.join(out, "A", "stills"), os.path.join(out, "B", "stills")])
        for bad in (["A=" + pa, "A=" + pb], ["A" + pa], ["a b=" + pa]):
            r = run("variants", "--spec", SPEC, "--timeline", TIMELINE, "--scene", SCENE, "--out", out,
                    "--patch", *bad, "--dry-run")
            self.assertEqual(r.returncode, 2, bad)


@unittest.skipUnless(HAVE_FF, "ffmpeg and ffprobe needed")
class SideBySide(unittest.TestCase):
    def setUp(self):
        self.d = H.tmp(self, "vf-sbs-")

    def still(self, name, colour, size="90x160"):
        p = os.path.join(self.d, name)
        H.ff("-f", "lavfi", "-i", "color=c=%s:s=%s" % (colour, size), "-frames:v", "1", p)
        return p

    def pixel(self, png, x, y):
        out = subprocess.run(["ffmpeg", "-v", "error", "-i", png, "-vf", "crop=1:1:%d:%d" % (x, y), "-f", "rawvideo",
                              "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
        return tuple(out[:3])

    def test_stills_sheet_rows_in_order(self):
        folder = os.path.join(self.d, "A", "stills")
        os.makedirs(folder)
        for i in range(4):
            shutil.move(self.still("a%d.png" % i, "red"), os.path.join(folder, "t%d.png" % i))
        b = [self.still("b%d.png" % i, "blue", size="180x320") for i in range(4)]
        out = os.path.join(self.d, "sheet.png")
        r = run("side-by-side", "stills", "--out", out, "--height", "160",
                "A=" + os.path.join(self.d, "A"), "B=" + ",".join(b))
        self.assertEqual(r.returncode, 0, r.stderr)
        st = probe(out, "stream=width,height")["streams"][0]
        self.assertEqual((st["width"], st["height"]), (360, 320))
        self.assertGreater(self.pixel(out, 10, 10)[0], 200)
        self.assertGreater(self.pixel(out, 10, 200)[2], 200)
        with open(os.path.join(self.d, "sheet.json"), encoding="utf-8") as f:
            sheet = json.load(f)
        self.assertEqual([row["label"] for row in sheet["rows"]], ["A", "B"])
        self.assertEqual(sheet["rows"][1]["files"], b)
        self.assertEqual(len(sheet["rows"][0]["files"]), 4)

    def test_video_side_by_side(self):
        a = H.lavfi_video(os.path.join(self.d, "a.mp4"), "color=c=red:s=90x160:r=30", 1, audio="sine=f=440:d=1")
        b = H.lavfi_video(os.path.join(self.d, "b.mp4"), "color=c=blue:s=180x320:r=30", 1, audio="sine=f=880:d=1")
        out = os.path.join(self.d, "side.mp4")
        r = run("side-by-side", "video", "--out", out, "A=" + a, "B=" + b)
        self.assertEqual(r.returncode, 0, r.stderr)
        streams = probe(out, "stream=codec_type,width,height")["streams"]
        v = [s for s in streams if s["codec_type"] == "video"][0]
        self.assertEqual((v["width"], v["height"]), (180, 160))
        self.assertEqual(sum(s["codec_type"] == "audio" for s in streams), 1)
        with open(os.path.join(self.d, "side.json"), encoding="utf-8") as f:
            self.assertEqual([c["label"] for c in json.load(f)["columns"]], ["A", "B"])

    @unittest.skipUnless(HAVE_NUMPY or HAVE_UV, "numpy (or uv) needed for sound_kit ab")
    def test_audio_joined(self):
        a, b = os.path.join(self.d, "a.wav"), os.path.join(self.d, "b.wav")
        H.ff("-f", "lavfi", "-i", "sine=f=440:d=1", a)
        H.ff("-f", "lavfi", "-i", "sine=f=660:d=1", b)
        out = os.path.join(self.d, "ab.wav")
        r = run("side-by-side", "audio", "--out", out, "A=" + a, "B=" + b)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(self.d, "ab.json"), encoding="utf-8") as f:
            cues = json.load(f)
        self.assertEqual([c["label"] for c in cues], ["A", "B"])
        self.assertGreater(float(probe(out, "format=duration")["format"]["duration"]), 2.4)

    def test_bad_items(self):
        out = os.path.join(self.d, "sheet.png")
        self.assertEqual(run("side-by-side", "stills", "--out", out, "A").returncode, 2)
        self.assertEqual(run("side-by-side", "stills", "--out", out, "A=" + self.d).returncode, 2)
        self.assertEqual(run("side-by-side", "video", "--out", os.path.join(self.d, "s.mp4"),
                             "A=" + os.path.join(self.d, "no.mp4")).returncode, 2)

    def test_no_ffmpeg_is_exit_3(self):
        empty = os.path.join(self.d, "bin")
        os.makedirs(empty)
        a = self.still("a.png", "red")
        r = run("side-by-side", "stills", "--out", os.path.join(self.d, "s.png"), "A=" + a, env={"PATH": empty})
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn("ffmpeg", r.stderr)


@unittest.skipUnless(os.environ.get("VF_RENDER") == "1", "browser tests: set VF_RENDER=1")
class RealRender(unittest.TestCase):
    def test_stills_video_and_mix(self):
        d = H.tmp(self, "vf-sample-render-")
        patch = write_json(d, "p.json", {"/rhythm/knobs/move_share": 0.5})
        out = os.path.join(d, "st")
        r = run("sample", "--spec", SPEC, "--patch", patch, "--timeline", TIMELINE, "--scene", SCENE, "--out", out,
                "--from", "2", "--to", "4", "--stills", "auto", "--scale", "0.25")
        self.assertEqual(r.returncode, 0, r.stderr)
        stills = sorted(os.listdir(os.path.join(out, "stills")))
        self.assertEqual(len([s for s in stills if s.endswith(".png")]), 4, stills)
        st = probe(os.path.join(out, "stills", stills[0]), "stream=width,height")["streams"][0]
        self.assertEqual((st["width"], st["height"]), (270, 480))
        with open(os.path.join(out, "sample.json"), encoding="utf-8") as f:
            rec = json.load(f)
        self.assertEqual(rec["window"]["from"], 2)
        self.assertEqual(len(rec["files"]), 4)
        self.assertIn("render", rec["seconds"])

        nar = os.path.join(d, "n.wav")
        H.ff("-f", "lavfi", "-i", "sine=f=300:d=9", nar)
        out = os.path.join(d, "v")
        r = run("sample", "--spec", SPEC, "--timeline", TIMELINE, "--scene", SCENE, "--out", out,
                "--from", "2.5", "--to", "4", "--scale", "0.25", "--narration", nar)
        self.assertEqual(r.returncode, 0, r.stderr)
        v = probe(os.path.join(out, "sample.mixed.mp4"), "stream=codec_type,width,height:format=duration")
        vid = [s for s in v["streams"] if s["codec_type"] == "video"][0]
        self.assertEqual((vid["width"], vid["height"]), (270, 480))
        self.assertTrue(any(s["codec_type"] == "audio" for s in v["streams"]))
        self.assertAlmostEqual(float(v["format"]["duration"]), 1.5, delta=0.15)


if __name__ == "__main__":
    unittest.main()
