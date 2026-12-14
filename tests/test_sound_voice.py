"""sound_kit.py voice: a 200 Hz harmonic tone inside hand-written words, a 100 Hz tone (or silence) between them."""
import json
import os
import unittest

from tests import helpers as H

NEEDS = "needs numpy (run tools/test.sh full)"

# word, start, end. Letters and digits only count: 3 + 2 + 2 + 3 + 2 + 1 = 13 characters.
WORDS = [("가나다", 0.50, 1.20), ("라마,", 1.25, 2.00), ("바_사", 2.60, 3.40),
         ("9시에", 3.45, 4.20), ("OK!", 5.00, 5.80), ("끝.", 5.85, 6.60)]
CHARS = 13
DURATION = 7.0
PAUSES = [0.60, 0.80]                       # the two silences of at least 0.18 s between words
SPAN = 6.60 - 0.50                          # first word start to last word end
WORD_TONE = "0.3*sin(2*PI*200*t)+0.15*sin(2*PI*400*t)+0.075*sin(2*PI*600*t)"
GAP_TONE = "0.1*sin(2*PI*100*t)+0.05*sin(2*PI*200*t)"


def tone_source(between_words):
    """lavfi source: WORD_TONE inside the words, `between_words` (an expression) everywhere else."""
    inside = "+".join("between(t,%g,%g)" % (s, e) for _, s, e in WORDS)
    return "aevalsrc='if(gt(%s,0),%s,%s)':s=16000:d=%g" % (inside, WORD_TONE, between_words, DURATION)


def make_inputs(folder, between_words=GAP_TONE):
    wav = os.path.join(folder, "voice.wav")
    H.ff("-f", "lavfi", "-i", tone_source(between_words), wav)
    words = os.path.join(folder, "words.json")
    with open(words, "w", encoding="utf-8") as f:
        json.dump([{"word": w, "start": s, "end": e} for w, s, e in WORDS], f, ensure_ascii=False)
    return wav, words


class VoiceCliTest(unittest.TestCase):
    def test_help_lists_voice_without_numpy(self):
        r = H.run_script_blocking("sound_kit.py", ["numpy"], "--help")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("voice", r.stdout)

    def test_missing_numpy_is_explained(self):
        r = H.run_script_blocking("sound_kit.py", ["numpy"], "voice", "x.wav")
        self.assertEqual(r.returncode, 2)
        self.assertTrue(r.stderr.startswith("error: needs numpy."), r.stderr)
        self.assertIn("uv run -q --no-project --with numpy python -I sound_kit.py voice", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_no_embedding_code(self):
        with open(os.path.join(H.SCRIPTS, "sound_kit.py"), encoding="utf-8") as f:
            text = f.read().lower()
        for banned in ("speechbrain", "resemblyzer", "ecapa", "x-vector", "xvector", "d-vector", "torch", "onnx"):
            self.assertNotIn(banned, text)


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class VoiceTest(unittest.TestCase):
    def near(self, got, want, rel, msg=""):
        self.assertLessEqual(abs(got - want), rel * abs(want), "%s: got %s, want %s +-%g%%" % (msg, got, want, rel * 100))

    def test_words_split_pitch_rate_and_pauses(self):
        wav, words = make_inputs(H.tmp(self))
        d = H.run_json("sound_kit.py", "voice", wav, "--words", words, "--engine", "autocorr", "--label", "planted")
        self.assertEqual(d["measurer"]["name"], "video-measure")
        self.assertEqual((d["label"], d["pitch_engine"], d["with_words"]), ("planted", "autocorr", True))
        self.assertEqual(d["f0"]["scope"], "words")
        self.near(d["f0"]["median_hz"], 200.0, 0.02, "f0 inside words")
        self.assertLess(d["f0"]["iqr_semitones"], 0.5)
        self.assertLessEqual(d["f0"]["p10_hz"], d["f0"]["p25_hz"])
        self.assertLessEqual(d["f0"]["p75_hz"], d["f0"]["p90_hz"])
        self.assertGreater(d["f0"]["voiced_frames"], 300)
        self.near(d["f0_gap"]["median_hz"], 100.0, 0.02, "f0 between words")
        self.assertGreaterEqual(d["f0_gap"]["voiced_share"], 0.9)
        self.assertGreater(d["f0_gap"]["frames"], 50)
        self.assertEqual(d["rate"]["chars"], CHARS)
        self.near(d["rate"]["chars_per_s_total"], CHARS / DURATION, 0.02, "chars/s overall")
        self.near(d["rate"]["chars_per_s_speaking"], CHARS / (SPAN - sum(PAUSES)), 0.02, "chars/s speaking")
        self.assertEqual(d["pauses"]["count"], 2)
        self.near(d["pauses"]["median_s"], 0.70, 0.02, "pause median")
        self.near(d["pauses"]["max_s"], 0.80, 0.02, "pause max")
        self.near(d["pauses"]["share"], sum(PAUSES) / SPAN, 0.02, "pause share")
        self.near(d["pauses"]["per_min"], 2 / (DURATION / 60.0), 0.02, "pauses per minute")
        self.near(d["brightness"]["centroid_hz"], (200 * 1 + 400 * 0.5 + 600 * 0.25) / 1.75, 0.08, "centroid")
        self.assertTrue(-10.0 < d["level"]["peak_dbfs"] < -4.0, d["level"])
        self.assertIsNone(d["formants"])
        self.assertIsNone(d["quality"])
        self.assertEqual(d["cannot_tell"], ["human vs synthetic"])
        self.assertTrue(any("between the words" in w for w in d["warnings"]), d["warnings"])

    def test_without_words_it_uses_energy(self):
        wav, _ = make_inputs(H.tmp(self), between_words="0")
        d = H.run_json("sound_kit.py", "voice", wav, "--engine", "autocorr")
        self.assertFalse(d["with_words"])
        self.assertEqual(d["label"], "voice")
        self.assertEqual(d["f0"]["scope"], "all")
        self.near(d["f0"]["median_hz"], 200.0, 0.02, "f0")
        self.assertIsNone(d["f0_gap"])
        self.assertIsNone(d["rate"]["chars"])
        self.assertIsNone(d["rate"]["chars_per_s_total"])
        self.assertEqual(d["pauses"]["count"], 2)
        self.assertTrue(d["pauses"]["method"].startswith("energy"))
        self.near(d["pauses"]["median_s"], 0.70, 0.08, "pause median by energy")
        self.assertTrue(any("no --words" in w for w in d["warnings"]), d["warnings"])

    def test_a_word_listed_twice_at_the_same_time_counts_once(self):
        d0 = H.tmp(self)
        wav, words = make_inputs(d0)
        listed = H.read_json(words)
        items = listed["words"] if isinstance(listed, dict) else listed
        items.append(dict(items[0]))
        twice = os.path.join(d0, "twice.json")
        with open(twice, "w", encoding="utf-8") as f:
            json.dump(listed, f, ensure_ascii=False)
        d = H.run_json("sound_kit.py", "voice", wav, "--words", twice, "--engine", "autocorr")
        self.assertEqual(d["rate"]["chars"], CHARS)

    def test_gap_share_is_gap_frames_over_all_frames(self):
        # Frames at least 0.15 s from every word: 0-0.35, 2.15-2.45, 4.35-4.85 and 6.75-7.0 s, 1.40 s of 7.0 s.
        # Not pauses.share, which is pause time over the span from the first word to the last.
        wav, words = make_inputs(H.tmp(self))
        d = H.run_json("sound_kit.py", "voice", wav, "--words", words, "--engine", "autocorr")
        self.assertLessEqual(abs(d["f0_gap"]["share"] - 1.40 / DURATION), 0.01, d["f0_gap"])
        self.assertNotEqual(d["f0_gap"]["share"], d["pauses"]["share"])
        self.near(d["f0_gap"]["frames"] / d["f0_gap"]["share"], DURATION / 0.01, 0.03, "all frames")
        text = H.run_script("sound_kit.py", "voice", wav, "--words", words, "--engine", "autocorr").stdout
        self.assertIn("gap share %s" % d["f0_gap"]["share"], text)

    def test_video_input_and_output_file(self):
        folder = H.tmp(self)
        video = os.path.join(folder, "clip.mkv")
        H.lavfi_video(video, "color=c=gray:s=64x64:r=10", DURATION, fps=10, audio=tone_source("0"))
        out = os.path.join(folder, "voice.json")
        H.run_script("sound_kit.py", "voice", video, "--engine", "autocorr", "-o", out)
        d = H.read_json(out)
        self.near(d["f0"]["median_hz"], 200.0, 0.02, "f0 from a video file")
        self.assertEqual(d["file"], "clip.mkv")

    def test_auto_falls_back_and_praat_is_explained(self):
        wav, words = make_inputs(H.tmp(self))
        r = H.run_script_blocking("sound_kit.py", ["parselmouth"], "voice", wav, "--words", words, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["pitch_engine"], "autocorr")
        r = H.run_script_blocking("sound_kit.py", ["parselmouth"], "voice", wav, "--engine", "praat")
        self.assertEqual(r.returncode, 2)
        self.assertTrue(r.stderr.startswith("error: needs praat-parselmouth."), r.stderr)
        self.assertIn("--with praat-parselmouth", r.stderr)

    def test_missing_file(self):
        r = H.run_script("sound_kit.py", "voice", "nope.wav", ok=False)
        self.assertEqual(r.returncode, 2)
        self.assertTrue(r.stderr.startswith("error: "), r.stderr)

    @unittest.skipUnless(H.HAVE_PRAAT, "needs praat-parselmouth (run tools/test.sh full)")
    def test_praat_engine(self):
        wav, words = make_inputs(H.tmp(self))
        d = H.run_json("sound_kit.py", "voice", wav, "--words", words, "--engine", "praat")
        self.assertEqual(d["pitch_engine"], "praat")
        self.near(d["f0"]["median_hz"], 200.0, 0.02, "praat f0 inside words")
        self.near(d["f0_gap"]["median_hz"], 100.0, 0.02, "praat f0 between words")
        for key in ("f1_median_hz", "f2_median_hz", "f3_median_hz"):
            self.assertIsInstance(d["formants"][key], float)
        for key in ("hnr_db", "jitter_local", "shimmer_local"):
            self.assertIsInstance(d["quality"][key], float)
        self.assertTrue(any("inflates them" in w for w in d["warnings"]), d["warnings"])
        auto = H.run_json("sound_kit.py", "voice", wav, "--words", words)
        self.assertEqual(auto["pitch_engine"], "praat")


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class VoiceUnmeasuredTest(unittest.TestCase):
    """Input that cannot be measured is reported as unmeasured (values null, exit 0), never as a made-up number."""

    def assert_unmeasured(self, d, *needles):
        self.assertIn("unmeasured", d)
        for n in needles:
            self.assertIn(n, d["unmeasured"])
        self.assertIsNone(d["f0"]["median_hz"])
        self.assertEqual(d["f0"]["voiced_frames"], 0)
        self.assertEqual(d["cannot_tell"], ["human vs synthetic"])

    def test_video_without_audio(self):
        folder = H.tmp(self)
        video = os.path.join(folder, "mute.mp4")
        H.lavfi_video(video, "color=c=gray:s=64x64:r=10", 3, fps=10)
        r = H.run_script("sound_kit.py", "voice", video, "--engine", "autocorr", "--json")
        self.assertNotIn("Traceback", r.stderr)
        d = json.loads(r.stdout)
        self.assert_unmeasured(d, "no audio")
        self.assertIsNone(d["brightness"]["centroid_hz"])
        self.assertIsNone(d["level"]["peak_dbfs"])
        self.assertIsNone(d["pauses"]["count"])
        self.assertIsNone(d["rate"]["chars_per_s_total"])
        text = H.run_script("sound_kit.py", "voice", video, "--engine", "autocorr").stdout
        self.assertIn("unmeasured", text)

    def test_silent_audio(self):
        wav = os.path.join(H.tmp(self), "silence.wav")
        H.ff("-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "3", wav)
        d = H.run_json("sound_kit.py", "voice", wav, "--engine", "autocorr")
        self.assert_unmeasured(d, "silent")
        self.assertIsNone(d["pauses"]["count"])

    def test_speech_too_short(self):
        wav = os.path.join(H.tmp(self), "blip.wav")
        H.ff("-f", "lavfi", "-i", "aevalsrc='if(lt(t,0.1),0.3*sin(2*PI*200*t),0)':s=16000:d=3", wav)
        d = H.run_json("sound_kit.py", "voice", wav, "--engine", "autocorr")
        self.assert_unmeasured(d, "too short")

    def test_music_only_between_words(self):
        folder = H.tmp(self)
        wav, words = make_inputs(folder)                       # make words
        wav = os.path.join(folder, "music.wav")                # but nothing is said inside them
        inside = "+".join("between(t,%g,%g)" % (s, e) for _, s, e in WORDS)
        H.ff("-f", "lavfi", "-i", "aevalsrc='if(gt(%s,0),0,%s)':s=16000:d=%g" % (inside, GAP_TONE, DURATION), wav)
        d = H.run_json("sound_kit.py", "voice", wav, "--words", words, "--engine", "autocorr")
        self.assert_unmeasured(d, "words")

    def test_words_without_letters_give_no_rate(self):
        folder = H.tmp(self)
        wav, _ = make_inputs(folder)
        words = os.path.join(folder, "marks.json")
        with open(words, "w", encoding="utf-8") as f:
            json.dump([{"word": "...", "start": 0.5, "end": 1.2}, {"word": "!?", "start": 2.0, "end": 3.0}], f)
        d = H.run_json("sound_kit.py", "voice", wav, "--words", words, "--engine", "autocorr")
        self.assertEqual(d["rate"]["chars"], 0)
        self.assertIsNone(d["rate"]["chars_per_s_total"])
        self.assertIsNone(d["rate"]["chars_per_s_speaking"])
        self.assertIn("unmeasured", d)

    def short_input(self):
        """0.03 s of a 200 Hz tone (shorter than one 40 ms autocorrelation frame) and one word over it."""
        folder = H.tmp(self)
        wav = os.path.join(folder, "short.wav")
        H.ff("-f", "lavfi", "-i", "aevalsrc='0.3*sin(2*PI*200*t)':s=16000:d=0.03", wav)
        words = os.path.join(folder, "w.json")
        with open(words, "w", encoding="utf-8") as f:
            json.dump([{"word": "가", "start": 0.0, "end": 0.03}], f, ensure_ascii=False)
        return wav, words

    def test_no_pitch_frames_give_no_gap_share(self):
        wav, words = self.short_input()
        d = H.run_json("sound_kit.py", "voice", wav, "--words", words, "--engine", "autocorr")
        self.assertEqual(d["f0_gap"]["frames"], 0)
        self.assertIsNone(d["f0_gap"]["share"])
        self.assertIsNone(d["f0_gap"]["voiced_share"])
        self.assert_unmeasured(d, "too short")

    @unittest.skipUnless(H.HAVE_PRAAT, "needs praat-parselmouth (run tools/test.sh full)")
    def test_audio_too_short_for_praat(self):
        wav, words = self.short_input()
        for extra in ((), ("--words", words)):
            r = H.run_script("sound_kit.py", "voice", wav, "--engine", "praat", "--json", *extra, ok=False)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn("Traceback", r.stderr)
            d = json.loads(r.stdout)
            self.assert_unmeasured(d, "Praat")
            self.assertIsNone(d["f0_gap"])
            self.assertIsNone(d["formants"])
            self.assertIsNone(d["quality"])
            self.assertIsNone(d["pauses"]["count"])
        text = H.run_script("sound_kit.py", "voice", wav, "--engine", "praat").stdout
        self.assertIn("unmeasured: Praat", text)

    @unittest.skipUnless(H.HAVE_PRAAT, "needs praat-parselmouth (run tools/test.sh full)")
    def test_praat_unmeasured_keeps_the_warnings_found_before(self):
        wav, _ = self.short_input()
        words = os.path.join(H.tmp(self), "w.json")
        with open(words, "w", encoding="utf-8") as f:
            json.dump([{"word": "가", "start": 0.0, "end": 0.03}, {"word": "나", "start": 0.03, "end": 0.01}], f,
                      ensure_ascii=False)
        d = H.run_json("sound_kit.py", "voice", wav, "--engine", "praat", "--words", words)
        self.assert_unmeasured(d, "Praat cannot analyse")
        self.assertTrue(any("left out" in w for w in d["warnings"]), d["warnings"])

    def test_negative_min_pause_is_refused(self):
        wav, _ = make_inputs(H.tmp(self))
        r = H.run_script("sound_kit.py", "voice", wav, "--min-pause", "-0.5", ok=False)
        self.assertEqual(r.returncode, 2)
        self.assertTrue(r.stderr.startswith("error: "), r.stderr)
        self.assertNotIn("Traceback", r.stderr)


def write_wav(path, x, sr=16000):
    """Write mono float samples (-1..1) as a 16-bit WAV."""
    import wave
    import numpy as np
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return path


def harmonics(f0, amps, sr=16000, seconds=3.0, wobble=0.0):
    """Harmonic tone: amps[k] is the strength of harmonic k+1; wobble bends f0 by that share at 5 Hz."""
    import numpy as np
    t = np.arange(int(sr * seconds)) / sr
    phase = 2 * np.pi * np.cumsum(f0 * (1 + wobble * np.sin(2 * np.pi * 5 * t))) / sr
    return sum(a * np.sin((k + 1) * phase) for k, a in enumerate(amps)) * 0.3 / sum(amps)


def vowel(f0, formants, sr=16000, seconds=3.0):
    """Pulse train at f0 through three resonances (a crude vowel)."""
    import numpy as np
    n = int(sr * seconds)
    x = np.zeros(n)
    x[::int(round(sr / f0))] = 1.0
    fr = np.fft.rfftfreq(n, 1.0 / sr)
    h = np.ones_like(fr, dtype=complex)
    for f in formants:
        h *= 1 / (1 - (fr / f) ** 2 + 1j * fr / (f * 8))
    y = np.fft.irfft(np.fft.rfft(x) * h, n)
    return 0.3 * y / np.abs(y).max()


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class VoiceWordTimingTest(unittest.TestCase):
    """Word lists that do not fit the audio: overlaps, reversed times, times past the end."""

    def words_file(self, folder, items):
        path = os.path.join(folder, "w.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump([{"word": w, "start": s, "end": e} for w, s, e in items], f, ensure_ascii=False)
        return path

    def test_overlapping_words_make_no_pause(self):
        folder = H.tmp(self)
        wav, _ = make_inputs(folder)
        words = self.words_file(folder, [("가나", 0.5, 3.0), ("다", 1.0, 1.5), ("라", 2.0, 2.5), ("마", 3.1, 4.0)])
        d = H.run_json("sound_kit.py", "voice", wav, "--words", words, "--engine", "autocorr")
        self.assertEqual(d["pauses"]["count"], 0, d["pauses"])
        self.assertAlmostEqual(d["rate"]["chars_per_s_speaking"], 5 / 3.5, places=2)
        self.assertNotIn("words_dropped", d)

    def test_reversed_word_is_dropped(self):
        folder = H.tmp(self)
        wav, _ = make_inputs(folder)
        words = self.words_file(folder, [("가나", 0.5, 1.0), ("다", 2.0, 1.2), ("라", 1.3, 2.0)])
        d = H.run_json("sound_kit.py", "voice", wav, "--words", words, "--engine", "autocorr")
        self.assertEqual(d["words_dropped"], 1)
        self.assertEqual(d["rate"]["chars"], 3)
        self.assertAlmostEqual(d["rate"]["chars_per_s_speaking"], 3 / 1.2, places=2)
        self.assertEqual(d["pauses"]["count"], 1)
        self.assertTrue(any("ends before it starts" in w for w in d["warnings"]), d["warnings"])

    def test_only_reversed_words_are_refused(self):
        folder = H.tmp(self)
        wav, _ = make_inputs(folder)
        words = self.words_file(folder, [("가", 2.0, 1.0)])
        r = H.run_script("sound_kit.py", "voice", wav, "--words", words, "--engine", "autocorr", ok=False)
        self.assertEqual(r.returncode, 2)
        self.assertNotIn("Traceback", r.stderr)

    def test_words_past_the_end_are_refused(self):
        folder = H.tmp(self)
        wav, _ = make_inputs(folder)
        words = self.words_file(folder, [("가나", 10.0, 11.0), ("다라", 12.0, 13.0)])
        r = H.run_script("sound_kit.py", "voice", wav, "--words", words, "--engine", "autocorr", ok=False)
        self.assertEqual(r.returncode, 2)
        self.assertTrue(r.stderr.startswith("error: "), r.stderr)
        self.assertIn("13.00", r.stderr)
        self.assertIn("7.00", r.stderr)
        words = self.words_file(folder, [("가나", 6.0, 7.4)])          # within 0.5 s of the end: accepted
        d = H.run_json("sound_kit.py", "voice", wav, "--words", words, "--engine", "autocorr")
        self.assertEqual(d["rate"]["chars"], 2)


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class VoicePitchTest(unittest.TestCase):
    """Pitch from the numpy tracker on voices that tempt it into octave errors."""

    def f0(self, x, *extra, sr=16000):
        wav = write_wav(os.path.join(H.tmp(self), "v.wav"), x, sr)
        return H.run_json("sound_kit.py", "voice", wav, "--engine", "autocorr", *extra)

    def near(self, got, want, rel, msg=""):
        self.assertIsNotNone(got, msg)
        self.assertLessEqual(abs(got - want), rel * abs(want), "%s: got %s, want %s +-%g%%" % (msg, got, want, rel * 100))

    def test_low_voice_with_strong_first_formant(self):
        d = self.f0(vowel(90, (280, 2250, 2900)))                  # /i/: F1 sits on the third harmonic
        self.near(d["f0"]["median_hz"], 90.0, 0.05, "90 Hz /i/")

    def test_high_voice_is_not_halved(self):
        d = self.f0(harmonics(300, [1.0 / k for k in range(1, 8)], wobble=0.02))
        self.near(d["f0"]["median_hz"], 300.0, 0.05, "300 Hz harmonics")
        d = self.f0(vowel(300, (850, 1600, 2800)))
        self.near(d["f0"]["median_hz"], 300.0, 0.05, "300 Hz vowel")

    def test_rounded_vowel_is_not_doubled(self):
        d = self.f0(vowel(150, (300, 870, 2240)))                 # /u/: F1 sits on the second harmonic
        self.near(d["f0"]["median_hz"], 150.0, 0.05, "150 Hz /u/")

    def test_clean_tones_keep_their_octave(self):
        import numpy as np
        t = np.arange(3 * 16000) / 16000.0
        for f in (100, 200, 300, 450):
            d = self.f0(0.3 * np.sin(2 * np.pi * f * t))
            self.near(d["f0"]["median_hz"], float(f), 0.05, "%d Hz sine" % f)
            d = self.f0(harmonics(f, [1, 0.5, 0.25], wobble=0.02))
            self.near(d["f0"]["median_hz"], float(f), 0.05, "%d Hz harmonics" % f)

    def test_brown_noise_has_no_pitch(self):
        import numpy as np
        walk = np.cumsum(np.random.default_rng(0).standard_normal(3 * 16000))
        walk -= np.convolve(walk, np.ones(400) / 400, "same")        # keep the slow wander, drop the drift
        d = self.f0(0.2 * walk / np.abs(walk).max())
        self.assertIsNone(d["f0"]["median_hz"], d["f0"])
        self.assertIn("unmeasured", d)

    def test_weak_music_under_voice(self):
        import numpy as np
        t = np.arange(3 * 16000) / 16000.0
        music = 0.034 * (np.sin(2 * np.pi * 130.8 * t) + 0.5 * np.sin(2 * np.pi * 261.6 * t))
        d = self.f0(harmonics(200, [1, 0.5, 0.25]) + music)
        self.near(d["f0"]["median_hz"], 200.0, 0.05, "voice over weak music")

    def test_search_range_matches_praat(self):
        d = self.f0(harmonics(450, [1, 0.5, 0.3]))
        self.near(d["f0"]["median_hz"], 450.0, 0.05, "450 Hz")
        d = self.f0(vowel(65, (700, 1200, 2600)))
        self.near(d["f0"]["median_hz"], 65.0, 0.05, "65 Hz")
        self.assertEqual(d["settings"]["f0_range_hz"], [60.0, 500.0])

    def test_level_is_from_the_mono_mix(self):
        d = self.f0(harmonics(200, [1, 0.5, 0.25]))
        self.assertIn("mono", d["settings"]["mix"])

    def test_low_sample_rate_is_flagged(self):
        d = self.f0(harmonics(200, [1, 0.5, 0.25], sr=8000), sr=8000)
        self.assertTrue(any("8000 Hz" in w and "brightness" in w for w in d["warnings"]), d["warnings"])
        d = self.f0(harmonics(200, [1, 0.5, 0.25]))
        self.assertFalse(any("brightness reads low" in w for w in d["warnings"]), d["warnings"])


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class VoiceEngineTest(unittest.TestCase):
    def test_auto_fallback_is_announced(self):
        wav, words = make_inputs(H.tmp(self))
        r = H.run_script_blocking("sound_kit.py", ["parselmouth"], "voice", wav, "--words", words, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        d = json.loads(r.stdout)
        self.assertEqual(d["pitch_engine"], "autocorr")
        self.assertTrue(any("praat-parselmouth" in w for w in d["warnings"]), d["warnings"])

    def test_praat_missing_is_refused_even_on_silence(self):
        wav = os.path.join(H.tmp(self), "silence.wav")
        H.ff("-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "3", wav)
        r = H.run_script_blocking("sound_kit.py", ["parselmouth"], "voice", wav, "--engine", "praat")
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertTrue(r.stderr.startswith("error: needs praat-parselmouth."), r.stderr)
