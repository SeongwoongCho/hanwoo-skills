#!/usr/bin/env python3
"""check_expected — compare values inside measurement JSON files against a table of expected values.

  python3 -I tools/check_expected.py EXPECTED.json [--base DIR] [--md OUT.md] [--json]

EXPECTED.json:
  {"_about": "...",
   "checks": [
     {"name": "cuts/min", "file": "m/measure.json", "path": "scan.cuts_per_min", "expect": 2.8, "tol_abs": 0.05},
     {"name": "f0",       "file": "voice.json",     "path": "f0.median_hz",      "expect": 190, "tol_rel": 0.05},
     {"name": "sentences","file": "structure.json", "path": "summary.sentences", "range": [8, 11], "tol_abs": 1},
     {"name": "chip x",   "file": "zones.json",     "path": "fixed[0].x",        "expect": 179, "tol_abs": 6}]}

- path: keys joined with dots, [i] picks a list item. A key that itself contains dots (share_le_0.3s) is found too.
- expect (number): passes when |value - expect| <= max(tol_abs, tol_rel * |expect|). Without tolerances it must be equal.
- expect (anything else): must be equal.
- range [lo, hi]: passes when lo - tol_abs <= value <= hi + tol_abs.
- file is relative to --base (default: the current folder). A missing file or path fails that line ("missing").
Exit code 0 when every line passes, 1 when any line fails, 2 when the table itself cannot be used.
Standard library only.
"""
import argparse
import json
import math
import os
import re
import sys

_TOKEN = re.compile(r"^(.*?)((?:\[\d+\])*)$")


def die(msg):
    print("error: " + msg, file=sys.stderr)
    sys.exit(2)


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def lookup(obj, path):
    """Return (found, value) for a dotted path with optional [i] indexes."""
    parts = path.split(".") if path else []

    def walk(node, i):
        if i == len(parts):
            return True, node
        for j in range(len(parts), i, -1):
            m = _TOKEN.match(".".join(parts[i:j]))
            key, idx = m.group(1), [int(n) for n in re.findall(r"\[(\d+)\]", m.group(2))]
            if key:
                if not isinstance(node, dict) or key not in node:
                    continue
                cur = node[key]
            elif idx:
                cur = node
            else:
                continue
            ok = True
            for n in idx:
                if isinstance(cur, list) and n < len(cur):
                    cur = cur[n]
                else:
                    ok = False
                    break
            if ok:
                found, val = walk(cur, j)
                if found:
                    return True, val
        return False, None

    return walk(obj, 0)


def judge(check, value):
    """Return (passed, expectation text, tolerance text)."""
    tol_abs, tol_rel = check.get("tol_abs"), check.get("tol_rel")
    tol_txt = ", ".join(t for t in ("±%g" % tol_abs if tol_abs is not None else "",
                                    "±%g%%" % (tol_rel * 100) if tol_rel is not None else "") if t) or "exact"
    if "range" in check:
        lo, hi = check["range"]
        slack = tol_abs or 0.0
        return is_num(value) and lo - slack <= value <= hi + slack, "%g..%g" % (lo, hi), tol_txt
    exp = check["expect"]
    if is_num(exp) and is_num(value):
        if tol_abs is None and tol_rel is None:
            return value == exp, "%g" % exp, tol_txt
        allowed = max(tol_abs or 0.0, (tol_rel or 0.0) * abs(exp))
        return abs(value - exp) <= allowed + 1e-12, "%g" % exp, tol_txt
    return value == exp and type(value) == type(exp), json.dumps(exp, ensure_ascii=False), "exact"


def load_table(path):
    try:
        with open(path, encoding="utf-8") as f:
            table = json.load(f)
    except OSError as e:
        die("cannot read %s (%s)" % (path, e.strerror))
    except ValueError as e:
        die("%s is not valid JSON (%s)" % (path, e))
    checks = table.get("checks") if isinstance(table, dict) else None
    if not isinstance(checks, list) or not checks:
        die('%s needs a non-empty "checks" list' % path)
    for i, c in enumerate(checks):
        where = "checks[%d]" % i
        if not isinstance(c, dict) or not all(isinstance(c.get(k), str) and c.get(k) for k in ("name", "file", "path")):
            die('%s needs "name", "file" and "path"' % where)
        if ("expect" in c) == ("range" in c):
            die('%s needs exactly one of "expect" or "range"' % where)
        if "range" in c:
            r = c["range"]
            if not (isinstance(r, list) and len(r) == 2 and all(is_num(v) and math.isfinite(v) for v in r)):
                die('%s: "range" must be [lo, hi] with finite numbers' % where)
            if r[0] > r[1]:
                die('%s: "range" needs lo <= hi' % where)
            if c.get("tol_rel") is not None:
                die('%s: "range" only takes tol_abs, not tol_rel' % where)
        for k in ("tol_abs", "tol_rel"):
            if c.get(k) is not None and not (is_num(c[k]) and math.isfinite(c[k]) and c[k] >= 0):
                die("%s: %s must be a finite number >= 0" % (where, k))
    return table


def run_checks(table, base):
    cache, rows = {}, []
    for c in table["checks"]:
        row = {"name": c["name"], "file": c["file"], "path": c["path"], "value": None, "status": "FAIL", "reason": ""}
        for k in ("expect", "range", "tol_abs", "tol_rel"):
            if k in c:
                row[k] = c[k]
        full = os.path.join(base, c["file"])
        if full not in cache:
            try:
                with open(full, encoding="utf-8") as f:
                    cache[full] = ("ok", json.load(f))
            except OSError:
                cache[full] = ("missing file", None)
            except ValueError:
                cache[full] = ("unreadable JSON", None)
        state, data = cache[full]
        ok = state == "ok"
        found, value = lookup(data, c["path"]) if ok else (False, None)
        null_value = found and value is None and ("range" in c or c["expect"] is not None)
        passed, exp_txt, tol_txt = judge(c, value) if found else (False, *judge(c, None)[1:])
        row["expect_text"], row["tolerance_text"] = exp_txt, tol_txt
        if not ok:
            row["reason"] = state
        elif null_value:
            row["reason"] = "value is null"
        elif not found:
            row["reason"] = "missing path"
        else:
            row["value"] = value
            row["status"] = "PASS" if passed else "FAIL"
        rows.append(row)
    return rows


def show(v):
    return "missing" if v is None else json.dumps(v, ensure_ascii=False) if not is_num(v) else "%g" % v


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("expected", help="table of expected values (JSON)")
    ap.add_argument("--base", default=".", help='folder the "file" entries are relative to (default: current folder)')
    ap.add_argument("--md", help="also write the result as a markdown table")
    ap.add_argument("--json", action="store_true", help="print the result as JSON instead of text lines")
    a = ap.parse_args()
    table = load_table(a.expected)
    rows = run_checks(table, a.base)
    failed = sum(1 for r in rows if r["status"] == "FAIL")
    result = {"about": table.get("_about"), "base": a.base, "checks": rows,
              "passed": len(rows) - failed, "failed": failed}
    if a.md:
        lines = ["| check | value | expected | tolerance | result |", "| --- | --- | --- | --- | --- |"]
        for r in rows:
            val = r["reason"] or show(r["value"])
            lines.append("| %s | %s | %s | %s | %s |" % (r["name"], val, r["expect_text"], r["tolerance_text"], r["status"]))
        lines += ["", "%d passed, %d failed" % (result["passed"], failed)]
        try:
            with open(a.md, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        except OSError as e:
            die("cannot write %s (%s)" % (a.md, e.strerror))
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        for r in rows:
            val = r["reason"] or show(r["value"])
            print("%s  %-28s value %s  expected %s  (%s)" % (r["status"], r["name"], val, r["expect_text"], r["tolerance_text"]))
        print("%d passed, %d failed" % (result["passed"], failed))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
