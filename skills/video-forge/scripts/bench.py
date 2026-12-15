#!/usr/bin/env python3
"""bench - measure how fast this machine renders video-forge sample scenes, and estimate render time.

Standard library only.

  python3 -I bench.py [--families flat2d,three3d] [--canvases vertical,landscape,square]
                      [--scales 1,0.5] [--seconds S] [--out forge/bench.json]
  python3 -I bench.py --estimate 70 [--scales 1] [--out forge/bench.json]      (no rendering; reads bench.json)

Each family x canvas x scale cell renders the whole sample timeline (all.js: character, captions and the
motion scene; --seconds cuts it shorter) with `node render.js video`, one at a time. The fixed cost
(browser start, page and font load, encoder finish) is kept apart from the cost per frame:
  per_frame_ms  from render.js's `done N frames in S s` line (the frame loop only);
  startup_s     wall-clock time of the run less that loop time.
When a run prints no such line, the cell is rendered twice (1 s and the full length) and the two
wall-clock times give the per-frame cost (the difference) and the fixed cost (the rest).
render_s_per_video_s = per_frame_ms x fps / 1000, so an estimate is startup_s + render_s_per_video_s x length.
Results go to bench.json (one file per machine). Re-measuring replaces only the cells with the same
(family, canvas, scale). A cell whose sample files do not exist is skipped, never invented.
Exit 0 when every cell measured; 1 when any render failed (the failed cells are named; the measured
ones are still written) or when nothing was measured; 2 on bad arguments.
Environment: VIDEO_FORGE_RENDER_JS replaces render.js; VIDEO_FORGE_SAMPLES replaces engine/samples (tests).
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import datetime
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
RENDER_JS = os.environ.get("VIDEO_FORGE_RENDER_JS") or os.path.join(HERE, "render.js")
SAMPLES = os.environ.get("VIDEO_FORGE_SAMPLES") or next(
    (d for d in (os.path.join(SKILL, "engine", "samples"), os.path.join(SKILL, "runtime", "samples")) if os.path.isdir(d)),
    os.path.join(SKILL, "engine", "samples"))
SCHEMA = "video-forge-bench/1"
FAMILIES = ("flat2d", "three3d")
CANVASES = ("vertical", "landscape", "square")
DONE = re.compile(r"^done (\d+) frames in ([0-9.]+)s \(([0-9.]+) fps\)\s*$", re.M)


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def memory_gb():
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return round(int(line.split()[1]) / 1048576.0, 1)
    except (OSError, ValueError):
        pass
    return None


def probe():
    """The `render.js probe --json` dict, or {} when it cannot run."""
    node = shutil.which("node")
    if not node or not os.path.isfile(RENDER_JS):
        return {}
    try:
        p = subprocess.run([node, RENDER_JS, "probe", "--json"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=120)
        return json.loads(p.stdout.decode("utf-8", "replace")) if p.returncode == 0 else {}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}


def machine_info():
    pr = probe()
    return {"cpu_count": os.cpu_count(), "mem_gb": memory_gb(), "platform": "%s %s" % (platform.system(), platform.machine()),
            "os_release": platform.release(),
            "node": pr.get("node"), "browser": (pr.get("browser") or {}).get("product"), "ffmpeg": pr.get("ffmpeg")}


def forge_version():
    try:
        with open(os.path.join(SKILL, "VERSION"), encoding="utf-8") as f:
            return f.read().strip().splitlines()[0]
    except (OSError, IndexError):
        return None


def parse_done(text):
    """(frames, seconds, fps) from the last `done N frames in S s (F fps)` line, or None."""
    found = DONE.findall(text or "")
    if not found:
        return None
    n, s, fps = found[-1]
    return int(n), float(s), float(fps)


def timeline_length(path):
    """Length of a timeline in seconds (duration, else the last scene end), or None."""
    try:
        tl = read_json(path)
        if tl.get("duration"):
            return float(tl["duration"])
        return float(max(s["end"] for s in tl["scenes"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def split_cost(wall_short, frames_short, wall_full, frames_full):
    """(startup_s, per_frame_s) from two runs of different length (pure). Falls back to the full run
    alone (startup 0) when the two runs cannot be told apart."""
    if frames_full > frames_short and wall_full > wall_short:
        per = (wall_full - wall_short) / (frames_full - frames_short)
        return max(0.0, wall_short - per * frames_short), per
    return 0.0, wall_full / max(1, frames_full)


class RenderFailed(Exception):
    pass


def run_video(node, spec, timeline, scene, seconds, scale, tmp):
    """(wall seconds, stdout text) of one render; RenderFailed when render.js fails."""
    out = os.path.join(tmp, "bench.mp4")
    cmd = [node, RENDER_JS, "video", "--spec", spec, "--timeline", timeline, "--scene", scene,
           "--from", "0", "--to", "%g" % seconds, "--out", out]
    if scale != 1:
        cmd += ["--scale", "%g" % scale]
    t0 = time.monotonic()
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    wall = time.monotonic() - t0
    text = p.stdout.decode("utf-8", "replace")
    if p.returncode != 0:
        tail = (text.strip().splitlines() or [""])[-1][:160]
        raise RenderFailed("render failed (exit %d) %s" % (p.returncode, tail))
    return wall, text


def render_cell(family, canvas, seconds, scale, tmp):
    """("ok", result) | ("skip", reason) | ("fail", reason)."""
    spec = os.path.join(SAMPLES, "specs", "%s-%s.json" % (family, canvas))
    timeline = os.path.join(SAMPLES, "timelines", "sample.json")
    scene = os.path.join(SAMPLES, "scenes", family, "all.js")
    if not all(os.path.isfile(p) for p in (spec, timeline, scene)):
        return "skip", "skipped: sample scene not found"
    try:
        c = read_json(spec)["meta"]["canvas"]
        canvas_info = {"name": canvas, "w": c["w"], "h": c["h"], "fps": c["fps"]}
    except (OSError, ValueError, KeyError, TypeError):
        return "fail", "sample spec unreadable"
    node = shutil.which("node")
    if not node:
        return "fail", "node not found"
    length = seconds or timeline_length(timeline)
    if not length or length <= 0:
        return "fail", "sample timeline has no length"
    fps = c["fps"]
    try:
        wall, text = run_video(node, spec, timeline, scene, length, scale, tmp)
        done = parse_done(text)
        frames = done[0] if done else int(round(length * fps))
        if done:
            per = done[1] / max(1, done[0])
            startup = max(0.0, wall - done[1])
            how = "done line"
        else:
            short = min(1.0, length / 2)
            wall1, _ = run_video(node, spec, timeline, scene, short, scale, tmp)
            startup, per = split_cost(wall1, int(round(short * fps)), wall, frames)
            how = "two lengths"
    except RenderFailed as e:
        return "fail", str(e)
    return "ok", {"family": family, "canvas": canvas_info, "scale": scale, "seconds": length, "frames": frames,
                  "wall_s": round(wall, 2), "capture_fps": round(done[2], 2) if done else None,
                  "startup_s": round(startup, 2), "per_frame_ms": round(per * 1000, 1),
                  "render_s_per_video_s": round(per * fps, 3), "split_by": how, "when": now()}


def merge(old, new_results, machine):
    """Replace the cells with the same (family, canvas, scale); keep the others."""
    def key(r):
        return (r["family"], r["canvas"]["name"], r["scale"])
    fresh = set(key(r) for r in new_results)
    keep = [r for r in (old or {}).get("results", []) if key(r) not in fresh]
    return {"schema": SCHEMA, "updated": now(), "machine": machine, "forge_version": forge_version(),
            "results": keep + new_results}


def load_bench(path):
    if not os.path.isfile(path):
        return None
    try:
        data = read_json(path)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("schema") == SCHEMA else None


def estimate_seconds(r, length):
    """startup + per-video-second x length (cells from before startup_s count it as 0)."""
    return (r.get("startup_s") or 0.0) + r["render_s_per_video_s"] * length


def estimate_table(bench, seconds, families, canvases, scales):
    lines = ["estimate for a %g s video, from bench.json" % seconds,
             "%-8s %-10s %-6s %s" % ("family", "canvas", "scale", "render time")]
    cells = {}
    for r in (bench or {}).get("results", []):
        cells[(r["family"], r["canvas"]["name"], r["scale"])] = r
    for fam in families:
        for cv in canvases:
            for sc in scales:
                r = cells.get((fam, cv, sc))
                val = "not measured" if r is None else "%.0f s" % estimate_seconds(r, seconds)
                lines.append("%-8s %-10s %-6g %s" % (fam, cv, sc, val))
    return "\n".join(lines)


def split(text, allowed, what):
    got = [x.strip() for x in text.split(",") if x.strip()]
    bad = [x for x in got if x not in allowed]
    if bad or not got:
        raise SystemExit("bench: unknown %s %s (choose from %s)" % (what, ",".join(bad) or "(none)", ",".join(allowed)))
    return got


def scales_of(text):
    try:
        got = [float(x) for x in text.split(",") if x.strip()]
    except ValueError:
        got = []
    if not got or any(s <= 0 for s in got):
        raise SystemExit("bench: --scales must be positive numbers, e.g. 1,0.5")
    return got


def main(argv=None):
    ap = argparse.ArgumentParser(description="Measure render speed on this machine.")
    ap.add_argument("--families", default=",".join(FAMILIES))
    ap.add_argument("--canvases", default=",".join(CANVASES))
    ap.add_argument("--scales", default="1,0.5", help="device scale factors to measure (default 1,0.5)")
    ap.add_argument("--scale", dest="scales", help=argparse.SUPPRESS)
    ap.add_argument("--seconds", type=float, default=None, help="render only the first S seconds (default: the whole sample)")
    ap.add_argument("--out", default=os.path.join("forge", "bench.json"))
    ap.add_argument("--estimate", type=float, metavar="SECONDS")
    a = ap.parse_args(argv)
    families = split(a.families, FAMILIES, "family")
    canvases = split(a.canvases, CANVASES, "canvas")
    scales = scales_of(a.scales)
    if a.seconds is not None and a.seconds <= 0:
        raise SystemExit("bench: --seconds must be positive")

    if a.estimate is not None:
        bench = load_bench(a.out)
        if bench is None:
            print("no bench.json at %s: nothing measured yet (run bench.py first)" % a.out)
        print(estimate_table(bench, a.estimate, families, canvases, scales))
        return 0

    tmp = tempfile.mkdtemp(prefix="vf-bench-")
    results, failed = [], []
    try:
        for fam in families:                      # one render at a time
            for cv in canvases:
                for sc in scales:
                    status, r = render_cell(fam, cv, a.seconds, sc, tmp)
                    if status == "skip":
                        print("%-8s %-10s %-4g %s" % (fam, cv, sc, r))
                        continue
                    if status == "fail":
                        failed.append("%s %s scale %g: %s" % (fam, cv, sc, r))
                        print("%-8s %-10s %-4g FAILED: %s" % (fam, cv, sc, r))
                        continue
                    results.append(r)
                    print("%-8s %-10s %-4g %d frames, wall %.1f s, startup %.1f s, %.1f ms per frame, %.2f s per video second" % (
                        fam, cv, sc, r["frames"], r["wall_s"], r["startup_s"], r["per_frame_ms"], r["render_s_per_video_s"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if results:
        data = merge(load_bench(a.out), results, machine_info())
        folder = os.path.dirname(os.path.abspath(a.out))
        os.makedirs(folder, exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print("bench: wrote %s (%d cell(s) measured)" % (a.out, len(results)))
    if failed:
        print("bench: %d cell(s) failed:" % len(failed), file=sys.stderr)
        for f in failed:
            print("  " + f, file=sys.stderr)
        return 1
    if not results:
        print("bench: nothing measured; %s not written" % a.out, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
