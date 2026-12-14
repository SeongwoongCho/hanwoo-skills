#!/usr/bin/env python3
"""bench - measure how fast this machine renders video-forge sample scenes, and estimate render time.

Standard library only.

  python3 -I bench.py [--families flat2d,three3d] [--canvases vertical,landscape,square]
                      [--seconds 6] [--scale 1] [--out forge/bench.json]
  python3 -I bench.py --estimate 70 [--out forge/bench.json]      (no rendering; reads bench.json)

Each family x canvas cell renders the sample scene with `node render.js video`, one at a time, and the
wall-clock time is stored in bench.json (one file per machine). Re-measuring replaces only the cell with the
same (family, canvas, scale). A cell whose sample files do not exist is skipped, never invented.
Environment: VIDEO_FORGE_RENDER_JS replaces render.js; VIDEO_FORGE_SAMPLES replaces engine/samples (tests).
"""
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
SAMPLES = os.environ.get("VIDEO_FORGE_SAMPLES") or os.path.join(SKILL, "engine", "samples")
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


def render_cell(family, canvas, seconds, scale, tmp):
    """(result dict, None) or (None, skip reason)."""
    spec = os.path.join(SAMPLES, "specs", "%s-%s.json" % (family, canvas))
    timeline = os.path.join(SAMPLES, "timelines", "sample.json")
    scene = os.path.join(SAMPLES, "scenes", family, "all.js")
    if not all(os.path.isfile(p) for p in (spec, timeline, scene)):
        return None, "skipped: sample scene not found"
    try:
        c = read_json(spec)["meta"]["canvas"]
        canvas_info = {"name": canvas, "w": c["w"], "h": c["h"], "fps": c["fps"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None, "skipped: sample spec unreadable"
    node = shutil.which("node")
    if not node:
        return None, "skipped: node not found"
    out = os.path.join(tmp, "bench.mp4")
    cmd = [node, RENDER_JS, "video", "--spec", spec, "--timeline", timeline, "--scene", scene,
           "--from", "0", "--to", str(seconds), "--out", out]
    if scale != 1:
        cmd += ["--scale", str(scale)]
    t0 = time.monotonic()
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    wall = time.monotonic() - t0
    text = p.stdout.decode("utf-8", "replace")
    if p.returncode != 0:
        tail = (text.strip().splitlines() or [""])[-1][:160]
        return None, "skipped: render failed (exit %d) %s" % (p.returncode, tail)
    done = parse_done(text)
    frames = done[0] if done else int(round(seconds * c["fps"]))
    return {"family": family, "canvas": canvas_info, "scale": scale, "seconds": seconds, "frames": frames,
            "wall_s": round(wall, 2), "capture_fps": round(done[2], 2) if done else None,
            "render_s_per_video_s": round(wall / seconds, 3), "when": now()}, None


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


def estimate_table(bench, seconds, families, canvases, scale):
    lines = ["estimate for a %g s video (scale %g), from bench.json" % (seconds, scale),
             "%-8s %-10s %s" % ("family", "canvas", "render time")]
    cells = {}
    for r in (bench or {}).get("results", []):
        cells[(r["family"], r["canvas"]["name"], r["scale"])] = r
    for fam in families:
        for cv in canvases:
            r = cells.get((fam, cv, scale))
            val = "not measured" if r is None else "%.0f s" % (r["render_s_per_video_s"] * seconds)
            lines.append("%-8s %-10s %s" % (fam, cv, val))
    return "\n".join(lines)


def split(text, allowed, what):
    got = [x.strip() for x in text.split(",") if x.strip()]
    bad = [x for x in got if x not in allowed]
    if bad or not got:
        raise SystemExit("bench: unknown %s %s (choose from %s)" % (what, ",".join(bad) or "(none)", ",".join(allowed)))
    return got


def main(argv=None):
    ap = argparse.ArgumentParser(description="Measure render speed on this machine.")
    ap.add_argument("--families", default=",".join(FAMILIES))
    ap.add_argument("--canvases", default=",".join(CANVASES))
    ap.add_argument("--seconds", type=float, default=6.0)
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--out", default=os.path.join("forge", "bench.json"))
    ap.add_argument("--estimate", type=float, metavar="SECONDS")
    a = ap.parse_args(argv)
    families = split(a.families, FAMILIES, "family")
    canvases = split(a.canvases, CANVASES, "canvas")
    if a.seconds <= 0 or a.scale <= 0:
        raise SystemExit("bench: --seconds and --scale must be positive")

    if a.estimate is not None:
        bench = load_bench(a.out)
        if bench is None:
            print("no bench.json at %s: nothing measured yet (run bench.py first)" % a.out)
        print(estimate_table(bench, a.estimate, families, canvases, a.scale))
        return 0

    tmp = tempfile.mkdtemp(prefix="vf-bench-")
    results = []
    try:
        for fam in families:                      # one render at a time
            for cv in canvases:
                r, why = render_cell(fam, cv, a.seconds, a.scale, tmp)
                if r is None:
                    print("%-8s %-10s %s" % (fam, cv, why))
                    continue
                results.append(r)
                print("%-8s %-10s %d frames, wall %.1f s, capture %s fps, %.2f s per video second" % (
                    fam, cv, r["frames"], r["wall_s"], r["capture_fps"], r["render_s_per_video_s"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if not results:
        print("bench: nothing measured; %s not written" % a.out)
        return 0
    data = merge(load_bench(a.out), results, machine_info())
    folder = os.path.dirname(os.path.abspath(a.out))
    os.makedirs(folder, exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print("bench: wrote %s (%d cell(s) measured)" % (a.out, len(results)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
