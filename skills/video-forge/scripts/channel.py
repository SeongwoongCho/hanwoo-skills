#!/usr/bin/env python3
"""channel - take a channel or playlist as references: list, split, propose, confirm, group (design 6.2).

Standard library only. Every step reads and adds to WORK/refs/channel.json.

  python3 -I channel.py list <url | saved.jsonl> --work WORK [--limit N]
  python3 -I channel.py split --work WORK
  python3 -I channel.py propose --work WORK [--top 2] [--recent 1] [--min 3] [--max 8]
  python3 -I channel.py confirm --work WORK --keep all|id,id [--add id ...] [--drop id ...] --by human|stand-in [--note T]
  python3 -I channel.py group --work WORK --measured id=FOLDER [id=FOLDER ...]

list    candidate table from video-measure's `refs.py list` (metadata only: id, title, duration, views, date,
        kind). Nothing is downloaded. Only the address and per-video metadata are kept: no channel name,
        logo, thumbnails, music or voice.
split   groups by what the metadata tells (kind short/long, duration bins).
propose states the sampling rule in words ("per kind: top N by views + the M most recent") and proposes
        3-8 videos, each with its reason. Views only order the candidates; they are never a target value.
confirm a person (or a stand-in) keeps, adds and drops. Fewer than 3 is allowed with a warning.
group   reads each measured folder's info.json (probe.width/height/duration, as written by refs.py fetch)
        and groups by aspect and length. Confirmed videos without a folder are listed as not fetched.
        Two or more formats: a "which one should we build" question goes to WORK/questions.json.
        A format with only one or two videos gets a warning.
Each step clears the steps after it (a new list clears the split, proposal, confirmation and formats).
--json prints channel.json after the step instead of the summary.
Exit 0 done, 1 failure (refs.py failed, unreadable files), 2 bad input or steps out of order.
Environment: VIDEO_FORGE_REFS_PY replaces the path of video-measure's refs.py (tests).
"""
import argparse
import datetime
import json
import os
import statistics
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
REFS_PY = os.environ.get("VIDEO_FORGE_REFS_PY") or os.path.join(os.path.dirname(SKILL), "video-measure", "scripts",
                                                                "refs.py")
SCHEMA = "video-forge-channel/1"
QSCHEMA = "questions/1"
QUESTION_ID = "channel-format"
FIELDS = ("id", "title", "duration", "view_count", "upload_date", "url", "kind")
KINDS = ("short", "long")
BINS = {"short": ((0, 60, "0-60"), (60, 180, "60-180")),
        "long": ((180, 600, "180-600"), (600, 1200, "600-1200"), (1200, None, "1200+"))}
SHORT_MAX_S = 180
STAGES = ("groups_by_meta", "rule", "rule_params", "proposed", "notes", "confirmed", "formats", "not_fetched", "warnings")
VIEWS_NOTE = ("Views only set the order in which candidates are proposed; they are never used as a target "
              "value. Screen and sound targets come from measured videos only.")
NO_TAKE_NOTE = "Only the address and per-video metadata are kept: no channel name, logo, art, music or voice."


class Bad(Exception):
    def __init__(self, msg, code=2):
        super().__init__(msg)
        self.code = code


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def path_of(work):
    return os.path.join(work, "refs", "channel.json")


def write_atomic(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp-%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def load(work, need):
    path = path_of(work)
    if not os.path.isfile(path):
        raise Bad("no %s: run `channel.py list` first" % path)
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        raise Bad("cannot read %s: %s" % (path, e), 1)
    if need and not doc.get(need):
        step = {"entries": "list", "proposed": "propose", "confirmed": "confirm"}[need]
        raise Bad("%s has no %s yet: run `channel.py %s` first" % (path, need, step))
    return doc


def clear_after(doc, stage):
    keep = STAGES[:STAGES.index(stage)] if stage else ()
    for k in STAGES:
        if k not in keep:
            doc.pop(k, None)


def warn(doc, msg):
    doc.setdefault("warnings", []).append(msg)
    print("warning: " + msg, file=sys.stderr)


def by_id(doc):
    return {e["id"]: e for e in doc["entries"]}


# ---- list ------------------------------------------------------------------------------------------
def cmd_list(args):
    if args.limit is not None and args.limit < 1:
        raise Bad("--limit must be 1 or more")
    if not os.path.isfile(REFS_PY):
        raise Bad("video-measure's refs.py not found at %s. Install video-measure next to video-forge" % REFS_PY, 1)
    cmd = [sys.executable, "-I", REFS_PY, "list", args.source, "--json"]
    if args.limit:
        cmd += ["--limit", str(args.limit)]
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=1200)
    if p.returncode != 0:
        raise Bad("refs.py list failed (exit %d): %s" % (p.returncode, p.stderr.strip()[-500:]),
                  2 if p.returncode == 2 else 1)
    try:
        got = json.loads(p.stdout)
        items = got["items"]
    except (ValueError, KeyError, TypeError):
        raise Bad("refs.py list printed no readable JSON", 1)
    entries = []
    for it in items:
        e = {k: it.get(k) for k in FIELDS}
        if e["kind"] not in KINDS:
            e["kind"] = "short" if isinstance(e["duration"], (int, float)) and e["duration"] <= SHORT_MAX_S else "long"
        entries.append(e)
    doc = {"schema": SCHEMA, "source": got.get("source") or args.source, "listed_at": now(), "entries": entries}
    for w in got.get("warnings") or []:
        warn(doc, w)
    return doc, ["list: %d entries from %s (%s)" % (len(entries), doc["source"], ", ".join(
        "%s %d" % (k, sum(e["kind"] == k for e in entries)) for k in KINDS)), "Metadata only; nothing downloaded."]


# ---- split -----------------------------------------------------------------------------------------
def split(doc):
    groups = {}
    for kind in KINDS:
        rows = [e for e in doc["entries"] if e["kind"] == kind]
        if not rows:
            continue
        bins = {label: [] for _, _, label in BINS[kind]}
        bins["unknown"] = []
        for e in rows:
            d = e.get("duration")
            label = "unknown"
            if isinstance(d, (int, float)):
                for _, hi, name in BINS[kind]:
                    if hi is None or d <= hi:                    # bins are (lo, hi]; the first one that fits
                        label = name
                        break
            bins[label].append(e["id"])
        durs = [e["duration"] for e in rows if isinstance(e.get("duration"), (int, float))]
        groups[kind] = {"count": len(rows), "ids": [e["id"] for e in rows],
                        "duration_s": {"median": statistics.median(durs), "min": min(durs), "max": max(durs)}
                        if durs else None,
                        "duration_bins": {k: v for k, v in bins.items() if v}}
    return groups


def cmd_split(args):
    doc = load(args.work, "entries")
    clear_after(doc, "groups_by_meta")
    doc["groups_by_meta"] = split(doc)
    lines = ["split: " + ", ".join("%s %d" % (k, g["count"]) for k, g in doc["groups_by_meta"].items())]
    for k, g in doc["groups_by_meta"].items():
        lines.append("  %s: " % k + ", ".join("%s s %d" % (b, len(ids)) for b, ids in g["duration_bins"].items()))
    return doc, lines


# ---- propose ---------------------------------------------------------------------------------------
def views_key(e):
    return -e["view_count"]


def propose(doc, top, recent, lo, hi):
    picks = {}
    per_kind = []
    for kind in KINDS:
        rows = [e for e in doc["entries"] if e["kind"] == kind]
        if not rows:
            continue
        order = []
        ranked = sorted((e for e in rows if isinstance(e.get("view_count"), int)), key=views_key)
        for n, e in enumerate(ranked[:top], 1):
            order.append((e, "%s: top %d by views (%d)" % (kind, n, e["view_count"])))
        taken = {e["id"] for e, _ in order}
        dated = sorted((e for e in rows if e.get("upload_date") and e["id"] not in taken),
                       key=lambda e: e["upload_date"], reverse=True)
        for n, e in enumerate(dated[:recent], 1):
            order.append((e, "%s: most recent %d (%s)" % (kind, n, e["upload_date"])))
        per_kind.append(order)
    out = []
    for k in range(max((len(o) for o in per_kind), default=0)):          # alternate kinds so a cap keeps both
        for order in per_kind:
            if k < len(order) and order[k][0]["id"] not in picks:
                picks[order[k][0]["id"]] = True
                out.append(order[k])
    if len(out) < lo:
        rest = sorted((e for e in doc["entries"] if e["id"] not in picks and isinstance(e.get("view_count"), int)),
                      key=views_key)
        rest += [e for e in doc["entries"] if e["id"] not in picks and not isinstance(e.get("view_count"), int)]
        for e in rest[:lo - len(out)]:
            out.append((e, "filled to reach --min %d (next by views across kinds)" % lo))
    out = out[:hi]
    return [dict({k: e.get(k) for k in ("id", "title", "kind", "duration", "view_count", "upload_date")}, reason=r)
            for e, r in out]


def cmd_propose(args):
    for name in ("top", "recent"):
        if getattr(args, name) < 0:
            raise Bad("--%s must be 0 or more" % name)
    if args.min < 1 or args.max < args.min:
        raise Bad("need 1 <= --min <= --max (got --min %d --max %d)" % (args.min, args.max))
    doc = load(args.work, "entries")
    if "groups_by_meta" not in doc:
        doc["groups_by_meta"] = split(doc)
    clear_after(doc, "rule")
    doc["rule"] = ("per kind: top %d by views + the %d most recent; at least %d, at most %d in all"
                   % (args.top, args.recent, args.min, args.max))
    doc["rule_params"] = {"top": args.top, "recent": args.recent, "min": args.min, "max": args.max}
    doc["proposed"] = propose(doc, args.top, args.recent, args.min, args.max)
    doc["notes"] = [VIEWS_NOTE, NO_TAKE_NOTE, "Picking the references stays with a person: run `channel.py confirm`."]
    if len(doc["proposed"]) < args.min:
        warn(doc, "only %d videos to propose (fewer than --min %d)" % (len(doc["proposed"]), args.min))
    lines = ["rule: " + doc["rule"]]
    lines += ["  %s  %-5s %s  [%s]" % (p["id"], p["kind"], (p["title"] or "")[:40], p["reason"]) for p in doc["proposed"]]
    lines.append(VIEWS_NOTE)
    return doc, lines


# ---- confirm ---------------------------------------------------------------------------------------
def id_list(values):
    out = []
    for v in values or []:
        out += [x.strip() for x in v.split(",") if x.strip()]
    return out


def cmd_confirm(args):
    doc = load(args.work, "entries")
    known = by_id(doc)
    if args.keep.strip() == "all":
        if not doc.get("proposed"):
            raise Bad("--keep all needs a proposal: run `channel.py propose` first")
        ids = [p["id"] for p in doc["proposed"]]
    else:
        ids = id_list([args.keep])
    adds, drops = id_list(args.add), id_list(args.drop)
    unknown = [i for i in ids + adds + drops if i not in known]
    if unknown:
        raise Bad("not in the list: " + ", ".join(unknown))
    for i in adds:
        if i not in ids:
            ids.append(i)
    ids = [i for i in ids if i not in drops]
    if not ids:
        raise Bad("nothing left to confirm")
    clear_after(doc, "confirmed")
    doc["confirmed"] = {"ids": ids, "by": args.by, "at": now(), "note": args.note,
                        "items": [{k: known[i].get(k) for k in ("id", "title", "kind", "duration", "upload_date")}
                                  for i in ids]}
    if len(ids) < 3:
        warn(doc, "fewer than 3 references confirmed (%d): measured targets will rest on one or two videos" % len(ids))
    return doc, ["confirmed %d by %s: %s" % (len(ids), args.by, ", ".join(ids))]


# ---- group -----------------------------------------------------------------------------------------
def aspect(w, h):
    r = w / h
    return "landscape" if r > 1.05 else "vertical" if r < 0.95 else "square"


def read_probe(folder):
    path = os.path.join(folder, "info.json")
    if not os.path.isfile(path):
        raise Bad("no info.json in %s (measure the video with refs.py fetch first)" % folder)
    try:
        with open(path, encoding="utf-8") as f:
            pr = json.load(f).get("probe") or {}
    except (OSError, ValueError, AttributeError) as e:
        raise Bad("cannot read %s: %s" % (path, e))
    w, h, d = pr.get("width"), pr.get("height"), pr.get("duration")
    if not all(isinstance(x, (int, float)) and x > 0 for x in (w, h, d)):
        raise Bad("%s has no probe.width/height/duration" % path)
    return w, h, float(d)


def add_question(work, formats):
    path = os.path.join(work, "questions.json")
    doc = {"schema": QSCHEMA, "questions": []}
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, ValueError) as e:
            raise Bad("cannot read %s: %s" % (path, e), 1)
        if not isinstance(doc, dict) or not isinstance(doc.get("questions"), list):
            raise Bad("%s is not a question register ({\"questions\": [...]})" % path, 1)
    best = max(formats, key=lambda f: f["count"])["id"]                  # first of the largest on a tie
    q = {"id": QUESTION_ID, "trigger": "multiple_formats",
         "text": "The confirmed references fall into %d formats (%s). Which one should we build?"
                 % (len(formats), ", ".join("%s: %d" % (f["id"], f["count"]) for f in formats)),
         "options": [f["id"] for f in formats], "recommended": best, "default": best,
         "why": "recommended: the format with the most measured videos", "blocking": False, "status": "open"}
    qs = [x for x in doc["questions"] if not (isinstance(x, dict) and x.get("id") == QUESTION_ID
                                               and x.get("status") == "open")]
    doc["questions"] = qs + [q]
    write_atomic(path, doc)
    return path


def cmd_group(args):
    doc = load(args.work, "confirmed")
    confirmed = doc["confirmed"]["ids"]
    folders = {}
    for item in args.measured:
        vid, sep, folder = item.partition("=")
        if not sep or not vid or not folder:
            raise Bad("--measured takes id=FOLDER, got %r" % item)
        if vid not in confirmed:
            raise Bad("%s is not confirmed (confirmed: %s)" % (vid, ", ".join(confirmed)))
        folders[vid] = folder
    groups = {}
    for vid in confirmed:
        if vid not in folders:
            continue
        w, h, d = read_probe(folders[vid])
        key = "%s-%s" % (aspect(w, h), "short" if d <= SHORT_MAX_S else "long")
        groups.setdefault(key, []).append({"id": vid, "folder": folders[vid], "width": w, "height": h, "duration": d})
    clear_after(doc, "formats")
    doc["formats"] = []
    for key, rows in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        durs = [r["duration"] for r in rows]
        a, length = key.split("-")
        doc["formats"].append({"id": key, "aspect": a, "length": length, "count": len(rows),
                               "ids": [r["id"] for r in rows], "videos": rows,
                               "duration_s": {"median": statistics.median(durs), "min": min(durs), "max": max(durs)}})
    items = {i["id"]: i for i in doc["confirmed"].get("items", [])}
    doc["not_fetched"] = [{"id": v, "title": (items.get(v) or {}).get("title"), "status": "not fetched"}
                          for v in confirmed if v not in folders]
    for f in doc["formats"]:
        if f["count"] <= 2:
            warn(doc, "format %s rests on one or two videos (%d): fetch more of the same format" % (f["id"], f["count"]))
    lines = ["formats: " + ", ".join("%s %d" % (f["id"], f["count"]) for f in doc["formats"])]
    if doc["not_fetched"]:
        lines.append("not fetched: " + ", ".join(n["id"] for n in doc["not_fetched"]))
    if len(doc["formats"]) >= 2:
        lines.append("question added to " + add_question(args.work, doc["formats"]))
    return doc, lines


# ---- main ------------------------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def p(name, func, help_):
        sp = sub.add_parser(name, help=help_)
        sp.add_argument("--work", required=True, help="the format project folder (WORK)")
        sp.add_argument("--json", action="store_true", help="print channel.json after this step")
        sp.set_defaults(func=func)
        return sp

    sp = p("list", cmd_list, "candidate table from refs.py list (metadata only)")
    sp.add_argument("source", help="channel or playlist URL, or a saved .jsonl")
    sp.add_argument("--limit", type=int, help="take only the first N entries")
    p("split", cmd_split, "group by metadata: kind and duration bins")
    sp = p("propose", cmd_propose, "state the sampling rule and propose 3-8 videos")
    sp.add_argument("--top", type=int, default=2, help="per kind: this many by views (default 2)")
    sp.add_argument("--recent", type=int, default=1, help="per kind: this many most recent (default 1)")
    sp.add_argument("--min", type=int, default=3, help="propose at least this many (default 3)")
    sp.add_argument("--max", type=int, default=8, help="propose at most this many (default 8)")
    sp = p("confirm", cmd_confirm, "a person keeps, adds and drops")
    sp.add_argument("--keep", required=True, help="all (the proposal) or id,id,...")
    sp.add_argument("--add", action="append", help="id[,id] to add (repeatable)")
    sp.add_argument("--drop", action="append", help="id[,id] to drop (repeatable)")
    sp.add_argument("--by", required=True, choices=("human", "stand-in"), help="who confirmed")
    sp.add_argument("--note", help="why")
    sp = p("group", cmd_group, "group measured videos into formats")
    sp.add_argument("--measured", nargs="+", required=True, metavar="ID=FOLDER",
                    help="measured folders (each with info.json from refs.py fetch)")
    args = ap.parse_args(argv)
    try:
        doc, lines = args.func(args)
    except Bad as e:
        print("error: %s" % e, file=sys.stderr)
        return e.code
    write_atomic(path_of(args.work), doc)
    if args.json:
        print(json.dumps(doc, ensure_ascii=False, indent=1))
    else:
        print("\n".join(lines + ["wrote " + path_of(args.work)]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
