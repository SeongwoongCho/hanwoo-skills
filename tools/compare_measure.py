#!/usr/bin/env python3
"""compare_measure — check that a re-measurement kept every value of an earlier measure.json.

  python3 -I tools/compare_measure.py OLD NEW [--allow-new] [--ignore KEY[,KEY...]]

OLD and NEW are measure.json files, or folders that contain one. Every key of OLD must exist in NEW with an
equal value (dicts key by key, lists item by item, numbers exactly).
  --allow-new   keys that exist only in NEW are not a difference
  --ignore      dotted paths to skip together with everything below them, e.g. probe.file,probe.md5
Each difference is printed with its path. Exit code 0 = same, 1 = different, 2 = an input cannot be read.
Standard library only.
"""
import argparse
import json
import math
import os
import sys


def die(msg):
    print("error: " + msg, file=sys.stderr)
    sys.exit(2)


def load(p):
    if os.path.isdir(p):
        p = os.path.join(p, "measure.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except OSError as e:
        die("cannot read %s (%s)" % (p, e.strerror))
    except ValueError as e:
        die("%s is not valid JSON (%s)" % (p, e))


def ignored(path, ignore):
    return any(path == k or path.startswith(k + ".") or path.startswith(k + "[") for k in ignore)


def short(v):
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= 80 else s[:77] + "..."


def diff(old, new, path, allow_new, ignore, out):
    if ignored(path, ignore):
        return
    if isinstance(old, dict) and isinstance(new, dict):
        for k in old:
            sub = path + "." + k if path else k
            if ignored(sub, ignore):
                continue
            if k not in new:
                out.append("%s: missing in NEW (was %s)" % (sub, short(old[k])))
            else:
                diff(old[k], new[k], sub, allow_new, ignore, out)
        if not allow_new:
            for k in new:
                sub = path + "." + k if path else k
                if k not in old and not ignored(sub, ignore):
                    out.append("%s: only in NEW (%s)" % (sub, short(new[k])))
    elif isinstance(old, list) and isinstance(new, list):
        if len(old) != len(new):
            out.append("%s: list length %d -> %d" % (path, len(old), len(new)))
        for i, (a, b) in enumerate(zip(old, new)):
            diff(a, b, "%s[%d]" % (path, i), allow_new, ignore, out)
    else:
        same_kind = isinstance(old, bool) == isinstance(new, bool)
        both_nan = isinstance(old, float) and isinstance(new, float) and math.isnan(old) and math.isnan(new)
        if not (same_kind and (old == new or both_nan)):
            out.append("%s: %s -> %s" % (path, short(old), short(new)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("--allow-new", action="store_true", help="keys that exist only in NEW are fine")
    ap.add_argument("--ignore", default="", help="comma-separated dotted paths to skip")
    a = ap.parse_args()
    ignore = [k.strip() for k in a.ignore.split(",") if k.strip()]
    out = []
    diff(load(a.old), load(a.new), "", a.allow_new, ignore, out)
    if out:
        for line in out:
            print(line)
        print("%d difference(s)" % len(out))
        sys.exit(1)
    print("same" + (" (new keys allowed)" if a.allow_new else ""))


if __name__ == "__main__":
    main()
