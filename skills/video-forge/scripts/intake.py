#!/usr/bin/env python3
"""Intake interview of a format project (design 6.1, 7 steps 0-1): WORK/intake.json, WORK/state.json, WORK/timing.jsonl.

  python3 -I intake.py new WORK [--answers F.json] [--by human|stand-in]
  python3 -I intake.py set WORK FIELD (--value JSON | --recommend | --none | --clear) [--rounds R1,R4] [--by ...]
  python3 -I intake.py missing WORK [--json]       empty fields -> questions.json (references empty: exit 1)
  python3 -I intake.py status WORK [--json]        steps done, running and next; rounds done and next
  python3 -I intake.py time WORK STEP start|end [--est-s N] [--at ISO]

The eleven fields (FIELDS) each hold {state, value, by, at}; state is given (a file or value), recommend (make
proposals and pick), none (this format has none) or empty (not asked yet). --answers is a JSON object field -> value;
a plain value means given, {"state": "recommend"|"none"} (optionally with "value") sets another state.
missing raises one question (trigger "intake") per empty field with the design's "if absent" value as its default:
references empty stops the interview (exit 1), budget/mode/likeness default to credits 0, fast, and the 6.1 likeness
split. One or two references give the "one or two videos" warning and a few_refs question (design 8.2).
time appends rows {step, start, end, est_s, actual_s} to timing.jsonl; status reads state.json, timing.jsonl and the
round folders rounds/R<NN>-<slug>/ (a round is done when it has record.json). Closed without a folder: R0 when
every question in questions.json is answered or closed by default, R3 when sources.json gives /voice/knobs/voice_id
src given or chosen by a person. A step before the last logged one with no end row is listed as not logged; the next
step is a running one, else the first unlogged step after the last logged one.
Exit 0 done, 1 failure (stop), 2 bad input. Standard library only.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import datetime
import importlib.util
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA = "forge-intake/1"
STATE_SCHEMA = "forge-state/1"
FIELDS = ["references", "test_topics", "character", "voice", "music", "font", "color", "sfx", "budget", "mode",
          "likeness"]
REQUIRED = ("references", "test_topics", "budget", "mode", "likeness")
STATES = ("given", "recommend", "none", "empty")
BY = ("human", "stand-in")
MODES = ("fast", "normal", "custom")
DEFAULT_BUDGET = {"credits": 0, "machine_h": None, "max_rounds": None}
DEFAULT_LIKENESS = {"frame": "same", "rhythm": "same", "script_frame": "same", "sound_numbers": "same",
                    "character": "ours", "voice": "ours", "color": "ours", "font": "ours", "name": "ours"}
LIKENESS_LEVELS = ("same", "vary", "ours")
# design 7: steps 0-12
STEPS = ["prepare", "intake", "measure", "solve", "direction", "assets", "assemble", "test_prep", "calibrate", "pick",
         "finish", "verify", "package"]

# question per empty field: (text, [(id, label)], recommend, default)
FIELD_QUESTIONS = {
    "test_topics": ("Which 1-3 topics will this format really be tested on?",
                    [("give", "I will give 1-3 topics"), ("propose", "Propose three plain topics in the references' genre")],
                    "propose", "propose"),
    "character": ("Character: give pictures, or pick from drafts?",
                  [("give", "I will give vector or transparent pictures"),
                   ("recommend", "Code-drawn drafts, 3-4 of them (free)"), ("none", "This format has no character")],
                  "recommend", "recommend"),
    "voice": ("Voice: name an engine/voice, or rank candidates near the references' narration?",
              [("give", "I will name the engine and voice or give a reference"),
               ("recommend", "Rank candidates by closeness, I listen and pick"), ("none", "No narration")],
              "recommend", "recommend"),
    "music": ("Music: give tracks, or recommend from your music folder?",
              [("give", "I will give tracks with licence notes"),
               ("recommend", "Recommend from my music folder (no folder: no music)"), ("none", "No music")],
              "recommend", "recommend"),
    "font": ("Font: give a file, or pick among open-licence fonts shown as stills?",
             [("give", "I will give a font file"), ("recommend", "Show open-licence candidates as stills")],
             "recommend", "recommend"),
    "color": ("Colours: give tokens, or pick among three palettes on the references' area structure?",
              [("give", "I will give colour tokens"), ("recommend", "Three palettes, same area structure")],
              "recommend", "recommend"),
    "sfx": ("Sound effects: give files, pick from your folder, or none?",
            [("give", "I will give files"), ("recommend", "Pick from my sound folder"), ("none", "No sound effects")],
            "recommend", "recommend"),
    "budget": ("Budget: credits cap, machine time, round cap?",
               [("default", "Default: 0 credits, no machine-time or round cap"), ("give", "I will set the caps")],
               "default", "default"),
    "mode": ("How much do you want to take part? (unanswered: fast)",
             [("fast", "Fast"), ("normal", "Normal"), ("custom", "Custom: turn rounds on and off")], "fast", "fast"),
    "likeness": ("How close to the references, per dimension?",
                 [("default", "Default: frame, rhythm, script frame, sound numbers as-is; character, voice, colour, "
                              "font, name ours"), ("give", "I will set each dimension")],
                 "default", "default"),
}


class IntakeError(Exception):
    def __init__(self, msg, code=2):
        super().__init__(msg)
        self.code = code


def load_module(name):
    spec = importlib.util.spec_from_file_location("vf_" + name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def now():
    return datetime.datetime.now(datetime.timezone.utc).astimezone().isoformat(timespec="seconds")


def parse_time(s):
    try:
        t = datetime.datetime.fromisoformat(s)
    except (TypeError, ValueError):
        raise IntakeError("not an ISO time: %r" % s)
    if t.tzinfo is None:
        t = t.astimezone()
    return t


def read_json(path, default=None):
    if not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise IntakeError("cannot read %s: %s" % (path, e))


def write_json(path, d):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def mode_rounds(mode, rounds=None):
    est = load_module("estimate")
    if mode == "custom":
        if not rounds:
            raise IntakeError("mode custom needs --rounds (e.g. R1,R4)")
        try:
            return est.parse_rounds(rounds if isinstance(rounds, str) else ",".join(rounds))
        except ValueError as e:
            raise IntakeError(str(e))
    return list(est.MODE_ROUNDS[mode])


def check_value(field, value):
    if field == "mode" and value not in MODES:
        raise IntakeError("mode must be one of %s, got %r" % (", ".join(MODES), value))
    if field == "budget" and not isinstance(value, dict):
        raise IntakeError("budget must be an object like %s" % json.dumps(DEFAULT_BUDGET))
    if field == "likeness":
        if not isinstance(value, dict) or any(v not in LIKENESS_LEVELS for v in value.values()):
            raise IntakeError("likeness must map dimensions to %s" % "|".join(LIKENESS_LEVELS))
    if field == "references" and value in (None, "", []):
        raise IntakeError("references given but empty")


def ref_count(value):
    """Number of reference videos, or None for a channel or playlist (counted later by channel.py)."""
    items = value if isinstance(value, list) else [value]
    n = 0
    for it in items:
        s = (it.get("url") or it.get("path") or "") if isinstance(it, dict) else str(it)
        if re.search(r"/@|/channel/|/c/|/user/|[?&]list=|/playlist", s):
            return None
        n += 1
    return n


def few_refs_warning(intake):
    f = intake["fields"]["references"]
    if f["state"] != "given":
        return None
    n = ref_count(f["value"])
    if n is not None and 1 <= n <= 2:
        return ("references: only %d video(s). Targets are a one or two video basis: habits cannot be told from "
                "rules. Add more videos of the same format if you can." % n)
    return None


def empty_field():
    return {"state": "empty", "value": None, "by": None, "at": None}


def set_field(intake, field, state, value, by):
    if field not in FIELDS:
        raise IntakeError("unknown field %r (one of: %s)" % (field, ", ".join(FIELDS)))
    if state not in STATES:
        raise IntakeError("unknown state %r" % state)
    if state == "given":
        check_value(field, value)
    if state == "empty":
        intake["fields"][field] = empty_field()
    else:
        intake["fields"][field] = {"state": state, "value": value, "by": by, "at": now()}


def refresh(work, intake, rounds=None):
    """Recompute warnings, save intake.json and keep state.json's mode, rounds and budget in step. Every check runs
    before the first write: a refused change leaves both files as they were."""
    w = few_refs_warning(intake)
    intake["warnings"] = [w] if w else []
    sp = os.path.join(work, "state.json")
    st = read_json(sp, {}) or {}
    st.setdefault("schema", STATE_SCHEMA)
    m = intake["fields"]["mode"]
    mode = m["value"] if m["state"] == "given" else "fast"
    if mode == "custom" and rounds is None:
        rounds = st.get("rounds") if st.get("mode") == "custom" else None
    st["mode"] = mode
    st["mode_by"] = m["by"] if m["state"] == "given" else "default"
    st["rounds"] = mode_rounds(mode, rounds)
    b = intake["fields"]["budget"]
    st["budget"] = dict(DEFAULT_BUDGET, **b["value"]) if b["state"] == "given" else dict(DEFAULT_BUDGET)
    st.setdefault("done", [])
    st["updated"] = now()
    write_json(os.path.join(work, "intake.json"), intake)
    write_json(sp, st)
    if w:
        print("warning: " + w, file=sys.stderr)


def load_intake(work):
    d = read_json(os.path.join(work, "intake.json"))
    if d is None:
        raise IntakeError("no intake.json in %s (run intake.py new first)" % work)
    return d


def cmd_new(args):
    if os.path.exists(os.path.join(args.work, "intake.json")):
        raise IntakeError("%s already has intake.json (use set)" % args.work)
    answers = {}
    if args.answers:
        answers = read_json(args.answers)
        if not isinstance(answers, dict):
            raise IntakeError("--answers must be a JSON object field -> value")
    intake = {"schema": SCHEMA, "created": now(), "fields": {f: empty_field() for f in FIELDS}, "warnings": []}
    rounds = None
    for field, v in answers.items():
        if isinstance(v, dict) and v.get("state") in STATES and set(v) <= {"state", "value", "rounds"}:
            state, value = v["state"], v.get("value")
            rounds = v.get("rounds", rounds)
        else:
            state, value = "given", v
        set_field(intake, field, state, value, args.by)
    refresh(args.work, intake, rounds)
    print("intake: %s (%d of %d fields filled)" % (os.path.join(args.work, "intake.json"),
                                                    sum(1 for f in intake["fields"].values() if f["state"] != "empty"),
                                                    len(FIELDS)))
    return 0


def cmd_set(args):
    intake = load_intake(args.work)
    picked = [x for x in (args.value is not None, args.recommend, args.none, args.clear) if x]
    if len(picked) != 1:
        raise IntakeError("give exactly one of --value, --recommend, --none, --clear")
    if args.value is not None:
        try:
            value = json.loads(args.value)
        except ValueError:
            raise IntakeError("--value must be JSON (a string needs quotes: '\"fast\"')")
        state = "given"
    else:
        value, state = None, "recommend" if args.recommend else "none" if args.none else "empty"
    if args.field in REQUIRED and state == "none":
        raise IntakeError("%s is required and cannot be none" % args.field)
    set_field(intake, args.field, state, value, args.by)
    refresh(args.work, intake, args.rounds)
    print("%s = %s" % (args.field, state))
    return 0


def cmd_missing(args):
    intake = load_intake(args.work)
    f = intake["fields"]
    if f["references"]["state"] in ("empty", "none"):
        raise IntakeError("references are empty: the interview stops here (design 6.1). Give 3-5 video URLs or "
                          "local files, or a channel or playlist URL (channel.py proposes 3-8 videos).", code=1)
    q = load_module("questions")
    reg = q.load(args.work)
    have = {x.get("field") for x in reg["questions"]}
    have_trig = {x.get("trigger") for x in reg["questions"]}
    est = load_module("estimate")
    added = []
    for field in FIELDS:
        if f[field]["state"] != "empty" or field in have or field not in FIELD_QUESTIONS:
            continue
        text, options, rec, default = FIELD_QUESTIONS[field]
        est_text = est.mode_option_text() if field == "mode" else None
        item = q.make("intake", text, options, rec, default, [], False, field, est_text)
        added.append(dict(item, id=q.add_question(args.work, item)))
    w = few_refs_warning(intake)
    if w and "few_refs" not in have_trig:
        item = q.make("few_refs", "Only one or two reference videos: habits cannot be told from rules. Add more?",
                      [("more", "Add more videos of the same format"),
                       ("go", "Go on with a one or two video basis (warned in the skill)")], "more", "go")
        added.append(dict(item, id=q.add_question(args.work, item)))
    if args.json:
        print(json.dumps({"questions": added, "warnings": [w] if w else []}, ensure_ascii=False, indent=1))
    else:
        for x in added:
            print(q.card(x) + "\n")
        if not added:
            print("no empty fields without a question")
        if w:
            print("warning: " + w)
    return 0


def read_timing(work):
    p = os.path.join(work, "timing.jsonl")
    rows = []
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for i, line in enumerate(f, 1):
                if line.strip():
                    try:
                        rows.append(json.loads(line))
                    except ValueError:
                        raise IntakeError("%s line %d is not JSON" % (p, i))
    return rows


def last_rows(rows):
    last = {}
    for r in rows:
        if isinstance(r, dict) and r.get("step"):
            last[r["step"]] = r
    return last


def cmd_time(args):
    t = parse_time(args.at) if args.at else parse_time(now())
    p = os.path.join(args.work, "timing.jsonl")
    last = last_rows(read_timing(args.work))
    if args.what == "start":
        row = {"step": args.step, "start": t.isoformat(timespec="seconds"), "end": None, "est_s": args.est_s,
               "actual_s": None}
    else:
        r = last.get(args.step)
        if not r or r.get("end") or not r.get("start"):
            raise IntakeError("step %s has no open start" % args.step)
        actual = (t - parse_time(r["start"])).total_seconds()
        est_s = args.est_s if args.est_s is not None else r.get("est_s")
        row = {"step": args.step, "start": r["start"], "end": t.isoformat(timespec="seconds"), "est_s": est_s,
               "actual_s": round(actual, 3) if actual % 1 else int(actual)}
    os.makedirs(args.work, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("%s %s" % (args.step, args.what))
    return 0


def round_id(name):
    m = re.match(r"R(\d+)(?:-|$)", name)
    return "R%d" % int(m.group(1)) if m else None


def cmd_status(args):
    st = read_json(os.path.join(args.work, "state.json"), {}) or {}
    last = last_rows(read_timing(args.work))
    done = [s for s in STEPS if last.get(s, {}).get("end")]
    running = [s for s in STEPS if s in last and not last[s].get("end")]
    other = sorted(s for s in last if s not in STEPS)
    last_done = max([STEPS.index(s) for s in done], default=-1)
    not_logged = [s for s in STEPS[:last_done] if s not in done and s not in running]
    next_step = running[0] if running else next((s for s in STEPS[last_done + 1:] if s not in done), None)
    rdir = os.path.join(args.work, "rounds")
    rounds_done, rounds_open = [], []
    if os.path.isdir(rdir):
        for name in sorted(os.listdir(rdir)):
            rid = round_id(name)
            if rid and os.path.isdir(os.path.join(rdir, name)):
                (rounds_done if os.path.exists(os.path.join(rdir, name, "record.json")) else rounds_open).append(rid)
    enabled = st.get("rounds") or []
    intake = read_json(os.path.join(args.work, "intake.json"))
    empty = [k for k, v in intake["fields"].items() if v["state"] == "empty"] if intake else None
    qs = read_json(os.path.join(args.work, "questions.json"), {"questions": []}) or {"questions": []}
    open_q = [x["id"] for x in qs.get("questions", []) if x.get("status") == "open"]
    closed = {}                       # rounds closed without a round folder
    if "R0" not in rounds_done and qs.get("questions") and not open_q:
        closed["R0"] = "questions"    # every question answered or closed by default (questions.py)
    srcs = read_json(os.path.join(args.work, "spec", "sources.json"), {}) or {}
    voice = srcs.get("/voice/knobs/voice_id") or srcs.get("/voice/knobs") or {}
    if "R3" not in rounds_done and isinstance(voice, dict) and voice.get("src") in ("given", "chosen") \
            and voice.get("by", "human") == "human":
        closed["R3"] = "voice %s" % voice["src"]
    next_round = next((r for r in enabled if r not in rounds_done and r not in closed), None)
    out = {"mode": st.get("mode"), "rounds_enabled": enabled, "done_steps": done, "running_steps": running,
           "other_steps": other, "not_logged_steps": not_logged, "next_step": next_step,
           "rounds_done": rounds_done, "rounds_closed": closed, "rounds_open": rounds_open,
           "next_round": next_round, "empty_fields": empty, "open_questions": open_q,
           "warnings": (intake or {}).get("warnings", [])}
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    print("mode: %s  rounds on: %s" % (out["mode"] or "-", " ".join(enabled) or "-"))
    print("steps done: %s" % (", ".join(done) or "none"))
    if running:
        print("running: %s" % ", ".join(running))
    if not_logged:
        print("not logged: %s (no end row; log it with intake.py time, or leave it)" % ", ".join(not_logged))
    print("rounds done: %s" % (", ".join(rounds_done + ["%s (%s)" % kv for kv in closed.items()]) or "none"))
    print("next step: %s   next round: %s" % (next_step or "all done", next_round or "none"))
    if empty:
        print("empty fields: %s" % ", ".join(empty))
    if open_q:
        print("open questions: %s" % ", ".join(open_q))
    for w in out["warnings"]:
        print("warning: " + w)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Intake interview of a format project (design 6.1).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new")
    n.add_argument("work")
    n.add_argument("--answers")
    n.add_argument("--by", choices=BY, default="human")
    s = sub.add_parser("set")
    s.add_argument("work")
    s.add_argument("field", choices=FIELDS)
    s.add_argument("--value")
    s.add_argument("--recommend", action="store_true")
    s.add_argument("--none", action="store_true")
    s.add_argument("--clear", action="store_true")
    s.add_argument("--rounds")
    s.add_argument("--by", choices=BY, default="human")
    m = sub.add_parser("missing")
    m.add_argument("work")
    m.add_argument("--json", action="store_true")
    t = sub.add_parser("status")
    t.add_argument("work")
    t.add_argument("--json", action="store_true")
    tm = sub.add_parser("time")
    tm.add_argument("work")
    tm.add_argument("step")
    tm.add_argument("what", choices=("start", "end"))
    tm.add_argument("--est-s", type=float)
    tm.add_argument("--at", help="ISO time instead of now")
    args = ap.parse_args(argv)
    try:
        return {"new": cmd_new, "set": cmd_set, "missing": cmd_missing, "status": cmd_status, "time": cmd_time}[
            args.cmd](args)
    except IntakeError as e:
        print("intake: %s" % e, file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
