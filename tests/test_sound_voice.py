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
        self.assertIn("uv run -q --with numpy python -I sound_kit.py voice", r.stderr)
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

    def test_negative_min_pause_is_refused(self):
        wav, _ = make_inputs(H.tmp(self))
        r = H.run_script("sound_kit.py", "voice", wav, "--min-pause", "-0.5", ok=False)
        self.assertEqual(r.returncode, 2)
        self.assertTrue(r.stderr.startswith("error: "), r.stderr)
        self.assertNotIn("Traceback", r.stderr)
