#!/usr/bin/env python3
"""round.py: one choosing round (design 8.3): card, hidden variants, the picker page, the answer, the record, the spec.

  round.py new WORK --id R04 --slug motion --kind stills|sound|sample|final|question --dimension NAME
           [--fixed WHAT ...] --variant NAME=PATCH.json[:FILE,FILE...] (two or more) --route artifact|local-html|terminal
           [--seed N] [--step S] [--est-human-min M] [--est-machine-min M]
           [--overview auto | --overview FILE --overview-order-ok] [--ask TEXT]
           [--ref-deny DIR ...] [--card-at ISO] [--machine-s S] [--lang ko|en] [--force] [--json]
      Makes WORK/rounds/<id>-<slug>/: card.json, card.md, key.json (which label is which variant: the only place
      that says so), variants/<label>/NN.ext (the files, renamed), the overview (sheet|side|ab + ext) and, unless the
      route is terminal, page/ (index.html with the data inline, data.json, copies of the files): upload or open that
      one folder. Labels A, B, C... are dealt to the variants by --seed.
      --overview auto runs sample.py side-by-side on the placed files after the labels are dealt, in the order
      A, B, C (stills: sheet.png, one row per option; sample and final: side.mp4, left to right; sound: ab.wav, one
      after another); the card and the page say that order in words. A file made elsewhere may be in another order,
      so it is taken only with --overview-order-ok.
      The page's fixed words (title, buttons, hints, the overview note, the default ask) are Korean when meta.lang of
      WORK/spec/format.json is ko, else English; --lang ko|en overrides. card.json and card.md stay English.
      Reference footage never goes on a picker (exit 3): a file under WORK/refs, under a place that intake.json's
      references or a WORK/refs/*.json (channel.json's measured folders) names, or under a --ref-deny folder
      (symbolic links followed), or with the same bytes as a file there.
      A dimension that is done (state.json) or has had two rounds is refused (exit 3) unless --force.
  round.py record WORK R04 (--paste 'VF-ANSWER {...}' | --db-json F | --pick L | --rank B,A,C | --mix L:WHAT ...
           | --none | --as-is) [--note TEXT] --by human|stand-in [--name NAME] [--basis TEXT] [--reason TEXT]
           [--answered-at ISO] [--json]
      Writes answer.json (round-answer/1), record.json (round-record/1), one line of WORK/taste/ledger.jsonl and the
      stop rule in WORK/state.json (dimensions.<name>: rounds_run, picks, done, needs_value).
  round.py apply WORK R04 [--spec format.json] [--sources sources.json] [--json]
      Lays the chosen patch over the spec, writes src chosen entries to sources.json, then runs
      spec.py validate --sources; on failure both files are put back (exit 1). mix, none and as_is change nothing.
      Refused (exit 3, nothing written): a value whose sources entry has lock: true, or a stand-in's pick over a
      value a person chose (src chosen, by human). A person's pick replaces a stand-in's. The entry's other fields
      stay (refs, to_hit and tries go: they describe a measured or calibrated value).
  round.py same RECORD RECORD ... [--json]
      Exit 0 when the records are byte-identical apart from route and answered_at, else 1 and the keys that differ.

A patch {} is the current value as an option ("keep it as it is"); picking it changes nothing and ends the dimension.
Stop rule: the first pointer of each patch is the dimension's value. Picking the same value or one --step away in
two rounds, or answering as_is, ends the dimension; a dimension gets two rounds at most; two rounds that both end
in none set needs_value (a person states the value, or the recommended value stays and goes to the known gaps).

Exit codes: 0 done, 1 failed (apply did not validate, records differ), 2 bad input, 3 refused.
Standard library only.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import datetime
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FORGE = os.path.normpath(os.path.join(HERE, ".."))
PAGE = os.path.join(FORGE, "picker", "page.html")
SPEC_PY = os.path.join(HERE, "spec.py")
KINDS = ("stills", "sound", "sample", "final", "question")
ROUTES = ("artifact", "local-html", "terminal")
TYPES = ("pick", "rank", "mix", "none", "as_is")
MEDIA = {".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image", ".gif": "image",
         ".mp4": "video", ".webm": "video", ".wav": "audio", ".mp3": "audio", ".m4a": "audio", ".ogg": "audio"}
OVERVIEW_NAME = {"image": "sheet", "video": "side", "audio": "ab"}
OVERVIEW_NOTE = {"image": "One row per option, top to bottom: %s.",
                 "video": "Side by side, left to right: %s.",
                 "audio": "One after another, in this order: %s."}
PAGE_LANGS = ("ko", "en")
OVERVIEW_NOTE_KO = {"image": "보기마다 한 줄, 위에서 아래로: %s.",
                    "video": "나란히, 왼쪽에서 오른쪽으로: %s.",
                    "audio": "차례로 하나씩, 이 순서로: %s."}
DEFAULT_ASK = {"en": "the %s you like best", "ko": "가장 마음에 드는 %s"}
DIMENSION_KO = {"caption_hold": "자막 유지 시간", "caption": "자막", "motion_strength": "움직임 세기",
                "move_share": "움직임 비중", "speaking_rate": "말 속도", "music_level": "음악 크기",
                "music": "음악", "voice": "목소리", "frame": "화면 틀", "character": "캐릭터"}


def default_ask(lang, dimension):
    return DEFAULT_ASK[lang] % (DIMENSION_KO.get(dimension, dimension) if lang == "ko" else dimension)
SBS_KIND = {"stills": ("stills", "image"), "sample": ("video", "video"), "final": ("video", "video"),
            "sound": ("audio", "audio")}
SAMPLE_PY = os.path.join(HERE, "sample.py")
KIND_BY_SEG = {"knobs": "knob", "targets": "target", "rules": "rule", "assets": "asset"}
STALE_KEYS = ("refs", "to_hit", "tries")  # they tell how a measured or calibrated value was found, not a chosen one
DATA_TAG = '<script type="application/json" id="vf-data">null</script>'
PREFIX = "VF-ANSWER"


class Fail(Exception):
    def __init__(self, msg, code=2):
        super().__init__(msg)
        self.code = code


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def page_lang(work, given=None):
    """ko or en for the picker page: --lang, else meta.lang of WORK/spec/format.json (ko, ko-KR), else en."""
    if given:
        return given
    try:
        with open(os.path.join(work, "spec", "format.json"), encoding="utf-8") as f:
            lang = (json.load(f).get("meta") or {}).get("lang")
    except (OSError, ValueError, AttributeError):
        return "en"
    return "ko" if isinstance(lang, str) and lang.split("-")[0].lower() == "ko" else "en"


def read_json(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise Fail("cannot read %s %s: %s" % (what, path, e))


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1) + "\n"


def write(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def round_dir(work, rid):
    base = os.path.join(work, "rounds")
    hits = sorted(n for n in (os.listdir(base) if os.path.isdir(base) else []) if n.startswith(rid + "-"))
    if not hits:
        raise Fail("no round %s under %s" % (rid, base))
    return os.path.join(base, hits[0])


def load_state(work):
    p = os.path.join(work, "state.json")
    return read_json(p, "state") if os.path.exists(p) else {}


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
        for v in obj.values():
            yield from strings_in(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from strings_in(v)


def quiet_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def work_refs(work):
    """Reference places denied in every round: WORK/refs, the local files and folders that intake.json's
    references name, every path written in WORK/refs/*.json (channel.json's measured folders among them).
    A relative path is taken from WORK. A path that holds WORK itself is skipped."""
    found = [os.path.join(work, "refs")]
    texts = []
    intake = quiet_json(os.path.join(work, "intake.json"))
    if isinstance(intake, dict):
        texts += list(strings_in(((intake.get("fields") or {}).get("references") or {}).get("value")))
    rdir = os.path.join(work, "refs")
    if os.path.isdir(rdir):
        for top, _, names in os.walk(rdir, followlinks=True):
            for n in sorted(names):
                if n.endswith(".json"):
                    texts += [s for s in strings_in(quiet_json(os.path.join(top, n))) if os.sep in s]
    home = os.path.realpath(work)
    for s in texts:
        if not s or "://" in s or "\n" in s:
            continue
        p = s if os.path.isabs(s) else os.path.join(work, s)
        if not os.path.exists(p):
            continue
        real = os.path.realpath(p)
        if home == real or home.startswith(real.rstrip(os.sep) + os.sep):
            continue
        found.append(p)
    return found


def check_refs(files, deny, implicit=()):
    """Refuse a file under a denied folder (symbolic links followed), a denied file itself, or a file with the same
    bytes as a file there. deny comes from --ref-deny (each must be a folder); implicit places may be missing."""
    for d in deny:
        if not os.path.isdir(d):
            raise Fail("--ref-deny %s is not a folder" % d)
    roots, plain = set(), []
    for d in list(deny) + [p for p in implicit if os.path.exists(p)]:
        real = os.path.realpath(d)
        if os.path.isdir(real):
            roots.add(real)
        elif os.path.isfile(real):
            plain.append(real)
    sizes, seen = {}, set()
    for p in plain:
        sizes.setdefault(os.path.getsize(p), []).append(p)
    for d in sorted(roots):
        for top, dirs, names in os.walk(d, followlinks=True):
            rt = os.path.realpath(top)
            if rt in seen:
                dirs[:] = []
                continue
            seen.add(rt)
            for n in names:
                p = os.path.join(top, n)
                try:
                    if os.path.isfile(p):
                        sizes.setdefault(os.path.getsize(p), []).append(p)
                except OSError:
                    pass
    roots |= seen
    hashes = {}
    for f in files:
        real = os.path.realpath(f)
        if real in plain:
            raise Fail("refused: %s is a reference file; reference footage never goes on a picker"
                       % os.path.basename(f), 3)
        for d in roots:
            if real == d or real.startswith(d.rstrip(os.sep) + os.sep):
                raise Fail("refused: %s is under a reference folder; reference footage never goes on a picker"
                           % os.path.basename(f), 3)
        same = sizes.get(os.path.getsize(f), [])
        if same:
            h = sha256(f)
            for p in same:
                if p not in hashes:
                    hashes[p] = sha256(p)
                if hashes[p] == h:
                    raise Fail("refused: %s has the same bytes as a reference file; reference footage never goes "
                               "on a picker" % os.path.basename(f), 3)


def media_type(path):
    t = MEDIA.get(os.path.splitext(path)[1].lower())
    if not t:
        raise Fail("%s: not a still, video or sound file (%s)" % (path, " ".join(sorted(MEDIA))))
    return t


def overview_inputs(kind, variants, rel=None):
    """--overview auto: the sample.py side-by-side kind and, per option, the files it lays out (bad input when an
    option has none). rel: {label: [placed paths]} after the labels are dealt, else the variants' own files."""
    if kind not in SBS_KIND:
        raise Fail("--overview auto: kind %s has no overview (stills, sound, sample or final)" % kind)
    want = SBS_KIND[kind][1]
    out = []
    for name, files in (rel.items() if rel is not None else [(v["name"], v["files"]) for v in variants]):
        got = [f for f in files if media_type(f) == want]
        if not got:
            raise Fail("--overview auto: kind %s lays out one %s file per option; option %s has none"
                       % (kind, want, name))
        out.append((name, got if want == "image" else got[:1]))
    return SBS_KIND[kind][0], out


def make_overview(kind, rdir, labs, files_rel):
    """One overview file in the order A, B, C of the labels, made by sample.py side-by-side from the placed files."""
    sbs, items = overview_inputs(kind, None, {lab: [os.path.join(rdir, r) for r in files_rel[lab]] for lab in labs})
    want = SBS_KIND[kind][1]
    name = OVERVIEW_NAME[want] + {"image": ".png", "video": ".mp4", "audio": ".wav"}[want]
    cmd = [sys.executable, "-I", SAMPLE_PY, "side-by-side", sbs, "--out", os.path.join(rdir, name)] + \
          ["%s=%s" % (lab, ",".join(files)) for lab, files in items]
    try:
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                           timeout=1800)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Fail("--overview auto: sample.py side-by-side did not run: %s" % e, 1)
    if p.returncode != 0 or not os.path.isfile(os.path.join(rdir, name)):
        raise Fail("--overview auto: sample.py side-by-side %s failed (exit %d): %s"
                   % (sbs, p.returncode, (p.stderr or p.stdout).strip()[-600:]), 1)
    return name


def place_page(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)


def place(src, dst_round, dst_page):
    """Copy src to the round folder and to the page folder (a hard link when it can)."""
    os.makedirs(os.path.dirname(dst_round), exist_ok=True)
    shutil.copyfile(src, dst_round)
    if dst_page:
        os.makedirs(os.path.dirname(dst_page), exist_ok=True)
        try:
            os.link(dst_round, dst_page)
        except OSError:
            shutil.copyfile(dst_round, dst_page)


def parse_variant(text):
    if "=" not in text:
        raise Fail("--variant %s: expected NAME=PATCH.json[:FILE,FILE...]" % text)
    name, rest = text.split("=", 1)
    patch_path, files = (rest.split(":", 1) + [""])[:2]
    if not re.match(r"^[A-Za-z0-9_.-]+$", name):
        raise Fail("--variant %s: name must be letters, digits, _ . -" % text)
    patch = read_json(patch_path, "patch")
    if not (isinstance(patch, dict) and all(isinstance(k, str) and k.startswith("/") for k in patch)):
        raise Fail("patch %s: expected an object of JSON pointers to values, e.g. {\"/rhythm/knobs/move_share\": 0.5}"
                   % patch_path)
    files = [f for f in files.split(",") if f]
    for f in files:
        if not os.path.isfile(f):
            raise Fail("--variant %s: no file %s" % (name, f))
        media_type(f)
    return {"name": name, "patch": patch, "files": files}


def labels(n):
    return [chr(ord("A") + i) for i in range(n)]


def card_md(card):
    est = card["est"]
    lines = ["# %s %s" % (card["round"], card["slug"]), "",
             "- Choose: %s" % card["ask"],
             "- What differs: %s" % card["dimension"],
             "- Kept the same: %s" % (", ".join(card["fixed"]) or "-"),
             "- Options: %d (%s)" % (card["n"], ", ".join(card["labels"])),
             "- Time: person %s min, machine %s min" % (est["human_min"] if est["human_min"] is not None else "?",
                                                         est["machine_min"] if est["machine_min"] is not None else "?"),
             "- Answer: pick one, rank, mix (\"A's this + C's that\"), none (one line on what is wrong), or as_is", ""]
    if card.get("overview"):
        note = card.get("overview_note")
        lines += ["Overview: %s%s" % (card["overview"], " (%s)" % note if note else ""), ""]
    for lab in card["labels"]:
        lines.append("- %s: %s" % (lab, ", ".join(card["files"][lab]) or "(no files)"))
    return "\n".join(lines) + "\n"


def cmd_new(a):
    if not re.match(r"^R[0-9]{2}$", a.id):
        raise Fail("--id %s: expected R01..R99" % a.id)
    if not re.match(r"^[a-z0-9][a-z0-9-]*$", a.slug):
        raise Fail("--slug %s: expected lower-case letters, digits and -" % a.slug)
    variants = [parse_variant(v) for v in a.variant or []]
    if len(variants) < 2:
        raise Fail("a round needs two variants or more (--variant NAME=PATCH.json[:FILES])")
    if len({v["name"] for v in variants}) != len(variants):
        raise Fail("variant names must differ")
    if len(variants) > 26:
        raise Fail("26 variants at most")
    auto = a.overview == "auto"
    if auto:
        overview_inputs(a.kind, variants)
    elif a.overview:
        if not os.path.isfile(a.overview):
            raise Fail("no overview file %s" % a.overview)
        media_type(a.overview)
        if not a.overview_order_ok:
            raise Fail("--overview %s: a file made outside round.py may show the options in another order than the "
                       "labels A, B, C dealt here. Use --overview auto, or add --overview-order-ok when the file is "
                       "already in the A, B, C order of this round" % a.overview)
    work = a.work
    rdir = os.path.join(work, "rounds", "%s-%s" % (a.id, a.slug))
    existing = [n for n in os.listdir(os.path.join(work, "rounds"))
                if n.startswith(a.id + "-")] if os.path.isdir(os.path.join(work, "rounds")) else []
    if existing:
        raise Fail("round %s already exists (%s)" % (a.id, existing[0]))
    dim = load_state(work).get("dimensions", {}).get(a.dimension) or {}
    if not a.force and (dim.get("done") or dim.get("rounds_run", 0) >= 2):
        raise Fail("dimension %s is done (%d rounds%s); --force to run another round"
                   % (a.dimension, dim.get("rounds_run", 0), ", needs a stated value" if dim.get("needs_value") else ""),
                   3)
    check_refs([f for v in variants for f in v["files"]] + ([a.overview] if a.overview and not auto else []),
               a.ref_deny, work_refs(work))

    seed = a.seed if a.seed is not None else random.SystemRandom().randrange(1 << 31)
    order = list(range(len(variants)))
    random.Random(seed).shuffle(order)
    labs = labels(len(variants))
    page = a.route != "terminal"
    key = {"schema": "round-key/1", "round": a.id, "seed": seed, "labels": {}}
    files_rel = {}
    for lab, i in zip(labs, order):
        v = variants[i]
        rel = []
        for j, f in enumerate(v["files"], 1):
            r = "variants/%s/%02d%s" % (lab, j, os.path.splitext(f)[1].lower())
            place(f, os.path.join(rdir, r), os.path.join(rdir, "page", r) if page else None)
            rel.append(r)
        files_rel[lab] = rel
        key["labels"][lab] = {"name": v["name"], "patch": v["patch"], "files": rel}
    overview = overview_note = None
    if auto:
        try:
            overview = make_overview(a.kind, rdir, labs, files_rel)
        except Fail:
            shutil.rmtree(rdir, ignore_errors=True)  # the folder this call made; nothing half-made is left
            raise
        if page:
            place_page(os.path.join(rdir, overview), os.path.join(rdir, "page", overview))
    elif a.overview:
        t = media_type(a.overview)
        overview = OVERVIEW_NAME[t] + os.path.splitext(a.overview)[1].lower()
        place(a.overview, os.path.join(rdir, overview), os.path.join(rdir, "page", overview) if page else None)
    if overview:
        overview_note = OVERVIEW_NOTE[media_type(overview)] % ", ".join(labs)
    lang = page_lang(a.work, a.lang)
    est = {"human_min": a.est_human_min, "machine_min": a.est_machine_min}
    card = {"schema": "round-card/1", "round": a.id, "slug": a.slug, "kind": a.kind, "dimension": a.dimension,
            "ask": a.ask or "the %s you like best" % a.dimension, "fixed": a.fixed or [], "n": len(labs),
            "labels": labs, "files": files_rel, "overview": overview, "overview_note": overview_note, "est": est,
            "step": a.step, "route": a.route, "card_at": a.card_at or now(), "machine_s": a.machine_s}
    write(os.path.join(rdir, "key.json"), dump(key))
    write(os.path.join(rdir, "card.json"), dump(card))
    write(os.path.join(rdir, "card.md"), card_md(card))
    if page:
        data = {"schema": "round-page/1", "round": a.id, "route": a.route,
                "lang": lang,
                "card": {"ask": a.ask or default_ask(lang, a.dimension), "dimension": a.dimension, "fixed": card["fixed"], "n": len(labs),
                         "est": est, "kind": a.kind},
                "overview": None if not overview else {"path": overview, "type": media_type(overview),
                                                       "note": (OVERVIEW_NOTE_KO[media_type(overview)] %
                                                                ", ".join(labs)) if lang == "ko" else overview_note},
                "variants": [{"label": lab, "files": [{"path": r, "type": media_type(r)} for r in files_rel[lab]]}
                             for lab in labs]}
        write(os.path.join(rdir, "page", "data.json"), dump(data))
        with open(PAGE, encoding="utf-8") as f:
            html = f.read()
        if html.count(DATA_TAG) != 1:
            raise Fail("picker/page.html has no data slot %s" % DATA_TAG, 1)
        inline = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e") \
            .replace("&", "\\u0026")
        write(os.path.join(rdir, "page", "index.html"),
              html.replace(DATA_TAG, DATA_TAG.replace(">null<", ">" + inline + "<")))
    out = {"round": a.id, "dir": rdir, "route": a.route, "labels": labs, "files": files_rel, "overview": overview,
           "page": os.path.join(rdir, "page", "index.html") if page else None, "est": est}
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        sys.stdout.write(card_md(card))
        print("round folder: %s" % rdir)
        if page:
            print("page: %s (upload or open the page folder as a whole)" % out["page"])
        else:
            for lab in labs:
                for r in files_rel[lab]:
                    print("%s: %s" % (lab, os.path.join(rdir, r)))
            print("answer: round.py record %s %s --pick L | --rank B,A,C | --mix L:WHAT | --none --note TEXT | --as-is"
                  % (work, a.id))
    return 0


# -- answers ---------------------------------------------------------------------------------------------------------
def normalize(ans, labs):
    """A round-answer/1 object (schema and round already checked) -> the canonical answer kept in the record."""
    t = ans.get("type")
    if t not in TYPES:
        raise Fail("answer type: expected one of %s, got %r" % ("|".join(TYPES), t))
    note = ans.get("note")
    note = "" if note is None else note
    if not isinstance(note, str):
        raise Fail("answer note: expected text")
    out = {"type": t}
    if t == "pick":
        if ans.get("pick") not in labs:
            raise Fail("answer pick: expected one of %s, got %r" % ("|".join(labs), ans.get("pick")))
        out["pick"] = ans["pick"]
    elif t == "rank":
        r = ans.get("rank")
        if not (isinstance(r, list) and r and all(x in labs for x in r) and len(set(r)) == len(r)):
            raise Fail("answer rank: expected distinct labels of %s, best first, got %r" % ("|".join(labs), r))
        out["rank"] = list(r)
    elif t == "mix":
        m = ans.get("mix")
        if not (isinstance(m, list) and m and all(isinstance(x, dict) and x.get("from") in labs
                                                 and isinstance(x.get("what"), str) and x["what"].strip() for x in m)):
            raise Fail("answer mix: expected [{\"from\": label, \"what\": text}, ...], got %r" % (m,))
        out["mix"] = [{"from": x["from"], "what": x["what"].strip()} for x in m]
    elif t == "none" and not note.strip():
        raise Fail("answer none needs a one-line note on what is wrong")
    out["note"] = note.strip()
    return out


def answer_from_args(a, rid):
    if a.paste is not None:
        text = a.paste.strip()
        if not text.startswith(PREFIX + " "):
            raise Fail("--paste: expected the line the page shows, starting with '%s '" % PREFIX)
        try:
            ans = json.loads(text[len(PREFIX) + 1:])
        except ValueError as e:
            raise Fail("--paste: not JSON after %s: %s" % (PREFIX, e))
        route = "local-html"
    elif a.db_json is not None:
        doc = read_json(a.db_json, "db document")
        ans = doc
        if isinstance(doc, dict) and doc.get("schema") != "round-answer/1":
            for k in ("data", "value", "doc"):
                if isinstance(doc.get(k), dict):
                    ans = doc[k]
                    break
            path = doc.get("path") or doc.get("id")
            if isinstance(path, str) and path not in ("rounds/" + rid, rid):
                raise Fail("--db-json: document %s is not rounds/%s" % (path, rid))
        route = "artifact"
    else:
        route = "terminal"
        ans = {"schema": "round-answer/1", "round": rid, "note": a.note}
        if a.pick:
            ans.update(type="pick", pick=a.pick)
        elif a.rank:
            ans.update(type="rank", rank=[x.strip() for x in a.rank.split(",") if x.strip()])
        elif a.mix:
            mix = []
            for m in a.mix:
                if ":" not in m:
                    raise Fail("--mix %s: expected LABEL:WHAT" % m)
                lab, what = m.split(":", 1)
                mix.append({"from": lab.strip(), "what": what})
            ans.update(type="mix", mix=mix)
        elif a.none:
            ans.update(type="none")
        else:
            ans.update(type="as_is")
        return ans, route
    if not isinstance(ans, dict) or ans.get("schema") != "round-answer/1":
        raise Fail("not a round-answer/1 object")
    if ans.get("round") != rid:
        raise Fail("the answer is for round %r, not %s" % (ans.get("round"), rid))
    if a.note is not None:
        ans["note"] = a.note
    return ans, route


def first_value(patch):
    return next(iter(patch.values())) if patch else None


def near(x, y, step):
    """Same value, or at most one step apart (numbers, or lists of numbers of the same length)."""
    if x == y:
        return True
    if step is None:
        return False
    xs, ys = (x if isinstance(x, list) else [x]), (y if isinstance(y, list) else [y])
    nums = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in xs + ys)
    return nums and len(xs) == len(ys) and max(abs(p - q) for p, q in zip(xs, ys)) <= step * (1 + 1e-9) + 1e-12


def stop_rule(work, card, answer, chosen_patch):
    path = os.path.join(work, "state.json")
    state = load_state(work)
    dims = state.setdefault("dimensions", {})
    d = dims.setdefault(card["dimension"], {"step": card.get("step"), "rounds": [], "rounds_run": 0, "picks": [],
                                            "done": False, "needs_value": False})
    d["step"] = card.get("step")
    prev = d.get("last") if d["rounds"] else None
    d["rounds"].append(card["round"])
    d["rounds_run"] = len(d["rounds"])
    d["last"] = answer["type"]
    if chosen_patch:
        d["picks"].append(first_value(chosen_patch))
    why = None
    if answer["type"] == "as_is":
        why = "as_is"
    elif chosen_patch == {}:
        why = "kept the current value"
    elif chosen_patch is not None and len(d["picks"]) >= 2 and near(d["picks"][-1], d["picks"][-2], d["step"]):
        why = "same or next value twice"
    elif d["rounds_run"] >= 2:
        why = "two rounds"
    d["needs_value"] = d["rounds_run"] >= 2 and answer["type"] == "none" and prev == "none"
    if why:
        d["done"] = True
        d["why"] = why
    write(path, dump(state))
    return d


def cmd_record(a):
    rdir = round_dir(a.work, a.round)
    card = read_json(os.path.join(rdir, "card.json"), "card")
    key = read_json(os.path.join(rdir, "key.json"), "key")
    if os.path.exists(os.path.join(rdir, "record.json")):
        raise Fail("round %s is already recorded (%s)" % (a.round, os.path.join(rdir, "record.json")))
    ans, route = answer_from_args(a, a.round)
    labs = card["labels"]
    canon = normalize(ans, labs)
    answered_at = a.answered_at or (ans.get("answered_at") if isinstance(ans.get("answered_at"), str) else None) \
        or now()
    full = {"schema": "round-answer/1", "round": a.round}
    full.update(canon)
    full["answered_at"] = answered_at
    chosen = canon.get("pick") or (canon.get("rank") or [None])[0]
    chosen_patch = key["labels"][chosen]["patch"] if chosen else None
    reason = a.reason if a.reason is not None else canon["note"]
    answer_rec = dict(canon)
    answer_rec["answered_at"] = answered_at
    rec = {"schema": "round-record/1", "round": a.round, "slug": card["slug"], "kind": card["kind"],
           "dimension": card["dimension"], "fixed": card["fixed"],
           "variants": [{"label": l, "patch": key["labels"][l]["patch"],
                         "files": key["labels"][l]["files"]} for l in labs],
           "shown_order": labs, "answer": answer_rec, "chosen_patch": chosen_patch, "reason": reason,
           "by": {"kind": a.by, "name": a.name, "basis": a.basis}, "route": route, "card_at": card["card_at"],
           "answered_at": answered_at, "est": card["est"], "actual": {"machine_s": card.get("machine_s")}}
    write(os.path.join(rdir, "answer.json"), dump(full))
    write(os.path.join(rdir, "record.json"), dump(rec))
    line = {"round": a.round, "dimension": card["dimension"],
            "chosen": {"type": canon["type"], "label": chosen, "name": key["labels"][chosen]["name"] if chosen else None,
                       "patch": chosen_patch, "mix": canon.get("mix")},
            "reason": reason, "by": a.by, "at": answered_at}
    os.makedirs(os.path.join(a.work, "taste"), exist_ok=True)
    with open(os.path.join(a.work, "taste", "ledger.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    d = stop_rule(a.work, card, canon, chosen_patch)
    out = {"round": a.round, "route": route, "answer": canon, "chosen": chosen, "chosen_patch": chosen_patch,
           "dimension": {"name": card["dimension"], "rounds_run": d["rounds_run"], "done": d["done"],
                         "needs_value": d["needs_value"]}}
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print("recorded %s via %s: %s%s" % (a.round, route, canon["type"], " " + chosen if chosen else ""))
        if chosen:
            print("chosen %s = %s %s" % (chosen, key["labels"][chosen]["name"], json.dumps(chosen_patch)))
        print("dimension %s: %d round(s)%s%s" % (card["dimension"], d["rounds_run"], ", done" if d["done"] else "",
                                                 ", needs a stated value" if d["needs_value"] else ""))
    return 0


# -- apply ----------------------------------------------------------------------------------------------------------
def pointer_parts(ptr):
    return [p.replace("~1", "/").replace("~0", "~") for p in ptr.split("/")[1:]]


def pointer_get(doc, ptr):
    cur = doc
    for p in pointer_parts(ptr):
        if isinstance(cur, list) and p.isdigit() and int(p) < len(cur):
            cur = cur[int(p)]
        elif isinstance(cur, dict) and p in cur:
            cur = cur[p]
        else:
            return None
    return cur


def pointer_set(doc, ptr, value):
    parts = pointer_parts(ptr)
    if not parts:
        raise Fail("patch pointer %s: cannot replace the whole spec" % ptr, 1)
    cur = doc
    for p in parts[:-1]:
        if isinstance(cur, list) and p.isdigit() and int(p) < len(cur):
            cur = cur[int(p)]
        elif isinstance(cur, dict) and isinstance(cur.get(p), (dict, list)):
            cur = cur[p]
        else:
            raise Fail("patch pointer %s: no such place in the spec" % ptr, 1)
    last = parts[-1]
    if isinstance(cur, list):
        if not (last.isdigit() and int(last) < len(cur)):
            raise Fail("patch pointer %s: no such list item in the spec" % ptr, 1)
        cur[int(last)] = value
    else:
        cur[last] = value


def covering(src, ptr):
    p = ptr
    while p.count("/") >= 2:
        if isinstance(src.get(p), dict):
            return src[p]
        p = p.rsplit("/", 1)[0]
    return None


def cmd_apply(a):
    rdir = round_dir(a.work, a.round)
    rec = read_json(os.path.join(rdir, "record.json"), "record")
    t = rec["answer"]["type"]
    out = {"round": a.round, "applied": False}
    if t in ("pick", "rank") and rec.get("chosen_patch") == {}:
        t = "kept"
    if t in ("mix", "none", "as_is", "kept"):
        out["reason"] = {"kept": "the chosen option is the current value ({}): the spec stays as it is",
                         "mix": "answer is mix: make the mixed variant and show it again before it goes in the spec",
                         "none": "answer is none: nothing to apply; make new variants or state the value",
                         "as_is": "answer is as_is: the spec stays as it is"}[t]
        print(json.dumps(out, ensure_ascii=False, indent=1) if a.json else out["reason"])
        return 0
    spec_p = a.spec or os.path.join(a.work, "spec", "format.json")
    src_p = a.sources or os.path.join(a.work, "spec", "sources.json")
    with open(spec_p, "rb") as f:
        spec_raw = f.read()
    src_raw = None
    if os.path.exists(src_p):
        with open(src_p, "rb") as f:
            src_raw = f.read()
    spec = read_json(spec_p, "spec")
    src = read_json(src_p, "sources") if src_raw is not None else {}
    patch = rec["chosen_patch"]
    chosen = rec["answer"].get("pick") or rec["answer"]["rank"][0]
    by = rec["by"]["kind"]
    for ptr in patch:  # refusals first: nothing is written when one value may not change
        cov = covering(src, ptr) or {}
        if cov.get("lock") is True:
            raise Fail("refused: %s is locked in %s (lock: true: a person asked to keep it as it is)" % (ptr, src_p), 3)
        if by == "stand-in" and cov.get("src") == "chosen" and cov.get("by") == "human":
            raise Fail("refused: %s was chosen by a person (by: human, round %s); a stand-in's pick does not replace "
                       "it" % (ptr, cov.get("round")), 3)
    for ptr, val in patch.items():
        pointer_set(spec, ptr, val)
        old = src.get(ptr) if isinstance(src.get(ptr), dict) else None
        cov = old or covering(src, ptr) or {}
        seg = pointer_parts(ptr)[1] if len(pointer_parts(ptr)) > 1 else None
        kind = (old or {}).get("kind") or KIND_BY_SEG.get(seg) or cov.get("kind")
        e = {k: v for k, v in (old or {}).items() if k not in STALE_KEYS}  # other fields of the entry stay
        e.update(kind=kind, src="chosen")
        if kind == "knob":
            # calibration keeps its knobs; otherwise the knob belongs to whoever picked it (a stand-in is not a person)
            e["owner"] = "calibration" if cov.get("owner") == "calibration" else ("stand-in" if by == "stand-in" else "human")
        else:
            e.pop("owner", None)
        e.update({"round": a.round, "by": by,
                  "over": [v["patch"][ptr] for v in rec["variants"] if v["label"] != chosen and ptr in v["patch"]],
                  "note": rec.get("reason") or ""})
        src[ptr] = e
    write(spec_p, dump(spec))
    write(src_p, dump(src))
    p = subprocess.run([sys.executable, "-I", SPEC_PY, "validate", spec_p, "--sources", src_p],
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120)
    if p.returncode != 0:
        with open(spec_p, "wb") as f:
            f.write(spec_raw)
        if src_raw is None:
            os.replace(src_p, src_p + ".rejected")
        else:
            with open(src_p, "wb") as f:
                f.write(src_raw)
        sys.stderr.write(p.stdout + p.stderr)
        raise Fail("the patched spec does not validate; spec and sources put back", 1)
    out.update(applied=True, chosen=chosen, patch=patch, spec=spec_p, sources=src_p)
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print("applied %s (%s) to %s; sources src=chosen by=%s; spec.py validate OK"
              % (a.round, chosen, spec_p, rec["by"]["kind"]))
    return 0


# -- same -----------------------------------------------------------------------------------------------------------
def strip(rec):
    rec = dict(rec)
    rec.pop("route", None)
    rec.pop("answered_at", None)
    if isinstance(rec.get("answer"), dict):
        rec["answer"] = {k: v for k, v in rec["answer"].items() if k != "answered_at"}
    return rec


def cmd_same(a):
    recs = []
    for p in a.records:
        p = os.path.join(p, "record.json") if os.path.isdir(p) else p
        recs.append(strip(read_json(p, "record")))
    texts = [dump(r).encode("utf-8") for r in recs]
    differ = sorted({k for r in recs[1:] for k in set(r) | set(recs[0]) if r.get(k) != recs[0].get(k)}
                    | ({"(key order)"} if len(set(texts)) > 1 and all(r == recs[0] for r in recs) else set()))
    ok = len(set(texts)) == 1
    if a.json:
        print(json.dumps({"same": ok, "differ": differ}, indent=1))
    else:
        print("same" if ok else "differ: " + ", ".join(differ))
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="One choosing round: card, hidden variants, picker page, answer, record.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="make a round folder, its card, key and page")
    n.add_argument("work")
    n.add_argument("--id", required=True)
    n.add_argument("--slug", required=True)
    n.add_argument("--kind", required=True, choices=KINDS)
    n.add_argument("--dimension", required=True)
    n.add_argument("--fixed", nargs="*", default=[])
    n.add_argument("--variant", action="append", help="NAME=PATCH.json[:FILE,FILE...]")
    n.add_argument("--route", required=True, choices=ROUTES)
    n.add_argument("--seed", type=int)
    n.add_argument("--step", type=float, help="one step of the dimension (stop rule)")
    n.add_argument("--est-human-min", type=float)
    n.add_argument("--est-machine-min", type=float)
    n.add_argument("--overview", metavar="auto|FILE",
                   help="auto: sample.py side-by-side of the options in the order A, B, C; a FILE needs "
                        "--overview-order-ok")
    n.add_argument("--overview-order-ok", action="store_true",
                   help="the --overview FILE already shows the options in this round's A, B, C order")
    n.add_argument("--ask", help="what the person chooses, in a few words")
    n.add_argument("--ref-deny", nargs="+", action="extend", default=[], metavar="DIR")
    n.add_argument("--card-at", help="time the card is shown (ISO); default now")
    n.add_argument("--machine-s", type=float, help="machine seconds spent making the variants")
    n.add_argument("--lang", choices=PAGE_LANGS,
                   help="language of the page's fixed words (default: meta.lang of WORK/spec/format.json, else en)")
    n.add_argument("--force", action="store_true", help="run a round on a dimension that is done")
    n.add_argument("--json", action="store_true")
    r = sub.add_parser("record", help="record the answer of a round")
    r.add_argument("work")
    r.add_argument("round")
    g = r.add_mutually_exclusive_group(required=True)
    g.add_argument("--paste", help="the VF-ANSWER line the local page shows")
    g.add_argument("--db-json", help="the document the artifact page saved (db_get output)")
    g.add_argument("--pick")
    g.add_argument("--rank", help="labels best first, e.g. B,A,C")
    g.add_argument("--mix", action="append", help="LABEL:WHAT (repeat)")
    g.add_argument("--none", action="store_true", help="none is good (give --note)")
    g.add_argument("--as-is", action="store_true", help="keep the spec as it is")
    r.add_argument("--note")
    r.add_argument("--by", required=True, choices=("human", "stand-in"))
    r.add_argument("--name")
    r.add_argument("--basis", help='what the chooser went on, e.g. "saw the stills"')
    r.add_argument("--reason")
    r.add_argument("--answered-at")
    r.add_argument("--json", action="store_true")
    p = sub.add_parser("apply", help="lay the chosen patch over the spec and record its source")
    p.add_argument("work")
    p.add_argument("round")
    p.add_argument("--spec")
    p.add_argument("--sources")
    p.add_argument("--json", action="store_true")
    s = sub.add_parser("same", help="are these records the same apart from route and answered_at")
    s.add_argument("records", nargs="+")
    s.add_argument("--json", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    if a.cmd == "record" and a.rank is None and a.pick is None and a.mix is None and a.paste is None \
            and a.db_json is None and not a.none and not a.as_is:
        print("record: give one answer", file=sys.stderr)
        return 2
    try:
        return {"new": cmd_new, "record": cmd_record, "apply": cmd_apply, "same": cmd_same}[a.cmd](a)
    except Fail as e:
        print(str(e), file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
