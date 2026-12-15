#!/usr/bin/env python3
"""Target scorecard: a measurement against a target file, one row per metric.

  python3 -I check.py <measure folder | measure.json> --targets FILE [--set targets|targets_59] [--label NAME]
                      [--section intro|chapter|outro]
                      [--sections-from timeline.json --section-measures DIR [--section-spec format.json]]
                      [-o out.md] [--json out.json] [--lang ko|en] [--strict]

Three target-file shapes are recognised:
  numbers  the reference numbers file (rhythm / captions / hook_first_3s / ending / audio / length_s)
  fps      a flat {"targets": {metric: [min, max]}} file (and "targets_59" next to it; pick with --set)
  spec     a format spec (rhythm.targets, captions.targets, audio.targets); with --section the rhythm targets
           come from rhythm.targets.by_section.<section> (measure the excerpt of that section). Voice targets are
           not scored here.
--sections-from adds rows <kind>:<metric> to the same scorecard (and RESULT): each section kind of the timeline,
measured as a clip in DIR/<kind>-m/measure.json, against rhythm.targets.by_section.<kind> of the spec.
A target is a [min, max] range or one number (equal passes). Verdicts: pass / fail / no target / unmeasured.
The last line is  RESULT pass=N fail=M no_target=K unmeasured=J.
Exit 0 (1 with --strict when something failed; 2 when an input cannot be read).

  python3 -I check.py measure <video> --spec format.json --out DIR [--kit shorts_kit.py] [--label L] [--no-sheet] [--dry-run]
measures a video with the caption region of the spec (compile.py measure_args: caption_roi, ink, fps), the region
scaled to the video height (a half-size render), so caption_changes_per_sec and caption_hold_median_s are measured.
"""
import argparse
import json
import os
import sys


def get(d, path):
    for k in path.split("."):
        if not isinstance(d, dict) or k not in d or d[k] is None:
            return None
        d = d[k]
    return d


def frozen_share(d):
    tot, dur = get(d, "scan.frozen_total"), get(d, "probe.duration")
    return round(tot / dur, 3) if tot is not None and dur else None


# key, measure path or function, key in a numbers file, key in a spec (dimension, name)
METRICS = [
    ("cuts_per_min", "scan.cuts_per_min", "rhythm.cuts_per_min", ("rhythm", "cuts_per_min")),
    ("events_per_10s", "scan.events_per_10s", "rhythm.events_per_10s", ("rhythm", "events_per_10s")),
    ("event_gap_median_s", "scan.event_gap.median", "rhythm.event_gap_median_s", ("rhythm", "event_gap_median_s")),
    ("event_gap_max_s", "scan.event_gap.max", "rhythm.event_gap_max_s", ("rhythm", "event_gap_max_s")),
    ("frozen_total_s", "scan.frozen_total", None, ("rhythm", "frozen_total_s")),
    ("frozen_share", frozen_share, "rhythm.frozen_share", ("rhythm", "frozen_share")),
    ("calm_share", "scan.calm_share", "rhythm.calm_share", ("rhythm", "calm_share")),
    ("shot_len_median_s", "scan.shot_len.median", "rhythm.shot_len_median_s", ("rhythm", "shot_len_median_s")),
    ("caption_changes_per_sec", "caption.changes_per_sec", "captions.changes_per_sec", ("captions", "changes_per_s")),
    ("caption_hold_median_s", "caption.hold.median", "captions.hold_median_s", ("captions", "hold_s")),
    ("first3s_events", "scan.first3s.events", "hook_first_3s.events", ("rhythm", "first3s_events")),
    ("first3s_active_share", "scan.first3s.active_share", "hook_first_3s.active_share", ("rhythm", "first3s_active_share")),
    ("end_hold_s", "scan.end.hold", "ending.hold_s", ("rhythm", "end_hold_s")),
    ("energy_mean", "ambient.energy.mean", None, ("rhythm", "energy_mean")),
    ("energy_p10", "ambient.energy.p10", None, ("rhythm", "energy_p10")),
    ("energy_p50", "ambient.energy.p50", None, ("rhythm", "energy_p50")),
    ("energy_p90", "ambient.energy.p90", None, ("rhythm", "energy_p90")),
    ("energy_max", "ambient.energy.max", None, ("rhythm", "energy_max")),
    ("share_quiet", "ambient.share.quiet", None, ("rhythm", "share_quiet")),
    ("share_normal", "ambient.share.normal", None, ("rhythm", "share_normal")),
    ("share_busy", "ambient.share.busy", None, ("rhythm", "share_busy")),
    ("zoom_share", "ambient.zoom.share", None, ("rhythm", "zoom_share")),
    ("length_s", "probe.duration", "length_s", ("rhythm", "length_s")),
    ("lufs", "audio.lufs", "audio.lufs", ("audio", "lufs")),
    ("true_peak_dbtp", "audio.true_peak", "audio.true_peak_dbtp", ("audio", "true_peak_dbtp")),
]

WORDS = {
    "ko": {"pass": "통과", "fail": "미달", "no_target": "목표 없음", "unmeasured": "잰 값 없음",
           "title": "검수표", "folder": "측정 폴더", "tfile": "목표 파일", "tset": "목표 집합", "measurer": "측정기",
           "cols": ("항목", "잰 값", "목표", "판정")},
    "en": {"pass": "pass", "fail": "fail", "no_target": "no target", "unmeasured": "unmeasured",
           "title": "Scorecard", "folder": "measure folder", "tfile": "target file", "tset": "target set", "measurer": "measurer",
           "cols": ("metric", "measured", "target", "verdict")},
}


class CheckError(Exception):
    pass


def load_json(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise CheckError("cannot read %s %s: %s" % (what, path, e))


def is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def as_target(v):
    """A [min, max] list or one number; anything else is no target."""
    if is_num(v):
        return v
    if isinstance(v, list) and len(v) == 2 and all(is_num(x) for x in v):
        return [v[0], v[1]]
    return None


def kind_of(t):
    if isinstance(t.get("targets"), dict):
        return "fps"
    rhythm = t.get("rhythm")
    if "meta" in t or (isinstance(rhythm, dict) and isinstance(rhythm.get("targets"), dict)) or any(
            isinstance((t.get(dim) or {}).get("targets"), dict) for dim in ("captions", "audio")):
        return "spec"
    if any(k in t for k in ("rhythm", "captions", "hook_first_3s", "ending", "audio", "length_s")):
        return "numbers"
    raise CheckError("unrecognised target file (expected numbers, targets-by-fps or spec shape)")


SECTIONS = ("intro", "chapter", "outro")


def targets_for(t, kind, which, section=None):
    """{metric key: target or None} and the name of the target set used.

    With section (spec shape only) the rhythm targets come from rhythm.targets.by_section.<section>;
    a name that section does not list is no target. Captions and audio targets stay the whole-video ones."""
    out = {}
    if section is not None and kind != "spec":
        raise CheckError("--section needs a format spec as the target file, got the %s shape" % kind)
    if kind == "fps":
        if which not in t or not isinstance(t[which], dict):
            raise CheckError("target file has no set %r" % which)
        for key, _, _, _ in METRICS:
            out[key] = as_target(t[which].get(key))
        return out, which
    if kind == "numbers":
        for key, _, nkey, _ in METRICS:
            out[key] = as_target(get(t, nkey)) if nkey else None
        return out, "numbers"
    sect = None
    if section is not None:
        sect = get(t, "rhythm.targets.by_section.%s" % section)
        if not isinstance(sect, dict):
            raise CheckError("the spec has no rhythm targets for section %r (rhythm.targets.by_section.%s)" % (section, section))
    for key, _, _, skey in METRICS:
        if not skey:
            out[key] = None
        elif sect is not None and skey[0] == "rhythm":
            out[key] = as_target(sect.get(skey[1]))
        else:
            out[key] = as_target(get(t, "%s.targets.%s" % skey))
    return out, "spec" if section is None else "spec section %s" % section


def judge(value, target):
    if target is None:
        return "no_target"
    if value is None:
        return "unmeasured"
    eps = 1e-9
    if isinstance(target, list):
        return "pass" if target[0] - eps <= value <= target[1] + eps else "fail"
    return "pass" if abs(value - target) <= eps else "fail"


def fmt(v):
    if v is None:
        return "-"
    if isinstance(v, list):
        return "%s ~ %s" % (fmt(v[0]), fmt(v[1]))
    if isinstance(v, int):
        return "%d" % v
    return ("%.3f" % v).rstrip("0").rstrip(".")


def score(measure, targets):
    rows = []
    for key, path, _, _ in METRICS:
        v = path(measure) if callable(path) else get(measure, path)
        v = v if is_num(v) else None
        rows.append({"metric": key, "measured": v, "target": targets[key], "verdict": judge(v, targets[key])})
    return rows


def section_rows(spec, timeline, measures_dir):
    """Rows <kind>:<metric> for each section kind of a timeline (first seen order, once per kind), scored against
    rhythm.targets.by_section.<kind> of a spec, from <measures_dir>/<kind>-m/measure.json (the clip of that section).
    Only the names the section lists get a row; a kind with no section targets gets one row <kind>:* (no target)."""
    secs = timeline.get("sections") if isinstance(timeline, dict) else None
    if not isinstance(secs, list) or not secs:
        raise CheckError("the timeline has no sections list")
    if kind_of(spec) != "spec":
        raise CheckError("section targets need a format spec (--section-spec, or a spec as --targets)")
    rows, seen = [], []
    for s in secs:
        k = s.get("kind") if isinstance(s, dict) else None
        if k not in SECTIONS or k in seen:
            continue
        seen.append(k)
        sect = get(spec, "rhythm.targets.by_section.%s" % k)
        names = [(key, path) for key, path, _, skey in METRICS
                 if skey and skey[0] == "rhythm" and isinstance(sect, dict) and as_target(sect.get(skey[1])) is not None]
        if not names:
            rows.append({"metric": "%s:*" % k, "measured": None, "target": None, "verdict": "no_target"})
            continue
        m = load_json(os.path.join(measures_dir, "%s-m" % k, "measure.json"), "section measurement")
        if not isinstance(m, dict):
            raise CheckError("section measurement %s-m/measure.json must be a JSON object" % k)
        targets, _ = targets_for(spec, "spec", "targets", k)
        for key, path in names:
            v = path(m) if callable(path) else get(m, path)
            v = v if is_num(v) else None
            rows.append({"metric": "%s:%s" % (k, key), "measured": v, "target": targets[key],
                         "verdict": judge(v, targets[key])})
    return rows


def render(rows, head, lang):
    w = WORDS[lang]
    L = ["# %s: %s" % (w["title"], head["label"]), "",
         "- %s: %s" % (w["folder"], head["measure_folder"]),
         "- %s: %s" % (w["tfile"], head["target_file"]),
         "- %s: %s" % (w["tset"], head["target_set"])]
    if head.get("measurer"):
        L.append("- %s: %s" % (w["measurer"], head["measurer"]))
    c = w["cols"]
    L += ["", "| %s | %s | %s | %s |" % c, "|---|---|---|---|"]
    for r in rows:
        L.append("| %s | %s | %s | %s |" % (r["metric"], fmt(r["measured"]), fmt(r["target"]), w[r["verdict"]]))
    n = {k: sum(1 for r in rows if r["verdict"] == k) for k in ("pass", "fail", "no_target", "unmeasured")}
    L += ["", "RESULT pass=%d fail=%d no_target=%d unmeasured=%d" % (n["pass"], n["fail"], n["no_target"], n["unmeasured"])]
    return "\n".join(L) + "\n", n


def _compile_mod():
    import importlib.util
    sp = importlib.util.spec_from_file_location("vf_compile", os.path.join(os.path.dirname(os.path.abspath(__file__)), "compile.py"))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


def video_height(video):
    """Frame height of a video by ffprobe, or None."""
    import subprocess
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=height",
                            "-of", "csv=p=0", video], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        return int(p.stdout.strip().splitlines()[0].strip(" ,")) if p.returncode == 0 and p.stdout.strip() else None
    except (OSError, ValueError, IndexError):
        return None


def default_kit():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    own = os.path.join(here, "measure", "scripts", "shorts_kit.py")
    return own if os.path.isfile(own) else os.path.join(os.path.dirname(here), "video-measure", "scripts", "shorts_kit.py")


def spec_measure_cmd(video, out, spec, kit=None, video_h=None, extra=()):
    """shorts_kit.py measure with the caption region, ink and fps of a format spec (compile.py measure_args),
    the region scaled to the video's height (a half-size render), so the caption rows are measured."""
    c = _compile_mod()
    ma = c.measure_args(spec)
    vh = video_h or video_height(video)
    return [sys.executable, "-I", kit or default_kit(), "measure", video, "--out", out] + c.measure_argv(ma, vh) + list(extra)


def main_measure(argv):
    import subprocess
    ap = argparse.ArgumentParser(prog="check.py measure",
                                 description="Measure a video with the caption region of a format spec (scaled to the video).")
    ap.add_argument("video")
    ap.add_argument("--spec", required=True, help="format.json (captions.knobs and meta.canvas give the region)")
    ap.add_argument("--out", required=True, help="measure folder")
    ap.add_argument("--kit", help="shorts_kit.py to use (default: this skill's measure/ copy, else video-measure beside it)")
    ap.add_argument("--label")
    ap.add_argument("--no-sheet", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="print the command only")
    a = ap.parse_args(argv)
    try:
        spec = load_json(a.spec, "spec")
    except CheckError as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    extra = (["--label", a.label] if a.label else []) + (["--no-sheet"] if a.no_sheet else [])
    cmd = spec_measure_cmd(a.video, a.out, spec, a.kit, extra=extra)
    if a.dry_run:
        print(" ".join(cmd))
        return 0
    return subprocess.run(cmd, stdin=subprocess.DEVNULL).returncode


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["measure"]:
        return main_measure(argv[1:])
    ap = argparse.ArgumentParser(description="Score a measurement against a target file.")
    ap.add_argument("measure", help="measure folder or measure.json")
    ap.add_argument("--targets", required=True)
    ap.add_argument("--set", dest="which", default="targets", choices=("targets", "targets_59"),
                    help="which set of a targets-by-fps file to use")
    ap.add_argument("--section", choices=SECTIONS,
                    help="spec shape only: score against rhythm.targets.by_section.<section> (a long format's section)")
    ap.add_argument("--sections-from", help="timeline.json with sections: add rows <kind>:<metric> for each section kind")
    ap.add_argument("--section-measures", help="folder with <kind>-m/measure.json, the measured clip of each section")
    ap.add_argument("--section-spec", help="format spec with rhythm.targets.by_section (default: --targets, if a spec)")
    ap.add_argument("--label")
    ap.add_argument("-o", "--out")
    ap.add_argument("--json", dest="json_out")
    ap.add_argument("--lang", choices=("ko", "en"), default="ko")
    ap.add_argument("--strict", action="store_true", help="exit 1 when any metric fails")
    a = ap.parse_args(argv)
    try:
        mpath = os.path.join(a.measure, "measure.json") if os.path.isdir(a.measure) else a.measure
        measure = load_json(mpath, "measurement")
        tdata = load_json(a.targets, "targets")
        if not isinstance(measure, dict) or not isinstance(tdata, dict):
            raise CheckError("measurement and targets must be JSON objects")
        kind = kind_of(tdata)
        targets, tset = targets_for(tdata, kind, a.which, a.section)
        extra = []
        if a.sections_from or a.section_measures:
            if not (a.sections_from and a.section_measures):
                raise CheckError("--sections-from and --section-measures go together")
            sspec = load_json(a.section_spec, "section spec") if a.section_spec else tdata
            extra = section_rows(sspec, load_json(a.sections_from, "timeline"), a.section_measures)
    except CheckError as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    folder = os.path.basename(os.path.dirname(os.path.abspath(mpath)))
    m = measure.get("measurer")
    head = {"label": a.label or folder, "measure_folder": folder, "target_file": os.path.basename(a.targets),
            "target_set": tset, "measurer": ("%s %s" % (m.get("name", ""), m.get("version", ""))).strip() if isinstance(m, dict) else None}
    rows = score(measure, targets) + extra
    text, n = render(rows, head, a.lang)
    try:
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text)
        if a.json_out:
            with open(a.json_out, "w", encoding="utf-8") as f:
                json.dump({**head, "rows": rows, "result": n}, f, ensure_ascii=False, indent=1)
    except OSError as e:
        sys.stderr.write("error: cannot write output: %s\n" % e)
        return 2
    sys.stdout.write(text)
    return 1 if (a.strict and n["fail"]) else 0


if __name__ == "__main__":
    sys.exit(main())
