#!/usr/bin/env python3
"""art_kit.py - measure the drawing side of a video.

Needs:  numpy, and ffmpeg/ffprobe on PATH.
Run:    uv run -q --with numpy python -I art_kit.py <command> ...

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
        C.die("needs numpy. Run: uv run -q --with numpy python -I %s %s ..." % (os.path.basename(__file__), cmd))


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
                      "line_pitch": median_or_none(pitches), "glyph_h": median_or_none(heights)}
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
    out["summary"] = {"w_range": [min(ws), max(ws)] if ws else None, "h_range": [min(hs), max(hs)] if hs else None}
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
                          "may have been read as a fixed zone")
        lines.append("suspect: " + out["suspect"])
    if band_rows:
        out["band_as_background"] = band_rows
        lines.append("band as background: %s (a full-width band of one colour read as background; these rows may "
                     "be a band with another colour, not unused rows)" % " ".join("%d-%d" % (a, b) for a, b in band_rows))
    C.emit(out, args, lines)


# ==== entry point (keep this block last) ====

def main(argv=None):
    ap = argparse.ArgumentParser(prog="art_kit.py", description=__doc__.split("\n\n")[0],
                                 epilog="Needs numpy: uv run -q --with numpy python -I art_kit.py <command> ...")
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
