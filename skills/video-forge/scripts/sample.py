#!/usr/bin/env python3
"""Sample renders for choosing rounds: a spec patch, a short window of the timeline, stills or a half-size video.

  sample.py sample --spec F [--patch P.json] --timeline T --scene S --out DIR
        [--from s --to s | --window 28] [--scale 0.5] [--stills t1,t2,t3,t4 | --stills auto]
        [--narration wav [--music f]] [--engine-dir D] [--first-frame check|warn] [--dry-run]
      The patch ({"/json/pointer": value, ...}) is laid over the spec and written as DIR/format.json, then checked
      with spec.py validate (a failed check is exit 2). Without --from/--to the window is --window seconds
      (default 28) in the middle of the timeline, moved as little as possible so that at least two scene cuts fall
      inside it; when no such window exists the middle one is kept with a warning. --stills renders stills into
      DIR/stills (auto: four spread evenly inside the window; default scale 1), otherwise DIR/sample.mp4 (default
      scale 0.5). With --narration that window of the narration (and of the music, looped) is cut with ffmpeg and
      mixed by mix.py into DIR/sample.mixed.mp4. DIR/sample.json records the window, the commands and the seconds
      each step took. --dry-run prints the commands, one per line, and writes nothing.
  sample.py variants <sample options> --patch NAME=P.json [NAME=P.json ...] --out DIR
      one sample per patch into DIR/<NAME>/, one after another; DIR/variants.json lists patch, files and seconds.
  sample.py side-by-side stills --out sheet.png [--height 640] NAME=FOLDER|FILE[,FILE...] ...
      one row per NAME (a folder's images, or its stills/ subfolder, in name order), one sheet; the row order goes
      to sheet.json next to the output (no labels are drawn on the sheet).
  sample.py side-by-side video --out side.mp4 NAME=FILE ...
      videos scaled to the first one's height and placed side by side (hstack); sound from the first; side.json.
  sample.py side-by-side audio --out ab.wav NAME=FILE ...
      video-measure sound_kit.py ab: clips joined with silence between, loudness matched; cue sheet in ab.json.

Heavy runs are not queued here: the caller puts the command behind whatever lock it uses.
Exit codes: 0 ok, 1 a render or mix failed, 2 bad input (patch, failed spec check, window), 3 ffmpeg/ffprobe
(or node, or numpy for audio) missing.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import importlib.util
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
RENDER = os.path.join(HERE, "render.js")
SPEC_PY = os.path.join(HERE, "spec.py")
MIX_PY = os.path.join(HERE, "mix.py")
CUT_MARGIN_S = 0.5            # a cut counts as inside the window only this far from either edge
STILLS_AUTO = 4
LABEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
IMAGES = (".png", ".jpg", ".jpeg")


class SampleError(Exception):
    """Bad input: exit 2."""


class Missing(Exception):
    """A tool is missing: exit 3."""


class Failed(Exception):
    """A run failed: exit with its code."""

    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def num(x):
    """A number as short text: 2.0 -> "2", 2.50 -> "2.5"."""
    return ("%.3f" % float(x)).rstrip("0").rstrip(".") or "0"


def need_ffmpeg():
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        raise Missing("ffmpeg and ffprobe are required")


def sound_kit():
    """video-measure's sound_kit.py: a compiled skill's own measure/scripts, else the sibling skill in the repo."""
    own = os.path.join(SKILL, "measure", "scripts", "sound_kit.py")
    if os.path.isdir(os.path.join(SKILL, "measure")):
        return own
    return os.path.join(os.path.dirname(SKILL), "video-measure", "scripts", "sound_kit.py")


# ---- patch ----------------------------------------------------------------------------------------------

def _unescape(token):
    return token.replace("~1", "/").replace("~0", "~")


def apply_patch(spec, patch):
    """A deep copy of spec with every JSON pointer of patch set to its value. The parent of each pointer must
    exist; an object may get a new key (spec.py validate then names unknown ones), an array index must exist."""
    out = json.loads(json.dumps(spec))
    for pointer, value in patch.items():
        if not isinstance(pointer, str) or not pointer.startswith("/"):
            raise SampleError("patch key %r is not a JSON pointer (it must start with /)" % (pointer,))
        tokens = [_unescape(t) for t in pointer[1:].split("/")]
        node = out
        for depth, tok in enumerate(tokens):
            last = depth == len(tokens) - 1
            where = "/" + "/".join(pointer[1:].split("/")[:depth + 1])
            if isinstance(node, dict):
                if last:
                    node[tok] = json.loads(json.dumps(value))
                elif tok in node:
                    node = node[tok]
                else:
                    raise SampleError("patch %s: no such path in the spec (%s is missing)" % (pointer, where))
            elif isinstance(node, list):
                if not re.fullmatch(r"0|[1-9][0-9]*", tok) or int(tok) >= len(node):
                    raise SampleError("patch %s: no such path in the spec (%s is not an index of a %d-item list)"
                                      % (pointer, where, len(node)))
                if last:
                    node[int(tok)] = json.loads(json.dumps(value))
                else:
                    node = node[int(tok)]
            else:
                raise SampleError("patch %s: no such path in the spec (%s is not an object or a list)"
                                  % (pointer, where))
    return out


def read_json(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise SampleError("cannot read %s %s: %s" % (what, path, e))


def read_patch(path):
    if not path:
        return {}
    patch = read_json(path, "patch")
    if not isinstance(patch, dict):
        raise SampleError("patch %s must be an object of JSON pointer -> value" % path)
    return patch


def validate(spec_file):
    """spec.py validate; raises SampleError with its report when the spec does not pass."""
    p = subprocess.run([sys.executable, "-I", SPEC_PY, "validate", spec_file], stdin=subprocess.DEVNULL,
                       capture_output=True, text=True)
    if p.returncode != 0:
        raise SampleError("the patched spec does not pass spec.py validate:\n%s%s" % (p.stdout, p.stderr))
    return p.stdout.strip()


def prepare_spec(spec_path, patch, out_dir, dry):
    """Patch the spec, write it (to out_dir/format.json, or a temporary folder on a dry run) and validate it."""
    spec = apply_patch(read_json(spec_path, "spec"), patch)
    folder = tempfile.mkdtemp(prefix="vf-sample-") if dry else out_dir
    try:
        os.makedirs(folder, exist_ok=True)
        target = os.path.join(folder, "format.json")
        with open(target, "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False, indent=2)
            f.write("\n")
        validate(target)
    finally:
        if dry:
            shutil.rmtree(folder, ignore_errors=True)
    return spec


# ---- window ---------------------------------------------------------------------------------------------

def timeline_facts(tl):
    """(duration, fps, sorted cut times strictly between 0 and the end)."""
    scenes = tl.get("scenes") or []
    fps = float(tl.get("fps") or 30)
    dur = tl.get("duration")
    if dur is None:
        dur = max([float(s.get("end", 0)) for s in scenes] or [0])
    dur = float(dur)
    if dur <= 0:
        raise SampleError("the timeline has no length (no duration and no scene ends)")
    cuts = sorted({float(s["start"]) for s in scenes if "start" in s and 0 < float(s["start"]) < dur})
    return dur, fps, cuts


def _inside(cuts, a, b):
    return [c for c in cuts if a + CUT_MARGIN_S <= c <= b - CUT_MARGIN_S]


def _keep_int(cuts):
    return [int(c) if float(c).is_integer() else c for c in cuts]


def choose_window(tl, length):
    """The --window seconds in the middle of the timeline, moved as little as possible to hold two cuts."""
    dur, fps, cuts = timeline_facts(tl)
    warnings = []
    if dur <= length:
        a, b, how = 0.0, dur, "whole"
    else:
        snap = lambda t: round(t * fps) / fps
        mid = snap((dur - length) / 2.0)
        a, how = mid, "middle"
        if len(_inside(cuts, mid, mid + length)) < 2:
            best = None
            for c1, c2 in zip(cuts, cuts[1:]):
                lo = max(0.0, c2 + CUT_MARGIN_S - length)
                hi = min(dur - length, c1 - CUT_MARGIN_S)
                lo, hi = _ceil_frame(lo, fps), _floor_frame(hi, fps)
                if lo > hi:
                    continue
                start = min(max(mid, lo), hi)
                if best is None or abs(start - mid) < abs(best - mid):
                    best = start
            if best is not None:
                a, how = best, "moved"
        b = a + length
    inside = _inside(cuts, a, b)
    if len(inside) < 2:
        warnings.append("no %s s window holds two scene cuts; taking %s-%s s with %d cut(s)"
                        % (num(length), num(a), num(b), len(inside)))
    return {"from": round(a, 4), "to": round(b, 4), "chosen_by": how, "cuts_inside": _keep_int(inside),
            "warnings": warnings}


def _ceil_frame(t, fps):
    f = t * fps
    return (round(f) if abs(f - round(f)) < 1e-6 else math.ceil(f)) / fps


def _floor_frame(t, fps):
    f = t * fps
    return (round(f) if abs(f - round(f)) < 1e-6 else math.floor(f)) / fps


def given_window(tl, a, b):
    dur, _, cuts = timeline_facts(tl)
    if not (0 <= a < b <= dur + 1e-6):
        raise SampleError("--from %s --to %s is not a window inside the timeline (0-%s s)" % (num(a), num(b), num(dur)))
    return {"from": a, "to": b, "chosen_by": "given", "cuts_inside": _keep_int(_inside(cuts, a, b)), "warnings": []}


def auto_stills(window):
    a, b = window["from"], window["to"]
    step = (b - a) / STILLS_AUTO
    return [round(a + (k + 0.5) * step, 2) for k in range(STILLS_AUTO)]


def parse_times(text):
    try:
        times = [float(x) for x in text.split(",") if x.strip()]
    except ValueError:
        raise SampleError("--stills needs auto or a comma list of seconds, got %r" % text)
    if not times or any(t < 0 for t in times):
        raise SampleError("--stills needs auto or a comma list of seconds, got %r" % text)
    return times


# ---- one sample -----------------------------------------------------------------------------------------

def plan(args, out, window):
    """The commands of one sample, in order: (step name, argv, files it makes)."""
    spec_file = os.path.join(out, "format.json")
    job = ["--spec", spec_file, "--timeline", os.path.abspath(args.timeline), "--scene", os.path.abspath(args.scene)]
    extra = []
    if args.engine_dir:
        extra += ["--engine-dir", args.engine_dir]
    if args.first_frame:
        extra += ["--first-frame", args.first_frame]
    steps = []
    if args.stills:
        times = auto_stills(window) if args.stills == "auto" else [round(t, 2) for t in parse_times(args.stills)]
        folder = os.path.join(out, "stills")
        files = [os.path.join(folder, "t%s.png" % ("%.2f" % t).rjust(6, "0")) for t in times]
        steps.append(("render", ["node", RENDER, "stills"] + job + ["--at", ",".join(num(t) for t in times),
                                                                     "--out", folder,
                                                                     "--scale", num(args.scale or 1)] + extra + ["--png"], files))
        return steps
    video = os.path.join(out, "sample.mp4")
    a, b = window["from"], window["to"]
    steps.append(("render", ["node", RENDER, "video"] + job + ["--out", video, "--scale", num(args.scale or 0.5),
                                                               "--from", num(a), "--to", num(b)] + extra, [video]))
    if args.narration:
        nar = os.path.join(out, "narration.window.wav")
        steps.append(("cut narration", ["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", num(a), "-t", num(b - a),
                                        "-i", os.path.abspath(args.narration), "-c:a", "pcm_s16le", nar], [nar]))
        mix = [sys.executable, "-I", MIX_PY, video, nar, os.path.join(out, "sample.mixed.mp4")]
        if args.music:
            mus = os.path.join(out, "music.window.wav")
            steps.append(("cut music", ["ffmpeg", "-nostdin", "-v", "error", "-y", "-stream_loop", "-1",
                                        "-i", os.path.abspath(args.music), "-af",
                                        "atrim=start=%s:end=%s,asetpts=PTS-STARTPTS" % (num(a), num(b)),
                                        "-c:a", "pcm_s16le", mus], [mus]))
            mix += ["--music", mus]
        steps.append(("mix", mix + ["--spec", spec_file], [os.path.join(out, "sample.mixed.mp4")]))
    return steps


def check_inputs(args):
    for what, path in (("spec", args.spec), ("timeline", args.timeline), ("scene", args.scene),
                       ("narration", args.narration), ("music", args.music)):
        if path and not os.path.isfile(path):
            raise SampleError("no such %s file: %s" % (what, path))
    if args.music and not args.narration:
        raise SampleError("--music needs --narration")
    if args.narration and args.stills:
        raise SampleError("--narration goes with a video sample, not with --stills")
    if (args.frm is None) != (args.to is None):
        raise SampleError("--from and --to go together")
    if args.scale is not None and not args.scale > 0:
        raise SampleError("--scale must be > 0")
    if not args.window > 0:
        raise SampleError("--window must be > 0")
    if args.stills and args.stills != "auto":
        parse_times(args.stills)


def pick_window(args):
    tl = read_json(args.timeline, "timeline")
    if args.frm is not None:
        return given_window(tl, args.frm, args.to)
    return choose_window(tl, args.window)


def run_step(name, argv):
    tool = argv[0]
    if tool in ("ffmpeg",):
        need_ffmpeg()
    elif tool == "node" and not shutil.which("node"):
        raise Missing("node is required for render.js")
    p = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode != 0:
        sys.stderr.write(p.stderr[-4000:])
        code = p.returncode if p.returncode in (1, 2, 3) else 1
        raise Failed(code, "%s failed (exit %d): %s" % (name, p.returncode, shlex.join(argv)))


def one_sample(args, patch, out, window, dry):
    """Write, check and render one sample into out. Returns its record (also written to out/sample.json)."""
    out = os.path.abspath(out)
    t0 = time.time()
    prepare_spec(args.spec, patch, out, dry)
    seconds = {"spec": round(time.time() - t0, 3)}
    steps = plan(args, out, window)
    if dry:
        for _, argv, _ in steps:
            print(shlex.join(argv))
        return None
    files = []
    for name, argv, made in steps:
        t = time.time()
        run_step(name, argv)
        seconds[name] = round(time.time() - t, 3)
        files += made
    rec = {"schema": "forge-sample/1", "spec": os.path.abspath(args.spec), "patch": patch,
           "timeline": os.path.abspath(args.timeline), "scene": os.path.abspath(args.scene),
           "kind": "stills" if args.stills else "video", "window": window, "files": files,
           "commands": [[sys.executable, "-I", SPEC_PY, "validate", os.path.join(out, "format.json")]]
           + [argv for _, argv, _ in steps],
           "seconds": seconds, "total_s": round(time.time() - t0, 3)}
    with open(os.path.join(out, "sample.json"), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(os.path.join(out, "sample.json"))
    return rec


def report_window(window):
    sys.stderr.write("window %s-%s s (%s, cuts inside: %s)\n" % (num(window["from"]), num(window["to"]),
                                                                window["chosen_by"],
                                                                ", ".join(num(c) for c in window["cuts_inside"])
                                                                or "none"))
    for w in window["warnings"]:
        sys.stderr.write("warning: %s\n" % w)


def cmd_sample(args):
    check_inputs(args)
    window = pick_window(args)
    report_window(window)
    one_sample(args, read_patch(args.patch), args.out, window, args.dry_run)


def named(items, what):
    pairs = []
    for item in items:
        label, sep, value = item.partition("=")
        if not sep or not value or not LABEL.match(label):
            raise SampleError("bad %s %r (want NAME=%s; NAME is letters, digits, _ . -)" % (what, item, what.upper()))
        if any(label == seen for seen, _ in pairs):
            raise SampleError("name %r is used twice" % label)
        pairs.append((label, value))
    return pairs


def cmd_variants(args):
    check_inputs(args)
    pairs = named(args.patch, "patch")
    patches = [(label, path, read_patch(path)) for label, path in pairs]
    window = pick_window(args)
    report_window(window)
    out = os.path.abspath(args.out)
    entries = []
    for label, path, patch in patches:            # one after another, never at the same time
        rec = one_sample(args, patch, os.path.join(out, label), window, args.dry_run)
        if rec:
            entries.append({"label": label, "patch_file": os.path.abspath(path), "patch": patch,
                            "files": rec["files"], "seconds": rec["total_s"]})
    if args.dry_run:
        return
    with open(os.path.join(out, "variants.json"), "w", encoding="utf-8") as f:
        json.dump({"schema": "forge-variants/1", "window": window, "variants": entries}, f, ensure_ascii=False,
                  indent=2)
        f.write("\n")
    print(os.path.join(out, "variants.json"))


# ---- side by side ---------------------------------------------------------------------------------------

def ffrun(argv):
    p = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if p.returncode != 0:
        raise Failed(1, "%s failed: %s" % (argv[0], p.stderr[-2000:]))
    return p.stdout


def size_of(path):
    out = ffrun(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                 "-of", "json", path])
    st = (json.loads(out).get("streams") or [{}])[0]
    if not st.get("width"):
        raise SampleError("no picture in %s" % path)
    return int(st["width"]), int(st["height"])


def images_of(value):
    if os.path.isdir(value):
        folder = os.path.join(value, "stills") if os.path.isdir(os.path.join(value, "stills")) else value
        files = sorted(os.path.join(folder, n) for n in os.listdir(folder) if n.lower().endswith(IMAGES))
        if not files:
            raise SampleError("no images in %s" % folder)
        return files
    files = [p for p in value.split(",") if p]
    for p in files:
        if not os.path.isfile(p):
            raise SampleError("no such file: %s" % p)
    return files


def even(n):
    return max(2, int(round(n / 2.0)) * 2)


def write_side_json(out, key, obj):
    path = os.path.splitext(out)[0] + ".json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump({key: obj, "out": os.path.abspath(out)}, f, ensure_ascii=False, indent=2)
        f.write("\n")


def sbs_stills(args):
    rows = [(label, images_of(value)) for label, value in named(args.items, "folder")]
    need_ffmpeg()
    w0, h0 = size_of(rows[0][1][0])
    h = even(args.height or min(h0, 640))
    w = even(w0 * h / float(h0))
    per_row = max(len(files) for _, files in rows)
    inputs, graph, row_names, n = [], [], [], 0
    for r, (label, files) in enumerate(rows):
        cells = []
        for p in files:
            inputs += ["-i", p]
            graph.append("[%d:v]scale=%d:%d,setsar=1,format=rgb24[c%d]" % (n, w, h, n))
            cells.append("[c%d]" % n)
            n += 1
        name = "[r%d]" % r
        pad = "pad=%d:%d:0:0:color=white" % (w * per_row, h)
        if len(cells) == 1:
            graph.append("%s%s%s" % (cells[0], pad, name))
        else:
            graph.append("%shstack=inputs=%d,%s%s" % ("".join(cells), len(cells), pad, name))
        row_names.append(name)
    if len(row_names) == 1:
        graph.append("%snull[out]" % row_names[0])
    else:
        graph.append("%svstack=inputs=%d[out]" % ("".join(row_names), len(row_names)))
    ffrun(["ffmpeg", "-nostdin", "-v", "error", "-y"] + inputs + ["-filter_complex", ";".join(graph), "-map", "[out]",
                                                                  "-frames:v", "1", args.out])
    write_side_json(args.out, "rows", [{"label": label, "files": files} for label, files in rows])
    print(args.out)


def sbs_video(args):
    cols = named(args.items, "file")
    for _, p in cols:
        if not os.path.isfile(p):
            raise SampleError("no such file: %s" % p)
    need_ffmpeg()
    _, h0 = size_of(cols[0][1])
    h = even(h0)
    inputs, graph = [], []
    for i, (_, p) in enumerate(cols):
        inputs += ["-i", p]
        graph.append("[%d:v]scale=-2:%d,setsar=1[v%d]" % (i, h, i))
    if len(cols) == 1:
        graph.append("[v0]null[out]")
    else:
        graph.append("%shstack=inputs=%d[out]" % ("".join("[v%d]" % i for i in range(len(cols))), len(cols)))
    ffrun(["ffmpeg", "-nostdin", "-v", "error", "-y"] + inputs +
          ["-filter_complex", ";".join(graph), "-map", "[out]", "-map", "0:a?", "-c:v", "libx264", "-preset",
           "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", args.out])
    write_side_json(args.out, "columns", [{"label": label, "file": p} for label, p in cols])
    print(args.out)


def sbs_audio(args):
    clips = named(args.items, "file")
    for _, p in clips:
        if not os.path.isfile(p):
            raise SampleError("no such file: %s" % p)
    need_ffmpeg()
    kit = sound_kit()
    if not os.path.isfile(kit):
        raise Missing("video-measure sound_kit.py not found at %s" % kit)
    if importlib.util.find_spec("numpy") is not None:
        head = [sys.executable, "-I"]
    elif shutil.which("uv"):
        head = ["uv", "run", "-q", "--no-project", "--with", "numpy", "python", "-I"]
    else:
        raise Missing("sound_kit.py ab needs numpy (or uv to fetch it)")
    p = subprocess.run(head + [kit, "ab", "-o", args.out] + ["%s=%s" % c for c in clips], stdin=subprocess.DEVNULL,
                       capture_output=True, text=True)
    sys.stdout.write(p.stdout)
    if p.returncode != 0:
        sys.stderr.write(p.stderr[-4000:])
        raise Failed(p.returncode if p.returncode in (1, 2, 3) else 1, "sound_kit.py ab failed")


# ---- command line ---------------------------------------------------------------------------------------

def add_sample_options(p, patch_many):
    p.add_argument("--spec", required=True)
    if patch_many:
        p.add_argument("--patch", nargs="+", required=True, metavar="NAME=P.json")
    else:
        p.add_argument("--patch", metavar="P.json")
    p.add_argument("--timeline", required=True)
    p.add_argument("--scene", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--from", dest="frm", type=float)
    p.add_argument("--to", type=float)
    p.add_argument("--window", type=float, default=28.0, help="window length when --from/--to are not given (s)")
    p.add_argument("--scale", type=float, help="default 0.5 for video, 1 for stills")
    p.add_argument("--stills", help="auto, or a comma list of seconds")
    p.add_argument("--narration")
    p.add_argument("--music")
    p.add_argument("--engine-dir")
    p.add_argument("--first-frame", choices=["check", "warn"])
    p.add_argument("--dry-run", action="store_true")


def parse(argv):
    ap = argparse.ArgumentParser(description="Sample renders, variants and side-by-side files for choosing rounds.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    add_sample_options(sub.add_parser("sample", help="one patched sample"), False)
    add_sample_options(sub.add_parser("variants", help="one sample per patch, one after another"), True)
    sbs = sub.add_parser("side-by-side", help="one file that shows every variant")
    kinds = sbs.add_subparsers(dest="kind", required=True)
    for kind in ("stills", "video", "audio"):
        k = kinds.add_parser(kind)
        k.add_argument("--out", required=True)
        k.add_argument("items", nargs="+", metavar="NAME=FILE")
        if kind == "stills":
            k.add_argument("--height", type=int, help="height of one cell (default: the first still's, at most 640)")
    return ap.parse_args(argv)


def main(argv=None):
    args = parse(argv)
    try:
        if args.cmd == "sample":
            cmd_sample(args)
        elif args.cmd == "variants":
            cmd_variants(args)
        else:
            if not os.path.isdir(os.path.dirname(os.path.abspath(args.out))):
                raise SampleError("no such folder for --out: %s" % os.path.dirname(os.path.abspath(args.out)))
            {"stills": sbs_stills, "video": sbs_video, "audio": sbs_audio}[args.kind](args)
    except SampleError as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    except Missing as e:
        sys.stderr.write("error: %s\n" % e)
        return 3
    except Failed as e:
        sys.stderr.write("error: %s\n" % e)
        return e.code
    except OSError as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
