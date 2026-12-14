"""shorts_kit audio and onsets: what the result files carry at the edges (a silent track, the onsets -o file)."""
import json
import os
import unittest

from tests import helpers as H


class SilentTrack(unittest.TestCase):
    def test_a_silent_track_has_no_music_mix_note(self):
        # the note "no silence found: normal for a mix with music" means nothing when there is no sound at all
        d = H.tmp(self)
        v = H.lavfi_video(os.path.join(d, "s.mp4"), "color=c=gray:s=64x48:r=30:d=2", 2,
                          audio="anullsrc=r=16000:cl=mono")
        H.run_script("shorts_kit.py", "audio", v, "-o", os.path.join(d, "a.json"))
        res = H.read_json(os.path.join(d, "a.json"))
        self.assertIs(res["silent"], True)
        self.assertNotIn("note", res)
        p = H.run_script("shorts_kit.py", "audio", v)
        self.assertNotIn("음악이 깔린 믹스", p.stdout)


class OnsetsFile(unittest.TestCase):
    def test_the_file_carries_the_speech_to_floor_keys(self):
        d = H.tmp(self)
        wav = os.path.join(d, "v.wav")
        H.ff("-f", "lavfi", "-i", "aevalsrc='0.3*sin(2*PI*180*t)*(between(t,0.1,0.9)+between(t,1.2,1.9))':s=16000:d=2",
             wav)
        words = os.path.join(d, "w.json")
        with open(words, "w", encoding="utf-8") as f:
            json.dump([{"word": "하나", "start": 0.1, "end": 0.9}, {"word": "둘셋.", "start": 1.2, "end": 1.9}], f,
                      ensure_ascii=False)
        H.run_script("shorts_kit.py", "onsets", wav, "--words", words, "-o", os.path.join(d, "o.json"))
        res = H.read_json(os.path.join(d, "o.json"))
        self.assertIsInstance(res["speech_to_floor_db"], float)
        self.assertIs(res["looks_mixed"], False)
        self.assertNotIn("drift_suspected", res)


if __name__ == "__main__":
    unittest.main()
