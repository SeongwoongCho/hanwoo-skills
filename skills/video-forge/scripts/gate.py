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
  abs-path   no /home/, /Users/, C:\\ or ~/ in a text file; no --deny word (one per line, case ignored)
  licences   runtime/fonts files match runtime/fonts/SHA256SUMS and OFL.txt is there; every runtime/vendor/* has a
             LICENSE; every sound, picture or font file under assets/ is in assets/assets.json with a licence;
             a music file under assets/ (outside sfx/) fails: users add their own music
  measurer   measure/VERSION = format.json meta.made_with.measure = reference/targets.json measurer.version;
             measure/SHA256SUMS and runtime/SHA256SUMS match the files; measure/SOURCE exists, says the measurer had
             no uncommitted changes, and its sha256 lines match the measurer copy
  differs    PROVENANCE.md names three first-glance differences (WARN otherwise: packaging needs them)
Exit 0 no FAIL; 1 one FAIL or more; 2 not a skill folder or an unreadable input. Standard library only.
"""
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


def measure_source_problems(ms):
    """[(problem)] comparing measure/SOURCE (written at assembly: commit, uncommitted_changes, sha256 of each copied
    file) with the measurer copy."""
    src = os.path.join(ms, "SOURCE")
    if not os.path.isfile(src):
        return ["measure/SOURCE missing (the measurer copy has no record of where it came from)"]
    probs, listed = [], {}
    for ln in read_text(src).splitlines():
        parts = ln.split()
        if ln.startswith("uncommitted_changes ") and parts[1:] != ["no"] and parts[1:] != ["unknown"]:
            probs.append("measure/SOURCE: the measurer had uncommitted changes when it was copied (%s)" % ln.strip())
        elif ln.startswith("sha256 ") and len(parts) == 3:
            listed[parts[2]] = parts[1]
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
        for i, ln in enumerate(read_text(f).splitlines(), 1):
            m = ABS.search(ln)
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
        if ext in AUDIO_EXT and not r.startswith("assets/sfx/"):
            lic_bad += 1
            add("FAIL", "licences", "%s: a music file is shipped (users add their own music)" % r)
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
    for prob in measure_source_problems(os.path.join(skill, "measure")):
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


def main(argv=None):
    ap = argparse.ArgumentParser(description="Gate checks on a compiled format skill (see the module text).")
    sub = ap.add_subparsers(dest="gate", required=True)
    g = sub.add_parser("g1", help="structure, leaks, defaults, absolute paths, licences, measurer version")
    g.add_argument("skill")
    g.add_argument("--refs", nargs="+")
    g.add_argument("--transcripts", nargs="+")
    g.add_argument("--leak-patterns")
    g.add_argument("--deny")
    g.add_argument("--ngram", type=int, default=6)
    g.add_argument("--json")
    a = ap.parse_args(argv)
    try:
        lines = g1(a.skill, a)
    except BadInput as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    for ln in lines:
        print("%s %s %s" % (ln["verdict"], ln["item"], ln["what"]))
    nf = sum(1 for ln in lines if ln["verdict"] == "FAIL")
    nw = sum(1 for ln in lines if ln["verdict"] == "WARN")
    verdict = "PASS" if nf == 0 else "FAIL"
    print("G1 %s fail=%d warn=%d" % (verdict, nf, nw))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"gate": "g1", "verdict": verdict, "fail": nf, "warn": nw, "lines": lines}, f, ensure_ascii=False, indent=1)
    return 0 if nf == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
