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

sys.dont_write_bytecode = True          # tests import skill scripts as modules: no __pycache__ beside them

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
    cmd += ["-t", "%g" % seconds, "-r", fps_text(fps), "-c:v", "libx264", "-preset", "veryfast",
            "-crf", str(crf), "-pix_fmt", "yuv420p"]
    if audio:
        cmd += ["-c:a", "pcm_s16le"] if path.endswith(".mkv") else ["-c:a", "aac", "-b:a", "192k"]
    ff(*(cmd + list(extra) + [path]))
    return path


def fps_text(fps):
    """A frame rate for ffmpeg. Text such as "60000/1001" goes as it is ("%g" would round it to 59.9401)."""
    return fps if isinstance(fps, str) else "%g" % fps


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


def class_tmp(cls, prefix="vm-"):
    """Temp folder for setUpClass; removed when the whole test class is done."""
    d = tempfile.mkdtemp(prefix=prefix)
    cls.addClassCleanup(shutil.rmtree, d, ignore_errors=True)
    return d


STORY_SECONDS = 8.0


def story_clip(path, size=(270, 480), fps=30, audio=True):
    """A clip with known answers (8 s): 3 hard cuts, a caption band that changes 6 times (white boxes on a darker
    background), a dark box that slides for 1.2 s, two frozen stretches and a tone with one pause.
    The geometry is proportional, so every frame size and fps gets the same timeline. Returns the planted truth."""
    w, h = size
    scenes = [(2.0, "0x303030"), (2.5, "0x707070"), (1.5, "0x404040"), (2.0, "0x808080")]
    band_y, band_h = int(h * 0.70) // 2 * 2, int(h * 0.12) // 2 * 2
    # caption boxes: (appears, replaced or gone, left edge share, width share)
    caps = [(0.4, 1.6, 0.10, 0.30), (1.6, 2.7, 0.30, 0.50), (2.7, 3.6, 0.15, 0.40),
            (3.6, 5.1, 0.45, 0.45), (5.1, 6.8, 0.20, 0.50)]
    box_w, box_h = int(w * 0.22) // 2 * 2, int(h * 0.25) // 2 * 2
    move = (3.0, 4.2)
    g = ["color=c=%s:s=%dx%d:r=%s:d=%g[s%d]" % (col, w, h, fps_text(fps), sec, i) for i, (sec, col) in enumerate(scenes)]
    g.append("".join("[s%d]" % i for i in range(len(scenes))) + "concat=n=%d:v=1:a=0[bg]" % len(scenes))
    g.append("color=c=0x101010:s=%dx%d:r=%s:d=%g[box]" % (box_w, box_h, fps_text(fps), STORY_SECONDS))
    # every time boundary sits 1 ms early so that a frame exactly on the boundary falls on the same side at any fps
    g.append("[bg][box]overlay=x='(W-w)*(t-%g)/%g':y=%d:enable='gte(t,%g)*lt(t,%g)'[mv]"
             % (move[0], move[1] - move[0], int(h * 0.30), move[0] - 0.001, move[1] - 0.001))
    boxes = ["drawbox=x=%d:y=%d:w=%d:h=%d:color=white:t=fill:enable='gte(t,%g)*lt(t,%g)'"
             % (int(w * x0), band_y + 4, int(w * ww), band_h - 8, t0 - 0.001, t1 - 0.001) for t0, t1, x0, ww in caps]
    g.append("[mv]" + ",".join(boxes))
    tone = ("aevalsrc='0.25*sin(2*PI*440*t)*(between(t,0.2,2.9)+between(t,3.4,7.4))':s=48000:d=%g" % STORY_SECONDS
            if audio else None)
    lavfi_video(path, ";".join(g), STORY_SECONDS, fps=fps, audio=tone)
    return {"size": [w, h], "fps": fps, "seconds": STORY_SECONDS, "cuts": [2.0, 4.5, 6.0],
            "caption_roi": "0:%d:%d:%d" % (band_y, w - w % 2, band_h), "ink_min": 200,
            "caption_changes": [c[0] for c in caps] + [caps[-1][1]],
            "caption_holds": [round(c[1] - c[0], 3) for c in caps],
            "frozen": [[0.4, 1.6], [6.8, 8.0]], "frozen_total": 2.4, "motion": list(move),
            "first_sound": 0.2, "pause": [2.9, 3.4]}


def drift_clip(path, fps=30, size=(270, 480)):
    """A 6 s clip made to show why the measuring grid matters: a dark box stands still for 1.5 s, slides at exactly
    60 px/s for 3 s, then stands still again. On a 30 fps grid it moves 2 px per frame (frame difference above the
    'calm' threshold 0.25); on a 60 fps grid 1 px per frame (below it). Returns the planted truth."""
    w, h = size
    box_w, box_h = 60, int(h * 0.325) // 2 * 2
    g = ["color=c=0x707070:s=%dx%d:r=%g:d=6[bg]" % (w, h, fps),
         "color=c=0x101010:s=%dx%d:r=%g:d=6[box]" % (box_w, box_h, fps),
         # +0.25 keeps the position off integer boundaries so every frame lands on the intended pixel
         "[bg][box]overlay=x='20+60*clip(t-1.5,0,3)+0.25':y=%d" % int(h * 0.2)]
    lavfi_video(path, ";".join(g), 6.0, fps=fps)
    return {"size": [w, h], "fps": fps, "seconds": 6.0, "motion": [1.5, 4.5], "still": [[0.0, 1.5], [4.5, 6.0]],
            "speed_px_per_s": 60}


AMBIENT_CLASSES = ["quiet", "quiet", "normal", "normal", "busy", "busy", "quiet", "quiet"]


def ambient_clip(path, fps=30, size=(270, 480)):
    """An 8 s clip with a planted class for every second (AMBIENT_CLASSES): nothing moves for 2 s, a small box slides
    slowly for 2 s (energy about 3 per second), a large box slides fast for 2 s (about 30), nothing moves for 2 s.
    Both boxes are on screen the whole time, so nothing pops in or out. No cuts."""
    w, h = size
    small = (int(w * 0.15) // 2 * 2, int(h * 0.167) // 2 * 2)
    large = (int(w * 0.37) // 2 * 2, int(h * 0.625) // 2 * 2)
    g = ["color=c=0x707070:s=%dx%d:r=%g:d=8[bg]" % (w, h, fps),
         "color=c=0x101010:s=%dx%d:r=%g:d=8[a]" % (small[0], small[1], fps),
         "color=c=0x101010:s=%dx%d:r=%g:d=8[b]" % (large[0], large[1], fps),
         "[bg][a]overlay=x='%g+%g*clip(t-2,0,2)':y=%d[v1]" % (w * 0.10, w * 0.11, int(h * 0.08)),
         "[v1][b]overlay=x='%g+%g*clip(t-4,0,2)':y=%d" % (w * 0.02, w * 0.30, int(h * 0.32))]
    lavfi_video(path, ";".join(g), 8.0, fps=fps)
    return {"size": [w, h], "fps": fps, "seconds": 8.0, "classes": list(AMBIENT_CLASSES),
            "share": {"quiet": 0.5, "normal": 0.25, "busy": 0.25}}


# A flat picture like a 2-D explainer frame: light background with a soft vertical gradient and four dark shapes.
_PICTURE = ("color=c=white:s=4x8:r={r}:d={d},format=gray,geq=lum='238-3*Y',scale={W}:{H}:flags=bicubic,format=yuv420p,"
            "drawbox=x={W}*0.352:y={H}*0.333:w={W}*0.306:h={H}*0.219:color=0x202020:t=fill,"
            "drawbox=x={W}*0.278:y={H}*0.437:w={W}*0.120:h={H}*0.156:color=0x505050:t=fill,"
            "drawbox=x={W}*0.593:y={H}*0.521:w={W}*0.148:h={H}*0.073:color=0x303030:t=fill,"
            "drawbox=x={W}*0.417:y={H}*0.292:w={W}*0.111:h={H}*0.047:color=0x282828:t=fill")


def zoom_clip(path, rate_pct=3.0, seconds=6.0, fps=30, size=(270, 480), direction="in", window=None, overlays=False, crf=10):
    """The picture grows (direction "in") or shrinks ("out") by rate_pct percent per second about the frame centre.
    window=(t0, t1) limits the zoom to that time span; the picture stands still outside it. rate_pct=0 gives a still clip.
    overlays=True puts a fixed title bar and caption boxes that change every 1.2 s on top; they do not zoom.
    The picture is drawn four times larger and zoompan samples it, so the zoom is smooth below one output pixel.
    Returns the planted truth."""
    w, h = size
    t0, t1 = window or (0.0, seconds)
    grown = "clip(on/%g-%g,0,%g)" % (fps, t0, t1 - t0)
    power = grown if direction == "in" else "(%g-%s)" % (t1 - t0, grown)
    g = _PICTURE.format(W=w * 4, H=h * 4, r=1, d=1) + (
        ",zoompan=z='pow(%g,%s)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=%d:s=%dx%d:fps=%g"
        % (1 + rate_pct / 100.0, power, int(round(seconds * fps)), w, h, fps))
    captions = [(0.3, 1.5, 0.15, 0.70), (1.5, 2.7, 0.25, 0.50), (2.7, 3.9, 0.10, 0.80), (3.9, 5.2, 0.30, 0.40),
                (5.2, seconds, 0.20, 0.60)]
    if overlays:
        g += ",drawbox=x=%d:y=%d:w=%d:h=%d:color=0x181818:t=fill" % (w * 0.08, h * 0.06, w * 0.84, h * 0.09)
        for a, b, x, cw in captions:
            g += ",drawbox=x=%d:y=%d:w=%d:h=%d:color=0x202020:t=fill:enable='gte(t,%g)*lt(t,%g)'" % (
                w * x, h * 0.74, w * cw, h * 0.055, a - 0.001, b - 0.001)
    lavfi_video(path, g, seconds, fps=fps, crf=crf)
    return {"size": [w, h], "fps": fps, "seconds": seconds, "rate_pct_per_s": rate_pct, "direction": direction,
            "window": [t0, t1], "caption_changes": [c[0] for c in captions] if overlays else []}


def pan_clip(path, speed=20.0, seconds=6.0, fps=30, size=(270, 480)):
    """A picture twice as wide as the frame slides sideways at speed px/s (output pixels). Nothing changes size."""
    w, h = size
    shapes = ((0.10, 0.33, 0.15, 0.22, "0x202020"), (0.30, 0.44, 0.07, 0.16, "0x505050"), (0.45, 0.52, 0.09, 0.07, "0x303030"),
              (0.60, 0.29, 0.12, 0.25, "0x282828"), (0.80, 0.40, 0.10, 0.12, "0x404040"))
    g = ("color=c=white:s=4x8:r=%g:d=%g,format=gray,geq=lum='238-3*Y',scale=%d:%d:flags=bicubic,format=yuv420p,"
         % (fps, seconds, w * 8, h * 4)
         + ",".join("drawbox=x=%d:y=%d:w=%d:h=%d:color=%s:t=fill" % (w * 8 * x, h * 4 * y, w * 8 * bw, h * 4 * bh, c)
                    for x, y, bw, bh, c in shapes)
         + ",crop=%d:%d:x='%g*t':y=0:exact=1,scale=%d:%d:flags=area" % (w * 4, h * 4, speed * 4, w, h))
    lavfi_video(path, g, seconds, fps=fps)
    return {"size": [w, h], "fps": fps, "seconds": seconds, "speed_px_per_s": speed}


def run_script_blocking(name, blocked, *args, timeout=120):
    """Run SCRIPTS/<name> with the modules named in `blocked` made unimportable (as if not installed).
    Returns CompletedProcess(text=True); asserts nothing."""
    path = os.path.join(SCRIPTS, name)
    code = ("import runpy, sys\n"
            "for m in %r:\n"
            "    sys.modules[m] = None\n"
            "sys.argv = [%r] + %r\n"
            "runpy.run_path(%r, run_name='__main__')\n" % (list(blocked), path, [str(a) for a in args], path))
    return subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=timeout)
