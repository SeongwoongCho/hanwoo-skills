#!/usr/bin/env python3
"""Calibration: render a half-size sample, measure it, move the spec's motion knobs toward the targets, repeat.

  calibrate.py knobs --family flat2d|three3d [--json]
      the engine's knob map (engine/<family>/knobmap.json): knob path, the metrics it moves (+ raises, - lowers),
      range and step.
  calibrate.py run --work W --episode E --targets T [--max-tries 5] [--scale 0.5] [--window a:b | --full-metrics]
                   [--scene F] [--timeline F] [--first-frame check|warn] [--max-knobs 1] [--out DIR]
      W: work folder with spec/format.json and spec/sources.json. E: episode folder with timeline.json and the
      scene (scene.js, else scene.hand.js; or --scene). T: a target file check.py reads (targets-by-fps, numbers
      or a format spec). The sample is the middle 28 s at --scale (default 0.5), --window a:b seconds, or the
      whole length with --full-metrics. Each try renders with sample.py and measures with video-measure's
      shorts_kit.py (this skill's measure/ copy when it has one), scores with check.py, then moves at most
      --max-knobs knobs one step toward the failing targets (proportional to the distance; the step halves when
      a knob's metric crosses its range). Rows a window cannot judge are left out: first 3 s rows need a window
      from 0, end_hold_s one that reaches the end, length_s and shot_len_median_s the whole length;
      frozen_total_s is scaled from the window to the whole length. Knobs with lock: true or picked by a person
      (by: user|human) on their entry or any group entry above it, and knobs whose entry says src: given or
      owner: human, are never moved; a stand-in's pick may be moved and its value is kept as "was".
      Rows with reference samples read in three levels (check.py). The best try is the smallest (fail rows +
      unmeasured target rows, caution rows, sum over the rows outside their range of the distance out of the range
      divided by the prediction interval's half width; a row with no interval or a zero one: by the range width,
      else 1); knobs move toward every row outside its range. The best try is written to the spec; its sources get
      src: calibrated, owner: calibration, to_hit, tries, was (old value, src, by, round, owner). Records: DIR/calibrate.json and DIR/CALIBRATE.md (DIR default:
      <episode>/../calib). Last line: CALIBRATE done tries=<n> outside=<n> caution=<c> fail=<f> (the best try's
      rows still outside their range, caution + fail; calibrate.json remaining_rows names them).
Exit codes: 0 done (also with rows left), 1 the first sample could not be rendered or measured, 2 bad input.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
SAMPLE_PY = os.path.join(HERE, "sample.py")
CHECK_PY = os.path.join(HERE, "check.py")
SPEC_PY = os.path.join(HERE, "spec.py")
FAMILIES = ("flat2d", "three3d")
DEFAULT_WINDOW_S = 28.0
START_ROWS = ("first3s_events", "first3s_active_share")
END_ROWS = ("end_hold_s",)
WHOLE_ROWS = ("length_s", "shot_len_median_s")
SCALED_ROWS = ("frozen_total_s",)
HUMAN = ("user", "human")


class CalError(Exception):
    """Bad input: exit 2."""


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


CHECK = _load("forge_check", CHECK_PY)
SAMPLE = _load("forge_sample", SAMPLE_PY)


def read_json(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise CalError("cannot read %s %s: %s" % (what, path, e))


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def num(x):
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return json.dumps(x, ensure_ascii=False)
    return ("%.4f" % x).rstrip("0").rstrip(".") or "0"


# ---- knob map -------------------------------------------------------------------------------------------

def knobmap_path(family):
    return os.path.join(SKILL, "engine", family, "knobmap.json")


def load_knobmap(family):
    if family not in FAMILIES:
        raise CalError("unknown family %r (use %s)" % (family, "|".join(FAMILIES)))
    km = read_json(knobmap_path(family), "knob map")
    if not isinstance(km.get("knobs"), list):
        raise CalError("knob map of %s has no knobs list" % family)
    return km


def knobs_table(km):
    L = ["knob | moves (+ raises, - lowers) | range | step", "---|---|---|---"]
    for k in km["knobs"]:
        moves = ", ".join("%s%s" % ("+" if d > 0 else "-", m) for m, d in k["metrics"].items())
        L.append("%s | %s | %s..%s | %s" % (k["path"], moves, num(k["range"][0]), num(k["range"][1]), num(k["step"])))
    return "\n".join(L)


# ---- spec paths -----------------------------------------------------------------------------------------

def get_path(doc, path):
    node = doc
    for tok in path.strip("/").split("/"):
        if isinstance(node, dict) and tok in node:
            node = node[tok]
        else:
            return None, False
    return node, True


def knob_value(spec, k):
    v, ok = get_path(spec, k["path"])
    return v if ok else k.get("default")


def patch_for(spec, values, km):
    """JSON-pointer patch setting each knob path to its value; an absent optional parent group is created whole
    from the knob's group_default (so sample.py can set a leaf under it)."""
    by_path = {k["path"]: k for k in km["knobs"]}
    patch, groups = {}, {}
    for path, v in values.items():
        k = by_path[path]
        parent = path.rsplit("/", 1)[0]
        _, has_parent = get_path(spec, parent)
        if not has_parent and k.get("group_default") is not None:
            g = groups.setdefault(parent, json.loads(json.dumps(k["group_default"])))
            g[path.rsplit("/", 1)[1]] = v
        else:
            patch[path] = v
    patch.update(groups)
    return patch


# ---- protection -----------------------------------------------------------------------------------------

def source_of(sources, path):
    """The sources entry covering path (the deepest key that is the path or one of its groups)."""
    p = path
    while p.count("/") >= 2:
        e = sources.get(p)
        if isinstance(e, dict):
            return p, e
        p = p.rsplit("/", 1)[0]
    return None, None


def protected(sources, path):
    """Why a knob may not be moved, or None. A lock or a person's pick (by user|human) on the knob's entry or on any
    group entry above it protects it; so does the covering entry's src given (the user gave the value) or owner
    human. A stand-in's pick does not."""
    key, e = source_of(sources, path)
    if e:
        if e.get("src") == "given":
            return "given by the user (%s)" % key
        if e.get("owner") == "human":
            return "owned by a person (%s)" % key
    p = path
    while p.count("/") >= 2:
        a = sources.get(p)
        if isinstance(a, dict):
            if a.get("lock") is True:
                return "lock on %s" % p
            if a.get("by") in HUMAN:
                return "picked by %s (%s)" % (a["by"], p)
        p = p.rsplit("/", 1)[0]
    return None


# ---- scoring --------------------------------------------------------------------------------------------

def judged_rows(rows, window, duration):
    """Rows this window can judge, with frozen_total_s scaled to the whole length. Returns (rows, skipped)."""
    a, b = window
    from_start = a <= 1e-6
    to_end = b >= duration - 0.05
    whole = from_start and to_end
    out, skipped = [], []
    for r in rows:
        m = r["metric"]
        if (m in START_ROWS and not from_start) or (m in END_ROWS and not to_end) or (m in WHOLE_ROWS and not whole):
            skipped.append(m)
            continue
        r = dict(r)
        if m in SCALED_ROWS and not whole and r["measured"] is not None and b > a:
            r["measured"] = round(r["measured"] * duration / (b - a), 3)
            r["scaled"] = True
            r["verdict"] = CHECK.judge3(r["measured"], r["target"], r.get("samples"))[0]
        out.append(r)
    return out, skipped


def distance(r):
    """How far a failing row is from its range, in range widths (at least a small floor)."""
    v, t = r["measured"], r["target"]
    lo, hi = (t, t) if not isinstance(t, list) else t
    width = max(abs(hi - lo), 0.05 * max(abs(lo), abs(hi), 1e-6))
    if v < lo:
        return (lo - v) / width, +1
    if v > hi:
        return (v - hi) / width, -1
    return 0.0, 0


def changed_since(old, new):
    return [p for p in new if new[p] != old.get(p)]


def fails(rows):
    """Rows outside their range (caution or fail): the rows the knobs move toward."""
    return [r for r in rows if r["verdict"] in ("caution", "fail")]


def gap(r):
    """How far a row is outside its range, in prediction-interval half widths (no interval or a zero one: in range
    widths; a zero-width range: in the measured unit)."""
    v, t = r["measured"], r["target"]
    lo, hi = (t, t) if not isinstance(t, list) else t
    out = lo - v if v < lo else v - hi if v > hi else 0.0
    unit = r.get("pi_half") or (hi - lo) or 1.0
    return out / unit


def badness(rows, unmeasured=0):
    """(fail rows + unmeasured target rows, caution rows, sum of gaps): smaller is better, in that order."""
    nf = sum(1 for r in rows if r["verdict"] == "fail")
    nc = sum(1 for r in rows if r["verdict"] == "caution")
    return (nf + unmeasured, nc, round(sum(gap(r) for r in fails(rows)), 4))


# ---- choosing moves -------------------------------------------------------------------------------------

def plan_moves(rows, values, km, free, state, max_knobs):
    """Pick at most max_knobs knob moves for the failing rows. values: current value per knob path; free: set of
    movable paths; state: per knob {"dir", "step"} carried between tries (the step halves on a reversal).
    Returns {path: new value} and the reasons."""
    by_metric = {r["metric"]: r for r in rows}
    need = {}
    for r in fails(rows):
        d, sign = distance(r)
        need[r["metric"]] = (d, sign)
    candidates = []
    for k in km["knobs"]:
        p = k["path"]
        if p not in free:
            continue
        touched = [(need[m][0], dk * need[m][1], m) for m, dk in k["metrics"].items() if m in need]
        if not touched:
            continue
        # the direction that serves the largest need this knob touches; needs the other way count as harm
        best = max(touched)
        direction = 1 if best[1] > 0 else -1
        gain = sum(d for d, s, _ in touched if s == direction)
        harm = sum(d for d, s, _ in touched if s == -direction)
        # passing rows near their edge that this move would push out
        for m, dk in k["metrics"].items():
            r = by_metric.get(m)
            if r and r["verdict"] == "pass" and isinstance(r["target"], list):
                lo, hi = r["target"]
                room = (hi - r["measured"]) if dk * direction > 0 else (r["measured"] - lo)
                if room < 0.15 * (hi - lo):
                    harm += 0.5
        tried = state.get(p, {}).get("tried", 0)
        candidates.append((gain - harm, -tried, k.get("priority", 0), p, direction, best[0], best[2]))
    candidates.sort(key=lambda c: (c[1] < 0, -c[0], -c[2], c[3]))
    moves, reasons, served = {}, [], set()
    for score, _, _, p, direction, d, metric in candidates:
        if len(moves) >= max_knobs or score <= 0:
            break
        if metric in served:              # one knob per failing row and try: two knobs on one row overshoot
            continue
        served.add(metric)
        k = next(x for x in km["knobs"] if x["path"] == p)
        st = state.setdefault(p, {"dir": 0, "step": float(k["step"])})
        if not st.get("step"):
            st["step"] = float(k["step"]) / 2.0
        if st["dir"] and st["dir"] != direction:
            st["step"] = st["step"] / 2.0
        st["dir"] = direction
        size = st["step"] * min(3.0, max(1.0, d))
        cur = values[p]
        lo, hi = k["range"]
        new = min(hi, max(lo, cur + direction * size))
        if k.get("integer"):
            new = int(round(new))
        new = round(new, 4)
        if abs(new - cur) < 1e-9:
            continue
        moves[p] = new
        reasons.append({"knob": p, "from": cur, "to": new, "for": metric, "distance": round(d, 3)})
    return moves, reasons


# ---- render and measure ---------------------------------------------------------------------------------

def shorts_kit():
    own = os.path.join(SKILL, "measure", "scripts", "shorts_kit.py")
    if os.path.isfile(own):
        return own
    return os.path.join(os.path.dirname(SKILL), "video-measure", "scripts", "shorts_kit.py")


def real_render_measure(cfg):
    """A function (patch, folder) -> measure bundle that renders with sample.py and measures with shorts_kit.py."""
    def go(patch, folder):
        os.makedirs(folder, exist_ok=True)
        pfile = os.path.join(folder, "patch.json")
        write_json(pfile, patch)
        argv = [sys.executable, "-I", SAMPLE_PY, "sample", "--spec", cfg["spec"], "--patch", pfile,
                "--timeline", cfg["timeline"], "--scene", cfg["scene"], "--from", num(cfg["window"][0]),
                "--to", num(cfg["window"][1]), "--scale", num(cfg["scale"]), "--out", folder]
        if cfg.get("first_frame"):
            argv += ["--first-frame", cfg["first_frame"]]
        p = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        if p.returncode != 0:
            raise RuntimeError("sample.py failed (exit %d): %s" % (p.returncode, (p.stderr or p.stdout)[-1500:]))
        mdir = os.path.join(folder, "m")
        # the spec's caption region (scaled to the sample's height), so the caption rows are measured too
        try:
            mcmd = CHECK.spec_measure_cmd(os.path.join(folder, "sample.mp4"), mdir, read_json(cfg["spec"], "spec"),
                                          shorts_kit(), extra=["--no-sheet", "--label", os.path.basename(folder)])
        except ValueError as e:
            raise RuntimeError("sample.mp4: %s" % e)
        p = subprocess.run(mcmd, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        if p.returncode != 0:
            raise RuntimeError("shorts_kit.py measure failed (exit %d): %s" % (p.returncode, (p.stderr or p.stdout)[-1500:]))
        return read_json(os.path.join(mdir, "measure.json"), "measurement")
    return go


# ---- run ------------------------------------------------------------------------------------------------

def find_scene(episode, given):
    if given:
        if not os.path.isfile(given):
            raise CalError("no such scene file: %s" % given)
        return os.path.abspath(given)
    for name in ("scene.js", "scene.hand.js"):
        p = os.path.join(episode, name)
        if os.path.isfile(p):
            return p
    raise CalError("no scene.js or scene.hand.js in %s (give --scene)" % episode)


def parse_window(text, duration, full):
    if full:
        return (0.0, duration)
    if text:
        try:
            a, b = [float(x) for x in text.split(":")]
        except ValueError:
            raise CalError("--window needs a:b in seconds, got %r" % text)
        if not (0 <= a < b <= duration + 1e-6):
            raise CalError("--window %s is not inside the timeline (0-%s s)" % (text, num(duration)))
        return (a, min(b, duration))
    if duration <= DEFAULT_WINDOW_S:
        return (0.0, duration)
    a = round((duration - DEFAULT_WINDOW_S) / 2.0 * 30) / 30.0
    return (a, a + DEFAULT_WINDOW_S)


def md_report(rec):
    L = ["# Calibration", "", "- family: %s" % rec["family"], "- window: %s-%s s at scale %s"
         % (num(rec["window"][0]), num(rec["window"][1]), num(rec["scale"])),
         "- targets: %s" % rec["targets"], "- not judged in this window: %s" % (", ".join(rec["not_judged"]) or "none"),
         "- protected knobs: %s" % (", ".join("%s (%s)" % (p, w) for p, w in rec["protected"].items()) or "none"), ""]
    knobs = [k for k in rec["knobs"]]
    L.append("| try | " + " | ".join(k.split("/rhythm/knobs/")[-1] for k in knobs) + " | failing | rows |")
    L.append("|---|" + "---|" * len(knobs) + "---|---|")
    for t in rec["tries"]:
        L.append("| %d%s | %s | %d | %s |" % (t["n"], " (best)" if t["n"] == rec["best"] else "",
                                              " | ".join(num(t["values"][k]) for k in knobs), len(t["fails"]),
                                              ", ".join(t["fails"]) or "-"))
    L += ["", "Moves:"]
    for t in rec["tries"]:
        for m in t.get("moves", []):
            L.append("- try %d -> %d: %s %s -> %s for %s (distance %s)" % (t["n"], t["n"] + 1, m["knob"], num(m["from"]),
                                                                          num(m["to"]), m["for"], num(m["distance"])))
    L += ["", "Written to the spec: %s" % (", ".join("%s = %s" % (p, num(v)) for p, v in rec["written"].items()) or "nothing"),
          "", "Rows still outside their range in the best try (caution + fail): %s" % (
              ", ".join("%s (%s)" % (m, rec["remaining_verdicts"].get(m, "fail")) for m in rec["remaining_rows"])
              or "none")]
    for r in rec.get("errors", []):
        L.append("- error: %s" % r)
    return "\n".join(L) + "\n"


def target_path(metric):
    for key, _, _, skey in CHECK.METRICS:
        if key == metric and skey:
            return "/%s/targets/%s" % skey
    return "/rhythm/targets/%s" % metric


def calibrate(cfg, render_measure, log=print):
    """The loop. cfg: spec_doc, sources, targets_doc, targets_name, km, window, duration, scale, max_tries,
    max_knobs, out. Returns the record (also the new spec and sources in rec['_spec'], rec['_sources'])."""
    spec, sources, km = cfg["spec_doc"], cfg["sources"], cfg["km"]
    kind = CHECK.kind_of(cfg["targets_doc"])
    targets, tset = CHECK.targets_for(cfg["targets_doc"], kind, "targets")
    samples = CHECK.samples_for(cfg["targets_doc"], kind, "targets")
    prot = {}
    for k in km["knobs"]:
        why = protected(sources, k["path"])
        if why:
            prot[k["path"]] = why
    start = {k["path"]: knob_value(spec, k) for k in km["knobs"]}
    usable = [k for k in km["knobs"] if isinstance(start[k["path"]], (int, float)) and not isinstance(start[k["path"]], bool)]
    free = {k["path"] for k in usable} - set(prot)
    values = dict(start)
    state, tries, errors, not_judged = {}, [], [], []
    for n in range(cfg["max_tries"]):
        changed = {p: v for p, v in values.items() if v != start[p]}
        folder = os.path.join(cfg["out"], "try-%02d" % n)
        try:
            measure = render_measure(patch_for(spec, changed, km), folder)
        except Exception as e:                      # a failed later try is recorded, the loop stops there
            errors.append("try %d: %s" % (n, e))
            if n == 0:
                raise
            break
        rows, not_judged = judged_rows(CHECK.score(measure, targets, samples), cfg["window"], cfg["duration"])
        unmeasured = sum(1 for r in rows if r["verdict"] == "unmeasured")
        rows = [r for r in rows if r["verdict"] in ("pass", "caution", "fail")]
        t = {"n": n, "values": dict(values), "changed": changed,
             "measured": {r["metric"]: r["measured"] for r in rows},
             "fails": [r["metric"] for r in fails(rows)], "badness": list(badness(rows, unmeasured)),
             "verdicts": {r["metric"]: r["verdict"] for r in fails(rows)}, "_rows": rows}
        tries.append(t)
        log("try %d: failing %d (%s)" % (n, len(t["fails"]), ", ".join(t["fails"]) or "none"))
        if not t["fails"] or n == cfg["max_tries"] - 1:
            break
        # a try worse than the best so far: go back to the best values and move from there with what was learnt
        # (the knobs just moved get half steps; they are tried after the others)
        best_so_far = min(tries, key=lambda x: (tuple(x["badness"]), x["n"]))
        if best_so_far is not t:
            for p in changed_since(tries[-2]["values"] if len(tries) > 1 else start, values):
                st = state.setdefault(p, {"dir": 0, "step": 0.0})
                st["step"] = st.get("step", 0.0) / 2.0
                st["tried"] = st.get("tried", 0) + 1
            values = dict(best_so_far["values"])
            rows = best_so_far["_rows"]
            t["back_to"] = best_so_far["n"]
        moves, reasons = plan_moves(rows, values, km, free, state, cfg["max_knobs"])
        t["moves"] = reasons
        if not moves:
            log("no knob left to move toward the failing rows")
            break
        values.update(moves)
    best = min(tries, key=lambda x: (tuple(x["badness"]), x["n"]))
    new_spec = json.loads(json.dumps(spec))
    new_src = json.loads(json.dumps(sources))
    written = {}
    for p, v in best["values"].items():
        if v == start[p]:
            continue
        k = next(x for x in km["knobs"] if x["path"] == p)
        patch = patch_for(new_spec, {p: v}, km)
        new_spec = SAMPLE.apply_patch(new_spec, patch)
        written[p] = v
        first_move = next((m for t in tries for m in t.get("moves", []) if m["knob"] == p), None)
        metric = first_move["for"] if first_move else next(iter(k["metrics"]))
        key, old = source_of(sources, p)
        entry = {"kind": "knob", "src": "calibrated", "owner": "calibration",
                 "to_hit": target_path(metric), "tries": len(tries),
                 "note": "calibrate.py: best of %d tries in a %s-%s s sample at scale %s" % (len(tries), num(cfg["window"][0]),
                                                                                            num(cfg["window"][1]), num(cfg["scale"]))}
        if old is not None and key == p:
            entry["was"] = {"value": start[p], **{f: old[f] for f in ("src", "by", "round", "owner") if f in old}}
        elif start[p] is not None:
            entry["was"] = {"value": start[p]}
        new_src[p] = entry
    rec = {"schema": "forge-calibrate/1", "family": km["family"], "targets": cfg["targets_name"], "target_set": tset,
           "window": list(cfg["window"]), "duration": cfg["duration"], "scale": cfg["scale"],
           "knobs": [k["path"] for k in usable], "protected": prot, "not_judged": not_judged,
           "tries": [{f: v for f, v in x.items() if f != "_rows"} for x in tries], "best": best["n"], "written": written, "remaining_rows": best["fails"],
           "remaining_verdicts": best.get("verdicts", {}), "errors": errors,
           "_spec": new_spec, "_sources": new_src}
    return rec


def cmd_run(a, render_measure=None, log=print):
    work = os.path.abspath(a.work)
    spec_file = os.path.join(work, "spec", "format.json")
    src_file = os.path.join(work, "spec", "sources.json")
    if not os.path.isfile(spec_file):
        raise CalError("no spec/format.json in %s" % work)
    spec = read_json(spec_file, "spec")
    sources = read_json(src_file, "sources") if os.path.isfile(src_file) else {}
    family = ((spec.get("meta") or {}).get("engine") or {}).get("family")
    km = load_knobmap(family)
    episode = os.path.abspath(a.episode)
    timeline = os.path.abspath(a.timeline) if a.timeline else os.path.join(episode, "timeline.json")
    tl = read_json(timeline, "timeline")
    duration, _, _ = SAMPLE.timeline_facts(tl)
    targets_doc = read_json(a.targets, "targets")
    try:
        CHECK.kind_of(targets_doc)
    except CHECK.CheckError as e:
        raise CalError(str(e))
    if a.max_tries < 1 or a.max_knobs < 1 or not a.scale > 0:
        raise CalError("--max-tries and --max-knobs must be 1 or more, --scale above 0")
    window = parse_window(a.window, duration, a.full_metrics)
    out = os.path.abspath(a.out) if a.out else os.path.join(os.path.dirname(episode), "calib")
    os.makedirs(out, exist_ok=True)
    cfg = {"spec_doc": spec, "sources": sources, "targets_doc": targets_doc, "targets_name": os.path.abspath(a.targets),
           "km": km, "window": window, "duration": duration, "scale": a.scale, "max_tries": a.max_tries,
           "max_knobs": a.max_knobs, "out": out}
    if render_measure is None:
        scene = find_scene(episode, a.scene)
        render_measure = real_render_measure({"spec": spec_file, "timeline": timeline, "scene": scene, "window": window,
                                              "scale": a.scale, "first_frame": a.first_frame})
    rec = calibrate(cfg, render_measure, log=log)
    new_spec, new_src = rec.pop("_spec"), rec.pop("_sources")
    if rec["written"]:
        check_spec(new_spec, new_src)
        write_json(spec_file, new_spec)
        write_json(src_file, new_src)
    write_json(os.path.join(out, "calibrate.json"), rec)
    with open(os.path.join(out, "CALIBRATE.md"), "w", encoding="utf-8") as f:
        f.write(md_report(rec))
    rv = rec.get("remaining_verdicts") or {}
    nc = sum(1 for m in rec["remaining_rows"] if rv.get(m) == "caution")
    log("CALIBRATE done tries=%d outside=%d caution=%d fail=%d" % (len(rec["tries"]), len(rec["remaining_rows"]), nc,
                                                                  len(rec["remaining_rows"]) - nc))
    return rec


def check_spec(spec, sources):
    """spec.py validate --sources on the new spec before it is written; a failure is a bug here (exit 1)."""
    d = tempfile.mkdtemp(prefix="vf-cal-")
    try:
        write_json(os.path.join(d, "format.json"), spec)
        write_json(os.path.join(d, "sources.json"), sources)
        p = subprocess.run([sys.executable, "-I", SPEC_PY, "validate", os.path.join(d, "format.json"), "--sources",
                            os.path.join(d, "sources.json")], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        if p.returncode != 0:
            raise RuntimeError("the calibrated spec does not pass spec.py validate:\n%s%s" % (p.stdout, p.stderr))
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Calibrate a spec's motion knobs against its targets.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("knobs", help="the engine's knob map")
    k.add_argument("--family", required=True, choices=FAMILIES)
    k.add_argument("--json", action="store_true")
    r = sub.add_parser("run", help="render, measure and move the knobs")
    r.add_argument("--work", required=True)
    r.add_argument("--episode", required=True)
    r.add_argument("--targets", required=True)
    r.add_argument("--max-tries", type=int, default=5)
    r.add_argument("--max-knobs", type=int, default=1)
    r.add_argument("--scale", type=float, default=0.5)
    r.add_argument("--window")
    r.add_argument("--full-metrics", action="store_true")
    r.add_argument("--scene")
    r.add_argument("--timeline")
    r.add_argument("--first-frame", choices=("check", "warn"))
    r.add_argument("--out")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "knobs":
            km = load_knobmap(a.family)
            print(json.dumps(km, ensure_ascii=False, indent=2) if a.json else knobs_table(km))
            return 0
        if a.window and a.full_metrics:
            raise CalError("--window and --full-metrics do not go together")
        cmd_run(a)
        return 0
    except CalError as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    except RuntimeError as e:
        sys.stderr.write("error: %s\n" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
