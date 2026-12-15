#!/usr/bin/env python3
"""channel - take a channel or playlist as references: list, split, propose, confirm, group (design 6.2).

Standard library only. Every step reads and adds to WORK/refs/channel.json.

  python3 -I channel.py list <url | saved.jsonl> --work WORK [--limit N] [--enrich N]
  python3 -I channel.py split --work WORK
  python3 -I channel.py propose --work WORK [--top 2] [--recent 1] [--min 3] [--max 8]
  python3 -I channel.py confirm --work WORK --keep all|id,id [--add id ...] [--drop id ...] --by human|stand-in [--note T]
  python3 -I channel.py group --work WORK --measured id=FOLDER [id=FOLDER ...]

list    candidate table from video-measure's `refs.py list` (metadata only: id, title, duration, views, date,
        kind). Nothing is downloaded. Only the address and per-video metadata are kept: no channel name,
        logo, thumbnails, music or voice. A bare channel address (ending in /channel/<id>, /@name, /c/name or
        /user/name, no tab) mixes tabs, so its /shorts and /videos tabs are listed one after the other (--limit
        each), joined without repeats, and their kind is the tab's (short, long). Any other address is listed as
        it is. A flat listing has no duration, views or date: --enrich N fills them for the first N entries
        that lack them, one `yt-dlp --skip-download --dump-json` call per video (no cookies, no account, no
        user config; nothing downloaded); a video yt-dlp cannot read is a warning.
split   groups by what the metadata tells (kind short/long, duration bins).
propose states the sampling rule in words ("per kind: top N by views + the M most recent") and proposes
        3-8 videos, each with its reason. Views only order the candidates; they are never a target value.
        Where view counts are missing the top picks follow the list order, and the rule and a warning say so.
confirm a person (or a stand-in) keeps, adds and drops. Fewer than 3 is allowed with a warning.
group   reads each measured folder's info.json (probe.width/height/duration, as written by refs.py fetch)
        and groups by aspect and length. Confirmed videos without a folder are listed as not fetched.
        Two or more formats: a "which one should we build" question (trigger multi_format) goes to
        WORK/questions.json through questions.py, replacing an open one from an earlier run.
        A format with only one or two videos gets a warning.
Each step clears the steps after it (a new list clears the split, proposal, confirmation and formats).
--json prints channel.json after the step instead of the summary.
Exit 0 done, 1 failure (refs.py failed, unreadable files), 2 bad input or steps out of order.
Environment: VIDEO_FORGE_REFS_PY replaces the path of video-measure's refs.py, VIDEO_FORGE_YTDLP the yt-dlp
command (default `uv run -q --no-project --with yt-dlp yt-dlp`) (tests).
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import datetime
import importlib.util
import json
import math
import os
import re
import statistics
import subprocess
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
REFS_PY = os.environ.get("VIDEO_FORGE_REFS_PY") or os.path.join(os.path.dirname(SKILL), "video-measure", "scripts",
                                                                "refs.py")
YTDLP = ([os.environ["VIDEO_FORGE_YTDLP"]] if os.environ.get("VIDEO_FORGE_YTDLP")
         else ["uv", "run", "-q", "--no-project", "--with", "yt-dlp", "yt-dlp"])
BARE_CHANNEL = re.compile(r"^/(channel/[^/]+|@[^/]+|c/[^/]+|user/[^/]+)$")
SCHEMA = "video-forge-channel/1"
QUESTION_FIELD = "channel_format"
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
def bare_channel(source):
    """The address without a trailing slash when it is a bare channel address (/channel/<id>, /@name, /c/name,
    /user/name, no tab after it), else None."""
    if "://" not in source:
        return None
    u = urllib.parse.urlsplit(source)
    path = u.path.rstrip("/")
    if u.query or u.fragment or not BARE_CHANNEL.match(path):
        return None
    return urllib.parse.urlunsplit((u.scheme, u.netloc, path, "", ""))


def refs_list(source, limit):
    cmd = [sys.executable, "-I", REFS_PY, "list", source, "--json"]
    if limit:
        cmd += ["--limit", str(limit)]
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=1200)
    if p.returncode != 0:
        raise Bad("refs.py list %s failed (exit %d): %s" % (source, p.returncode, p.stderr.strip()[-500:]),
                  2 if p.returncode == 2 else 1)
    try:
        got = json.loads(p.stdout)
        items = got["items"]
        if not isinstance(items, list):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        raise Bad("refs.py list printed no readable JSON", 1)
    return got, items


def kind_of(e):
    """refs.py's rule: short when 180 s or less or the address has /shorts/, else long."""
    d = e.get("duration")
    short = (isinstance(d, (int, float)) and d <= SHORT_MAX_S) or "/shorts/" in (e.get("url") or "")
    return "short" if short else "long"


def missing_meta(e):
    return any(e.get(k) is None for k in ("duration", "view_count", "upload_date"))


def enrich(doc, n, tab_kind):
    """Fill duration, views and date of the first n entries that lack them, one yt-dlp metadata call each
    (no download, no cookies, no account, no user config). Returns the summary kept in channel.json."""
    todo = [e for e in doc["entries"] if missing_meta(e)][:n]
    filled, failed = 0, []
    t0 = time.monotonic()
    for i, e in enumerate(todo, 1):
        url = e.get("url") or "https://www.youtube.com/watch?v=%s" % e["id"]
        cmd = YTDLP + ["--skip-download", "--dump-json", "--no-warnings", "--no-playlist", "--ignore-config",
                       "--no-cookies", "--no-cookies-from-browser", "--", url]
        try:
            p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=180)
            meta = json.loads(p.stdout.strip().splitlines()[0]) if p.returncode == 0 and p.stdout.strip() else None
        except (OSError, subprocess.TimeoutExpired, ValueError, IndexError):
            meta = None
        if not isinstance(meta, dict):
            failed.append(e["id"])
            continue
        d = meta.get("duration")
        if e.get("duration") is None and isinstance(d, (int, float)) and math.isfinite(d):
            e["duration"] = float(d)
        if e.get("view_count") is None and isinstance(meta.get("view_count"), int):
            e["view_count"] = meta["view_count"]
        if e.get("upload_date") is None and isinstance(meta.get("upload_date"), str):
            e["upload_date"] = meta["upload_date"]
        if not e.get("title") and isinstance(meta.get("title"), str):
            e["title"] = meta["title"]
        e["kind"] = tab_kind.get(e["id"]) or kind_of(e)
        filled += 1
        print("enrich %d/%d %s" % (i, len(todo), e["id"]), file=sys.stderr)
    out = {"asked": n, "tried": len(todo), "filled": filled, "failed": failed,
           "seconds": round(time.monotonic() - t0, 1),
           "how": "per-video metadata only (yt-dlp --skip-download --dump-json); nothing downloaded"}
    if failed:
        warn(doc, "enrich: no metadata for %d of %d videos (%s)" % (len(failed), len(todo), ", ".join(failed[:10])))
    return out


def cmd_list(args):
    if args.limit is not None and args.limit < 1:
        raise Bad("--limit must be 1 or more")
    if args.enrich < 0:
        raise Bad("--enrich must be 0 or more")
    if not os.path.isfile(REFS_PY):
        raise Bad("video-measure's refs.py not found at %s. Install video-measure next to video-forge" % REFS_PY, 1)
    base = bare_channel(args.source)
    tabs = [(base + "/shorts", "short"), (base + "/videos", "long")] if base else [(args.source, None)]
    entries, seen, tab_kind, warnings, source = [], set(), {}, [], None
    for src, kind in tabs:
        got, items = refs_list(src, args.limit)
        source = source or (args.source if base else got.get("source") or args.source)
        warnings += list(got.get("warnings") or [])
        for it in items:
            if not isinstance(it, dict) or not it.get("id") or it["id"] in seen:
                continue
            seen.add(it["id"])
            e = {k: it.get(k) for k in FIELDS}
            if kind:
                tab_kind[e["id"]] = kind
                e["kind"] = kind
            elif e["kind"] not in KINDS:
                e["kind"] = kind_of(e)
            entries.append(e)
    doc = {"schema": SCHEMA, "source": source, "listed_at": now(), "entries": entries}
    if base:
        doc["listed_from"] = [t for t, _ in tabs]
    for w in warnings:
        warn(doc, w)
    lines = []
    if args.enrich:
        doc["enrich"] = enrich(doc, args.enrich, tab_kind)
        lines.append("enrich: metadata filled for %d of %d tried (%.0f s)" % (
            doc["enrich"]["filled"], doc["enrich"]["tried"], doc["enrich"]["seconds"]))
    have = sum(1 for e in entries if not missing_meta(e))
    return doc, ["list: %d entries from %s%s (%s)" % (
        len(entries), doc["source"], " (tabs shorts + videos)" if base else "", ", ".join(
            "%s %d" % (k, sum(e["kind"] == k for e in entries)) for k in KINDS))] + lines + [
        "with duration, views and date: %d of %d" % (have, len(entries)), "Metadata only; nothing downloaded."]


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
    """Returns (proposed rows, {kind: [entries without views, entries]} for kinds whose top-by-views picks had to
    follow the list order)."""
    picks = {}
    per_kind = []
    no_views = {}
    for kind in KINDS:
        rows = [e for e in doc["entries"] if e["kind"] == kind]
        if not rows:
            continue
        order = []
        ranked = sorted((e for e in rows if isinstance(e.get("view_count"), int)), key=views_key)
        for n, e in enumerate(ranked[:top], 1):
            order.append((e, "%s: top %d by views (%d)" % (kind, n, e["view_count"])))
        if len(order) < min(top, len(rows)):                          # too few view counts: list order instead
            no_views[kind] = [sum(not isinstance(e.get("view_count"), int) for e in rows), len(rows)]
            rest = [e for e in rows if not isinstance(e.get("view_count"), int)]
            for n, e in enumerate(rest[:top - len(order)], 1):
                order.append((e, "%s: list order %d (no view count)" % (kind, n)))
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
            out.append((e, "filled to reach --min %d (%s)" % (lo, "next by views across kinds"
                                                                if isinstance(e.get("view_count"), int)
                                                                else "list order: no view count")))
    out = out[:hi]
    return [dict({k: e.get(k) for k in ("id", "title", "kind", "duration", "view_count", "upload_date")}, reason=r)
            for e, r in out], no_views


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
    doc["proposed"], no_views = propose(doc, args.top, args.recent, args.min, args.max)
    if no_views:
        said = "; ".join("%s: %d of %d have no view count" % (k, n, m) for k, (n, m) in no_views.items())
        doc["rule"] += ("; where view counts are missing the top picks follow the list order (%s)" % said)
        warn(doc, "no view counts (%s): the 'top by views' picks of %s follow the list order, not views. "
                  "Run `channel.py list ... --enrich N` to fetch per-video metadata"
             % (said, " and ".join(no_views)))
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


def questions_module():
    spec = importlib.util.spec_from_file_location("vf_questions", os.path.join(HERE, "questions.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def add_question(work, formats):
    """The "which format" question (trigger multi_format) in questions.py's register; an open one from an earlier
    group run is replaced in place and keeps its id."""
    q = questions_module()
    best = max(formats, key=lambda f: f["count"])["id"]                  # first of the largest on a tie
    shown = formats[:4]                                                   # a question has 2-4 options
    if best not in [f["id"] for f in shown]:
        shown = shown[:3] + [next(f for f in formats if f["id"] == best)]
    text = ("The confirmed references fall into %d formats (%s). Which one should we build? "
            "Recommended: the format with the most measured videos."
            % (len(formats), ", ".join("%s: %d" % (f["id"], f["count"]) for f in formats)))
    options = [(f["id"], "%s, %d measured video(s)" % (f["id"], f["count"])) for f in shown]
    evidence = [os.path.join(v["folder"], "info.json") for f in shown for v in f["videos"][:1]]
    try:
        item = q.make("multi_format", text, options, best, best, evidence, False, QUESTION_FIELD)
        reg = q.load(work)
        old = next((x for x in reg["questions"] if isinstance(x, dict) and x.get("status") == "open"
                    and x.get("trigger") == "multi_format" and x.get("field") == QUESTION_FIELD), None)
        if old is not None:
            reg["questions"][reg["questions"].index(old)] = dict(item, id=old["id"])
            q.save(work, reg)
            qid = old["id"]
        else:
            qid = q.add_question(work, item)
    except q.QError as e:
        raise Bad(str(e), 1)
    return "%s (%s)" % (q.path_of(work), qid)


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
    sp.add_argument("--limit", type=int, help="take only the first N entries (of each tab for a bare channel)")
    sp.add_argument("--enrich", type=int, default=0, metavar="N",
                    help="fill duration, views and date of the first N entries that lack them, one metadata call "
                         "per video (default 0)")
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
