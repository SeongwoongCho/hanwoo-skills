#!/usr/bin/env python3
"""selftest - build synthetic videos with known answers and check that the measurer finds them again.

Standard library only. The camera cases run art_kit.py, which needs numpy:
  python3 -I selftest.py                                        # camera-* is skipped without numpy
  uv run -q --no-project --with numpy python -I selftest.py --require-all    # every case must run and pass

  selftest.py [--only NAME[,NAME...]] [--keep DIR] [--size small|full] [--json] [--require-all] [--answers FILE]

Cases: cuts captions frozen loudness fps-pair aspect-trio ambient camera-pan camera-zoom camera-rotate camera-static
camera-zoom-overlays.
The planted answers and the tolerances are data: ../evals/synthetic.json (--answers FILE reads another key).
Every clip is made with ffmpeg and measured by shorts_kit.py or art_kit.py from this folder, each run as a
subprocess of this interpreter in isolated mode (-I).

Output: one line per check (case | planted | measured | tolerance | PASS, FAIL or SKIP), the summary last.
A line that ends in INFO is a reading that is shown but not judged: it is no check, it never fails a case and the
summary does not count it. fps-pair gives two: the slow slide of each faster clip, measured on the clip's own frame
grid (no --fps). They show how far off such a reading is, which is why the clips are measured on a common grid.
--json prints the report as JSON; a case has its "checks" and, apart from them, its "info". Exit code 0 when
nothing failed, 1 when a check failed (with --require-all a skipped case fails too), 2 for a usage error.

--keep DIR leaves the clips and the results in DIR. The names are flat and start with the case name:
  cuts.mp4  cuts.scan.json                       frozen.mp4  frozen.scan.json
  captions.mp4  captions.measure/measure.json    loudness.mkv  loudness.audio.json
  fps-pair.60fps.mp4  fps-pair.5994fps.mp4  fps-pair.30fps.mp4   fps-pair.<60|5994|30>fps.measure/measure.json
  fps-pair.drift.<60|5994|30>fps.mp4             fps-pair.drift.<60|5994|30>fps.scan.json   (the slow slide)
  fps-pair.drift.<60|5994>fps.own-grid.scan.json                the slow slide without --fps (the INFO lines)
  aspect-trio.vertical.mp4  aspect-trio.landscape.mp4  aspect-trio.square.mp4  aspect-trio.<shape>.measure/
  aspect-trio.<shape>.loudness.mkv  aspect-trio.<shape>.loudness.audio.json      (the tone of 'loudness' on each canvas)
  ambient.classes.mp4  ambient.classes.json      ambient.zoom.mp4  ambient.zoom.json
  camera-pan.mp4  camera-pan.camera.json         (the same two for camera-zoom, camera-rotate, camera-static, camera-zoom-overlays)
  selftest.json                                  the report that --json prints
Without --keep everything is made in a temp folder and removed.
"""
import argparse
import importlib.util
import json
import math
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True          # do not leave __pycache__ in the skill folder
sys.path.insert(0, HERE)
import vm_common as C

ORDER = ["cuts", "captions", "frozen", "loudness", "fps-pair", "aspect-trio", "ambient",
         "camera-pan", "camera-zoom", "camera-rotate", "camera-static", "camera-zoom-overlays"]
CASES = {}                              # name -> (function, ffmpeg filters it needs, needs numpy)
TIMEOUT = 600                           # seconds for one ffmpeg or tool run
EARLY = 0.001                           # time boundaries sit 1 ms early: a frame on the boundary falls on the same side at any fps
NUMPY_RUN = "uv run -q --no-project --with numpy python -I selftest.py"


class Skip(Exception):
    """The case cannot run here (a missing ffmpeg filter or package). The message says what is missing."""


class Broken(Exception):
    """A clip could not be built or a tool failed. The case fails with this reason."""


def case(name, filters, numpy=False):
    """Register a case under its contract name with the ffmpeg filters it needs."""
    def register(fn):
        CASES[name] = (fn, filters.split(), numpy)
        return fn
    return register


def even(v):
    return int(v) // 2 * 2


def show(v):
    if isinstance(v, float):
        return "%g" % round(v, 4)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(show(x) for x in v) + "]"
    return str(v)


def number(v):
    """A measured or expected number. A bool is not one, although Python counts True as 1."""
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def fps_number(fps):
    """A frame rate from the answer key as a number. A rate that is not a whole number is text: "60000/1001"."""
    if isinstance(fps, str):
        num, _, den = fps.partition("/")
        return float(num) / float(den or 1)
    return float(fps)


def fps_text(fps):
    """The same frame rate the way ffmpeg takes it. A fraction stays exact."""
    return fps if isinstance(fps, str) else "%g" % fps


def fps_label(fps):
    """How a frame rate is written in check lines: 60, 59.94, 30. File names drop the point (5994)."""
    return ("%.2f" % fps_number(fps)).rstrip("0").rstrip(".")


class Run:
    """One selftest run: the answer key, the canvas size, the work folder, and the checks of the current case."""

    def __init__(self, answers, size, workdir):
        self.answers, self.size, self.dir = answers, size, workdir
        self.tol, self.checks, self.notes, self.files = {}, [], [], []

    def canvas(self, shape="vertical"):
        w, h = self.answers["sizes"][self.size][shape]
        return int(w), int(h)

    def path(self, name):
        if name not in self.files:
            self.files.append(name)
        return os.path.join(self.dir, name)

    def read(self, name):
        with open(os.path.join(self.dir, name), encoding="utf-8") as f:
            return json.load(f)

    def _call(self, cmd, what):
        # the children's temp files (the measurer's skit_*.txt) go to the work folder, so a late SIGTERM leaves none behind
        env = dict(os.environ, TMPDIR=self.dir)
        try:
            p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=TIMEOUT,
                               env=env)
        except subprocess.TimeoutExpired:
            raise Broken("%s did not finish in %d s" % (what, TIMEOUT))
        if p.returncode != 0:
            tail = p.stderr.decode("utf-8", "replace").strip().splitlines()[-3:]
            raise Broken("%s failed (exit %d): %s" % (what, p.returncode, " / ".join(tail)))

    def encode(self, name, graph, seconds, fps, audio=None):
        """Encode a lavfi graph to DIR/name: libx264, yuv420p, crf 10. Sound is pcm_s16le in .mkv, aac elsewhere."""
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", graph]
        if audio:
            cmd += ["-f", "lavfi", "-i", audio]
        cmd += ["-t", "%g" % seconds, "-r", fps_text(fps), "-c:v", "libx264", "-preset", "veryfast", "-crf", "10",
                "-pix_fmt", "yuv420p"]
        if audio:
            cmd += ["-c:a", "pcm_s16le"] if name.endswith(".mkv") else ["-c:a", "aac", "-b:a", "192k"]
        out = self.path(name)
        self._call(cmd + [out], "ffmpeg (building %s)" % name)
        return out

    def tool(self, script, *args):
        """Run a measuring script from this folder with this interpreter in isolated mode."""
        self._call([sys.executable, "-I", os.path.join(HERE, script)] + [str(a) for a in args], "%s %s" % (script, args[0]))

    def check(self, what, planted, measured, tolerance, ok):
        self.checks.append({"what": what, "planted": planted, "measured": measured, "tolerance": tolerance,
                            "status": "PASS" if ok else "FAIL"})
        return ok

    def exact(self, what, planted, measured):
        return self.check(what, planted, measured, "exact", planted == measured)

    def near(self, what, planted, measured, tol, unit=""):
        ok = number(measured) and abs(measured - planted) <= tol + 1e-9
        return self.check(what, planted, measured, "+-%s%s" % (show(float(tol)), unit), ok)

    def times(self, what, planted, measured, tol):
        """Two lists of times: the same count, and every pair within tol seconds."""
        if self.exact(what + " count", len(planted), len(measured)):
            ok = all(number(b) and abs(a - b) <= tol + 1e-9 for a, b in zip(planted, measured))
            self.check(what + " times (s)", planted, measured, "+-%s s" % show(float(tol)), ok)

    def info(self, what, planted, measured):
        """A reading that is shown but not judged. It is kept apart from the checks and cannot fail the case."""
        self.notes.append({"what": what, "planted": planted, "measured": measured, "tolerance": "not judged",
                           "status": "INFO"})


# ==== cuts and loudness ====

def scenes_graph(scenes, w, h, fps, label=""):
    """Solid-colour scenes joined by hard cuts. scenes = [[seconds, colour], ...]."""
    parts = ["color=c=%s:s=%dx%d:r=%s:d=%g[s%d]" % (col, w, h, fps_text(fps), sec, i) for i, (sec, col) in enumerate(scenes)]
    return (";".join(parts) + ";" + "".join("[s%d]" % i for i in range(len(scenes)))
            + "concat=n=%d:v=1:a=0%s" % (len(scenes), label))


def scan(run, clip, name, *extra):
    run.tool("shorts_kit.py", "scan", clip, "-o", run.path(name), *extra)
    return run.read(name)


def check_cuts(run, label, scan_res, expect, fps):
    run.times(label + "cut", expect["cut_times"], [c["t"] for c in scan_res["cuts"]], run.tol["time_frames"] / float(fps))
    run.near(label + "cuts per minute", expect["cuts_per_min"], scan_res["cuts_per_min"], run.tol["cuts_per_min"])


@case("cuts", "color concat scale scdet signalstats metadata")
def case_cuts(run, spec):
    plant, (w, h) = spec["plant"], run.canvas()
    clip = run.encode("cuts.mp4", scenes_graph(plant["scenes"], w, h, plant["fps"]), plant["seconds"], plant["fps"])
    check_cuts(run, "", scan(run, clip, "cuts.scan.json"), spec["expect"], plant["fps"])


def check_loudness(run, stem, spec, shape="vertical", label=""):
    """A continuous sine tone on the canvas of `shape` in a lossless track (stem.mkv), measured with 'audio'."""
    plant, (w, h) = spec["plant"], run.canvas(shape)
    tone = "aevalsrc='%g*sin(2*PI*%g*t)':s=%d:d=%g" % (plant["amplitude"], plant["hz"], plant["sample_rate"], plant["seconds"])
    clip = run.encode(stem + ".mkv", "color=c=0x606060:s=%dx%d:r=%g" % (w, h, plant["fps"]), plant["seconds"],
                      plant["fps"], audio=tone)
    run.tool("shorts_kit.py", "audio", clip, "-o", run.path(stem + ".audio.json"))
    res = run.read(stem + ".audio.json")
    peak = 20.0 * math.log10(plant["amplitude"])        # the expected values are computed from the amplitude
    run.near(label + "loudness (LUFS)", round(peak - spec["expect"]["lufs_below_peak"], 2), res.get("lufs"),
             run.tol["lufs"], " LU")
    run.near(label + "true peak (dBFS)", round(peak, 2), res.get("true_peak"), run.tol["true_peak_db"], " dB")


@case("loudness", "color aevalsrc ebur128 ametadata silencedetect aresample pan asetnsamples astats")
def case_loudness(run, spec):
    check_loudness(run, "loudness", spec)


# ==== more cases: story clip, frozen, ambient, camera ====

def measure(run, clip, name, *extra):
    run.tool("shorts_kit.py", "measure", clip, "--out", run.path(name), "--no-sheet", *extra)
    return run.read(os.path.join(name, "measure.json"))


def story(plant, w, h, fps):
    """The story clip on a w x h canvas. Returns (video graph, sound source, caption band as 'x:y:w:h' in px)."""
    sec, s = plant["seconds"], plant["slide"]
    band_y, band_h = even(h * plant["caption_band"]["y"]), even(h * plant["caption_band"]["h"])
    pad = max(2, band_h // 8)
    g = [scenes_graph(plant["scenes"], w, h, fps, "[bg]"),
         "color=c=0x101010:s=%dx%d:r=%s:d=%g[box]" % (even(w * s["w"]), even(h * s["h"]), fps_text(fps), sec),
         "[bg][box]overlay=x='(W-w)*(t-%g)/%g':y=%d:enable='gte(t,%g)*lt(t,%g)'[mv]"
         % (s["start"], s["end"] - s["start"], even(h * s["y"]), s["start"] - EARLY, s["end"] - EARLY)]
    boxes = ["drawbox=x=%d:y=%d:w=%d:h=%d:color=white:t=fill:enable='gte(t,%g)*lt(t,%g)'"
             % (int(w * x0), band_y + pad, int(w * ww), band_h - 2 * pad, t0 - EARLY, t1 - EARLY)
             for t0, t1, x0, ww in plant["captions"]]
    g.append("[mv]" + ",".join(boxes))
    tone = plant["tone"]
    on = "+".join("between(t,%g,%g)" % (a, b) for a, b in tone["on"])
    sound = "aevalsrc='%g*sin(2*PI*%g*t)*(%s)':s=48000:d=%g" % (tone["amplitude"], tone["hz"], on, sec)
    return ";".join(g), sound, "0:%d:%d:%d" % (band_y, w, band_h)


def measure_story(run, stem, plant, shape, fps, *extra):
    w, h = run.canvas(shape)
    graph, sound, roi = story(plant, w, h, fps)
    clip = run.encode(stem + ".mp4", graph, plant["seconds"], fps, audio=sound)
    return measure(run, clip, stem + ".measure", "--caption-roi", roi, "--ink-min", plant["ink_min"], *extra)


def check_frozen(run, label, scan_res, expect):
    run.near(label + "frozen total (s)", expect["frozen_total"], scan_res["frozen_total"], run.tol["frozen_total_s"], " s")
    run.near(label + "calm share", expect["calm_share"], scan_res["calm_share"], run.tol["calm_share"])


def check_story(run, label, m, expect, fps):
    """Cuts, caption changes, caption hold and frozen stretches of one measured story clip against the answer key."""
    frame = 1.0 / fps
    check_cuts(run, label, m["scan"], expect, fps)
    run.times(label + "caption change", expect["caption_change_times"], [e["t"] for e in m["caption"]["events"]],
              run.tol["time_frames"] * frame)
    run.near(label + "caption hold median (s)", expect["caption_hold_median"], m["caption"]["hold"]["median"],
             run.tol["hold_frames"] * frame, " s")
    check_frozen(run, label, m["scan"], expect)


STORY_FILTERS = "color concat overlay drawbox aevalsrc crop lut fps scale scdet signalstats metadata ebur128 gblur"


@case("captions", STORY_FILTERS)
def case_captions(run, spec):
    plant = spec["plant"]
    check_story(run, "", measure_story(run, "captions", plant, "vertical", plant["fps"]), spec["expect"], plant["fps"])


def slide_graph(plant, w, h, fps):
    """A box that stands still, slides one step per 1/30 s and stands still again ('frozen', and the slow slide of 'fps-pair').

    The box moves on 1/30 s ticks whatever the frame rate of the clip is: a clip with more frames repeats the picture
    between two ticks. That is why the slow slide reads calmer on a 60 fps grid than on the 30 fps grid."""
    s, sec, rate = plant["slide"], plant["seconds"], fps_text(fps)
    step = max(2, even(w * s["step"]))                  # px per tick. Even: overlay puts a yuv420 picture on even px
    return ("color=c=%s:s=%dx%d:r=%s:d=%g[bg];color=c=%s:s=%dx%d:r=%s:d=%g[box];"
            "[bg][box]overlay=x='%d+%d*floor(30*clip(t-%g,0,%g)+0.25)':y=%d"   # +0.25 keeps the tick count off a rounding edge
            % (plant["background"], w, h, rate, sec, plant["box"], even(w * s["w"]), even(h * s["h"]), rate, sec,
               even(w * s["x"]), step, s["start"], s["end"] - s["start"], even(h * s["y"])))


@case("frozen", "color overlay scale scdet signalstats metadata")
def case_frozen(run, spec):
    plant, (w, h) = spec["plant"], run.canvas()
    clip = run.encode("frozen.mp4", slide_graph(plant, w, h, plant["fps"]), plant["seconds"], plant["fps"])
    check_frozen(run, "", scan(run, clip, "frozen.scan.json"), spec["expect"])


def check_rhythm_pair(run, pair, a, b):
    """Two scans of the same content: "planted" is the reference clip (30 fps, vertical), "measured" is the other."""
    run.near(pair + "frozen total (s)", a["frozen_total"], b["frozen_total"], run.tol["frozen_total_s"], " s")
    run.near(pair + "calm share", a["calm_share"], b["calm_share"], run.tol["calm_share"])
    run.near(pair + "change events per 10 s", a["events_per_10s"], b["events_per_10s"],
             run.tol["events_per_10s_rel"] * a["events_per_10s"])


def check_ambient_pair(run, pair, a, b):
    """The 'ambient' part of two measured clips of the same content, "planted" is the reference clip as above."""
    run.near(pair + "energy per second, median", a["energy"]["p50"], b["energy"]["p50"],
             run.tol["energy_p50_rel"] * a["energy"]["p50"])
    for k in ("quiet", "normal", "busy"):
        run.near(pair + k + " seconds share", a["share"][k], b["share"][k], run.tol["class_share"])


@case("fps-pair", STORY_FILTERS)
def case_fps_pair(run, spec):
    plant, expect, grid = spec["plant"], spec["expect"], spec["plant"]["measure_fps"]
    frame, (w, h), drift = 1.0 / grid, run.canvas(), plant["drift"]
    story_of, drift_of, own_grid = {}, {}, {}
    for fps in plant["high_fps"] + [plant["fps"]]:      # e.g. 60, 60000/1001 and 30
        name = fps_label(fps)
        tag = name.replace(".", "") + "fps"
        story_of[name] = measure_story(run, "fps-pair." + tag, plant, "vertical", fps, "--fps", grid)
        clip = run.encode("fps-pair.drift.%s.mp4" % tag, slide_graph(drift, w, h, fps), drift["seconds"], fps)
        drift_of[name] = scan(run, clip, "fps-pair.drift.%s.scan.json" % tag, "--fps", grid)
        if fps != plant["fps"]:                         # the same clip once more without --fps: shown, not judged
            own_grid[name] = scan(run, clip, "fps-pair.drift.%s.own-grid.scan.json" % tag)
    low = fps_label(plant["fps"])
    for name in [fps_label(fps) for fps in plant["high_fps"]]:
        high = story_of[name]
        label = "%s fps clip on the %g fps grid: " % (name, grid)
        run.exact(label + "grid fps", grid, high["canvas"]["fps"])
        check_story(run, label, high, expect, grid)
        check_frozen(run, label + "slow slide: ", drift_of[name], expect["drift"])
        # the two clips against each other: "planted" is the 30 fps clip, "measured" is the faster clip
        pair, base = "%s vs %s fps clip: " % (name, low), story_of[low]
        run.times(pair + "cut", [c["t"] for c in base["scan"]["cuts"]], [c["t"] for c in high["scan"]["cuts"]],
                  run.tol["time_frames"] * frame)
        run.times(pair + "caption change", [e["t"] for e in base["caption"]["events"]],
                  [e["t"] for e in high["caption"]["events"]], run.tol["time_frames"] * frame)
        check_rhythm_pair(run, pair, base["scan"], high["scan"])
        check_ambient_pair(run, pair, base["ambient"], high["ambient"])
        check_rhythm_pair(run, pair + "slow slide: ", drift_of[low], drift_of[name])
        # why the clips are measured on a common grid: the same slide as the clip's own grid reads it
        run.info("%s fps clip on its own grid (no --fps): slow slide: calm share" % name,
                 expect["drift"]["calm_share"], own_grid[name]["calm_share"])


@case("aspect-trio", STORY_FILTERS + " ametadata silencedetect aresample pan asetnsamples astats")   # + the tone of 'loudness'
def case_aspect_trio(run, spec):
    plant, tone = spec["plant"], run.answers["cases"][spec["loudness_from"]]
    first, measured = plant["shapes"][0], {}
    for shape in plant["shapes"]:
        m = measured[shape] = measure_story(run, "aspect-trio." + shape, plant, shape, plant["fps"])
        run.exact(shape + ": canvas", list(run.canvas(shape)), [m["canvas"]["width"], m["canvas"]["height"]])
        check_story(run, shape + ": ", m, spec["expect"], plant["fps"])
        check_loudness(run, "aspect-trio.%s.loudness" % shape, tone, shape, shape + ": ")
        if shape != first:                              # the same content against the first shape (vertical)
            pair = "%s vs %s: " % (shape, first)
            check_rhythm_pair(run, pair, measured[first]["scan"], m["scan"])
            check_ambient_pair(run, pair, measured[first]["ambient"], m["ambient"])


# a flat picture like a 2-D explainer frame: light background with a soft vertical gradient and four dark shapes
PICTURE = ("color=c=white:s=4x8:r=1:d=1,format=gray,geq=lum='238-3*Y',scale={W}:{H}:flags=bicubic,format=yuv420p,"
           "drawbox=x={W}*0.352:y={H}*0.333:w={W}*0.306:h={H}*0.219:color=0x202020:t=fill,"
           "drawbox=x={W}*0.278:y={H}*0.437:w={W}*0.120:h={H}*0.156:color=0x505050:t=fill,"
           "drawbox=x={W}*0.593:y={H}*0.521:w={W}*0.148:h={H}*0.073:color=0x303030:t=fill,"
           "drawbox=x={W}*0.417:y={H}*0.292:w={W}*0.111:h={H}*0.047:color=0x282828:t=fill")


@case("ambient", "color overlay format geq drawbox zoompan fps scale signalstats metadata gblur")
def case_ambient(run, spec):
    w, h = run.canvas()
    p, expect = spec["plant"]["classes"], spec["expect"]
    g = ["color=c=%s:s=%dx%d:r=%g:d=%g[v0]" % (p["background"], w, h, p["fps"], p["seconds"])]
    for i, b in enumerate(p["boxes"]):
        g.append("color=c=%s:s=%dx%d:r=%g:d=%g[b%d]" % (p["box"], even(w * b["w"]), even(h * b["h"]), p["fps"], p["seconds"], i))
        g.append("[v%d][b%d]overlay=x='%g+%g*clip(t-%g,0,%g)':y=%d[v%d]"
                 % (i, i, w * b["x"], w * b["speed"], b["start"], b["end"] - b["start"], int(h * b["y"]), i + 1))
    g[-1] = g[-1].rsplit("[", 1)[0]                     # the last overlay is the output
    clip = run.encode("ambient.classes.mp4", ";".join(g), p["seconds"], p["fps"])
    run.tool("shorts_kit.py", "ambient", clip, "-o", run.path("ambient.classes.json"))
    res = run.read("ambient.classes.json")
    run.exact("class of every second", expect["classes"], [s["class"] for s in res["seconds"]])
    for k in ("quiet", "normal", "busy"):
        run.near(k + " seconds share", expect["share"][k], res["share"][k], run.tol["class_share"])

    z = spec["plant"]["zoom"]
    (t0, t1), k = z["window"], (4 if max(w, h) <= 960 else 2)     # the picture is drawn k times larger: a smooth zoom
    grown = "clip(on/%g-%g,0,%g)" % (z["fps"], t0, t1 - t0)
    power = grown if z["direction"] == "in" else "(%g-%s)" % (t1 - t0, grown)
    graph = PICTURE.format(W=w * k, H=h * k) + (
        ",zoompan=z='pow(%g,%s)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=%d:s=%dx%d:fps=%g"
        % (1 + z["rate_pct_per_s"] / 100.0, power, int(round(z["seconds"] * z["fps"])), w, h, z["fps"]))
    clip = run.encode("ambient.zoom.mp4", graph, z["seconds"], z["fps"])
    run.tool("shorts_kit.py", "ambient", clip, "-o", run.path("ambient.zoom.json"))
    segs = run.read("ambient.zoom.json")["zoom"]["segments"]
    if run.exact("slow zoom segments", expect["zoom_segments"], len(segs)) and segs:
        run.exact("slow zoom direction", z["direction"], segs[0]["direction"])
        run.near("slow zoom rate (%/s)", z["rate_pct_per_s"], segs[0]["rate_pct_per_s"],
                 run.tol["zoom_rate_rel"] * z["rate_pct_per_s"], " %/s")
        run.near("slow zoom start (s)", t0, segs[0]["start"], run.tol["zoom_edge_s"], " s")
        run.near("slow zoom end (s)", t1, segs[0]["end"], run.tol["zoom_edge_s"], " s")


# camera clips: one frame of the Mandelbrot set (texture everywhere) that ffmpeg slides, scales, turns or holds.
# The graphs are the ones tests/test_art_camera.py uses; they are written for 30 fps.
STILL = "mandelbrot=s=%dx%d:r=30,trim=end_frame=1"
HOLD = "loop=loop=-1:size=1:start=0,setpts=N/(30*TB)"
CAMERA_FILTERS = "mandelbrot trim loop setpts fps scale format "


def camera_shot(run, name, graph, spec):
    """Build the clip, run art_kit.py camera on it and check that it is one shot of the planted kind."""
    clip = run.encode(name + ".mp4", graph, spec["plant"]["seconds"], spec["plant"]["fps"])
    run.tool("art_kit.py", "camera", clip, "-o", run.path(name + ".camera.json"))
    shots = run.read(name + ".camera.json")["shots"]
    run.exact("shots", 1, len(shots))
    run.exact("kind", spec["expect"]["kind"], shots[0]["kind"])
    return shots[0]


@case("camera-pan", CAMERA_FILTERS + "crop", numpy=True)
def case_camera_pan(run, spec):
    (w, h), speed = run.canvas(), spec["plant"]["px_per_s"]
    shot = camera_shot(run, "camera-pan", "%s,%s,crop=%d:%d:x='40+%g*t':y=200" % (STILL % (w + 400, h + 400), HOLD, w, h, speed), spec)
    want = -speed / float(w)                            # the window slides right, so the content slides left
    run.near("pan dx (frame widths/s)", round(want, 4), shot["pan"]["dx_per_s"], run.tol["camera_size_rel"] * abs(want))
    run.near("pan dy (frame widths/s)", 0.0, shot["pan"]["dy_per_s"], run.tol["camera_cross_axis_max"])


@case("camera-zoom", CAMERA_FILTERS + "zoompan", numpy=True)
def case_camera_zoom(run, spec):
    (w, h), plant = run.canvas(), spec["plant"]
    graph = ("%s,zoompan=z='pow(%g,on/30)':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=%d:s=%dx%d:fps=30"
             % (STILL % (4 * w, 4 * h), 1 + plant["pct_per_s"] / 100.0, int(round(plant["seconds"] * 30)), w, h))
    shot = camera_shot(run, "camera-zoom", graph, spec)
    run.near("zoom (%/s)", plant["pct_per_s"], shot["zoom_pct_per_s"], run.tol["camera_size_rel"] * plant["pct_per_s"], " %/s")


@case("camera-rotate", CAMERA_FILTERS + "rotate", numpy=True)
def case_camera_rotate(run, spec):
    (w, h), deg = run.canvas(), spec["plant"]["deg_per_s"]
    side = int(math.hypot(w, h)) // 2 * 2 + 40          # big enough that no corner of the output is empty
    shot = camera_shot(run, "camera-rotate", "%s,%s,rotate=a='%g*PI/180*t':ow=%d:oh=%d" % (STILL % (side, side), HOLD, deg, w, h), spec)
    run.near("rotate (deg/s)", deg, shot["rotate_deg_per_s"], run.tol["camera_size_rel"] * deg, " deg/s")


@case("camera-static", CAMERA_FILTERS + "crop", numpy=True)
def case_camera_static(run, spec):
    w, h = run.canvas()
    shot = camera_shot(run, "camera-static", "%s,%s,crop=%d:%d:x=200:y=200" % (STILL % (w + 400, h + 400), HOLD, w, h), spec)
    run.near("moving share", 0.0, shot["moving_share"], run.tol["camera_static_moving_share_max"])


@case("camera-zoom-overlays", CAMERA_FILTERS + "zoompan negate split crop overlay", numpy=True)
def case_camera_zoom_overlays(run, spec):
    (w, h), plant = run.canvas(), spec["plant"]
    boxes = [[even(v * (w if k % 2 == 0 else h)) for k, v in enumerate(box)] for box in plant["overlays"]]
    graph = ["%s,zoompan=z='pow(%g,on/30)':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=%d:s=%dx%d:fps=30[bg]"
             % (STILL % (4 * w, 4 * h), 1 + plant["pct_per_s"] / 100.0, int(round(plant["seconds"] * 30)), w, h),
             "mandelbrot=s=%dx%d:r=30:start_x=-0.75:start_y=0.1:start_scale=0.6,trim=end_frame=1,%s,negate,split=%d%s"
             % (w, h, HOLD, len(boxes), "".join("[o%d]" % i for i in range(len(boxes))))]
    last = "bg"
    for i, (x, y, bw, bh) in enumerate(boxes):
        graph.append("[o%d]crop=%d:%d:%d:%d[c%d]" % (i, bw, bh, x, y, i))
        graph.append("[%s][c%d]overlay=%d:%d%s" % (last, i, x, y, "[v%d]" % i if i < len(boxes) - 1 else ""))
        last = "v%d" % i
    shot = camera_shot(run, "camera-zoom-overlays", ";".join(graph), spec)
    run.near("zoom (%/s)", plant["pct_per_s"], shot["zoom_pct_per_s"], run.tol["camera_size_rel"] * plant["pct_per_s"], " %/s")


# ==== entry point (keep this block last) ====

POSITIVE = ("seconds", "fps", "measure_fps", "hz", "sample_rate", "px_per_s", "pct_per_s", "deg_per_s",
            "rate_pct_per_s", "step", "w", "h", "speed")    # planted numbers that must be above 0
KINDS = ("static", "pan", "zoom", "rotate", "mixed", "unknown")
CLASSES = ("quiet", "normal", "busy")
# check_answers lets through only these text expectations (.kind, .classes[]). A new one (a zoom direction, say)
# needs its own allowed list there, or the key is refused as "not a finite number".


def check_answers(answers, size, names):
    """Reject an answer key that cannot be used, before any clip is made, with the place of the first bad value.

    A malformed key is a usage error (exit 2), not a measurer FAIL. A key whose numbers are fine but whose
    expected values are wrong still runs and fails its checks."""
    def finite(v):
        return number(v) and math.isfinite(v)

    def bad(path, what, v):
        raise ValueError("%s must be %s (got %s)" % (path, what, json.dumps(v)))

    def positive(path, v):
        if not (finite(v) and v > 0):
            bad(path, "a number above 0", v)

    def rate(path, v):
        try:
            ok = (finite(v) or isinstance(v, str)) and math.isfinite(fps_number(v)) and fps_number(v) > 0
        except (ValueError, ZeroDivisionError):
            ok = False
        if not ok:
            bad(path, 'a frame rate above 0 (a number or text like "60000/1001")', v)

    def plant(path, v):
        if isinstance(v, list):
            for i, x in enumerate(v):
                plant("%s[%d]" % (path, i), x)
        if not isinstance(v, dict):
            return
        for k, x in v.items():
            at = "%s.%s" % (path, k)
            if k == "amplitude":
                if not (finite(x) and 0 < x <= 1):
                    bad(at, "a number above 0 and at most 1", x)
            elif k in ("fps", "measure_fps"):
                rate(at, x)
            elif k == "high_fps":
                if not isinstance(x, list) or not x:
                    bad(at, "a list of frame rates", x)
                for i, r in enumerate(x):
                    rate("%s[%d]" % (at, i), r)
            elif k == "scenes":
                if not isinstance(x, list) or not x:
                    bad(at, "a list of [seconds, colour]", x)
                for i, s in enumerate(x):
                    if not (isinstance(s, list) and len(s) == 2 and isinstance(s[1], str)):
                        bad("%s[%d]" % (at, i), "[seconds, colour]", s)
                    positive("%s[%d][0]" % (at, i), s[0])
            elif k in POSITIVE:
                positive(at, x)
            else:
                plant(at, x)

    def expect(path, v):
        if isinstance(v, dict):
            for k, x in v.items():
                expect("%s.%s" % (path, k), x)
        elif isinstance(v, list):
            for i, x in enumerate(v):
                expect("%s[%d]" % (path, i), x)
        elif path.endswith(".kind"):
            if v not in KINDS:
                bad(path, "one of " + ", ".join(KINDS), v)
        elif ".classes[" in path:
            if v not in CLASSES:
                bad(path, "one of " + ", ".join(CLASSES), v)
        elif not finite(v):
            bad(path, "a finite number", v)

    def tolerance(path, tol):
        for k, x in tol.items():
            if k != "_about":
                positive("%s.%s" % (path, k), x)

    tolerance("tolerance", answers["tolerance"])
    for shape, wh in answers["sizes"][size].items():
        if shape != "_about":
            for i, x in enumerate(wh):
                positive("sizes.%s.%s[%d]" % (size, shape, i), x)
    for name in names:
        spec, at = answers["cases"][name], "cases." + name
        parts = [(spec, at)]
        if "use" in spec:
            parts.append((answers[spec["use"]], spec["use"]))
        if name == "aspect-trio" or "loudness_from" in spec:    # the tone plant and rule of another case: "loudness"
            ref = spec.get("loudness_from")
            if not (isinstance(ref, str) and isinstance(answers["cases"].get(ref), dict) and ref != name):
                bad(at + ".loudness_from", "the name of another case in cases", ref)
            tone, where = answers["cases"][ref], "cases." + ref
            for part, keys in (("plant", ("amplitude", "hz", "sample_rate", "seconds", "fps")),
                               ("expect", ("lufs_below_peak",))):
                for k in keys:                              # present here, the numbers are checked by plant() and expect()
                    if not (isinstance(tone.get(part), dict) and k in tone[part]):
                        bad("%s.%s.%s" % (where, part, k), "given, because %s.loudness_from names this case" % at, None)
            parts.append((tone, where))
        for part, where in parts:
            plant(where + ".plant", part.get("plant", {}))
            expect(where + ".expect", part.get("expect", {}))
        if spec.get("tolerance") is not None:
            tolerance(at + ".tolerance", spec["tolerance"])


def ffmpeg_filters():
    """Names of the filters and lavfi sources this ffmpeg has."""
    out = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, timeout=60).stdout.decode("utf-8", "replace")
    names = set()
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and "->" in parts[2]:
            names.add(parts[1])
    return names


def run_case(name, run, have_filters, have_numpy):
    fn, filters, needs_numpy = CASES[name]
    spec = run.answers["cases"][name]
    if "use" in spec:                                   # a case on the shared story clip: its own plant keys are added
        shared = run.answers[spec["use"]]
        merged = {"plant": dict(shared["plant"], **spec.get("plant", {})),
                  "expect": dict(shared["expect"], **spec.get("expect", {})), "tolerance": spec.get("tolerance")}
        if "loudness_from" in spec:                     # only the case that declares it (aspect-trio)
            merged["loudness_from"] = spec["loudness_from"]
        spec = merged
    run.tol = dict(run.answers["tolerance"], **(spec.get("tolerance") or {}))
    run.checks, run.notes, run.files = [], [], []
    status, reason, started = "PASS", None, time.time()
    try:
        missing = [f for f in filters if f not in have_filters]
        if missing:
            raise Skip("ffmpeg has no filter: " + ", ".join(missing))
        if needs_numpy and not have_numpy:
            raise Skip("needs numpy. Run: " + NUMPY_RUN)
        fn(run, spec)
        if not run.checks:
            status, reason = "FAIL", "the case made no check"
        elif any(c["status"] == "FAIL" for c in run.checks):
            status = "FAIL"
    except Skip as e:
        status, reason = "SKIP", str(e)
    except Broken as e:
        status, reason = "FAIL", str(e)
    except (KeyError, IndexError, TypeError, ValueError) as e:
        status, reason = "FAIL", "unexpected result or answer key: %s: %s" % (type(e).__name__, e)
    return {"name": name, "status": status, "reason": reason, "checks": run.checks, "info": run.notes,
            "files": run.files, "seconds": round(time.time() - started, 1)}


def lines_of(res):
    out = ["%s | %s: %s | %s | %s | %s" % (res["name"], c["what"], show(c["planted"]), show(c["measured"]),
                                          c["tolerance"], c["status"]) for c in res["checks"] + res["info"]]   # INFO lines last
    if res["reason"]:
        out.append("%s | %s | - | - | %s  %s" % (res["name"], "(skipped)" if res["status"] == "SKIP" else "(stopped)",
                                              res["status"], res["reason"]))
    return out


def main():
    # a plain SIGTERM would skip the finally below and leave the temp folder with its clips; exit through it instead
    signal.signal(signal.SIGTERM, lambda signum, frame: sys.exit(128 + signum))
    ap = argparse.ArgumentParser(prog="selftest.py", description="Build synthetic videos with known answers and "
                                 "check that the measurer finds them again. Exit code 1 when a check fails. "
                                 "A line that ends in INFO is shown but not judged.")
    ap.add_argument("--only", metavar="NAME[,NAME...]", help="run only these cases. Cases: " + " ".join(ORDER))
    ap.add_argument("--keep", metavar="DIR", help="leave the clips and the results in DIR (default: a temp folder, removed)")
    ap.add_argument("--size", choices=("small", "full"), default="small",
                    help="small: 270x480, 480x270, 360x360 (default). full: 1080x1920, 1920x1080, 1080x1080")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    ap.add_argument("--require-all", action="store_true", help="a skipped case counts as a failure")
    ap.add_argument("--answers", metavar="FILE", default=os.path.join(os.path.dirname(HERE), "evals", "synthetic.json"),
                    help="answer key with the planted answers and tolerances (default: ../evals/synthetic.json)")
    args = ap.parse_args()

    known = [n for n in ORDER if n in CASES]
    names = [n.strip() for n in args.only.split(",") if n.strip()] if args.only is not None else known
    unknown = [n for n in names if n not in CASES]
    if unknown or not names:
        C.die("unknown case: %s (cases: %s)" % (", ".join(unknown) or "none given", " ".join(known)))
    try:
        with open(args.answers, encoding="utf-8") as f:
            answers = json.load(f)
        check_answers(answers, args.size, names)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        C.die("cannot use the answer key %s: %s: %s" % (args.answers, type(e).__name__, e))
    C.need_tools()

    workdir = args.keep or tempfile.mkdtemp(prefix="vm-selftest-")
    try:
        os.makedirs(workdir, exist_ok=True)
        run = Run(answers, args.size, workdir)
        have_filters, have_numpy = ffmpeg_filters(), importlib.util.find_spec("numpy") is not None
        results = []
        for name in names:
            results.append(run_case(name, run, have_filters, have_numpy))
            if not args.json:
                print("\n".join(lines_of(results[-1])), flush=True)
        count = {s: sum(1 for r in results if r["status"] == s) for s in ("PASS", "FAIL", "SKIP")}
        ok = count["FAIL"] == 0 and not (args.require_all and count["SKIP"])
        report = {"measurer": {"name": "video-measure", "version": C.VERSION}, "size": args.size,
                  "answers": os.path.abspath(args.answers), "kept": os.path.abspath(args.keep) if args.keep else None,
                  "cases": results,
                  "summary": {"cases": len(results), "pass": count["PASS"], "fail": count["FAIL"], "skip": count["SKIP"],
                              "checks": sum(len(r["checks"]) for r in results),      # judged lines
                              "info": sum(len(r["info"]) for r in results),          # lines shown but not judged
                              "require_all": bool(args.require_all), "ok": ok}}
        with open(os.path.join(workdir, "selftest.json"), "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    finally:
        if not args.keep:
            shutil.rmtree(workdir, ignore_errors=True)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print("selftest: %d cases - %d PASS, %d FAIL, %d SKIP%s (size %s, video-measure %s)"
              % (len(results), count["PASS"], count["FAIL"], count["SKIP"],
                 " (skipped cases count as failures: --require-all)" if args.require_all and count["SKIP"] else "",
                 args.size, C.VERSION))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:                           # the temp folder is already removed by main's finally
        C.die("interrupted", 130)
