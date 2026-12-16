#!/usr/bin/env python3
"""gate - checks on a compiled format skill. g1: structure, leaks, defaults, absolute paths, licences, measurer version.

  python3 -I gate.py g1 <skill dir> [--refs DIR ...] [--transcripts FILE ...] [--leak-patterns FILE]
                     [--deny FILE] [--ngram 6] [--json out.json]

One line per check, `PASS|FAIL|WARN <item> <what>`, and the last line `G1 PASS|FAIL fail=N warn=M`.
  files      every required file of a compiled skill; SKILL.md headings in the fixed order (meta.lang)
  spec       spec.py validate format.json --sources sources.json exits 0
  leak-hash  no file of the skill has the sha256 of a file under --refs (symbolic links followed)
  leak-text  no run of --ngram words of a text file (*.md *.json *.js *.txt) is in a --transcripts sentence
             (any "text" string of the JSON) or a --leak-patterns line; a pattern line shorter than --ngram words
             is matched as it stands. Without --refs (leak-hash) or without --transcripts and --leak-patterns
             (leak-text) the check is not run and says so in a WARN line, never a silent PASS
  defaults   values still at src "default": WARN with the count and the paths (a person checks them)
  abs-path   no /home/, /Users/, C:\\ or ~/ in a text file; no --deny word (one per line, case ignored).
             Absolute paths are not checked under the top-level episodes/: episodes are the user's output (their
             measure.json records where the video was), not parts of the skill; validate.py prompt leaves them out of
             a copy. Denied words and the leak checks still read episodes/; the packaged example (examples/) is
             checked in full
  licences   runtime/fonts files match runtime/fonts/SHA256SUMS and OFL.txt is there; every runtime/vendor/* has a
             LICENSE; every sound, picture or font file under assets/ is in assets/assets.json with a licence;
             a music file under assets/ passes only with its rights recorded there (compile.py --music)
  measurer   measure/VERSION = format.json meta.made_with.measure = reference/targets.json measurer.version;
             measure/SHA256SUMS and runtime/SHA256SUMS match the files; measure/SOURCE exists, says the measurer had
             no uncommitted changes, and its sha256 lines match the measurer copy; the copy's content hash
             (compile.py measurer_content_sha256) equals SOURCE content_sha256 and, when SOURCE has one,
             expected_sha256 (the measurer that measured the targets); commit unknown (measurer not in git) with no
             expected_sha256 fails
  differs    PROVENANCE.md names three first-glance differences (WARN otherwise: packaging needs them)
Exit 0 no FAIL; 1 one FAIL or more; 2 not a skill folder or an unreadable input. Standard library only.

  python3 -I gate.py g2 <skill> --episode EP [--video FILE] [--reuse [--measure DIR]] [--out DIR]
      measures EP/final.webm|final.mp4 (or --video) afresh with the skill's scripts/check.py measure into
      OUT/measure, then scores it with the skill's scripts/check.py score (targets) and
      measure/scripts/shorts_kit.py score --profile <meta.profile> (defects); evidence in --out (EP/g2).
      --reuse scores an existing measurement (--measure, default EP/measure) instead; its measure.json must record
      the measurer version of the skill's copy (and, when it records one, the copy's content hash), else exit 2.
      A target row left unmeasured fails like a target miss. A format with section targets
      (rhythm.targets.by_section) also gets scripts/check.py measure-sections of EP/timeline.json into
      OUT/measure/sections, so its section rows count (no timeline: those rows are unmeasured and fail). Scorecard
      rows marked defect (the profile's true peak ceiling) are left to the measurer's defect score.
      The scorecard reads rows with reference samples in three levels (pass / caution / fail); allowed is the most
      rows a real reference fails when it is left out (scripts/check.py). PASS when fail <= allowed, defects 0 and
      unmeasured 0.
      Last line  G2 PASS|FAIL fail=<target fail rows> allowed=<k> caution=<caution rows> defects=<defect fail rows>
                 unmeasured=<target rows unmeasured>
  python3 -I gate.py g3 <skill> --episode EP [--frames a:b] [--timeline F] [--scene F] [--out DIR]
      renders frames a..b-1 (default 0:90) of EP/timeline.json + EP/scene.js twice with the skill's
      scripts/render.js hash (a fresh browser each) and compares the sha256 of every captured PNG frame (before
      encoding); run1.sha256, run2.sha256, g3.txt in --out (EP/g3). VF_G3_RENDER replaces "node scripts/render.js".
      Last line  G3 PASS|FAIL mismatched=<n>
  python3 -I gate.py g4 <run dir>
      reads <run>/validate.json of validate.py grade ({"pass": bool, "fail": int, "allowed": int, "caution": int,
      "defects": int, "unmeasured": int, "checks": [{name, ok, detail}]}): PASS when it says pass and every check
      passed (validate.py's rescore: fail <= allowed, defects 0, unmeasured 0).
      Last line  G4 PASS|FAIL fail=<n> allowed=<k> caution=<m> defects=<d> unmeasured=<u>
  python3 -I gate.py g5 <skill> [--approval record.json]
      passes on round.py's record.json of a final round (round-record/1) by.kind human, answer not none (or
      {"by": {"kind": "human"}, "approved": true}). No record or a stand-in's: G5 PENDING human (exit 1).
  python3 -I gate.py all <skill> [--episode EP] [--run DIR] [--approval F] [g1 options] [--frames a:b] [--json F]
      g1..g5 in one table (gate, verdict, last line); gates.json (default EP/gates.json, else RUN/gates.json).
      Last line  ALL PASS|FAIL <passed>/5; exit 0 only when all five pass, 2 when a gate row is ERROR.
g2..g5 exit 0 PASS, 1 FAIL or PENDING, 2 unreadable input or a run that could not be made.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TEXT_EXT = (".md", ".json", ".js", ".txt")
PATH_EXT = TEXT_EXT + (".py", ".mjs", ".html", ".css", ".tmpl")
MEDIA_EXT = {".wav", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg",
             ".ttf", ".otf", ".woff", ".woff2", ".mp4", ".webm", ".mov"}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac"}
ABS = re.compile(r"/home/|/Users/|(?<![A-Za-z0-9])[A-Z]:(?:\\){1,2}[A-Za-z0-9_ .-]{2,}\\|(?<![\w.])~/")
SKIP = {"__pycache__", "node_modules"}


class BadInput(Exception):
    pass


def compile_mod():
    spec = importlib.util.spec_from_file_location("vf_compile", os.path.join(HERE, "compile.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def walk(root):
    out = []
    for d, dirs, fs in os.walk(root, followlinks=True):
        dirs[:] = sorted(x for x in dirs if x not in SKIP)
        out += [os.path.join(d, n) for n in sorted(fs)]
    return out


def rel(p, root):
    return os.path.relpath(p, root).replace(os.sep, "/")


def read_text(p):
    with open(p, encoding="utf-8", errors="replace") as f:
        return f.read()


def words(s):
    return re.findall(r"\w+", s.lower())


def measure_source_problems(ms, C=None):
    """[(problem)] comparing measure/SOURCE (written at assembly: commit, uncommitted_changes, sha256 of each copied
    file, content_sha256 of the copy, expected_sha256 of the measurer that measured the targets) with the copy.
    The content hash is compile.py's measurer_content_sha256 (contract in compile.py's module text)."""
    C = C or compile_mod()
    src = os.path.join(ms, "SOURCE")
    if not os.path.isfile(src):
        return ["measure/SOURCE missing (the measurer copy has no record of where it came from)"]
    probs, listed = [], {}
    commit, content, expected = None, None, None
    for ln in read_text(src).splitlines():
        parts = ln.split()
        if ln.startswith("uncommitted_changes ") and parts[1:] != ["no"] and parts[1:] != ["unknown"]:
            probs.append("measure/SOURCE: the measurer had uncommitted changes when it was copied (%s)" % ln.strip())
        elif ln.startswith("sha256 ") and len(parts) == 3:
            listed[parts[2]] = parts[1]
        elif ln.startswith("commit ") and len(parts) >= 2:
            commit = parts[1]
        elif ln.startswith("content_sha256 ") and len(parts) >= 2:
            content = parts[1]
        elif ln.startswith("expected_sha256 ") and len(parts) >= 2 and parts[1] != "none":
            expected = (parts[1], " ".join(parts[3:]) if parts[2:3] == ["from"] else "?")
    have = C.measurer_content_sha256(ms)
    if content is None:
        probs.append("measure/SOURCE has no content_sha256 line (assembled before content hashing: compile again)")
    elif content != have:
        probs.append("measure/ content hash %s differs from content_sha256 %s in measure/SOURCE (the copy changed)"
                     % (have, content))
    if expected and expected[0] != have:
        probs.append("measure/ content hash %s differs from expected_sha256 %s (from %s): not the measurer that "
                     "measured the targets" % (have, expected[0], expected[1]))
    if commit in (None, "unknown") and not expected:
        probs.append("measure/SOURCE: commit unknown (the measurer was not in git) and no expected_sha256 to compare "
                     "the copy with; compile with --measured-with or --measurer-hash")
    for name, h in listed.items():
        p = os.path.join(ms, name)
        if not os.path.isfile(p):
            probs.append("measure/%s listed in measure/SOURCE but missing" % name)
        elif sha256(p) != h:
            probs.append("measure/%s differs from the copy recorded in measure/SOURCE" % name)
    for p in walk(ms):
        r = rel(p, ms)
        if r not in listed and r not in ("SOURCE", "SHA256SUMS"):
            probs.append("measure/%s is not in measure/SOURCE" % r)
    return probs


def sums_ok(root, sums_file, skip_top=("SHA256SUMS",)):
    """[(problem)] comparing a SHA256SUMS file with the files under root."""
    probs, listed = [], {}
    for ln in read_text(sums_file).splitlines():
        if ln.strip():
            h, name = ln.split(None, 1)
            listed[name.strip().lstrip("*")] = h
    for name, h in listed.items():
        p = os.path.join(root, name)
        if not os.path.isfile(p):
            probs.append("%s listed but missing" % name)
        elif sha256(p) != h:
            probs.append("%s differs from its sha256" % name)
    for p in walk(root):
        r = rel(p, root)
        if r not in listed and r not in skip_top:
            probs.append("%s not listed" % r)
    return probs


def transcript_sentences(p):
    out = []

    def dig(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k == "text" and isinstance(v, str):
                    out.append(v)
                else:
                    dig(v)
        elif isinstance(o, list):
            for v in o:
                dig(v)
    try:
        with open(p, encoding="utf-8") as f:
            dig(json.load(f))
    except (OSError, ValueError) as e:
        raise BadInput("cannot read transcript %s: %s" % (p, e))
    return out


def g1(skill, a):
    C = compile_mod()
    lines = []

    def add(verdict, item, what):
        lines.append({"verdict": verdict, "item": item, "what": what})

    fmt = os.path.join(skill, "format.json")
    if not os.path.isdir(skill) or not os.path.isfile(fmt):
        raise BadInput("%s is not a format skill folder (no format.json)" % skill)
    try:
        with open(fmt, encoding="utf-8") as f:
            spec = json.load(f)
        meta = spec["meta"]
    except (OSError, ValueError, KeyError) as e:
        raise BadInput("cannot read format.json: %s" % e)
    lang = "ko" if meta.get("lang", "ko") == "ko" else "en"
    files = walk(skill)

    # 1 files and SKILL.md order
    missing = [r for r in C.REQUIRED if not os.path.isfile(os.path.join(skill, r))]
    fam = meta.get("engine", {}).get("family")
    if fam and not os.path.isdir(os.path.join(skill, "runtime", fam)):
        missing.append("runtime/%s/" % fam)
    for r in missing:
        add("FAIL", "files", "missing %s" % r)
    sk = os.path.join(skill, "SKILL.md")
    if os.path.isfile(sk):
        heads = [re.sub(r"^#+\s*", "", ln).strip() for ln in read_text(sk).splitlines() if re.match(r"^#{2,3} ", ln)]
        if heads != C.SECTIONS[lang]:
            add("FAIL", "files", "SKILL.md headings are not in the fixed order: %s" % " / ".join(heads))
    if not missing and os.path.isfile(sk) and not any(x["item"] == "files" for x in lines):
        add("PASS", "files", "%d required files, SKILL.md in the fixed order (%s)" % (len(C.REQUIRED), lang))

    # 2 spec
    src = os.path.join(skill, "sources.json")
    p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "spec.py"), "validate", fmt] +
                       (["--sources", src] if os.path.isfile(src) else []), capture_output=True, text=True,
                       stdin=subprocess.DEVNULL)
    if p.returncode == 0 and os.path.isfile(src):
        add("PASS", "spec", "format.json and sources.json validate")
    else:
        last = (p.stdout.strip().splitlines() or [p.stderr.strip()])[-1] if p.returncode else "no sources.json"
        add("FAIL", "spec", "spec.py validate: %s" % last)

    # 3 leaks: hashes
    if a.refs:
        ref_hash = {}
        for d in a.refs:
            if not os.path.isdir(d):
                raise BadInput("--refs: no such folder %s" % d)
            for f in walk(d):
                if os.path.isfile(f):
                    ref_hash.setdefault(sha256(f), f)
        hits = [(rel(f, skill), ref_hash[h]) for f in files if os.path.isfile(f) and (h := sha256(f)) in ref_hash]
        for r, ref in hits:
            add("FAIL", "leak-hash", "%s has the sha256 of a reference file (%s)" % (r, os.path.basename(ref)))
        if not hits:
            add("PASS", "leak-hash", "no file matches the %d reference files" % len(ref_hash))
    else:
        add("WARN", "leak-hash", "레퍼런스 누출 검사를 하지 못했다 (no --refs): could not check for reference files")
    # leaks: text
    grams, short = set(), []
    n = a.ngram
    sentences = []
    for t in a.transcripts or []:
        sentences += transcript_sentences(t)
    if a.leak_patterns:
        try:
            pats = [ln.strip() for ln in read_text(a.leak_patterns).splitlines() if ln.strip() and not ln.startswith("#")]
        except OSError as e:
            raise BadInput("cannot read --leak-patterns: %s" % e)
        for ln in pats:
            if len(words(ln)) >= n:
                sentences.append(ln)
            else:
                short.append(ln.lower())
    for s in sentences:
        w = words(s)
        grams.update(tuple(w[i:i + n]) for i in range(len(w) - n + 1))
    if grams or short:
        hits = 0
        for f in files:
            if not f.endswith(TEXT_EXT) or "/runtime/vendor/" in f.replace(os.sep, "/"):
                continue
            for i, ln in enumerate(read_text(f).splitlines(), 1):
                w = words(ln)
                found = next((g for g in (tuple(w[j:j + n]) for j in range(len(w) - n + 1)) if g in grams), None)
                low = ln.lower()
                pat = next((s for s in short if s in low), None)
                if found or pat:
                    hits += 1
                    add("FAIL", "leak-text", "%s:%d: %s" % (rel(f, skill), i, " ".join(found) if found else pat))
        if not hits:
            add("PASS", "leak-text", "no %d-word run of %d sentences and no %d short pattern in the text files"
                % (n, len(sentences), len(short)))
    else:
        add("WARN", "leak-text", "레퍼런스 누출 검사를 하지 못했다 (no --transcripts or --leak-patterns): "
                                    "could not check for reference text")

    # 4 defaults
    try:
        with open(src, encoding="utf-8") as f:
            sources = json.load(f)
    except (OSError, ValueError):
        sources = {}
    defaults = sorted(k for k, e in sources.items() if isinstance(e, dict) and e.get("src") == "default")
    if defaults:
        add("WARN", "default", "%d values left at default (a person checks them): %s" % (len(defaults), ", ".join(defaults)))
    else:
        add("PASS", "default", "no value left at default")

    # 5 absolute paths, denied words
    deny = []
    if a.deny:
        try:
            deny = [ln.strip().lower() for ln in read_text(a.deny).splitlines() if ln.strip() and not ln.startswith("#")]
        except OSError as e:
            raise BadInput("cannot read --deny: %s" % e)
    bad = 0
    for f in files:
        r = rel(f, skill)
        for d in deny:
            if d in r.lower():
                bad += 1
                add("FAIL", "abs-path", "%s: file name has a denied word" % r)
        if not f.endswith(PATH_EXT) and os.path.basename(f) not in ("SHA256SUMS", "ENGINE", "VERSION"):
            continue
        if "/runtime/vendor/" in f.replace(os.sep, "/"):
            continue
        episode = r.startswith("episodes/")      # the user's output: machine paths allowed, denied words are not
        for i, ln in enumerate(read_text(f).splitlines(), 1):
            m = None if episode else ABS.search(ln)
            if m:
                bad += 1
                add("FAIL", "abs-path", "%s:%d: absolute path %r" % (r, i, m.group(0)))
            low = ln.lower()
            for d in deny:
                if d in low:
                    bad += 1
                    add("FAIL", "abs-path", "%s:%d: denied word" % (r, i))
    if not bad:
        add("PASS", "abs-path", "no absolute path%s" % (" and none of %d denied words" % len(deny) if deny else ""))

    # 6 licences
    lic_bad = 0
    fonts = os.path.join(skill, "runtime", "fonts")
    if os.path.isdir(fonts):
        if not os.path.isfile(os.path.join(fonts, "OFL.txt")):
            lic_bad += 1
            add("FAIL", "licences", "runtime/fonts/OFL.txt is missing")
        sums = os.path.join(fonts, "SHA256SUMS")
        if not os.path.isfile(sums):
            lic_bad += 1
            add("FAIL", "licences", "runtime/fonts/SHA256SUMS is missing")
        else:
            listed = {}
            for ln in read_text(sums).splitlines():
                if ln.strip():
                    h, nm = ln.split(None, 1)
                    listed[nm.strip()] = h
            for nm in sorted(os.listdir(fonts)):
                if os.path.splitext(nm)[1].lower() in MEDIA_EXT:
                    if nm not in listed or sha256(os.path.join(fonts, nm)) != listed[nm]:
                        lic_bad += 1
                        add("FAIL", "licences", "runtime/fonts/%s does not match runtime/fonts/SHA256SUMS" % nm)
    vendor = os.path.join(skill, "runtime", "vendor")
    if os.path.isdir(vendor):
        for nm in sorted(os.listdir(vendor)):
            if os.path.isdir(os.path.join(vendor, nm)) and not os.path.isfile(os.path.join(vendor, nm, "LICENSE")):
                lic_bad += 1
                add("FAIL", "licences", "runtime/vendor/%s has no LICENSE" % nm)
    try:
        with open(os.path.join(skill, "assets", "assets.json"), encoding="utf-8") as f:
            listed_assets = {e.get("file"): e for e in json.load(f).get("assets", [])}
    except (OSError, ValueError):
        listed_assets = {}
    for f in files:
        r = rel(f, skill)
        if not r.startswith("assets/"):
            continue
        ext = os.path.splitext(r)[1].lower()
        if ext in AUDIO_EXT and not r.startswith("assets/sfx/") and not (listed_assets.get(r) or {}).get("license"):
            lic_bad += 1
            add("FAIL", "licences", "%s: a music file with no rights record in assets/assets.json" % r)
        elif ext in MEDIA_EXT and not (listed_assets.get(r) or {}).get("license"):
            lic_bad += 1
            add("FAIL", "licences", "%s has no licence in assets/assets.json" % r)
    if not lic_bad:
        add("PASS", "licences", "fonts match their record with OFL.txt, vendor folders have a LICENSE, assets have licences")

    # 7 measurer version and pinned copies
    mv_bad = 0
    try:
        mver = read_text(os.path.join(skill, "measure", "VERSION")).strip()
    except OSError:
        mver = None
    made = (meta.get("made_with") or {}).get("measure")
    try:
        with open(os.path.join(skill, "reference", "targets.json"), encoding="utf-8") as f:
            tver = (json.load(f).get("measurer") or {}).get("version")
    except (OSError, ValueError):
        tver = None
    if not (mver and mver == made == tver):
        mv_bad += 1
        add("FAIL", "measurer", "measure/VERSION %s, format.json made_with.measure %s, targets.json measurer %s must be equal"
            % (mver, made, tver))
    for d in ("measure", "runtime"):
        sf = os.path.join(skill, d, "SHA256SUMS")
        if not os.path.isfile(sf):
            continue
        for prob in sums_ok(os.path.join(skill, d), sf):
            mv_bad += 1
            add("FAIL", "measurer", "%s/SHA256SUMS: %s" % (d, prob))
    for prob in measure_source_problems(os.path.join(skill, "measure"), C):
        mv_bad += 1
        add("FAIL", "measurer", prob)
    if not mv_bad:
        add("PASS", "measurer", "measurer %s everywhere; measure/ matches measure/SOURCE (committed measurer); measure/ and "
            "runtime/ match their SHA256SUMS" % mver)

    # 8 three differences
    prov = os.path.join(skill, "PROVENANCE.md")
    t = read_text(prov) if os.path.isfile(prov) else ""
    if "없음 — 포장 전에 필요" in t or "none — needed before packaging" in t or not t:
        add("WARN", "differs", "PROVENANCE.md has no three first-glance differences (packaging needs them)")
    else:
        add("PASS", "differs", "three first-glance differences are written")
    return lines


def result(gate, verdict, last, lines, **extra):
    """One gate's outcome: printed lines, the last line, the exit code (0 PASS, 1 anything else)."""
    return dict({"gate": gate, "verdict": verdict, "last": last, "lines": lines, "code": 0 if verdict == "PASS" else 1},
                **extra)


def run_g1(a):
    lines = g1(a.skill, a)
    nf = sum(1 for ln in lines if ln["verdict"] == "FAIL")
    nw = sum(1 for ln in lines if ln["verdict"] == "WARN")
    verdict = "PASS" if nf == 0 else "FAIL"
    return result("g1", verdict, "G1 %s fail=%d warn=%d" % (verdict, nf, nw),
                  ["%s %s %s" % (ln["verdict"], ln["item"], ln["what"]) for ln in lines], fail=nf, warn=nw, items=lines)


def skill_spec(skill):
    fmt = os.path.join(skill, "format.json")
    if not os.path.isdir(skill) or not os.path.isfile(fmt):
        raise BadInput("%s is not a format skill folder (no format.json)" % skill)
    try:
        with open(fmt, encoding="utf-8") as f:
            spec = json.load(f)
        spec["meta"]["canvas"]["fps"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise BadInput("cannot read format.json: %s" % e)
    return fmt, spec


def episode_dir(a):
    if not a.episode or not os.path.isdir(a.episode):
        raise BadInput("--episode: no such episode folder %s" % a.episode)
    return os.path.abspath(a.episode)


def tail(p):
    return " | ".join((p.stdout + p.stderr).strip().splitlines()[-3:])


def run_g2(a):
    """The trial episode scored with the skill's own scripts: scripts/check.py score (targets, reference/targets.json)
    and measure/scripts/shorts_kit.py score (the profile's defect standards), on a fresh scripts/check.py measure of
    the final video (or, with --reuse, on an existing measurement made by the skill's measurer copy)."""
    skill = os.path.abspath(a.skill)
    _, spec = skill_spec(skill)
    check = os.path.join(skill, "scripts", "check.py")
    kit = os.path.join(skill, "measure", "scripts", "shorts_kit.py")
    for p in (check, kit):
        if not os.path.isfile(p):
            raise BadInput("the skill has no %s" % os.path.relpath(p, skill))
    ep = episode_dir(a)
    out = os.path.abspath(a.out or os.path.join(ep, "g2"))
    os.makedirs(out, exist_ok=True)
    lines = []
    if getattr(a, "reuse", False):
        mdir = os.path.abspath(a.measure or os.path.join(ep, "measure"))
        reuse_check(skill, mdir)
        lines.append("INFO reused %s (measured with the skill's measurer copy)" % mdir)
    else:
        video = a.video or next((os.path.join(ep, n) for n in ("final.webm", "final.mp4")
                                 if os.path.isfile(os.path.join(ep, n))), None)
        if not video or not os.path.isfile(video):
            raise BadInput("no final video (final.webm, final.mp4 or --video) in %s to measure (an existing "
                           "measurement is used only with --reuse)" % ep)
        mdir = os.path.join(out, "measure")
        if a.measure:
            lines.append("INFO --measure %s ignored without --reuse" % a.measure)
        p = subprocess.run([sys.executable, "-I", check, "measure", video, "--out", mdir], capture_output=True,
                           text=True, stdin=subprocess.DEVNULL)
        if p.returncode != 0 or not os.path.isfile(os.path.join(mdir, "measure.json")):
            raise BadInput("scripts/check.py measure failed (exit %d): %s" % (p.returncode, tail(p)))
        lines.append("INFO measured %s -> %s" % (os.path.basename(video), mdir))
        if (((spec.get("rhythm") or {}).get("targets") or {}).get("by_section")):
            # a long format with section targets: measure the sections too, so the section rows are scored
            tl = os.path.join(ep, "timeline.json")
            if not os.path.isfile(tl):
                lines.append("INFO no %s: the section rows stay unmeasured" % tl)
            else:
                p = subprocess.run([sys.executable, "-I", check, "measure-sections", video, "--timeline", tl, "--out",
                                    os.path.join(mdir, "sections")], capture_output=True, text=True,
                                   stdin=subprocess.DEVNULL)
                if p.returncode != 0:
                    raise BadInput("scripts/check.py measure-sections failed (exit %d): %s" % (p.returncode, tail(p)))
                lines.append("INFO measured the sections of %s -> %s" % (os.path.basename(tl), os.path.join(mdir, "sections")))
    sc_json = os.path.join(out, "scorecard.json")
    p = subprocess.run([sys.executable, "-I", check, "score", mdir, "-o", os.path.join(out, "scorecard.md"),
                        "--json", sc_json], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if p.returncode != 0:
        raise BadInput("scripts/check.py score failed (exit %d): %s" % (p.returncode, tail(p)))
    try:
        with open(sc_json, encoding="utf-8") as f:
            card = json.load(f)
        rows = card["rows"]
    except (OSError, ValueError, KeyError) as e:
        raise BadInput("cannot read the scorecard %s: %s" % (sc_json, e))
    # rows marked defect (the profile's true peak ceiling, stricter than the target) are the profile's defect
    # standards: counted below from the measurer's own score, not twice
    for r in rows:
        if r.get("defect"):
            lines.append("INFO profile row %s %s (%s): %s, counted with the defects" % (
                r.get("metric"), r.get("measured"), r.get("target"), r.get("verdict")))
    rows = [r for r in rows if not r.get("defect")]
    n = card.get("result") or {}
    allowed = n.get("allowed") if isinstance(n.get("allowed"), int) and not isinstance(n.get("allowed"), bool) else 0
    fails = [r for r in rows if r.get("verdict") == "fail"]
    cautions = [r for r in rows if r.get("verdict") == "caution"]
    for r in fails:
        lines.append("%s target %s %s not in %s%s" % (
            "FAIL" if len(fails) > allowed else "ALLOWED", r.get("metric"), r.get("measured"),
            json.dumps(r.get("target")), " (outside the prediction interval %s)" % json.dumps(r["pi"]) if r.get("pi") else ""))
    for r in cautions:
        lines.append("CAUTION target %s %s not in %s%s" % (
            r.get("metric"), r.get("measured"), json.dumps(r.get("target")),
            " (inside the prediction interval %s)" % json.dumps(r["pi"]) if r.get("pi") else " (fewer than 3 references)"))
    unmeasured = [r for r in rows if r.get("verdict") == "unmeasured" and r.get("target") is not None]
    for r in unmeasured:
        lines.append("FAIL unmeasured %s has a target %s but no measured value" % (r.get("metric"),
                                                                                  json.dumps(r.get("target"))))
    lines.append("INFO scorecard pass=%s caution=%s fail=%s allowed=%s no_target=%s unmeasured=%s (%s)" % (
        n.get("pass"), n.get("caution"), n.get("fail"), n.get("allowed"), n.get("no_target"), n.get("unmeasured"),
        os.path.join(out, "scorecard.md")))
    d_md = os.path.join(out, "defects.md")
    cmd = [sys.executable, "-I", kit, "score", mdir, "--profile", spec["meta"].get("profile", "auto"), "-o", d_md]
    if spec["meta"].get("length") == "long":
        cmd += ["--length", "long"]
    p = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    d_json = os.path.splitext(d_md)[0] + ".json"
    try:
        if p.returncode != 0:
            raise ValueError("exit %d: %s" % (p.returncode, tail(p)))
        with open(d_json, encoding="utf-8") as f:
            urows = json.load(f)["universal"]
    except (OSError, ValueError, KeyError) as e:
        raise BadInput("measure/scripts/shorts_kit.py score failed: %s" % e)
    defects = [r for r in urows if r.get("verdict") == "fail"]
    for r in defects:
        lines.append("FAIL defect %s %s: %s (standard %s)" % (r.get("group"), r.get("name"), r.get("value"), r.get("standard")))
    lines.append("INFO defects profile=%s rows=%d (%s)" % (spec["meta"].get("profile"), len(urows), d_md))
    verdict = "PASS" if len(fails) <= allowed and not defects and not unmeasured else "FAIL"
    return result("g2", verdict, "G2 %s fail=%d allowed=%d caution=%d defects=%d unmeasured=%d" % (
        verdict, len(fails), allowed, len(cautions), len(defects), len(unmeasured)), lines,
                  fail=len(fails), allowed=allowed, caution=len(cautions), defects=len(defects),
                  unmeasured=len(unmeasured))


def reuse_check(skill, mdir):
    """--reuse: mdir/measure.json must have been measured by the skill's measurer copy (same version, and the same
    content hash when the measurement records one)."""
    p = os.path.join(mdir, "measure.json")
    try:
        with open(p, encoding="utf-8") as f:
            m = json.load(f)
    except (OSError, ValueError) as e:
        raise BadInput("--reuse: cannot read %s: %s" % (p, e))
    st = m.get("measurer") if isinstance(m, dict) else None
    if not isinstance(st, dict) or not st.get("version"):
        raise BadInput("--reuse: %s records no measurer version (measure again without --reuse)" % p)
    have = read_text(os.path.join(skill, "measure", "VERSION")).strip()
    if st["version"] != have:
        raise BadInput("--reuse: %s was measured with measurer %s, the skill's copy is %s (measure again without "
                       "--reuse)" % (p, st["version"], have))
    h = st.get("content_sha256")
    if h is not None:
        copy = compile_mod().measurer_content_sha256(os.path.join(skill, "measure"))
        if h != copy:
            raise BadInput("--reuse: %s records measurer content hash %s, the skill's copy is %s (measure again "
                           "without --reuse)" % (p, h, copy))


def frames_arg(s):
    """'a:b' -> (a, b), frames a..b-1 at the canvas fps."""
    m = re.fullmatch(r"\s*(\d+)\s*:\s*(\d+)\s*", s or "")
    if not m or int(m.group(2)) <= int(m.group(1)):
        raise BadInput("--frames: expected a:b with a < b (frame numbers), got %r" % s)
    return int(m.group(1)), int(m.group(2))


def read_hashes(p):
    with open(p, encoding="utf-8") as f:
        return [ln.strip() for ln in f if ln.strip()]


def compare_hashes(run1, run2):
    """Frames (as text) whose hash differs between two '<frame> <sha256>' lists, or that only one run has."""
    d1 = dict(ln.split(None, 1) for ln in run1)
    d2 = dict(ln.split(None, 1) for ln in run2)
    return sorted((f for f in set(d1) | set(d2) if d1.get(f) != d2.get(f)), key=lambda f: (len(f), f))


def run_g3(a):
    """Render the same timeline twice (each run a fresh browser) with the skill's scripts/render.js hash and compare
    the sha256 of each captured PNG frame (before encoding). VF_G3_RENDER replaces 'node <skill>/scripts/render.js'
    (a command line, split like a shell would) for tests."""
    skill = os.path.abspath(a.skill)
    fmt, spec = skill_spec(skill)
    ep = episode_dir(a)
    f0, f1 = frames_arg(a.frames or "0:90")
    fps = spec["meta"]["canvas"]["fps"]
    tl = os.path.abspath(a.timeline or os.path.join(ep, "timeline.json"))
    scene = os.path.abspath(a.scene or os.path.join(ep, "scene.js"))
    for p, what in ((tl, "timeline"), (scene, "scene code")):
        if not os.path.isfile(p):
            raise BadInput("no %s %s (give --timeline / --scene)" % (what, p))
    import shlex
    render = shlex.split(os.environ["VF_G3_RENDER"]) if os.environ.get("VF_G3_RENDER") else \
        ["node", os.path.join(skill, "scripts", "render.js")]
    out = os.path.abspath(a.out or os.path.join(ep, "g3"))
    os.makedirs(out, exist_ok=True)
    runs = []
    for k in (1, 2):
        dst = os.path.join(out, "run%d.sha256" % k)
        cmd = render + ["hash", "--spec", fmt, "--timeline", tl, "--scene", scene, "--from", repr(f0 / fps),
                        "--to", repr(f1 / fps), "--out", dst]
        p = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if p.returncode != 0 or not os.path.isfile(dst):
            raise BadInput("render run %d failed (exit %d): %s" % (k, p.returncode, tail(p)))
        runs.append(read_hashes(dst))
    if not runs[0] or not runs[1]:
        raise BadInput("a render run gave no frame hashes")
    bad = compare_hashes(*runs)
    lines = ["INFO frames %d:%d at %s fps, run1 %d frames, run2 %d frames (%s)" % (f0, f1, fps, len(runs[0]),
                                                                                 len(runs[1]), out)]
    lines += ["FAIL frame %s differs between the two renders" % f for f in bad[:20]]
    verdict = "PASS" if not bad else "FAIL"
    last = "G3 %s mismatched=%d" % (verdict, len(bad))
    with open(os.path.join(out, "g3.txt"), "w", encoding="utf-8") as f:
        f.write(last + "\n")
    return result("g3", verdict, last, lines, mismatched=len(bad))


def run_g4(a):
    """<run>/validate.json written by validate.py grade: {"pass": bool, "fail": int, "checks": [{name, ok, detail}]}."""
    p = os.path.join(a.run or "", "validate.json")
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        raise BadInput("cannot read %s: %s" % (p, e))
    if not isinstance(d, dict) or not isinstance(d.get("pass"), bool) or not isinstance(d.get("checks", []), list):
        raise BadInput("%s: expected {\"pass\": bool, \"fail\": int, \"checks\": [...]}" % p)
    lines, bad = [], 0
    for c in d.get("checks", []):
        c = c if isinstance(c, dict) else {}
        ok = c.get("ok") is True
        bad += 0 if ok else 1
        lines.append("%s check %s %s" % ("PASS" if ok else "FAIL", c.get("name"), c.get("detail", "")))
    verdict = "PASS" if d["pass"] and not bad else "FAIL"
    if d["pass"] and verdict == "FAIL":
        lines.append("FAIL validate.json says pass but a check failed (fail=%s)" % d.get("fail"))

    def count(k):
        v = d.get(k)
        return v if isinstance(v, int) and not isinstance(v, bool) else 0
    c = {k: count(k) for k in ("fail", "allowed", "caution", "defects", "unmeasured")}
    return result("g4", verdict, "G4 %s fail=%d allowed=%d caution=%d defects=%d unmeasured=%d" % (
        verdict, c["fail"], c["allowed"], c["caution"], c["defects"], c["unmeasured"]), lines, **c)


def run_g5(a):
    """A person's approval of the finished trial episode: round.py's record.json (round-record/1) of a final round
    with by.kind human and an answer other than none, or {"by": {"kind": "human"}, "approved": true}."""
    if not a.approval:
        return result("g5", "PENDING", "G5 PENDING human", ["PENDING no approval record (--approval record.json)"])
    try:
        with open(a.approval, encoding="utf-8") as f:
            rec = json.load(f)
    except (OSError, ValueError) as e:
        raise BadInput("cannot read --approval %s: %s" % (a.approval, e))
    if not isinstance(rec, dict):
        raise BadInput("--approval %s: expected a JSON object" % a.approval)
    by = rec.get("by")
    kind = by.get("kind") if isinstance(by, dict) else by
    name = (by.get("name") if isinstance(by, dict) else None) or "-"
    if kind != "human":
        return result("g5", "PENDING", "G5 PENDING human",
                      ["PENDING the record is by %r, not a person (a stand-in's approval does not pass)" % kind])
    if rec.get("schema") == "round-record/1" and rec.get("kind") != "final":
        return result("g5", "FAIL", "G5 FAIL", ["FAIL round %s is a %r round, not the finished episode (final)"
                                                % (rec.get("round"), rec.get("kind"))])
    atype = (rec.get("answer") or {}).get("type") if isinstance(rec.get("answer"), dict) else None
    if atype == "none" or rec.get("approved") is False:
        note = (rec.get("answer") or {}).get("note") if isinstance(rec.get("answer"), dict) else rec.get("note")
        return result("g5", "FAIL", "G5 FAIL", ["FAIL not approved: %s" % (note or "-")])
    if rec.get("schema") != "round-record/1" and rec.get("approved") is not True:
        raise BadInput("--approval %s: neither a round-record/1 nor {\"approved\": true}" % a.approval)
    return result("g5", "PASS", "G5 PASS", ["PASS approved by a person (%s, round %s)" % (name, rec.get("round", "-"))])


GATES = {"g1": run_g1, "g2": run_g2, "g3": run_g3, "g4": run_g4, "g5": run_g5}


def run_all(a):
    rows = []
    for g, fn in GATES.items():
        if g in ("g2", "g3") and not a.episode:
            rows.append(result(g, "NOT RUN", "%s NOT RUN (no --episode)" % g.upper(), []))
            continue
        if g == "g4" and not a.run:
            rows.append(result(g, "NOT RUN", "G4 NOT RUN (no --run)", []))
            continue
        try:
            rows.append(fn(a))
        except BadInput as e:
            rows.append(result(g, "ERROR", "%s ERROR %s" % (g.upper(), e), []))
    return rows


def add_g1_opts(g):
    g.add_argument("--refs", nargs="+")
    g.add_argument("--transcripts", nargs="+")
    g.add_argument("--leak-patterns")
    g.add_argument("--deny")
    g.add_argument("--ngram", type=int, default=6)


def add_ep_opts(g, gate):
    g.add_argument("--episode", required=gate != "all")
    if gate in ("g2", "all"):
        g.add_argument("--measure", help="with --reuse: the measure folder to reuse (default <episode>/measure)")
        g.add_argument("--video", help="final video to measure (default <episode>/final.webm or final.mp4)")
        g.add_argument("--reuse", action="store_true",
                       help="score an existing measurement instead of measuring again (its measurer must be the "
                            "skill's copy)")
    if gate in ("g3", "all"):
        g.add_argument("--frames", default="0:90", help="frame range a:b (default 0:90)")
        g.add_argument("--timeline")
        g.add_argument("--scene")
    if gate != "all":
        g.add_argument("--out", help="evidence folder (default <episode>/%s)" % gate)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Gate checks on a compiled format skill (see the module text).")
    sub = ap.add_subparsers(dest="gate", required=True)
    g = sub.add_parser("g1", help="structure, leaks, defaults, absolute paths, licences, measurer version")
    g.add_argument("skill")
    add_g1_opts(g)
    g.add_argument("--json")
    for name, what in (("g2", "trial episode scored with the skill's own measurer copy"),
                       ("g3", "two renders give the same frame hashes")):
        g = sub.add_parser(name, help=what)
        g.add_argument("skill")
        add_ep_opts(g, name)
    g = sub.add_parser("g4", help="the independent run's validate.json")
    g.add_argument("run")
    g = sub.add_parser("g5", help="a person's approval")
    g.add_argument("skill")
    g.add_argument("--approval")
    g = sub.add_parser("all", help="g1 to g5 in one table")
    g.add_argument("skill")
    add_g1_opts(g)
    add_ep_opts(g, "all")
    g.add_argument("--run")
    g.add_argument("--approval")
    g.add_argument("--json", help="gates.json (default <episode>/gates.json, else <run>/gates.json)")
    a = ap.parse_args(argv)
    if a.gate == "all":
        a.out = None
        rows = run_all(a)
        for r in rows:
            print("%-3s %-8s %s" % (r["gate"], r["verdict"], r["last"]))
        npass = sum(1 for r in rows if r["verdict"] == "PASS")
        ok = npass == len(rows)
        out = a.json or (os.path.join(a.episode, "gates.json") if a.episode and os.path.isdir(a.episode) else
                         os.path.join(a.run, "gates.json") if a.run and os.path.isdir(a.run) else None)
        if out:
            with open(out, "w", encoding="utf-8") as f:
                json.dump({"skill": os.path.basename(os.path.abspath(a.skill)), "pass": ok,
                           "gates": [{k: v for k, v in r.items() if k != "code"} for r in rows]},
                          f, ensure_ascii=False, indent=1)
            print("wrote %s" % out)
        print("ALL %s %d/%d" % ("PASS" if ok else "FAIL", npass, len(rows)))
        if any(r["verdict"] == "ERROR" for r in rows):
            return 2
        return 0 if ok else 1
    try:
        r = GATES[a.gate](a)
    except BadInput as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    for ln in r["lines"]:
        print(ln)
    print(r["last"])
    if a.gate == "g1" and a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"gate": "g1", "verdict": r["verdict"], "fail": r["fail"], "warn": r["warn"], "lines": r["items"]},
                      f, ensure_ascii=False, indent=1)
    return r["code"]


if __name__ == "__main__":
    sys.exit(main())
