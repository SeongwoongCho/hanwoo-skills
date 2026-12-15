#!/usr/bin/env python3
"""validate - G4 independent run: give a fresh agent only a format skill copy and a new script, then grade the result.

  python3 -I validate.py prompt --skill <format skill folder> --script <script file> --out <empty folder>
                                [--lock-runner <path>]
  python3 -I validate.py grade --run <run folder> [--measure fresh|reuse] [--lock-runner <path>] [--timeout 3600]

prompt  copies the skill (as <out>/<skill id>/, without __pycache__ and episodes/) and the script into <out>, then
        writes <out>/TASK.md (what the agent must make, where to save it, the command rules) and <out>/prompt.json
        (skill id, script name, created files, sha256 of every copied file). TASK.md names no path outside the run
        folder (only the lock runner, when one is given). Refused (exit 3) when --out exists and is not empty;
        exit 2 when the --out path itself names video-forge, video-measure or hanwoo-skills.
grade   expects the episode at <skill id>/episodes/ep-001/ (final.webm, scorecard.json from the skill's own
        scripts/check.py score --json); any *.webm / scorecard*.json the agent made in the run folder is accepted
        as a fallback. Only files the agent made count: a file prompt.json lists in its hashes (copied by prompt,
        e.g. the skill's examples/ep-000) is never the video or the scorecard.
        Checks, one line each `PASS|FAIL <name> <detail>`:
          video            a finished *.webm exists and is not empty
          scorecard        the agent's scorecard json exists and says fail <= allowed (result.allowed, else 0)
          measurer-intact  the copy's scripts/check.py, scripts/scorecard.py, reference/ and measure/ are unchanged
          rescore          the copy's scripts/check.py measures the webm again into <run>/.grade/measure (and, when
                           format.json has section targets, the sections of the timeline.json beside the webm with
                           its check.py measure-sections into <run>/.grade/measure/sections; no timeline: the
                           section rows stay unmeasured and the output says so) (or, with
                           --measure reuse, re-scores the agent's measure folder) and scores it: fail <= allowed,
                           defects 0 and unmeasured 0 (a target row with no measured value fails too). fail counts
                           the target rows outside the prediction interval (or outside the range where the target has
                           no usable reference samples), allowed is the scorecard's leave-one-out count, defects the
                           rows marked defect (the profile's true peak ceiling) that fail.
          outside-tools    no file the agent made or changed (text: .sh .py .js .mjs .md .log .txt .json, < 2 MB)
                           names a path of video-measure, video-forge or hanwoo-skills
        Writes <run>/validate.json {"pass", "fail", "allowed", "caution", "defects", "unmeasured", "checks":
        [{"name", "ok", "detail"}], ...}; "fail" is the re-scored fail count, or the number of failed checks when no
        re-score could be made.
        Last line `VALIDATE PASS|FAIL fail=<n> allowed=<k> caution=<m> defects=<d> unmeasured=<u>`.
Exit 0 pass; 1 fail; 2 bad input; 3 refused. Standard library only.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

EP_ID = "ep-001"
SKIP_DIRS = {"__pycache__", "node_modules", ".git"}
SKIP_TOP = {"episodes"}
SCAN_EXT = (".sh", ".py", ".js", ".mjs", ".md", ".log", ".txt", ".json")
SCAN_MAX = 2 * 1024 * 1024
OUTSIDE = re.compile(r"hanwoo-skills|[/\\](?:video-measure|video-forge)\b|\b(?:video-measure|video-forge)[/\\]")
TASK_DENY = re.compile(r"video-measure|video-forge|hanwoo-skills|/home/|/Users/|(?<![\w.])~/")
OUT_DENY = re.compile(r"video-measure|video-forge|hanwoo-skills", re.I)
INTACT = ("scripts/check.py", "scripts/scorecard.py", "reference/", "measure/")


class BadInput(Exception):
    pass


class Refused(Exception):
    pass


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def walk(root):
    """Relative paths (with /) of every file under root, skipping SKIP_DIRS."""
    out = []
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS)
        for n in sorted(files):
            out.append(os.path.relpath(os.path.join(d, n), root).replace(os.sep, "/"))
    return out


# ---------------------------------------------------------------- prompt

def task_text(run, sid, script, lock):
    ep = "%s/episodes/%s" % (sid, EP_ID)
    L = [
        "# Task",
        "",
        "Run folder: `%s`. Everything you need is in this folder; work only here." % run,
        "",
        "- Format skill: `%s/` (start with `%s/SKILL.md`)." % (sid, sid),
        "- Script: `%s`." % script,
        "",
        "Follow `%s/SKILL.md` step by step to make one complete episode from `%s`, all the way to the finished "
        "video (webm) and the scorecard made with the skill's own `scripts/check.py`." % (sid, script),
        "",
        "## Where to save",
        "",
        "- Episode folder: `%s/` (episode id `%s`)." % (ep, EP_ID),
        "- Finished video: `%s/final.webm`." % ep,
        "- Measure folder: `%s/measure/` (`python3 -I scripts/check.py measure episodes/%s/final.webm "
        "--out episodes/%s/measure`, run in the skill folder)." % (ep, EP_ID, EP_ID),
        "- Scorecard: `%s/scorecard.md` and `%s/scorecard.json` (`python3 -I scripts/check.py score "
        "episodes/%s/measure -o episodes/%s/scorecard.md --json episodes/%s/scorecard.json`)."
        % (ep, ep, EP_ID, EP_ID, EP_ID),
        "- Write every command you run, one per line, to `logs/commands.txt` in the run folder.",
        "- If you get stuck or something in SKILL.md was unclear, write it down in `NOTES.md` in the run folder.",
        "",
        "Done means the scorecard shows fail 0. Fix the episode (scenes, timing, narration, mix), never the targets: "
        "do not change `reference/`, `measure/`, `scripts/check.py` or `scripts/scorecard.py`.",
        "",
        "## Rules for commands",
        "",
        "- No `rm` or `rmdir`. To put something away, `mv` it into `trash/` inside the run folder.",
        "- No `cd … &&` or `cd …;` chains. A plain `cd` into the skill folder as a command of its own is fine.",
        "- No `$(…)`, backticks, subshells `( … )`, process substitution or heredoc on the command line. For "
        "multi-line work write a `.sh` or `.py` file inside the run folder and run it with `bash <path>` or "
        "`python3 -I <path>`.",
        "- Use absolute paths inside the run folder.",
        "- Heavy commands (render, mix, encode, transcription, measure) one at a time, in the foreground.",
        "- Do not use tools, skills or scripts outside this folder. Only ffmpeg, node, python3 and uv from the "
        "system, plus what the skill's `scripts/doctor.py` tells you to install.",
        "- Do not ask questions; nobody will answer. When unsure, take the plainest way and note it in `NOTES.md`.",
    ]
    if lock:
        L.append("- Prefix every heavy command (render, mix, encode, transcription, measure) with `%s`, "
                 "e.g. `%s node scripts/render.js video …`." % (lock, lock))
    return "\n".join(L) + "\n"


def cmd_prompt(a):
    skill = os.path.abspath(a.skill)
    if not os.path.isfile(os.path.join(skill, "SKILL.md")) or not os.path.isfile(
            os.path.join(skill, "scripts", "check.py")):
        raise BadInput("not a format skill folder (needs SKILL.md and scripts/check.py): %s" % a.skill)
    if not os.path.isfile(a.script):
        raise BadInput("no script file: %s" % a.script)
    out = os.path.abspath(a.out)
    if os.path.exists(out) and (not os.path.isdir(out) or os.listdir(out)):
        raise Refused("--out exists and is not empty: %s" % a.out)
    sid = os.path.basename(skill.rstrip(os.sep))
    sname = os.path.basename(a.script)
    if sname in (sid, "TASK.md", "prompt.json", "validate.json"):
        raise BadInput("script name clashes with a run folder entry: %s" % sname)
    m = OUT_DENY.search(out)
    if m:
        raise BadInput("the run folder path names a tool or the repository (%r): the agent would see it; use a "
                       "neutral folder name" % m.group(0))
    text = task_text(out, sid, sname, a.lock_runner)
    rest = text.replace(out, "")
    if a.lock_runner:
        rest = rest.replace(a.lock_runner, "")
    m = TASK_DENY.search(rest)
    if m:
        raise BadInput("TASK.md would name an outside path or tool (%r); rename the skill, script or run folder"
                       % m.group(0))
    os.makedirs(out, exist_ok=True)
    dst = os.path.join(out, sid)
    shutil.copytree(skill, dst, ignore=lambda d, names: [n for n in names if n in SKIP_DIRS or n.endswith(".pyc")
                                                          or (os.path.abspath(d) == skill and n in SKIP_TOP)])
    shutil.copy2(a.script, os.path.join(out, sname))
    with open(os.path.join(out, "TASK.md"), "w", encoding="utf-8") as f:
        f.write(text)
    hashes = {"%s/%s" % (sid, r): sha256(os.path.join(dst, r)) for r in walk(dst)}
    hashes[sname] = sha256(os.path.join(out, sname))
    info = {"skill": sid, "script": sname, "episode": "%s/episodes/%s" % (sid, EP_ID),
            "created": ["%s/" % sid, sname, "TASK.md", "prompt.json"], "lock_runner": a.lock_runner,
            "made": time.strftime("%Y-%m-%dT%H:%M:%S"), "hashes": hashes}
    with open(os.path.join(out, "prompt.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    print("wrote %s (%d skill files, script %s)" % (os.path.join(out, "TASK.md"), len(hashes) - 1, sname))
    return 0


# ---------------------------------------------------------------- grade

def find_skill(run):
    pj = os.path.join(run, "prompt.json")
    if os.path.isfile(pj):
        try:
            with open(pj, encoding="utf-8") as f:
                info = json.load(f)
        except (OSError, ValueError) as e:
            raise BadInput("prompt.json unreadable: %s" % e)
        sid = info.get("skill")
        if sid and os.path.isfile(os.path.join(run, sid, "scripts", "check.py")):
            return sid, info
        raise BadInput("prompt.json names skill %r but %s/scripts/check.py is missing" % (sid, sid))
    found = [n for n in sorted(os.listdir(run)) if os.path.isfile(os.path.join(run, n, "SKILL.md"))
             and os.path.isfile(os.path.join(run, n, "scripts", "check.py"))]
    if len(found) != 1:
        raise BadInput("no prompt.json and %d skill folders in %s" % (len(found), run))
    return found[0], {"skill": found[0], "hashes": {}}


def agent_files(run):
    return [r for r in walk(run) if not r.startswith(".grade/") and r not in ("validate.json",)]


def made_files(files, hashes, sid):
    """The files the agent made: not in prompt.json's hashes (what prompt copied). Without hashes the skill's
    examples/ (the approved example episode it ships) is left out too."""
    return [r for r in files if r not in hashes and (hashes or not r.startswith(sid + "/examples/"))]


def _int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def read_counts(path):
    """{fail, allowed, caution, defects, unmeasured} of a scorecard json (check.py --json), or None. Rows marked
    defect count as defects, not as target fails or unmeasured target rows."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        res = d.get("result") or {}
        rows = [r for r in (d.get("rows") or []) if isinstance(r, dict) and r.get("defect")]
    except (OSError, ValueError, AttributeError):
        return None
    if _int(res.get("fail")) is None:
        return None
    defects = sum(1 for r in rows if r.get("verdict") == "fail")
    dunm = sum(1 for r in rows if r.get("verdict") == "unmeasured")
    return {"fail": res["fail"] - defects, "allowed": _int(res.get("allowed")) or 0,
            "caution": _int(res.get("caution")) or 0, "defects": defects,
            "unmeasured": max((_int(res.get("unmeasured")) or 0) - dunm, 0)}


def pick(cands, run, prefer):
    """The preferred relative path if present, else the newest candidate."""
    if prefer in cands:
        return prefer
    if not cands:
        return None
    return max(cands, key=lambda r: os.path.getmtime(os.path.join(run, r)))


COUNTS = ("fail", "allowed", "caution", "defects", "unmeasured")


def read_fail(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        n = (d.get("result") or {}).get("fail")
        return n if isinstance(n, int) and not isinstance(n, bool) else None
    except (OSError, ValueError, AttributeError):
        return None


def has_section_targets(skill):
    try:
        with open(os.path.join(skill, "format.json"), encoding="utf-8") as f:
            spec = json.load(f)
        return bool(((spec.get("rhythm") or {}).get("targets") or {}).get("by_section"))
    except (OSError, ValueError, AttributeError):
        return False


def measure_sections(head, check_py, skill, video, mdir, timeout):
    """A format with section targets (format.json rhythm.targets.by_section): measure the sections of the
    episode's timeline.json (beside the video) with the copy's scripts/check.py measure-sections into
    <mdir>/sections, which its score reads. Returns a note (None for a format without section targets); with no
    timeline or a failed run the section rows stay unmeasured (a fail)."""
    if not has_section_targets(skill):
        return None
    tl = os.path.join(os.path.dirname(video), "timeline.json")
    if not os.path.isfile(tl):
        return "no timeline.json beside the video (%s): the section rows stay unmeasured" % os.path.basename(
            os.path.dirname(video))
    p = subprocess.run(head + [sys.executable, "-I", check_py, "measure-sections", video, "--timeline", tl,
                               "--out", os.path.join(mdir, "sections")], cwd=skill, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        return "measure-sections exit %d: %s (the section rows stay unmeasured)" % (
            p.returncode, (p.stderr or p.stdout).strip()[-300:])
    return "sections measured from %s -> %s" % (os.path.basename(tl), os.path.join(mdir, "sections"))


def cmd_grade(a):
    run = os.path.abspath(a.run)
    if not os.path.isdir(run):
        raise BadInput("no run folder: %s" % a.run)
    sid, info = find_skill(run)
    skill = os.path.join(run, sid)
    ep = info.get("episode") or "%s/episodes/%s" % (sid, EP_ID)
    files = agent_files(run)
    checks = []

    def add(name, ok, detail):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        print("%s %s %s" % ("PASS" if ok else "FAIL", name, detail))

    hashes = info.get("hashes") or {}
    made = made_files(files, hashes, sid)
    webms = [r for r in made if r.endswith(".webm") and os.path.getsize(os.path.join(run, r)) > 0]
    video = pick(webms, run, ep + "/final.webm")
    add("video", video, video or "no non-empty *.webm made in the run folder (copied files do not count)")

    cards = [r for r in made if os.path.basename(r).startswith("scorecard") and r.endswith(".json")
             and read_fail(os.path.join(run, r)) is not None]
    card = pick(cards, run, ep + "/scorecard.json")
    cc = read_counts(os.path.join(run, card)) if card else None
    claimed = cc["fail"] if cc else None          # target fails, defect rows apart (as the rescore counts)
    add("scorecard", cc is not None and cc["fail"] <= cc["allowed"] and not cc["defects"] and not cc["unmeasured"],
        "%s says fail=%s allowed=%s defects=%s unmeasured=%s" % ((card,) + tuple(cc[k] if cc else None for k in
                                                                               ("fail", "allowed", "defects",
                                                                                "unmeasured"))) if card
        else "no scorecard*.json with result.fail made in the run folder")

    changed = []
    for rel, h in sorted(hashes.items()):
        inner = rel[len(sid) + 1:] if rel.startswith(sid + "/") else None
        if inner is None or not any(inner == p or (p.endswith("/") and inner.startswith(p)) for p in INTACT):
            continue
        p = os.path.join(run, rel)
        if not os.path.isfile(p) or sha256(p) != h:
            changed.append(rel)
    for rel in files:
        inner = rel[len(sid) + 1:] if rel.startswith(sid + "/") else None
        if inner and rel not in hashes and any(inner.startswith(p) for p in INTACT if p.endswith("/")):
            changed.append(rel)
    if hashes:
        add("measurer-intact", not changed, "changed: " + ", ".join(changed[:8]) if changed else
            "check, scorecard, reference/ and measure/ as copied")
    else:
        add("measurer-intact", False, "no prompt.json hashes to compare with")

    rescored = None
    check_py = os.path.join(skill, "scripts", "check.py")
    gdir = os.path.join(run, ".grade")
    os.makedirs(gdir, exist_ok=True)
    head = [a.lock_runner] if a.lock_runner else []
    mdir, detail = None, ""
    if a.measure == "reuse":
        base = os.path.dirname(card) if card else ep
        cand = [os.path.dirname(r) for r in made if r.endswith("/measure.json") and r.startswith(base + "/")]
        mdir = os.path.join(run, cand[0]) if cand else None
        if not mdir:
            detail = "no measure folder near %s to re-score" % base
    elif video:
        mdir = os.path.join(gdir, "measure")
        try:
            p = subprocess.run(head + [sys.executable, "-I", check_py, "measure", os.path.join(run, video),
                                       "--out", mdir], cwd=skill, stdin=subprocess.DEVNULL, capture_output=True,
                               text=True, timeout=a.timeout)
            if p.returncode != 0:
                detail = "measure exit %d: %s" % (p.returncode, (p.stderr or p.stdout).strip()[-300:])
                mdir = None
            else:
                note = measure_sections(head, check_py, skill, os.path.join(run, video), mdir, a.timeout)
                if note:
                    print("INFO %s" % note)
        except subprocess.TimeoutExpired:
            detail, mdir = "measure timed out after %ss" % a.timeout, None
    else:
        detail = "no video to measure"
    if mdir:
        out_json = os.path.join(gdir, "scorecard.json")
        p = subprocess.run([sys.executable, "-I", check_py, "score", mdir, "--json", out_json, "--lang", "en",
                            "-o", os.path.join(gdir, "scorecard.md")], cwd=skill, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=600)
        counts = read_counts(out_json) if p.returncode == 0 else None
        rescored = counts["fail"] if counts else None
        detail = ("re-scored %s with %s/scripts/check.py: fail=%d allowed=%d caution=%d defects=%d unmeasured=%d "
                  "(pass: fail <= allowed, no defect, no target row without a value)"
                  % ((os.path.relpath(mdir, run), sid) + tuple(counts[k] for k in COUNTS))
                  if counts else "score exit %d: %s" % (p.returncode, (p.stderr or p.stdout).strip()[-300:]))
    else:
        counts = None
    add("rescore", counts is not None and counts["fail"] <= counts["allowed"] and not counts["defects"]
        and not counts["unmeasured"], detail)

    hits = []
    for rel in files:
        if not rel.lower().endswith(SCAN_EXT) or rel == "prompt.json":
            continue
        p = os.path.join(run, rel)
        if rel in hashes and sha256(p) == hashes[rel]:
            continue
        if os.path.getsize(p) > SCAN_MAX:
            continue
        with open(p, encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f, 1):
                m = OUTSIDE.search(line)
                if m:
                    hits.append("%s:%d %s" % (rel, i, m.group(0)))
                    break
    add("outside-tools", not hits, "; ".join(hits[:8]) if hits else "no out-of-folder tool paths")

    ok = all(c["ok"] for c in checks)
    fail = rescored if rescored is not None else sum(1 for c in checks if not c["ok"])
    extra = {k: (counts[k] if counts else 0) for k in COUNTS[1:]}
    res = {"pass": ok, "fail": fail, **extra, "checks": checks, "skill": sid, "video": video, "scorecard": card,
           "claimed_fail": claimed, "rescored_fail": rescored, "measure": a.measure,
           "graded": time.strftime("%Y-%m-%dT%H:%M:%S")}
    with open(os.path.join(run, "validate.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print("VALIDATE %s fail=%d allowed=%d caution=%d defects=%d unmeasured=%d" % (
        ("PASS" if ok else "FAIL", fail) + tuple(extra[k] for k in COUNTS[1:])))
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="G4 independent run: prompt a fresh agent, then grade its run folder.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prompt", help="make a run folder with the skill copy, the script and TASK.md")
    p.add_argument("--skill", required=True)
    p.add_argument("--script", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--lock-runner", help="path that prefixes heavy commands (named in TASK.md)")
    g = sub.add_parser("grade", help="grade a run folder and write validate.json")
    g.add_argument("--run", required=True)
    g.add_argument("--measure", choices=("fresh", "reuse"), default="fresh",
                   help="fresh: measure the webm again with the copy (default); reuse: re-score the agent's measure")
    g.add_argument("--lock-runner", help="prefix for the measure command")
    g.add_argument("--timeout", type=int, default=3600, help="seconds for the measure command")
    a = ap.parse_args(argv)
    try:
        return cmd_prompt(a) if a.cmd == "prompt" else cmd_grade(a)
    except BadInput as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    except Refused as e:
        print("refused: %s" % e, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
