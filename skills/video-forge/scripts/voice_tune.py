#!/usr/bin/env python3
"""voice_tune - move a chosen voice toward target numbers (design 6.4, step 2: tune), within limits.

  python3 -I voice_tune.py --engine E --voice V --target T.json --sentences F --out DIR
        [--limits L.json] [--lang ko] [--speed 1.0] [--steps 24]

1. Synthesise the sentences with the voice as it is (DIR/before/) and measure it (video-measure `sound_kit.py voice`).
2. One knob per dimension, from the difference to the target (a `sound_kit.py voice` result, e.g. voices.py's
   DIR/target.json):
     speed        engine speed x (target chars_per_s_speaking / measured)
     pitch_st     12 x log2(target f0 / measured f0), applied after synthesis with the length kept. Measured on the voice
                  synthesised at the new speed (an engine's pitch moves with its speed), then re-measured and corrected
                  up to 2 times while it is off by more than TARGET_TOL
     pause_scale  factor on the gaps between sentences, so the pause share lands on the target (speed change included)
     tilt_db      high shelf at 2 kHz from the spectral-centroid difference of the pitched voice (moving the pitch moves
                  the brightness), then re-measured and corrected (2 tries)
3. Each knob is cut to its limit (module LIMITS, or --limits {"pitch_st": [-2, 2], ...}). A knob that wanted more is
   listed in over_limit, and the tool advises another candidate voice (exit 0, warning on stdout).
4. Synthesise again with the knobs (DIR/after/), measure, and write DIR/tune.json: per dimension before, after,
   target, already_in_target (before was within TARGET_TOL of the target) and moved_toward (null when already in
   the target, else whether after is nearer the target than before); the voice-rank distance before and after; the limits and their basis; the patch for the spec
   (/voice/knobs/speed, /voice/knobs/tune/...); "before" is the voice as it was, and every measuring in between
   (stage speed, pitch, tilt: knobs and values) is in steps.
5. DIR/ab-tune.wav (+ .json cue sheet): before and after joined with `sound_kit.py ab`.
Exit 0 done (also when a knob hit its limit); 1 synthesis or measuring failed; 2 bad input or unknown engine.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import json
import math
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
VOICES_PY = os.path.join(HERE, "voices.py")

# [default] limits of the tune. Basis: design 6.4 says a voice moved far from where it is sounds unnatural, so each
# move has a limit and a voice that needs more should be swapped for another candidate. Nobody has listened yet: the
# numbers are provisional, picked as small moves (a whole tone of pitch, a gentle shelf, a speed range the engine
# still speaks cleanly at, pauses halved or one and a half times), to be confirmed by listening (M4 stage B).
LIMITS = {"pitch_st": [-2.0, 2.0], "tilt_db": [-3.0, 3.0], "speed": [0.85, 1.20], "pause_scale": [0.5, 1.5]}
LIMITS_BASIS = ("design 6.4: moving a voice far makes it sound unnatural, so every move is limited and a voice that "
                "needs more is swapped for another candidate. No person has listened yet: these values are provisional "
                "(pitch +-2 semitones, tilt +-3 dB, speed 0.85-1.20, pauses x0.5-1.5)")
LIMITS_STATUS = "default, to be confirmed by listening"
TILT_DB_PER_OCTAVE = 12.0     # first guess of shelf gain per octave of centroid; corrected by re-measuring
TILT_TRIES = 2
PITCH_TRIES = 2               # corrections of the pitch after re-measuring
CENTROID_TOL_OCT = 0.02
# a dimension whose "before" is this close to the target is already on it: moving it is not judged
TARGET_TOL = {"f0_median_hz": ("semitones", 0.25), "f0_iqr_st": ("abs", 0.25), "chars_per_s_speaking": ("rel", 0.03),
              "pause_share": ("abs", 0.01), "centroid_hz": ("octaves", CENTROID_TOL_OCT)}


def load_voices():
    import importlib.util
    spec = importlib.util.spec_from_file_location("vf_voices", VOICES_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


V = load_voices()
Fail = V.Fail


def on_target(name, value, target):
    how, tol = TARGET_TOL.get(name, ("abs", 0.0))
    if how in ("semitones", "octaves", "rel"):
        if not (pos(value) and pos(target)):
            return abs(value - target) <= 1e-9
        if how == "rel":
            return abs(value / target - 1) <= tol
        return abs(math.log(value / target, 2)) * (12 if how == "semitones" else 1) <= tol
    return abs(value - target) <= tol


def pos(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0


def clamp(name, wanted, limits, over):
    lo, hi = limits[name]
    used = min(hi, max(lo, wanted))
    if abs(used - wanted) > 1e-9:
        over.append({"knob": name, "wanted": round(wanted, 4), "used": round(used, 4), "limit": [lo, hi]})
    return used


def read_limits(path):
    limits = {k: list(v) for k, v in LIMITS.items()}
    src = "module defaults"
    if path:
        try:
            got = V.read_json(path)
        except (OSError, ValueError) as e:
            raise Fail("cannot read --limits: %s" % e, 2)
        for k, v in got.items():
            if k in ("basis", "status"):
                continue
            if k not in LIMITS or not (isinstance(v, list) and len(v) == 2 and all(isinstance(x, (int, float)) for x in v)
                                       and v[0] <= v[1]):
                raise Fail("--limits: %s must be one of %s with [low, high]" % (k, ", ".join(LIMITS)), 2)
            limits[k] = [float(v[0]), float(v[1])]
        src = os.path.basename(path)
    return limits, src


def keep_untuned(d):
    for n in ("narration_raw.wav", "sentences.json"):
        shutil.copy(os.path.join(d, n), os.path.join(d, n + ".untuned"))


def restore_untuned(d):
    for n in ("narration_raw.wav", "sentences.json"):
        shutil.copy(os.path.join(d, n + ".untuned"), os.path.join(d, n))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Tune a voice toward a target within limits (see the module text).")
    ap.add_argument("--engine", default="supertonic-3")
    ap.add_argument("--voice", required=True)
    ap.add_argument("--target", required=True)
    ap.add_argument("--sentences", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--limits")
    ap.add_argument("--lang", default="ko")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--steps", type=int, default=24)
    a = ap.parse_args(argv)
    try:
        VE = V.engines()
        engine = V.engine_or_fail(VE, a.engine)
        if engine.kind == "paid":
            raise Fail("voice_tune does not run paid engines", 2)
        limits, limits_src = read_limits(a.limits)
        sents = V.read_sentences(a.sentences, VE)
        os.makedirs(a.out, exist_ok=True)
        target, tp = V.load_target([a.target], a.out)
        tv = V.values(target)

        def synth(folder, speed):
            try:
                return engine.synth(sents, folder, a.voice, speed, a.steps, a.lang)
            except RuntimeError as e:
                raise Fail("synthesis failed: %s" % e)

        # 1. before
        bd = os.path.join(a.out, "before")
        synth(bd, a.speed)
        before = V.measure(bd, "before", a.lang, VE)
        bv = V.values(before)

        # 2-3. knobs, cut to the limits
        over, wanted = [], {}
        speed = a.speed
        if pos(tv["chars_per_s_speaking"]) and pos(bv["chars_per_s_speaking"]):
            wanted["speed"] = a.speed * tv["chars_per_s_speaking"] / bv["chars_per_s_speaking"]
            speed = clamp("speed", wanted["speed"], limits, over)
        pause = 1.0
        t_ps, b_ps = tv["pause_share"], bv["pause_share"]
        if isinstance(t_ps, (int, float)) and pos(b_ps) and 0 <= t_ps < 1 and b_ps < 1:
            # pause share p = G / (S + G): scale the gaps G so the odds G/S reach the target's, S shrinking with speed
            wanted["pause_scale"] = (t_ps / (1 - t_ps)) / (b_ps / (1 - b_ps)) * (a.speed / speed)
            pause = clamp("pause_scale", wanted["pause_scale"], limits, over)

        # 4. after: synthesise with the speed (the engine's pitch and brightness change with it), then set the pitch
        # from that voice and correct it by re-measuring, then the tilt from the pitched voice, likewise
        ad = os.path.join(a.out, "after")
        synth(ad, speed)
        keep_untuned(ad)
        steps, tries = [], []

        def apply_and_measure(stage, pitch_st, tilt_db):
            restore_untuned(ad)
            tune = {"pitch_st": round(pitch_st, 3), "tilt_db": round(tilt_db, 3), "pause_scale": round(pause, 3)}
            try:
                VE.apply_tune(ad, tune)
            except RuntimeError as e:
                raise Fail(str(e))
            m = V.measure(ad, "after", a.lang, VE)
            steps.append({"stage": stage, "knobs": dict(tune, speed=round(speed, 3)), "values": V.values(m)})
            return m

        pitch, tilt = 0.0, 0.0
        after = apply_and_measure("speed", pitch, tilt)
        if pos(tv["f0_median_hz"]):
            for _ in range(1 + PITCH_TRIES):
                f = V.values(after)["f0_median_hz"]
                if not pos(f) or on_target("f0_median_hz", f, tv["f0_median_hz"]):
                    break
                wanted["pitch_st"] = pitch + 12.0 * math.log(tv["f0_median_hz"] / f, 2)
                new = min(limits["pitch_st"][1], max(limits["pitch_st"][0], wanted["pitch_st"]))
                if abs(new - pitch) < 0.01:
                    break
                pitch = new
                after = apply_and_measure("pitch", pitch, tilt)
            if "pitch_st" in wanted:
                clamp("pitch_st", wanted["pitch_st"], limits, over)
        c0 = V.values(after)["centroid_hz"]
        if pos(tv["centroid_hz"]) and pos(c0):
            tries.append({"tilt_db": 0.0, "centroid_hz": c0})
            wanted["tilt_db"] = TILT_DB_PER_OCTAVE * math.log(tv["centroid_hz"] / c0, 2)
            tilt = min(limits["tilt_db"][1], max(limits["tilt_db"][0], wanted["tilt_db"]))
            if abs(math.log(tv["centroid_hz"] / c0, 2)) > CENTROID_TOL_OCT and abs(tilt) >= 0.05:
                after = apply_and_measure("tilt", pitch, tilt)
                tries.append({"tilt_db": round(tilt, 3), "centroid_hz": V.values(after)["centroid_hz"]})
                for _ in range(TILT_TRIES):
                    c = V.values(after)["centroid_hz"]
                    if not pos(c):
                        break
                    miss = math.log(tv["centroid_hz"] / c, 2)
                    if abs(miss) <= CENTROID_TOL_OCT:
                        break
                    slope = TILT_DB_PER_OCTAVE
                    d_oct = math.log(tries[-1]["centroid_hz"] / tries[-2]["centroid_hz"], 2) \
                        if pos(tries[-2]["centroid_hz"]) else 0.0
                    d_db = tries[-1]["tilt_db"] - tries[-2]["tilt_db"]
                    if abs(d_oct) > 1e-4 and d_db / d_oct > 0:
                        slope = d_db / d_oct
                    want = tries[-1]["tilt_db"] + slope * miss
                    wanted["tilt_db"] = want
                    new = min(limits["tilt_db"][1], max(limits["tilt_db"][0], want))
                    if abs(new - tries[-1]["tilt_db"]) < 0.05:
                        break
                    tilt = new
                    after = apply_and_measure("tilt", pitch, tilt)
                    tries.append({"tilt_db": round(tilt, 3), "centroid_hz": V.values(after)["centroid_hz"]})
            else:
                tilt = 0.0
            lo, hi = limits["tilt_db"]
            if wanted["tilt_db"] < lo - 1e-9 or wanted["tilt_db"] > hi + 1e-9:
                over.append({"knob": "tilt_db", "wanted": round(wanted["tilt_db"], 4), "used": round(tilt, 4),
                             "limit": [lo, hi]})
        av = V.values(after)

        # distance before / after
        dist = V.rank(tp, [os.path.join(bd, "voice.json"), os.path.join(ad, "voice.json")],
                      os.path.join(a.out, "voice-rank.json"))
        by = {r["label"]: r["distance"] for r in dist["ranking"]}

        dims = {}
        for name, _ in V.DIMS:
            b, f, t = bv[name], av[name], tv[name]
            ok = all(isinstance(x, (int, float)) for x in (b, f, t))
            already = on_target(name, b, t) if ok else None
            dims[name] = {"before": b, "after": f, "target": t, "already_in_target": already,
                          "moved_toward": (abs(f - t) < abs(b - t)) if ok and not already else None}
        knobs = {"speed": round(speed, 3), "pitch_st": round(pitch, 3), "tilt_db": round(tilt, 3),
                 "pause_scale": round(pause, 3)}
        patch = {"/voice/knobs/speed": knobs["speed"], "/voice/knobs/tune/pitch_st": knobs["pitch_st"],
                 "/voice/knobs/tune/tilt_db": knobs["tilt_db"], "/voice/knobs/tune/pause_scale": knobs["pause_scale"]}
        advice = ("the voice needed more than the limits allow (%s): try another candidate voice"
                  % ", ".join(o["knob"] for o in over)) if over else None
        V.sound_kit("ab", "before=" + os.path.join(bd, "narration_raw.wav"), "after=" + os.path.join(ad, "narration_raw.wav"),
                    "-o", os.path.join(a.out, "ab-tune.wav"))
        V.write_json(os.path.join(a.out, "tune.json"), {
            "engine": engine.name, "voice_id": a.voice, "target": "target.json", "base_speed": a.speed,
            "knobs": knobs, "wanted": {k: round(v, 4) for k, v in wanted.items()},
            "limits": dict(limits, basis=LIMITS_BASIS, status=LIMITS_STATUS, source=limits_src),
            "over_limit": over, "advice": advice, "dims": dims,
            "distance": {"before": by.get("before"), "after": by.get("after"), "how": "sound_kit.py voice-rank"},
            "tilt_tries": tries, "steps": steps, "patch": patch, "ab": "ab-tune.wav"})
    except Fail as e:
        sys.stderr.write("error: %s\n" % e)
        return e.code
    for name, d in dims.items():
        print("%-22s before %-10s after %-10s target %-10s %s" % (name, d["before"], d["after"], d["target"],
                                                                 "already on target" if d["already_in_target"] else
                                                                 {True: "closer", False: "not closer", None: "-"}[d["moved_toward"]]))
    print("distance %s -> %s; knobs %s" % (by.get("before"), by.get("after"), json.dumps(knobs)))
    if advice:
        print("warning: " + advice)
    print("wrote %s" % os.path.join(a.out, "tune.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
