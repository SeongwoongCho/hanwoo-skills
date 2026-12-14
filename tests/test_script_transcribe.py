"""script_kit.py transcribe: argument errors, the missing-package message, the transcript shape (plan Task 16).
The real speech recognition runs only with VM_HEAVY=1 (tools/test.sh heavy)."""
import importlib.util
import os
import sys
import unittest

from tests import helpers as H

HAVE_FW = importlib.util.find_spec("faster_whisper") is not None
KEYS = ["duration", "file", "lang_prob", "language", "measurer", "model", "segments"]
SPOKEN = "Manhole covers are round because a circle can not fall through its own hole"


def load_kit():
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("script_kit", os.path.join(H.SCRIPTS, "script_kit.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def touch(path):
    with open(path, "wb") as f:
        f.write(b"\0" * 16)
    return path


class TranscribeLightTest(unittest.TestCase):
    def test_missing_input_is_an_error(self):
        t = H.tmp(self)
        p = H.run_script("script_kit.py", "transcribe", os.path.join(t, "nope.wav"), "-o", os.path.join(t, "o.json"), ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertTrue(p.stderr.startswith("error: no such file"), p.stderr)

    def test_out_is_required(self):
        t = H.tmp(self)
        p = H.run_script("script_kit.py", "transcribe", touch(os.path.join(t, "a.wav")), ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("-o", p.stderr)

    def test_several_inputs_need_a_folder(self):
        t = H.tmp(self)
        a, b = touch(os.path.join(t, "a.wav")), touch(os.path.join(t, "b.wav"))
        p = H.run_script("script_kit.py", "transcribe", a, b, "-o", touch(os.path.join(t, "out.json")), ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("must be a folder", p.stderr)
        os.makedirs(os.path.join(t, "x"))
        same = touch(os.path.join(t, "x", "a.wav"))
        p = H.run_script("script_kit.py", "transcribe", a, same, "-o", os.path.join(t, "outdir"), ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("share a file name", p.stderr)

    @unittest.skipIf(HAVE_FW, "faster-whisper is installed here, so the missing-package message cannot show")
    def test_missing_package_says_how_to_run(self):
        t = H.tmp(self)
        p = H.run_script("script_kit.py", "transcribe", touch(os.path.join(t, "a.wav")), "-o", os.path.join(t, "o.json"), ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("error: needs faster-whisper. Run: uv run -q --no-project --with faster-whisper python -I script_kit.py",
                      p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        self.assertFalse(os.path.exists(os.path.join(t, "o.json")))

    def test_transcript_shape_from_recogniser_pieces(self):
        kit = load_kit()
        raw = [(0.0, 1.23456, " 둥근 뚜껑은 ", [(" 둥근", 0.0, 0.5), (" 뚜껑", 0.5, 1.0), ("은", 1.0, 1.23456)]),
               (1.5, 2.5, " 빠지지 않습니다.", [(" 빠지지", 1.5, 2.0), (" 않습니다", 2.0, 2.4), (".", 2.4, 2.5)])]
        d = kit.build_transcript("a.wav", "ko", 0.98765, 3.21987, "small", raw)
        self.assertEqual(sorted(d), KEYS)
        self.assertEqual(d["measurer"]["name"], "video-measure")
        self.assertEqual((d["file"], d["language"], d["lang_prob"], d["duration"], d["model"]),
                         ("a.wav", "ko", 0.988, 3.22, "small"))
        self.assertEqual(d["segments"][0], {"start": 0.0, "end": 1.235, "text": "둥근 뚜껑은",
                                            "words": [{"word": "둥근", "start": 0.0, "end": 0.5},
                                                      {"word": "뚜껑은", "start": 0.5, "end": 1.235}]})
        self.assertEqual([w["word"] for w in d["segments"][1]["words"]], ["빠지지", "않습니다."])
        ja = kit.build_transcript("j.wav", "ja", 1, 1, "small", [(0, 1, "まるい", [("まる", 0, 0.5), ("い", 0.5, 1)])])
        self.assertEqual([w["word"] for w in ja["segments"][0]["words"]], ["まる", "い"])

    def test_structure_reads_what_transcribe_writes(self):
        kit = load_kit()
        raw = [(0.0, 2.5, " 둥근 뚜껑은 빠지지 않습니다.", [(" 둥근", 0.0, 0.5), (" 뚜껑", 0.5, 1.0), ("은", 1.0, 1.2),
                                                  (" 빠지지", 1.5, 2.0), (" 않습니다.", 2.0, 2.5)])]
        path = os.path.join(H.tmp(self), "a.transcript.json")
        kit.C.write_json(path, kit.build_transcript("a.wav", "ko", 0.99, 3.0, "small", raw))
        d = H.run_json("script_kit.py", "structure", path)
        self.assertEqual(d["source"]["kind"], "transcript")
        self.assertEqual([(s["start"], s["end"], s["chars"]) for s in d["sentences"]], [(0.0, 2.5, 12)])
        self.assertEqual(d["summary"]["duration_s"], 3.0)


@unittest.skipUnless(H.HEAVY, "speech recognition: set VM_HEAVY=1 and run with faster-whisper (tools/test.sh heavy)")
class TranscribeHeavyTest(unittest.TestCase):
    def test_video_with_english_speech(self):
        t = H.tmp(self)
        video = os.path.join(t, "talk.mp4")
        H.lavfi_video(video, "color=c=gray:s=270x480:r=30", 7, audio="flite=text='%s':voice=slt" % SPOKEN)
        out = os.path.join(t, "talk.transcript.json")
        p = H.run_script("script_kit.py", "transcribe", video, "-o", out, "--lang", "en", timeout=1500)
        self.assertIn("-> " + out, p.stdout)
        d = H.read_json(out)
        self.assertEqual(sorted(d), KEYS)
        self.assertEqual((d["language"], d["model"], d["file"]), ("en", "small", video))
        self.assertTrue(3.0 < d["duration"] < 8.0, d["duration"])
        words = [w for s in d["segments"] for w in s["words"]]
        self.assertGreaterEqual(len(words), 8)
        self.assertTrue(all(sorted(w) == ["end", "start", "word"] for w in words))
        self.assertTrue(all(0 <= w["start"] < w["end"] <= d["duration"] + 0.5 for w in words), words)
        self.assertEqual([w["start"] for w in words], sorted(w["start"] for w in words))
        said = " ".join(s["text"] for s in d["segments"]).lower()
        hits = [k for k in ("manhole", "covers", "round", "because", "circle", "fall", "through", "hole") if k in said]
        self.assertGreaterEqual(len(hits), 4, said)
        folder = os.path.join(t, "many")
        os.makedirs(folder)
        H.run_script("script_kit.py", "transcribe", video, "-o", folder, "--lang", "en", timeout=1500)
        self.assertTrue(os.path.isfile(os.path.join(folder, "talk.transcript.json")))


class TranscribeTrustTest(unittest.TestCase):
    """Things the plan did not list: doubtful text gets warnings, silence is unmeasured, outputs are safe."""

    def test_warnings_for_doubtful_recognition(self):
        kit = load_kit()
        self.assertEqual(kit.recognition_warnings(True, 0.99, [(0.0, 1.0, 0.01, 1.2)]), [])
        w = kit.recognition_warnings(True, 0.3, [(3.0, 4.0, 0.95, 1.0), (12.5, 14.0, 0.7, 3.0), (20.0, 21.0, 0.0, 1.0)])
        self.assertEqual(len(w), 3, w)
        nonspeech = [x for x in w if "non-speech" in x][0]
        self.assertIn("2 of 3", nonspeech)
        self.assertIn("3.0 s", nonspeech)
        self.assertIn("12.5 s", nonspeech)
        self.assertEqual(kit.recognition_warnings(False, 0.3, []), [])

    def test_no_speech_prob_alone_triggers_the_warning(self):
        kit = load_kit()
        self.assertEqual(len(kit.recognition_warnings(False, 1.0, [(1.0, 2.0, 0.61, None)])), 1)
        self.assertEqual(kit.recognition_warnings(False, 1.0, [(1.0, 2.0, 0.6, None), (2.0, 3.0, None, None)]), [])

    def test_glue_rules(self):
        kit = load_kit()
        for lang in ("zh", "ja", "th", "lo", "my", "yue"):
            self.assertEqual(len(kit.merge_word_tokens([("a", 0, 1), ("b", 1, 2)], lang)), 2, lang)
        self.assertEqual(len(kit.merge_word_tokens([("a", 0, 1), ("b", 1, 2)], "ko")), 1)
        # an end time that runs backwards must not shorten the word
        w = kit.merge_word_tokens([(" ab", 0, 2.0), ("c", 1.5, 1.8)], "en")
        self.assertEqual(w, [{"word": "abc", "start": 0.0, "end": 2.0}])

    def test_pieces_without_times_are_skipped_and_counted(self):
        kit = load_kit()
        raw = [(0.0, 2.0, " a b c", [(" a", 0.0, 0.5), (" b", None, None), ("c", 1.0, None), (" d", 1.0, 2.0)])]
        d = kit.build_transcript("a.wav", "en", 0.9, 2.0, "small", raw)
        self.assertEqual([w["word"] for w in d["segments"][0]["words"]], ["a", "d"])
        self.assertTrue(any("2 word piece" in x for x in d["warnings"]), d.get("warnings"))

    def test_bad_language_code_is_refused_before_the_model(self):
        import types
        kit = load_kit()
        fake = types.ModuleType("faster_whisper")
        tok = types.ModuleType("faster_whisper.tokenizer")
        tok._LANGUAGE_CODES = ("en", "ko", "ja")
        fake.tokenizer = tok

        loaded = []

        def boom(*a, **k):
            loaded.append(1)
            raise AssertionError("model must not load")
        fake.WhisperModel = boom
        old = {k: sys.modules.get(k) for k in ("faster_whisper", "faster_whisper.tokenizer")}
        sys.modules["faster_whisper"], sys.modules["faster_whisper.tokenizer"] = fake, tok

        def restore():
            for k, v in old.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v
        self.addCleanup(restore)
        t = H.tmp(self)
        wav = touch(os.path.join(t, "a.wav"))
        ns = types.SimpleNamespace(inputs=[wav], out=os.path.join(t, "o.json"), model="small", lang="kr")
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as cm:
            kit.cmd_transcribe(ns)
        self.assertEqual((cm.exception.code, loaded), (2, []))
        self.assertIn("'kr'", err.getvalue())
        self.assertIn("ko", err.getvalue())

    def test_silence_rule_pure(self):
        kit = load_kit()
        if not H.HAVE_NUMPY:
            self.skipTest("needs numpy")
        import numpy as np
        z = np.zeros(32000, dtype=np.float32)
        self.assertIsNotNone(kit.silence_reason(z))
        click = z.copy()
        click[8000:8010] = 0.9
        self.assertIsNotNone(kit.silence_reason(click))
        talk = np.full(32000, 0.05, dtype=np.float32)
        self.assertIsNone(kit.silence_reason(talk))

    def test_a_quiet_short_phrase_is_sound(self):
        # Peak about -48 dBFS, RMS about -51 dBFS for one second: the loudness bar sits 30 dB under the peak,
        # not at a fixed -50 dBFS, so a quiet recording is still sent to the recogniser.
        kit = load_kit()
        if not H.HAVE_NUMPY:
            self.skipTest("needs numpy")
        import numpy as np
        x = np.zeros(48000, dtype=np.float32)
        t = np.arange(16000) / 16000.0
        x[16000:32000] = 0.004 * np.sin(2 * np.pi * 200 * t)
        self.assertIsNone(kit.silence_reason(x))
        click = np.zeros(32000, dtype=np.float32)
        click[8000:8010] = 0.004
        self.assertIn("-78 dBFS", kit.silence_reason(click))

    def test_room_noise_with_a_click_is_silence(self):
        # Hiss with an RMS of -65 dBFS and one -40 dBFS click: every frame clears the bar 30 dB under the peak,
        # but none stands out from the floor of the frames, so there is nothing to recognise.
        kit = load_kit()
        if not H.HAVE_NUMPY:
            self.skipTest("needs numpy")
        import numpy as np
        rng = np.random.default_rng(0)
        hiss = rng.normal(0, 10 ** (-65 / 20), 48000).astype(np.float32)
        x = hiss.copy()
        x[16000] = 10 ** (-40 / 20)
        why = kit.silence_reason(x)
        self.assertIsNotNone(why)
        self.assertIn("silent apart from 0.00 s", why)
        # The same hiss under a quiet phrase (RMS about -51 dBFS) is still sound.
        t = np.arange(16000) / 16000.0
        y = hiss.copy()
        y[16000:32000] += (0.004 * np.sin(2 * np.pi * 200 * t)).astype(np.float32)
        self.assertIsNone(kit.silence_reason(y))

    def test_speech_level_tones_are_sound(self):
        # Bursts of a three-tone chord at an everyday speech level (RMS about -23 dBFS) with short gaps.
        kit = load_kit()
        if not H.HAVE_NUMPY:
            self.skipTest("needs numpy")
        import numpy as np
        t = np.arange(48000) / 16000.0
        chord = sum(np.sin(2 * np.pi * f * t) for f in (220, 440, 880)) * 0.05
        x = (chord * ((t % 0.5) < 0.35)).astype(np.float32)
        self.assertIsNone(kit.silence_reason(x))

    def test_warnings_and_unmeasured_keys_only_when_present(self):
        kit = load_kit()
        d = kit.build_transcript("a.wav", "ko", 0.9, 1, "small", [], ["x"], None)
        self.assertEqual((d["warnings"], "unmeasured" in d), (["x"], False))
        d = kit.build_transcript("a.wav", None, None, 1, "small", [], None, "silent")
        self.assertEqual((d["unmeasured"], d["lang_prob"], "warnings" in d), ("silent", None, False))

    def test_same_path_is_refused_before_loading_anything(self):
        t = H.tmp(self)
        a = touch(os.path.join(t, "a.json"))
        p = H.run_script("script_kit.py", "transcribe", a, "-o", a, ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("overwrite an input", p.stderr)

    @unittest.skipUnless(H.HAVE_NUMPY, "needs numpy (run tools/test.sh full)")
    def test_silence_is_unmeasured_and_the_model_is_not_asked(self):
        import types
        kit = load_kit()
        t = H.tmp(self)
        wav = os.path.join(t, "quiet.wav")
        H.ff("-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "2", wav)
        calls = []

        class Model:
            def __init__(self, *a, **k):
                pass

            def transcribe(self, *a, **k):
                calls.append(1)
                raise AssertionError("must not run on silence")

        fake = types.ModuleType("faster_whisper")
        fake.WhisperModel = Model
        old = sys.modules.get("faster_whisper")
        sys.modules["faster_whisper"] = fake
        self.addCleanup(lambda: sys.modules.pop("faster_whisper") if old is None else sys.modules.update(faster_whisper=old))
        out = os.path.join(t, "q.transcript.json")
        ns = types.SimpleNamespace(inputs=[wav], out=out, model="small", lang="auto")
        kit.cmd_transcribe(ns)
        d = H.read_json(out)
        self.assertIn("silent", d["unmeasured"])
        self.assertEqual((calls, d["segments"], d["language"]), ([], [], None))
        self.assertEqual([n for n in os.listdir(t) if ".tmp-" in n], [])

    @unittest.skipUnless(H.HAVE_NUMPY, "needs numpy (run tools/test.sh full)")
    def test_a_single_click_in_silence_is_still_silence(self):
        import types
        kit = load_kit()
        t = H.tmp(self)
        wav = os.path.join(t, "click.wav")
        H.ff("-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-f", "lavfi", "-i", "sine=f=1000:d=0.01:r=16000",
             "-filter_complex", "[0][1]amix=inputs=2:duration=first:normalize=0", "-t", "2", wav)

        class Model:
            def __init__(self, *a, **k):
                pass

            def transcribe(self, *a, **k):
                raise AssertionError("must not run on a click in silence")

        fake = types.ModuleType("faster_whisper")
        fake.WhisperModel = Model
        old = sys.modules.get("faster_whisper")
        sys.modules["faster_whisper"] = fake
        self.addCleanup(lambda: sys.modules.pop("faster_whisper") if old is None else sys.modules.update(faster_whisper=old))
        out = os.path.join(t, "c.transcript.json")
        kit.cmd_transcribe(types.SimpleNamespace(inputs=[wav], out=out, model="small", lang="auto"))
        self.assertIn("silent", H.read_json(out)["unmeasured"])
