#!/usr/bin/env python3
"""sound_kit.py - measure the sound side of a video: narration voice numbers and the music under it.

Needs:  numpy, and ffmpeg/ffprobe on PATH. `voice --engine praat` also needs praat-parselmouth.
Run:    uv run -q --with numpy python -I sound_kit.py <command> ...
        uv run -q --with numpy --with praat-parselmouth python -I sound_kit.py voice <file> --words W.json

Commands
  voice       pitch, intonation range, speech rate, pauses and brightness of a narration
  voice-rank  order measured voices by their distance from a target voice
  ab          join clips into one file, silence between, loudness matched, with a cue sheet
  music       octave-band profile of the stretches where nobody speaks
  music-rank  order candidate tracks by band-profile distance from a target

This tool only measures. It makes no speaker embedding and nothing that could rebuild or imitate a voice.
Output: a short summary on stdout; -o FILE writes the JSON; --json prints the JSON.
"""
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave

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


def load_audio(path, sr, start=None, duration=None):
    """Mono float32 samples (-1..1) of an audio or video file at `sr` Hz (decoded by ffmpeg as s16le)."""
    if not os.path.isfile(path):
        C.die("no such file: %s" % path)
    raw = C.read_audio_bytes(path, sr, start=start, duration=duration)
    a = np.frombuffer(raw[:len(raw) // 2 * 2], "<i2").astype(np.float32) / 32768.0
    if len(a) == 0:
        C.die("no audio in %s" % path)
    return a


def read_json_file(path):
    if not os.path.isfile(path):
        C.die("no such file: %s" % path)
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except ValueError:
        C.die("not a JSON file: %s" % path)


def rounded(x, digits=1):
    return None if x is None else round(float(x), digits)


# ==== voice ====

VOICE_SR = 16000
F0_MIN, F0_MAX = 60.0, 500.0     # pitch search range of both engines, Hz
F0_VOICED = 0.35                 # normalised autocorrelation a frame needs to count as voiced
F0_NEAR_BEST = 0.9               # the shortest lag whose peak reaches this share of the best peak is the period
# A lag L is not the period when the correlation at 2L beats it by more than this. Synthetic voices: a 150 Hz /u/
# (F1 on harmonic 2) scores 0.91 at T/2 and 1.00 at T (+0.09); clean tones, vowels and a voice over weak music
# score 2L within +0.01 of L. Margins 0.02-0.08 all pass the tests; 0.05 sits in the middle.
F0_DOUBLE_MARGIN = 0.05
# A voiced run needs this many 10 ms frames, each within F0_RUN_STEP semitones of the one before. Slow noise
# (brown noise) makes correlation peaks whose lag jumps from frame to frame: no run of 3 survives at 1-2 st.
F0_MIN_RUN, F0_RUN_STEP = 5, 2.0
WORDS_PAST_END = 0.5             # words ending this many seconds after the audio do not belong to it
GAP_GUARD = 0.15                 # a "gap" frame is at least this many seconds away from every word
SPEECH_DROP_DB = 35.0            # energy method: speech is anything louder than (loudest frame - this)
MUSIC_VOICED_SHARE = 0.3         # this much pitched sound between words means something else is playing
MUSIC_MIN_FRAMES = 20            # fewer frames than this between words: no verdict on music
MIN_VOICED_FRAMES = 20           # fewer voiced 10 ms frames than this (0.2 s): no pitch is reported
SILENT_PEAK = 1e-3               # a file whose peak stays below this (-60 dBFS) is treated as silent


def f0_autocorr(a, sr):
    """(times, f0) every 10 ms. Autocorrelation of Hann-windowed 40 ms frames divided by the window's own
    autocorrelation (Boersma 1993), so long lags are not shrunk; searched over F0_MIN-F0_MAX. The period is
    the shortest lag whose peak reaches F0_NEAR_BEST of the best peak (a multiple of the period scores as
    high as the period itself) and is not beaten at twice its lag by more than F0_DOUBLE_MARGIN (a half
    period scores lower than the period). Only true peaks (above both neighbours) count, never the end of
    the range. f0 is 0 where the frame is silent, has no peak, or the peak is below F0_VOICED, and in voiced
    runs shorter than F0_MIN_RUN frames (see keep_steady_runs)."""
    win, hop = int(0.040 * sr), int(0.010 * sr)
    lo, hi = int(sr / F0_MAX), int(sr / F0_MIN)
    if len(a) < win:
        return np.zeros(0), np.zeros(0)
    frames = np.lib.stride_tricks.sliding_window_view(a, win)[::hop]
    window = np.hanning(win)
    wspec = np.fft.rfft(window, 2 * win)
    wac = np.fft.irfft(wspec * np.conj(wspec))[:hi + 2]
    wac /= wac[0]
    f0 = np.zeros(len(frames))
    for s in range(0, len(frames), 2000):                       # in batches, to keep memory small
        x = frames[s:s + 2000].astype(np.float64)
        x -= x.mean(axis=1, keepdims=True)
        loud = np.einsum("ij,ij->i", x, x) > win * 1e-8         # frame RMS above 1e-4
        spec = np.fft.rfft(x * window, 2 * win, axis=1)
        ac = np.fft.irfft(spec * np.conj(spec), axis=1)[:, :hi + 2]
        r = ac / np.where(loud, ac[:, 0], 1.0)[:, None] / wac
        seg = r[:, lo - 1:hi + 2]                               # one extra lag each side
        mid = seg[:, 1:-1]
        peak = (mid > seg[:, :-2]) & (mid >= seg[:, 2:])
        scored = np.where(peak, mid, -np.inf)
        best = scored.max(axis=1)
        double = 2 * np.arange(lo, hi + 1)                      # correlation near twice each lag, where computed
        inside = double + 1 <= hi + 1
        dd = np.clip(double, 1, hi)
        at2 = np.maximum(np.maximum(r[:, dd - 1], r[:, dd]), r[:, dd + 1])
        near = peak & (mid >= F0_NEAR_BEST * best[:, None]) & (~inside | (at2 - mid <= F0_DOUBLE_MARGIN))
        has = peak.any(axis=1)                                  # no true peak: unvoiced
        j = np.where(near.any(axis=1), np.argmax(near, axis=1), np.argmax(scored, axis=1))
        rows = np.arange(len(mid))
        before, at, after = seg[rows, j], seg[rows, j + 1], seg[rows, j + 2]   # parabola: finer lag
        bend = before - 2.0 * at + after
        fine = np.where(has & (bend != 0), 0.5 * (before - after) / np.where(bend == 0, 1.0, bend), 0.0)
        voiced = loud & has & (at > F0_VOICED)
        f0[s:s + len(mid)] = np.where(voiced, sr / (lo + j + fine), 0.0)
    return (np.arange(len(frames)) * hop + win / 2.0) / sr, keep_steady_runs(f0)


def keep_steady_runs(f0):
    """f0 with voiced runs shorter than F0_MIN_RUN frames set to 0. A run breaks at an unvoiced frame or a
    step of F0_RUN_STEP semitones or more between neighbouring frames."""
    out = f0.copy()
    safe = np.where(f0 > 0, f0, 1.0)
    linked = (f0[1:] > 0) & (f0[:-1] > 0) & (np.abs(12.0 * np.log2(safe[1:] / safe[:-1])) < F0_RUN_STEP)
    start = 0
    for i in range(1, len(f0) + 1):
        if i == len(f0) or not linked[i - 1]:
            if i - start < F0_MIN_RUN:
                out[start:i] = 0.0
            start = i
    return out


def have_praat():
    try:
        import parselmouth  # noqa: F401
    except ImportError:
        return False
    return True


def praat_measure(a, sr):
    """Pitch track and voice-quality numbers from Praat. Returns None when praat-parselmouth is missing,
    else (times, f0, formant_at, quality) where formant_at(n, t) is formant n in Hz at time t (or nan)."""
    try:
        import parselmouth
        from parselmouth.praat import call
    except ImportError:
        return None
    snd = parselmouth.Sound(a.astype(np.float64), sampling_frequency=float(sr))
    pitch = call(snd, "To Pitch", 0.01, F0_MIN, F0_MAX)
    f0 = np.array(pitch.selected_array["frequency"])
    points = call(snd, "To PointProcess (periodic, cc)", F0_MIN, F0_MAX)
    harm = call(snd, "To Harmonicity (cc)", 0.01, F0_MIN, 0.1, 1.0)
    hv = np.array(harm.values).ravel()
    hv = hv[hv > -100]
    quality = {"hnr_db": rounded(np.median(hv)) if len(hv) else None,
               "jitter_local": rounded(call(points, "Get jitter (local)", 0, 0, 1e-4, 0.02, 1.3), 4),
               "shimmer_local": rounded(call([snd, points], "Get shimmer (local)", 0, 0, 1e-4, 0.02, 1.3, 1.6), 4)}
    formant = call(snd, "To Formant (burg)", 0.0, 5, 5500, 0.025, 50)
    return np.array(pitch.xs()), f0, (lambda n, t: call(formant, "Get value at time", n, float(t), "Hertz", "Linear")), quality


def word_masks(times, words):
    """(inside a word, at least GAP_GUARD away from every word) for each time."""
    inside = np.zeros(len(times), bool)
    near = np.zeros(len(times), bool)
    for w in words:
        inside |= (times >= w["start"]) & (times <= w["end"])
        near |= (times >= w["start"] - GAP_GUARD) & (times <= w["end"] + GAP_GUARD)
    return inside, ~near


def f0_stats(v, scope):
    if len(v) == 0:
        return {"median_hz": None, "p10_hz": None, "p25_hz": None, "p75_hz": None, "p90_hz": None,
                "iqr_semitones": None, "voiced_frames": 0, "scope": scope}
    p10, p25, p50, p75, p90 = [float(x) for x in np.percentile(v, [10, 25, 50, 75, 90])]
    return {"median_hz": round(p50, 1), "p10_hz": round(p10, 1), "p25_hz": round(p25, 1), "p75_hz": round(p75, 1),
            "p90_hz": round(p90, 1), "iqr_semitones": round(12.0 * math.log(p75 / p25, 2), 2),
            "voiced_frames": int(len(v)), "scope": scope}


def speech_runs(a, sr):
    """[(start, end)] seconds where the 20 ms RMS is within SPEECH_DROP_DB of the loudest frame."""
    n = int(0.020 * sr)
    m = len(a) // n * n
    if m == 0:
        return []
    rows = a[:m].reshape(-1, n)
    db = 10.0 * np.log10(np.einsum("ij,ij->i", rows, rows) / n + 1e-12)
    on = np.concatenate(([0], (db > db.max() - SPEECH_DROP_DB).astype(np.int8), [0]))
    d = np.diff(on)
    return [(float(s) * 0.020, float(e) * 0.020) for s, e in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1))]


def pause_stats(spans, duration, min_pause, method):
    """Pauses are the silences of at least min_pause seconds before a span (word or speech run) starts,
    counted from the latest end among the spans before it, so overlapping spans leave no pause."""
    spans = sorted(spans)
    gaps, last = [], None
    for start, end in spans:
        if last is not None:
            gaps.append(start - last)
        last = end if last is None else max(last, end)
    pauses = [g for g in gaps if g >= min_pause]
    covered = (last - spans[0][0]) if spans else 0.0
    return {"count": len(pauses), "per_min": rounded(len(pauses) / (duration / 60.0)) if duration else None,
            "median_s": rounded(np.median(pauses), 2) if pauses else None,
            "max_s": rounded(max(pauses), 2) if pauses else None,
            "share": rounded(sum(pauses) / covered, 3) if covered > 0 else None,
            "method": method}, covered - sum(pauses)


def centroid_hz(a, sr, keep=None):
    """Median spectral centroid (magnitude-weighted mean frequency) over 1024-sample frames louder than
    RMS 0.01. keep(times) -> boolean mask narrows it to some frames (the words)."""
    win, hop = 1024, 512
    if len(a) < win:
        return None
    frames = np.lib.stride_tricks.sliding_window_view(a, win)[::hop]
    freq = np.fft.rfftfreq(win, 1.0 / sr)
    window = np.hanning(win)
    cents = []
    for s in range(0, len(frames), 512):                        # in batches, to keep memory small
        part = frames[s:s + 512].astype(np.float64)
        use = np.sqrt(np.mean(part * part, axis=1)) > 0.01
        if keep is not None:
            use &= keep((np.arange(s, s + len(part)) * hop + win / 2.0) / sr)
        if use.any():
            mag = np.abs(np.fft.rfft(part[use] * window, axis=1))
            cents.append((mag * freq).sum(axis=1) / (mag.sum(axis=1) + 1e-12))
    return float(np.median(np.concatenate(cents))) if cents else None


def unmeasured_voice(args, reason, duration, with_words):
    """A voice result in which nothing could be measured: every number is null and `unmeasured` says why."""
    out = {"measurer": C.measurer_stamp(), "file": os.path.basename(args.input),
           "duration_s": None if duration is None else round(duration, 2),
           "label": args.label or os.path.splitext(os.path.basename(args.input))[0],
           "pitch_engine": None, "with_words": with_words,
           "f0": f0_stats([], "words" if with_words else "all"), "f0_gap": None,
           "rate": {"chars": None, "chars_per_s_total": None, "chars_per_s_speaking": None, "method": "not measured"},
           "pauses": {"count": None, "per_min": None, "median_s": None, "max_s": None, "share": None,
                      "method": "not measured"},
           "brightness": {"centroid_hz": None}, "level": {"peak_dbfs": None}, "formants": None, "quality": None,
           "unmeasured": reason, "warnings": [], "cannot_tell": ["human vs synthetic"]}
    C.emit(out, args, ["voice  %s" % out["label"], "unmeasured: " + reason, "cannot tell: human vs synthetic"])


def _add_voice(p):
    p.add_argument("input", metavar="audio|video")
    p.add_argument("--words", metavar="W.json", help="word times; pitch, rate and pauses are then taken from the words")
    p.add_argument("--label", help="name of this voice in the result (default: the file name)")
    p.add_argument("--engine", choices=("auto", "praat", "autocorr"), default="auto",
                   help="pitch tracker: praat (needs praat-parselmouth) or numpy autocorrelation (default auto)")
    p.add_argument("--min-pause", type=float, default=0.18, help="shortest silence counted as a pause, s (default 0.18)")
    C.add_output_args(p)


@command("voice", "pitch, intonation range, speech rate, pauses, brightness of a narration", _add_voice)
def cmd_voice(args):
    need_numpy("voice")
    if args.min_pause < 0:
        C.die("--min-pause must be 0 or more (got %s)" % args.min_pause)
    if args.engine == "praat" and not have_praat():
        C.die("needs praat-parselmouth. Run: uv run -q --with numpy --with praat-parselmouth python -I %s voice ..."
              % os.path.basename(__file__))
    info = C.probe(args.input)
    words = C.load_words(args.words) if args.words else []
    if args.words and not words:
        C.die("no words in %s" % args.words)
    dropped = sum(1 for w in words if w["end"] < w["start"])
    if dropped:
        words = [w for w in words if w["end"] >= w["start"]]
        if not words:
            C.die("every word in %s ends before it starts: no usable word times" % args.words)
    if not info["has_audio"]:
        return unmeasured_voice(args, "no audio stream in %s: there is no voice to measure" % os.path.basename(args.input),
                                info["duration"] or None, bool(words))
    a = load_audio(args.input, VOICE_SR)
    duration = len(a) / float(VOICE_SR)
    last_end = max(w["end"] for w in words) if words else 0.0
    if last_end > duration + WORDS_PAST_END:
        C.die("the words in %s run to %.2f s but the audio is only %.2f s long: they are not this audio's words"
              % (args.words, last_end, duration))
    if max(float(a.max()), -float(a.min())) < SILENT_PEAK:
        return unmeasured_voice(args, "the audio is silent (peak below %d dBFS): there is no voice to measure"
                                % round(20.0 * math.log10(SILENT_PEAK)), duration, bool(words))
    warnings = []
    notes = []

    praat = praat_measure(a, VOICE_SR) if args.engine in ("auto", "praat") else None
    if args.engine == "auto" and praat is None:
        warnings.append("praat-parselmouth is not installed: pitch by numpy autocorrelation, and no formants, "
                        "jitter or shimmer.")
    if dropped:
        warnings.append("%d word(s) in %s left out of pitch, rate and pauses: each ends before it starts."
                        % (dropped, os.path.basename(args.words)))
    if 0 < (info.get("sample_rate") or 0) < VOICE_SR:
        warnings.append("the audio is sampled at %d Hz, below %d Hz: nothing above %d Hz is in it, so brightness "
                        "reads low." % (info["sample_rate"], VOICE_SR, info["sample_rate"] // 2))
    if praat:
        times, f0, formant_at, quality = praat
    else:
        times, f0 = f0_autocorr(a, VOICE_SR)
        formant_at, quality = None, None

    out = {"measurer": C.measurer_stamp(), "file": os.path.basename(args.input), "duration_s": round(duration, 2),
           "label": args.label or os.path.splitext(os.path.basename(args.input))[0],
           "pitch_engine": "praat" if praat else "autocorr", "with_words": bool(words)}
    if dropped:
        out["words_dropped"] = dropped
    if words:
        inside, gap = word_masks(times, words)
        out["f0"] = f0_stats(f0[inside & (f0 > 0)], "words")
        where = "inside the words"
        gv = f0[gap & (f0 > 0)]
        out["f0_gap"] = {"median_hz": rounded(np.median(gv)) if len(gv) else None,
                         "voiced_share": rounded(len(gv) / float(gap.sum()), 3) if gap.any() else None,
                         "frames": int(gap.sum())}
        chars = sum(len(re.sub(r"[\W_]", "", w["word"])) for w in words)
        pauses, speaking = pause_stats([(w["start"], w["end"]) for w in words], duration, args.min_pause,
                                       "gaps between words")
        out["rate"] = {"chars": chars, "chars_per_s_total": rounded(chars / duration, 2),
                       "chars_per_s_speaking": rounded(chars / speaking, 2) if speaking > 0 else None,
                       "method": "letters and digits of the words / time"}
        out["pauses"] = pauses
        keep = lambda t: word_masks(t, words)[0]            # brightness: frames inside words only
        if out["f0_gap"]["frames"] < MUSIC_MIN_FRAMES:
            warnings.append("only %d frames lie between the words: too few to tell whether music is playing "
                            "under the voice." % out["f0_gap"]["frames"])
        elif (out["f0_gap"]["voiced_share"] or 0) >= MUSIC_VOICED_SHARE:
            warnings.append("pitched sound between the words (voiced share %.2f, median %s Hz): probably music. "
                            "f0 is taken inside words only, but brightness is inflated by it."
                            % (out["f0_gap"]["voiced_share"], out["f0_gap"]["median_hz"]))
    else:
        out["f0"] = f0_stats(f0[f0 > 0], "all")
        where = "in the file"
        out["f0_gap"] = None
        pauses, _ = pause_stats(speech_runs(a, VOICE_SR), duration, args.min_pause,
                                "energy: 20 ms RMS within %d dB of the loudest frame" % SPEECH_DROP_DB)
        out["rate"] = {"chars": None, "chars_per_s_total": None, "chars_per_s_speaking": None,
                       "method": "not measured (needs --words)"}
        out["pauses"] = pauses
        keep = None
        warnings.append("no --words: pitch, brightness and pauses use the whole file, so music or noise under "
                        "the voice biases them, and speech rate is not measured.")
    if out["f0"]["voiced_frames"] < MIN_VOICED_FRAMES:
        notes.append("speech too short to measure pitch: only %d voiced frames %s (at least %d needed), "
                     "so no f0 is reported" % (out["f0"]["voiced_frames"], where, MIN_VOICED_FRAMES))
        out["f0"] = f0_stats([], out["f0"]["scope"])
    if words and out["rate"]["chars"] == 0:
        notes.append("the words hold no letters or digits, so speech rate is not measured")
        out["rate"]["chars_per_s_total"] = out["rate"]["chars_per_s_speaking"] = None
    if notes:
        out["unmeasured"] = "; ".join(notes)
    out["brightness"] = {"centroid_hz": rounded(centroid_hz(a, VOICE_SR, keep), 0)}
    out["level"] = {"peak_dbfs": rounded(20.0 * math.log10(max(float(a.max()), -float(a.min())) + 1e-12))}
    out["settings"] = {"mix": "mono (channels averaged) at %d Hz; level and brightness are taken from this mix, "
                              "so they can differ from one channel of the file" % VOICE_SR,
                       "f0_range_hz": [F0_MIN, F0_MAX], "min_pause_s": args.min_pause}
    if praat:
        at = np.arange(0.05, max(0.05, duration - 0.05), 0.02)
        if words:
            at = at[word_masks(at, words)[0]]
        out["formants"] = {}
        for n in (1, 2, 3):
            vals = [v for v in (formant_at(n, t) for t in at) if v == v]
            out["formants"]["f%d_median_hz" % n] = rounded(np.median(vals), 0) if vals else None
        out["quality"] = quality
        warnings.append("formants, jitter and shimmer are measured on the mix: music or noise under the voice "
                        "inflates them, so trust them only on a clean voice track.")
    else:
        out["formants"] = None
        out["quality"] = None
    out["warnings"] = warnings
    out["cannot_tell"] = ["human vs synthetic"]

    f, r, p = out["f0"], out["rate"], out["pauses"]
    lines = ["voice  %s  %.1fs  pitch by %s%s" % (out["label"], duration, out["pitch_engine"],
                                                  ", inside words" if words else ", whole file"),
             "f0 median %s Hz (p10 %s, p90 %s), IQR %s semitones, %d voiced frames"
             % (f["median_hz"], f["p10_hz"], f["p90_hz"], f["iqr_semitones"], f["voiced_frames"])]
    if out["f0_gap"]:
        lines.append("between words: f0 median %s Hz, voiced share %s (%d frames)"
                     % (out["f0_gap"]["median_hz"], out["f0_gap"]["voiced_share"], out["f0_gap"]["frames"]))
    lines.append("rate %s chars/s overall, %s chars/s while speaking (%s chars)"
                 % (r["chars_per_s_total"], r["chars_per_s_speaking"], r["chars"]))
    lines.append("pauses %d (%s per min), median %s s, longest %s s, share %s  [%s]"
                 % (p["count"], p["per_min"], p["median_s"], p["max_s"], p["share"], p["method"]))
    lines.append("brightness %s Hz (spectral centroid), peak %s dBFS"
                 % (out["brightness"]["centroid_hz"], out["level"]["peak_dbfs"]))
    if out["formants"]:
        lines.append("formants F1 %s F2 %s F3 %s Hz, HNR %s dB, jitter %s, shimmer %s"
                     % (out["formants"]["f1_median_hz"], out["formants"]["f2_median_hz"], out["formants"]["f3_median_hz"],
                        quality["hnr_db"], quality["jitter_local"], quality["shimmer_local"]))
    if "unmeasured" in out:
        lines.append("unmeasured: " + out["unmeasured"])
    lines += ["warning: " + w for w in warnings]
    lines.append("cannot tell: human vs synthetic")
    C.emit(out, args, lines)


# ==== voice-rank ====

RANK_DEFAULT_WEIGHTS = {"f0": 1.0, "range": 0.5, "rate": 1.0, "pause": 0.5, "bright": 0.5}
RANK_SCALE = {"f0": 1.0, "range": 1.0, "rate": 0.10, "pause": 0.05, "bright": 0.25}    # one "step" per item
RANK_UNIT = {"f0": "semitones", "range": "semitones of IQR", "rate": "relative", "pause": "share of time",
             "bright": "octaves"}


def dig(d, *keys):
    """d[k1][k2]... or None when a level is missing or not a dict."""
    for k in keys:
        if not isinstance(d, dict) or d.get(k) is None:
            return None
        d = d[k]
    return d


def finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def usable(x):
    """True for a finite number above zero (a frequency or rate that can be compared as a ratio)."""
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0


def voice_differences(target, cand):
    """{item: absolute difference} between two `voice` results; an item is None when either side lacks it."""
    diffs = {}
    t, c = dig(target, "f0", "median_hz"), dig(cand, "f0", "median_hz")
    diffs["f0"] = abs(12.0 * math.log(c / t, 2)) if usable(t) and usable(c) else None
    t, c = dig(target, "f0", "iqr_semitones"), dig(cand, "f0", "iqr_semitones")
    diffs["range"] = abs(c - t) if finite(t) and finite(c) else None
    diffs["rate"] = None
    for key in ("chars_per_s_speaking", "chars_per_s_total"):      # speaking rate first; overall rate as a fallback
        t, c = dig(target, "rate", key), dig(cand, "rate", key)
        if usable(t) and usable(c):
            diffs["rate"] = abs(c - t) / t
            break
    t, c = dig(target, "pauses", "share"), dig(cand, "pauses", "share")
    diffs["pause"] = abs(c - t) if finite(t) and finite(c) else None
    t, c = dig(target, "brightness", "centroid_hz"), dig(cand, "brightness", "centroid_hz")
    diffs["bright"] = abs(math.log(c / t, 2)) if usable(t) and usable(c) else None
    return diffs


def parse_weights(text):
    weights = dict(RANK_DEFAULT_WEIGHTS)
    for part in (text or "").split(","):
        if not part.strip():
            continue
        name, _, value = part.partition("=")
        try:
            weights[name.strip()] = float(value)
        except ValueError:
            C.die("bad --weights entry %r (want name=number)" % part)
        if name.strip() not in RANK_DEFAULT_WEIGHTS or weights[name.strip()] < 0:
            C.die("bad --weights entry %r (names: %s; numbers >= 0)" % (part, ", ".join(RANK_DEFAULT_WEIGHTS)))
    return weights


def _add_voice_rank(p):
    p.add_argument("--target", required=True, metavar="T.json", help="`voice` result of the voice to get close to")
    p.add_argument("candidates", nargs="+", metavar="CAND.json", help="`voice` results of the candidates")
    p.add_argument("--weights", metavar="f0=1,range=0.5,rate=1,pause=0.5,bright=0.5",
                   help="weight per item; items left out keep their default")
    C.add_output_args(p)


@command("voice-rank", "order measured voices by their distance from a target voice", _add_voice_rank)
def cmd_voice_rank(args):
    weights = parse_weights(args.weights)
    target = read_json_file(args.target)
    if not isinstance(target, dict) or "f0" not in target:
        C.die("not a `voice` result: %s" % args.target)
    ranking = []
    for path in args.candidates:
        cand = read_json_file(path)
        if not isinstance(cand, dict) or "f0" not in cand:
            C.die("not a `voice` result: %s" % path)
        diffs = voice_differences(target, cand)
        items, missing, total, weight_sum = {}, [], 0.0, 0.0
        for name in RANK_DEFAULT_WEIGHTS:
            if diffs[name] is None:
                missing.append(name)
                continue
            score = diffs[name] / RANK_SCALE[name]
            items[name] = {"diff": round(diffs[name], 4), "unit": RANK_UNIT[name], "score": round(score, 3)}
            total += weights[name] * score
            weight_sum += weights[name]
        ranking.append({"label": cand.get("label") or os.path.splitext(os.path.basename(path))[0], "file": path,
                        "distance": round(total / weight_sum, 4) if weight_sum > 0 else None,
                        "compared": len(items), "items": items, "missing": missing})
        if cand.get("unmeasured"):
            ranking[-1]["unmeasured"] = cand["unmeasured"]
        ranking[-1]["_engine"] = (cand.get("pitch_engine"), cand.get("with_words"))
    most = max([r["compared"] for r in ranking if r["distance"] is not None] or [0])
    target_f0 = usable(dig(target, "f0", "median_hz"))
    for r in ranking:
        # A distance over fewer items is not comparable with one over more, and a candidate that was measured on
        # less can sit at distance 0. It is "partial" (shown, but not ranked) when it has two or more items fewer
        # than the best-covered candidate, or lacks f0 although the target has one, or the best has two items or
        # fewer and it has fewer than that.
        r["partial"] = r["distance"] is not None and (
            r["compared"] < most - 1 or (target_f0 and "f0" in r["missing"]) or (most <= 2 and r["compared"] < most))
    ranking.sort(key=lambda r: (r["distance"] is None, r["partial"], r["distance"] or 0.0, r["label"]))
    ranked = 0
    for r in ranking:
        if r["distance"] is None:
            r["rank"] = None
            r.setdefault("unmeasured", "nothing measured on both sides to compare, or every compared item has weight 0")
        elif r["partial"]:
            r["rank"] = None
        else:
            ranked += 1
            r["rank"] = ranked
    warnings = []
    if len(ranking) == 1:
        warnings.append("only one candidate: the distance is real but there is no order to speak of.")
    if len({r["compared"] for r in ranking if r["distance"] is not None}) > 1:
        warnings.append("candidates were not compared on the same items (see `compared` and `missing`): a distance "
                        "over fewer items is not directly comparable with one over more.")
    labels = [r["label"] for r in ranking]
    if len(set(labels)) < len(labels):
        warnings.append("two candidates have the same name (%s): tell them apart by `file`."
                        % ", ".join(sorted({x for x in labels if labels.count(x) > 1})))
    t_engine, t_words = target.get("pitch_engine"), target.get("with_words")
    if any(r["_engine"][0] != t_engine for r in ranking if r["_engine"][0] and t_engine):
        warnings.append("target and candidates were measured with different pitch engines: f0 and range differ "
                        "a little by method alone.")
    if any(r["_engine"][1] != t_words for r in ranking if r["_engine"][1] is not None and t_words is not None):
        warnings.append("target and candidates differ in whether `voice` got --words: pitch, rate and pauses are "
                        "then taken over different parts of the audio.")
    for r in ranking:
        del r["_engine"]
    out = {"measurer": C.measurer_stamp(),
           "target": {"label": target.get("label"), "file": args.target},
           "weights": weights, "scales": RANK_SCALE,
           "distance": "weighted mean of diff/scale over the items both sides have; smaller is closer",
           "ranking": ranking, "warnings": warnings}
    if ranked == 0 and ranking:
        out["unmeasured"] = ("the target has no measured value to compare with: " + target["unmeasured"]
                             if target.get("unmeasured") else "no candidate could be compared with the target")
    lines = ["voice-rank  target %s  (%d candidates)" % (target.get("label") or args.target, len(ranking))]
    for r in ranking:
        detail = "  ".join("%s %.2f" % (k, v["diff"]) for k, v in r["items"].items())
        gone = ("  missing: " + ",".join(r["missing"])) if r["missing"] else ""
        if r["partial"]:
            lines.append(" -  %-16s partial: only %d item(s) compared, not ranked   distance %s   %s%s"
                         % (r["label"], r["compared"], r["distance"], detail, gone))
            continue
        if r["rank"] is None:
            lines.append(" -  %-16s not ranked: %s" % (r["label"], r["unmeasured"]))
            continue
        lines.append("%2d  %-16s distance %s   %s%s" % (r["rank"], r["label"], r["distance"], detail, gone))
    if "unmeasured" in out:
        lines.append("unmeasured: " + out["unmeasured"])
    lines += ["warning: " + w for w in warnings]
    lines.append("diffs: f0 and range in semitones, rate relative, pause in share of time, bright in octaves")
    C.emit(out, args, lines)


# ==== ab ====

AB_PEAK_CEILING = -1.0        # dBTP: a clip is never raised past this


def loudness(path):
    """(integrated LUFS, true peak dBTP) by ffmpeg's ebur128; either is None when ffmpeg reports none."""
    _, err = C.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-vn", "-af", "ebur128=peak=true",
                    "-f", "null", "-"])
    tail = err[err.rfind("Summary:"):] if "Summary:" in err else ""
    found = []
    for pattern in (r"\bI:\s+(-?\d+(?:\.\d+)?) LUFS", r"\bPeak:\s+(-?\d+(?:\.\d+)?) dBFS"):
        m = re.search(pattern, tail)
        found.append(float(m.group(1)) if m else None)
    if found[0] is not None and found[0] <= -70.0:      # ebur128 prints -70 for silence
        found[0] = None
    return found[0], found[1]


def _add_ab(p):
    p.add_argument("clips", nargs="+", metavar="LABEL=FILE", help="clips in playing order")
    p.add_argument("-o", "--out", dest="out", required=True, metavar="OUT.wav",
                   help="joined file; the cue sheet goes next to it as OUT.json")
    p.add_argument("--gap", type=float, default=0.6, help="silence between clips, s (default 0.6)")
    p.add_argument("--lufs", type=float, default=-16.0, help="loudness every clip is brought to (default -16)")
    p.add_argument("--sr", type=int, default=44100, help="sample rate of the joined file (default 44100)")


@command("ab", "join clips into one file with silence between, loudness matched, plus a cue sheet", _add_ab)
def cmd_ab(args):
    if not args.out.lower().endswith(".wav"):
        C.die("-o must end in .wav (got %s)" % args.out)
    if not os.path.isdir(os.path.dirname(os.path.abspath(args.out))):
        C.die("no such folder for -o: %s" % os.path.dirname(os.path.abspath(args.out)))
    if args.gap < 0 or args.sr <= 0:
        C.die("--gap must be >= 0 and --sr must be > 0")
    clips = []
    for item in args.clips:
        label, sep, path = item.partition("=")
        if not sep or not label or not path:
            C.die("bad clip %r (want LABEL=FILE)" % item)
        if not os.path.isfile(path):
            C.die("no such file: %s" % path)
        if any(label == seen for seen, _ in clips):
            C.die("label %r is used twice: the cue sheet would not say which clip is which" % label)
        clips.append((label, path))
    if len(args.clips) < 2:
        C.die("ab needs at least two clips to compare (LABEL=FILE LABEL=FILE ...)")
    sheet = os.path.splitext(args.out)[0] + ".json"
    outs = {os.path.realpath(args.out), os.path.realpath(sheet)}
    for label, path in clips:
        if os.path.realpath(path) in outs:
            C.die("%s is an input and would be overwritten by the output (%s, %s): pick another -o"
                  % (path, args.out, sheet))
    work = tempfile.mkdtemp(prefix="vm-ab-")
    stem = os.path.join(os.path.dirname(os.path.abspath(args.out)), ".ab-%d-" % os.getpid())
    tmp_wav, tmp_sheet = stem + "out.wav", stem + "sheet.json"
    cues, notes = [], []
    try:
        with wave.open(tmp_wav, "wb") as joined:
            joined.setnchannels(1)
            joined.setsampwidth(2)
            joined.setframerate(args.sr)
            position = 0                                    # samples written so far
            silence = b"\x00\x00" * int(round(args.gap * args.sr))
            for n, (label, path) in enumerate(clips):
                raw = os.path.join(work, "%03d-raw.wav" % n)        # the mono mix: loudness is judged on what is joined
                C.run(["ffmpeg", "-v", "error", "-y", "-i", path, "-vn", "-ac", "1", "-ar", str(args.sr),
                       "-c:a", "pcm_s16le", raw])
                lufs, peak = loudness(raw)
                gain = (args.lufs - lufs) if lufs is not None else 0.0
                if lufs is None:
                    notes.append("%s: loudness could not be measured, left as it is" % label)
                elif peak is not None and peak + gain > AB_PEAK_CEILING:
                    gain = AB_PEAK_CEILING - peak
                    notes.append("%s: %s by %.1f dB only, to keep the peak at %.1f dBTP"
                                 % (label, "raised" if gain >= 0 else "lowered", abs(gain), AB_PEAK_CEILING))
                part = os.path.join(work, "%03d.wav" % n)
                C.run(["ffmpeg", "-v", "error", "-y", "-i", raw, "-af", "volume=%.2fdB" % gain, "-c:a", "pcm_s16le", part])
                with wave.open(part, "rb") as w:
                    frames = w.readframes(w.getnframes())
                if n:
                    joined.writeframes(silence)
                    position += len(silence) // 2
                joined.writeframes(frames)
                cues.append({"label": label, "start": round(position / float(args.sr), 3),
                             "end": round((position + len(frames) // 2) / float(args.sr), 3),
                             "file": path, "lufs_in": lufs, "gain_db": round(gain, 2)})
                position += len(frames) // 2
        C.write_json(tmp_sheet, cues)
        os.replace(tmp_wav, args.out)
        os.replace(tmp_sheet, sheet)
    finally:
        shutil.rmtree(work, True)
        for leftover in (tmp_wav, tmp_sheet):
            if os.path.exists(leftover):
                os.remove(leftover)
    for i, (la, pa) in enumerate(clips):
        for lb, pb in clips[i + 1:]:
            if os.path.realpath(pa) == os.path.realpath(pb):
                notes.append("%s and %s are the same file: there is nothing to tell apart" % (la, lb))
    lengths = [c["end"] - c["start"] for c in cues]
    if min(lengths) > 0 and max(lengths) / min(lengths) > 2.0:
        notes.append("lengths differ by more than 2x (%.1fs to %.1fs): loudness is matched but the longer clip "
                     "carries more, so compare the same stretch of each" % (min(lengths), max(lengths)))
    print("ab  %d clips -> %s (%.2fs, %d Hz mono, each at %.1f LUFS)"
          % (len(cues), args.out, position / float(args.sr), args.sr, args.lufs))
    for c in cues:
        print("%7.2f - %7.2f  %-16s gain %+.1f dB" % (c["start"], c["end"], c["label"], c["gain_db"]))
    for note in notes:
        print("note: " + note)
    print("cue sheet: %s" % sheet)


# ==== entry point (keep this block last) ====

def main(argv=None):
    ap = argparse.ArgumentParser(prog="sound_kit.py", description=__doc__.split("\n\n")[0],
                                 epilog="Needs numpy: uv run -q --with numpy python -I sound_kit.py <command> ...")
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
