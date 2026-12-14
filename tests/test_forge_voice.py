"""video-forge voice tools: voice_engines.py adapters, voices.py (rank), voice_tune.py (tune within limits),
voice_clone.py (consent, refusals, deferral). The fake engines (VF_VOICE_FAKE=1) stand in for real speech."""
import hashlib
import json
import os
import subprocess
import sys
import unittest

from tests import helpers as H

VF = os.path.join(H.REPO, "skills", "video-forge")
NEEDS = "needs numpy (run tools/test.sh full)"
SENTENCES = ["맨홀 뚜껑은 왜 둥글까요?", "둥근 뚜껑은 어느 방향으로 돌려도 구멍에 빠지지 않습니다.",
             "그래서 길 위의 맨홀은 거의 다 둥급니다."]


def run(script, *args, env=None):
    e = dict(os.environ)
    for k in ("VF_VOICE_FAKE", "VF_VOICE_FAKE_CPS", "VF_NARRATE_FAKE"):
        e.pop(k, None)
    e.update(env or {})
    return subprocess.run([sys.executable, "-I", os.path.join(VF, "scripts", script)] + [str(a) for a in args],
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, env=e, timeout=600)


def fake(*args, **kw):
    return run(*args, env=dict(kw.pop("env", {}), VF_VOICE_FAKE="1"))


def read(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def write(p, obj):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    return p


def sentences_file(d):
    p = os.path.join(d, "s.txt")
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(SENTENCES) + "\n")
    return p


def target(d, f0, cps=6.0, pause=0.05, centroid=None, iqr=0.0, name="t.json"):
    """A hand-made `sound_kit.py voice`-shaped target."""
    return write(os.path.join(d, name), {
        "label": name, "pitch_engine": "praat" if H.HAVE_PRAAT else "autocorr", "with_words": True,
        "f0": {"median_hz": f0, "iqr_semitones": iqr}, "rate": {"chars_per_s_speaking": cps},
        "pauses": {"share": pause}, "brightness": {"centroid_hz": centroid}})


class Engines(unittest.TestCase):
    def ve(self, fake_on):
        e = dict(os.environ)
        e.pop("VF_VOICE_FAKE", None)
        if fake_on:
            e["VF_VOICE_FAKE"] = "1"
        p = subprocess.run([sys.executable, "-I", os.path.join(VF, "skeleton", "scripts", "voice_engines.py"), "--list"],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, env=e, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        return {x["name"]: x for x in json.loads(p.stdout)}

    def test_registry(self):
        got = self.ve(False)
        self.assertEqual(sorted(got), ["supertonic-3"])
        st = got["supertonic-3"]
        self.assertEqual(st["kind"], "local-free")
        self.assertIn("OpenRAIL", st["license"])
        self.assertIn("synthetic", st["disclosure"])
        self.assertTrue(st["voices"])
        self.assertFalse([n for n, x in got.items() if x["kind"] in ("local-clone", "paid")])
        got = self.ve(True)
        self.assertEqual(sorted(got), ["fake", "fake-clone", "supertonic-3"])
        self.assertEqual(got["fake-clone"]["kind"], "local-clone")

    def test_unknown_engine_exits_2_with_the_names(self):
        d = H.tmp(self)
        p = run("voices.py", "--sentences", sentences_file(d), "--target", target(d, 200), "--out", os.path.join(d, "o"),
                "--engine", "nope")
        self.assertEqual(p.returncode, 2)
        self.assertIn("supertonic-3", p.stderr)


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class Voices(unittest.TestCase):
    def test_rank_is_by_distance_with_ab_and_timing(self):
        d = H.tmp(self)
        out = os.path.join(d, "o")
        p = fake("voices.py", "--sentences", sentences_file(d), "--target", target(d, 210), "--out", out,
                 "--engine", "fake", "--voices", "f110,f300,f220,f160", "--top", "3")
        self.assertEqual(p.returncode, 0, p.stderr)
        r = read(os.path.join(out, "rank.json"))
        order = [x["voice_id"] for x in r["ranking"]]
        self.assertEqual(order, ["f220", "f160", "f300", "f110"])
        dist = [x["distance"] for x in r["ranking"]]
        self.assertEqual(dist, sorted(dist))
        self.assertEqual([x["rank"] for x in r["ranking"]], [1, 2, 3, 4])
        self.assertAlmostEqual(r["ranking"][0]["values"]["f0_median_hz"], 220, delta=3)
        for k in ("f0_median_hz", "f0_iqr_st", "chars_per_s_speaking", "pause_share", "centroid_hz"):
            self.assertIn(k, r["ranking"][0]["values"])
        self.assertEqual(r["engine"], "fake")
        cues = read(os.path.join(out, "ab.json"))
        self.assertEqual([c["label"] for c in cues], order[:3])
        self.assertTrue(os.path.isfile(os.path.join(out, "ab.wav")))
        t = read(os.path.join(out, "voices.json"))
        self.assertEqual([v["voice_id"] for v in t["voices"]], ["f110", "f300", "f220", "f160"])
        self.assertTrue(all("synth_s" in v and "measure_s" in v for v in t["voices"]))

    def test_several_targets_make_a_median_target(self):
        d = H.tmp(self)
        out = os.path.join(d, "o")
        ts = [target(d, f, name="t%d.json" % i) for i, f in enumerate((150, 300, 160))]
        p = fake("voices.py", "--sentences", sentences_file(d), "--target", *ts, "--out", out, "--engine", "fake",
                 "--voices", "f160,f300")
        self.assertEqual(p.returncode, 0, p.stderr)
        t = read(os.path.join(out, "target.json"))
        self.assertEqual(t["f0"]["median_hz"], 160)
        self.assertEqual(read(os.path.join(out, "rank.json"))["ranking"][0]["voice_id"], "f160")


@unittest.skipUnless(H.HAVE_NUMPY, NEEDS)
class Tune(unittest.TestCase):
    def tune(self, d, t, *extra):
        out = os.path.join(d, "tune")
        p = fake("voice_tune.py", "--engine", "fake", "--voice", "f220", "--target", t, "--sentences", sentences_file(d),
                 "--out", out, *extra)
        self.assertEqual(p.returncode, 0, p.stderr)
        return read(os.path.join(out, "tune.json")), p.stdout, out

    def test_pitch_and_speed_move_toward_the_target(self):
        d = H.tmp(self)
        r, out, folder = self.tune(d, target(d, 220 * 2 ** (1.5 / 12), cps=6.6, pause=0.05))
        self.assertAlmostEqual(r["knobs"]["pitch_st"], 1.5, delta=0.1)
        self.assertAlmostEqual(r["knobs"]["speed"], 1.1, delta=0.03)
        for k in ("f0_median_hz", "chars_per_s_speaking"):
            self.assertTrue(r["dims"][k]["moved_toward"], r["dims"][k])
        self.assertAlmostEqual(r["dims"]["f0_median_hz"]["after"], 220 * 2 ** (1.5 / 12), delta=4)
        self.assertLess(r["distance"]["after"], r["distance"]["before"])
        self.assertEqual(r["over_limit"], [])
        self.assertIsNone(r["advice"])
        self.assertEqual(r["limits"]["status"], "default, to be confirmed by listening")
        self.assertIn("6.4", r["limits"]["basis"])
        self.assertEqual(r["limits"]["pitch_st"], [-2.0, 2.0])
        self.assertEqual(set(r["patch"]), {"/voice/knobs/speed", "/voice/knobs/tune/pitch_st", "/voice/knobs/tune/tilt_db",
                                           "/voice/knobs/tune/pause_scale"})
        cues = read(os.path.join(folder, "ab-tune.json"))
        self.assertEqual([c["label"] for c in cues], ["before", "after"])
        self.assertNotIn("warning", out)

    def test_over_the_limit_advises_another_voice(self):
        d = H.tmp(self)
        r, out, _ = self.tune(d, target(d, 220 * 2 ** (5 / 12), cps=9.0))
        knobs = {o["knob"]: o for o in r["over_limit"]}
        self.assertIn("pitch_st", knobs)
        self.assertIn("speed", knobs)
        self.assertEqual(r["knobs"]["pitch_st"], 2.0)
        self.assertEqual(r["knobs"]["speed"], 1.2)
        self.assertAlmostEqual(knobs["pitch_st"]["wanted"], 5.0, delta=0.1)
        self.assertIn("another candidate", r["advice"])
        self.assertIn("warning:", out)
        self.assertTrue(r["dims"]["f0_median_hz"]["moved_toward"])

    def test_limits_file_overrides(self):
        d = H.tmp(self)
        lim = write(os.path.join(d, "L.json"), {"pitch_st": [-6, 6]})
        r, _, _ = self.tune(d, target(d, 220 * 2 ** (5 / 12)), "--limits", lim)
        self.assertNotIn("pitch_st", [o["knob"] for o in r["over_limit"]])
        self.assertAlmostEqual(r["knobs"]["pitch_st"], 5.0, delta=0.1)
        self.assertEqual(r["limits"]["source"], "L.json")


class Clone(unittest.TestCase):
    CONSENT = ["--consent-who", "voice owner", "--consent-when", "2026-12-15", "--consent-scope", "this format only"]

    def setUp(self):
        self.d = H.tmp(self)
        self.work = os.path.join(self.d, "work")
        os.makedirs(os.path.join(self.work, "refs", "ref1"))
        self.ref_audio = os.path.join(self.work, "refs", "ref1", "audio.16k.wav")
        H.ff("-f", "lavfi", "-i", "sine=f=200:d=0.5:sample_rate=16000", self.ref_audio)
        write(os.path.join(self.work, "refs", "ref1", "info.json"), {"id": "AbCdEfGhIjK", "extractor_key": "Youtube"})
        write(os.path.join(self.work, "intake.json"), {"refs": {"state": "given", "value": [
            "https://www.youtube.com/shorts/ZyXwVuTsRqP"], "by": "human", "at": "2026-12-15"}})
        self.own = os.path.join(self.d, "my-voice.wav")
        H.ff("-f", "lavfi", "-i", "sine=f=150:d=0.5:sample_rate=16000", self.own)

    def refusals(self):
        p = os.path.join(self.work, "voice", "clone", "refusals.jsonl")
        if not os.path.isfile(p):
            return []
        with open(p, encoding="utf-8") as f:
            return [json.loads(x)["reason"] for x in f if x.strip()]

    def test_no_consent_is_refused(self):
        p = fake("voice_clone.py", "--sample", self.own, "--work", self.work, "--consent-who", "x")
        self.assertEqual(p.returncode, 3)
        self.assertIn("REFUSED no_consent", p.stdout)
        self.assertEqual(self.refusals(), ["no_consent"])
        self.assertFalse(os.path.exists(os.path.join(self.work, "voice", "clone", "consent.json")))

    def test_an_address_needs_own_confirmation(self):
        p = fake("voice_clone.py", "--sample", "https://youtu.be/QwErTyUiOpA", "--work", self.work, *self.CONSENT)
        self.assertEqual(p.returncode, 3)
        self.assertIn("REFUSED url_not_confirmed_own", p.stdout)
        # a reference address stays refused even when the person says it is theirs but nobody is named
        p = fake("voice_clone.py", "--sample", "https://www.youtube.com/watch?v=ZyXwVuTsRqP", "--work", self.work,
                 *self.CONSENT, "--own-confirmed")
        self.assertEqual(p.returncode, 3)
        self.assertIn("REFUSED same_as_reference", p.stdout)
        self.assertEqual(self.refusals(), ["url_not_confirmed_own", "same_as_reference"])

    def test_same_as_reference_by_hash_path_and_id(self):
        copy = os.path.join(self.d, "copy.wav")
        with open(self.ref_audio, "rb") as f, open(copy, "wb") as g:
            g.write(f.read())
        link = os.path.join(self.d, "link.wav")
        os.symlink(self.ref_audio, link)
        named = os.path.join(self.d, "clip-AbCdEfGhIjK.wav")
        H.ff("-f", "lavfi", "-i", "sine=f=300:d=0.5:sample_rate=16000", named)
        for sample, by in ((copy, "sha256"), (link, "path"), (named, "video id in the file name")):
            p = fake("voice_clone.py", "--sample", sample, "--work", self.work, *self.CONSENT)
            self.assertEqual(p.returncode, 3, (sample, p.stdout, p.stderr))
            self.assertIn("REFUSED same_as_reference", p.stdout)
            self.assertIn(by, p.stdout)
        # an extra --refs folder counts too
        extra = os.path.join(self.d, "more-refs")
        os.makedirs(extra)
        with open(self.own, "rb") as f, open(os.path.join(extra, "source.m4a"), "wb") as g:
            g.write(f.read())
        p = fake("voice_clone.py", "--sample", self.own, "--work", self.work, *self.CONSENT, "--refs", extra)
        self.assertEqual(p.returncode, 3)
        # confirmed as one's own (with who answered): passes and the answer is recorded
        src = write(os.path.join(self.d, "sources.json"), {})
        p = fake("voice_clone.py", "--sample", copy, "--work", self.work, *self.CONSENT, "--own-confirmed",
                 "--confirmed-by", "voice owner", "--sources", src)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        c = read(os.path.join(self.work, "voice", "clone", "consent.json"))
        self.assertTrue(c["own_confirmed"])
        self.assertEqual(c["confirmed_by"], "voice owner")
        self.assertEqual(c["same_as_reference"][0]["by"], "sha256")
        self.assertIn("own voice confirmed by voice owner", read(src)["/voice/assets/clone_sample"]["note"])

    def test_pass_clones_and_writes_sources(self):
        src = write(os.path.join(self.d, "sources.json"), {"/voice/knobs": {"kind": "knob", "src": "default", "owner": "human"}})
        p = fake("voice_clone.py", "--sample", self.own, "--work", self.work, *self.CONSENT, "--sources", src)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("CLONED fake-clone", p.stdout)
        cd = os.path.join(self.work, "voice", "clone")
        c = read(os.path.join(cd, "consent.json"))
        with open(self.own, "rb") as f:
            self.assertEqual(c["sample"]["sha256"], hashlib.sha256(f.read()).hexdigest())
        self.assertEqual((c["who"], c["when"], c["scope"]), ("voice owner", "2026-12-15", "this format only"))
        v = read(os.path.join(cd, "voice.json"))
        self.assertEqual(v["engine"], "fake-clone")
        self.assertTrue(v["voice_id"].startswith("clone-"))
        e = read(src)["/voice/assets/clone_sample"]
        self.assertEqual((e["kind"], e["src"]), ("asset", "given"))
        self.assertEqual(e["consent"], {"who": "voice owner", "when": "2026-12-15", "scope": "this format only"})
        self.assertIn("/voice/knobs", read(src))
        self.assertEqual(self.refusals(), [])

    def test_no_clone_engine_defers_and_keeps_consent(self):
        p = run("voice_clone.py", "--sample", self.own, "--work", self.work, *self.CONSENT)
        self.assertEqual(p.returncode, 1)
        self.assertIn("DEFERRED no_clone_engine", p.stdout)
        self.assertTrue(os.path.isfile(os.path.join(self.work, "voice", "clone", "consent.json")))

    def test_own_address_passes_checks_then_waits_for_a_file(self):
        p = fake("voice_clone.py", "--sample", "https://youtu.be/QwErTyUiOpA", "--work", self.work, *self.CONSENT,
                 "--own-confirmed", "--confirmed-by", "voice owner")
        self.assertEqual(p.returncode, 1)
        self.assertIn("DEFERRED url_needs_file", p.stdout)


if __name__ == "__main__":
    unittest.main()
