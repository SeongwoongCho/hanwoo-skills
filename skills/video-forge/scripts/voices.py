#!/usr/bin/env python3
"""voices - synthesise the same sentences with every voice of an engine, measure them, and rank them by distance
from a target voice (design 6.4, step 1: match).

  python3 -I voices.py --sentences F.txt|F.json --target T.json [T2.json ...] --out DIR
        [--engine supertonic-3] [--voices id,id] [--top 5] [--lang ko] [--speed 1.0] [--steps 24] [--confirm-paid]

--sentences  .txt: one sentence per line; .json: a list of strings, a list of {"text"}, or an episode script
             ({"scenes": [...]}, joined into sentences the way narrate.py does)
--target     `sound_kit.py voice` result(s) of the voice to get close to. With several, the median of each measured
             value becomes one target (DIR/target.json); with one, it is copied there.
Each voice is synthesised in turn (one at a time) into DIR/cand/<id>/, measured with video-measure's
`sound_kit.py voice` (word times are spread over each sentence by characters), and ranked with `voice-rank`.
Writes DIR/rank.json (rank, distance, per-dimension values), DIR/voices.json (time taken per voice), and DIR/ab.wav
+ DIR/ab.json (the top --top voices joined with `sound_kit.py ab`, loudness matched, cue sheet).
A paid engine is never run here without --confirm-paid: its price is shown first and the tool stops (exit 3).
sound_kit.py: VF_SOUND_KIT replaces its path; it runs in this Python when numpy is importable, else through
`uv run -q --no-project --with numpy --with praat-parselmouth`.
Exit 0 done; 1 synthesis or measuring failed; 2 bad input or unknown engine; 3 paid engine not confirmed.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import importlib.util
import json
import os
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
VF = os.path.dirname(HERE)
SKELETON_SCRIPTS = os.path.join(VF, "skeleton", "scripts")
SOUND_KIT = os.environ.get("VF_SOUND_KIT") or os.path.join(os.path.dirname(VF), "video-measure", "scripts", "sound_kit.py")
# dimension name -> keys inside a `sound_kit.py voice` result
DIMS = [("f0_median_hz", ("f0", "median_hz")), ("f0_iqr_st", ("f0", "iqr_semitones")),
        ("chars_per_s_speaking", ("rate", "chars_per_s_speaking")), ("pause_share", ("pauses", "share")),
        ("centroid_hz", ("brightness", "centroid_hz"))]


class Fail(Exception):
    def __init__(self, msg, code=1):
        super().__init__(msg)
        self.code = code


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def engines():
    return load_module("vf_voice_engines", os.path.join(SKELETON_SCRIPTS, "voice_engines.py"))


def engine_or_fail(VE, name):
    e = VE.get(name)
    if e is None:
        raise Fail("no adapter for engine %r. Registered: %s" % (name, ", ".join(VE.names())), 2)
    return e


def read_json(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def write_json(p, obj):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def read_sentences(path, VE):
    """[{text, pause_before}] from a .txt or .json file."""
    try:
        if path.lower().endswith(".json"):
            d = read_json(path)
            if isinstance(d, dict) and "scenes" in d:
                narrate = load_module("vf_narrate", os.path.join(SKELETON_SCRIPTS, "narrate.py"))
                return [{"text": s["text"], "pause_before": s["pause_before"]} for s in narrate.sentences_of(d)]
            texts = [x["text"] if isinstance(x, dict) else x for x in d]
        else:
            with open(path, encoding="utf-8") as f:
                texts = [line.strip() for line in f]
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise Fail("cannot read the sentences %s: %s" % (path, e), 2)
    texts = [t for t in texts if isinstance(t, str) and t.strip()]
    if not texts:
        raise Fail("no sentences in %s" % path, 2)
    return [{"text": t.strip(), "pause_before": VE.LEAD_S if i == 0 else VE.GAP_S} for i, t in enumerate(texts)]


def words_of(sents, lang, VE):
    """Word times spread over each sentence by characters (the measurer needs words for rate and pauses)."""
    words = []
    for s in sents:
        ws = s["text"].split()
        n = [max(1, VE.count_chars(w, lang)) for w in ws]
        t, span = s["start"], s["end"] - s["start"]
        for w, k in zip(ws, n):
            d = span * k / float(sum(n))
            words.append({"word": w, "start": round(t, 3), "end": round(t + d, 3)})
            t += d
    return words


def sound_kit(*args):
    try:
        import numpy  # noqa: F401
        head = [sys.executable, "-I", SOUND_KIT]
    except ImportError:
        head = ["uv", "run", "-q", "--no-project", "--with", "numpy", "--with", "praat-parselmouth", "python", "-I", SOUND_KIT]
    p = subprocess.run(head + [str(a) for a in args], stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if p.returncode != 0:
        raise Fail("sound_kit.py %s failed (exit %d): %s" % (args[0], p.returncode, p.stderr.strip()[-800:]))
    return p.stdout


def measure(folder, label, lang, VE):
    """Measure <folder>/narration_raw.wav with its sentences.json -> <folder>/voice.json (returned)."""
    with open(os.path.join(folder, "sentences.json"), encoding="utf-8") as f:
        sents = json.load(f)
    wp = os.path.join(folder, "words.json")
    write_json(wp, words_of(sents, lang, VE))
    out = os.path.join(folder, "voice.json")
    sound_kit("voice", os.path.join(folder, "narration_raw.wav"), "--words", wp, "--label", label, "-o", out)
    return read_json(out)


def dig(d, keys):
    for k in keys:
        if not isinstance(d, dict) or d.get(k) is None:
            return None
        d = d[k]
    return d


def values(result):
    return {name: dig(result, keys) for name, keys in DIMS}


def median_target(results, files):
    """One `voice`-shaped target from several: the median of each measured value."""
    t = {"label": "target-median", "from": [os.path.basename(f) for f in files], "with_words": True,
         "pitch_engine": results[0].get("pitch_engine"),
         "f0": {}, "rate": {}, "pauses": {}, "brightness": {}}
    for _, keys in DIMS:
        vals = [v for v in (dig(r, keys) for r in results) if isinstance(v, (int, float))]
        t[keys[0]][keys[1]] = round(statistics.median(vals), 4) if vals else None
    return t


def load_target(paths, out_dir):
    try:
        results = [read_json(p) for p in paths]
    except (OSError, ValueError) as e:
        raise Fail("cannot read the target: %s" % e, 2)
    for p, r in zip(paths, results):
        if not isinstance(r, dict) or "f0" not in r:
            raise Fail("not a `sound_kit.py voice` result: %s" % p, 2)
    target = results[0] if len(results) == 1 else median_target(results, paths)
    tp = os.path.join(out_dir, "target.json")
    write_json(tp, target)
    return target, tp


def rank(target_path, cand_files, out_path):
    sound_kit("voice-rank", "--target", target_path, *cand_files, "-o", out_path)
    return read_json(out_path)


def paid_stop(engine, n_voices, sents):
    price = engine.price(n_voices, sents) if hasattr(engine, "price") else "unknown"
    print("CONFIRM paid engine %s: synthesising %d voices x %d sentences costs %s. Nothing was spent. "
          "Run again with --confirm-paid to go ahead." % (engine.name, n_voices, len(sents), price))
    return 3


def main(argv=None):
    ap = argparse.ArgumentParser(description="Rank an engine's voices by distance from a target (see the module text).")
    ap.add_argument("--sentences", required=True)
    ap.add_argument("--target", required=True, nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--engine", default="supertonic-3")
    ap.add_argument("--voices", help="comma-separated voice ids (default: every voice of the engine)")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--lang", default="ko")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--steps", type=int, default=24)
    ap.add_argument("--confirm-paid", action="store_true")
    a = ap.parse_args(argv)
    try:
        VE = engines()
        engine = engine_or_fail(VE, a.engine)
        sents = read_sentences(a.sentences, VE)
        ids = [v.strip() for v in a.voices.split(",") if v.strip()] if a.voices else engine.voices()
        if not ids:
            raise Fail("engine %s has no voices to try" % engine.name, 2)
        if a.top < 1:
            raise Fail("--top must be 1 or more", 2)
        if engine.kind == "paid" and not a.confirm_paid:
            return paid_stop(engine, len(ids), sents)
        os.makedirs(a.out, exist_ok=True)
        target, tp = load_target(a.target, a.out)
        timing, cand_files = [], []
        t_all = time.time()
        for vid in ids:
            d = os.path.join(a.out, "cand", vid)
            t0 = time.time()
            try:
                engine.synth(sents, d, vid, a.speed, a.steps, a.lang)
            except RuntimeError as e:
                raise Fail("voice %s: %s" % (vid, e))
            t1 = time.time()
            measure(d, vid, a.lang, VE)
            t2 = time.time()
            cand_files.append(os.path.join(d, "voice.json"))
            timing.append({"voice_id": vid, "synth_s": round(t1 - t0, 2), "measure_s": round(t2 - t1, 2)})
            print("voice %s: synthesised in %.1f s, measured in %.1f s" % (vid, t1 - t0, t2 - t1))
        vr = rank(tp, cand_files, os.path.join(a.out, "voice-rank.json"))
        tv = values(target)
        rows = []
        for r in vr["ranking"]:
            vid = r["label"]
            cand = read_json(os.path.join(a.out, "cand", vid, "voice.json"))
            rows.append({"rank": r["rank"], "voice_id": vid, "distance": r["distance"], "partial": r.get("partial", False),
                         "values": values(cand), "diffs": r["items"], "missing": r["missing"],
                         "wav": os.path.join("cand", vid, "narration_raw.wav")})
        write_json(os.path.join(a.out, "rank.json"), {
            "engine": engine.name, "kind": engine.kind, "license": engine.license, "disclosure": engine.disclosure,
            "target": {"file": "target.json", "values": tv}, "weights": vr.get("weights"),
            "distance": vr.get("distance"), "ranking": rows, "warnings": vr.get("warnings", [])})
        write_json(os.path.join(a.out, "voices.json"), {
            "engine": engine.name, "sentences": len(sents), "voices": timing, "total_s": round(time.time() - t_all, 2)})
        top = [r for r in rows if r["rank"] is not None][:a.top]
        if len(top) >= 2:
            sound_kit("ab", *["%s=%s" % (r["voice_id"], os.path.join(a.out, r["wav"])) for r in top],
                      "-o", os.path.join(a.out, "ab.wav"))
        else:
            print("note: fewer than two ranked voices, no ab.wav")
    except Fail as e:
        sys.stderr.write("error: %s\n" % e)
        return e.code
    for r in rows:
        print("%s  %-8s distance %s" % ("%2d" % r["rank"] if r["rank"] else " -", r["voice_id"], r["distance"]))
    print("wrote %s (rank.json, voices.json%s)" % (a.out, ", ab.wav" if len(top) >= 2 else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
