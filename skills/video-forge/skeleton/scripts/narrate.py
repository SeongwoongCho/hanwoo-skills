#!/usr/bin/env python3
"""narrate - synthesise the narration of an episode with this format's voice (format.json voice.knobs).

  python3 -I scripts/narrate.py <script.json> <out dir> [--spec format.json] [--dry-run] [--fit]

Adapter: voice.knobs.engine must be "supertonic-3" (the only adapter of this version; another name exits 2).
Sentences are the script's scenes joined up to a sentence end (. ? !); each is synthesised alone with
  uv run -q --no-project --with supertonic python -I scripts/narrate.py --engine-run ...
(HF_HUB_OFFLINE=1: the model is never downloaded here; doctor lists what is missing), then joined with short pauses
into <out>/narration_raw.wav, with <out>/sentences.json (start, end, chars of each sentence).
--fit: when the measured characters per second of speech fall outside voice.targets.chars_per_s, synthesise once more
with speed x (target middle / measured) (two runs at most); the runs and the speed used go to <out>/narrate.json.
--dry-run: print the command and the values, synthesise nothing.
VF_NARRATE_FAKE=1 replaces the engine by a silent stand-in (a sentence lasts chars / (VF_NARRATE_FAKE_CPS x speed)
seconds, default 5 chars/s) for tests.
Exit 0 done; 1 synthesis failed; 2 bad input or an engine without an adapter.
"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
ADAPTER = "supertonic-3"
DEFAULT_STEPS = 24
GAP_S, LEAD_S, TAIL_S = 0.22, 0.05, 0.2


def count_chars(text, lang):
    if lang == "ko":
        return len(re.sub(r"[^가-힣]", "", text))
    return len(re.sub(r"[^\w]", "", text))


def sentences_of(script):
    """Scenes joined up to a sentence end: [{text, scenes, pause_before}]."""
    sents, cur, idx, pause = [], [], [], 0.0
    for i, s in enumerate(script["scenes"]):
        n = s["n"].strip()
        if not cur:
            pause = float(s.get("pause_before", GAP_S if sents else LEAD_S))
        cur.append(n)
        idx.append(i)
        if re.search(r"[.?!。]$", n) or s.get("end"):
            sents.append({"text": " ".join(cur), "scenes": idx, "pause_before": pause})
            cur, idx = [], []
    if cur:
        sents.append({"text": " ".join(cur), "scenes": idx, "pause_before": pause})
    return sents


def engine_cmd(sent_file, out, voice, speed, steps, lang):
    return ["uv", "run", "-q", "--no-project", "--with", "supertonic", "python", "-I", os.path.abspath(__file__),
            "--engine-run", "--sentences", sent_file, "--out", out, "--voice", str(voice), "--speed", "%g" % speed,
            "--steps", str(steps), "--lang", lang]


def fake_run(sents, out, speed, lang, sr=16000):
    cps = float(os.environ.get("VF_NARRATE_FAKE_CPS", "5"))
    t, frames = 0.0, 0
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
    t = frames / sr
    return sents, t


def engine_run(a):
    """Inside the uv environment: real synthesis with supertonic (numpy, soundfile come with it)."""
    import numpy as np
    import soundfile as sf
    from supertonic import TTS
    with open(a.sentences, encoding="utf-8") as f:
        sents = json.load(f)
    tts = TTS(model=ADAPTER)
    st = tts.get_voice_style(a.voice)
    sr = tts.sample_rate
    parts, t = [], 0.0
    for s in sents:
        gap = np.zeros(int(round(s["pause_before"] * sr)), dtype=np.float32)
        parts.append(gap)
        t += len(gap) / sr
        w, _ = tts.synthesize(s["text"], voice_style=st, total_steps=a.steps, speed=a.speed, lang=a.lang)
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
    sf.write(os.path.join(a.engine_out, "narration_raw.wav"), wav, sr)
    with open(os.path.join(a.engine_out, "sentences.json"), "w", encoding="utf-8") as f:
        json.dump(sents, f, ensure_ascii=False, indent=1)
    return 0


def synth(sents, out, voice, speed, steps, lang):
    """One run. Returns the sentences with start/end, or raises RuntimeError."""
    os.makedirs(out, exist_ok=True)
    if os.environ.get("VF_NARRATE_FAKE") == "1":
        sents, _ = fake_run([dict(s) for s in sents], out, speed, lang)
    else:
        sf = os.path.join(out, "sentences.in.json")
        with open(sf, "w", encoding="utf-8") as f:
            json.dump(sents, f, ensure_ascii=False, indent=1)
        env = dict(os.environ, HF_HUB_OFFLINE="1")
        p = subprocess.run(engine_cmd(sf, out, voice, speed, steps, lang), stdin=subprocess.DEVNULL, env=env)
        if p.returncode != 0:
            raise RuntimeError("the speech engine failed (exit %d); run scripts/doctor.py --spec format.json" % p.returncode)
        with open(os.path.join(out, "sentences.json"), encoding="utf-8") as f:
            sents = json.load(f)
    for s in sents:
        s["chars"] = count_chars(s["text"], lang)
    with open(os.path.join(out, "sentences.json"), "w", encoding="utf-8") as f:
        json.dump(sents, f, ensure_ascii=False, indent=1)
    return sents


def rate(sents):
    speech = sum(s["end"] - s["start"] for s in sents)
    return round(sum(s["chars"] for s in sents) / speech, 3) if speech > 0 else None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Synthesise an episode's narration (see the module text).")
    ap.add_argument("script", nargs="?")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--spec", default=os.path.join(SKILL, "format.json"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--fit", action="store_true")
    ap.add_argument("--engine-run", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--sentences", help=argparse.SUPPRESS)
    ap.add_argument("--out", dest="engine_out", help=argparse.SUPPRESS)
    ap.add_argument("--voice", help=argparse.SUPPRESS)
    ap.add_argument("--speed", type=float, help=argparse.SUPPRESS)
    ap.add_argument("--steps", type=int, help=argparse.SUPPRESS)
    ap.add_argument("--lang", default="ko", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.engine_run:
        return engine_run(a)
    if not a.script or not a.out:
        ap.error("script and out are required")
    try:
        with open(a.spec, encoding="utf-8") as f:
            spec = json.load(f)
        with open(a.script, encoding="utf-8") as f:
            script = json.load(f)
        vk = spec["voice"]["knobs"]
    except (OSError, ValueError, KeyError) as e:
        sys.stderr.write("error: cannot read the spec or the script: %s\n" % e)
        return 2
    if vk.get("engine") != ADAPTER:
        sys.stderr.write("error: voice.knobs.engine is %r; 이 판의 끼우개는 supertonic-3뿐 (the only adapter of this "
                         "version is supertonic-3)\n" % vk.get("engine"))
        return 2
    lang = spec.get("meta", {}).get("lang", "ko")
    voice, speed = vk["voice_id"], float(vk["speed"])
    steps = int(vk.get("steps", DEFAULT_STEPS))
    target = (spec["voice"].get("targets") or {}).get("chars_per_s")
    sents = sentences_of(script)
    if a.dry_run:
        cmd = engine_cmd(os.path.join(a.out, "sentences.in.json"), a.out, voice, speed, steps, lang)
        print("HF_HUB_OFFLINE=1 " + " ".join(shlex.quote(c) for c in cmd))
        print(json.dumps({"engine": ADAPTER, "voice_id": voice, "speed": speed, "steps": steps, "lang": lang,
                          "sentences": len(sents), "chars_per_s_target": target,
                          "steps_from": "spec" if "steps" in vk else "default %d" % DEFAULT_STEPS}, ensure_ascii=False))
        return 0
    runs = []
    try:
        done = synth(sents, a.out, voice, speed, steps, lang)
        runs.append({"speed": speed, "chars_per_s": rate(done)})
        r = runs[-1]["chars_per_s"]
        if a.fit and target and r and not (target[0] <= r <= target[1]):
            speed = round(speed * ((target[0] + target[1]) / 2) / r, 3)
            done = synth(sents, a.out, voice, speed, steps, lang)
            runs.append({"speed": speed, "chars_per_s": rate(done)})
    except RuntimeError as e:
        sys.stderr.write("error: %s\n" % e)
        return 1
    last = runs[-1]
    report = {"engine": ADAPTER, "voice_id": voice, "steps": steps, "lang": lang, "runs": runs, "speed_used": last["speed"],
              "chars_per_s": last["chars_per_s"], "chars_per_s_target": target,
              "in_target": None if not target or last["chars_per_s"] is None else target[0] <= last["chars_per_s"] <= target[1]}
    with open(os.path.join(a.out, "narrate.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print("narration: %d sentences, %s chars/s at speed %g (target %s)%s" % (
        len(done), last["chars_per_s"], last["speed"], target, ", re-synthesised once" if len(runs) > 1 else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
