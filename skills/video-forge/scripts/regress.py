#!/usr/bin/env python3
"""Regression verdict: is a new scorecard no worse than the baseline scorecard (design section 12).

  python3 -I regress.py <baseline scorecard.json> <new scorecard.json> [--tol 0.10] [-o out.md] [--json out.json]

Both files are check.py --json scorecards. They must name the same target file and target set (else exit 2).
The new card passes when
  1. it has no more rows outside their range than the baseline (fail + caution of a three-level card), and
  2. every row the baseline measured (same metric name) is, in the new card, either a pass or within
     tol x |baseline value| of the baseline value (a baseline of 0 needs exactly 0). Rows without a target are held
     to the same +-tol. A measured baseline row that is unmeasured or missing in the new card is bad.
Rows only the new card has are listed and only count through rule 1.
With --profile <video-measure profile.json> a row without a target whose metric has a one-sided defect limit in the
profile (LIMITS below, e.g. true_peak_dbtp <= universal.true_peak_max.value) is judged by that limit instead of +-tol:
a new value inside the limit passes ("within limit"); when the new value is outside, it passes only if the baseline
was outside too and the new value is not worse ("outside limit, not worse"). Rows with a target keep rule 2.
One line per row:  metric | baseline | new | target | change % | verdict, then
  REGRESS PASS|FAIL fail_base=N fail_new=M rows_bad=K
Exit 0 pass, 1 fail, 2 when an input cannot be read or the two cards were scored against different targets.
Standard library only.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import json
import os
import sys

EPS = 1e-9
WORDS = {"in_range": "범위 안", "within": "±%g%% 안", "bad": "미통과", "base_unmeasured": "기준에 잰 값 없음",
         "new_only": "새 표에만", "within_limit": "한계 안", "not_worse": "한계 밖, 나빠지지 않음"}
# scorecard metric -> (profile universal key, side): the profile's one-sided defect limits
LIMITS = {"true_peak_dbtp": ("true_peak_max", "max")}


class RegressError(Exception):
    pass


def is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except OSError as e:
        raise RegressError("cannot read %s: %s" % (path, e.strerror or e))
    except ValueError as e:
        raise RegressError("cannot parse %s: %s" % (path, e))
    if not isinstance(d, dict) or not isinstance(d.get("rows"), list) or not all(
            isinstance(r, dict) and isinstance(r.get("metric"), str) for r in d["rows"]):
        raise RegressError("%s: expected a check.py --json scorecard (an object with a rows list)" % path)
    return d


def load_limits(path):
    """{metric: {"max"|"min": value, "from": profile key}} from a video-measure profile."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except OSError as e:
        raise RegressError("cannot read profile %s: %s" % (path, e.strerror or e))
    except ValueError as e:
        raise RegressError("cannot parse profile %s: %s" % (path, e))
    uni = d.get("universal") if isinstance(d, dict) else None
    if not isinstance(uni, dict):
        raise RegressError("%s: expected a video-measure profile (an object with a universal object)" % path)
    out = {}
    for metric, (key, side) in LIMITS.items():
        v = uni.get(key)
        v = v.get("value") if isinstance(v, dict) else None
        if is_num(v):
            out[metric] = {side: v, "from": key}
    return out


def limit_verdict(lim, bv, nv):
    def inside(v):
        return v <= lim["max"] + EPS if "max" in lim else v >= lim["min"] - EPS
    if inside(nv):
        return "within_limit"
    if not inside(bv) and (nv <= bv + EPS if "max" in lim else nv >= bv - EPS):
        return "not_worse"
    return "bad"


def fails(card):
    """Rows outside their range: fail, and caution of the three-level reading (outside the range, inside the
    prediction interval). The verdict here stays range-or-+-tol."""
    return sum(1 for r in card["rows"] if r.get("verdict") in ("fail", "caution"))


def fmt(v):
    if v is None:
        return "-"
    if isinstance(v, list):
        return "%s ~ %s" % (fmt(v[0]), fmt(v[1]))
    if isinstance(v, int):
        return "%d" % v
    return ("%.3f" % v).rstrip("0").rstrip(".")


def compare(base, new, tol, limits=None):
    """Returns (rows, summary). Raises RegressError when the cards use different targets."""
    limits = limits or {}
    for key in ("target_file", "target_set"):
        b, n = base.get(key), new.get(key)
        if key == "target_file":
            b, n = os.path.basename(b or ""), os.path.basename(n or "")
        if b != n:
            raise RegressError("the cards were scored against different targets: %s %r vs %r" % (key, b, n))
    new_rows = {r["metric"]: r for r in new["rows"]}
    rows, seen = [], set()
    for br in base["rows"]:
        m = br["metric"]
        seen.add(m)
        nr = new_rows.get(m)
        bv = br.get("measured") if is_num(br.get("measured")) else None
        nv = nr.get("measured") if nr is not None and is_num(nr.get("measured")) else None
        target = (nr or br).get("target")
        change = None if bv is None or nv is None or bv == 0 else (nv - bv) / abs(bv) * 100
        lim = limits.get(m) if target is None else None
        if bv is None:
            verdict = "base_unmeasured"
        elif nv is None:
            verdict = "bad"
        elif nr.get("verdict") == "pass":
            verdict = "in_range"
        elif lim is not None:
            verdict = limit_verdict(lim, bv, nv)
        elif (bv == 0 and abs(nv) <= EPS) or (bv != 0 and abs(nv - bv) <= tol * abs(bv) + EPS):
            verdict = "within"
        else:
            verdict = "bad"
        row = {"metric": m, "base": bv, "new": nv, "target": target, "change_pct": change, "verdict": verdict}
        if lim is not None:
            row["limit"] = lim
        rows.append(row)
    for nr in new["rows"]:
        if nr["metric"] not in seen:
            nv = nr.get("measured") if is_num(nr.get("measured")) else None
            rows.append({"metric": nr["metric"], "base": None, "new": nv, "target": nr.get("target"),
                         "change_pct": None, "verdict": "new_only"})
    fb, fn = fails(base), fails(new)
    bad = sum(1 for r in rows if r["verdict"] == "bad")
    ok = fn <= fb and bad == 0
    return rows, {"pass": ok, "fail_base": fb, "fail_new": fn, "rows_bad": bad, "tol": tol}


def render(rows, s, base_path, new_path, target_file, target_set, profile=None):
    w = dict(WORDS, within=WORDS["within"] % (s["tol"] * 100))
    L = ["# 되돌이 판정", "", "- 기준: %s" % os.path.basename(base_path), "- 새 표: %s" % os.path.basename(new_path),
         "- 목표 파일: %s (%s)" % (target_file, target_set), "- 허용 폭: 기준 값의 ±%g%%" % (s["tol"] * 100)]
    if profile:
        L.append("- 한쪽 한계: 프로필 %s (목표가 없는 줄만)" % profile)
    L += ["", "| 지표 | 기준 값 | 새 값 | 목표 | 차이% | 판정 |", "|---|---|---|---|---|---|"]
    for r in rows:
        ch = "-" if r["change_pct"] is None else "%+.1f" % r["change_pct"]
        lim = r.get("limit")
        tgt = fmt(r["target"]) if lim is None else ("≤ %s" % fmt(lim["max"]) if "max" in lim else "≥ %s" % fmt(lim["min"]))
        L.append("| %s | %s | %s | %s | %s | %s |" % (r["metric"], fmt(r["base"]), fmt(r["new"]), tgt, ch,
                                                     w[r["verdict"]]))
    L += ["", "REGRESS %s fail_base=%d fail_new=%d rows_bad=%d" % ("PASS" if s["pass"] else "FAIL", s["fail_base"],
                                                                 s["fail_new"], s["rows_bad"])]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Is a new scorecard no worse than the baseline scorecard?")
    ap.add_argument("base", help="baseline scorecard (check.py --json)")
    ap.add_argument("new", help="new scorecard (check.py --json)")
    ap.add_argument("--tol", type=float, default=0.10, help="allowed change as a share of the baseline value (0.10)")
    ap.add_argument("--profile", help="video-measure profile json: its one-sided defect limits judge rows without a target")
    ap.add_argument("-o", "--out")
    ap.add_argument("--json", dest="json_out")
    a = ap.parse_args(argv)
    if not a.tol >= 0:
        print("--tol must be 0 or more", file=sys.stderr)
        return 2
    try:
        base, new = load(a.base), load(a.new)
        limits = load_limits(a.profile) if a.profile else {}
        rows, s = compare(base, new, a.tol, limits)
    except RegressError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    tfile = os.path.basename(base.get("target_file") or "")
    pname = os.path.basename(a.profile) if a.profile else None
    if pname:
        s["profile"] = pname
    text = render(rows, s, a.base, a.new, tfile, base.get("target_set"), pname)
    try:
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text)
        if a.json_out:
            with open(a.json_out, "w", encoding="utf-8") as f:
                json.dump(dict(s, target_file=tfile, target_set=base.get("target_set"), rows=rows), f,
                          ensure_ascii=False, indent=1)
    except OSError as e:
        print("error: cannot write output: %s" % e, file=sys.stderr)
        return 2
    sys.stdout.write(text)
    return 0 if s["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
