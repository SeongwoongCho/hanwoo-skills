#!/usr/bin/env python3
"""art_kit.py - measure the drawing side of a video.

Needs:  numpy, and ffmpeg/ffprobe on PATH.
Run:    uv run -q --no-project --with numpy python -I art_kit.py <command> ...

Commands
  textrows  rows and x-extent of text ink at given times
  artbox    bounding box of the drawing inside a region, against a row-median background
  stroke    outline stroke width (horizontal dark runs) and the largest flat colours of a region
  zones     what stays put for the whole video, and which rows are never used
  camera    per-shot global motion (pan / zoom / rotate) from block phase correlation

All coordinates are canvas pixels of the measured video. No frame size is assumed.
Output: a short summary on stdout; -o FILE writes the JSON; --json prints the JSON.
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
sys.path.insert(0, HERE)
import vm_common as C

try:
    import numpy as np
except ImportError:                     # reported per command by need_numpy()
    np = None

COMMANDS = []                           # (name, help, add_arguments, run)


def command(name, help_text, add_arguments):
    """Register a subcommand. The entry point at the bottom builds the parser from COMMANDS."""
    def deco(fn):
        COMMANDS.append((name, help_text, add_arguments, fn))
        return fn
    return deco


def need_numpy(cmd):
    if np is None:
        C.die("needs numpy. Run: uv run -q --no-project --with numpy python -I %s %s ..." % (os.path.basename(__file__), cmd))


def open_video(path):
    if not os.path.isfile(path):
        C.die("no such file: %s" % path)
    info = C.probe(path)
    if not info.get("width") or not info.get("height"):
        C.die("no video stream in %s" % path)
    return info


def result(info, fps=None):
    """Start of every JSON result: who measured, and on which canvas."""
    f = info["fps"] if fps is None else fps
    return {"measurer": C.measurer_stamp(), "canvas": C.canvas(info, round(float(f or 0.0), 3))}


def gray(video, t, roi=None):
    """One frame (or its roi) as an int16 array [h, w] of gray levels 0..255."""
    w, h, raw = C.read_gray_frame(video, t, roi)
    return np.frombuffer(raw, np.uint8, w * h).reshape(h, w).astype(np.int16)


def runs(mask, min_len=1):
    """[(first, last)] of the True runs of a 1-D boolean array (inclusive ends)."""
    m = np.concatenate(([0], np.asarray(mask, np.int8), [0]))
    d = np.diff(m)
    starts = np.flatnonzero(d == 1)
    ends = np.flatnonzero(d == -1) - 1
    return [(int(a), int(b)) for a, b in zip(starts, ends) if b - a + 1 >= min_len]


def check_times(times):
    for t in times:
        if t < 0:
            C.die("--at must be 0 or more (got %g)" % t)


def unmeasured_note(reason, times):
    return "%s (t=%s)" % (reason, ", ".join("%g" % t for t in times))


def median_or_none(values, digits=1):
    return round(float(np.median(values)), digits) if len(values) else None


# ==== textrows ====

def _add_textrows(p):
    p.add_argument("video")
    p.add_argument("--at", type=float, nargs="+", required=True, metavar="T", help="times in seconds")
    p.add_argument("--roi", metavar="x:y:w:h", help="canvas px; default is the whole frame")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--ink-max", type=int, metavar="N", help="dark text: gray <= N is ink (default 110)")
    g.add_argument("--ink-min", type=int, metavar="N", help="light text: gray >= N is ink")
    p.add_argument("--min-rows", type=int, default=3, help="shortest band of ink rows to report (default 3)")
    C.add_output_args(p)


@command("textrows", "rows and x-extent of text ink at given times", _add_textrows)
def cmd_textrows(args):
    need_numpy("textrows")
    check_times(args.at)
    info = open_video(args.video)
    W, H = info["width"], info["height"]
    roi = C.parse_roi(args.roi, W, H) if args.roi else None
    rx, ry, rw, rh = roi if roi else (0, 0, W, H)
    ink_max = 110 if (args.ink_max is None and args.ink_min is None) else args.ink_max
    min_ink = max(2, int(round(0.005 * rw)))        # ink pixels a row needs to count as an ink row
    frames = []
    bad = []
    for t in args.at:
        a = gray(args.video, t, roi)
        ink = (a >= args.ink_min) if args.ink_min is not None else (a <= ink_max)
        # Text rows are mostly background. If rows with ink over 90% of the width fill more than half of the
        # roi height, the "ink" is the background itself (chosen with synthetic frames: a dark background gives
        # 100%, while a dense caption row of light glyphs on a chip reached 65%), so nothing was measured.
        if (ink.sum(axis=1) > 0.9 * rw).sum() > 0.5 * rh:
            bad.append(t)
            frames.append({"t": t, "bands": None, "x": None, "width": None, "center_x": None})
            continue
        bands = runs(ink.sum(axis=1) >= min_ink, args.min_rows)
        entry = {"t": t, "bands": [[ry + y0, ry + y1] for y0, y1 in bands], "x": None, "width": None, "center_x": None}
        if any(y0 == 0 or y1 == rh - 1 for y0, y1 in bands):
            entry["clipped"] = True         # a band touches the top or bottom roi edge and may be cut off
        if bands:
            in_band = np.zeros(rh, bool)
            for y0, y1 in bands:
                in_band[y0:y1 + 1] = True
            cols = np.flatnonzero(ink[in_band].sum(axis=0) >= 2)
            if len(cols):
                x0, x1 = rx + int(cols[0]), rx + int(cols[-1])
                entry.update(x=[x0, x1], width=x1 - x0 + 1, center_x=(x0 + x1) / 2.0)
        frames.append(entry)
    widths = [f["width"] for f in frames if f["width"]]
    heights = [b[1] - b[0] + 1 for f in frames for b in (f["bands"] or [])]
    pitches = [f["bands"][i + 1][0] - f["bands"][i][0] for f in frames for i in range(len(f["bands"] or []) - 1)]
    out = result(info)
    out["settings"] = {"roi": [rx, ry, rw, rh], "ink": ("gray >= %d" % args.ink_min) if args.ink_min is not None
                       else ("gray <= %d" % ink_max), "min_rows": args.min_rows, "min_ink_per_row": min_ink}
    out["frames"] = frames
    out["summary"] = {"max_width": max(widths) if widths else None,
                      "line_pitch": median_or_none(pitches), "glyph_h": median_or_none(heights),
                      "clipped": any(bool(f.get("clipped")) for f in frames)}   # a clipped band is in these values
    if bad:
        out["unmeasured"] = unmeasured_note("ink covers most of the roi: the background is darker than the text "
                                            "(this tool measures dark text on a light background; try --ink-min "
                                            "for light text)", bad)
    clipped = any(f.get("clipped") for f in frames)
    lines = ["textrows  %dx%d  ink: %s" % (W, H, out["settings"]["ink"])]
    for f in frames:
        if f["bands"] is None:
            lines.append("t=%.3f  unmeasured" % f["t"])
            continue
        rows = " ".join("[%d-%d]" % (a, b) for a, b in f["bands"]) or "none"
        xs = ("x %d..%d (w %d, centre %.1f)" % (f["x"][0], f["x"][1], f["width"], f["center_x"])) if f["x"] else "x none"
        lines.append("t=%.3f  rows %s  %s" % (f["t"], rows, xs))
    s = out["summary"]
    lines.append("max width %s px, line pitch %s px (band top to band top), glyph height %s px"
                 % (s["max_width"], s["line_pitch"], s["glyph_h"]))
    if clipped:
        lines.append("clipped: a band touches the top or bottom edge of the roi and may be cut off; "
                     "widen the roi and measure again")
    if bad:
        lines.append("unmeasured: " + out["unmeasured"])
    C.emit(out, args, lines)


# ==== artbox ====

def _add_artbox(p):
    p.add_argument("video")
    p.add_argument("--at", type=float, nargs="+", required=True, metavar="T", help="times in seconds")
    p.add_argument("--roi", required=True, metavar="x:y:w:h", help="the band the drawing lives in, canvas px")
    p.add_argument("--delta", type=int, default=14, help="gray distance from the row median that counts as ink (default 14)")
    C.add_output_args(p)


@command("artbox", "bounding box of the drawing inside a region", _add_artbox)
def cmd_artbox(args):
    need_numpy("artbox")
    check_times(args.at)
    info = open_video(args.video)
    roi = C.parse_roi(args.roi, info["width"], info["height"])
    rx, ry = roi[0], roi[1]
    frames = []
    bad = []
    for t in args.at:
        band = gray(args.video, t, roi)
        bg = np.median(band, axis=1, keepdims=True)      # light vertical gradient: each row against its own median
        ink = np.abs(band - bg) > args.delta
        r = np.flatnonzero(ink.sum(axis=1) > 2)
        c = np.flatnonzero(ink.sum(axis=0) > 2)
        if len(r) and len(c) and c[0] == 0 and c[-1] == roi[2] - 1 and r[0] == 0 and r[-1] == roi[3] - 1:
            bad.append(t)       # the box touches all four roi sides: no background was found inside the roi
            frames.append({"t": t, "x0": None, "x1": None, "w": None, "cx": None, "y0": None, "y1": None, "h": None})
        elif len(r) and len(c):
            x0, x1, y0, y1 = rx + int(c[0]), rx + int(c[-1]), ry + int(r[0]), ry + int(r[-1])
            entry = {"t": t, "x0": x0, "x1": x1, "w": x1 - x0 + 1, "cx": (x0 + x1) / 2.0,
                     "y0": y0, "y1": y1, "h": y1 - y0 + 1}
            sides = [n for n, hit in (("top", r[0] == 0), ("bottom", r[-1] == roi[3] - 1),
                                      ("left", c[0] == 0), ("right", c[-1] == roi[2] - 1)) if hit]
            if sides:
                entry["clipped_sides"] = sides      # the box touches these roi sides and may be cut off
            frames.append(entry)
        else:
            frames.append({"t": t, "x0": None, "x1": None, "w": None, "cx": None, "y0": None, "y1": None, "h": None})
    ws = [f["w"] for f in frames if f["w"]]
    hs = [f["h"] for f in frames if f["h"]]
    out = result(info)
    out["settings"] = {"roi": list(roi), "delta": args.delta, "background": "row median inside the roi"}
    out["frames"] = frames
    out["summary"] = {"w_range": [min(ws), max(ws)] if ws else None, "h_range": [min(hs), max(hs)] if hs else None,
                      "clipped": any(bool(f.get("clipped_sides")) for f in frames)}   # a clipped box is in the ranges
    if bad:
        out["unmeasured"] = unmeasured_note("the box touches all four sides of the roi: the background is not "
                                            "even, or the roi is smaller than the drawing", bad)
    lines = ["artbox  roi %s  delta %d" % (args.roi, args.delta)]
    for f in frames:
        if f["t"] in bad:
            lines.append("t=%.3f  unmeasured" % f["t"])
        elif f["w"]:
            lines.append("t=%.3f  x %d..%d (w %d, centre %.1f)  y %d..%d (h %d)"
                         % (f["t"], f["x0"], f["x1"], f["w"], f["cx"], f["y0"], f["y1"], f["h"]))
            if f.get("clipped_sides"):
                lines.append("clipped: t=%.3f touches the roi %s edge(s) and may be cut off; widen the roi "
                             "and measure again" % (f["t"], "/".join(f["clipped_sides"])))
        else:
            lines.append("t=%.3f  nothing above delta" % f["t"])
    lines.append("w range %s, h range %s" % (out["summary"]["w_range"], out["summary"]["h_range"]))
    if bad:
        lines.append("unmeasured: " + out["unmeasured"])
    C.emit(out, args, lines)


# ==== stroke ====

def _add_stroke(p):
    p.add_argument("video")
    p.add_argument("--at", type=float, required=True, metavar="T", help="time in seconds")
    p.add_argument("--roi", required=True, metavar="x:y:w:h", help="a region with outlined shapes, canvas px")
    p.add_argument("--dark-max", type=int, default=140, help="mean RGB below this is outline (default 140)")
    p.add_argument("--max-run", type=int, default=40, help="ignore dark runs longer than this many px (default 40)")
    p.add_argument("--top", type=int, default=8, help="how many colours to list (default 8)")
    C.add_output_args(p)


COLOR_MERGE = 6        # a colour within this many levels per channel of a more frequent one is counted with it
COLOR_SCAN = 4000      # only the most frequent exact colours are clustered


def flat_colors(a, top):
    """Largest flat colours of an RGB array [h, w, 3]: [{"hex", "share"}], most frequent first.
    Compression splits one flat fill into many near-identical colours, so close colours are merged into
    the most frequent one (whose exact value is the reported hex)."""
    total = a.shape[0] * a.shape[1]
    packed = (a[..., 0].astype(np.uint32) << 16) | (a[..., 1].astype(np.uint32) << 8) | a[..., 2]
    vals, counts = np.unique(packed, return_counts=True)
    order = np.argsort(-counts, kind="stable")[:COLOR_SCAN]
    rgb = np.stack(((vals[order] >> 16) & 255, (vals[order] >> 8) & 255, vals[order] & 255), axis=1).astype(np.int16)
    seeds = np.zeros((len(order), 3), np.int16)
    totals = []
    for i in range(len(order)):
        n = len(totals)
        if n:
            dist = np.abs(seeds[:n] - rgb[i]).max(axis=1)
            j = int(dist.argmin())
            if dist[j] <= COLOR_MERGE:
                totals[j] += int(counts[order[i]])
                continue
        seeds[n] = rgb[i]
        totals.append(int(counts[order[i]]))
    best = sorted(range(len(totals)), key=lambda j: -totals[j])[:top]
    return [{"hex": "#%02X%02X%02X" % tuple(int(v) for v in seeds[j]), "share": round(totals[j] / float(total), 4)}
            for j in best]


@command("stroke", "outline stroke width and the largest flat colours of a region", _add_stroke)
def cmd_stroke(args):
    need_numpy("stroke")
    check_times([args.at])
    info = open_video(args.video)
    roi = C.parse_roi(args.roi, info["width"], info["height"])
    w, h, raw = C.read_rgb_frame(args.video, args.at, roi, info=info)
    a = np.frombuffer(raw, np.uint8, w * h * 3).reshape(h, w, 3)
    dark = a.astype(np.float32).mean(axis=2) < args.dark_max
    # horizontal dark runs: pad every row with a light pixel on both sides so runs never cross rows
    d = np.diff(np.pad(dark, ((0, 0), (1, 1))).astype(np.int8).ravel())
    starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    lens = ends - starts
    x0 = (starts + 1) % (w + 2) - 1
    # a run that touches the left or right roi edge may continue outside it, so it is not a stroke width
    lens = lens[(lens <= args.max_run) & (x0 > 0) & (x0 + lens < w)]
    colors = flat_colors(a, args.top)
    out = result(info)
    out["settings"] = {"t": args.at, "roi": list(roi), "dark_max": args.dark_max, "max_run": args.max_run,
                       "color_merge": COLOR_MERGE}
    out["run_median"] = median_or_none(lens)
    out["run_mode"] = int(np.bincount(lens).argmax()) if len(lens) else None
    out["run_q25"] = round(float(np.percentile(lens, 25)), 1) if len(lens) else None
    out["run_q75"] = round(float(np.percentile(lens, 75)), 1) if len(lens) else None
    out["samples"] = int(len(lens))
    out["colors"] = colors
    if not len(lens):
        out["unmeasured"] = ("no dark run fits inside the roi without touching its left or right edge "
                             "(the roi may be narrower than the outline, or have no dark outline)")
    lines = ["stroke  t=%.3f  roi %s" % (args.at, args.roi),
             "horizontal dark runs: median %s px, mode %s px, quartiles %s~%s px (%d runs)"
             % (out["run_median"], out["run_mode"], out["run_q25"], out["run_q75"], out["samples"])]
    if "unmeasured" in out:
        lines.append("unmeasured: " + out["unmeasured"])
    lines += ["  %s  %5.1f%%" % (c["hex"], c["share"] * 100) for c in out["colors"]]
    C.emit(out, args, lines)


# ==== zones ====

ZONES_LONG_SIDE = 480      # analysis size: frames are shrunk by a whole factor until the long side is about this
ZONES_MAX_FRAMES = 400     # longer videos are sampled more sparsely than --every
ZONES_PRESENT = 0.95       # share of the sampled frames a pixel must be ink in to count as fixed


def gray_frames(video, rate, w, h, info=None):
    """Gray frames [h, w] (uint8), picked at `rate` fps and scaled to w x h, from one ffmpeg run (C.read_gray_frames)."""
    _, _, raws = C.read_gray_frames(video, rate, size=(w, h), info=info)
    return [np.frombuffer(raw, np.uint8).reshape(h, w) for raw in raws]


def row_background(g, delta):
    """Background gray level of every row, for a flat or vertically graded background.
    A row that is uniform from side to side shows the background; the other rows are interpolated from those.
    A running median over rows then drops uniform full-width bands thinner than 15% of the height.
    With hardly any uniform row (a photo, a 3D render) it falls back to the plain row median.
    Returns (profile, fell_back)."""
    lo, mid, hi = np.percentile(g, [5, 50, 95], axis=1)
    h = g.shape[0]
    uniform = np.flatnonzero((hi - lo) <= delta)
    fell_back = len(uniform) < max(3, 0.05 * h)
    profile = mid if fell_back else np.interp(np.arange(h), uniform, mid[uniform])
    k = max(3, int(0.3 * h) | 1)
    padded = np.concatenate((np.full(k // 2, profile[0]), profile, np.full(k // 2, profile[-1])))
    return np.median(np.lib.stride_tricks.sliding_window_view(padded, k), axis=1), fell_back


def dilate(mask, r):
    """Grow a boolean image by r pixels in every direction (square neighbourhood)."""
    h, w = mask.shape
    p = np.pad(mask, r)
    wide = np.zeros((h + 2 * r, w), bool)
    for dx in range(2 * r + 1):
        wide |= p[:, dx:dx + w]
    out = np.zeros((h, w), bool)
    for dy in range(2 * r + 1):
        out |= wide[dy:dy + h]
    return out


def components(mask):
    """4-connected components of a small boolean image: [(ys, xs)] index arrays. Plain flood fill."""
    h, w = mask.shape
    todo = mask.tolist()
    out = []
    for y0 in range(h):
        row = todo[y0]
        for x0 in range(w):
            if not row[x0]:
                continue
            row[x0] = False
            stack, ys, xs = [(y0, x0)], [], []
            while stack:
                y, x = stack.pop()
                ys.append(y)
                xs.append(x)
                for yy, xx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                    if 0 <= yy < h and 0 <= xx < w and todo[yy][xx]:
                        todo[yy][xx] = False
                        stack.append((yy, xx))
            out.append((np.array(ys), np.array(xs)))
    return out


def snap_box(ink, box, reach):
    """Move each side of box [x0, y0, x1, y1] (inclusive, full-resolution px) to the outermost ink row or
    column within `reach` px of it. `ink` is the full-resolution ink mask of one frame."""
    h, w = ink.shape
    x0, y0, x1, y1 = max(0, box[0]), max(0, box[1]), min(w - 1, box[2]), min(h - 1, box[3])
    rows = ink[:, x0:x1 + 1].sum(axis=1) >= 2
    top = [y for y in range(max(0, y0 - reach), min(h, y0 + reach + 1)) if rows[y]]
    bottom = [y for y in range(max(0, y1 - reach), min(h, y1 + reach + 1)) if rows[y]]
    y0 = top[0] if top else y0
    y1 = bottom[-1] if bottom else y1
    cols = ink[y0:y1 + 1, :].sum(axis=0) >= 2
    left = [x for x in range(max(0, x0 - reach), min(w, x0 + reach + 1)) if cols[x]]
    right = [x for x in range(max(0, x1 - reach), min(w, x1 + reach + 1)) if cols[x]]
    return [left[0] if left else x0, y0, right[-1] if right else x1, y1]


def _add_zones(p):
    p.add_argument("video")
    p.add_argument("--every", type=float, default=0.5, help="sample a frame every N seconds (default 0.5)")
    p.add_argument("--tol", type=int, default=6, help="gray levels a fixed pixel may drift over the video (default 6)")
    p.add_argument("--delta", type=int, default=14,
                   help="gray distance from the row background that counts as ink (default 14)")
    p.add_argument("--min-area", type=float, default=0.002,
                   help="smallest fixed zone to report, as a share of the frame (default 0.002)")
    C.add_output_args(p)


@command("zones", "what stays put for the whole video, and which rows are never used", _add_zones)
def cmd_zones(args):
    need_numpy("zones")
    info = open_video(args.video)
    W, H = info["width"], info["height"]
    if args.every <= 0:
        C.die("--every must be positive")
    if args.tol < 0 or args.delta < 0:
        C.die("--tol and --delta must be 0 or more")
    scale = max(1, int(math.ceil(max(W, H) / float(ZONES_LONG_SIDE))))
    aw, ah = max(1, W // scale), max(1, H // scale)
    every = max(args.every, (info["duration"] or 0.0) / ZONES_MAX_FRAMES)
    frames, ink_per_frame = [], []
    fallback_frames = 0
    bg_sum = np.zeros(ah)
    jumps = np.zeros(ah, np.int32)               # frames in which the background steps by > delta below row y
    ink_count = np.zeros((ah, aw), np.int32)
    for g in gray_frames(args.video, 1.0 / every, aw, ah, info):
        gi = g.astype(np.int16)
        bg, fell_back = row_background(gi, args.delta)
        fallback_frames += int(fell_back)
        bg_sum += bg
        jumps[:-1] += np.abs(np.diff(bg)) > args.delta
        ink = np.abs(gi - bg[:, None]) > args.delta
        ink_count += ink
        ink_per_frame.append(int(ink.sum()))
        frames.append(g)
    n = len(frames)
    if n < 2:
        C.die("got %d sampled frame(s); zones needs at least 2 (lower --every)" % n)
    lo, hi = np.percentile(np.stack(frames), [2.5, 97.5], axis=0)
    del frames
    unreliable = fallback_frames * 2 >= n
    ever = ink_count > 0
    fixed = (ink_count >= ZONES_PRESENT * n) & ((hi - lo) <= args.tol)

    quiet_rows = ever.sum(axis=1) <= int(0.005 * aw)
    never = [[y0 * scale, H - 1 if y1 == ah - 1 else (y1 + 1) * scale - 1]
             for y0, y1 in runs(quiet_rows, max(2, int(math.ceil(0.01 * ah))))]

    found = []                                   # ([x0, y0, x1, y1] in canvas px, share)
    for ys, xs in components(dilate(fixed, max(1, int(round(0.01 * aw))))):
        keep = fixed[ys, xs]
        share = float(keep.sum()) / (aw * ah)
        if share < args.min_area:
            continue
        ys, xs = ys[keep], xs[keep]
        found.append(([int(xs.min()) * scale, int(ys.min()) * scale,
                       (int(xs.max()) + 1) * scale - 1, (int(ys.max()) + 1) * scale - 1], share))
    if found:
        # sharpen the edges on one full-resolution frame: the sampled frame with the least ink on it
        t_ref = min(int(np.argmin(ink_per_frame)) * every, max(0.0, (info["duration"] or 0.0) - 0.05))
        full = gray(args.video, t_ref)
        ink_full = np.abs(full - row_background(full, args.delta)[0][:, None]) > args.delta
        found = [(snap_box(ink_full, b, scale + 1), share) for b, share in found]
    found.sort(key=lambda z: (-z[1], z[0][1], z[0][0]))

    # a full-width band of one colour is read as background: the estimate then steps between neighbouring rows
    edges = [int(y) for y in np.flatnonzero(jumps * 2 >= n)]
    cuts = [-1] + edges + [ah - 1]
    segments = [(a + 1, b) for a, b in zip(cuts, cuts[1:])]
    band_rows = []
    if edges and not unreliable:
        main = max(segments, key=lambda sg: sg[1] - sg[0])
        level = lambda sg: float(np.median(bg_sum[sg[0]:sg[1] + 1])) / n
        band_rows = [[a * scale, H - 1 if b == ah - 1 else (b + 1) * scale - 1] for a, b in segments
                     if abs(level((a, b)) - level(main)) > args.delta]
    fixed_share = sum(share for _, share in found)

    out = result(info, 1.0 / every)
    out["settings"] = {"every": round(every, 4), "tol": args.tol, "delta": args.delta, "min_area": args.min_area,
                       "analysis_size": [aw, ah], "present_min": ZONES_PRESENT,
                       "background": ("plain row median (fallback: too few uniform rows)" if unreliable else
                                      "per row: uniform rows, interpolated, running median over rows")}
    out["background_fallback_frames"] = fallback_frames
    out["frames_sampled"] = n
    lines = ["zones  %dx%d  %d frames, one every %.2fs" % (W, H, n, every)]
    if unreliable:
        out["fixed"] = out["never_used_rows"] = out["ever_used_share"] = None
        out["unmeasured"] = ("the background could not be estimated row by row in %d of %d frames "
                             "(no uniform rows: a photo, a 3D render or a sideways gradient)" % (fallback_frames, n))
        lines.append("unmeasured: " + out["unmeasured"])
        C.emit(out, args, lines)
        return
    out["fixed"] = [{"x": b[0], "y": b[1], "w": b[2] - b[0] + 1, "h": b[3] - b[1] + 1, "share": round(share, 4)}
                    for b, share in found]
    out["never_used_rows"] = never
    out["ever_used_share"] = round(float(ever.mean()), 4)
    lines += ["fixed  x %d  y %d  w %d  h %d  (%.1f%% of the frame)" % (z["x"], z["y"], z["w"], z["h"], z["share"] * 100)
              for z in out["fixed"]] or ["fixed  none"]
    lines.append("never used rows: %s" % (" ".join("%d-%d" % (a, b) for a, b in never) or "none"))
    lines.append("ever used: %.1f%% of the frame" % (out["ever_used_share"] * 100))
    if fallback_frames:
        lines.append("note: %d of %d frames used the plain row median as background" % (fallback_frames, n))
    if fixed_share > 0.5:
        out["suspect"] = ("the fixed zones cover more than half of the frame: a patterned background "
                          "may have been read as a fixed zone; never_used_rows is just as doubtful")
        lines.append("suspect: " + out["suspect"])
    if band_rows:
        out["band_as_background"] = band_rows
        lines.append("band as background: %s (a full-width band of one colour read as background; these rows may "
                     "be a band with another colour, not unused rows)" % " ".join("%d-%d" % (a, b) for a, b in band_rows))
    C.emit(out, args, lines)


# ==== camera ====

CAM_LONG_SIDE = 480        # analysis size: the long side is scaled to about this
CAM_TEXTURE_MIN = 2.0      # smaller eigenvalue of a block's gradient matrix; below it the block is flat or only an edge
CAM_PEAK_MIN = 0.05        # phase-correlation peak a block needs before its shift is trusted
CAM_MIN_BLOCKS = 6         # fewer trusted (or agreeing) blocks than this: the frame pair is not used
CAM_AGREE = 0.75           # px at analysis size: a block agrees with a motion model when it is this close to it
CAM_MAX_PROPOSALS = 2000   # block pairs tried as motion models per frame pair
CAM_STATIC = 0.004         # frame widths per second; slower than this is "not moving"
CAM_SECONDARY = 0.35       # a second motion above this share of the main one makes the shot "mixed"
CAM_MOVING_MIN = 0.1       # a shot that moves in less than this share of its pairs is "static"
CAM_CONF_MIN = 0.4         # below this the shot is "unknown"
# A block that holds still (a title band, a panel, a caption box) also "agrees" with a motion that shifts it by less
# than CAM_AGREE, and then pulls the size of that motion toward 0. Motion counts as slow when it shifts the farthest
# block by less than CAM_SLOW_SHIFT between the two frames of a pair; a slow shot is measured again over pairs that
# lie further apart, chosen so that even the slowest motion that counts as moving (CAM_STATIC) shifts the frame edge
# by CAM_SLOW_SHIFT. Twice CAM_AGREE, so that a still block at the edge lies clearly outside the moving model.
CAM_SLOW_SHIFT = 2 * CAM_AGREE


def phase_shift(a, b, window):
    """(dx, dy, peak): how far the content of block a has moved in block b, by phase correlation."""
    fa = np.fft.rfft2((a - a.mean()) * window)
    fb = np.fft.rfft2((b - b.mean()) * window)
    cross = fb * np.conj(fa)
    corr = np.fft.irfft2(cross / (np.abs(cross) + 1e-9), s=a.shape)
    h, w = corr.shape
    iy, ix = np.unravel_index(int(np.argmax(corr)), corr.shape)
    peak = float(corr[iy, ix])

    def fraction(before, after):        # sub-pixel part: the peak of a shifted image leaks into one neighbour
        side, sign = (after, 1.0) if after > before else (before, -1.0)
        return sign * side / (side + peak) if side > 0 else 0.0

    dy = iy + fraction(corr[(iy - 1) % h, ix], corr[(iy + 1) % h, ix])
    dx = ix + fraction(corr[iy, (ix - 1) % w], corr[iy, (ix + 1) % w])
    return (dx - w if dx > w / 2.0 else dx), (dy - h if dy > h / 2.0 else dy), peak


def hann2(h, w):
    return np.outer(np.hanning(h), np.hanning(w))


def texture(a):
    """Smaller eigenvalue of the gradient matrix of a block. It is near zero for a flat block and for a block
    that only holds a straight edge; neither pins a shift down in both directions."""
    gx = a[1:-1, 2:] - a[1:-1, :-2]
    gy = a[2:, 1:-1] - a[:-2, 1:-1]
    xx, yy, xy = float((gx * gx).mean()), float((gy * gy).mean()), float((gx * gy).mean())
    return (xx + yy) / 2.0 - math.sqrt(((xx - yy) / 2.0) ** 2 + xy * xy)


def fit_similarity(pos, move):
    """Translation + scale + rotation that best explains how the blocks moved.
    pos and move are complex arrays (x + iy): block centres, and their shifts. The model is
    move = t + c * pos, with t the shift of the frame centre and 1 + c = scale * exp(i * angle).
    Every pair of blocks proposes a model; the one most blocks agree with (within CAM_AGREE px) wins and is
    refined by least squares on the agreeing blocks. Returns (t, c, agreeing mask)."""
    n = len(pos)
    i, j = np.triu_indices(n, 1)
    if len(i) > CAM_MAX_PROPOSALS:                      # big grids: a fixed, repeatable subset of the pairs
        pick = np.random.RandomState(0).choice(len(i), CAM_MAX_PROPOSALS, replace=False)
        i, j = i[pick], j[pick]
    c = (move[j] - move[i]) / (pos[j] - pos[i])
    t = move[i] - c * pos[i]
    miss = np.abs(move[None, :] - t[:, None] - c[:, None] * pos[None, :])
    best = int(np.argmax((miss <= CAM_AGREE).sum(axis=1)))
    keep = miss[best] <= CAM_AGREE
    t_fit, c_fit = t[best], c[best]
    for _ in range(3):
        if int(keep.sum()) < 3:
            break
        p0, m0 = pos[keep].mean(), move[keep].mean()
        c_fit = (np.conj(pos[keep] - p0) * (move[keep] - m0)).sum() / (np.abs(pos[keep] - p0) ** 2).sum()
        t_fit = m0 - c_fit * p0
        again = np.abs(move - t_fit - c_fit * pos) <= CAM_AGREE
        if (again == keep).all():
            break
        keep = again
    return t_fit, c_fit, keep


def pair_motion(f0, f1, grid, whole_window, block_window):
    """Global motion between two gray frames. Returns None when too few blocks can be trusted, else
    {"tx", "ty" (px), "scale", "angle" (radians, clockwise on screen), "trusted", "inliers"}."""
    h, w = f0.shape
    gx, gy, peak = phase_shift(f0, f1, whole_window)       # coarse whole-frame shift, so blocks can follow fast pans
    gx, gy = (int(round(gx)), int(round(gy))) if peak >= CAM_PEAK_MIN else (0, 0)
    bh, bw = h // grid, w // grid
    pos, move = [], []
    for i in range(grid):
        for j in range(grid):
            y0, x0 = i * bh, j * bw
            y1, x1 = y0 + gy, x0 + gx
            if y1 < 0 or x1 < 0 or y1 + bh > h or x1 + bw > w:
                continue
            a = f0[y0:y0 + bh, x0:x0 + bw]
            if texture(a) < CAM_TEXTURE_MIN:
                continue
            dx, dy, peak = phase_shift(a, f1[y1:y1 + bh, x1:x1 + bw], block_window)
            if peak < CAM_PEAK_MIN:
                continue
            pos.append(complex(x0 + bw / 2.0 - w / 2.0, y0 + bh / 2.0 - h / 2.0))
            move.append(complex(gx + dx, gy + dy))
    if len(pos) < CAM_MIN_BLOCKS:
        return None
    t, c, keep = fit_similarity(np.array(pos), np.array(move))
    if int(keep.sum()) < CAM_MIN_BLOCKS:
        return None
    move = np.array(move)
    return {"tx": float(t.real), "ty": float(t.imag), "scale": float(abs(1.0 + c)),
            "angle": float(np.angle(1.0 + c)), "trusted": len(pos), "inliers": int(keep.sum()),
            "still": int(((np.abs(move) <= CAM_AGREE) & ~keep).sum())}   # held still, outside the model


def pair_rates(pairs, gap, aw):
    """Per-second rates [pan x, pan y (frame widths), zoom (%), rotate (deg)] of readable pairs gap seconds apart."""
    return np.array([[p["tx"] / aw / gap, p["ty"] / aw / gap, (p["scale"] ** (1.0 / gap) - 1.0) * 100.0,
                      math.degrees(p["angle"]) / gap] for p in pairs])


def edge_shift(dx, dy, zoom, rot, gap, aw, reach):
    """px a motion (per-second rates) moves a block `reach` px from the centre in gap seconds, at analysis size."""
    return (math.hypot(dx, dy) * aw + (abs(zoom) / 100.0 + abs(math.radians(rot))) * reach) * gap


def read_cuts(args, duration):
    """Cut times from --cuts, else from --measure (measure.json: scan.cuts[].t), else none."""
    cuts = []
    if args.cuts:
        try:
            cuts = [float(x) for x in args.cuts.split(",") if x.strip()]
        except ValueError:
            C.die("bad --cuts %r (want seconds separated by commas)" % args.cuts)
    elif args.measure:
        path = os.path.join(args.measure, "measure.json") if os.path.isdir(args.measure) else args.measure
        if not os.path.isfile(path):
            C.die("no measure.json at %s" % path)
        with open(path, encoding="utf-8") as f:
            scan = json.load(f).get("scan") or {}
        cuts = [float(c["t"]) for c in scan.get("cuts") or []]
    for t in cuts:
        if t < 0:
            C.die("cut times must be 0 or more (got %g)" % t)
    return sorted(t for t in set(cuts) if 0.0 < t < duration)


def classify(pan_x, pan_y, zoom_pct, rot_deg):
    """Kind of a motion given in per-second units, compared as frame widths per second at the frame edge."""
    parts = {"pan": math.hypot(pan_x, pan_y), "zoom": abs(zoom_pct) / 100.0 * 0.5, "rotate": abs(math.radians(rot_deg)) * 0.5}
    main = max(parts, key=lambda k: parts[k])
    if parts[main] < CAM_STATIC:
        return "static", parts
    others = [k for k in parts if k != main and parts[k] >= CAM_STATIC and parts[k] >= CAM_SECONDARY * parts[main]]
    return ("mixed" if others else main), parts


def _add_camera(p):
    p.add_argument("video")
    p.add_argument("--measure", metavar="DIR_OR_JSON", help="measure folder or measure.json; shots come from scan.cuts")
    p.add_argument("--cuts", metavar="t1,t2,...", help="cut times in seconds (wins over --measure)")
    p.add_argument("--step", type=float, default=0.2, help="seconds between the two frames of a pair (default 0.2)")
    p.add_argument("--grid", type=int, default=8, help="blocks per side (default 8)")
    C.add_output_args(p)


def shown(v, n):
    """v rounded to n places for a printed line, without a negative zero ("-0.00" reads as a direction)."""
    return round(v, n) + 0.0


@command("camera", "per-shot global motion: pan, zoom, rotate", _add_camera)
def cmd_camera(args):
    need_numpy("camera")
    info = open_video(args.video)
    W, H = info["width"], info["height"]
    duration = float(info["duration"] or 0.0)
    if args.step <= 0 or args.grid < 3:
        C.die("--step must be positive and --grid at least 3")
    k = CAM_LONG_SIDE / float(max(W, H))
    aw, ah = max(args.grid * 8, int(round(W * k))), max(args.grid * 8, int(round(H * k)))
    whole_window = hann2(ah, aw)
    block_window = hann2(ah // args.grid, aw // args.grid)
    edges = [0.0] + read_cuts(args, duration) + [duration]
    guard = 1.0 / float(info["fps"] or 30.0)           # a sample this close to a cut may belong to either shot
    per_shot = [[] for _ in range(len(edges) - 1)]     # per shot: one entry per frame pair (None = not usable)
    ends = [[] for _ in per_shot]                       # per shot: the index of the later frame of each pair
    frames = gray_frames(args.video, 1.0 / args.step, aw, ah, info)

    def inside(i, t0, t1):
        lo = edges[i] + (guard if i else 0.0)
        hi = edges[i + 1] - (guard if i < len(per_shot) - 1 else 0.0)
        return t0 >= lo and t1 <= hi

    for n in range(1, len(frames)):
        for i in range(len(per_shot)):
            if inside(i, (n - 1) * args.step, n * args.step):
                per_shot[i].append(pair_motion(frames[n - 1].astype(np.float32), frames[n].astype(np.float32),
                                               args.grid, whole_window, block_window))
                ends[i].append(n)
                break
    # the longer gap for slow shots: the slowest moving motion (CAM_STATIC) shifts the frame edge by CAM_SLOW_SHIFT
    span = max(1, int(math.ceil(CAM_SLOW_SHIFT / (CAM_STATIC * aw) / args.step - 1e-9)))
    reach = abs(complex(aw / 2.0 - aw // args.grid / 2.0, ah / 2.0 - ah // args.grid / 2.0))   # farthest block centre

    def still_share(pairs, moving):
        """Median share of the trusted blocks that held still outside the model, over the moving pairs."""
        ps = [p for p, m in zip(pairs, moving) if m]
        return round(float(np.median([p["still"] / float(p["trusted"]) for p in ps])), 3) if ps else 0.0

    def slow_check(shot, frames, shot_ends, jumped, span):
        """Measure a slow shot again over pairs span samples apart. A pair that spans a jump (a large shift in one
        step) is left out. The values are replaced when these pairs can be trusted; otherwise slow_unchecked says why."""
        gap = span * args.step
        first = shot_ends[0] - 1 if shot_ends else 0
        last = shot_ends[-1] if shot_ends else 0
        far = [pair_motion(frames[n - span].astype(np.float32), frames[n].astype(np.float32), args.grid,
                           whole_window, block_window)
               for n in range(first + span, last + 1) if not any(n - span < m <= n for m in jumped)]
        good = [p for p in far if p]
        if not far:
            shot["slow_unchecked"] = ("the motion is slow and the shot holds no pair of frames %.1fs apart (shorter, "
                                      "or broken by jumps): a still overlay may have pulled the size toward 0, and the kind "
                                      "may be wrong too (static or pan)" % gap)
            return
        trust = float(np.median([p["inliers"] / float(p["trusted"]) for p in good])) if good else 0.0
        cover = min(1.0, float(np.median([p["trusted"] for p in good])) / (0.25 * args.grid * args.grid)) if good else 0.0
        conf = round(trust * cover * len(good) / float(len(far)), 2)
        if len(good) < 2 or conf < CAM_CONF_MIN:
            shot["slow_unchecked"] = ("the motion is slow and the frame pairs %.1fs apart cannot be trusted "
                                      "(confidence %.2f): a still overlay may have pulled the size toward 0, and the kind may "
                                      "be wrong too (static or pan)" % (gap, conf))
            return
        rates = pair_rates(good, gap, aw)
        moving = np.array([classify(*r)[0] != "static" for r in rates])
        share = float(moving.sum()) / len(good)
        dx, dy, zoom, rot = [float(x) for x in np.median(rates[moving] if share >= CAM_MOVING_MIN else rates, axis=0)]
        kind = classify(dx, dy, zoom, rot)[0] if share >= CAM_MOVING_MIN else "static"
        if kind == "static" and shot["kind"] != "static":
            # the short pairs moved, but over the longer gap the still blocks win. That is either still overlays over
            # a moving part, or a picture that does not move as one (depth, a moving subject) and so no longer agrees
            # on one motion. The two cannot be told apart here, so the short values stay and the shot is marked.
            shot["slow_unchecked"] = ("the motion is slow and over frame pairs %.1fs apart the still blocks win (%.0f%% "
                                      "of the pairs move): still overlays over a moving part, or a picture that does not "
                                      "move as one; the short-pair values are kept" % (gap, share * 100))
            return
        shot["kind"] = kind
        shot["pan"] = {"dx_per_s": round(dx, 4), "dy_per_s": round(dy, 4)}
        shot["zoom_pct_per_s"] = round(zoom, 2)
        shot["rotate_deg_per_s"] = round(rot, 2)
        shot["moving_share"] = round(share, 3)
        shot["confidence"] = conf
        shot["pair_gap_s"] = round(gap, 3)
        shot["still_share"] = still_share(good, moving)
        shot["jumps"] = len(jumped)

    shots = []
    for i, pairs in enumerate(per_shot):
        shot = {"i": i, "start": round(edges[i], 3), "end": round(edges[i + 1], 3), "kind": "unknown",
                "pan": {"dx_per_s": None, "dy_per_s": None}, "zoom_pct_per_s": None, "rotate_deg_per_s": None,
                "moving_share": None, "confidence": 0.0, "pairs": len(pairs), "jumps": 0,
                "pair_gap_s": args.step, "still_share": None}
        good_at = [k for k, p in enumerate(pairs) if p]
        good = [pairs[k] for k in good_at]
        if not pairs:
            shot["unmeasured"] = "no frame pair fits inside the shot (shorter than --step, or a single frame)"
        elif len(good) < 2:
            shot["unmeasured"] = ("only %d of %d frame pairs could be read: too little texture "
                                  "(a flat, dark or noisy picture, or a cut between the frames)" % (len(good), len(pairs)))
        else:
            rates = pair_rates(good, args.step, aw)
            moved = {k: classify(*r)[0] != "static" for k, r in zip(good_at, rates)}
            # a camera move lasts: a moving pair between two readable pairs that both hold still is a jump (a cut
            # that was not given, a flash), not camera motion. It is left out and counted. An unreadable neighbour,
            # or none (the first and last pair of a shot), says nothing, so such a pair is never a jump.
            jump = np.array([moved[k] and moved.get(k - 1) is False and moved.get(k + 1) is False for k in good_at])
            moving = np.array([moved[k] for k in good_at]) & ~jump
            steady = int((~jump).sum())
            shot["jumps"] = int(jump.sum())
            trust = float(np.median([p["inliers"] / float(p["trusted"]) for p in good]))
            cover = min(1.0, float(np.median([p["trusted"] for p in good])) / (0.25 * args.grid * args.grid))
            shot["confidence"] = round(trust * cover * len(good) / float(len(pairs)), 2)
            if shot["confidence"] < CAM_CONF_MIN:
                if len(good) < CAM_CONF_MIN * len(pairs):
                    why = "only %d of %d frame pairs are readable (too little texture, or cuts)" % (len(good), len(pairs))
                else:
                    why = ("the blocks do not agree on one motion (a flat drawing, moire, a fast turn "
                           "or a large moving object)")
                shot["unmeasured"] = "confidence %.2f is below %.2f: %s" % (shot["confidence"], CAM_CONF_MIN, why)
            elif steady < 2:
                shot["unmeasured"] = "%d of %d readable frame pairs are jumps (cuts not given?)" % (shot["jumps"], len(good))
            else:
                share = float(moving.sum()) / steady
                use = rates[moving] if share >= CAM_MOVING_MIN else rates[~jump]
                dx, dy, zoom, rot = [float(x) for x in np.median(use, axis=0)]
                shot["kind"] = classify(dx, dy, zoom, rot)[0] if share >= CAM_MOVING_MIN else "static"
                shot["pan"] = {"dx_per_s": round(dx, 4), "dy_per_s": round(dy, 4)}
                shot["zoom_pct_per_s"] = round(zoom, 2)
                shot["rotate_deg_per_s"] = round(rot, 2)
                shot["moving_share"] = round(share, 3)
                shot["still_share"] = still_share(good, moving)
                if edge_shift(dx, dy, zoom, rot, args.step, aw, reach) < CAM_SLOW_SHIFT:
                    jumped = [n for n, p, j in zip([ends[i][k] for k in good_at], good, jump)
                              if j and edge_shift(*pair_rates([p], args.step, aw)[0], args.step, aw, reach) >= CAM_SLOW_SHIFT]
                    slow_check(shot, frames, ends[i], jumped, span)
                    if shot.get("slow_unchecked"):
                        shot["still_share"] = None      # short pairs cannot tell a still block from a slow motion
                if shot["jumps"]:
                    shot["suspect"] = ("%d frame pair(s) jumped between still pairs and were left out: "
                                       "cuts inside the shot? Pass --cuts or --measure" % shot["jumps"])
        shots.append(shot)

    total = sum(s["end"] - s["start"] for s in shots) or 1.0
    kinds = {}
    for s in shots:
        kinds[s["kind"]] = kinds.get(s["kind"], 0.0) + (s["end"] - s["start"]) / total
    known = [s for s in shots if s["kind"] != "unknown"]
    known_time = sum(s["end"] - s["start"] for s in known)
    out = result(info, 1.0 / args.step)
    out["settings"] = {"step": args.step, "grid": args.grid, "analysis_size": [aw, ah],
                       "static_below_widths_per_s": CAM_STATIC, "confidence_min": CAM_CONF_MIN,
                       "slow_pair_gap_s": round(span * args.step, 3),
                       "cuts_from": "--cuts" if args.cuts else ("--measure" if args.measure else "none (one shot)")}
    out["shots"] = shots
    out["summary"] = {"moving_share": round(sum(s["moving_share"] * (s["end"] - s["start"]) for s in known) / known_time, 3)
                      if known_time else None,
                      "kinds": {k: round(v, 3) for k, v in sorted(kinds.items())},
                      "unknown_shots": len(shots) - len(known),
                      "slow_unchecked_shots": sum(1 for s in shots if s.get("slow_unchecked"))}
    if not known:
        out["unmeasured"] = "no shot could be estimated (reasons per shot)"
    lines = ["camera  %dx%d  %d shot(s), frame pairs %.2fs apart, %dx%d blocks" % (W, H, len(shots), args.step, args.grid, args.grid)]
    for s in shots:
        if s["kind"] == "unknown":
            lines.append("shot %d  %.2f-%.2f  unknown (confidence %.2f): %s"
                         % (s["i"], s["start"], s["end"], s["confidence"], s["unmeasured"]))
        else:
            lines.append("shot %d  %.2f-%.2f  %-6s pan %+.3f,%+.3f w/s  zoom %+.2f %%/s  rotate %+.2f deg/s  moving %.0f%%  confidence %.2f"
                         % (s["i"], s["start"], s["end"], s["kind"], shown(s["pan"]["dx_per_s"], 3), shown(s["pan"]["dy_per_s"], 3),
                            shown(s["zoom_pct_per_s"], 2), shown(s["rotate_deg_per_s"], 2), s["moving_share"] * 100, s["confidence"]))
            if s["pair_gap_s"] != args.step:
                lines.append("  slow: measured over frame pairs %.1fs apart; %.0f%% of the blocks held still (overlays?)"
                             % (s["pair_gap_s"], s["still_share"] * 100))
            if s.get("slow_unchecked"):
                lines.append("  slow_unchecked: " + s["slow_unchecked"])
            if s.get("suspect"):
                lines.append("  suspect: " + s["suspect"])
    lines.append("kinds by time: %s" % ", ".join("%s %.0f%%" % (k, v * 100) for k, v in out["summary"]["kinds"].items()))
    if not args.cuts and not args.measure and any(s["jumps"] for s in shots):
        lines.append("note: no --cuts or --measure, so the whole video is read as one shot")
    if out["summary"]["unknown_shots"]:
        lines.append("%d shot(s) could not be estimated: write their camera move on the shot sheet by hand"
                     % out["summary"]["unknown_shots"])
    C.emit(out, args, lines)


# ==== entry point (keep this block last) ====

def main(argv=None):
    ap = argparse.ArgumentParser(prog="art_kit.py", description=__doc__.split("\n\n")[0],
                                 epilog="Needs numpy: uv run -q --no-project --with numpy python -I art_kit.py <command> ...")
    sub = ap.add_subparsers(dest="cmd", metavar="<command>")
    for name, help_text, add_arguments, fn in COMMANDS:
        sp = sub.add_parser(name, help=help_text, description=help_text)
        add_arguments(sp)
        sp.set_defaults(run=fn)
    args = ap.parse_args(argv)
    if not getattr(args, "run", None):
        ap.print_help(sys.stderr)
        sys.exit(2)
    args.run(args)


if __name__ == "__main__":
    main()
