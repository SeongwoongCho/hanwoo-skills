"""sound_kit.py music and music-rank: low tones planted only between the words, high tones under the words."""
import json
import os
import unittest

from tests import helpers as H

NEEDS = "needs numpy (run tools/test.sh full)"

WORDS = [("one", 0.50, 2.00), ("two", 2.10, 3.50), ("three", 4.50, 6.00)]     # gaps: 0.10 (too short), 1.00, tail 2.00
DURATION = 8.0
LOW = (105, 125, 200, 230, 260)             # Hz, equal levels: 2 of 5 in 80-160, 3 of 5 in 160-320
HIGH = (1100, 1500, 1900)                   # Hz: 1 of 3 in 640-1280, 2 of 3 in 1280-2560
USED_GAPS = (1.00 - 0.16) + (2.00 - 0.16)   # each used gap loses 0.08 s at both ends


def tones(freqs, amp):
    return "+".join("%g*sin(2*PI*%d*t)" % (amp, f) for f in freqs)


def make_inputs(folder):
    inside = "+".join("between(t,%g,%g)" % (s, e) for _, s, e in WORDS)
    wav = os.path.join(folder, "mix.wav")
    H.ff("-f", "lavfi", "-i", "aevalsrc='if(gt(%s,0),%s,%s)':s=22050:d=%g" % (inside, tones(HIGH, 0.2), tones(LOW, 0.1), DURATION), wav)
    words = os.path.join(folder, "words.json")
    with open(words, "w", encoding="utf-8") as f:
        json.dump({"words": [{"word": w, "start": s, "end": e} for w, s, e in WORDS]}, f)
    return wav, words


def make_track(folder, name, expr, seconds=6):
    path = os.path.join(folder, name + ".wav")
    H.ff("-f", "lavfi", "-i", "aevalsrc='%s':s=22050:d=%g" % (expr, seconds), path)
    return path


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class MusicTest(unittest.TestCase):
    def test_gaps_only_profile(self):
        wav, words = make_inputs(H.tmp(self))
        d = H.run_json("sound_kit.py", "music", wav, "--words", words)
        self.assertEqual(d["measurer"]["name"], "video-measure")
        self.assertEqual(d["scope"], "gaps")
        self.assertAlmostEqual(d["gap_seconds"], USED_GAPS, delta=0.05)
        self.assertEqual(list(d["bands"]), ["0-40", "40-80", "80-160", "160-320", "320-640", "640-1280", "1280-2560",
                                            "2560-5120", "5120-11025"])
        self.assertAlmostEqual(d["bands"]["80-160"], 0.4, delta=0.02)
        self.assertAlmostEqual(d["bands"]["160-320"], 0.6, delta=0.02)
        self.assertLess(d["bands"]["640-1280"] + d["bands"]["1280-2560"], 0.01)       # the words' band is not in it
        self.assertAlmostEqual(sum(d["bands"].values()), 1.0, delta=0.01)
        self.assertTrue(150 < d["centroid_hz"] < 230, d["centroid_hz"])       # mean of the five low tones is 184
        self.assertGreater(d["whole"]["bands"]["1280-2560"], 0.3)                     # the whole file does hold it
        self.assertGreater(d["whole"]["centroid_hz"], d["centroid_hz"])
        self.assertGreater(d["whole"]["rms"], 0.05)
        self.assertIn("bpm", d["whole"])
        self.assertTrue(any("rough" in w for w in d["warnings"]), d["warnings"])      # under 3 s of gaps

    def test_without_words_it_measures_the_whole_file(self):
        wav, _ = make_inputs(H.tmp(self))
        d = H.run_json("sound_kit.py", "music", wav)
        self.assertEqual(d["scope"], "whole")
        self.assertEqual(d["gap_seconds"], 0.0)
        self.assertEqual(d["bands"], d["whole"]["bands"])
        self.assertTrue(any("no --words" in w for w in d["warnings"]), d["warnings"])

    def test_min_gap_and_pad_options(self):
        wav, words = make_inputs(H.tmp(self))
        d = H.run_json("sound_kit.py", "music", wav, "--words", words, "--min-gap", "0.05", "--pad", "0.02")
        self.assertAlmostEqual(d["gap_seconds"], (0.10 - 0.04) + (1.00 - 0.04) + (2.00 - 0.04), delta=0.05)

    def test_tempo_guess(self):
        # a 220 Hz tone switched on for 0.1 s twice a second: 120 beats per minute
        path = make_track(H.tmp(self), "pulse", "0.5*sin(2*PI*220*t)*lt(mod(t,0.5),0.1)", seconds=10)
        d = H.run_json("sound_kit.py", "music", path)
        self.assertAlmostEqual(d["whole"]["bpm"], 120.0, delta=6.0)
        self.assertAlmostEqual(d["centroid_hz"], 220.0, delta=25.0)                   # silent frames do not count


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class MusicRankTest(unittest.TestCase):
    def test_order_by_band_distance(self):
        folder = H.tmp(self)
        wav, words = make_inputs(folder)
        target = os.path.join(folder, "target.json")
        H.run_script("sound_kit.py", "music", wav, "--words", words, "-o", target)
        low = make_track(folder, "low", tones(LOW, 0.1))
        high = make_track(folder, "high", tones(HIGH, 0.2))
        mid = make_track(folder, "mid", tones((200, 230, 260, 400, 500), 0.1))        # shares 0.6 with the target
        short = make_track(folder, "short", tones(LOW, 0.1), seconds=0.1)
        d = H.run_json("sound_kit.py", "music-rank", "--target", target, high, short, mid, low)
        self.assertEqual([os.path.basename(r["file"]) for r in d["ranking"]], ["low.wav", "mid.wav", "high.wav", "short.wav"])
        self.assertEqual([r["rank"] for r in d["ranking"]], [1, 2, 3, None])      # not measurable: not ranked
        low_r, mid_r, high_r, short_r = d["ranking"]
        self.assertLess(low_r["distance"], 0.05)
        self.assertAlmostEqual(mid_r["distance"], 0.8, delta=0.06)            # 0.4 missing in 80-160, 0.4 extra in 320-640
        self.assertAlmostEqual(high_r["distance"], 2.0, delta=0.05)
        self.assertIsNone(short_r["distance"])
        self.assertIn("too short", short_r["unmeasured"])
        self.assertEqual(d["first_s"], 25.0)
        self.assertEqual(d["target"]["scope"], "gaps")

    def test_first_limits_what_is_measured(self):
        folder = H.tmp(self)
        wav, words = make_inputs(folder)
        target = os.path.join(folder, "target.json")
        H.run_script("sound_kit.py", "music", wav, "--words", words, "-o", target)
        # low tones for 3 s, then high tones: with --first 2 only the low part is heard
        mixed = make_track(folder, "mixed", "if(lt(t,3),%s,%s)" % (tones(LOW, 0.1), tones(HIGH, 0.2)), seconds=8)
        head = H.run_json("sound_kit.py", "music-rank", "--target", target, mixed, "--first", "2")
        full = H.run_json("sound_kit.py", "music-rank", "--target", target, mixed)
        self.assertLess(head["ranking"][0]["distance"], 0.05)
        self.assertGreater(full["ranking"][0]["distance"], 1.0)

    def test_target_must_be_a_music_result(self):
        folder = H.tmp(self)
        bad = os.path.join(folder, "bad.json")
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"f0": {}}, f)
        track = make_track(folder, "t", tones(LOW, 0.1))
        r = H.run_script("sound_kit.py", "music-rank", "--target", bad, track, ok=False)
        self.assertEqual(r.returncode, 2)
        self.assertIn("not a `music` result", r.stderr)


def click_track(folder, bpm, seconds=12):
    period = 60.0 / bpm
    return make_track(folder, "click%d" % bpm, "0.5*sin(2*PI*220*t)*lt(mod(t,%.6f),0.1)" % period, seconds=seconds)


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class MusicHonestyTest(unittest.TestCase):
    def test_tempo_across_the_range(self):
        folder = H.tmp(self)
        for bpm in (60, 90, 120, 170):
            d = H.run_json("sound_kit.py", "music", click_track(folder, bpm))
            self.assertAlmostEqual(d["whole"]["bpm"], bpm, delta=bpm * 0.03, msg=bpm)       # not half, not double

    def test_half_tempo_is_named_as_a_rival(self):
        d = H.run_json("sound_kit.py", "music", click_track(H.tmp(self), 170))        # every second click fits as well
        self.assertEqual([round(r) for r in d["whole"]["bpm_rivals"]], [85])
        self.assertTrue(any("uncertain" in w for w in d["warnings"]), d["warnings"])

    def test_no_beat_gives_no_tempo(self):
        path = make_track(H.tmp(self), "noise", "random(0)*0.3-0.15", seconds=10)
        d = H.run_json("sound_kit.py", "music", path)
        self.assertIsNone(d["whole"]["bpm"])
        self.assertTrue(any("no clear tempo" in w for w in d["warnings"]), d["warnings"])

    def test_silent_file_is_unmeasured(self):
        path = make_track(H.tmp(self), "silent", "0", seconds=4)
        r = H.run_script("sound_kit.py", "music", path, "--json")
        d = json.loads(r.stdout)
        self.assertIsNone(d["bands"])
        self.assertIsNone(d["centroid_hz"])
        self.assertIn("silent", d["unmeasured"])

    def test_too_short_is_unmeasured(self):
        d = H.run_json("sound_kit.py", "music", make_track(H.tmp(self), "tiny", "0.3*sin(2*PI*300*t)", seconds=0.1))
        self.assertIsNone(d["bands"])
        self.assertIn("too short", d["unmeasured"])

    def test_video_without_audio_is_unmeasured(self):
        path = os.path.join(H.tmp(self), "mute.mp4")
        H.lavfi_video(path, "color=c=red:s=64x64:r=30", 2)
        d = H.run_json("sound_kit.py", "music", path)
        self.assertIsNone(d["bands"])
        self.assertIn("no audio stream", d["unmeasured"])

    def test_narration_without_music_is_unmeasured(self):
        folder = H.tmp(self)
        inside = "+".join("between(t,%g,%g)" % (s, e) for _, s, e in WORDS)
        wav = os.path.join(folder, "speech.wav")
        H.ff("-f", "lavfi", "-i", "aevalsrc='if(gt(%s,0),0.2*sin(2*PI*1100*t),0)':s=22050:d=%g" % (inside, DURATION), wav)
        words = os.path.join(folder, "w.json")
        with open(words, "w", encoding="utf-8") as f:
            json.dump({"words": [{"word": w, "start": s, "end": e} for w, s, e in WORDS]}, f)
        d = H.run_json("sound_kit.py", "music", wav, "--words", words)
        self.assertIsNone(d["bands"])
        self.assertEqual(d["scope"], None)
        self.assertIn("no music", d["unmeasured"])
        self.assertIsNotNone(d["whole"])

    def test_words_that_are_not_this_audios(self):
        folder = H.tmp(self)
        wav, words = make_inputs(folder)
        far = os.path.join(folder, "far.json")
        with open(far, "w", encoding="utf-8") as f:
            json.dump({"words": [{"word": "x", "start": 60.0, "end": 61.0}]}, f)
        r = H.run_script("sound_kit.py", "music", wav, "--words", far, ok=False)
        self.assertEqual(r.returncode, 2)
        self.assertIn("not this audio's words", r.stderr)

    def test_bad_arguments_and_input_protection(self):
        folder = H.tmp(self)
        wav, words = make_inputs(folder)
        for flag in ("--min-gap", "--pad"):
            r = H.run_script("sound_kit.py", "music", wav, flag, "-1", ok=False)
            self.assertEqual(r.returncode, 2, flag)
        for target in (wav, words):
            r = H.run_script("sound_kit.py", "music", wav, "--words", words, "-o", target, ok=False)
            self.assertEqual(r.returncode, 2)
            self.assertIn("would be overwritten", r.stderr)
        self.assertGreater(os.path.getsize(wav), 1000)

    def test_settings_say_where_it_was_measured(self):
        wav, _ = make_inputs(H.tmp(self))
        self.assertIn("mono", H.run_json("sound_kit.py", "music", wav)["settings"]["mix"])


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class MusicRankHonestyTest(unittest.TestCase):
    def setUp(self):
        self.folder = H.tmp(self)
        wav, words = make_inputs(self.folder)
        self.target = os.path.join(self.folder, "target.json")
        H.run_script("sound_kit.py", "music", wav, "--words", words, "-o", self.target)
        self.low = make_track(self.folder, "low", tones(LOW, 0.1))

    def test_silent_and_audioless_candidates_are_not_ranked(self):
        silent = make_track(self.folder, "silent", "0")
        mute = os.path.join(self.folder, "mute.mp4")
        H.lavfi_video(mute, "color=c=red:s=64x64:r=30", 2)
        d = H.run_json("sound_kit.py", "music-rank", "--target", self.target, silent, mute, self.low)
        by = {os.path.basename(r["file"]): r for r in d["ranking"]}
        self.assertEqual(by["low.wav"]["rank"], 1)
        self.assertIsNone(by["silent.wav"]["rank"])
        self.assertIn("silent", by["silent.wav"]["unmeasured"])
        self.assertIsNone(by["mute.mp4"]["rank"])
        self.assertIn("no audio", by["mute.mp4"]["unmeasured"])
        self.assertEqual([r["file"] for r in d["ranking"]][0], self.low)

    def test_a_barely_measured_track_is_partial(self):
        brief = make_track(self.folder, "brief", tones(LOW, 0.1), seconds=1)
        d = H.run_json("sound_kit.py", "music-rank", "--target", self.target, brief, self.low)
        r = [r for r in d["ranking"] if r["file"] == brief][0]
        self.assertTrue(r["partial"])
        self.assertIsNone(r["rank"])
        self.assertIsNotNone(r["distance"])
        self.assertEqual(d["ranking"][-1]["file"], brief)

    def test_single_candidate_and_same_names_warn(self):
        one = H.run_json("sound_kit.py", "music-rank", "--target", self.target, self.low)
        self.assertTrue(any("only one candidate" in w for w in one["warnings"]))
        other = os.path.join(H.tmp(self), "low.wav")
        H.ff("-i", self.low, other)
        two = H.run_json("sound_kit.py", "music-rank", "--target", self.target, self.low, other)
        self.assertTrue(any("same file name" in w for w in two["warnings"]))

    def test_unmeasured_target_ranks_nothing(self):
        silent = make_track(self.folder, "s", "0")
        bad = os.path.join(self.folder, "silent.json")
        H.run_script("sound_kit.py", "music", silent, "-o", bad)
        d = H.run_json("sound_kit.py", "music-rank", "--target", bad, self.low)
        self.assertIn("no band profile", d["unmeasured"])
        self.assertIsNone(d["ranking"][0]["rank"])

    def test_bad_values_and_overwrite(self):
        broken = os.path.join(self.folder, "broken.json")
        data = H.read_json(self.target)
        data["bands"]["80-160"] = -0.5
        with open(broken, "w", encoding="utf-8") as f:
            json.dump(data, f)
        r = H.run_script("sound_kit.py", "music-rank", "--target", broken, self.low, ok=False)
        self.assertEqual(r.returncode, 2)
        for args in (["--first", "0"], ["--first", "-3"], ["--first", "nan"], ["-o", self.low]):
            r = H.run_script("sound_kit.py", "music-rank", "--target", self.target, self.low, *args, ok=False)
            self.assertEqual(r.returncode, 2, args)
        self.assertGreater(os.path.getsize(self.low), 1000)


def steady(folder, name, expr, seconds=10):
    return make_track(folder, name, expr, seconds=seconds)


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class MusicReviewFixesTest(unittest.TestCase):
    def test_steady_tones_have_no_tempo(self):
        folder = H.tmp(self)
        for name, expr in (("low", tones((35, 110, 330), 0.3)), ("pair", tones((100, 150), 0.3))):
            d = H.run_json("sound_kit.py", "music", steady(folder, name, expr))
            self.assertIsNone(d["whole"]["bpm"], name)
            self.assertIsNone(d["bpm"], name)

    def test_triplet_and_swing_keep_their_tempo(self):
        folder = H.tmp(self)
        # 80 bpm in triplet feel: a loud hit on the beat (0.75 s) and a soft one a triplet later
        triplet = steady(folder, "trip", "0.5*sin(2*PI*220*t)*(lt(mod(t,0.75),0.08)+0.4*lt(mod(t-0.5,0.75),0.08))", 12)
        d = H.run_json("sound_kit.py", "music", triplet)
        self.assertAlmostEqual(d["bpm"], 80.0, delta=3.0)
        # 100 bpm swung: hits at 0, 0.4 of every 0.6 s beat pair
        swing = steady(folder, "swing", "0.5*sin(2*PI*220*t)*(lt(mod(t,1.2),0.08)+lt(mod(t-0.4,1.2),0.08)"
                       "+lt(mod(t-0.6,1.2),0.08)+lt(mod(t-1.0,1.2),0.08))", 12)
        self.assertAlmostEqual(H.run_json("sound_kit.py", "music", swing)["bpm"], 100.0, delta=3.0)

    def test_speech_rhythm_is_not_a_tempo(self):
        folder = H.tmp(self)
        wav, words = make_inputs(folder)
        clicks = os.path.join(folder, "rhythm.wav")
        # "speech": a 1100 Hz burst under each word, a 220 Hz bed only in the pauses
        inside = "+".join("between(t,%g,%g)" % (s, e) for _, s, e in WORDS)
        H.ff("-f", "lavfi", "-i", "aevalsrc='if(gt(%s,0),0.5*sin(2*PI*1100*t)*lt(mod(t,0.5),0.1),0.1*sin(2*PI*220*t))':"
             "s=22050:d=%g" % (inside, DURATION), clicks)
        with_words = H.run_json("sound_kit.py", "music", clicks, "--words", words)
        self.assertEqual(with_words["bpm_scope"], "none")                     # no gap is 4 s long
        self.assertIsNone(with_words["bpm"])
        no_words = H.run_json("sound_kit.py", "music", clicks)
        self.assertEqual(no_words["bpm_scope"], "whole")
        self.assertTrue(any("--words" in w and "speech" in w for w in no_words["warnings"]), no_words["warnings"])

    def test_tempo_is_taken_from_the_gaps(self):
        folder = H.tmp(self)
        _, words = make_inputs(folder)
        inside = "+".join("between(t,%g,%g)" % (s, e) for _, s, e in WORDS)
        mix = os.path.join(folder, "beat.wav")
        H.ff("-f", "lavfi", "-i", "aevalsrc='if(gt(%s,0),0,0.5*sin(2*PI*220*t)*lt(mod(t,0.5),0.1))':s=22050:d=14" % inside, mix)
        long_words = os.path.join(folder, "long.json")
        with open(long_words, "w", encoding="utf-8") as f:
            json.dump({"words": [{"word": "a", "start": 0.0, "end": 0.5}, {"word": "b", "start": 11.5, "end": 12.0}]}, f)
        d = H.run_json("sound_kit.py", "music", mix, "--words", long_words)
        self.assertEqual(d["bpm_scope"], "gaps")
        self.assertAlmostEqual(d["bpm"], 120.0, delta=8.0)

    def test_words_but_unusable_gaps_give_no_tempo(self):
        folder = H.tmp(self)
        path = click_track(folder, 120, seconds=6)
        words = os.path.join(folder, "dense.json")
        with open(words, "w", encoding="utf-8") as f:
            json.dump({"words": [{"word": "a", "start": 0.0, "end": 2.9}, {"word": "b", "start": 3.0, "end": 5.95}]}, f)
        d = H.run_json("sound_kit.py", "music", path, "--words", words)
        self.assertEqual(d["scope"], "whole")
        self.assertIsNone(d["bpm"])
        self.assertIsNone(d["whole"]["bpm"])
        self.assertEqual(d["bpm_scope"], "none")
        self.assertTrue(any("no tempo" in w for w in d["warnings"]), d["warnings"])

    def test_weighted_centroid_and_noise_warning(self):
        folder = H.tmp(self)
        pulse = "0.5*sin(2*PI*220*t)*lt(mod(t,0.5),0.1)+0.0005*(random(0)-0.5)*2*3"
        d = H.run_json("sound_kit.py", "music", make_track(folder, "noisy", pulse, seconds=10))
        self.assertLess(d["centroid_hz_weighted"], 400)
        self.assertGreater(d["centroid_hz"], 2 * d["centroid_hz_weighted"])      # the median follows the quiet frames
        self.assertTrue(any("centroid_hz_weighted" in w for w in d["warnings"]), d["warnings"])
        wav, _ = make_inputs(folder)
        clean = H.run_json("sound_kit.py", "music", wav)
        self.assertFalse(any("centroid_hz_weighted" in w for w in clean["warnings"]))

    def test_bands_add_up_to_one(self):
        d = H.run_json("sound_kit.py", "music", make_track(H.tmp(self), "sub", tones((30,), 0.3)))
        self.assertGreater(d["bands"]["0-40"], 0.9)             # the window smears a 30 Hz tone ~8% upward
        self.assertAlmostEqual(sum(d["bands"].values()), 1.0, delta=0.01)
        wav, words = make_inputs(H.tmp(self))
        d2 = H.run_json("sound_kit.py", "music", wav, "--words", words)
        self.assertAlmostEqual(sum(d2["bands"].values()), 1.0, delta=0.01)

    def test_rank_accepts_a_target_from_before_the_low_band(self):
        folder = H.tmp(self)
        wav, words = make_inputs(folder)
        old = H.run_json("sound_kit.py", "music", wav, "--words", words)
        del old["bands"]["0-40"]
        target = os.path.join(folder, "old.json")
        with open(target, "w", encoding="utf-8") as f:
            json.dump(old, f)
        d = H.run_json("sound_kit.py", "music-rank", "--target", target, make_track(folder, "low", tones(LOW, 0.1)))
        self.assertLess(d["ranking"][0]["distance"], 0.05)


SR = 22050


def write_wav(path, x):
    """Mono float samples (numpy) to a 16-bit wav."""
    import wave
    import numpy as np
    pcm = (np.clip(x, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes(pcm.tobytes())
    return path


def word_layout(rng, seconds, long_gap_at=None, long_gap=6.0):
    """Word spans from 0.3 s to near the end, 0.3-0.8 s apart, with a tail under 0.8 s. With long_gap_at, the
    first gap after that time is long_gap seconds instead."""
    spans, t, placed = [], 0.3, long_gap_at is None
    while True:
        length = rng.uniform(0.35, 0.9)
        if t + length > seconds - 0.4:
            break
        spans.append((t, t + length))
        gap = rng.uniform(0.3, 0.8)
        if not placed and t + length >= long_gap_at:
            gap, placed = long_gap, True
        t += length + gap
    return spans


def speechlike(rng, spans, seconds):
    """Syllables of a gliding harmonic voice (110-180 Hz) with a short noise onset, only inside the spans."""
    import numpy as np
    x = np.zeros(int(seconds * SR))
    for s, e in spans:
        t = s
        while t < e - 0.05:
            d = min(rng.uniform(0.12, 0.25), e - t)
            n = int(d * SR)
            tt = np.arange(n) / SR
            f0 = rng.uniform(110, 180) * (1 + 0.15 * tt / d)
            phase = 2 * np.pi * np.cumsum(f0) / SR
            voice = sum(np.sin(k * phase) / k for k in range(1, 16))
            voice[:int(0.02 * SR)] += rng.normal(0, 0.5, min(n, int(0.02 * SR)))
            i = int(t * SR)
            x[i:i + n] += 0.3 * voice * np.hanning(n)
            t += d
    return x


def clicks(bpm, seconds, amp=0.2):
    import numpy as np
    t = np.arange(int(seconds * SR)) / SR
    return amp * np.sin(2 * np.pi * 220 * t) * (np.mod(t, 60.0 / bpm) < 0.1)


def save_words(folder, spans):
    path = os.path.join(folder, "words.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"words": [{"word": "w%d" % i, "start": round(s, 3), "end": round(e, 3)}
                             for i, (s, e) in enumerate(spans)]}, f)
    return path


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class MusicTempoStretchTest(unittest.TestCase):
    """The tempo is taken inside one unbroken stretch of sound at a time, never across gaps joined together."""

    def speech_over(self, music, seconds, seed, long_gap_at=None):
        import numpy as np
        rng = np.random.default_rng(seed)
        folder = H.tmp(self)
        spans = word_layout(rng, seconds, long_gap_at)
        wav = write_wav(os.path.join(folder, "mix.wav"), music + speechlike(rng, spans, seconds))
        return wav, save_words(folder, spans)

    def test_clicks_under_speech_with_short_gaps_give_no_tempo(self):
        for bpm in (120, 90):
            wav, words = self.speech_over(clicks(bpm, 16), 16, seed=bpm)
            d = H.run_json("sound_kit.py", "music", wav, "--words", words)
            self.assertIsNone(d["bpm"], (bpm, d["bpm"]))                        # not 72, not anything
            self.assertEqual(d["bpm_scope"], "none")
            self.assertIsNone(d["whole"]["bpm"])
            self.assertTrue(any("shorter than 4" in w for w in d["warnings"]), d["warnings"])

    def test_one_long_gap_is_measured_alone(self):
        wav, words = self.speech_over(clicks(120, 20), 20, seed=7, long_gap_at=5.0)
        d = H.run_json("sound_kit.py", "music", wav, "--words", words)
        self.assertEqual(d["bpm_scope"], "gaps")
        self.assertEqual(d["bpm_gaps_used"], 1)
        self.assertAlmostEqual(d["bpm"], 120.0, delta=120 * 0.03)
        self.assertIsNone(d["whole"]["bpm"])                                     # the gap's tempo stays out of whole

    def test_gaps_that_agree_give_their_median(self):
        folder = H.tmp(self)
        path = click_track(folder, 120, seconds=14)
        words = save_words(folder, [(0.0, 0.5), (5.5, 6.0), (11.0, 11.5)])      # two 5 s gaps, a 2.5 s tail
        d = H.run_json("sound_kit.py", "music", path, "--words", words)
        self.assertEqual(d["bpm_scope"], "gaps")
        self.assertEqual(d["bpm_gaps_used"], 2)
        self.assertAlmostEqual(d["bpm"], 120.0, delta=120 * 0.03)

    def test_tone_under_speech_gives_no_tempo(self):
        import numpy as np
        t = np.arange(16 * SR) / SR
        wav, words = self.speech_over(0.1 * np.sin(2 * np.pi * 220 * t), 16, seed=3)
        d = H.run_json("sound_kit.py", "music", wav, "--words", words)
        self.assertIsNone(d["bpm"], d["bpm"])
        self.assertEqual(d["bpm_scope"], "none")

    def test_weak_kick_on_a_pad(self):
        import numpy as np
        folder = H.tmp(self)
        seconds = 12
        t = np.arange(seconds * SR) / SR
        chords = [(220, 277, 330), (196, 247, 294), (175, 220, 262), (247, 311, 370)]
        pad = np.zeros_like(t)
        for i, chord in enumerate(chords):                                      # each chord fades in and out over 6 s
            fade = np.clip(1 - np.abs(t - 3.0 * i - 1.5) / 3.0, 0, 1)
            pad += fade * sum(0.1 * np.sin(2 * np.pi * f * t) for f in chord)
        pad *= 1 + 0.2 * np.sin(2 * np.pi * 0.3 * t)
        since = np.mod(t, 0.6)                                                  # 100 bpm
        kick = np.sin(2 * np.pi * (50 + 60 * np.exp(-since / 0.03)) * since) * np.exp(-since / 0.12)
        for amp in (0.05, 0.1, 0.2):
            d = H.run_json("sound_kit.py", "music", write_wav(os.path.join(folder, "pad%g.wav" % amp), pad + amp * kick))
            self.assertEqual(d["bpm_scope"], "whole")
            self.assertIsNotNone(d["bpm"], amp)
            self.assertAlmostEqual(d["bpm"], 100.0, delta=3.0, msg=amp)
            self.assertEqual(d["whole"]["bpm"], d["bpm"])
        d = H.run_json("sound_kit.py", "music", write_wav(os.path.join(folder, "pad.wav"), pad))
        self.assertIsNone(d["bpm"], d["bpm"])                                    # the pad alone has no beat

    def test_steady_sounds_and_noise_give_no_tempo(self):
        import numpy as np
        folder = H.tmp(self)
        rng = np.random.default_rng(11)
        seconds = 12
        t = np.arange(seconds * SR) / SR
        white = 0.2 * rng.standard_normal(len(t))
        brown = np.cumsum(rng.standard_normal(len(t)))
        brown -= np.convolve(brown, np.ones(2205) / 2205, mode="same")          # keep it from drifting away
        brown *= 0.3 / np.abs(brown).max()
        sounds = {"tones": sum(0.1 * np.sin(2 * np.pi * f * t) for f in (55, 110, 220, 440)),
                  "white": white, "brown": brown}
        for name, x in sounds.items():
            d = H.run_json("sound_kit.py", "music", write_wav(os.path.join(folder, name + ".wav"), x))
            self.assertIsNone(d["bpm"], (name, d["bpm"]))
            self.assertTrue(any("no clear tempo" in w for w in d["warnings"]), (name, d["warnings"]))
            self.assertFalse(any("strength 0.0" in w for w in d["warnings"]), (name, d["warnings"]))
