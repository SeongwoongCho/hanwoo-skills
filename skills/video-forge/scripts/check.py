#!/usr/bin/env python3
"""Target scorecard: a measurement against a target file, one row per metric.

  python3 -I check.py <measure folder | measure.json> --targets FILE [--set targets|targets_59] [--label NAME]
                      [--section intro|chapter|outro]
                      [--sections-from timeline.json --section-measures DIR [--section-spec format.json]]
                      [--sections-missing --section-spec format.json] [--profile PROFILE.json] [--note TEXT ...]
                      [-o out.md] [--json out.json] [--lang ko|en] [--strict]

Three target-file shapes are recognised:
  numbers  the reference numbers file (rhythm / captions / hook_first_3s / ending / audio / length_s)
  fps      a flat {"targets": {metric: [min, max]}} file (and "targets_59" next to it; pick with --set)
  spec     a format spec (rhythm.targets, captions.targets, audio.targets); with --section the rhythm targets
           come from rhythm.targets.by_section.<section> (measure the excerpt of that section). Voice targets are
           not scored here.
--sections-from adds rows <kind>:<metric> to the same scorecard (and RESULT): each section kind of the timeline,
measured as a clip in DIR/<kind>-m/measure.json, against rhythm.targets.by_section.<kind> of the spec.
--sections-missing (a long format whose sections were not measured) adds the rows of every section kind of the
--section-spec with no measured value (unmeasured: a target row left unmeasured fails in gate.py g2 and validate.py).
--profile (a measurer profile with universal.true_peak_max) adds the row true_peak_dbtp:profile_max (marked
"defect": true) when the target's upper end is above the profile's ceiling: the stricter ceiling judges the measured
peak, and the header says "profile limit is stricter". --note adds a header line.
A target is a [min, max] range or one number (equal passes). Verdicts: pass / caution / fail / no target / unmeasured.
Three-level reading: a range target with reference samples (spec <dim>.samples.<name>, rhythm.samples.by_section.<kind>
.<name>; a targets-by-fps file's "samples": {metric: {ref: value}}) whose min and max are the range (1e-6) is read
pass (in range) / caution (outside, inside the 95% prediction interval m +- t(.975, n-1) s sqrt(1 + 1/n)) / fail
(outside the interval) when there are 3 samples or more; with 1-2 samples outside is caution and the header says so.
Other targets read pass / fail. allowed = the most rows a real reference fails when it is left out and scored against
the others (n < 3: 0). The header gives both counts. The last line is
  RESULT pass=N caution=C fail=M allowed=A no_target=K unmeasured=J
Exit 0 (1 with --strict when something failed; 2 when an input cannot be read).

  python3 -I check.py measure <video> --spec format.json --out DIR [--kit shorts_kit.py] [--label L] [--no-sheet] [--dry-run]
measures a video with the caption region of the spec (compile.py measure_args: caption_roi, ink, fps), the region
scaled to the video height (a half-size render), so caption_changes_per_sec and caption_hold_median_s are measured.
A video whose height ffprobe cannot read (and no --video-h): exit 2, not a measurement of the wrong region.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import json
import math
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
    "ko": {"pass": "통과", "caution": "주의", "fail": "미달", "pi": "예측 구간", "no_target": "목표 없음", "unmeasured": "잰 값 없음",
           "title": "검수표", "folder": "측정 폴더", "tfile": "목표 파일", "tset": "목표 집합", "measurer": "측정기",
           "cols": ("항목", "잰 값", "목표", "판정")},
    "en": {"pass": "pass", "caution": "caution", "fail": "fail", "pi": "prediction interval", "no_target": "no target", "unmeasured": "unmeasured",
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


# t(0.975, df) of Student's t: df 1..30, then 31-40, 41-60, 61-120, above
T975 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
        11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
        21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060, 26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042}
SAMPLE_EPS = 1e-6


def t975(df):
    if df < 1:
        raise ValueError("t(0.975, %r): needs 1 degree of freedom or more" % df)
    if df <= 30:
        return T975[df]
    return 2.021 if df <= 40 else 2.000 if df <= 60 else 1.980 if df <= 120 else 1.960


def pred_interval(vals):
    """95% prediction interval for one new value of the samples' distribution: (lo, hi, half width).
    m +- t(.975, n-1) * s * sqrt(1 + 1/n), s with n-1. Needs 2 values or more."""
    n = len(vals)
    m = sum(vals) / n
    s = math.sqrt(sum((v - m) ** 2 for v in vals) / (n - 1))
    h = t975(n - 1) * s * math.sqrt(1 + 1.0 / n)
    return m - h, m + h, h


def usable_samples(target, samples):
    """The sample values when they can be used for the three-level reading: the target is a [min, max] range and the
    samples' min and max are that range (1e-6). Else None (a target a person chose or gave: two levels)."""
    if not isinstance(target, list) or not isinstance(samples, dict):
        return None
    vals = [v for v in samples.values() if is_num(v)]
    if not vals or abs(min(vals) - target[0]) > SAMPLE_EPS or abs(max(vals) - target[1]) > SAMPLE_EPS:
        return None
    return vals


def level(value, lo, hi, vals, min_n=3):
    """pass in [lo, hi]; else (min_n samples or more) caution inside the prediction interval, fail outside it;
    with fewer samples outside is caution. The leave-one-out uses min_n 2 (n-1 others, n-2 degrees of freedom)."""
    eps = 1e-9
    if lo - eps <= value <= hi + eps:
        return "pass"
    if len(vals) < min_n:
        return "caution"
    plo, phi, _ = pred_interval(vals)
    return "caution" if plo - eps <= value <= phi + eps else "fail"


def judge3(value, target, samples):
    """A row's verdict and, for a row with usable samples, extra fields (samples_n, pi)."""
    vals = usable_samples(target, samples)
    if vals is None or value is None:
        return judge(value, target), ({"samples_n": len(vals)} if vals else {})
    extra = {"samples_n": len(vals)}
    if len(vals) >= 3:
        plo, phi, h = pred_interval(vals)
        extra["pi"] = [round(plo, 6), round(phi, 6)]
        extra["pi_half"] = round(h, 6)
    return level(value, target[0], target[1], vals), extra


def loo(rows):
    """Leave one out over the rows with usable samples (3 or more): each reference against the others' range and
    prediction interval (n-2 degrees of freedom). {"refs", "per_ref": {ref: {out, fail}}, "out": [lo, hi],
    "fail": [lo, hi], "allowed"} (allowed = most fails of one reference; 0 when no row has 3 samples)."""
    per = {}
    for r in rows:
        smp = r.get("samples")
        vals = usable_samples(r.get("target"), smp)
        if vals is None or len(vals) < 3:
            continue
        items = [(k, v) for k, v in smp.items() if is_num(v)]
        for i, (ref, v) in enumerate(items):
            others = [x for j, (_, x) in enumerate(items) if j != i]
            lv = level(v, min(others), max(others), others, min_n=2)
            c = per.setdefault(ref, {"out": 0, "fail": 0})
            c["out"] += lv != "pass"
            c["fail"] += lv == "fail"
    if not per:
        return {"refs": 0, "per_ref": {}, "out": [0, 0], "fail": [0, 0], "allowed": 0}
    outs = [c["out"] for c in per.values()]
    fs = [c["fail"] for c in per.values()]
    return {"refs": len(per), "per_ref": per, "out": [min(outs), max(outs)], "fail": [min(fs), max(fs)],
            "allowed": max(fs)}


def fmt(v):
    if v is None:
        return "-"
    if isinstance(v, str):
        return v
    if isinstance(v, list):
        return "%s ~ %s" % (fmt(v[0]), fmt(v[1]))
    if isinstance(v, int):
        return "%d" % v
    return ("%.3f" % v).rstrip("0").rstrip(".")


def make_row(metric, v, target, samples=None):
    verdict, extra = judge3(v, target, samples)
    row = {"metric": metric, "measured": v, "target": target, "verdict": verdict}
    if extra:
        row["samples"] = {k: x for k, x in samples.items() if is_num(x)}
        row.update(extra)
    return row


def score(measure, targets, samples=None):
    """One row per metric. samples: {metric key: {ref: value}} (three-level reading where usable)."""
    samples = samples or {}
    rows = []
    for key, path, _, _ in METRICS:
        v = path(measure) if callable(path) else get(measure, path)
        v = v if is_num(v) else None
        rows.append(make_row(key, v, targets[key], samples.get(key)))
    return rows


def samples_for(t, kind, which, section=None):
    """{metric key: {ref: value}} of a target file: a spec's <dim>.samples.<name> (rhythm from
    rhythm.samples.by_section.<section> with section), a targets-by-fps file's "samples" (set "targets" only).
    The numbers shape has none."""
    out = {}
    if kind == "fps":
        smp = t.get("samples") if which == "targets" else None
        if isinstance(smp, dict):
            out = {k: v for k, v in smp.items() if isinstance(v, dict)}
        return out
    if kind != "spec":
        return out
    for key, _, _, skey in METRICS:
        if section is not None and skey[0] == "rhythm":
            v = get(t, "rhythm.samples.by_section.%s.%s" % (section, skey[1]))
        else:
            v = get(t, "%s.samples.%s" % skey)
        if isinstance(v, dict):
            out[key] = v
    return out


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
        smp = samples_for(spec, "spec", "targets", k)
        for key, path in names:
            v = path(m) if callable(path) else get(m, path)
            v = v if is_num(v) else None
            rows.append(make_row("%s:%s" % (k, key), v, targets[key], smp.get(key)))
    return rows


def missing_section_rows(spec):
    """Rows <kind>:<metric> for every section kind of rhythm.targets.by_section, with no measured value: the
    sections of a long format were not measured (unmeasured rows with a target fail in g2 and validate)."""
    if kind_of(spec) != "spec":
        raise CheckError("--sections-missing needs a format spec (--section-spec, or a spec as --targets)")
    by = get(spec, "rhythm.targets.by_section")
    rows = []
    for k in SECTIONS:
        sect = by.get(k) if isinstance(by, dict) else None
        if not isinstance(sect, dict):
            continue
        smp = samples_for(spec, "spec", "targets", k)
        for key, _, _, skey in METRICS:
            t = as_target(sect.get(skey[1])) if skey and skey[0] == "rhythm" else None
            if t is not None:
                rows.append(make_row("%s:%s" % (k, key), None, t, smp.get(key)))
    return rows


def profile_peak(profile, rows, lang):
    """(extra rows, header notes) from a measurer profile's universal.true_peak_max: when the true_peak_dbtp target
    reaches above that ceiling, the row true_peak_dbtp:profile_max judges the measured peak against the ceiling
    (marked defect: gate.py g2 counts the profile's defects from the measurer's own score, not twice)."""
    tpm = ((profile.get("universal") or {}).get("true_peak_max") or {}) if isinstance(profile, dict) else {}
    cap = tpm.get("value") if isinstance(tpm, dict) else None
    row = next((r for r in rows if r["metric"] == "true_peak_dbtp"), None)
    if not is_num(cap) or row is None or row["target"] is None:
        return [], []
    upper = row["target"][1] if isinstance(row["target"], list) else row["target"]
    if upper <= cap:
        return [], []
    v = row["measured"]
    note = ("profile limit is stricter: true_peak_max %s dBTP of profile %s is below the target's upper end %s; "
            "the row true_peak_dbtp:profile_max judges the peak" % (fmt(cap), profile.get("profile", "?"), fmt(upper)))
    if lang == "ko":
        note = ("profile limit is stricter — 프로필 %s의 최대 피크 한도 %s dBTP가 목표 위쪽 끝 %s보다 엄격하다. "
                "true_peak_dbtp:profile_max 줄이 그 한도로 판정한다" % (profile.get("profile", "?"), fmt(cap), fmt(upper)))
    return [{"metric": "true_peak_dbtp:profile_max", "measured": v, "target": "<= %s" % fmt(cap),
             "verdict": "unmeasured" if v is None else ("pass" if v <= cap + 1e-9 else "fail"), "defect": True}], [note]


def counts(rows):
    """Verdict counts, allowed and the leave-one-out summary of a scorecard's rows."""
    n = {k: sum(1 for r in rows if r["verdict"] == k) for k in ("pass", "caution", "fail", "no_target", "unmeasured")}
    lo = loo(rows)
    n["allowed"] = lo["allowed"]
    return n, lo


def sample_lines(rows, n, lo, lang):
    """The header lines of the three-level reading (none when no row has usable samples)."""
    sampled = [r for r in rows if r.get("samples_n")]
    if not sampled:
        return []
    refs = len({k for r in sampled for k in r["samples"]})
    out = n["caution"] + n["fail"]
    if lang == "ko":
        L = ["레퍼런스 %d편 · 범위 밖 %d줄(주의 %d + 미달 %d) · 허용 미달 %d줄" % (refs, out, n["caution"], n["fail"],
                                                                   n["allowed"]),
             "한 편 빼기: 진짜 레퍼런스도 범위 밖 %d~%d줄, 미달 %d~%d줄" % tuple(lo["out"] + lo["fail"])]
    else:
        L = ["references %d · outside the range %d rows (caution %d + fail %d) · allowed fails %d rows" % (
                 refs, out, n["caution"], n["fail"], n["allowed"]),
             "leave one out: real references are also outside the range on %d~%d rows, fail on %d~%d rows"
             % tuple(lo["out"] + lo["fail"])]
    if any(r["samples_n"] < 3 for r in sampled):
        L.append("레퍼런스가 3편보다 적어 흩어짐을 알 수 없다: 그 줄의 범위 밖은 주의로 적었다" if lang == "ko" else
                 "fewer than 3 references: their spread is unknown, so outside the range is a caution on those rows")
    return L


def render(rows, head, lang):
    w = WORDS[lang]
    n, lo = counts(rows)
    L = ["# %s: %s" % (w["title"], head["label"]), "",
         "- %s: %s" % (w["folder"], head["measure_folder"]),
         "- %s: %s" % (w["tfile"], head["target_file"]),
         "- %s: %s" % (w["tset"], head["target_set"])]
    if head.get("measurer"):
        L.append("- %s: %s" % (w["measurer"], head["measurer"]))
    for x in head.get("notes") or []:
        L.append("- %s: %s" % ("알림" if lang == "ko" else "note", x))
    L += ["- %s" % x for x in sample_lines(rows, n, lo, lang)]
    c = w["cols"]
    L += ["", "| %s | %s | %s | %s |" % c, "|---|---|---|---|"]
    for r in rows:
        v = w[r["verdict"]]
        if r["verdict"] in ("caution", "fail") and r.get("pi"):
            v += " (%s %s)" % (w["pi"], fmt(r["pi"]))
        L.append("| %s | %s | %s | %s |" % (r["metric"], fmt(r["measured"]), fmt(r["target"]), v))
    L += ["", "RESULT pass=%d caution=%d fail=%d allowed=%d no_target=%d unmeasured=%d" % (
        n["pass"], n["caution"], n["fail"], n["allowed"], n["no_target"], n["unmeasured"])]
    return "\n".join(L) + "\n", n, lo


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
    ap.add_argument("--video-h", type=int, help="video height in pixels (default: read with ffprobe; unreadable: exit 2)")
    a = ap.parse_args(argv)
    try:
        spec = load_json(a.spec, "spec")
    except CheckError as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    extra = (["--label", a.label] if a.label else []) + (["--no-sheet"] if a.no_sheet else [])
    try:
        cmd = spec_measure_cmd(a.video, a.out, spec, a.kit, video_h=a.video_h, extra=extra)
    except ValueError as e:
        sys.stderr.write("error: %s: %s (give --video-h)\n" % (a.video, e))
        return 2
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
    ap.add_argument("--sections-missing", action="store_true",
                    help="the sections were not measured: add every section row of --section-spec as unmeasured")
    ap.add_argument("--profile", help="measurer profile json: a true peak ceiling stricter than the target is a row too")
    ap.add_argument("--note", action="append", default=[], help="a header line (repeatable)")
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
        samples = samples_for(tdata, kind, a.which, a.section)
        extra = []
        if a.sections_from or a.section_measures:
            if not (a.sections_from and a.section_measures):
                raise CheckError("--sections-from and --section-measures go together")
            if a.sections_missing:
                raise CheckError("--sections-missing does not go with --sections-from / --section-measures")
            sspec = load_json(a.section_spec, "section spec") if a.section_spec else tdata
            extra = section_rows(sspec, load_json(a.sections_from, "timeline"), a.section_measures)
        elif a.sections_missing:
            extra = missing_section_rows(load_json(a.section_spec, "section spec") if a.section_spec else tdata)
        prof = load_json(a.profile, "profile") if a.profile else None
    except CheckError as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    folder = os.path.basename(os.path.dirname(os.path.abspath(mpath)))
    m = measure.get("measurer")
    head = {"label": a.label or folder, "measure_folder": folder, "target_file": os.path.basename(a.targets),
            "target_set": tset, "measurer": ("%s %s" % (m.get("name", ""), m.get("version", ""))).strip() if isinstance(m, dict) else None,
            "notes": list(a.note)}
    rows = score(measure, targets, samples)
    if prof is not None:
        prow, pnotes = profile_peak(prof, rows, a.lang)
        rows += prow
        head["notes"] += pnotes
    if a.sections_missing:
        head["notes"].append("구간을 재지 않았다: check.py measure-sections로 재면 구간 줄이 채점된다" if a.lang == "ko" else
                             "the sections were not measured: run check.py measure-sections to score the section rows")
    rows += extra
    text, n, lo = render(rows, head, a.lang)
    try:
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text)
        if a.json_out:
            with open(a.json_out, "w", encoding="utf-8") as f:
                json.dump({**head, "rows": rows, "result": n, "allowed": n["allowed"], "loo": lo}, f, ensure_ascii=False, indent=1)
    except OSError as e:
        sys.stderr.write("error: cannot write output: %s\n" % e)
        return 2
    sys.stdout.write(text)
    return 1 if (a.strict and n["fail"]) else 0


if __name__ == "__main__":
    sys.exit(main())
