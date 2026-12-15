#!/usr/bin/env python3
"""Time estimates for the mode card, the round table and the costly choices (design 8.3, 8.4).

  python3 -I estimate.py card [--bench bench.json] [--mode fast|normal|custom --rounds R1,R4,...] [--work WORK]
                              [--timing timing.jsonl] [--family flat2d|three3d] [--canvas vertical]
                              [--length-s 60] [--json]
  python3 -I estimate.py choices [--bench bench.json] [--family ...] [--canvas ...] [--length-s 60] [--json]

Without a bench file the machine times are the design's [estimate] values and are marked "about"; 3D gets no number.
With one (forge/bench.json, bench.py) machine time is computed from the measured speed of the family, canvas and
scale, and every round carries its formula:
  stills  variants x stills per variant x per_frame_ms(scale 1) + variants x startup_s
  sound   variants x seconds per variant x synthesis seconds per audio second
  sample  variants x sample seconds x fps x per_frame_ms(scale 0.5) + variants x startup_s
  final   length x fps x per_frame_ms(scale 1) + startup_s + length x synthesis seconds per audio second
Machine time counts round renders only; measuring, the test episode, calibration and verification are not in it.
Human time always comes from the design (a bench cannot measure people). custom sums the rounds turned on (normal
pass counts) plus the answers outside rounds (interview, script check, up to two R7 fix checks).
--timing timing.jsonl (rows {step, est_s, actual_s, end}): the ratio sum(actual)/sum(estimate) of finished steps
multiplies the machine estimates of the rounds not finished yet.
--work WORK takes the mode and the rounds turned on from WORK/state.json (intake.py keeps it); --mode wins.
choices lists the seven choices of design 8.4 that change the cost, with estimates per option.
Exit 0 done, 1 failure, 2 bad input. Standard library only.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import json
import os
import re
import sys

ROUND_IDS = ["R0", "R1", "R2", "R3", "R4", "R5", "R6", "R7"]
# design 8.4 round table: id -> (name, kind, passes in normal, passes in fast, fast note)
ROUNDS = {
    "R0": ("direction", "question", 1, 1, "recommendations confirmed in one batch"),
    "R1": ("frame", "stills", 1, 1, "same sitting as R2"),
    "R2": ("character", "stills", 2, 1, "once, same sitting as R1"),
    "R3": ("voice", "sound", 2, 1, "voice only (part 1)"),
    "R4": ("caption_speed", "sample", 1, 0, "off: reference value"),
    "R5": ("motion_strength", "sample", 1, 0, "off: reference value"),
    "R6": ("sound_mix", "sample", 2, 0, "off: set from measured values"),
    "R7": ("final", "final", 1, 1, "on"),
}
MODE_ROUNDS = {"fast": ["R0", "R1", "R2", "R3", "R7"], "normal": list(ROUND_IDS)}
# design 8.3 per kind: variants, size, human minutes [estimate], machine seconds [estimate] (flat 2D)
KINDS = {
    "question": {"variants": 0, "human_min": [2, 4], "about_s": 0, "about_range_s": [0, 0],
                 "about_text": "none", "human_src": "own estimate (design 8.3 has no question row)"},
    "stills": {"variants": 4, "stills": 4, "human_min": [1, 2], "about_s": 60, "about_range_s": [0, 60],
               "about_text": "under 1 min"},
    "sound": {"variants": 5, "seconds": 10, "human_min": [2, 3], "about_s": 120, "about_range_s": [120, 120],
              "about_text": "about 2 min (free engine)"},
    "sample": {"variants": 3, "seconds": 30, "human_min": [3, 4], "about_s": 180, "about_range_s": [180, 180],
               "about_text": "about 1 min per variant (flat 2D)"},
    "final": {"variants": 1, "human_min": [5, 10], "about_s": 750, "about_range_s": [600, 900],
              "about_text": "10-15 min per episode (flat 2D, short)"},
}
# design 8.4 mode table [estimate]
MODE_DESIGN = {
    "fast": {"human_min": [15, 15], "answers": [7, 9], "machine_s": None,
             "machine_text": "shorter than normal (rounds turned off make no samples); not measured"},
    "normal": {"human_min": [40, 60], "answers": [14, 17], "machine_s": [7200, 14400],
               "machine_text": "about 2-4 h (whole run 3-5 h minus human time)"},
}
# answers and minutes outside rounds: interview 1, script check 1, R7 fix checks 0-2 (own estimate)
OUTSIDE = {"answers": [2, 2], "human_min": [5, 8], "r7_fix_answers": [0, 2], "r7_fix_min": [0, 6]}
TTS_S_PER_S = 43.5 / 72.0  # design 6.4 [measured]: 72 s narration synthesized in 43.5 s
LONG_EXCERPT_S = 150  # design 8.3: long formats show a 2-3 min excerpt
SCENE_LINES = 150  # design 8.4: scene drawing, about 150 lines per episode


class EstimateError(ValueError):
    pass


def parse_rounds(text):
    out = []
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"[Rr](\d+)", part)
        rid = "R%d" % int(m.group(1)) if m else None
        if rid not in ROUNDS:
            raise EstimateError("unknown round %r (R0-R7)" % part)
        if rid not in out:
            out.append(rid)
    if not out:
        raise EstimateError("no rounds given (e.g. --rounds R1,R4)")
    return sorted(out, key=ROUND_IDS.index)


def round_of_step(step):
    m = re.match(r"[Rr](\d+)(?:-|$)", str(step))
    return "R%d" % int(m.group(1)) if m else None


def load_bench(path):
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        raise EstimateError("cannot read bench %s: %s" % (path, e))
    if not isinstance(d, dict) or not isinstance(d.get("results"), list):
        raise EstimateError("%s: expected a bench file with a results list" % path)
    return d


def bench_row(bench, family, canvas, scale):
    """The bench row of this family, canvas and scale; else the same family and canvas at another scale."""
    rows = [r for r in bench.get("results", []) if r.get("family") == family
            and (r.get("canvas") or {}).get("name") == canvas and isinstance(r.get("per_frame_ms"), (int, float))]
    for r in rows:
        if abs(float(r.get("scale", 1.0)) - scale) < 1e-6:
            return r
    return rows[0] if rows else None


def tts_rate(bench):
    for r in (bench or {}).get("results", []):
        if r.get("family") == "tts" and isinstance(r.get("s_per_audio_s"), (int, float)):
            return r["s_per_audio_s"], "bench tts"
    return TTS_S_PER_S, "design 6.4 [measured] 43.5 s for 72 s"


def machine(kind, bench, family, canvas, length_s):
    """Machine seconds for one pass of a round of this kind: {s, range_s, about, formula, source}."""
    k = KINDS[kind]
    about = {"s": k["about_s"], "range_s": list(k["about_range_s"]), "about": True, "formula": k["about_text"],
             "source": "design 8.3 [estimate]"}
    if kind == "question":
        return dict(about, about=False, source="no machine work")
    if kind == "final" and length_s > 90:
        about.update(s=None, range_s=None, formula="long formats need a bench")
    if family != "flat2d" and kind in ("stills", "sample", "final"):
        about.update(s=None, range_s=None, formula="3D needs a bench")
    if not bench:
        return about
    if kind == "sound":
        rate, src = tts_rate(bench)
        s = k["variants"] * k["seconds"] * rate
        return {"s": round(s, 1), "range_s": None, "about": False, "source": src,
                "formula": "%d variants x %g s x %.3f s/s synthesis" % (k["variants"], k["seconds"], rate)}
    scale = 0.5 if kind == "sample" else 1.0
    r = bench_row(bench, family, canvas, scale)
    if r is None:
        return dict(about, formula=about["formula"] + "; bench has no %s %s x%g row" % (family, canvas, scale))
    ms, start = float(r["per_frame_ms"]), float(r.get("startup_s") or 0.0)
    fps = float((r.get("canvas") or {}).get("fps") or 30)
    src = "bench %s %s x%g" % (family, canvas, scale)
    if kind == "stills":
        n, m = k["variants"], k["stills"]
        s = n * m * ms / 1000 + n * start
        f = "%d variants x %d stills x %g per_frame_ms + %d x %g s startup" % (n, m, ms, n, start)
    elif kind == "sample":
        n, sec = k["variants"], k["seconds"]
        s = n * sec * fps * ms / 1000 + n * start
        f = "%d variants x %g s x %g fps x %g per_frame_ms + %d x %g s startup" % (n, sec, fps, ms, n, start)
    else:
        rate, tsrc = tts_rate(bench)
        s = length_s * fps * ms / 1000 + start + length_s * rate
        f = "%g s x %g fps x %g per_frame_ms + %g s startup + %g s x %.3f s/s synthesis" % (
            length_s, fps, ms, start, length_s, rate)
        src += "; " + tsrc
    return {"s": round(s, 1), "range_s": None, "about": False, "formula": f, "source": src}


def read_timing(path):
    if not path:
        return None
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for i, line in enumerate(f, 1):
                if line.strip():
                    rows.append(json.loads(line))
    except OSError as e:
        raise EstimateError("cannot read %s: %s" % (path, e))
    except ValueError:
        raise EstimateError("%s line %d is not JSON" % (path, i))
    last = {}
    for r in rows:
        if isinstance(r, dict) and r.get("step"):
            last[r["step"]] = r
    done = [s for s, r in last.items() if r.get("end")]
    pairs = [(r.get("est_s"), r.get("actual_s")) for r in last.values() if r.get("end")]
    pairs = [(e, a) for e, a in pairs if isinstance(e, (int, float)) and isinstance(a, (int, float)) and e > 0]
    est, act = sum(p[0] for p in pairs), sum(p[1] for p in pairs)
    ratio = act / est if est > 0 else 1.0
    return {"done": done, "ratio": round(ratio, 4), "est_s": est, "actual_s": act, "steps_used": len(pairs)}


def work_mode(work, rounds):
    """Mode and rounds turned on from WORK/state.json (written by intake.py): (mode, rounds text, True), or
    (None, rounds, False) when there is no state.json or it names no mode. --rounds given wins over the state."""
    path = os.path.join(work, "state.json")
    if not os.path.isfile(path):
        return None, rounds, False
    try:
        with open(path, encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError) as e:
        raise EstimateError("cannot read %s: %s" % (path, e))
    mode = st.get("mode") if isinstance(st, dict) else None
    if mode is None:
        return None, rounds, False
    if mode not in ("fast", "normal", "custom"):
        raise EstimateError("%s: mode %r is not fast, normal or custom" % (path, mode))
    if mode == "custom" and not rounds:
        on = st.get("rounds")
        if not (isinstance(on, list) and all(isinstance(r, str) for r in on)):
            raise EstimateError("%s: mode custom needs a rounds list" % path)
        rounds = ",".join(on)
    return mode, rounds if mode == "custom" else None, True


def add_range(a, b, times=1):
    return [a[0] + b[0] * times, a[1] + b[1] * times]


def build_card(args):
    bench = load_bench(args.bench)
    timing = read_timing(args.timing)
    done_rounds = {round_of_step(s) for s in (timing or {}).get("done", [])} - {None}
    ratio = timing["ratio"] if timing else 1.0
    rounds = []
    for rid in ROUND_IDS:
        name, kind, pn, pf, fast_note = ROUNDS[rid]
        m = machine(kind, bench, args.family, args.canvas, args.length_s)
        if timing and rid not in done_rounds and m["s"] is not None:
            m = dict(m, s=round(m["s"] * ratio, 1), scaled_by=ratio)
        rounds.append({"round": rid, "name": name, "kind": kind, "passes": {"normal": pn, "fast": pf},
                       "on": {"normal": True, "fast": pf > 0}, "fast_note": fast_note,
                       "human_min": list(KINDS[kind]["human_min"]), "machine": m, "done": rid in done_rounds})
    by_id = {r["round"]: r for r in rounds}

    def totals(mode, ids):
        pk = "fast" if mode == "fast" else "normal"
        human, answers, ms, rem = [0, 0], [0, 0], 0.0, 0.0
        for rid in ids:
            r = by_id[rid]
            p = r["passes"][pk] or 1
            human = add_range(human, r["human_min"], p)
            answers = add_range(answers, [1, 1], p)
            s = r["machine"]["s"]
            if s is None or ms is None:
                ms = None
            else:
                ms += s * p
                if not r["done"]:
                    rem += s * p
        human = add_range(add_range(human, OUTSIDE["human_min"]), OUTSIDE["r7_fix_min"] if "R7" in ids else [0, 0])
        answers = add_range(add_range(answers, OUTSIDE["answers"]),
                            OUTSIDE["r7_fix_answers"] if "R7" in ids else [0, 0])
        out = {"mode": mode, "rounds": list(ids), "human_min_rounds": human, "answers_rounds": answers,
               "machine_s": None if ms is None else round(ms, 1),
               "remaining_machine_s": None if ms is None else round(rem, 1)}
        return out

    modes = []
    for mode in ("fast", "normal"):
        t = totals(mode, MODE_ROUNDS[mode])
        d = MODE_DESIGN[mode]
        t.update(human_min=d["human_min"], answers=d["answers"], about=not bench,
                 pipeline_machine_s=d["machine_s"], machine_text=d["machine_text"])
        modes.append(t)
    modes.append({"mode": "custom", "rounds": None, "about": not bench,
                  "machine_text": "sum of the rounds turned on; recomputed each time"})
    mode, on, from_work = args.mode, args.rounds, False
    if not mode and getattr(args, "work", None):
        mode, on, from_work = work_mode(args.work, on)
    mode = mode or "fast"
    if mode == "custom":
        ids = parse_rounds(on)
    else:
        if on:
            raise EstimateError("--rounds goes with --mode custom")
        ids = MODE_ROUNDS[mode]
    sel = totals(mode, ids)
    sel["from_work"] = from_work
    if mode == "custom":
        sel.update(human_min=sel["human_min_rounds"], answers=sel["answers_rounds"])
    else:
        sel.update(human_min=MODE_DESIGN[mode]["human_min"], answers=MODE_DESIGN[mode]["answers"])
    sel["about"] = not bench
    sel["machine_note"] = ("round renders only; measuring, the test episode, calibration and verification are "
                           "not included (not measured)")
    card = {"schema": "forge-estimate/1", "bench": bool(bench), "family": args.family, "canvas": args.canvas,
            "length_s": args.length_s, "modes": modes, "rounds": rounds, "selected": sel}
    if timing:
        card["timing"] = timing
    return card


def fmt_s(s):
    if s is None:
        return "no number (needs bench)"
    if s < 90:
        return "%.0f s" % s
    if s < 5400:
        return "%.1f min" % (s / 60)
    return "%.1f h" % (s / 3600)


def fmt_range(r, unit):
    return (("%g %s" % (r[0], unit)) if r[0] == r[1] else ("%g-%g %s" % (r[0], r[1], unit))).strip()


def render_card(c):
    ab = "about " if not c["bench"] else ""
    L = ["Pick a mode (unanswered: fast)%s" % ("   [no bench yet: machine times are about]" if not c["bench"] else "")]
    for m in c["modes"]:
        if m["mode"] == "custom":
            L.append("  custom  turn rounds on and off: human, machine and total are recomputed each time")
            continue
        L.append("  %-7s human %s%s · answers %s · machine %s · rounds %s" % (
            m["mode"], ab, fmt_range(m["human_min"], "min"), fmt_range(m["answers"], ""),
            m["machine_text"] if m["mode"] == "fast" or not c["bench"]
            else "round renders %s" % fmt_s(m["machine_s"]), " ".join(m["rounds"])))
    L += ["", "Rounds (per pass)"]
    for r in c["rounds"]:
        m = r["machine"]
        ms = (("about " if m["about"] else "") + fmt_s(m["s"])) if m["s"] is not None else fmt_s(None)
        L.append("  %s %-16s %-8s human %s x%d · machine %s · fast: %s%s" % (
            r["round"], r["name"], r["kind"], fmt_range(r["human_min"], "min"), r["passes"]["normal"], ms,
            r["fast_note"], " · done" if r["done"] else ""))
    s = c["selected"]
    L += ["", "Selected: %s (%s)" % (s["mode"], " ".join(s["rounds"])),
          "  human %s%s · answers %s · machine (round renders) %s%s" % (
              ab, fmt_range(s["human_min"], "min"), fmt_range(s["answers"], ""), ab, fmt_s(s["machine_s"]))]
    if "timing" in c:
        t = c["timing"]
        L.append("  progress: actual/estimate %.2f over %d finished step(s); remaining round renders %s" % (
            t["ratio"], t["steps_used"], fmt_s(s["remaining_machine_s"])))
    L.append("  (%s)" % s["machine_note"])
    return "\n".join(L) + "\n"


def build_choices(args):
    bench = load_bench(args.bench)
    ab = not bench
    rate, _ = tts_rate(bench)
    card = build_card(argparse.Namespace(**dict(vars(args), mode=None, rounds=None, timing=None)))
    final = lambda fam, length: machine("final", bench, fam, args.canvas, length)
    f1 = final(args.family, args.length_s)
    sound = machine("sound", bench, args.family, args.canvas, args.length_s)
    modes = {m["mode"]: m for m in card["modes"]}

    def opt(oid, label, machine_s=None, human_min=None, note=None, about=ab):
        return {"id": oid, "label": label, "machine_s": machine_s, "human_min": human_min, "about": about,
                "note": note}

    two = None if f1["s"] is None else 2 * f1["s"]
    long_len = max(args.length_s, 600)
    choices = [
        {"choice": "mode", "what": "human time of the rounds turned on and their sample renders", "options": [
            opt("fast", "Fast", modes["fast"]["machine_s"], modes["fast"]["human_min"],
                "machine: round renders only" if bench else modes["fast"]["machine_text"]),
            opt("normal", "Normal", modes["normal"]["machine_s"], modes["normal"]["human_min"],
                "machine: round renders only" if bench else modes["normal"]["machine_text"]),
            opt("custom", "Custom", None, None, "sum of the rounds turned on (estimate.py card --mode custom)")]},
        {"choice": "episodes", "what": "scene drawing (about %d lines per episode) and final render" % SCENE_LINES,
         "options": [opt("1", "One test episode", f1["s"], [5, 10], "1 x final"),
                     opt("2", "Two test episodes", two, [10, 20], "2 x final, different topics")]},
        {"choice": "family", "what": "render speed (3D has a number only with a bench)", "options": [
            opt("flat2d", "Flat 2D", final("flat2d", args.length_s)["s"]),
            opt("three3d", "3D", final("three3d", args.length_s)["s"],
                note=None if bench else "needs bench")]},
        {"choice": "length", "what": "scene drawing grows with scene count; render and synthesis grow with length",
         "options": [opt("short", "Short (%g s)" % args.length_s, f1["s"]),
                     opt("long", "Long (%g s; rounds show a %d s excerpt)" % (long_len, LONG_EXCERPT_S),
                         final(args.family, long_len)["s"] if bench else None,
                         note=None if bench else "long formats need a bench")]},
        {"choice": "voice", "what": "synthesis and listening rounds", "options": [
            opt("match", "Match only", sound["s"], [2, 3]),
            opt("tune", "Match and tune", None if sound["s"] is None else 2 * sound["s"], [4, 6],
                "one more side-by-side listen (before vs tuned)"),
            opt("clone", "Match, tune and clone", None, None, "clone time not known yet [check needed]")]},
        {"choice": "paid", "what": "synthesis time and credits (shown and confirmed each time)", "options": [
            opt("free", "Free local engine", round(args.length_s * rate, 1), None,
                "%.3f s synthesis per audio second" % rate, about=False),
            opt("paid", "Paid service", None, None, "credits shown and confirmed before each use; service not "
                                                    "chosen yet")]},
        {"choice": "references", "what": "measuring time per video; a channel adds listing and sample confirmation",
         "options": [opt("videos", "3-5 videos", None, None, "measuring speed not in bench yet"),
                     opt("channel", "Channel (3-8 sampled)", None, [1, 3],
                         "+1 answer to confirm the sample, +1 if the channel holds more than one format")]},
    ]
    return {"schema": "forge-choices/1", "bench": bool(bench), "choices": choices}


def render_choices(d):
    L = ["Choices that change the cost (seven)%s" % ("" if d["bench"] else "   [no bench yet: about]")]
    for c in d["choices"]:
        L.append("%s: %s" % (c["choice"], c["what"]))
        for o in c["options"]:
            bits = []
            if o["human_min"]:
                bits.append("human " + fmt_range(o["human_min"], "min"))
            if o["machine_s"] is not None:
                bits.append("machine %s%s" % ("about " if o["about"] else "", fmt_s(o["machine_s"])))
            if o["note"]:
                bits.append(o["note"])
            L.append("  %-8s %s%s" % (o["id"], o["label"], ("  -- " + " · ".join(bits)) if bits else ""))
    return "\n".join(L) + "\n"


def mode_option_text():
    """Estimate text per mode option for the intake question (no bench)."""
    return {"fast": "human about 15 min, 7-9 answers, machine shorter than normal",
            "normal": "human about 40-60 min, 14-17 answers, machine about 2-4 h",
            "custom": "sum of the rounds you turn on"}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Time estimates for modes, rounds and costly choices (design 8.4).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("card", "choices"):
        p = sub.add_parser(name)
        p.add_argument("--bench")
        p.add_argument("--family", choices=("flat2d", "three3d"), default="flat2d")
        p.add_argument("--canvas", default="vertical")
        p.add_argument("--length-s", type=float, default=60.0)
        p.add_argument("--json", action="store_true")
        if name == "card":
            p.add_argument("--mode", choices=("fast", "normal", "custom"))
            p.add_argument("--rounds")
            p.add_argument("--timing")
            p.add_argument("--work", help="read the mode and the rounds turned on from WORK/state.json "
                                          "(--mode and --rounds win)")
    args = ap.parse_args(argv)
    try:
        if args.length_s <= 0:
            raise EstimateError("--length-s must be positive")
        d = build_card(args) if args.cmd == "card" else build_choices(args)
    except EstimateError as e:
        print("estimate: %s" % e, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(d, ensure_ascii=False, indent=1))
    else:
        print(render_card(d) if args.cmd == "card" else render_choices(d), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
