"""spec.py draft: measure folders (and a base spec, hand picks) -> a draft format.json, sources.json and draft-report.md.

Called by spec.py (``spec.py draft ...``); not run on its own. Standard library only.

Where each value comes from, first match wins:
  --pick (a hand pick: src chosen|given|calibrated). A src chosen pick without "by" was made by a stand-in at draft time,
    not in a round: it gets by stand-in, round = --pick-round (default "draft", e.g. "M3-draft"; never R01..R99, so
    it cannot clash with a real round) and, on a knob, owner stand-in. A pick with "by" keeps its own fields.
  > a measured target (src measured, refs; the targets file before the measure folders, structure.json, voice.json)
  > --base and its --base-sources entry
  > the engine sample spec of the family and profile (src default, "사람 확인 필요").
Knobs, rules and assets are never taken from measurements; a measured target that differs from the base is listed in
the report. Only numbers are copied: no transcript text and no input paths reach the draft.
Each measured target also keeps its reference values: <dim>.samples.<name> = {"ref1": value, ...} (by_section targets:
rhythm.samples.by_section.<kind>.<name>; a reference with no value is left out; a picked target keeps none). The
scorecard reads them in three levels. The report and stdout end with the leave-one-out summary (each reference scored
against the others): the fewer the references, the larger a difference must be for the numeric gate to catch it.
--samples-only (needs --base) writes the base spec unchanged except its samples: for every target the inputs measure
whose reference span equals the base's target (1e-6); --base-sources is copied as it is.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import copy
import importlib.util
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
FORGE = os.path.normpath(os.path.join(HERE, ".."))
SAMPLES = os.path.join(FORGE, "engine", "samples", "specs")
PROFILE_SAMPLE = {"vertical-short": "vertical", "landscape": "landscape", "square": "square"}
PICK_SRCS = ("chosen", "given", "calibrated")
PICK_FIELDS = ("round", "note", "owner", "to_hit", "lock", "over", "tries", "consent", "by")
DRAFT_ROUND = re.compile(r"^([A-Z][A-Za-z0-9]*-)?draft$")
DEFAULT_NOTE = "사람 확인 필요"
# structure.json / voice.json number -> spec target path
STRUCTURE = [("/script/targets/sentences", "summary.sentences"),
             ("/script/targets/chars_per_sentence", "summary.chars_mean")]
VOICE = [("/voice/targets/f0_median_hz", "f0.median_hz"),
         ("/voice/targets/chars_per_s", "rate.chars_per_s_total"),
         ("/voice/targets/pause_share", "pauses.share")]
LONG_SECTIONS = [{"kind": "intro", "title": "intro", "sentences": [1, 1]},
                 {"kind": "chapter", "title": "chapter 1", "sentences": [1, 1]},
                 {"kind": "outro", "title": "outro", "sentences": [1, 1]}]


class DraftError(Exception):
    """code 2: an input cannot be read or the arguments do not fit; code 1: the inputs disagree (mixed versions)."""

    def __init__(self, msg, code=2):
        super().__init__(msg)
        self.code = code


def add_parser(sub):
    d = sub.add_parser("draft", help="draft a format.json and sources.json from measure folders")
    d.add_argument("--id", required=True)
    d.add_argument("--name")
    d.add_argument("--family", required=True, choices=("flat2d", "three3d"))
    d.add_argument("--profile", required=True, choices=tuple(PROFILE_SAMPLE))
    d.add_argument("--length", choices=("short", "long"))
    d.add_argument("--canvas", help="WxH@fps (default: the base, else the engine sample)")
    d.add_argument("--targets", help="targets-by-fps file {targets: {metric: [min, max]}, measurer, refs}")
    d.add_argument("--measures", nargs="+", default=[], help="measure folders (measure.json or its parent)")
    d.add_argument("--structure", nargs="+", default=[], help="structure.json files (sentence counts)")
    d.add_argument("--voice", nargs="+", default=[], help="voice.json files (f0, chars per second, pauses)")
    d.add_argument("--sections", help="sections.json {ref id: {parts: [{kind, <rhythm metric>: n}]}} of a long format: "
                                      "rhythm.targets.by_section.<kind> ranges (ref ids map to ref1.. in file order)")
    d.add_argument("--base", help="format.json whose knobs, rules and assets the draft keeps")
    d.add_argument("--base-sources", help="sources.json of --base")
    d.add_argument("--pick", help="hand picks {path: {value, src: chosen|given|calibrated, round, note}}")
    d.add_argument("--pick-round", default="draft",
                   help="round name for src chosen picks without by (a stand-in's draft pick): draft or <Name>-draft")
    d.add_argument("--samples-only", action="store_true",
                   help="keep --base as it is and only fill <dim>.samples for targets whose reference span equals it")
    d.add_argument("--out", required=True)
    return d


def _load_check():
    sp = importlib.util.spec_from_file_location("vf_check", os.path.join(HERE, "check.py"))
    mod = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(mod)
    return mod


def _get(d, dotted):
    for k in dotted.split("."):
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _set(doc, path, value):
    keys = [p for p in path.split("/") if p]
    cur = doc
    for k in keys[:-1]:
        if not isinstance(cur.get(k), dict):
            cur[k] = {}
        cur = cur[k]
    cur[keys[-1]] = value


def _ref_id(path, i):
    for part in reversed(os.path.abspath(path).split(os.sep)):
        if re.match(r"^ref[0-9]+$", part):
            return part
    return "ref%d" % (i + 1)


def _canvas(text):
    m = re.match(r"^(\d+)x(\d+)@(\d+(?:\.\d+)?)$", text or "")
    if not m:
        raise DraftError("--canvas: expected WxH@fps, e.g. 1080x1920@30, got %r" % text)
    fps = float(m.group(3))
    return {"w": int(m.group(1)), "h": int(m.group(2)), "fps": int(fps) if fps.is_integer() else fps}


def _measure_file(path, fps):
    """measure.json for a folder given as the file, its folder, or the folder's parent (one m*/ inside, or the one at fps)."""
    if os.path.isfile(path):
        return path
    if os.path.isfile(os.path.join(path, "measure.json")):
        return os.path.join(path, "measure.json")
    if not os.path.isdir(path):
        raise DraftError("cannot read measure folder %s: no such folder" % path)
    found = sorted(os.path.join(path, n, "measure.json") for n in os.listdir(path)
                   if os.path.isfile(os.path.join(path, n, "measure.json")))
    if len(found) > 1:
        at = [f for f in found if _get(_read(f, "measurement"), "canvas.fps") == fps]
        found = at if len(at) == 1 else found
    if len(found) != 1:
        raise DraftError("measure folder %s: expected one measure.json below it, found %d (name the folder itself)"
                         % (path, len(found)))
    return found[0]


def _read(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except OSError as e:
        raise DraftError("cannot read %s %s: %s" % (what, path, e.strerror or e))
    except ValueError as e:
        raise DraftError("cannot parse %s %s: %s" % (what, path, e))
    if not isinstance(d, dict):
        raise DraftError("%s %s: expected a JSON object" % (what, path))
    return d


def _version(d):
    m = d.get("measurer")
    return m.get("version") if isinstance(m, dict) and isinstance(m.get("version"), str) else None


def _samples(items):
    """{ref: value} of the numbers, in reference order."""
    got = [(r, v) for r, v in items if _num(v)]
    return {r: v for r, v in sorted(got, key=lambda x: int(x[0][3:]))}


def _matches(smp, target):
    """The samples span a [min, max] target (1e-6). A one-number target takes no samples (read pass / fail)."""
    if not smp or not (isinstance(target, list) and len(target) == 2 and all(_num(x) for x in target)):
        return False
    lo, hi = target
    vals = list(smp.values())
    return abs(min(vals) - lo) <= 1e-6 and abs(max(vals) - hi) <= 1e-6


def _sample_path(path):
    return path.replace("/targets/", "/samples/", 1)


def _tfile_values(tfile, key):
    """[(ref, value)] of a targets-by-fps file's refs: refs.<ref>.m<fps> (else metrics, else m30)."""
    trefs = tfile.get("refs")
    if not isinstance(trefs, dict):
        return []
    fps = tfile.get("fps")
    fk = "m%d" % fps if _num(fps) and float(fps).is_integer() else "m%s" % fps
    out = []
    for r, body in trefs.items():
        if not isinstance(body, dict) or not re.match(r"^ref[0-9]+$", r):
            continue
        src = next((body[k] for k in (fk, "metrics", "m30") if isinstance(body.get(k), dict)), {})
        out.append((r, src.get(key)))
    return out


def loo_summary(spec, chk):
    """The leave-one-out over the scorecard rows of a spec (whole and by_section rhythm targets with samples)."""
    rows = []
    for key, _, _, skey in chk.METRICS:
        t = chk.as_target(_get(spec, "%s.targets.%s" % skey))
        rows.append(chk.make_row(key, None, t, _get(spec, "%s.samples.%s" % skey)))
    by = _get(spec, "rhythm.targets.by_section")
    for kind in chk.SECTIONS:
        if not isinstance((by or {}).get(kind), dict):
            continue
        for key, _, _, skey in chk.METRICS:
            if skey[0] == "rhythm":
                t = chk.as_target(by[kind].get(skey[1]))
                rows.append(chk.make_row("%s:%s" % (kind, key), None, t,
                                         _get(spec, "rhythm.samples.by_section.%s.%s" % (kind, skey[1]))))
    lo = chk.loo(rows)
    sampled = sum(1 for r in rows if r.get("samples_n"))
    line = ("leave one out: real references are also outside the range on %d~%d rows, fail on %d~%d rows; "
            "allowed fails %d (%d references, %d rows with samples)" % (lo["out"][0], lo["out"][1], lo["fail"][0],
                                                                        lo["fail"][1], lo["allowed"], lo["refs"], sampled))
    return lo, line


def _span(items):
    """[(ref, value)] -> ([min, max], refs) over the numbers, or None."""
    got = [(r, v) for r, v in items if _num(v)]
    if not got:
        return None
    vals = [v for _, v in got]
    return [min(vals), max(vals)], sorted({r for r, _ in got}, key=lambda r: int(r[3:]))


def _leaves(api, spec):
    schema = api.load(api.SCHEMA, "schema")
    return api.Validator(schema, spec).run().leaves


def _cover(src, leaf):
    """The deepest entry of a sources dict that is the leaf or one of its groups."""
    p = leaf
    while p.count("/") >= 2:
        if isinstance(src.get(p), dict):
            return src[p]
        p = p.rsplit("/", 1)[0]
    return None


def _kind(api, path):
    parts = [p for p in path.split("/") if p]
    return api.KINDS.get(parts[1]) if len(parts) > 1 else None


def _fit(entry, kind, owner_hint=None):
    """Make an entry match its kind: knobs carry an owner, others do not."""
    e = {k: v for k, v in entry.items() if k != "kind"}
    out = {"kind": kind}
    out.update(e)
    if kind == "knob":
        out["owner"] = e.get("owner") or owner_hint or "human"
    else:
        out.pop("owner", None)
        out.pop("to_hit", None)
    return out


def _show(v):
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= 48 else s[:45] + "..."


def build(a, api):
    """Returns (spec, sources, report text). Raises DraftError."""
    sample_name = "%s-%s" % (a.family, PROFILE_SAMPLE[a.profile])
    try:
        sample = api.load(os.path.join(SAMPLES, sample_name + ".json"), "engine sample spec")
        sample_src = api.load(os.path.join(SAMPLES, sample_name + ".sources.json"), "engine sample sources")
    except api.ReadError as e:
        raise DraftError(str(e))
    base = _read(a.base, "base spec") if a.base else None
    base_src = _read(a.base_sources, "base sources") if a.base_sources else None
    if base_src is not None and base is None:
        raise DraftError("--base-sources needs --base")
    if base is not None:
        bmeta = base.get("meta") or {}
        if (bmeta.get("engine") or {}).get("family") != a.family or bmeta.get("profile") != a.profile:
            raise DraftError("--base is %s %s, the draft asks for %s %s" % (
                (bmeta.get("engine") or {}).get("family"), bmeta.get("profile"), a.family, a.profile))
    if getattr(a, "samples_only", False) and base is None:
        raise DraftError("--samples-only needs --base (the spec whose samples are filled)")
    picks = _read(a.pick, "picks") if a.pick else {}
    pick_round = getattr(a, "pick_round", None) or "draft"
    if not DRAFT_ROUND.match(pick_round):
        raise DraftError("--pick-round %r: expected draft or <Name>-draft (R01..R99 are real rounds)" % pick_round)
    for path, p in picks.items():
        if not path.startswith("/") or path.startswith("/meta"):
            raise DraftError("pick %s: a pick is a spec path outside /meta" % path)
        if not isinstance(p, dict) or "value" not in p or p.get("src") not in PICK_SRCS:
            raise DraftError("pick %s: expected {value, src: %s}" % (path, "|".join(PICK_SRCS)))

    start = base if base is not None else sample
    spec = copy.deepcopy(start)
    meta = spec["meta"]
    canvas = _canvas(a.canvas) if a.canvas else dict(meta["canvas"])
    length = a.length or (meta.get("length") if base is not None else "short")
    fps = canvas["fps"]

    # -- measured targets ---------------------------------------------------------------------------------------
    chk = _load_check()
    versions, measured, structure_lang = {}, {}, None
    files = []
    for i, p in enumerate(a.measures):
        f = _measure_file(p, fps)
        d = _read(f, "measurement")
        files.append((_ref_id(f, i), d))
        versions.setdefault(_version(d), []).append("measure.json (%s)" % _ref_id(f, i))
    tfile = _read(a.targets, "targets file") if a.targets else None
    if tfile is not None:
        if not isinstance(tfile.get("targets"), dict):
            raise DraftError("targets file %s: expected {\"targets\": {metric: [min, max]}}" % a.targets)
        versions.setdefault(_version(tfile), []).append(os.path.basename(a.targets))
    side = []
    for kind_name, paths, table in (("structure", a.structure, STRUCTURE), ("voice", a.voice, VOICE)):
        for i, p in enumerate(paths):
            d = _read(p, kind_name)
            side.append((kind_name, table, _ref_id(p, i), d))
            versions.setdefault(_version(d), []).append("%s.json (%s)" % (kind_name, _ref_id(p, i)))
            if kind_name == "structure" and isinstance(d.get("lang"), str):
                structure_lang = structure_lang or d["lang"]
    known = {v: w for v, w in versions.items() if v is not None}
    if len(known) > 1:
        raise DraftError("판이 섞임: 측정기 판이 하나가 아니다 — " + "; ".join(
            "%s: %s" % (v, ", ".join(w)) for v, w in sorted(known.items())), code=1)

    measure_refs = sorted({r for r, _ in files}, key=lambda r: int(r[3:]))
    for key, mpath, _, skey in chk.METRICS:
        path = "/%s/targets/%s" % skey
        if tfile is not None and chk.as_target(tfile["targets"].get(key)) is not None:
            t = chk.as_target(tfile["targets"][key])
            trefs = tfile.get("refs")
            refs = sorted(trefs) if isinstance(trefs, (dict, list)) and trefs else measure_refs
            if not refs or not all(isinstance(r, str) and re.match(r"^ref[0-9]+$", r) for r in refs):
                raise DraftError("targets file %s: no refs (ref1, ref2 ...) to name; give --measures too" % a.targets)
            measured[path] = {"value": t if isinstance(t, list) else [t, t], "refs": refs,
                              "note": "%s targets.%s, measured at %s fps" % (os.path.basename(a.targets), key,
                                                                             tfile.get("fps", "?"))}
            for cand in (_tfile_values(tfile, key), [(r, mpath(d) if callable(mpath) else chk.get(d, mpath))
                                                       for r, d in files]):
                smp = _samples(cand)
                if isinstance(tfile["targets"][key], list) and _matches(smp, measured[path]["value"]):
                    measured[path]["samples"] = smp
                    break
            continue
        sp = _span([(r, mpath(d) if callable(mpath) else chk.get(d, mpath)) for r, d in files])
        if sp:
            how = "frozen_total / duration" if callable(mpath) else mpath
            fpss = sorted({str(_get(d, "canvas.fps")) for _, d in files if _get(d, "canvas.fps") is not None})
            measured[path] = {"value": sp[0], "refs": sp[1], "note": "min~max of measure.json %s over %d folders%s" % (
                how, len(sp[1]), ", measured at %s fps" % "/".join(fpss) if fpss else ""),
                              "samples": _samples([(r, mpath(d) if callable(mpath) else chk.get(d, mpath))
                                                   for r, d in files])}
    for kind_name, table, ref, d in side:
        for path, dotted in table:
            measured.setdefault(path, {"items": [], "note": "min~max of %s.json %s" % (kind_name, dotted)})
            if "items" in measured[path]:
                measured[path]["items"].append((ref, _get(d, dotted)))
    if getattr(a, "sections", None):
        if length != "long":
            raise DraftError("--sections needs a long format (--length long or a long --base)")
        sdoc = _read(a.sections, "sections file")
        names = [n for _, _, _, (dim, n) in chk.METRICS if dim == "rhythm"]   # by_section is same_as /rhythm/targets
        for i, (rid, body) in enumerate(sdoc.items()):
            parts = body.get("parts") if isinstance(body, dict) else None
            if not isinstance(parts, list):
                raise DraftError("sections file %s: %s has no parts list" % (a.sections, rid))
            for part in parts:
                kind = part.get("kind") if isinstance(part, dict) else None
                if kind not in chk.SECTIONS:
                    continue
                for n in names:
                    path = "/rhythm/targets/by_section/%s/%s" % (kind, n)
                    measured.setdefault(path, {"items": [], "note": "min~max of sections.json parts of kind %s" % kind,
                                               "unit": "refs"})
                    measured[path]["items"].append(("ref%d" % (i + 1), part.get(n)))
    for path in list(measured):
        if "items" in measured[path]:
            items = measured[path].pop("items")
            sp = _span(items)
            if sp is None:
                del measured[path]
            else:
                measured[path].update(value=sp[0], refs=sp[1], samples=_samples(items))
                measured[path]["note"] += " over %d %s" % (len(sp[1]), measured[path].pop("unit", "files"))

    if getattr(a, "samples_only", False):
        return _samples_only(a, api, chk, base, base_src, measured)

    # -- meta ----------------------------------------------------------------------------------------------------
    with open(os.path.join(FORGE, "VERSION"), encoding="utf-8") as f:
        forge_version = f.read().strip()
    mversion = next(iter(known)) if known else (meta.get("made_with", {}).get("measure") if base is not None else None)
    spec["meta"] = {"id": a.id, "name": a.name or (meta.get("name") if base is not None else a.id),
                    "version": meta.get("version", "0.1.0") if base is not None else "0.1.0",
                    "lang": meta.get("lang") if base is not None else (structure_lang or meta.get("lang")),
                    "profile": a.profile, "length": length, "canvas": canvas,
                    "engine": {"family": a.family, "version": sample["meta"]["engine"]["version"]},
                    "made_with": {"forge": forge_version, "measure": mversion}}

    # -- values: start (base or sample), minus sample targets, plus measured, plus picks ------------------------
    if base is None:
        for dim in spec.values():
            if isinstance(dim, dict) and isinstance(dim.get("targets"), dict):
                dim["targets"] = {}
    rules = spec.setdefault("script", {}).setdefault("rules", {"text": []})
    added_sections = False
    if length == "long" and not rules.get("sections"):
        rules["sections"] = copy.deepcopy(LONG_SECTIONS)
        added_sections = True
    if length == "short":
        rules.pop("sections", None)
        for dim in ("rhythm", "script"):
            (spec.get(dim, {}).get("targets") or {}).pop("by_section", None)
            (spec.get(dim, {}).get("samples") or {}).pop("by_section", None)
    base_val = {}
    for path, m in measured.items():
        old = api.lookup(spec, path) if base is not None else api.MISSING
        base_val[path] = old
        _set(spec, path, m["value"])
        if m.get("samples") and path not in picks:
            _set(spec, _sample_path(path), dict(m["samples"]))
    for path, p in picks.items():
        _set(spec, path, copy.deepcopy(p["value"]))
        if path.count("/targets/") and api.lookup(spec, _sample_path(path)) is not api.MISSING:
            sp = [k for k in _sample_path(path).split("/") if k]
            parent = spec
            for k in sp[:-1]:
                parent = parent[k]
            parent.pop(sp[-1], None)

    # -- sources: one entry per leaf -----------------------------------------------------------------------------
    leaves = [l for l in _leaves(api, spec) if not l.startswith("/meta/")]
    src, chose = {}, {}
    for leaf in leaves:
        kind = _kind(api, leaf)
        pick_path = next((pp for pp in sorted(picks, key=len, reverse=True)
                          if leaf == pp or leaf.startswith(pp + "/")), None)
        bentry = _cover(base_src, leaf) if base_src is not None else None
        sentry = _cover(sample_src, leaf)
        owner_hint = (bentry or {}).get("owner") or (sentry or {}).get("owner")
        if pick_path is not None:
            p = picks[pick_path]
            e = {"src": p["src"]}
            e.update({k: p[k] for k in PICK_FIELDS if k in p})
            if p["src"] == "chosen" and "by" not in p:  # a stand-in's draft pick, not a round's
                e.update(round=pick_round, by="stand-in")
                if kind == "knob" and "owner" not in p:
                    e["owner"] = "stand-in"
            m = measured.get(leaf)
            if kind == "target" and m:
                e["range"] = m["value"]
            src[leaf], chose[leaf] = _fit(e, kind, owner_hint), "pick (%s)" % p["src"]
        elif leaf in measured:
            m = measured[leaf]
            src[leaf], chose[leaf] = _fit({"src": "measured", "refs": m["refs"], "note": m["note"]}, kind), "measured"
        elif leaf == "/script/rules/sections" and added_sections:
            src[leaf], chose[leaf] = _fit({"src": "default", "note": "placeholder sections; count, titles and "
                                           "sentences are for a person to set — " + DEFAULT_NOTE}, kind), "default"
        elif base is not None:
            if bentry is not None:
                e = {k: v for k, v in bentry.items() if k != "kind"}
                src[leaf], chose[leaf] = _fit(e, kind, owner_hint), "base"
            else:
                src[leaf], chose[leaf] = _fit({"src": "default", "note": "base value with no base source — "
                                               + DEFAULT_NOTE}, kind, owner_hint), "base"
        else:
            e = {"src": "default", "note": "engine sample value (%s.json) — %s" % (sample_name, DEFAULT_NOTE)}
            if sentry and sentry.get("to_hit") and kind == "knob":
                e["to_hit"] = sentry["to_hit"]
            src[leaf], chose[leaf] = _fit(e, kind, owner_hint), "default"
        if src[leaf].get("src") == "measured" and not mversion:
            raise DraftError("%s is measured but no measurer version is known (meta.made_with.measure)" % leaf)

    # -- report --------------------------------------------------------------------------------------------------
    L = ["# draft report: %s" % a.id, "",
         "- family / profile / length: %s / %s / %s" % (a.family, a.profile, length),
         "- canvas: %sx%s@%s" % (canvas["w"], canvas["h"], canvas["fps"]),
         "- measurer version: %s" % (mversion if mversion else "none (nothing measured)"),
         "- start: %s" % ("base spec %s" % os.path.basename(a.base) if base is not None
                          else "engine sample %s.json" % sample_name),
         "- inputs: %d measure folders, targets file %s, %d structure, %d voice, %d picks" % (
             len(files), os.path.basename(a.targets) if a.targets else "none", len(a.structure), len(a.voice), len(picks)),
         "", "## targets", "", "| path | base | measured | chosen |", "|---|---|---|---|"]
    tpaths = sorted({l for l in leaves if _kind(api, l) == "target"} | set(measured))
    differ = []
    for path in tpaths:
        bv = base_val.get(path, api.lookup(start, path) if base is not None else api.MISSING)
        mv = measured.get(path, {}).get("value")
        L.append("| %s | %s | %s | %s |" % (path, "-" if bv is api.MISSING else _show(bv), "-" if mv is None else _show(mv),
                                            chose.get(path, "-")))
        if bv is not api.MISSING and mv is not None and bv != mv:
            differ.append(path)
    L += ["", "## base and measured differ (%d)" % len(differ), ""]
    L += ["- %s" % p for p in differ] or ["- none"]
    L += ["", "Knobs, rules and assets are not taken from measurements; with --base they keep the base value and source."]
    if picks:
        L += ["", "## picks (%d)" % len(picks), ""]
        L += ["- %s = %s (%s%s)" % (p, _show(v["value"]), v["src"], ", " + v["round"] if v.get("round") else "")
              for p, v in sorted(picks.items())]
    defaults = [l for l in leaves if src[l].get("src") == "default"]
    L += ["", "## src=default (%d, not chosen by a person)" % len(defaults), ""]
    L += ["- %s = %s" % (l, _show(api.lookup(spec, l))) for l in defaults] or ["- none"]
    L += _loo_section(spec, chk)
    return spec, src, "\n".join(L) + "\n"


def _loo_section(spec, chk):
    _, line = loo_summary(spec, chk)
    return ["", "## leave one out", "",
            "Each reference scored against the others (range and 95% prediction interval of the rest). The fewer the "
            "references, the larger a difference must be for the numeric gate to catch it.", "", line]


def _samples_only(a, api, chk, base, base_src, measured):
    """--samples-only: the base spec as it is, plus samples for the targets whose reference span equals the base's."""
    spec = copy.deepcopy(base)
    filled, skipped = [], []
    for path, m in sorted(measured.items()):
        cur = api.lookup(base, path)
        if not m.get("samples"):
            continue
        if cur is not api.MISSING and _matches(m["samples"], cur):
            _set(spec, _sample_path(path), dict(m["samples"]))
            filled.append(path)
        else:
            skipped.append("%s (base %s, references %s)" % (path, "-" if cur is api.MISSING else _show(cur),
                                                           _show(m["value"])))
    L = ["# samples report: %s" % (base.get("meta") or {}).get("id", "?"), "",
         "- base spec %s kept as it is; only <dim>.samples written" % os.path.basename(a.base),
         "", "## samples filled (%d)" % len(filled), ""]
    L += ["- %s (%d references)" % (p, len(measured[p]["samples"])) for p in filled] or ["- none"]
    L += ["", "## not filled: the base target is not the references' span (%d)" % len(skipped), ""]
    L += ["- %s" % x for x in skipped] or ["- none"]
    L += _loo_section(spec, chk)
    return spec, base_src, "\n".join(L) + "\n"


def run(a, api):
    """spec.py draft. Exit 0 the draft passes the schema, 1 it does not (or mixed measurer versions), 2 bad input."""
    import sys
    try:
        spec, src, report = build(a, api)
    except DraftError as e:
        print(str(e), file=sys.stderr if e.code == 2 else sys.stdout)
        return e.code
    try:
        os.makedirs(a.out, exist_ok=True)
        fspec, fsrc = os.path.join(a.out, "format.json"), os.path.join(a.out, "sources.json")
        with open(fspec, "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False, indent=1)
            f.write("\n")
        if src is not None:
            with open(fsrc, "w", encoding="utf-8") as f:
                f.write("{\n" + ",\n".join(" %s: %s" % (json.dumps(k), json.dumps(v, ensure_ascii=False))
                                           for k, v in src.items()) + "\n}\n")
        name = "samples-report.md" if getattr(a, "samples_only", False) else "draft-report.md"
        with open(os.path.join(a.out, name), "w", encoding="utf-8") as f:
            f.write(report)
    except OSError as e:
        print("cannot write the draft: %s" % e, file=sys.stderr)
        return 2
    print(report.rstrip("\n").splitlines()[-1])
    return api.main(["validate", fspec] + (["--sources", fsrc] if src is not None else []))
