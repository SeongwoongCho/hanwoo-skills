#!/usr/bin/env python3
"""Mix narration (and optional music) onto a video, normalised with a two-pass loudnorm.

  python3 -I mix.py <video.mp4> <narration.wav> <out.mp4> [--music FILE [--music-start auto|SECONDS]] [--spec format.json]

--music-start: where in the track the bed begins. auto (the default) finds the first place the track reaches its
strong part (HOT_WINDOW_S seconds with at least half the energy of its strongest such stretch) and begins there on a
hit, so the opening of the video does not sit under a quiet intro; the printed "music:" line says where. When that
part is shorter than the video it repeats, without the track's intro and without its fade-out tail. 0 plays the
track from its start (and repeats the whole track).

Stage 1: narration + ducked, high-passed music (no normalisation).  Stage 2: loudnorm measured once, then applied
with the measurements (linear).  Stage 3: the result replaces the video's audio (aac 192k).  Stage 4: the output is
measured; when it misses the target by more than TOLERANCE_LU or its true peak passes the ceiling, a gain (with a
limiter when the peak needs one) is applied to the stage-2 audio and stage 3 runs again (at most CORRECTIONS times).
Knob values come from the spec's audio.knobs; missing ones fall back to the hand-tuned defaults.
Loudness target: the video-measure profile named by the spec's meta.profile (universal.loudness.target) when that
profile has one, else audio.knobs.target_lufs (the printed "target:" line says which). A target_lufs the spec states
itself wins over the profile target when it lies inside the profile's target +- tolerance. Profiles come from the
compiled skill's own measure/profiles, or in the repo from the sibling video-measure/profiles. True-peak ceiling: the
stricter of audio.knobs.target_tp_dbtp and the profile's universal.true_peak_max.
Exit 3 when ffmpeg/ffprobe are missing, 2 for unreadable input or a failed run.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

DEFAULTS = {"music_gain": 0.34, "highpass_hz": 110, "fade_out_s": 1.4, "target_lufs": -16, "target_tp_dbtp": -1.5,
            "duck": {"threshold": 0.04, "ratio": 4, "attack_s": 0.02, "release_s": 0.3}}
LRA_TARGET = 7
TOLERANCE_LU = 0.5          # how far the measured output may sit from the target before a correction pass
CORRECTIONS = 3
HOT_WINDOW_S = 8            # --music-start auto: the window whose energy is compared
TAIL_DROP_DB = 25.0         # seconds this far under the loud seconds (90th percentile) at the end are the tail
LIMIT_MARGIN_DB = 1.5       # the limiter ceiling sits this far under the true-peak ceiling: true peak runs above the
                            # sample peak the limiter holds (0.3 left a real mix 0.9 dB over; it exited 2)
SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def profiles_dir(skill=SKILL):
    """The profile folder: a compiled skill's own measure/profiles (never a folder outside it); in the repo the
    sibling video-measure/profiles."""
    own = os.path.join(skill, "measure", "profiles")
    if os.path.isdir(os.path.join(skill, "measure")):
        return own
    return os.path.join(os.path.dirname(skill), "video-measure", "profiles")


PROFILES = profiles_dir()


class MixError(Exception):
    pass


def knobs_from_spec(spec):
    """Merge a spec's audio.knobs over the defaults."""
    k = json.loads(json.dumps(DEFAULTS))
    given = ((spec or {}).get("audio") or {}).get("knobs") or {}
    for key, val in given.items():
        if key == "duck" and isinstance(val, dict):
            k["duck"].update(val)
        elif key in k:
            k[key] = val
    return k


def loudness_target(spec, profiles=PROFILES):
    """{lufs, tp, source}: the loudness the mix must land on and its true-peak ceiling (see the module doc)."""
    k = knobs_from_spec(spec)
    lufs, tp, source = k["target_lufs"], k["target_tp_dbtp"], "audio.knobs.target_lufs"
    name = ((spec or {}).get("meta") or {}).get("profile")
    if name:
        path = os.path.join(profiles, "%s.json" % name)
        if not os.path.isfile(path):
            raise MixError("meta.profile %s: no profile file %s" % (name, path))
        with open(path, encoding="utf-8") as f:
            uni = json.load(f).get("universal") or {}
        loud = uni.get("loudness") or {}
        given = (((spec or {}).get("audio") or {}).get("knobs") or {}).get("target_lufs")
        tol = loud.get("tolerance")
        if loud.get("target") is not None and isinstance(given, (int, float)) and tol is not None \
                and abs(given - loud["target"]) <= tol:
            lufs, source = given, "audio.knobs.target_lufs %s (inside profile %s %s±%s)" % (
                num(given), name, num(loud["target"]), num(tol))
        elif loud.get("target") is not None:
            lufs, source = loud["target"], "profile %s universal.loudness.target" % name
        else:
            source = "audio.knobs.target_lufs (profile %s has no loudness standard)" % name
        peak = (uni.get("true_peak_max") or {}).get("value")
        if peak is not None:
            tp = min(tp, peak)
    return {"lufs": lufs, "tp": tp, "source": source}


def correction(measured_i, measured_tp, target, tp_max):
    """(gain_db, limit): the gain that moves measured_i onto target, and whether the peak then needs a limiter."""
    gain = target - measured_i
    return gain, measured_tp + gain > tp_max - LIMIT_MARGIN_DB


def correction_filter(gain, limit, tp_max):
    f = "volume=%sdB" % num(gain)
    if limit:
        f += ",alimiter=limit=%s:level=false:attack=1:release=50" % num(10 ** ((tp_max - LIMIT_MARGIN_DB) / 20))
    return f


def num(x):
    """Compact number for a filter string: 0.34, 110, 20."""
    return ("%.6f" % x).rstrip("0").rstrip(".")


def per_second_levels(path):
    """RMS level (dB) of every second of a sound file, by ffmpeg astats."""
    p = run(["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-i", path, "-vn", "-af",
             "aresample=8000,aformat=channel_layouts=mono,asetnsamples=n=8000:p=0,astats=metadata=1:reset=1,"
             "ametadata=mode=print:key=lavfi.astats.Overall.RMS_level:file=-", "-f", "null", "-"])
    out = []
    for ln in p.stdout.splitlines():
        if "RMS_level=" in ln:
            v = ln.split("=", 1)[1].strip()
            out.append(-120.0 if v in ("-inf", "nan") else max(-120.0, float(v)))
    return out


def hot_span(levels):
    """(start, end) in seconds: start is the first place from which HOT_WINDOW_S seconds carry at least half the
    energy of the track's strongest HOT_WINDOW_S seconds, moved onto the first loud second of that window (a bed
    should begin on a hit); end drops the fade-out tail (seconds more than TAIL_DROP_DB under the loud seconds).
    (0, len) for a track too short to choose in."""
    n = len(levels)
    if n < 3 * HOT_WINDOW_S:
        return 0, n
    loud = sorted(levels)[int(0.9 * (n - 1))]
    end = n
    while end > 2 * HOT_WINDOW_S and levels[end - 1] < loud - TAIL_DROP_DB:
        end -= 1
    pw = [10 ** (v / 10.0) for v in levels[:end]]
    win = [sum(pw[t:t + HOT_WINDOW_S]) for t in range(0, end - HOT_WINDOW_S + 1)]
    best = max(win)
    t = next(i for i, w in enumerate(win) if w >= 0.5 * best)
    if t > 0:       # begin on the first loud second of that window, not in the quiet before it
        t = next((i for i in range(t, t + HOT_WINDOW_S) if levels[i] >= loud - 6.0), t)
    return t, end


def filter_graph(knobs, dur, with_music, music_start=0.0, music_end=None):
    """The stage-1 filter_complex string; the output pad is [a]. With music_end set, the bed is the track from
    music_start to music_end, repeated."""
    if not with_music:
        return "[0:a]aresample=44100,apad[a]"
    d = knobs["duck"]
    fade = knobs["fade_out_s"]
    fade_at = max(0.0, dur - fade)
    hp = num(knobs["highpass_hz"])
    cut = ""
    if music_end is not None:
        cut = ("atrim=start=%s:end=%s,asetpts=N/SR/TB,afade=t=in:d=0.03,aloop=loop=-1:size=%d,"
               % (num(music_start), num(music_end), int((music_end - music_start) * 44100)))
    return (
        "[0:a]aresample=44100,apad,asplit=2[nar][key];"
        "[1:a]aresample=44100,%shighpass=f=%s:p=2,highpass=f=%s:p=2,volume=%s[m];"
        "[m][key]sidechaincompress=threshold=%s:ratio=%s:attack=%s:release=%s[md];"
        "[md]afade=t=out:st=%s:d=%s[mf];"
        "[nar][mf]amix=inputs=2:normalize=0[a]"
        % (cut, hp, hp, num(knobs["music_gain"]), num(d["threshold"]), num(d["ratio"]), num(d["attack_s"] * 1000),
           num(d["release_s"] * 1000), num(fade_at), num(fade)))


def loudnorm_args(knobs, measured=None):
    base = "loudnorm=I=%s:TP=%s:LRA=%d" % (num(knobs["target_lufs"]), num(knobs["target_tp_dbtp"]), LRA_TARGET)
    if measured is None:
        return base + ":print_format=json"
    return (base + ":measured_I=%s:measured_TP=%s:measured_LRA=%s:measured_thresh=%s:linear=true,aresample=44100"
            % (measured["input_i"], measured["input_tp"], measured["input_lra"], measured["input_thresh"]))


def run(cmd):
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode != 0:
        raise MixError("%s failed: %s" % (cmd[0], p.stderr.strip()[-600:]))
    return p


def measure(path, knobs):
    """Run loudnorm in measuring mode on a file and return its json dict."""
    p = run(["ffmpeg", "-nostdin", "-hide_banner", "-i", path, "-af", loudnorm_args(knobs), "-f", "null", "-"])
    t = p.stderr
    try:
        return json.loads(t[t.rindex("{"):t.rindex("}") + 1])
    except ValueError:
        raise MixError("could not read the loudnorm measurement")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Mix narration and music onto a video.")
    ap.add_argument("video")
    ap.add_argument("narration")
    ap.add_argument("out")
    ap.add_argument("--music")
    ap.add_argument("--music-start", default="auto", help="auto (default) or seconds into the track")
    ap.add_argument("--spec", help="format.json: knobs from audio.knobs")
    a = ap.parse_args(argv)
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        sys.stderr.write("error: ffmpeg and ffprobe are required\n")
        return 3
    spec = None
    try:
        if a.spec:
            with open(a.spec, encoding="utf-8") as f:
                spec = json.load(f)
        for p in [a.video, a.narration] + ([a.music] if a.music else []):
            if not os.path.isfile(p):
                raise MixError("no such file: %s" % p)
        knobs = knobs_from_spec(spec)
        tgt = loudness_target(spec)
        knobs["target_lufs"], knobs["target_tp_dbtp"] = tgt["lufs"], tgt["tp"]
        print("target: I=%s TP<=%s (%s)" % (num(tgt["lufs"]), num(tgt["tp"]), tgt["source"]))
        dur = float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", a.video]).stdout.strip())
        tmp = tempfile.mkdtemp(prefix="forge-mix-")
        try:
            pre, mix = os.path.join(tmp, "pre.wav"), os.path.join(tmp, "mix.wav")
            cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", a.narration]
            start, end = 0.0, None
            if a.music:
                mlen = float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                  a.music]).stdout.strip())
                if a.music_start == "auto":
                    t0, t1 = hot_span(per_second_levels(a.music))
                    if t0 > 0:
                        start, end = float(t0), min(float(t1), mlen)
                else:
                    try:
                        start = max(0.0, float(a.music_start))
                    except ValueError:
                        raise MixError("--music-start takes auto or seconds, got %r" % a.music_start)
                    if start >= mlen - 1:
                        raise MixError("--music-start %s is past the end of the track (%s s)" % (num(start), num(mlen)))
                    end = mlen if start > 0 else None
                print("music: starts %s s into the track (%s)%s" % (
                    num(start), "auto" if a.music_start == "auto" else "given",
                    "; %s-%s s repeats" % (num(start), num(end)) if end is not None and end - start < dur else ""))
                cmd += (["-stream_loop", "-1"] if end is None else []) + ["-i", a.music]
            run(cmd + ["-filter_complex", filter_graph(knobs, dur, bool(a.music), start, end), "-map", "[a]", "-t", num(dur),
                       "-c:a", "pcm_s16le", pre])
            m = measure(pre, knobs)
            run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", pre, "-af", loudnorm_args(knobs, m), "-c:a", "pcm_s16le", mix])
            gain, src, limit = 0.0, mix, False
            for k in range(CORRECTIONS + 1):
                run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", a.video, "-i", src, "-map", "0:v", "-map", "1:a",
                     "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", num(dur), a.out])
                r = measure(a.out, knobs)
                i, tp = float(r["input_i"]), float(r["input_tp"])
                if abs(i - tgt["lufs"]) <= TOLERANCE_LU and tp <= tgt["tp"]:
                    break
                if k == CORRECTIONS:
                    raise MixError("loudness I=%s TP=%s misses the target I=%s TP<=%s after %d corrections"
                                   % (r["input_i"], r["input_tp"], num(tgt["lufs"]), num(tgt["tp"]), CORRECTIONS))
                step, lim = correction(i, tp, tgt["lufs"], tgt["tp"])
                gain += step
                limit = limit or lim          # once limited, keep limiting (the gain only grows the peak)
                src = os.path.join(tmp, "fix%d.wav" % k)
                run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", mix, "-af", correction_filter(gain, limit, tgt["tp"]),
                     "-c:a", "pcm_s16le", src])
                print("correction %d: I=%s TP=%s -> gain %+.2f dB%s" % (k + 1, r["input_i"], r["input_tp"], gain,
                                                                       ", limiter" if limit else ""))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    except (MixError, OSError, ValueError) as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    print("mixed: I=%s TP=%s LRA=%s" % (r["input_i"], r["input_tp"], r["input_lra"]))
    print(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
