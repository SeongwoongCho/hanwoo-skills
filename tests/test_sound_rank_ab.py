"""sound_kit.py voice-rank (hand-made voice results) and ab (three synthetic clips joined)."""
import array
import json
import math
import os
import unittest
import wave

from tests import helpers as H


def voice_result(label, f0=200.0, iqr=4.0, rate=6.0, pause=0.10, bright=1500.0):
    """A `voice` result with only the keys voice-rank reads."""
    return {"label": label, "f0": {"median_hz": f0, "iqr_semitones": iqr},
            "rate": {"chars_per_s_speaking": rate, "chars_per_s_total": rate * 0.9},
            "pauses": {"share": pause}, "brightness": {"centroid_hz": bright}}


class VoiceRankTest(unittest.TestCase):
    def write(self, folder, name, obj):
        path = os.path.join(folder, name + ".json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        return path

    def setUp(self):
        d = H.tmp(self)
        self.target = self.write(d, "target", voice_result("target"))
        self.near = self.write(d, "near", voice_result("near", f0=205.0))                 # 0.43 semitones up
        self.high = self.write(d, "high", voice_result("high", f0=240.0))                 # 3.16 semitones up
        fast = voice_result("fast", rate=7.5)                                             # 25% faster
        fast["brightness"]["centroid_hz"] = None                                          # and no brightness
        self.fast = self.write(d, "fast", fast)

    def test_order_items_and_missing(self):
        d = H.run_json("sound_kit.py", "voice-rank", "--target", self.target, self.high, self.fast, self.near)
        self.assertEqual(d["measurer"]["name"], "video-measure")
        self.assertEqual([r["label"] for r in d["ranking"]], ["near", "fast", "high"])
        self.assertEqual([r["rank"] for r in d["ranking"]], [1, 2, 3])
        near, fast, high = d["ranking"]
        self.assertAlmostEqual(near["items"]["f0"]["diff"], 12 * math.log(205.0 / 200.0, 2), places=3)
        self.assertEqual(near["items"]["f0"]["unit"], "semitones")
        self.assertEqual(near["missing"], [])
        # default weights f0=1 range=0.5 rate=1 pause=0.5 bright=0.5 (sum 3.5); scales 1 st, 1 st, 10%, 0.05, 0.25 oct
        self.assertAlmostEqual(near["distance"], 12 * math.log(205.0 / 200.0, 2) / 3.5, places=3)
        self.assertAlmostEqual(high["distance"], 12 * math.log(240.0 / 200.0, 2) / 3.5, places=3)
        self.assertEqual(fast["missing"], ["bright"])
        self.assertNotIn("bright", fast["items"])
        self.assertAlmostEqual(fast["items"]["rate"]["diff"], 0.25, places=3)
        self.assertAlmostEqual(fast["distance"], (0.25 / 0.10) / 3.0, places=3)          # bright's weight drops out

    def test_weights_change_the_order(self):
        d = H.run_json("sound_kit.py", "voice-rank", "--target", self.target, self.high, self.fast, self.near,
                       "--weights", "f0=0,rate=4")
        # f0 no longer counts, so "high" and "near" tie at 0 (ties go by label); "fast" is 2.5 steps * 4 / 5
        self.assertEqual([r["label"] for r in d["ranking"]], ["high", "near", "fast"])
        self.assertAlmostEqual(d["ranking"][2]["distance"], 2.0, places=3)
        self.assertIn("f0", d["ranking"][0]["items"])
        self.assertEqual(d["weights"]["f0"], 0.0)
        self.assertEqual(d["weights"]["pause"], 0.5)

    def test_bad_input(self):
        r = H.run_script("sound_kit.py", "voice-rank", "--target", self.target, self.near, "--weights", "pitch=1", ok=False)
        self.assertEqual(r.returncode, 2)
        self.assertIn("--weights", r.stderr)
        not_voice = self.write(os.path.dirname(self.target), "other", {"bands": {}})
        r = H.run_script("sound_kit.py", "voice-rank", "--target", self.target, not_voice, ok=False)
        self.assertEqual(r.returncode, 2)
        self.assertIn("not a `voice` result", r.stderr)


def rms_db(samples):
    return 10.0 * math.log10(sum(s * s for s in samples) / float(len(samples)) / (32768.0 ** 2) + 1e-12)


class AbTest(unittest.TestCase):
    CLIPS = [("quiet", 1.0, 0.05), ("mid", 1.5, 0.2), ("loud", 2.0, 0.5)]        # label, seconds, amplitude

    def make_clips(self, folder):
        items = []
        for label, seconds, amp in self.CLIPS:
            path = os.path.join(folder, label + ".wav")
            H.ff("-f", "lavfi", "-i", "aevalsrc='%g*sin(2*PI*440*t)':s=22050:d=%g" % (amp, seconds), path)
            items.append("%s=%s" % (label, path))
        return items

    def test_join_cues_and_loudness(self):
        folder = H.tmp(self)
        out = os.path.join(folder, "ab.wav")
        r = H.run_script("sound_kit.py", "ab", *self.make_clips(folder), "-o", out)
        self.assertIn("cue sheet", r.stdout)
        cues = H.read_json(os.path.join(folder, "ab.json"))
        self.assertEqual([c["label"] for c in cues], ["quiet", "mid", "loud"])
        want, t = [], 0.0
        for _, seconds, _ in self.CLIPS:
            want.append((t, t + seconds))
            t += seconds + 0.6
        for c, (start, end) in zip(cues, want):
            self.assertAlmostEqual(c["start"], start, delta=0.02)
            self.assertAlmostEqual(c["end"], end, delta=0.02)
        with wave.open(out, "rb") as w:
            self.assertEqual((w.getframerate(), w.getnchannels(), w.getsampwidth()), (44100, 1, 2))
            self.assertAlmostEqual(w.getnframes() / 44100.0, 4.5 + 2 * 0.6, delta=0.02)
            data = array.array("h")
            data.frombytes(w.readframes(w.getnframes()))
        levels = [rms_db(data[int((c["start"] + 0.1) * 44100):int((c["end"] - 0.1) * 44100)]) for c in cues]
        self.assertLess(max(levels) - min(levels), 1.0, levels)             # 20 dB apart going in, equal coming out
        gap = data[int((cues[0]["end"] + 0.1) * 44100):int((cues[1]["start"] - 0.1) * 44100)]
        self.assertLess(rms_db(gap), -80.0)                                 # silence between clips

    def test_options_and_errors(self):
        folder = H.tmp(self)
        items = self.make_clips(folder)
        out = os.path.join(folder, "pair.wav")
        H.run_script("sound_kit.py", "ab", items[0], items[1], "-o", out, "--gap", "1.0", "--sr", "16000", "--lufs", "-23")
        cues = H.read_json(os.path.join(folder, "pair.json"))
        self.assertAlmostEqual(cues[1]["start"], 2.0, delta=0.02)
        with wave.open(out, "rb") as w:
            self.assertEqual(w.getframerate(), 16000)
        for bad in (["quiet.wav", "-o", out], [items[0], "-o", os.path.join(folder, "x.mp3")],
                    ["a=" + os.path.join(folder, "nope.wav"), "-o", out]):
            r = H.run_script("sound_kit.py", "ab", *bad, ok=False)
            self.assertEqual(r.returncode, 2, bad)
            self.assertTrue(r.stderr.startswith("error: "), r.stderr)


class RankAbGuardTest(unittest.TestCase):
    """Inputs that cannot be measured or compared: say so, never print a confident number."""

    def write(self, name, obj):
        path = os.path.join(self.dir, name + ".json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        return path

    def setUp(self):
        self.dir = H.tmp(self)
        self.target = self.write("target", voice_result("target"))

    def unmeasured(self, label):
        return {"label": label, "f0": {"median_hz": None, "iqr_semitones": None},
                "rate": {"chars_per_s_speaking": None, "chars_per_s_total": None},
                "pauses": {"share": None}, "brightness": {"centroid_hz": None},
                "unmeasured": "the audio is silent"}

    def test_unmeasured_candidate_goes_last_without_a_distance(self):
        gone = self.write("gone", self.unmeasured("gone"))
        near = self.write("near", voice_result("near", f0=205.0))
        far = self.write("far", voice_result("far", f0=240.0))
        d = H.run_json("sound_kit.py", "voice-rank", "--target", self.target, gone, far, near)
        self.assertEqual([r["label"] for r in d["ranking"]], ["near", "far", "gone"])
        last = d["ranking"][2]
        self.assertIsNone(last["distance"])
        self.assertIsNone(last["rank"])
        self.assertEqual(last["unmeasured"], "the audio is silent")
        self.assertEqual(last["compared"], 0)
        self.assertEqual(d["ranking"][0]["rank"], 1)
        r = H.run_script("sound_kit.py", "voice-rank", "--target", self.target, gone, near)
        self.assertIn("not ranked", r.stdout)

    def test_unmeasured_target_ranks_nothing(self):
        t = self.write("t", self.unmeasured("t"))
        near = self.write("near", voice_result("near"))
        d = H.run_json("sound_kit.py", "voice-rank", "--target", t, near)
        self.assertEqual(d["unmeasured"], "the target has no measured value to compare with: the audio is silent")
        self.assertIsNone(d["ranking"][0]["distance"])

    def test_warnings_for_a_single_candidate_and_uneven_items(self):
        near = self.write("near", voice_result("near", f0=205.0))
        d = H.run_json("sound_kit.py", "voice-rank", "--target", self.target, near)
        self.assertTrue(any("only one candidate" in w for w in d["warnings"]), d["warnings"])
        self.assertEqual(d["ranking"][0]["compared"], 5)
        fast = voice_result("fast", rate=7.5)
        fast["brightness"]["centroid_hz"] = None
        fast["pauses"]["share"] = None
        fastp = self.write("fast", fast)
        other = self.write("other", voice_result("other", f0=230.0))
        d = H.run_json("sound_kit.py", "voice-rank", "--target", self.target, fastp, other)
        self.assertTrue(any("not compared on the same items" in w for w in d["warnings"]), d["warnings"])
        self.assertEqual(d["ranking"][0]["compared"] + d["ranking"][1]["compared"], 8)

    def test_different_pitch_engine_or_scope_is_warned(self):
        t = voice_result("t")
        t["pitch_engine"], t["with_words"] = "praat", True
        c = voice_result("c", f0=205.0)
        c["pitch_engine"], c["with_words"] = "autocorr", False
        d = H.run_json("sound_kit.py", "voice-rank", "--target", self.write("t2", t), self.write("c", c),
                       self.write("c2", voice_result("c2", f0=210.0)))
        self.assertTrue(any("pitch engine" in w for w in d["warnings"]), d["warnings"])
        self.assertTrue(any("--words" in w for w in d["warnings"]), d["warnings"])

    def test_not_an_object(self):
        listy = self.write("listy", ["f0"])
        r = H.run_script("sound_kit.py", "voice-rank", "--target", self.target, listy, ok=False)
        self.assertEqual(r.returncode, 2)
        self.assertIn("not a `voice` result", r.stderr)

    def test_ab_needs_two_distinct_labels_and_warns_on_same_file_and_length(self):
        folder = self.dir
        a = os.path.join(folder, "a.wav")
        long_ = os.path.join(folder, "long.wav")
        H.ff("-f", "lavfi", "-i", "aevalsrc='0.2*sin(2*PI*440*t)':s=22050:d=1", a)
        H.ff("-f", "lavfi", "-i", "aevalsrc='0.2*sin(2*PI*440*t)':s=22050:d=4", long_)
        out = os.path.join(folder, "o.wav")
        r = H.run_script("sound_kit.py", "ab", "a=" + a, "-o", out, ok=False)
        self.assertEqual((r.returncode, r.stderr.startswith("error: ")), (2, True))
        r = H.run_script("sound_kit.py", "ab", "x=" + a, "x=" + long_, "-o", out, ok=False)
        self.assertEqual((r.returncode, r.stderr.startswith("error: ")), (2, True))
        self.assertIn("twice", r.stderr)
        r = H.run_script("sound_kit.py", "ab", "x=" + a, "y=" + a, "-o", out)
        self.assertIn("note: x and y are the same file", r.stdout)
        r = H.run_script("sound_kit.py", "ab", "x=" + a, "y=" + long_, "-o", out)
        self.assertIn("lengths differ", r.stdout)
        for bad in (["--gap", "-1"], ["--sr", "0"]):
            r = H.run_script("sound_kit.py", "ab", "x=" + a, "y=" + long_, "-o", out, *bad, ok=False)
            self.assertEqual(r.returncode, 2, bad)

    def test_ab_silent_clip_is_noted_not_boosted(self):
        quiet = os.path.join(self.dir, "silent.wav")
        talk = os.path.join(self.dir, "talk.wav")
        H.ff("-f", "lavfi", "-i", "anullsrc=r=22050:cl=mono", "-t", "1", quiet)
        H.ff("-f", "lavfi", "-i", "aevalsrc='0.2*sin(2*PI*440*t)':s=22050:d=1", talk)
        out = os.path.join(self.dir, "s.wav")
        r = H.run_script("sound_kit.py", "ab", "silent=" + quiet, "talk=" + talk, "-o", out)
        self.assertIn("note: silent: loudness could not be measured", r.stdout)
        cues = H.read_json(os.path.join(self.dir, "s.json"))
        self.assertEqual(cues[0]["gain_db"], 0.0)
        self.assertIsNone(cues[0]["lufs_in"])

    def test_ab_error_text_matches_the_cause(self):
        a = os.path.join(self.dir, "a.wav")
        H.ff("-f", "lavfi", "-i", "aevalsrc='0.2*sin(2*PI*440*t)':s=22050:d=1", a)
        out = os.path.join(self.dir, "e.wav")
        r = H.run_script("sound_kit.py", "ab", "quiet.wav", "-o", out, ok=False)
        self.assertIn("bad clip", r.stderr)
        r = H.run_script("sound_kit.py", "ab", "a=" + os.path.join(self.dir, "nope.wav"), "-o", out, ok=False)
        self.assertIn("no such file", r.stderr)
        r = H.run_script("sound_kit.py", "ab", "a=" + a, "-o", out, ok=False)
        self.assertIn("at least two", r.stderr)


class RankAbReviewTest(unittest.TestCase):
    def setUp(self):
        self.dir = H.tmp(self)

    def write(self, name, obj):
        path = os.path.join(self.dir, name + ".json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        return path

    def read_wav(self, path):
        with wave.open(path, "rb") as w:
            data = array.array("h")
            data.frombytes(w.readframes(w.getnframes()))
            return data, w.getframerate()

    def test_ab_stereo_and_mono_of_the_same_sound_match(self):
        mono = os.path.join(self.dir, "mono.wav")
        stereo = os.path.join(self.dir, "stereo.wav")
        tone = "0.1*sin(2*PI*440*t)"
        H.ff("-f", "lavfi", "-i", "aevalsrc='%s':s=22050:d=2" % tone, mono)
        H.ff("-f", "lavfi", "-i", "aevalsrc='%s|%s':s=22050:d=2" % (tone, tone), stereo)
        out = os.path.join(self.dir, "ms.wav")
        H.run_script("sound_kit.py", "ab", "mono=" + mono, "stereo=" + stereo, "-o", out)
        cues = H.read_json(os.path.join(self.dir, "ms.json"))
        data, sr = self.read_wav(out)
        levels = [rms_db(data[int((c["start"] + 0.2) * sr):int((c["end"] - 0.2) * sr)]) for c in cues]
        self.assertLess(abs(levels[0] - levels[1]), 0.5, levels)

    def test_ab_never_overwrites_an_input(self):
        a = os.path.join(self.dir, "a.wav")
        b = os.path.join(self.dir, "b.wav")
        H.ff("-f", "lavfi", "-i", "aevalsrc='0.2*sin(2*PI*440*t)':s=22050:d=1", a)
        H.ff("-f", "lavfi", "-i", "aevalsrc='0.2*sin(2*PI*330*t)':s=22050:d=1", b)
        with open(a, "rb") as f:
            before = f.read()
        r = H.run_script("sound_kit.py", "ab", "a=" + a, "b=" + b, "-o", a, ok=False)
        self.assertEqual(r.returncode, 2)
        with open(a, "rb") as f:
            self.assertEqual(f.read(), before)
        sheet = os.path.join(self.dir, "a.json")                       # the cue sheet's path is protected too
        with open(sheet, "w") as f:
            f.write("{}")
        r = H.run_script("sound_kit.py", "ab", "a=" + a, "j=" + sheet, "-o", os.path.join(self.dir, "a.wav"), ok=False)
        self.assertEqual(r.returncode, 2)

    def test_ab_failure_leaves_no_output(self):
        a = os.path.join(self.dir, "a.wav")
        bad = os.path.join(self.dir, "bad.wav")
        H.ff("-f", "lavfi", "-i", "aevalsrc='0.2*sin(2*PI*440*t)':s=22050:d=1", a)
        with open(bad, "wb") as f:
            f.write(b"not audio at all")
        out = os.path.join(self.dir, "o.wav")
        r = H.run_script("sound_kit.py", "ab", "a=" + a, "bad=" + bad, "-o", out, ok=False)
        self.assertEqual(r.returncode, 2)
        self.assertFalse(os.path.exists(out))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "o.json")))
        self.assertEqual(sorted(os.listdir(self.dir)), ["a.wav", "bad.wav"])

    def test_ab_peak_ceiling_and_lowering_note(self):
        peaky = os.path.join(self.dir, "peaky.wav")
        loud = os.path.join(self.dir, "loud.wav")
        H.ff("-f", "lavfi", "-i", "aevalsrc='0.05*sin(2*PI*440*t)':s=22050:d=1", peaky)
        H.ff("-f", "lavfi", "-i", "aevalsrc='0.9*sin(2*PI*440*t)':s=22050:d=1", loud)
        out = os.path.join(self.dir, "p.wav")
        r = H.run_script("sound_kit.py", "ab", "peaky=" + peaky, "loud=" + loud, "-o", out, "--lufs", "-3")
        self.assertIn("raised by", r.stdout)
        data, _ = self.read_wav(out)
        self.assertLessEqual(max(abs(x) for x in data) / 32768.0, 1.0)
        self.assertLessEqual(max(abs(x) for x in data) / 32768.0, 10 ** (-1.0 / 20) + 0.01)

    def test_rank_one_item_candidate_does_not_win(self):
        t = self.write("t", voice_result("t"))
        thin = {"label": "thin", "f0": {"median_hz": 200.0, "iqr_semitones": None}, "rate": {},
                "pauses": {}, "brightness": {}}
        good = self.write("good", voice_result("good", f0=205.0))
        ok = self.write("ok", voice_result("ok", f0=230.0))
        d = H.run_json("sound_kit.py", "voice-rank", "--target", t, self.write("thin", thin), good, ok)
        self.assertEqual([r["label"] for r in d["ranking"]], ["good", "ok", "thin"])
        thin_r = d["ranking"][2]
        self.assertIsNone(thin_r["rank"])
        self.assertTrue(thin_r["partial"])
        self.assertEqual(thin_r["distance"], 0.0)
        self.assertEqual([r["rank"] for r in d["ranking"][:2]], [1, 2])
        r = H.run_script("sound_kit.py", "voice-rank", "--target", t, self.write("thin", thin), good, ok)
        self.assertIn("partial", r.stdout)

    def test_rank_bad_f0_is_missing_not_a_crash(self):
        t = self.write("t", voice_result("t"))
        neg = voice_result("neg", f0=-5.0)
        nan = voice_result("nan", f0=float("nan"))
        zero = voice_result("zero", f0=0)
        d = H.run_json("sound_kit.py", "voice-rank", "--target", t, self.write("neg", neg), self.write("nan", nan),
                       self.write("zero", zero), self.write("ok", voice_result("ok", f0=210.0)))
        for r in d["ranking"]:
            self.assertEqual(r["distance"] == r["distance"], True)           # never NaN
            if r["label"] != "ok":
                self.assertIn("f0", r["missing"])

    def test_rank_duplicate_labels_are_warned(self):
        t = self.write("t", voice_result("t"))
        d = H.run_json("sound_kit.py", "voice-rank", "--target", t, self.write("a", voice_result("same")),
                       self.write("b", voice_result("same", f0=210.0)))
        self.assertTrue(any("same name" in w for w in d["warnings"]), d["warnings"])

    def test_ab_lowered_note_and_peak_ceiling(self):
        click = os.path.join(self.dir, "click.wav")
        plain = os.path.join(self.dir, "plain.wav")
        H.ff("-f", "lavfi", "-i", "aevalsrc='0.23*sin(2*PI*440*t)+if(lt(abs(t-0.25),0.0001),0.75,0)':s=22050:d=2", click)
        H.ff("-f", "lavfi", "-i", "aevalsrc='0.23*sin(2*PI*440*t)':s=22050:d=2", plain)
        out = os.path.join(self.dir, "c.wav")
        r = H.run_script("sound_kit.py", "ab", "click=" + click, "plain=" + plain, "-o", out, "--lufs", "-16")
        cues = H.read_json(os.path.join(self.dir, "c.json"))
        data, _ = self.read_wav(out)
        self.assertLessEqual(max(abs(x) for x in data) / 32768.0, 10 ** (-1.0 / 20) + 0.01)
        if "lowered" not in r.stdout:
            self.fail("no `lowered` note; gains %s; %s" % ([c["gain_db"] for c in cues], r.stdout))

    def test_rank_all_partial_says_so(self):
        t = self.write("t", voice_result("t"))
        paths = []
        for name in ("a", "b"):
            c = voice_result(name)
            c["f0"] = {"median_hz": None, "iqr_semitones": None}
            paths.append(self.write(name, c))
        d = H.run_json("sound_kit.py", "voice-rank", "--target", t, *paths)
        self.assertTrue(all(r["partial"] and r["rank"] is None for r in d["ranking"]), d["ranking"])
        self.assertIn("partial", d["unmeasured"])
        self.assertNotIn("no candidate could be compared", d["unmeasured"])

    def test_rank_thin_candidates_are_partial(self):
        t = self.write("t", voice_result("t"))
        two = {"label": "two", "f0": {"median_hz": 205.0, "iqr_semitones": 4.0}, "rate": {}, "pauses": {}, "brightness": {}}
        one = {"label": "one", "f0": {"median_hz": 200.0, "iqr_semitones": None}, "rate": {}, "pauses": {}, "brightness": {}}
        d = H.run_json("sound_kit.py", "voice-rank", "--target", t, self.write("two", two), self.write("one", one))
        by = {r["label"]: r for r in d["ranking"]}
        self.assertEqual((by["two"]["rank"], by["one"]["rank"], by["one"]["partial"]), (1, None, True))
        nof0 = voice_result("nof0", f0=None, rate=6.0, pause=0.1, bright=None)
        nof0["rate"]["chars_per_s_total"] = 5.4
        nof0["f0"]["iqr_semitones"] = 4.0
        full = self.write("full", voice_result("full", f0=215.0))
        d = H.run_json("sound_kit.py", "voice-rank", "--target", t, self.write("nof0", nof0), full)
        by = {r["label"]: r for r in d["ranking"]}
        self.assertEqual((by["full"]["rank"], by["nof0"]["rank"], by["nof0"]["partial"]), (1, None, True))
