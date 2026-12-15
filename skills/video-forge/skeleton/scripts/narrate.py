#!/usr/bin/env python3
"""narrate - synthesise the narration of an episode with this format's voice (format.json voice.knobs).

  python3 -I scripts/narrate.py <script.json> <out dir> [--spec format.json] [--dry-run] [--fit]

Adapter: voice.knobs.engine names an adapter of scripts/voice_engines.py (supertonic-3 by default; a name with no
adapter exits 2 and lists the registered ones).
Sentences are the script's scenes joined up to a sentence end (. ? !); the adapter synthesises each alone (supertonic-3:
  uv run -q --no-project --with supertonic python -I scripts/voice_engines.py --engine-run ...
with HF_HUB_OFFLINE=1: the model is never downloaded here; doctor lists what is missing), then joins them with short
pauses into <out>/narration_raw.wav, with <out>/sentences.json (start, end, chars of each sentence).
--fit: when the measured characters per second of speech fall outside voice.targets.chars_per_s, synthesise once more
with speed x (target middle / measured) (two runs at most); the runs and the speed used go to <out>/narrate.json.
voice.knobs.tune (optional) is applied after synthesis with ffmpeg: pitch_st (semitones, length kept: rubberband, else
asetrate+aresample+atempo), tilt_db (high shelf at 2 kHz), pause_scale (x every gap between two sentences);
sentences.json is fixed to the tuned sound and narrate.json records what was applied ("tune").
--dry-run: print the command and the values, synthesise nothing.
VF_NARRATE_FAKE=1 replaces the engine by a silent stand-in (a sentence lasts chars / (VF_NARRATE_FAKE_CPS x speed)
seconds, default 5 chars/s) for tests.
Exit 0 done; 1 synthesis failed; 2 bad input or an engine without an adapter.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import importlib.util
import json
import os
import re
import shlex
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
DEFAULT_STEPS = 24


def load_engines():
    spec = importlib.util.spec_from_file_location("vf_voice_engines", os.path.join(HERE, "voice_engines.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


VE = load_engines()
GAP_S, LEAD_S, TAIL_S = VE.GAP_S, VE.LEAD_S, VE.TAIL_S
count_chars = VE.count_chars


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


def synth(engine, sents, out, voice, speed, steps, lang):
    """One run. Returns the sentences with start/end, or raises RuntimeError."""
    os.makedirs(out, exist_ok=True)
    sents = engine.synth(sents, out, voice, speed, steps, lang)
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
    ap.add_argument("script")
    ap.add_argument("out")
    ap.add_argument("--spec", default=os.path.join(SKILL, "format.json"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--fit", action="store_true")
    a = ap.parse_args(argv)
    try:
        with open(a.spec, encoding="utf-8") as f:
            spec = json.load(f)
        with open(a.script, encoding="utf-8") as f:
            script = json.load(f)
        vk = spec["voice"]["knobs"]
    except (OSError, ValueError, KeyError) as e:
        sys.stderr.write("error: cannot read the spec or the script: %s\n" % e)
        return 2
    engine = VE.get(vk.get("engine"))
    if engine is None:
        sys.stderr.write("error: voice.knobs.engine is %r, which has no adapter. Registered: %s\n"
                         % (vk.get("engine"), ", ".join(VE.names())))
        return 2
    if engine.kind == "paid":
        sys.stderr.write("error: %s is a paid engine; narrate never spends money. Synthesise with a local engine.\n"
                         % engine.name)
        return 2
    lang = spec.get("meta", {}).get("lang", "ko")
    voice, speed = vk["voice_id"], float(vk["speed"])
    steps = int(vk.get("steps", DEFAULT_STEPS))
    tune = {k: v for k, v in (vk.get("tune") or {}).items() if v is not None}
    target = (spec["voice"].get("targets") or {}).get("chars_per_s")
    sents = sentences_of(script)
    if a.dry_run:
        if hasattr(engine, "command"):
            cmd = engine.command(os.path.join(a.out, "sentences.in.json"), a.out, voice, speed, steps, lang)
            print("HF_HUB_OFFLINE=1 " + " ".join(shlex.quote(c) for c in cmd))
        else:
            print("(%s runs in this process)" % engine.name)
        vals = {"engine": engine.name, "voice_id": voice, "speed": speed, "steps": steps, "lang": lang,
                "sentences": len(sents), "chars_per_s_target": target,
                "steps_from": "spec" if "steps" in vk else "default %d" % DEFAULT_STEPS}
        if tune:
            vals["tune"] = tune
        print(json.dumps(vals, ensure_ascii=False))
        return 0
    runs = []
    try:
        done = synth(engine, sents, a.out, voice, speed, steps, lang)
        runs.append({"speed": speed, "chars_per_s": rate(done)})
        r = runs[-1]["chars_per_s"]
        if a.fit and target and r and not (target[0] <= r <= target[1]):
            speed = round(speed * ((target[0] + target[1]) / 2) / r, 3)
            done = synth(engine, sents, a.out, voice, speed, steps, lang)
            runs.append({"speed": speed, "chars_per_s": rate(done)})
        applied = VE.apply_tune(a.out, tune) if tune else {}
    except RuntimeError as e:
        sys.stderr.write("error: %s\n" % e)
        return 1
    last = runs[-1]
    report = {"engine": engine.name, "voice_id": voice, "steps": steps, "lang": lang, "runs": runs, "speed_used": last["speed"],
              "chars_per_s": last["chars_per_s"], "chars_per_s_target": target,
              "in_target": None if not target or last["chars_per_s"] is None else target[0] <= last["chars_per_s"] <= target[1]}
    if applied:
        report["tune"] = applied
    with open(os.path.join(a.out, "narrate.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print("narration: %d sentences, %s chars/s at speed %g (target %s)%s%s" % (
        len(done), last["chars_per_s"], last["speed"], target, ", re-synthesised once" if len(runs) > 1 else "",
        (", tuned " + json.dumps({k: applied[k] for k in ("pitch_st", "tilt_db", "pause_scale")})) if applied else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
