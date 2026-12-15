#!/usr/bin/env python3
"""Question register of a format project (design 8.2): WORK/questions.json.

  python3 -I questions.py add WORK --trigger T --text "..." --option id=label (2-4 times) --recommend id --default id
                              [--evidence path ...] [--blocking] [--est id=text ...] [--field name] [--json]
  python3 -I questions.py list WORK [--open] [--json]
  python3 -I questions.py ask WORK [--max 4] [--json]          next batch as cards, at most four: blocking first,
                                                               then other triggers, intake questions last
  python3 -I questions.py answer WORK QID CHOICE [--by human|stand-in] [--free] [--note ...]
  python3 -I questions.py default WORK [--include-blocking] [--json]
  python3 -I questions.py triggers [--json]

A question is only raised on one of the eight occasions of design 8.2 (TRIGGERS) or by the intake interview
("intake"). Every question carries 2-4 options, a recommended option, evidence picture paths and a default (the value
used when nobody answers). Blocking questions (rights, budget overrun) are asked at once; the rest are batched at
stage changes, four at a time.
default closes every open non-blocking question (with --include-blocking also the blocking ones) with its default
and marks it answered_by "default". Its --json lists all such questions under "unchosen": they go to the provenance
file as values no person chose.
Exit 0 done, 1 failure, 2 bad input. Standard library only.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import datetime
import json
import os
import sys

SCHEMA = "forge-questions/1"
TRIGGERS = {
    "refs_disagree": "references disagree strongly on a key value",
    "refs_opposite": "references do opposite things (a 'choice' verdict)",
    "unmeasured": "a key property could not be measured",
    "engine_gap": "the references use a feature the engine lacks",
    "multi_format": "the channel holds more than one format",
    "rights": "rights or safety",
    "taste_conflict": "saved taste conflicts with the references",
    "few_refs": "only one or two references",
}
EXTRA_TRIGGERS = {"intake": "an input field of the intake interview is empty (design 6.1)"}
BY = ("human", "stand-in")


class QError(Exception):
    pass


def now():
    return datetime.datetime.now(datetime.timezone.utc).astimezone().isoformat(timespec="seconds")


def path_of(work):
    return os.path.join(work, "questions.json")


def load(work):
    p = path_of(work)
    if not os.path.exists(p):
        return {"schema": SCHEMA, "questions": []}
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        raise QError("cannot read %s: %s" % (p, e))
    if not isinstance(d, dict) or not isinstance(d.get("questions"), list):
        raise QError("%s: expected an object with a questions list" % p)
    return d


def save(work, d):
    os.makedirs(work, exist_ok=True)
    p = path_of(work)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, p)


def make(trigger, text, options, recommend, default, evidence=None, blocking=False, field=None, est=None):
    """Validate and build one question (without id). options: list of (id, label). est: {option id: text}."""
    if trigger not in TRIGGERS and trigger not in EXTRA_TRIGGERS:
        raise QError("unknown trigger %r (one of: %s)" % (trigger, ", ".join(list(TRIGGERS) + list(EXTRA_TRIGGERS))))
    if not text or not text.strip():
        raise QError("a question needs text")
    if not 2 <= len(options) <= 4:
        raise QError("a question needs 2-4 options, got %d" % len(options))
    ids = [o[0] for o in options]
    if len(set(ids)) != len(ids) or not all(ids):
        raise QError("option ids must be unique and non-empty")
    for name, v in (("recommend", recommend), ("default", default)):
        if v not in ids:
            raise QError("%s %r is not an option id (%s)" % (name, v, ", ".join(ids)))
    est = est or {}
    for k in est:
        if k not in ids:
            raise QError("--est %r is not an option id" % k)
    opts = []
    for oid, label in options:
        o = {"id": oid, "label": label}
        if oid in est:
            o["est"] = est[oid]
        opts.append(o)
    q = {"trigger": trigger, "text": text.strip(), "options": opts, "recommend": recommend, "default": default,
         "evidence": list(evidence or []), "blocking": bool(blocking), "status": "open", "created_at": now()}
    if field:
        q["field"] = field
    return q


def add_question(work, q):
    """Append a question built by make(); returns its id."""
    d = load(work)
    n = 1 + max([int(x["id"][1:]) for x in d["questions"] if str(x.get("id", "")).startswith("Q")
                 and x["id"][1:].isdigit()] or [0])
    q = dict(q, id="Q%02d" % n)
    d["questions"].append(q)
    save(work, d)
    return q["id"]


def open_qs(d):
    return [q for q in d["questions"] if q.get("status") == "open"]


def batch(d, n):
    qs = open_qs(d)
    # blocking first, then the other occasions (disagreeing values and the like), the interview's questions last
    return sorted(qs, key=lambda q: (not q.get("blocking"), q.get("trigger") == "intake",
                                     d["questions"].index(q)))[:n]


def card(q):
    tag = " [BLOCKING]" if q.get("blocking") else ""
    L = ["%s%s (%s) %s" % (q["id"], tag, q["trigger"], q["text"])]
    for o in q["options"]:
        marks = []
        if o["id"] == q["recommend"]:
            marks.append("recommended")
        if o.get("est"):
            marks.append(o["est"])
        L.append("  %s) %s%s" % (o["id"], o["label"], ("  <- " + "; ".join(marks)) if marks else ""))
    if q.get("evidence"):
        L.append("  evidence: " + ", ".join(q["evidence"]))
    L.append("  if no answer: %s" % q["default"])
    return "\n".join(L)


def parse_options(items):
    out = []
    for it in items or []:
        if "=" not in it:
            raise QError("--option needs id=label, got %r" % it)
        k, v = it.split("=", 1)
        out.append((k.strip(), v.strip()))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Question register of a format project (design 8.2).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("work")
    a.add_argument("--trigger", required=True)
    a.add_argument("--text", required=True)
    a.add_argument("--option", action="append", help="id=label (2-4 times)")
    a.add_argument("--recommend", required=True)
    a.add_argument("--default", required=True)
    a.add_argument("--evidence", action="append")
    a.add_argument("--blocking", action="store_true")
    a.add_argument("--est", action="append", help="id=estimate text for an option")
    a.add_argument("--field")
    a.add_argument("--json", action="store_true")
    li = sub.add_parser("list")
    li.add_argument("work")
    li.add_argument("--open", action="store_true")
    li.add_argument("--json", action="store_true")
    k = sub.add_parser("ask")
    k.add_argument("work")
    k.add_argument("--max", type=int, default=4)
    k.add_argument("--json", action="store_true")
    an = sub.add_parser("answer")
    an.add_argument("work")
    an.add_argument("qid")
    an.add_argument("choice")
    an.add_argument("--by", choices=BY, default="human")
    an.add_argument("--free", action="store_true", help="accept an answer that is not one of the option ids")
    an.add_argument("--note")
    df = sub.add_parser("default")
    df.add_argument("work")
    df.add_argument("--include-blocking", action="store_true")
    df.add_argument("--json", action="store_true")
    t = sub.add_parser("triggers")
    t.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        return run(args)
    except QError as e:
        print("questions: %s" % e, file=sys.stderr)
        return 2


def run(args):
    if args.cmd == "triggers":
        allt = dict(TRIGGERS, **EXTRA_TRIGGERS)
        if args.json:
            print(json.dumps(allt, ensure_ascii=False, indent=1))
        else:
            for k, v in allt.items():
                print("%-15s %s" % (k, v))
        return 0
    if args.cmd == "add":
        est = dict(parse_options(args.est))
        q = make(args.trigger, args.text, parse_options(args.option), args.recommend, args.default, args.evidence,
                 args.blocking, args.field, est)
        qid = add_question(args.work, q)
        print(json.dumps(dict(q, id=qid), ensure_ascii=False) if args.json else qid)
        return 0
    d = load(args.work)
    if args.cmd == "list":
        qs = open_qs(d) if args.open else d["questions"]
        if args.json:
            print(json.dumps(qs, ensure_ascii=False, indent=1))
        else:
            for q in qs:
                ans = "" if q["status"] == "open" else "  = %s (%s)" % (q.get("answer"), q.get("answered_by"))
                print("%s %-6s %s%s" % (q["id"], q["status"], q["text"], ans))
        return 0
    if args.cmd == "ask":
        if args.max < 1:
            raise QError("--max must be at least 1")
        qs = batch(d, min(args.max, 4))
        t = now()
        for q in qs:
            q.setdefault("asked_at", t)
        if qs:
            save(args.work, d)
        if args.json:
            print(json.dumps(qs, ensure_ascii=False, indent=1))
        elif not qs:
            print("no open questions")
        else:
            print("\n\n".join(card(q) for q in qs))
            left = len(open_qs(d)) - len(qs)
            if left > 0:
                print("\n(%d more open question(s) after these)" % left)
        return 0
    if args.cmd == "answer":
        q = next((x for x in d["questions"] if x.get("id") == args.qid), None)
        if q is None:
            raise QError("no question %s" % args.qid)
        ids = [o["id"] for o in q["options"]]
        if args.choice not in ids and not args.free:
            raise QError("%r is not an option of %s (%s); use --free for a free answer" % (args.choice, args.qid,
                                                                                          ", ".join(ids)))
        q.update(status="answered", answer=args.choice, answered_by=args.by, answered_at=now())
        if args.note:
            q["note"] = args.note
        save(args.work, d)
        print("%s = %s (%s)" % (q["id"], args.choice, args.by))
        return 0
    if args.cmd == "default":
        t = now()
        closed = []
        for q in open_qs(d):
            if q.get("blocking") and not args.include_blocking:
                continue
            q.update(status="answered", answer=q["default"], answered_by="default", answered_at=t)
            closed.append(q)
        if closed:
            save(args.work, d)
        out = {"closed": closed, "unchosen": [q for q in d["questions"] if q.get("answered_by") == "default"],
               "open_blocking": [q for q in open_qs(d) if q.get("blocking")]}
        if args.json:
            print(json.dumps(out, ensure_ascii=False, indent=1))
        else:
            for q in closed:
                print("%s = %s (default, not chosen by a person)" % (q["id"], q["default"]))
            for q in out["open_blocking"]:
                print("%s still open: blocking questions need an answer" % q["id"])
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
