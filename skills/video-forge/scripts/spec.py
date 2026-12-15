#!/usr/bin/env python3
"""Check and read a video-forge format spec (format.json) against schema/format.schema.json. Standard library only.

  spec.py validate <format.json> [--sources <sources.json>] [--json] [--schema F]
        one line per problem ("<path>: <why>"), then "OK <id> (<family>, <w>x<h>@<fps>, <N> leaves)"
        or "INVALID <n> problems". Exit 0 valid, 1 invalid, 2 when a file cannot be read.
  spec.py paths <format.json>             every leaf path of the spec, one per line
  spec.py get <format.json> <path>        the value at a path as JSON (exit 1 when there is none)
  spec.py schema [--schema F]             check that the schema itself is well formed
  spec.py draft --id ID --family flat2d|three3d --profile vertical-short|landscape|square [--length short|long]
        [--canvas WxH@fps] [--targets F] [--measures DIR ...] [--structure F ...] [--voice F ...]
        [--base format.json --base-sources sources.json] [--pick picks.json] --out DIR
        a draft format.json, sources.json (a source per value) and draft-report.md from measure folders, then the
        validate line. Exit 0 valid, 1 invalid or mixed measurer versions, 2 when an input cannot be read.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA = os.path.normpath(os.path.join(HERE, "..", "schema", "format.schema.json"))
SOURCES_SCHEMA = os.path.normpath(os.path.join(HERE, "..", "schema", "sources.schema.json"))

FAMILIES = ("flat2d", "three3d")
LENGTHS = ("short", "long")
# unit -> (lowest, highest, wording). Longest suffixes first so that "_per_s" wins over "_s".
UNITS = {
    "per_10s": (0, None, "count per 10 s, 0 or more"),
    "per_min": (0, None, "count per minute, 0 or more"),
    "per_s": (0, None, "count per second, 0 or more"),
    "share": (0, 1, "share 0 to 1"),
    "lufs": (None, 0, "LUFS, 0 or less"),
    "dbtp": (None, 0, "dBTP, 0 or less"),
    "deg": (None, None, "number in degrees"),
    "hz": (0, None, "hertz, 0 or more"),
    "px": (None, None, "number in px"),
    "s": (0, None, "seconds, 0 or more"),
}
TYPES = ("object", "map", "array", "range", "rules", "number", "integer", "string", "boolean", "color", "path",
         "samples")
REF_NAME = re.compile(r"^ref[0-9]+$")
NODE_FIELDS = {"type", "unit", "required", "engine", "length", "enum", "min", "max", "items", "size", "values", "keys",
               "pattern", "nullable", "same_as", "doc", "name_pattern", "key_enum"}
KINDS = {"knobs": "knob", "targets": "target", "rules": "rule", "assets": "asset"}
SRCS = ("measured", "chosen", "given", "calibrated", "default")
COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
MISSING = object()


class ReadError(Exception):
    pass


class BadNumber:
    """What NaN, Infinity and -Infinity read as: not a number, so every number check reports it."""

    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return self.name


class Obj(dict):
    """A JSON object that remembers the keys it saw more than once (json keeps only the last one)."""
    dups = ()


def pairs(items):
    d, dups = Obj(), []
    for k, v in items:
        if k in d and k not in dups:
            dups.append(k)
        d[k] = v
    d.dups = tuple(dups)
    return d


def load(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f, parse_constant=BadNumber, object_pairs_hook=pairs)
    except OSError as e:
        raise ReadError("cannot read %s %s: %s" % (what, path, e.strerror or e))
    except ValueError as e:
        raise ReadError("cannot parse %s %s: %s" % (what, path, e))


def show(v):
    s = json.dumps(v, ensure_ascii=False, default=repr)
    return s if len(s) <= 60 else s[:57] + "..."


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def unit_of(name):
    for u in UNITS:
        if name == u or name.endswith("_" + u):
            return u
    return None


def lookup(doc, path):
    """Value at /a/b/0/c in doc, or MISSING."""
    cur = doc
    for k in [p for p in path.split("/") if p]:
        if isinstance(cur, dict) and k in cur:
            cur = cur[k]
        elif isinstance(cur, list) and k.isdigit() and int(k) < len(cur):
            cur = cur[int(k)]
        else:
            return MISSING
    return cur


def schema_node(schema, path):
    node = {"type": "object", "keys": schema["tree"]}
    for k in [p for p in path.split("/") if p]:
        node = (node.get("keys") or {}).get(k)
        if node is None:
            return None
    return node


class Validator:
    def __init__(self, schema, spec):
        self.schema, self.spec = schema, spec
        self.problems, self.leaves = [], []
        meta = spec.get("meta") if isinstance(spec, dict) else None
        meta = meta if isinstance(meta, dict) else {}
        eng = meta.get("engine") if isinstance(meta.get("engine"), dict) else {}
        self.family = eng.get("family") if eng.get("family") in FAMILIES else None
        self.length = meta.get("length") if meta.get("length") in LENGTHS else None

    def err(self, path, msg):
        self.problems.append((path or "/", msg))

    # -- presence of a key: required / optional / forbidden ---------------------------------------------------------
    def presence(self, node):
        state = "required" if node.get("required") else "optional"
        gates = []
        for field, current, label in (("engine", self.family, "meta.engine.family"), ("length", self.length, "meta.length")):
            gate = node.get(field)
            if not gate:
                continue
            if current is None:              # meta itself is broken; that problem is reported there
                gates.append("optional")
                continue
            if current not in gate:
                return "forbidden", "allowed only when %s is %s" % (label, " or ".join(sorted(gate)))
            gates.append(gate[current])
        if gates:
            state = "required" if "required" in gates else "optional"
        return state, None

    def keys_of(self, node):
        if "same_as" in node:
            ref = schema_node(self.schema, node["same_as"]) or {}
            return {k: v for k, v in (ref.get("keys") or {}).items() if k != "by_section"}
        return node.get("keys") or {}

    # -- the walk -------------------------------------------------------------------------------------------------
    def walk(self, node, value, path, name):
        t = node["type"]
        if value is None and node.get("nullable", t == "path"):
            self.leaves.append(path)
            return
        for k in getattr(value, "dups", ()):
            self.err(path + "/" + k, "key given more than once (only the last one would count)")
        if t == "object":
            if not isinstance(value, dict):
                return self.err(path, "expected object, got %s" % show(value))
            keys = self.keys_of(node)
            for k in value:
                if k not in keys:
                    self.err(path + "/" + k, "unknown key")
            for k, child in keys.items():
                state, why = self.presence(child)
                if k in value:
                    if state == "forbidden":
                        self.err(path + "/" + k, why)
                    else:
                        self.walk(child, value[k], path + "/" + k, k)
                elif state == "required":
                    self.err(path + "/" + k, "missing (required)")
            return
        if t == "map":
            if not isinstance(value, dict):
                return self.err(path, "expected object, got %s" % show(value))
            for k, v in value.items():
                if "key_enum" in node and k not in node["key_enum"]:
                    self.err(path + "/" + k, "unknown key (expected one of %s)" % "|".join(node["key_enum"]))
                    continue
                if "name_pattern" in node and not re.match(node["name_pattern"], k):
                    self.err(path + "/" + k, "bad name (expected %s)" % node["name_pattern"])
                    continue
                self.walk(node["values"], v, path + "/" + k, k)
            return
        if t == "samples":
            return self.samples(value, path)
        self.leaves.append(path)
        unit = node.get("unit")
        if t == "rules":
            if not isinstance(value, list):
                return self.err(path, "expected a list of strings, got %s" % show(value))
            for i, v in enumerate(value):
                if not isinstance(v, str):
                    self.err("%s/%d" % (path, i), "expected string, got %s" % show(v))
            return
        if t == "array":
            if not isinstance(value, list):
                return self.err(path, "expected list, got %s" % show(value))
            lo, hi = node.get("size", [0, None])
            if len(value) < lo or (hi is not None and len(value) > hi):
                self.err(path, "expected %s items, got %d" % (lo if lo == hi else "%s to %s" % (lo, hi or "any"), len(value)))
            item = node.get("items", {"type": "string"})
            for i, v in enumerate(value):
                self.scalar(item, v, "%s/%d" % (path, i), unit, nested=True)
            return
        if t == "range":
            if not (isinstance(value, list) and len(value) == 2):
                return self.err(path, "expected [min, max] range, got %s" % show(value))
            item = dict(node.get("items", {"type": "number"}))
            for b in ("min", "max"):
                if b in node:
                    item.setdefault(b, node[b])
            ok = all(self.scalar(item, v, path, unit, nested=True) for v in value)
            if ok and value[0] > value[1]:
                self.err(path, "min > max: %s" % show(value))
            return
        self.scalar(node, value, path, unit)

    def samples(self, value, path):
        """<dim>/samples: {target name: {refN: number}} beside <dim>/targets (by_section.<kind>.<name> where the
        targets have by_section). The reference values a measured target came from; not leaves (no sources)."""
        tnode = schema_node(self.schema, path.rsplit("/", 1)[0] + "/targets") or {}
        names = {k for k in (tnode.get("keys") or {}) if k != "by_section"}
        by = (tnode.get("keys") or {}).get("by_section")

        def one(v, p):
            if not isinstance(v, dict) or not v:
                return self.err(p, "expected {ref1: number, ...}, got %s" % show(v))
            for r, x in v.items():
                if not REF_NAME.match(r):
                    self.err(p + "/" + r, "bad reference name (expected ref<n>)")
                elif not (isinstance(x, (int, float)) and not isinstance(x, bool)):
                    self.err(p + "/" + r, "expected a number, got %s" % show(x))

        if not isinstance(value, dict):
            return self.err(path, "expected object, got %s" % show(value))
        for k, v in value.items():
            if k == "by_section" and by is not None:
                if not isinstance(v, dict):
                    self.err(path + "/by_section", "expected object, got %s" % show(v))
                    continue
                for kind, body in v.items():
                    if kind not in by.get("key_enum", ()):
                        self.err("%s/by_section/%s" % (path, kind), "unknown key (expected one of %s)"
                                 % "|".join(by.get("key_enum", ())))
                    elif not isinstance(body, dict):
                        self.err("%s/by_section/%s" % (path, kind), "expected object, got %s" % show(body))
                    else:
                        for n, x in body.items():
                            if n not in names:
                                self.err("%s/by_section/%s/%s" % (path, kind, n), "not a target name")
                            else:
                                one(x, "%s/by_section/%s/%s" % (path, kind, n))
            elif k not in names:
                self.err(path + "/" + k, "not a target name")
            else:
                one(v, path + "/" + k)

    def scalar(self, node, value, path, unit, nested=False):
        """Check one value (or one element of a list); returns False when it is wrong."""
        t = node["type"]
        if value is None and node.get("nullable", t == "path"):
            return True
        if t == "object":
            before = len(self.problems)
            self.walk(node, value, path, None)
            return len(self.problems) == before
        if t in ("number", "integer"):
            want = UNITS[unit][2] if unit else ("whole number" if t == "integer" else "number")
            if not is_num(value) or (t == "integer" and not float(value).is_integer()):
                self.err(path, "expected %s, got %s" % (want if t == "number" else "whole number", show(value)))
                return False
            if unit:
                lo, hi, _ = UNITS[unit]
                if (lo is not None and value < lo) or (hi is not None and value > hi):
                    self.err(path, "expected %s, got %s" % (want, show(value)))
                    return False
            if ("min" in node and value < node["min"]) or ("max" in node and value > node["max"]):
                self.err(path, "expected %s to %s, got %s" % (node.get("min", "-inf"), node.get("max", "inf"), show(value)))
                return False
            return True
        if t == "string":
            if not isinstance(value, str):
                self.err(path, "expected string, got %s" % show(value))
                return False
            if "enum" in node and value not in node["enum"]:
                self.err(path, "expected one of %s, got %s" % ("|".join(node["enum"]), show(value)))
                return False
            if "pattern" in node and not re.match(node["pattern"], value):
                self.err(path, "expected text matching %s, got %s" % (node["pattern"], show(value)))
                return False
            return True
        if t == "boolean":
            if not isinstance(value, bool):
                self.err(path, "expected true or false, got %s" % show(value))
                return False
            return True
        if t == "color":
            if not (isinstance(value, str) and COLOR.match(value)):
                self.err(path, "expected color #RRGGBB, got %s" % show(value))
                return False
            return True
        if t == "path":
            if not isinstance(value, str) or not value:
                self.err(path, "expected a relative file path%s, got %s"
                         % (" or null" if node.get("nullable", True) else "", show(value)))
                return False
            if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", value):
                self.err(path, "expected a relative path inside the format folder, not a URL, got %s" % show(value))
                return False
            if all(p in ("", ".") for p in re.split(r"[\\/]", value)):
                self.err(path, "expected a file path, got %s" % show(value))
                return False
            if value.startswith(("/", "\\", "~")) or re.match(r"^[A-Za-z]:", value):
                self.err(path, "expected a relative path inside the format folder, got %s" % show(value))
                return False
            if ".." in re.split(r"[\\/]", value):
                self.err(path, "'..' is not allowed in an asset path, got %s" % show(value))
                return False
            return True
        self.err(path, "schema type %s cannot hold a single value" % t)
        return False

    # -- checks across keys ---------------------------------------------------------------------------------------
    def num(self, path):
        v = lookup(self.spec, path)
        return v if is_num(v) else None

    def cross(self):
        W, H = self.num("/meta/canvas/w"), self.num("/meta/canvas/h")
        if W is None or H is None:
            return
        prof = lookup(self.spec, "/meta/profile")
        shape = {"vertical-short": (H > W, "taller than wide"), "landscape": (W > H, "wider than tall"),
                 "square": (W == H, "square")}.get(prof)
        if shape and not shape[0]:
            self.err("/meta/profile", "%s needs a canvas %s, canvas is %gx%g" % (prof, shape[1], W, H))
        self.box("/layout/knobs/title", W, H, skip_if_kind="none")
        self.box("/layout/knobs/view", W, H)
        bg = lookup(self.spec, "/layout/knobs/background")
        if isinstance(bg, dict) and isinstance(bg.get("colors"), list) and isinstance(bg.get("stops_share"), list):
            cols, stops = bg["colors"], bg["stops_share"]
            if bg.get("kind") == "solid" and len(cols) != 1:
                self.err("/layout/knobs/background/colors", "a solid background has one color, got %d" % len(cols))
            if len(stops) != len(cols):
                self.err("/layout/knobs/background/stops_share", "%d stops for %d colors" % (len(stops), len(cols)))
            elif all(is_num(s) for s in stops) and stops != sorted(stops):
                self.err("/layout/knobs/background/stops_share", "stops must ascend, got %s" % show(stops))
        top, h = self.num("/layout/knobs/art/top_px"), self.num("/layout/knobs/art/h_px")
        if top is not None and h is not None:
            if top + h > H:
                self.err("/layout/knobs/art", "top_px + h_px = %g is past the canvas height %g" % (top + h, H))
            cx, cy = self.num("/layout/knobs/art/cx_px"), self.num("/layout/knobs/art/cy_px")
            fw, fh = self.num("/layout/knobs/art/fit_w_px"), self.num("/layout/knobs/art/fit_h_px")
            if cx is not None and not 0 <= cx <= W:
                self.err("/layout/knobs/art/cx_px", "%g is outside the canvas width %g" % (cx, W))
            if cy is not None and not 0 <= cy <= h:
                self.err("/layout/knobs/art/cy_px", "%g is outside the band height %g" % (cy, h))
            if fw is not None and fw > W:
                self.err("/layout/knobs/art/fit_w_px", "%g is wider than the canvas %g" % (fw, W))
            if fh is not None and fh > h:
                self.err("/layout/knobs/art/fit_h_px", "%g is taller than the band %g" % (fh, h))
        size = self.num("/captions/knobs/size_px")
        if size is not None:
            one = self.num("/captions/knobs/one_line_y_px")
            if one is not None and not (0 <= one and one + size <= H):
                self.err("/captions/knobs/one_line_y_px", "line %g..%g is outside the canvas (height %g)" % (one, one + size, H))
            two = lookup(self.spec, "/captions/knobs/two_line_y_px")
            if isinstance(two, list) and len(two) == 2 and all(is_num(v) for v in two):
                if two[0] >= two[1]:
                    self.err("/captions/knobs/two_line_y_px", "the first line must be above the second, got %s" % show(two))
                elif not (0 <= two[0] and two[1] + size <= H):
                    self.err("/captions/knobs/two_line_y_px", "lines %g..%g are outside the canvas (height %g)"
                             % (two[0], two[1] + size, H))
        mw = self.num("/captions/knobs/max_w_px")
        if mw is not None and mw > W:
            self.err("/captions/knobs/max_w_px", "%g is wider than the canvas %g" % (mw, W))
        wpc = lookup(self.spec, "/captions/knobs/words_per_chunk")
        if isinstance(wpc, list) and len(wpc) == 2 and all(is_num(v) for v in wpc) and wpc[0] > wpc[1]:
            self.err("/captions/knobs/words_per_chunk", "fewest > most: %s" % show(wpc))
        pers = lookup(self.spec, "/layout/knobs/persistent")
        for i, p in enumerate(pers if isinstance(pers, list) else []):
            if isinstance(p, dict) and is_num(p.get("x_px")) and is_num(p.get("y_px")):
                x, y, s = p["x_px"], p["y_px"], p.get("size_px") if is_num(p.get("size_px")) else 0
                if not (0 <= x < W and 0 <= y and y + s <= H):
                    self.err("/layout/knobs/persistent/%d" % i, "(%g, %g) is outside the canvas %gx%g" % (x, y, W, H))
        end = lookup(self.spec, "/layout/knobs/end")
        if isinstance(end, dict) and end.get("kind") == "card":
            for k in ("card_s", "card_text", "card_bg", "card_fg"):
                if k not in end:
                    self.err("/layout/knobs/end/" + k, "missing (required for kind card)")
        title = lookup(self.spec, "/layout/knobs/title")
        if isinstance(title, dict) and title.get("kind") != "none":
            if title.get("when") == "hook" and is_num(title.get("hook_s")) and title["hook_s"] <= 0:
                self.err("/layout/knobs/title/hook_s", "a hook title needs hook_s above 0, got %s" % show(title["hook_s"]))
            if is_num(title.get("size_px")) and is_num(title.get("h_px")) and title["size_px"] > title["h_px"]:
                self.err("/layout/knobs/title/size_px", "%g is taller than the title box h_px %g"
                         % (title["size_px"], title["h_px"]))
        ch = lookup(self.spec, "/character/knobs")
        if isinstance(ch, dict):
            for k in ("poses", "expressions"):
                v = ch.get(k)
                if isinstance(v, list) and all(isinstance(x, str) for x in v) and len(set(v)) != len(v):
                    self.err("/character/knobs/" + k, "names repeat: %s" % show(v))
            ex = ch.get("expressions")
            if ch.get("level") in ("L0", "L1") and isinstance(ex, list) and ex not in ([], ["base"]):
                self.err("/character/knobs/expressions", "level %s has no faces: expressions must be [] or [\"base\"], got %s"
                         % (ch["level"], show(ex)))
        cam = lookup(self.spec, "/art/knobs/camera")
        if isinstance(cam, dict) and isinstance(cam.get("rigs"), list) and isinstance(cam.get("default_rig"), str):
            if cam["default_rig"] not in cam["rigs"]:
                self.err("/art/knobs/camera/default_rig", "%s is not in rigs %s" % (cam["default_rig"], show(cam["rigs"])))

    def box(self, path, W, H, skip_if_kind=None):
        b = lookup(self.spec, path)
        if not isinstance(b, dict) or (skip_if_kind and b.get("kind") == skip_if_kind):
            return
        x, y, w, h = (b.get(k) for k in ("x_px", "y_px", "w_px", "h_px"))
        if not all(is_num(v) for v in (x, y, w, h)):
            return
        if x < 0 or y < 0:
            self.err(path, "the box starts outside the canvas at (%g, %g)" % (x, y))
        if x + w > W:
            self.err(path, "x_px + w_px = %g is past the canvas width %g" % (x + w, W))
        if y + h > H:
            self.err(path, "y_px + h_px = %g is past the canvas height %g" % (y + h, H))
        r = b.get("r_px")
        if is_num(r) and r > min(w, h) / 2:
            self.err(path + "/r_px", "%g is more than half the box side %g" % (r, min(w, h)))

    def run(self):
        if not isinstance(self.spec, dict):
            self.err("/", "expected a JSON object")
            return self
        self.walk({"type": "object", "keys": self.schema["tree"]}, self.spec, "", None)
        self.cross()
        return self


# -- sources.json ---------------------------------------------------------------------------------------------------
def check_sources(src, leaves, spec=None):
    """Returns (problems [(key, msg)], summary dict)."""
    probs = []
    if not isinstance(src, dict):
        return [("/", "expected a JSON object keyed by spec paths")], {}
    for k in getattr(src, "dups", ()):
        probs.append((k, "key given more than once (only the last one would count)"))
    measured = [k for k, e in src.items() if isinstance(e, dict) and e.get("src") == "measured"]
    if measured and spec is not None and not isinstance(lookup(spec, "/meta/made_with/measure"), str):
        probs.append((measured[0], "src measured needs /meta/made_with/measure (the video-measure version) in the spec, got %s"
                      % show(lookup(spec, "/meta/made_with/measure") if lookup(spec, "/meta/made_with/measure") is not MISSING
                             else None)))
    entry_keys = set(load(SOURCES_SCHEMA, "schema")["entry"]["keys"])
    leafset = set(leaves)
    groups = {"/".join(l.split("/")[:i]) for l in leaves for i in range(3, l.count("/") + 1)}
    for key, e in src.items():
        parts = [p for p in key.split("/") if p]
        if not key.startswith("/") or not parts:
            probs.append((key, "not a path (paths start with /)"))
            continue
        if parts[0] == "meta":
            probs.append((key, "meta has no sources"))
            continue
        if key not in leafset and key not in groups:
            probs.append((key, "not a path of the spec (see spec.py paths)"))
            continue
        if not isinstance(e, dict):
            probs.append((key, "expected an object, got %s" % show(e)))
            continue
        for k in getattr(e, "dups", ()):
            probs.append((key, "field %s given more than once" % k))
        for k in e:
            if k not in entry_keys:
                probs.append((key, "unknown field %s" % k))
        want = KINDS.get(parts[1]) if len(parts) > 1 else None
        if e.get("kind") not in KINDS.values():
            probs.append((key, "kind: expected one of knob|target|rule|asset, got %s" % show(e.get("kind"))))
        elif want and e["kind"] != want:
            probs.append((key, "kind is %s but the path is under %s (expected %s)" % (e["kind"], parts[1], want)))
        if e.get("src") not in SRCS:
            probs.append((key, "src: expected one of %s, got %s" % ("|".join(SRCS), show(e.get("src")))))
        if e.get("kind") == "knob" or want == "knob":
            if e.get("owner") not in ("human", "calibration", "stand-in"):
                probs.append((key, "owner is required for a knob (human|calibration|stand-in), got %s" % show(e.get("owner"))))
        elif "owner" in e:
            probs.append((key, "owner is only for knobs"))
        if e.get("src") == "measured" and not (isinstance(e.get("refs"), list) and e["refs"]):
            probs.append((key, "refs are required for src measured"))
        if "refs" in e and not (isinstance(e["refs"], list) and all(isinstance(r, str) and re.match(r"^ref[0-9]+$", r)
                                                                     for r in e["refs"])):
            probs.append((key, "refs: expected a list like [\"ref1\", \"ref2\"], got %s" % show(e["refs"])))
        if e.get("src") == "chosen" and "round" not in e:
            probs.append((key, "round is required for src chosen"))
        if "round" in e and not (isinstance(e["round"], str) and re.match(r"^(R[0-9]{2}|([A-Z][A-Za-z0-9]*-)?draft)$", e["round"])):
            probs.append((key, "round: expected R01..R99 or a draft name (draft, M3-draft), got %s" % show(e["round"])))
        if "by" in e and e["by"] not in ("human", "stand-in"):
            probs.append((key, "by: expected human|stand-in, got %s" % show(e["by"])))
        if "lock" in e and not isinstance(e["lock"], bool):
            probs.append((key, "lock: expected true or false"))
        if "when" in e and not (isinstance(e["when"], str) and re.match(r"^\d{4}-\d{2}-\d{2}([T ][0-9:]+)?$", e["when"])):
            probs.append((key, "when: expected a date like 2026-12-14, got %s" % show(e["when"])))
        for k in ("note", "to_hit"):
            if k in e and not isinstance(e[k], str):
                probs.append((key, "%s: expected string" % k))
        if "consent" in e:
            c = e["consent"]
            if not (isinstance(c, dict) and all(isinstance(c.get(k), str) and c.get(k) for k in ("who", "when", "scope"))):
                probs.append((key, "consent: expected {who, when, scope}"))
    # which entry covers each leaf: the deepest key that is the leaf or one of its groups
    by_src, uncovered = {s: 0 for s in SRCS}, 0
    for leaf in leaves:
        if leaf.startswith("/meta/"):
            continue
        cover = None
        p = leaf
        while p.count("/") >= 2:
            if isinstance(src.get(p), dict):
                cover = src[p]
                break
            p = p.rsplit("/", 1)[0]
        if cover is None:
            uncovered += 1
        elif cover.get("src") in by_src:
            by_src[cover["src"]] += 1
    summary = {"entries": len(src), "default": by_src["default"], "by_src": by_src, "uncovered": uncovered}
    return probs, summary


# -- schema self-check ----------------------------------------------------------------------------------------------
def check_schema(schema):
    probs, count = [], [0]
    if schema.get("schema_version") != "0.1":
        probs.append(("/", "schema_version must be \"0.1\""))
    tree = schema.get("tree")
    if not isinstance(tree, dict):
        return [("/", "tree is missing")], 0

    def node_ok(node, path, name, kind):
        if not isinstance(node, dict):
            probs.append((path, "node must be an object"))
            return
        for k in node:
            if k not in NODE_FIELDS:
                probs.append((path, "unknown node field %s" % k))
        t = node.get("type")
        if t not in TYPES:
            probs.append((path, "type must be one of %s, got %s" % ("|".join(TYPES), show(t))))
            return
        if not (isinstance(node.get("doc"), str) and node["doc"].strip()):
            probs.append((path, "doc is missing"))
        unit = node.get("unit")
        if unit is not None and unit not in UNITS:
            probs.append((path, "unknown unit %s" % show(unit)))
        if name is not None:
            named = unit_of(name)
            if named != unit:
                probs.append((path, "the name says unit %s but the node says %s" % (named, unit)))
        if unit is not None and t not in ("number", "integer", "range", "array"):
            probs.append((path, "a %s cannot carry a unit" % t))
        for field, allowed in (("engine", FAMILIES), ("length", LENGTHS)):
            g = node.get(field)
            if g is not None and not (isinstance(g, dict) and g and all(k in allowed and v in ("required", "optional")
                                                                         for k, v in g.items())):
                probs.append((path, "%s must map %s to required|optional" % (field, "|".join(allowed))))
        if "enum" in node and not (isinstance(node["enum"], list) and node["enum"]):
            probs.append((path, "enum must be a non-empty list"))
        # the kind rule
        if kind == "targets" and t not in ("object", "range", "map", "integer", "number") and name != "targets":
            probs.append((path, "targets hold ranges, not %s" % t))
        if kind == "targets" and t in ("number", "integer"):
            probs.append((path, "targets hold ranges, not single values"))
        if kind == "knobs" and t == "range":
            probs.append((path, "knobs hold values, not ranges"))
        if kind == "assets" and t not in ("object", "map", "path"):
            probs.append((path, "assets hold paths, not %s" % t))
        if t == "object":
            if "same_as" in node:
                if schema_node(schema, node["same_as"]) is None:
                    probs.append((path, "same_as %s does not resolve" % node["same_as"]))
                return
            keys = node.get("keys")
            if not isinstance(keys, dict):
                probs.append((path, "an object needs keys"))
                return
            if name == "rules":
                if "text" not in keys or keys["text"].get("type") != "rules":
                    probs.append((path, "a rules object needs a text rules list"))
            for k, child in keys.items():
                node_ok(child, path + "/" + k, k, kind)
        elif t == "map":
            if "values" not in node:
                probs.append((path, "a map needs values"))
            else:
                node_ok(node["values"], path + "/*", None, kind)
        elif t in ("array", "range"):
            if t == "array" and "items" not in node:
                probs.append((path, "an array needs items"))
            if "items" in node:
                node_ok(dict(node["items"], doc=node["items"].get("doc", "item")), path + "/[]", None,
                        kind if t == "array" else None)
            count[0] += 1
        else:
            count[0] += 1
        if name == "rules" and t not in ("rules", "object"):
            probs.append((path, "rules is a text list or an object with a text list, not %s" % t))

    for dim, node in tree.items():
        if dim == "meta" or not isinstance(node, dict):
            node_ok(node, "/" + dim, dim, None)
            continue
        node_ok(dict(node, keys={}), "/" + dim, dim, None)      # the dimension node itself; its kinds follow
        for kind, child in (node.get("keys") or {}).items():
            if kind == "samples":
                if child.get("type") != "samples" or "targets" not in (node.get("keys") or {}):
                    probs.append(("/%s/samples" % dim, "samples is type samples, beside targets"))
            elif kind not in KINDS:
                probs.append(("/%s/%s" % (dim, kind), "a dimension holds only knobs, targets, samples, rules and "
                                                      "assets"))
            else:
                node_ok(child, "/%s/%s" % (dim, kind), kind, kind)
    # the dimension walk above visits every node twice below a dimension; keep unique problems and count once
    seen, out = set(), []
    for p in probs:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out, count[0]


def count_leaves(schema):
    _, n = check_schema(schema)
    return n


def _draft_module():
    import importlib.util
    sp = importlib.util.spec_from_file_location("vf_spec_draft", os.path.join(HERE, "spec_draft.py"))
    mod = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(mod)
    return mod


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check and read a video-forge format.json.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="check a format.json against the schema")
    v.add_argument("spec")
    v.add_argument("--sources")
    v.add_argument("--json", action="store_true")
    v.add_argument("--schema", default=SCHEMA)
    p = sub.add_parser("paths", help="list the leaf paths of a format.json")
    p.add_argument("spec")
    p.add_argument("--schema", default=SCHEMA)
    g = sub.add_parser("get", help="print the value at a path as JSON")
    g.add_argument("spec")
    g.add_argument("path")
    s = sub.add_parser("schema", help="check the schema itself")
    s.add_argument("--schema", default=SCHEMA)
    draft = _draft_module()
    draft.add_parser(sub)
    a = ap.parse_args(argv)
    if a.cmd == "draft":
        return draft.run(a, sys.modules[__name__])
    try:
        if a.cmd == "schema":
            probs, n = check_schema(load(a.schema, "schema"))
            for path, msg in probs:
                print("%s: %s" % (path, msg))
            print("INVALID %d problems" % len(probs) if probs else "OK schema 0.1 (%d leaves)" % n)
            return 1 if probs else 0
        spec = load(a.spec, "spec")
        if a.cmd == "get":
            val = lookup(spec, a.path)
            if val is MISSING:
                print("no such path: %s" % a.path, file=sys.stderr)
                return 1
            print(json.dumps(val, ensure_ascii=False, default=repr, indent=1 if isinstance(val, (dict, list)) else None))
            return 0
        schema = load(a.schema, "schema")
        val = Validator(schema, spec).run()
        if a.cmd == "paths":
            print("\n".join(val.leaves))
            return 0
        problems = list(val.problems)
        src_probs, summary = [], None
        if a.sources:
            src_probs, summary = check_sources(load(a.sources, "sources"), val.leaves, spec)
    except ReadError as e:
        print(str(e), file=sys.stderr)
        return 2
    meta = spec.get("meta", {}) if isinstance(spec, dict) else {}
    meta = meta if isinstance(meta, dict) else {}
    canvas = meta.get("canvas") if isinstance(meta.get("canvas"), dict) else {}
    family = (meta.get("engine") or {}).get("family") if isinstance(meta.get("engine"), dict) else None
    n = len(problems) + len(src_probs)
    if a.json:
        out = {"ok": n == 0, "id": meta.get("id"), "family": family, "canvas": canvas, "leaves": len(val.leaves),
               "problems": [{"path": p, "message": m, "file": "spec"} for p, m in problems]
                           + [{"path": p, "message": m, "file": "sources"} for p, m in src_probs],
               "sources": summary}
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0 if n == 0 else 1
    for path, msg in problems:
        print("%s: %s" % (path, msg))
    for key, msg in src_probs:
        print("sources %s: %s" % (key, msg))
    if summary:
        print("sources: %d entries; %d leaves src=default (not chosen by a person), %d measured, %d calibrated, "
              "%d chosen, %d given, %d without an entry" % (summary["entries"], summary["default"],
                                                           summary["by_src"]["measured"], summary["by_src"]["calibrated"],
                                                           summary["by_src"]["chosen"], summary["by_src"]["given"],
                                                           summary["uncovered"]))
    if n:
        print("INVALID %d problem%s" % (n, "" if n == 1 else "s"))
        return 1
    print("OK %s (%s, %gx%g@%g, %d leaves)" % (meta.get("id"), family, canvas.get("w"), canvas.get("h"),
                                               canvas.get("fps"), len(val.leaves)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
