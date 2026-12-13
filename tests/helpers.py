"""Test helpers: build synthetic video/audio with ffmpeg and run the skill scripts and repo tools.

Standard library only. Tests never depend on files outside the repository; every clip is made in a temp folder.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(REPO, "skills", "video-measure")
SCRIPTS = os.path.join(SKILL, "scripts")
HAVE_NUMPY = importlib.util.find_spec("numpy") is not None
HAVE_PRAAT = importlib.util.find_spec("parselmouth") is not None
HEAVY = os.environ.get("VM_HEAVY") == "1"


def _run(cmd, ok, timeout, cwd=None, env=None):
    full_env = dict(os.environ, **env) if env else None
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       text=True, timeout=timeout, cwd=cwd, env=full_env)
    if ok and p.returncode != 0:
        raise AssertionError("exit %d: %s\n%s" % (p.returncode, " ".join(cmd[:8]), p.stderr[-2000:]))
    return p


def run_script(name, *args, ok=True, timeout=600, cwd=None, env=None):
    """Run SCRIPTS/<name> as [sys.executable, "-I", path, *args]. Returns CompletedProcess(text=True).
    With ok=True a non-zero exit code raises AssertionError carrying the tail of stderr."""
    return _run([sys.executable, "-I", os.path.join(SCRIPTS, name)] + [str(a) for a in args], ok, timeout, cwd, env)


def run_json(name, *args, **kw):
    """run_script(name, *args, "--json", **kw) and parse its stdout as JSON."""
    return json.loads(run_script(name, *args, "--json", **kw).stdout)


def run_tool(relpath, *args, ok=True, timeout=600, env=None):
    """Run REPO/tools/<relpath>. A .py file runs as [sys.executable, "-I", ...], a .sh file as ["bash", ...]."""
    path = os.path.join(REPO, "tools", relpath)
    head = ["bash", path] if relpath.endswith(".sh") else [sys.executable, "-I", path]
    return _run(head + [str(a) for a in args], ok, timeout, None, env)


def ff(*args, timeout=600):
    """ffmpeg -v error -y <args>. Raises AssertionError(stderr) on failure."""
    p = subprocess.run(["ffmpeg", "-v", "error", "-y"] + [str(a) for a in args], stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)
    if p.returncode != 0:
        raise AssertionError("ffmpeg failed: " + p.stderr[-2000:])


def tmp(testcase, prefix="vm-"):
    """Make a temp folder, remove it with testcase.addCleanup, return its path."""
    d = tempfile.mkdtemp(prefix=prefix)
    testcase.addCleanup(shutil.rmtree, d, ignore_errors=True)
    return d


def lavfi_video(path, source, seconds, fps=30, audio=None, crf=10, extra=()):
    """Encode a lavfi source graph (string) to path: libx264 yuv420p, -r fps, -t seconds.
    audio is a lavfi audio source (string) or None. A .mkv path gets pcm_s16le audio, anything else aac 192k.
    The sources inside the graph must set their own rate (r=<fps>); -r only pins the output rate."""
    cmd = ["-f", "lavfi", "-i", source]
    if audio:
        cmd += ["-f", "lavfi", "-i", audio]
    cmd += ["-t", "%g" % seconds, "-r", "%g" % fps, "-c:v", "libx264", "-preset", "veryfast",
            "-crf", str(crf), "-pix_fmt", "yuv420p"]
    if audio:
        cmd += ["-c:a", "pcm_s16le"] if path.endswith(".mkv") else ["-c:a", "aac", "-b:a", "192k"]
    ff(*(cmd + list(extra) + [path]))
    return path


def solid_scenes(path, scenes, size=(270, 480), fps=30, audio=None):
    """scenes = [(seconds, "color name or 0xRRGGBB")]. Makes a clip of solid-color scenes joined by hard cuts.
    Returns the list of cut times (seconds)."""
    w, h = size
    parts, labels, edges, acc = [], [], [], 0.0
    for i, (sec, col) in enumerate(scenes):
        parts.append("color=c=%s:s=%dx%d:r=%g:d=%g[s%d]" % (col, w, h, fps, sec, i))
        labels.append("[s%d]" % i)
        acc += sec
        edges.append(round(acc, 6))
    if len(scenes) == 1:
        graph = parts[0].rsplit("[", 1)[0]
    else:
        graph = ";".join(parts) + ";" + "".join(labels) + "concat=n=%d:v=1:a=0" % len(scenes)
    lavfi_video(path, graph, acc, fps=fps, audio=audio)
    return edges[:-1]


def read_json(path):
    """Read a utf-8 JSON file."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def probe(path):
    """ffprobe summary used by tests: width, height, fps, frames, duration, vcodec, acodec (None when absent)."""
    out = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", path],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120, check=True).stdout
    info = json.loads(out)
    v = next((s for s in info["streams"] if s.get("codec_type") == "video"), None)
    a = next((s for s in info["streams"] if s.get("codec_type") == "audio"), None)
    res = {"duration": float(info["format"].get("duration", 0) or 0), "vcodec": None, "acodec": None,
           "width": None, "height": None, "fps": None, "frames": None}
    if v:
        num, den = v["avg_frame_rate"].split("/")
        res.update(width=int(v["width"]), height=int(v["height"]), fps=float(num) / float(den),
                   frames=int(v.get("nb_read_frames") or v.get("nb_frames") or 0), vcodec=v.get("codec_name"))
    if a:
        res["acodec"] = a.get("codec_name")
    return res
