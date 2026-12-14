#!/usr/bin/env python3
"""vm_common — helpers shared by the video-measure tools (art_kit, sound_kit, script_kit, refs, selftest, doctor).

Standard library + ffmpeg/ffprobe only. It never imports numpy: readers return raw bytes and the caller wraps
them (numpy.frombuffer). shorts_kit.py does not depend on this file.

Import it like this (isolated mode -I does not put the script folder on sys.path):

    import os, sys
    HERE = os.path.dirname(os.path.abspath(__file__))
    sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
    sys.path.insert(0, HERE)
    import vm_common as C
"""
import importlib
import json
import math
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _read_version():
    try:
        with open(os.path.join(os.path.dirname(HERE), "VERSION"), encoding="utf-8") as f:
            return f.read().strip() or "unknown"
    except OSError:
        return "unknown"


VERSION = _read_version()
MEASURER = {"name": "video-measure", "version": VERSION}


def measurer_stamp():
    """A fresh {"name", "version"} dict for the "measurer" key of every JSON result."""
    return dict(MEASURER)


def die(msg, code=2):
    """Print 'error: <msg>' to stderr and exit (2 = usage or runtime error)."""
    print("error: " + msg, file=sys.stderr)
    sys.exit(code)


def need_tools(*tools):
    """Exit with an error unless every tool (default: ffmpeg, ffprobe) is on PATH."""
    for tool in tools or ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            die("%s not found. Install ffmpeg and run again." % tool)


def need_package(module, package=None):
    """Import and return a module, or exit with the uv command that provides it instead of a traceback."""
    try:
        return importlib.import_module(module)
    except ImportError:
        package = package or module
        script = os.path.basename(sys.argv[0]) or "<script>"
        die("needs %s. Run: uv run -q --no-project --with %s python -I %s ..." % (package, package, script))


def run(cmd, binary=False, timeout=900):
    """Run a command and return (stdout, stderr). Exits with the last error lines when it fails."""
    try:
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    except FileNotFoundError:
        die("%s not found. Install it and run again." % cmd[0])
    except subprocess.TimeoutExpired:
        die("command did not finish in %d s: %s ..." % (timeout, " ".join(cmd[:6])))
    err = p.stderr.decode("utf-8", "replace")
    if p.returncode != 0:
        tail = err.strip().splitlines()[-6:]
        die("command failed: %s ...\n  %s" % (" ".join(cmd[:6]), "\n  ".join(tail)))
    return (p.stdout if binary else p.stdout.decode("utf-8", "replace")), err


def _frac(s):
    try:
        if "/" in s:
            a, b = s.split("/")
            return float(a) / float(b) if float(b) else 0.0
        return float(s)
    except (TypeError, ValueError):
        return 0.0


def probe(path):
    """ffprobe summary: file, duration, has_video, has_audio and, when present, width, height (rotation applied),
    fps, frames, vcodec, pix_fmt, variable_fps, acodec, sample_rate, channels."""
    if not os.path.exists(path):
        die("no such file: %s" % path)
    out, _ = run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path])
    info = json.loads(out)
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
    res = {"file": os.path.abspath(path),
           "duration": round(float(info.get("format", {}).get("duration", 0) or 0), 3),
           "has_video": bool(v), "has_audio": bool(a)}
    if v:
        fps = _frac(v.get("avg_frame_rate", "0")) or _frac(v.get("r_frame_rate", "0"))
        rfps = _frac(v.get("r_frame_rate", "0"))
        w, h = int(v.get("width", 0)), int(v.get("height", 0))
        for sd in v.get("side_data_list", []) or []:
            if "rotation" in sd and abs(int(sd["rotation"])) in (90, 270):
                w, h = h, w
        frames = int(v["nb_frames"]) if str(v.get("nb_frames", "")).isdigit() else (
            int(round(res["duration"] * fps)) if fps else None)
        res.update({"width": w, "height": h, "fps": round(fps, 3), "frames": frames,
                    "vcodec": v.get("codec_name"), "pix_fmt": v.get("pix_fmt"),
                    "variable_fps": bool(rfps and fps and abs(rfps - fps) / max(rfps, fps) > 0.01)})
    if a:
        res.update({"acodec": a.get("codec_name"), "sample_rate": int(a.get("sample_rate", 0) or 0),
                    "channels": a.get("channels")})
    return res


def canvas(info, fps=None):
    """The "canvas" key of a result measured on video: frame size and the fps of the grid actually measured."""
    return {"width": info.get("width"), "height": info.get("height"), "fps": fps if fps is not None else info.get("fps")}


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def add_output_args(parser):
    """Add the two output options every new tool shares: -o FILE and --json."""
    parser.add_argument("-o", "--out", help="write the result as JSON to this file")
    parser.add_argument("--json", action="store_true", help="print the result as JSON instead of the summary")


def emit(result, args, summary):
    """Output rule for the new tools: -o FILE writes JSON, --json prints JSON, otherwise print the summary."""
    if getattr(args, "out", None):
        write_json(args.out, result)
    if getattr(args, "json", False):
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        print(summary if isinstance(summary, str) else "\n".join(summary))


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def load_words(path):
    """Read word timings as [{"word", "start", "end"}] (seconds, sorted by start).
    Accepts a list, {"words": [...]}, or {"segments": [{"words": [...]}]}; items may use the keys
    word/start/end or the short keys w/s/e. Items without a start time are dropped."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        die("cannot read %s (%s)" % (path, e.strerror))
    except ValueError as e:
        die("%s is not valid JSON (%s)" % (path, e))
    raw = None
    if isinstance(data, list):
        raw = data
    elif isinstance(data, dict):
        if isinstance(data.get("words"), list):
            raw = data["words"]
        elif isinstance(data.get("segments"), list):
            raw = [w for seg in data["segments"] if isinstance(seg, dict) for w in (seg.get("words") or [])]
    if raw is None:
        die('%s has no word list (expected a list, {"words": [...]} or {"segments": [{"words": [...]}]})' % path)
    words = []
    for n, it in enumerate(raw, 1):
        if not isinstance(it, dict):
            continue
        start = it["start"] if "start" in it else it.get("s")
        end = it["end"] if "end" in it else it.get("e")
        text = it["word"] if "word" in it else it.get("w", "")
        if not _num(start):
            continue
        if not math.isfinite(start) or (_num(end) and not math.isfinite(end)):
            die("%s: word %d has a start or end time that is not a finite number" % (path, n))
        words.append({"word": str(text).strip(), "start": float(start),
                      "end": float(end) if _num(end) else float(start)})
    if not words:
        die("%s has no word with a start time" % path)
    words.sort(key=lambda w: w["start"])
    return words


def parse_roi(s, w=None, h=None):
    """'x:y:w:h' in px, or percentages like '10%:60%:80%:20%' of a w x h canvas -> (x, y, w, h) integers."""
    parts = str(s).replace(",", ":").split(":")
    if len(parts) != 4:
        die("a region is x:y:w:h, e.g. 90:1180:900:360 or 8%%:60%%:84%%:20%% (got %r)" % (s,))
    vals = []
    for i, part in enumerate(parts):
        base = (w, h, w, h)[i]
        try:
            if part.endswith("%"):
                if base is None:
                    die("a % region needs the frame size")
                vals.append(float(part[:-1]) / 100.0 * base)
            else:
                vals.append(float(part))
        except ValueError:
            die("a region is x:y:w:h in numbers (got %r)" % (s,))
    x, y, cw, ch = [int(round(v)) for v in vals]
    if cw <= 0 or ch <= 0:
        die("the region width and height must be larger than 0")
    if x < 0 or y < 0 or (w is not None and x + cw > w) or (h is not None and y + ch > h):
        die("region %d:%d:%d:%d leaves the frame%s" % (x, y, cw, ch, " (%dx%d)" % (w, h) if w and h else ""))
    return x, y, cw, ch


def _frame_filter(pix, roi, size):
    vf = ["format=" + pix]                      # convert first so that odd crop offsets stay exact
    if roi:
        vf.append("crop=%d:%d:%d:%d" % (roi[2], roi[3], roi[0], roi[1]))
    if size:
        vf.append("scale=%d:%d:flags=area" % (size[0], size[1]))
    return ",".join(vf)


def _read_frame(path, t, pix, bpp, roi, size, info):
    info = info or probe(path)
    if not info.get("has_video"):
        die("no video stream in %s" % path)
    w, h = size if size else ((roi[2], roi[3]) if roi else (info["width"], info["height"]))
    fps = info.get("fps") or 30.0
    raw, _ = run(["ffmpeg", "-nostdin", "-v", "error", "-ss", "%.4f" % max(0.0, t - 0.5 / fps), "-i", path,
                  "-frames:v", "1", "-vf", _frame_filter(pix, roi, size), "-f", "rawvideo", "-pix_fmt", pix, "-"],
                 binary=True)
    if len(raw) < w * h * bpp:
        die("could not read a frame at %.3f s from %s (is the time inside the video?)" % (t, path))
    return w, h, raw[:w * h * bpp]


def read_gray_frame(path, t, roi=None, size=None, info=None):
    """One frame at t seconds as 8-bit gray. roi=(x, y, w, h) crops, size=(w, h) scales (area filter).
    Returns (w, h, data) with len(data) == w * h, rows top to bottom."""
    return _read_frame(path, t, "gray", 1, roi, size, info)


def read_rgb_frame(path, t, roi=None, size=None, info=None):
    """One frame at t seconds as RGB24. Returns (w, h, data) with len(data) == w * h * 3."""
    return _read_frame(path, t, "rgb24", 3, roi, size, info)


def read_gray_frames(path, rate, size=None, roi=None, start=None, duration=None, info=None):
    """Frames picked at `rate` fps (ffmpeg fps filter: frames are selected, never blended) as 8-bit gray.
    Returns (w, h, [data, ...]); frame k shows the video at about start + k / rate seconds."""
    info = info or probe(path)
    if not info.get("has_video"):
        die("no video stream in %s" % path)
    w, h = size if size else ((roi[2], roi[3]) if roi else (info["width"], info["height"]))
    cmd = ["ffmpeg", "-nostdin", "-v", "error"]
    if start:
        cmd += ["-ss", "%.4f" % start]
    cmd += ["-i", path]
    if duration:
        cmd += ["-t", "%.4f" % duration]
    cmd += ["-an", "-vf", "fps=%g," % rate + _frame_filter("gray", roi, size), "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    raw, _ = run(cmd, binary=True)
    n = w * h
    return w, h, [raw[i * n:(i + 1) * n] for i in range(len(raw) // n)]


def read_audio_bytes(path, sr=16000, start=None, duration=None):
    """Audio as mono signed 16-bit little-endian PCM at `sr` Hz (2 bytes per sample)."""
    if not probe(path).get("has_audio"):
        die("no audio stream in %s" % path)
    cmd = ["ffmpeg", "-nostdin", "-v", "error"]
    if start:
        cmd += ["-ss", "%.4f" % start]
    cmd += ["-i", path]
    if duration:
        cmd += ["-t", "%.4f" % duration]
    cmd += ["-vn", "-ac", "1", "-ar", str(int(sr)), "-f", "s16le", "-"]
    raw, _ = run(cmd, binary=True)
    if not raw:
        die("no audio could be read from %s" % path)
    return raw
