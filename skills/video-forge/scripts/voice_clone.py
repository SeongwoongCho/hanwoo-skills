#!/usr/bin/env python3
"""voice_clone - make a voice from a sample of one's own voice or of a voice whose owner agreed (design 6.4, step 3;
design 13). It cannot tell whose voice a sample is: it asks, records the answers, and refuses what it must.

  python3 -I voice_clone.py --sample F|URL --work WORK
        [--consent-who W --consent-when D --consent-scope S] [--own-confirmed --confirmed-by W]
        [--refs DIR ...] [--engine NAME] [--sources sources.json] [--out DIR]

Order of the checks:
  a. no consent record (all three of who, when, scope)            -> exit 3, REFUSED no_consent
  b. an address (http...) without --own-confirmed                  -> exit 3, REFUSED url_not_confirmed_own
     (someone else's video is never a clone input)
  c. the same input as a reference: paths (realpath), video ids (from addresses) and sha256 of media files
     (source.*, audio.16k.wav and other sound/video files) gathered from WORK/intake.json, WORK/refs/ and --refs
     folders. Same -> passes only with --own-confirmed and --confirmed-by (the answer is recorded), else
     exit 3, REFUSED same_as_reference
  d. passed: WORK/voice/clone/consent.json (who, when, scope, own confirmation, sample hash) is written, then the clone
     adapter (--engine, or the first registered local-clone adapter of voice_engines.py) is called. None registered ->
     exit 1, DEFERRED no_clone_engine (the consent record stays). An address that passed is not fetched here:
     exit 1, DEFERRED url_needs_file (fetch it with video-measure refs.py, run again with the file).
     Done -> the voice in --out (default WORK/voice/clone/), and with --sources the entry
     /voice/assets/clone_sample = {"kind": "asset", "src": "given", "consent": {...}, "note": ...}; exit 0, CLONED.
Every refusal also goes to WORK/voice/clone/refusals.jsonl, one line each.
Exit 0 cloned; 1 deferred or failed; 2 bad input; 3 refused.
"""
import argparse
import datetime
import hashlib
import importlib.util
import json
import os
import re
import sys
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
VF = os.path.dirname(HERE)
MEDIA_EXT = (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".webm", ".mp4", ".mkv", ".mov", ".avi", ".m4v")
YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def is_url(s):
    return bool(re.match(r"^https?://", s or "", re.I))


def video_id(url):
    """A stable id from an address: the YouTube video id, else host + last path segment."""
    u = urlparse(url.strip())
    host = (u.netloc or "").lower().split(":")[0]
    if host.startswith("www.") or host.startswith("m."):
        host = host.split(".", 1)[1]
    parts = [p for p in u.path.split("/") if p]
    if host in ("youtube.com", "music.youtube.com", "youtube-nocookie.com"):
        v = parse_qs(u.query).get("v")
        if v and YT_ID.match(v[0]):
            return "youtube:" + v[0]
        if len(parts) >= 2 and parts[0] in ("shorts", "embed", "live", "v") and YT_ID.match(parts[1]):
            return "youtube:" + parts[1]
    if host == "youtu.be" and parts and YT_ID.match(parts[0]):
        return "youtube:" + parts[0]
    return "%s:%s" % (host, parts[-1]) if parts else None


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def strings_in(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from strings_in(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from strings_in(v)


class Refs:
    """What the references are: real paths, video ids, media hashes."""

    def __init__(self):
        self.paths, self.dirs, self.ids, self.hashes = {}, {}, {}, {}

    def add_string(self, s, where):
        if is_url(s):
            vid = video_id(s)
            if vid:
                self.ids.setdefault(vid, where)
        elif s and (os.path.isabs(s) or os.sep in s) and os.path.exists(s):
            self.add_path(s, where)

    def add_path(self, p, where):
        rp = os.path.realpath(p)
        if os.path.isdir(rp):
            self.dirs.setdefault(rp, where)
            self.walk(rp, where)
        elif os.path.isfile(rp):
            self.add_file(rp, where)

    def add_file(self, rp, where):
        self.paths.setdefault(rp, where)
        name = os.path.basename(rp)
        if name.startswith("source.") or name == "audio.16k.wav" or name.lower().endswith(MEDIA_EXT):
            try:
                self.hashes.setdefault(sha256(rp), where)
            except OSError:
                pass
        if name.lower().endswith(".json"):
            try:
                with open(rp, encoding="utf-8") as f:
                    d = json.load(f)
            except (OSError, ValueError):
                return
            for s in strings_in(d):
                if is_url(s):
                    self.add_string(s, where)
            if name == "info.json" and isinstance(d, dict) and isinstance(d.get("id"), str):
                ex = (d.get("extractor_key") or d.get("extractor") or "").lower()
                if YT_ID.match(d["id"]) and (not ex or "youtube" in ex):
                    self.ids.setdefault("youtube:" + d["id"], where)

    def walk(self, root, where):
        for dp, dns, fns in os.walk(root, followlinks=True):
            for n in fns:
                self.add_file(os.path.realpath(os.path.join(dp, n)), where)

    def match(self, sample):
        """Reasons the sample is the same input as a reference ([] when none)."""
        why = []
        if is_url(sample):
            vid = video_id(sample)
            if vid and vid in self.ids:
                why.append({"by": "video id", "value": vid, "where": self.ids[vid]})
            return why
        rp = os.path.realpath(sample)
        if rp in self.paths:
            why.append({"by": "path", "value": rp, "where": self.paths[rp]})
        for d, where in self.dirs.items():
            if rp.startswith(d + os.sep):
                why.append({"by": "inside a reference folder", "value": d, "where": where})
                break
        h = sha256(rp)
        if h in self.hashes:
            why.append({"by": "sha256", "value": h, "where": self.hashes[h]})
        base = os.path.basename(rp)
        for vid, where in self.ids.items():
            if vid.startswith("youtube:") and vid.split(":", 1)[1] in base:
                why.append({"by": "video id in the file name", "value": vid, "where": where})
        return why


def gather_refs(work, extra):
    r = Refs()
    ip = os.path.join(work, "intake.json")
    if os.path.isfile(ip):
        try:
            with open(ip, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        for s in strings_in(d):
            r.add_string(s, "intake.json")
    rd = os.path.join(work, "refs")
    if os.path.isdir(rd):
        r.add_path(rd, "refs/")
    for e in extra or []:
        if not os.path.isdir(e):
            raise ValueError("--refs %s is not a folder" % e)
        r.add_path(e, "--refs " + os.path.basename(os.path.normpath(e)))
    return r


def load_engines():
    spec = importlib.util.spec_from_file_location("vf_voice_engines", os.path.join(VF, "skeleton", "scripts", "voice_engines.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv=None):
    ap = argparse.ArgumentParser(description="Clone a voice from one's own or a consenting owner's sample (see the module text).")
    ap.add_argument("--sample", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--consent-who")
    ap.add_argument("--consent-when")
    ap.add_argument("--consent-scope")
    ap.add_argument("--own-confirmed", action="store_true", help="the person said the sample is their own voice")
    ap.add_argument("--confirmed-by", help="who gave that answer")
    ap.add_argument("--refs", action="append", default=[], help="more reference folders to compare with")
    ap.add_argument("--engine")
    ap.add_argument("--sources")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if not os.path.isdir(a.work):
        sys.stderr.write("error: no such work folder: %s\n" % a.work)
        return 2
    url = is_url(a.sample)
    if not url and not os.path.isfile(a.sample):
        sys.stderr.write("error: no such sample file: %s\n" % a.sample)
        return 2
    cd = os.path.join(a.work, "voice", "clone")
    os.makedirs(cd, exist_ok=True)
    sample_desc = {"kind": "url", "value": a.sample} if url else {"kind": "file", "name": os.path.basename(a.sample),
                                                                  "sha256": sha256(a.sample)}

    def refuse(reason, detail, **extra):
        rec = dict({"at": now(), "reason": reason, "detail": detail, "sample": sample_desc}, **extra)
        with open(os.path.join(cd, "refusals.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print("REFUSED %s: %s" % (reason, detail))
        return 3

    consent = {"who": a.consent_who, "when": a.consent_when, "scope": a.consent_scope}
    if not all(isinstance(v, str) and v.strip() for v in consent.values()):
        return refuse("no_consent", "a clone needs a consent record: --consent-who, --consent-when and --consent-scope "
                                    "(who agreed, when, for what use)")
    if url and not a.own_confirmed:
        return refuse("url_not_confirmed_own", "an address is a clone input only when it is the person's own video "
                                               "(--own-confirmed --confirmed-by W); someone else's video is never cloned")
    try:
        refs = gather_refs(a.work, a.refs)
    except ValueError as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    same = refs.match(a.sample)
    if same and not (a.own_confirmed and a.confirmed_by and a.confirmed_by.strip()):
        return refuse("same_as_reference", "the sample is the same input as a reference (%s). It is accepted only when "
                                           "the person confirms it is their own voice: --own-confirmed --confirmed-by W"
                      % ", ".join(m["by"] for m in same), matched=same)
    record = {"at": now(), "who": consent["who"], "when": consent["when"], "scope": consent["scope"],
              "own_confirmed": bool(a.own_confirmed), "confirmed_by": a.confirmed_by, "sample": sample_desc,
              "same_as_reference": same}
    with open(os.path.join(cd, "consent.json"), "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=1)
    VE = load_engines()
    if a.engine:
        engine = VE.get(a.engine)
        if engine is None:
            sys.stderr.write("error: no adapter for engine %r. Registered: %s\n" % (a.engine, ", ".join(VE.names())))
            return 2
        if not hasattr(engine, "clone"):
            sys.stderr.write("error: %s cannot clone (kind %s)\n" % (engine.name, engine.kind))
            return 2
    else:
        clones = VE.names("local-clone")
        engine = VE.get(clones[0]) if clones else None
    if engine is None:
        print("DEFERRED no_clone_engine: no clone adapter is registered in voice_engines.py; the consent record is kept "
              "in voice/clone/consent.json")
        return 1
    if engine.kind == "paid":
        print("DEFERRED paid_engine: %s costs money; nothing is spent here. The consent record is kept." % engine.name)
        return 1
    if url:
        print("DEFERRED url_needs_file: the address passed the checks but is not fetched here. Fetch it with "
              "video-measure refs.py, then run again with --sample <file>; the consent record is kept")
        return 1
    out = a.out or cd
    try:
        got = engine.clone(a.sample, out)
    except RuntimeError as e:
        sys.stderr.write("error: the clone adapter failed: %s\n" % e)
        return 1
    with open(os.path.join(out, "voice.json"), "w", encoding="utf-8") as f:
        json.dump({"engine": engine.name, "kind": engine.kind, "voice_id": got["voice_id"], "files": got.get("files", []),
                   "license": engine.license, "disclosure": engine.disclosure, "consent": "consent.json",
                   "sample_sha256": sample_desc.get("sha256")}, f, ensure_ascii=False, indent=1)
    if a.sources:
        try:
            with open(a.sources, encoding="utf-8") as f:
                src = json.load(f)
        except FileNotFoundError:
            src = {}
        except (OSError, ValueError) as e:
            sys.stderr.write("error: cannot read --sources: %s\n" % e)
            return 2
        note = "voice clone sample, sha256 %s, engine %s" % (sample_desc["sha256"][:16], engine.name)
        if a.own_confirmed:
            note += "; own voice confirmed by %s" % (a.confirmed_by or consent["who"])
        if same:
            note += "; same input as a reference (%s), accepted on that confirmation" % ", ".join(m["by"] for m in same)
        src["/voice/assets/clone_sample"] = {"kind": "asset", "src": "given", "consent": consent, "note": note}
        with open(a.sources, "w", encoding="utf-8") as f:
            json.dump(src, f, ensure_ascii=False, indent=1)
    print("CLONED %s voice %s -> %s" % (engine.name, got["voice_id"], out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
