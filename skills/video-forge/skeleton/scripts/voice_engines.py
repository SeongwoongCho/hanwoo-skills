#!/usr/bin/env python3
"""voice_engines - the speech-engine adapters of this format (one adapter per engine; the spec only names the engine,
the voice id and the knob values).

  import: ENGINES (name -> adapter), get(name), names(), apply_tune(out_dir, tune), count_chars(text, lang)
  python3 -I voice_engines.py --list            registered adapters as JSON (name, kind, license, voices)

An adapter has: name, kind (local-free | local-clone | paid), license, disclosure (the synthetic-voice notice every
upload must carry), voices() (voice ids), synth(sentences, out_dir, voice_id, speed, steps, lang) -> the sentences
with start/end (writes <out_dir>/narration_raw.wav and <out_dir>/sentences.json). A clone adapter also has
clone(sample, out_dir) -> {"voice_id", "files"}.

Registered: supertonic-3 (local-free, the default) and kokoro-82m (local-free; voice ids may be blends,
"bm_fable*0.7+bm_george*0.3"; model files in .cache/kokoro-onnx under the home folder). Test stand-ins, only when VF_VOICE_FAKE=1: fake (local-free; a
harmonic tone per sentence, chars / (VF_VOICE_FAKE_CPS x speed) seconds long, default 6 chars/s; voice id "f<hz>"
sets the pitch, any other id hashes to 110-330 Hz; VF_VOICE_FAKE_F0_SPEED_EXP=k makes the pitch move with the speed,
f0 x speed^k, as a real engine's does) and fake-clone (local-clone). The local clone slot and the paid
slot hold no real adapter in this version.
VF_NARRATE_FAKE=1 makes supertonic-3 write silence instead of running the model (tests).
Standard library only; the real synthesis runs inside `uv run --no-project --with supertonic` (--engine-run).
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import array
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import wave

GAP_S, LEAD_S, TAIL_S = 0.22, 0.05, 0.2
KINDS = ("local-free", "local-clone", "paid")


def count_chars(text, lang):
    if lang == "ko":
        return len(re.sub(r"[^가-힣]", "", text))
    return len(re.sub(r"[^\w]", "", text))


def write_sentences(out, sents):
    with open(os.path.join(out, "sentences.json"), "w", encoding="utf-8") as f:
        json.dump(sents, f, ensure_ascii=False, indent=1)


def write_wav(path, samples, sr):
    """samples: array('h'), mono 16-bit."""
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(samples.tobytes())


def read_wav(path):
    """(array('h') mono, sample rate). 16-bit PCM only (what the adapters and ffmpeg here write)."""
    with wave.open(path, "rb") as w:
        if w.getsampwidth() != 2:
            raise RuntimeError("%s: only 16-bit PCM is handled" % path)
        ch, sr, raw = w.getnchannels(), w.getframerate(), w.readframes(w.getnframes())
    a = array.array("h")
    a.frombytes(raw)
    if ch > 1:
        a = array.array("h", (int(sum(a[i:i + ch]) / ch) for i in range(0, len(a), ch)))
    return a, sr


# ---- adapters ----

class SupertonicAdapter:
    name = "supertonic-3"
    kind = "local-free"
    license = ("model: OpenRAIL-M (BigScience Open RAIL-M, use-based restrictions apply); "
               "supertonic package sample code: MIT")
    disclosure = "Say in the description that the narration is a synthetic (AI-generated) voice."
    package = "supertonic"
    DEFAULT_VOICES = ["F1", "F2", "F3", "F4", "F5", "M1", "M2", "M3", "M4", "M5"]

    def model_dir(self):
        env = os.environ.get("SUPERTONIC_CACHE_DIR")
        return os.path.expanduser(env) if env else os.path.join(os.path.expanduser("~"), ".cache", "supertonic3")

    def voices(self):
        """Voice ids from the model folder's voice_styles/ (never downloads); the known list when it is absent."""
        d = os.path.join(self.model_dir(), "voice_styles")
        try:
            got = sorted(os.path.splitext(n)[0] for n in os.listdir(d) if n.endswith(".json"))
        except OSError:
            got = []
        return got or list(self.DEFAULT_VOICES)

    def command(self, sent_file, out, voice, speed, steps, lang):
        return ["uv", "run", "-q", "--no-project", "--with", self.package, "python", "-I", os.path.abspath(__file__),
                "--engine-run", "--sentences", sent_file, "--out", out, "--voice", str(voice), "--speed", "%g" % speed,
                "--steps", str(steps), "--lang", lang]

    def synth(self, sentences, out_dir, voice_id, speed, steps, lang):
        os.makedirs(out_dir, exist_ok=True)
        if os.environ.get("VF_NARRATE_FAKE") == "1":
            return silent_run([dict(s) for s in sentences], out_dir, speed, lang)
        sf = os.path.join(out_dir, "sentences.in.json")
        with open(sf, "w", encoding="utf-8") as f:
            json.dump(sentences, f, ensure_ascii=False, indent=1)
        env = dict(os.environ, HF_HUB_OFFLINE="1")
        p = subprocess.run(self.command(sf, out_dir, voice_id, speed, steps, lang), stdin=subprocess.DEVNULL, env=env)
        if p.returncode != 0:
            raise RuntimeError("the speech engine failed (exit %d); run scripts/doctor.py --spec format.json" % p.returncode)
        with open(os.path.join(out_dir, "sentences.json"), encoding="utf-8") as f:
            return json.load(f)


def silent_run(sents, out, speed, lang, sr=16000):
    """VF_NARRATE_FAKE=1: silence as long as the speech would be."""
    cps = float(os.environ.get("VF_NARRATE_FAKE_CPS", "5"))
    frames = 0
    with wave.open(os.path.join(out, "narration_raw.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        for s in sents:
            gap = int(round(s["pause_before"] * sr))
            dur = int(round(count_chars(s["text"], lang) / (cps * speed) * sr))
            w.writeframes(b"\0\0" * (gap + dur))
            s["start"] = round((frames + gap) / sr, 3)
            frames += gap + dur
            s["end"] = round(frames / sr, 3)
        w.writeframes(b"\0\0" * int(TAIL_S * sr))
    write_sentences(out, sents)
    return sents


def fake_pitch(voice_id):
    m = re.match(r"^f(\d+(?:\.\d+)?)$", str(voice_id))
    if m:
        return float(m.group(1))
    h = int(hashlib.sha256(str(voice_id).encode("utf-8")).hexdigest()[:8], 16)
    return 110.0 + h % 221


class FakeAdapter:
    """Test stand-in: a harmonic tone (pitch from the voice id) for each sentence, silence between."""
    name = "fake"
    kind = "local-free"
    license = "test stand-in (no model)"
    disclosure = "Say in the description that the narration is a synthetic voice."

    def voices(self):
        return ["f110", "f160", "f220", "f300"]

    def synth(self, sentences, out_dir, voice_id, speed, steps, lang, sr=16000):
        os.makedirs(out_dir, exist_ok=True)
        cps = float(os.environ.get("VF_VOICE_FAKE_CPS", "6"))
        f0 = fake_pitch(voice_id) * float(speed) ** float(os.environ.get("VF_VOICE_FAKE_F0_SPEED_EXP", "0"))
        sents = [dict(s) for s in sentences]
        out = array.array("h")
        for s in sents:
            out.extend([0] * int(round(s["pause_before"] * sr)))
            s["start"] = round(len(out) / sr, 3)
            n = int(round(max(1, count_chars(s["text"], lang)) / (cps * speed) * sr))
            for i in range(n):
                t = i / sr
                env = min(1.0, i / (0.01 * sr), (n - i) / (0.01 * sr))       # 10 ms ramps, no clicks
                v = (0.5 * math.sin(2 * math.pi * f0 * t) + 0.25 * math.sin(4 * math.pi * f0 * t)
                     + 0.12 * math.sin(6 * math.pi * f0 * t))
                out.append(int(9000 * env * v))
            s["end"] = round(len(out) / sr, 3)
        out.extend([0] * int(TAIL_S * sr))
        write_wav(os.path.join(out_dir, "narration_raw.wav"), out, sr)
        write_sentences(out_dir, sents)
        return sents


class FakeCloneAdapter(FakeAdapter):
    """Test stand-in for the local clone slot: the 'cloned' voice is a fake voice whose pitch comes from the sample hash."""
    name = "fake-clone"
    kind = "local-clone"
    license = "test stand-in (no model)"

    def voices(self):
        return []

    def clone(self, sample, out_dir):
        os.makedirs(out_dir, exist_ok=True)
        h = hashlib.sha256()
        if os.path.isfile(sample):
            with open(sample, "rb") as f:
                for b in iter(lambda: f.read(1 << 20), b""):
                    h.update(b)
        else:
            h.update(str(sample).encode("utf-8"))
        vid = "clone-" + h.hexdigest()[:8]
        p = os.path.join(out_dir, "voice-style.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"engine": self.name, "voice_id": vid, "note": "test stand-in, no real voice"}, f, indent=1)
        return {"voice_id": vid, "files": [os.path.basename(p)]}


class KokoroAdapter:
    """Kokoro-82M through kokoro-onnx. A voice id is one voice ("bm_fable") or a blend of voices by weight
    ("bm_fable*0.7+bm_george*0.3"). The model files are not bundled: put kokoro-v1.0.onnx and voices-v1.0.bin (release
    model-files-v1.0 of github.com/thewh1teagle/kokoro-onnx) in .cache/kokoro-onnx under the home folder, or in $KOKORO_CACHE_DIR."""
    name = "kokoro-82m"
    kind = "local-free"
    license = "model: Apache-2.0 (Kokoro-82M); kokoro-onnx package: MIT"
    disclosure = "Say in the description that the narration is a synthetic (AI-generated) voice."
    package = "kokoro-onnx==0.6.1"
    FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")
    DEFAULT_VOICES = ["am_fenrir", "am_michael", "am_onyx", "bm_daniel", "bm_fable", "bm_george", "bm_lewis", "af_heart"]

    def model_dir(self):
        env = os.environ.get("KOKORO_CACHE_DIR")
        return os.path.expanduser(env) if env else os.path.join(os.path.expanduser("~"), ".cache", "kokoro-onnx")

    def voices(self):
        return list(self.DEFAULT_VOICES)

    def command(self, sent_file, out, voice, speed, steps, lang):
        return ["uv", "run", "-q", "--no-project", "--with", self.package, "--with", "soundfile", "python", "-I",
                os.path.abspath(__file__), "--engine-run", "--engine", self.name, "--sentences", sent_file, "--out", out,
                "--voice", str(voice), "--speed", "%g" % speed, "--steps", str(steps), "--lang", lang]

    def synth(self, sentences, out_dir, voice_id, speed, steps, lang):
        os.makedirs(out_dir, exist_ok=True)
        if os.environ.get("VF_NARRATE_FAKE") == "1":
            return silent_run([dict(s) for s in sentences], out_dir, speed, lang)
        missing = [n for n in self.FILES if not os.path.isfile(os.path.join(self.model_dir(), n))]
        if missing:
            raise RuntimeError("kokoro-82m: %s missing in %s (download them from the kokoro-onnx release "
                               "model-files-v1.0)" % (", ".join(missing), self.model_dir()))
        sf = os.path.join(out_dir, "sentences.in.json")
        with open(sf, "w", encoding="utf-8") as f:
            json.dump(sentences, f, ensure_ascii=False, indent=1)
        p = subprocess.run(self.command(sf, out_dir, voice_id, speed, steps, lang), stdin=subprocess.DEVNULL)
        if p.returncode != 0:
            raise RuntimeError("the speech engine failed (exit %d)" % p.returncode)
        with open(os.path.join(out_dir, "sentences.json"), encoding="utf-8") as f:
            return json.load(f)


ENGINES = {}


def register(adapter):
    if adapter.kind not in KINDS:
        raise ValueError("adapter %s: kind must be one of %s" % (adapter.name, "|".join(KINDS)))
    ENGINES[adapter.name] = adapter


register(SupertonicAdapter())
register(KokoroAdapter())
if os.environ.get("VF_VOICE_FAKE") == "1":
    register(FakeAdapter())
    register(FakeCloneAdapter())


def get(name):
    return ENGINES.get(name)


def names(kind=None):
    return sorted(n for n, a in ENGINES.items() if kind is None or a.kind == kind)


# ---- tune: pitch shift, high-frequency tilt, pause scale (after synthesis) ----

TILT_SHELF_HZ = 2000


def have_filter(name):
    try:
        p = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return False
    return any(len(line.split()) > 1 and line.split()[1] == name for line in p.stdout.splitlines())


def scale_pauses(wav_path, sents, scale):
    """Rebuild the narration with every gap between two sentences x scale (the lead and the tail stay);
    returns the sentences with new start/end."""
    a, sr = read_wav(wav_path)
    out = array.array("h")
    new, prev_end = [], None
    for s in sents:
        st, en = int(round(s["start"] * sr)), int(round(s["end"] * sr))
        if prev_end is None:
            out.extend(a[:st])                                 # the lead stays as it is
        else:
            out.extend([0] * max(0, int(round((st - prev_end) * scale))))
        t = dict(s)
        t["start"] = round(len(out) / sr, 3)
        out.extend(a[st:en])
        t["end"] = round(len(out) / sr, 3)
        new.append(t)
        prev_end = en
    out.extend(a[prev_end if prev_end is not None else 0:])
    write_wav(wav_path, out, sr)
    return new


def apply_tune(out_dir, tune):
    """Apply voice.knobs.tune to <out_dir>/narration_raw.wav and fix <out_dir>/sentences.json.
    Returns what was applied ({} when tune is empty)."""
    tune = {k: v for k, v in (tune or {}).items() if v is not None}
    pitch, tilt, pause = float(tune.get("pitch_st", 0)), float(tune.get("tilt_db", 0)), float(tune.get("pause_scale", 1))
    if not tune:
        return {}
    wav = os.path.join(out_dir, "narration_raw.wav")
    with open(os.path.join(out_dir, "sentences.json"), encoding="utf-8") as f:
        sents = json.load(f)
    done = {"pitch_st": pitch, "tilt_db": tilt, "pause_scale": pause}
    if pause != 1:
        sents = scale_pauses(wav, sents, pause)
        write_sentences(out_dir, sents)
    filters = []
    if pitch:
        r = 2 ** (pitch / 12.0)
        if have_filter("rubberband"):
            filters.append("rubberband=pitch=%.6f" % r)
            done["pitch_method"] = "rubberband"
        else:
            with wave.open(wav, "rb") as w:
                sr = w.getframerate()
            tempo = 1.0 / r
            chain = []
            while tempo < 0.5 or tempo > 2.0:             # atempo takes 0.5-2.0 per stage
                step = 0.5 if tempo < 0.5 else 2.0
                chain.append("atempo=%g" % step)
                tempo /= step
            chain.append("atempo=%.6f" % tempo)
            filters.append("asetrate=%d,aresample=%d,%s" % (round(sr * r), sr, ",".join(chain)))
            done["pitch_method"] = "asetrate+aresample+atempo"
    if tilt:
        filters.append("volume=%.2fdB,highshelf=g=%.3f:f=%d" % (-max(0.0, tilt), tilt, TILT_SHELF_HZ))
        done["tilt_shelf_hz"] = TILT_SHELF_HZ
    if filters:
        a, sr = read_wav(wav)
        n = len(a)
        tmp = wav + ".tune.wav"
        p = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", wav, "-af", ",".join(filters), "-ac", "1", "-ar", str(sr),
                            "-c:a", "pcm_s16le", tmp], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        if p.returncode != 0:
            raise RuntimeError("ffmpeg could not apply the tune (%s): %s" % (",".join(filters), p.stderr[-500:]))
        b, _ = read_wav(tmp)
        if len(b) < n:                                     # keep the length exactly, so sentences.json stays true
            b.extend([0] * (n - len(b)))
        write_wav(wav, b[:n], sr)
        os.unlink(tmp)
    return done


# ---- --engine-run: inside the uv environment of supertonic ----

def engine_run(sent_file, out, voice, speed, steps, lang):
    import numpy as np
    import soundfile as sf
    from supertonic import TTS
    with open(sent_file, encoding="utf-8") as f:
        sents = json.load(f)
    tts = TTS(model=SupertonicAdapter.name)
    st = tts.get_voice_style(voice)
    sr = tts.sample_rate
    parts, t = [], 0.0
    for s in sents:
        gap = np.zeros(int(round(s["pause_before"] * sr)), dtype=np.float32)
        parts.append(gap)
        t += len(gap) / sr
        w, _ = tts.synthesize(s["text"], voice_style=st, total_steps=steps, speed=speed, lang=lang)
        w = w[0].astype(np.float32)
        thr = 10 ** (-45 / 20) * max(1e-6, float(np.abs(w).max()))
        nz = np.where(np.abs(w) > thr)[0]
        if len(nz):
            w = w[max(0, nz[0] - int(0.01 * sr)): min(len(w), nz[-1] + int(0.03 * sr))]
        s["start"] = round(t, 3)
        parts.append(w)
        t += len(w) / sr
        s["end"] = round(t, 3)
    parts.append(np.zeros(int(TAIL_S * sr), dtype=np.float32))
    wav = np.concatenate(parts)
    wav = wav / max(1e-6, float(np.abs(wav).max())) * (10 ** (-3 / 20))
    sf.write(os.path.join(out, "narration_raw.wav"), wav, sr, subtype="PCM_16")
    write_sentences(out, sents)
    return 0


def kokoro_run(sent_file, out, voice, speed, lang):
    import numpy as np
    import soundfile as sf
    from kokoro_onnx import Kokoro
    with open(sent_file, encoding="utf-8") as f:
        sents = json.load(f)
    d = KokoroAdapter().model_dir()
    k = Kokoro(os.path.join(d, KokoroAdapter.FILES[0]), os.path.join(d, KokoroAdapter.FILES[1]))
    parts_v = [p.split("*") for p in voice.split("+")]
    style = sum(k.get_voice_style(p[0].strip()) * (float(p[1]) if len(p) > 1 else 1.0) for p in parts_v)
    first = parts_v[0][0].strip()
    klang = {"en": "en-gb" if first.startswith("b") else "en-us"}.get(lang, lang)
    parts, t, sr = [], 0.0, 24000
    for s in sents:
        w, sr = k.create(s["text"], voice=style, speed=speed, lang=klang)
        w = w.astype(np.float32)
        gap = np.zeros(int(round(s["pause_before"] * sr)), dtype=np.float32)
        parts.append(gap)
        t += len(gap) / sr
        thr = 10 ** (-45 / 20) * max(1e-6, float(np.abs(w).max()))
        nz = np.where(np.abs(w) > thr)[0]
        if len(nz):
            w = w[max(0, nz[0] - int(0.01 * sr)): min(len(w), nz[-1] + int(0.03 * sr))]
        s["start"] = round(t, 3)
        parts.append(w)
        t += len(w) / sr
        s["end"] = round(t, 3)
    parts.append(np.zeros(int(TAIL_S * sr), dtype=np.float32))
    wav = np.concatenate(parts)
    wav = wav / max(1e-6, float(np.abs(wav).max())) * (10 ** (-3 / 20))
    sf.write(os.path.join(out, "narration_raw.wav"), wav, sr, subtype="PCM_16")
    write_sentences(out, sents)
    return 0


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Speech-engine adapters (see the module text).")
    ap.add_argument("--list", action="store_true", help="print the registered adapters as JSON")
    ap.add_argument("--engine-run", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--engine", default="supertonic-3", help=argparse.SUPPRESS)
    ap.add_argument("--sentences", help=argparse.SUPPRESS)
    ap.add_argument("--out", help=argparse.SUPPRESS)
    ap.add_argument("--voice", help=argparse.SUPPRESS)
    ap.add_argument("--speed", type=float, help=argparse.SUPPRESS)
    ap.add_argument("--steps", type=int, help=argparse.SUPPRESS)
    ap.add_argument("--lang", default="ko", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.engine_run and a.engine == KokoroAdapter.name:
        return kokoro_run(a.sentences, a.out, a.voice, a.speed, a.lang)
    if a.engine_run:
        return engine_run(a.sentences, a.out, a.voice, a.speed, a.steps, a.lang)
    print(json.dumps([{"name": n, "kind": e.kind, "license": e.license, "disclosure": e.disclosure, "voices": e.voices()}
                      for n, e in sorted(ENGINES.items())], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
