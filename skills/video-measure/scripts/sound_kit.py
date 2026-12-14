#!/usr/bin/env python3
"""sound_kit.py - measure the sound side of a video: narration voice numbers and the music under it.

Needs:  numpy, and ffmpeg/ffprobe on PATH. `voice --engine praat` also needs praat-parselmouth.
Run:    uv run -q --no-project --with numpy python -I sound_kit.py <command> ...
        uv run -q --no-project --with numpy --with praat-parselmouth python -I sound_kit.py voice <file> --words W.json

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
        C.die("needs numpy. Run: uv run -q --no-project --with numpy python -I %s %s ..." % (os.path.basename(__file__), cmd))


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
    """Pitch track and voice-quality numbers from Praat. Returns None when praat-parselmouth is missing, Praat's
    reason (a str) when it cannot analyse the sound (too short for its pitch analysis, say), else
    (times, f0, formant_at, quality) where formant_at(n, t) is formant n in Hz at time t (or nan)."""
    try:
        import parselmouth
        from parselmouth.praat import call
    except ImportError:
        return None
    snd = parselmouth.Sound(a.astype(np.float64), sampling_frequency=float(sr))
    try:
        pitch = call(snd, "To Pitch", 0.01, F0_MIN, F0_MAX)
    except parselmouth.PraatError as e:
        return " ".join(str(e).split())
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


def unmeasured_voice(args, reason, duration, with_words, warnings=()):
    """A voice result in which nothing could be measured: every number is null and `unmeasured` says why.
    warnings: what was already found about the input (left-out words, a low sample rate), kept in the result."""
    out = {"measurer": C.measurer_stamp(), "file": os.path.basename(args.input),
           "duration_s": None if duration is None else round(duration, 2),
           "label": args.label or os.path.splitext(os.path.basename(args.input))[0],
           "pitch_engine": None, "with_words": with_words,
           "f0": f0_stats([], "words" if with_words else "all"), "f0_gap": None,
           "rate": {"chars": None, "chars_per_s_total": None, "chars_per_s_speaking": None, "method": "not measured"},
           "pauses": {"count": None, "per_min": None, "median_s": None, "max_s": None, "share": None,
                      "method": "not measured"},
           "brightness": {"centroid_hz": None}, "level": {"peak_dbfs": None}, "formants": None, "quality": None,
           "unmeasured": reason, "warnings": list(warnings), "cannot_tell": ["human vs synthetic"]}
    C.emit(out, args, ["voice  %s" % out["label"], "unmeasured: " + reason]
           + ["warning: " + w for w in out["warnings"]] + ["cannot tell: human vs synthetic"])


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
        C.die("needs praat-parselmouth. Run: uv run -q --no-project --with numpy --with praat-parselmouth python -I %s voice ..."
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
    if isinstance(praat, str):
        return unmeasured_voice(args, "Praat cannot analyse this %.3f s audio: %s" % (duration, praat),
                                duration, bool(words), warnings)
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
                         "frames": int(gap.sum()),
                         "share": rounded(float(gap.mean()), 3) if len(gap) else None}
        once = {(w["start"], w["end"], w["word"]): w for w in words}.values()     # a word listed twice at the same time counts once
        chars = sum(len(re.sub(r"[\W_]", "", w["word"])) for w in once)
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
        lines.append("between words: f0 median %s Hz, voiced share %s (%d frames), gap share %s of all frames"
                     % (out["f0_gap"]["median_hz"], out["f0_gap"]["voiced_share"], out["f0_gap"]["frames"],
                        out["f0_gap"]["share"]))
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
                             if target.get("unmeasured") else
                             "every candidate that was compared is partial (too few items, or no f0 although the "
                             "target has one): none is ranked" if any(r["partial"] for r in ranking) else
                             "no candidate could be compared with the target")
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


# ==== music ====

MUSIC_SR = 22050
BAND_EDGES = [40, 80, 160, 320, 640, 1280, 2560, 5120, 11025]          # eight octave bands, Hz
BAND_NAMES = ["%d-%d" % (a, b) for a, b in zip(BAND_EDGES[:-1], BAND_EDGES[1:])]
LOW_BAND = "0-40"                # what is below the first octave band, so that the shares add up to 1
ALL_BANDS = [LOW_BAND] + BAND_NAMES
STFT_SIZE, STFT_HOP = 2048, 512
MIN_MUSIC_SAMPLES = 2 * STFT_SIZE
BPM_MIN_STRENGTH = 0.15          # self-similarity of the beat curve below this (0..1): no beat worth a number
BPM_MIN_ONSET = 1.0              # the 95th percentile of a curve's frame-to-frame rise, as a share of that curve's
                                 # own mean size. Measured over 12 s and over 4-6 s stretches: white, pink and brown
                                 # noise 0.03-0.24 over the whole spectrum and 0.31-0.53 below TEMPO_LOW_HZ; a slow
                                 # pad 0.09 and 0.44; clicks 1.7-2.5 and 2.8-4.8; a 100 bpm kick of peak 0.01-0.2
                                 # under a pad of 0.1 tones 1.8-2.0 below TEMPO_LOW_HZ. Below this nothing starts
                                 # sharply enough to count. A sharp start rises over STFT_SIZE/STFT_HOP = 4 frames,
                                 # so even a 60 bpm beat fills 9% of the frames, more than the top 5%.
TEMPO_LOW_HZ = 150               # the kick and bass band, looked at on its own so a soft beat under a pad is found
TEMPO_MIN_STRETCH = 4.0          # s: with --words, the tempo is taken only inside a gap at least this long
TEMPO_AGREE = 0.04               # gaps whose tempos lie this close to their median agree: report the median
CENTROID_GAP = 2.0               # median and energy-weighted centroids further apart than this factor: say so
BPM_ALT_RATIO = 0.8              # another tempo (half or double) scoring this much of the best one is a real rival
QUIET_GAP_RMS = 0.003            # -50 dBFS: gaps this quiet are more likely room noise than music
MIN_RANK_SECONDS = 3.0           # less than this of a track measured: its profile is shown but not ranked


def tempo_guess(curves, sr):
    """(bpm, strength, rivals) from per-frame spectrum sizes: one curve over the whole spectrum and one below
    TEMPO_LOW_HZ. For each curve whose rise passes BPM_MIN_ONSET: the lag of the strongest self-similarity of the
    frame-to-frame rise, searched over 60-180 bpm, refined between frames; strength: that similarity as a share of
    the curve's own energy (0 none, 1 perfectly periodic). The curve with the stronger beat wins. rivals: other bpm
    values in range at whole-number ratios (half, double, 2/3, 3/2) that score nearly as high. bpm is None when
    there is no clear beat; strength is None too when no curve has any sharp rise (no beat found)."""
    found = [r for r in (beat_of(np.concatenate(c), sr) for c in curves) if r is not None]
    if not found:
        return None, None, []
    bpm, strength, rivals = max(found, key=lambda r: r[1])
    if strength < BPM_MIN_STRENGTH:
        return None, round(strength, 3), []
    return round(bpm, 1), round(strength, 3), sorted(rivals)


def beat_of(sizes, sr):
    """(bpm, strength, rivals) of one size curve, or None when nothing in it rises sharply (see tempo_guess)."""
    rise = np.maximum(0.0, np.diff(sizes))
    if len(rise) == 0 or float(np.percentile(rise, 95)) < BPM_MIN_ONSET * float(sizes.mean()):
        return None                                         # steady sound or noise: nothing starts, nothing is counted
    rise = np.convolve(rise, [0.25, 0.5, 0.25], mode="same")      # a beat that falls between two frames still lines up
    rise -= rise.mean()
    per_s = sr / float(STFT_HOP)
    lo, hi = int(per_s * 60 / 180), int(per_s * 60 / 60)
    energy = float(np.dot(rise, rise))
    if hi + 1 >= len(rise) or energy <= 0:
        return None

    def score(lag):
        return float(np.dot(rise[:-lag], rise[lag:])) / energy if 0 < lag < len(rise) else 0.0
    scores = {lag: score(lag) for lag in range(lo, hi + 1)}
    best = max(scores, key=scores.get)
    strength = scores[best]
    half = [l for l in (best // 2 - 1, best // 2, best // 2 + 1) if l in scores]
    if half and max(scores[l] for l in half) >= BPM_ALT_RATIO * strength:      # a beat and its off-beats: take the beat
        best = max(half, key=scores.get)
    lag = float(best)
    if lo < best < hi:                                      # parabola through the neighbours: sub-frame lag
        a, b, c = scores[best - 1], scores[best], scores[best + 1]
        if a - 2 * b + c < 0:
            lag += 0.5 * (a - c) / (a - 2 * b + c)
    bpm = 60.0 * per_s / lag
    rivals = []
    for ratio in (0.5, 2.0, 2.0 / 3.0, 1.5):
        other = int(round(best * ratio))
        if lo <= other <= hi and max(score(o) for o in (other - 1, other, other + 1)) >= BPM_ALT_RATIO * strength:
            rivals.append(round(bpm / ratio, 1))
    return bpm, strength, rivals


def spectrum_profile(x, sr, tempo=False):
    """Band shares, centroid, and optionally a tempo guess, of mono samples. None when shorter than two windows
    or silent. bands: share of the whole spectrum's energy in each octave band. centroid_hz: median over frames
    of the energy-weighted mean frequency. bpm: see tempo_guess (a rough guess)."""
    if len(x) < MIN_MUSIC_SAMPLES:
        return None
    frames = np.lib.stride_tricks.sliding_window_view(x, STFT_SIZE)[::STFT_HOP]
    freq = np.fft.rfftfreq(STFT_SIZE, 1.0 / sr)
    window = np.hanning(STFT_SIZE)
    in_band = [freq < BAND_EDGES[0]] + [(freq >= a) & (freq < b) for a, b in zip(BAND_EDGES[:-1], BAND_EDGES[1:])]
    band_energy = np.zeros(len(in_band))
    low = freq < TEMPO_LOW_HZ
    total, weighted, cents, sizes, lows = 0.0, 0.0, [], [], []
    for s in range(0, len(frames), 256):                    # in batches, to keep memory small
        mag = np.abs(np.fft.rfft(frames[s:s + 256] * window, axis=1))
        power = mag * mag
        total += float(power.sum())
        weighted += float((power * freq).sum())
        band_energy += [float(power[:, m].sum()) for m in in_band]
        energy = power.sum(axis=1)
        sounding = energy > 1e-10                           # silent frames have no centroid
        cents.append((power[sounding] * freq).sum(axis=1) / energy[sounding])
        sizes.append(mag.sum(axis=1))
        lows.append(mag[:, low].sum(axis=1))
    cents = np.concatenate(cents)
    if total <= 0 or not len(cents):
        return None
    out = {"bands": {n: round(e / total, 4) for n, e in zip(ALL_BANDS, band_energy)},
           "centroid_hz": round(float(np.median(cents)), 0), "centroid_hz_weighted": round(weighted / total, 0)}
    if tempo:
        out["bpm"], out["bpm_strength"], out["bpm_rivals"] = tempo_guess([sizes, lows], sr)
    return out


def peak_of(x):
    return max(float(x.max()), -float(x.min()))


def refuse_overwrite(args, inputs):
    """Stop before any work when -o is one of the files this command reads."""
    if args.out:
        mine = os.path.realpath(args.out)
        for path in inputs:
            if path and os.path.realpath(path) == mine:
                C.die("%s is an input and would be overwritten by -o: pick another file name" % path)


def emit_replacing(out, args, lines):
    """Like C.emit, but the JSON file is written to a side file and moved into place."""
    if args.out:
        side = os.path.join(os.path.dirname(os.path.abspath(args.out)), ".music-%d.json" % os.getpid())
        try:
            C.write_json(side, out)
            os.replace(side, args.out)
        finally:
            if os.path.exists(side):
                os.remove(side)
        args = argparse.Namespace(out=None, json=args.json)
    C.emit(out, args, lines)


def unmeasured_music(args, reason, duration, whole=None, gap_seconds=None, warnings=()):
    """A music result in which nothing could be measured: the numbers are null and `unmeasured` says why."""
    out = {"measurer": C.measurer_stamp(), "file": os.path.basename(args.input),
           "duration_s": None if duration is None else round(duration, 2), "scope": None,
           "gap_seconds": gap_seconds, "bands": None, "centroid_hz": None, "centroid_hz_weighted": None,
           "bpm": None, "bpm_scope": "none", "bpm_strength": None, "bpm_rivals": [], "bpm_gaps_used": 0, "whole": whole,
           "settings": music_settings(args), "unmeasured": reason, "warnings": list(warnings)}
    emit_replacing(out, args, ["music  %s" % out["file"], "unmeasured: " + reason] + ["warning: " + w for w in warnings])


def music_settings(args):
    return {"min_gap": args.min_gap, "pad": args.pad, "sample_rate": MUSIC_SR,
            "mix": "mono (channels averaged) at %d Hz; bands, centroid, rms and bpm are taken from this mix" % MUSIC_SR,
            "gaps": "silences between words of at least min_gap, plus the tail after the last word",
            "bpm": "taken inside each gap of at least %g s on its own when --words gives them (never across gaps "
                   "joined together); with no --words over the whole file; null when there is no such gap or no "
                   "clear beat. The beat is looked for over the whole spectrum and below %d Hz" % (TEMPO_MIN_STRETCH,
                                                                                                   TEMPO_LOW_HZ)}


def _add_music(p):
    p.add_argument("input", metavar="audio|video")
    p.add_argument("--words", metavar="W.json", help="word times; without them the whole file is measured")
    p.add_argument("--min-gap", type=float, default=0.40, help="shortest silence between words to use, s (default 0.40)")
    p.add_argument("--pad", type=float, default=0.08, help="trimmed from both ends of every gap, s (default 0.08)")
    C.add_output_args(p)


@command("music", "octave-band profile of the stretches where nobody speaks", _add_music)
def cmd_music(args):
    need_numpy("music")
    for name, value in (("--min-gap", args.min_gap), ("--pad", args.pad)):
        if not math.isfinite(value) or value < 0:
            C.die("%s must be 0 or more (got %s)" % (name, value))
    refuse_overwrite(args, [args.input, args.words])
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
        return unmeasured_music(args, "no audio stream in %s: there is no music to measure"
                                % os.path.basename(args.input), info["duration"] or None)
    x = load_audio(args.input, MUSIC_SR)
    duration = len(x) / float(MUSIC_SR)
    if peak_of(x) < SILENT_PEAK:
        return unmeasured_music(args, "the audio is silent (peak below %d dBFS): there is no music to measure"
                                % round(20.0 * math.log10(SILENT_PEAK)), duration)
    last_end = max(w["end"] for w in words) if words else 0.0
    if last_end > duration + WORDS_PAST_END:
        C.die("the words in %s run to %.2f s but the audio is only %.2f s long: they are not this audio's words"
              % (args.words, last_end, duration))
    warnings = []
    whole = spectrum_profile(x, MUSIC_SR, tempo=not args.words)
    if whole is None:
        return unmeasured_music(args, "the audio is shorter than %.2f s: too short to measure" % (MIN_MUSIC_SAMPLES / float(MUSIC_SR)),
                                duration)
    if args.words:                                          # the narration's rhythm would pass for a beat
        whole.update(bpm=None, bpm_strength=None, bpm_rivals=[])
    whole["rms"] = round(math.sqrt(sum(float(np.dot(x[s:s + 1048576], x[s:s + 1048576]))
                                       for s in range(0, len(x), 1048576)) / len(x)), 4)
    if dropped:
        warnings.append("%d word(s) in %s left out: each ends before it starts." % (dropped, os.path.basename(args.words)))
    gaps_profile, gap_seconds = None, 0.0
    if args.words:
        spans = sorted((w["start"], w["end"]) for w in words)
        gaps = [(a[1], b[0]) for a, b in zip(spans, spans[1:]) if b[0] - a[1] >= args.min_gap]
        gaps.append((spans[-1][1], duration))               # and what is left after the last word
        chunks, stretches = [], []
        for start, end in gaps:
            i0, i1 = int(round((start + args.pad) * MUSIC_SR)), int(round((end - args.pad) * MUSIC_SR))
            if i1 > i0:
                chunks.append(x[max(0, i0):i1])
                if len(chunks[-1]) >= TEMPO_MIN_STRETCH * MUSIC_SR:
                    stretches.append(chunks[-1])
        joined = np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
        gap_seconds = len(joined) / float(MUSIC_SR)
        if len(joined) >= MIN_MUSIC_SAMPLES and peak_of(joined) < SILENT_PEAK:
            return unmeasured_music(args, "nothing can be heard between the words (%.1f s of gaps, peak below %d dBFS): "
                                    "no music under this narration" % (gap_seconds, round(20.0 * math.log10(SILENT_PEAK))),
                                    duration, whole=whole, gap_seconds=round(gap_seconds, 2), warnings=warnings)
        gaps_profile = spectrum_profile(joined, MUSIC_SR)
        if gaps_profile is None:
            warnings.append("the gaps between words add up to %.2f s of usable sound: too little, so the whole "
                            "file was measured and the narration is mixed in." % gap_seconds)
        else:
            if gap_seconds < 3.0:
                warnings.append("only %.1f s of gaps between words: the band profile is rough." % gap_seconds)
            gap_rms = math.sqrt(float(np.dot(joined, joined)) / len(joined))
            if gap_rms < QUIET_GAP_RMS:
                warnings.append("the gaps are very quiet (%.0f dBFS): this may be room noise, not music."
                                % (20.0 * math.log10(gap_rms)))
    else:
        warnings.append("no --words: the whole file was measured, so any narration is mixed into the profile.")

    use = gaps_profile or whole
    tempo = {"bpm": None, "bpm_strength": None, "bpm_rivals": [], "bpm_gaps_used": 0}
    if not args.words:
        tempo_scope = "whole"
        tempo.update(bpm=whole["bpm"], bpm_strength=whole["bpm_strength"], bpm_rivals=whole["bpm_rivals"])
        warnings.append("tempo taken over the whole file: if there is speech in it, the rhythm of the speech may be "
                        "what was counted. Give --words to measure the tempo in the gaps only.")
    elif not stretches:
        tempo_scope = "none"
        warnings.append("no tempo: the gaps between words are shorter than %g s, so the tempo was not measured "
                        "(gaps joined together make a rhythm of their own)." % TEMPO_MIN_STRETCH)
    else:
        tempo_scope = "gaps"
        guesses = [(len(c), (prof["bpm"], prof["bpm_strength"], prof["bpm_rivals"]))
                   for c, prof in ((c, spectrum_profile(c, MUSIC_SR, tempo=True)) for c in stretches)]
        beats = sorted((g for g in guesses if g[1][0] is not None), reverse=True)        # longest gap first
        if beats:
            values = [g[1][0] for g in beats]
            middle = float(np.median(values))
            agree = all(abs(v - middle) <= TEMPO_AGREE * middle for v in values)
            bpm, strength, rivals = beats[0][1]      # strength and rivals stay the longest gap's, also when bpm is the median
            tempo.update(bpm=round(middle, 1) if agree else bpm, bpm_strength=strength, bpm_rivals=rivals,
                         bpm_gaps_used=len(beats) if agree else 1)
            if not agree:
                warnings.append("the %d gaps of %g s or more disagree on the tempo (%s bpm): the longest gap's is "
                                "reported." % (len(beats), TEMPO_MIN_STRETCH, ", ".join("%g" % v for v in values)))
        else:
            tempo["bpm_strength"] = max(g[1][1] for g in guesses) if all(g[1][1] is not None for g in guesses) else None
    if tempo_scope != "none" and tempo["bpm"] is None:
        if tempo["bpm_strength"] is None:
            warnings.append("no clear tempo (no beat found): nothing in the sound starts sharply and regularly.")
        else:
            warnings.append("no clear tempo (beat strength %s, below %g): no tempo is reported."
                            % (tempo["bpm_strength"], BPM_MIN_STRENGTH))
    elif tempo["bpm_rivals"]:
        warnings.append("tempo is uncertain: %s bpm, but %s fits nearly as well (half and double tempo are easy to "
                        "mix up)." % (tempo["bpm"], ", ".join("%g" % r for r in tempo["bpm_rivals"])))
    if max(use["centroid_hz"], use["centroid_hz_weighted"]) > CENTROID_GAP * max(1.0, min(use["centroid_hz"], use["centroid_hz_weighted"])):
        warnings.append("centroid_hz (%s Hz, median over frames) and centroid_hz_weighted (%s Hz, weighted by energy) "
                        "differ by more than %gx: many quiet frames let faint noise set the median. Trust the weighted "
                        "value." % (use["centroid_hz"], use["centroid_hz_weighted"], CENTROID_GAP))
    out = {"measurer": C.measurer_stamp(), "file": os.path.basename(args.input), "duration_s": round(duration, 2),
           "scope": "gaps" if gaps_profile else "whole",
           "gap_seconds": round(gap_seconds, 2) if gaps_profile else 0.0,
           "bands": use["bands"], "centroid_hz": use["centroid_hz"],
           "centroid_hz_weighted": use["centroid_hz_weighted"], "bpm": tempo["bpm"], "bpm_scope": tempo_scope,
           "bpm_strength": tempo["bpm_strength"], "bpm_rivals": tempo["bpm_rivals"],
           "bpm_gaps_used": tempo["bpm_gaps_used"], "whole": whole, "settings": music_settings(args), "warnings": warnings}
    lines = ["music  %s  %.1fs  scope: %s%s" % (out["file"], duration, out["scope"],
                                                (" (%.1fs of gaps)" % gap_seconds) if gaps_profile else ""),
             "bands %  " + "  ".join("%s %.1f" % (n, out["bands"][n] * 100) for n in ALL_BANDS),
             "centroid %s Hz" % out["centroid_hz"],
             "tempo: %s" % ("about %s bpm (%s%s)" % (out["bpm"], tempo_scope, ", %d gap(s)" % tempo["bpm_gaps_used"]
                                                      if tempo_scope == "gaps" else "")
                            if out["bpm"] else "not measured" if tempo_scope == "none" else "no clear tempo"),
             "whole file: centroid %s Hz, rms %s" % (whole["centroid_hz"], whole["rms"])]
    lines += ["warning: " + w for w in warnings]
    emit_replacing(out, args, lines)


# ==== music-rank ====

def band_shares(bands):
    """The eight band shares of a `music` result as a list, or None when any is missing, not finite or negative,
    or they add up to nothing."""
    if not isinstance(bands, dict) or any(n not in bands for n in BAND_NAMES):
        return None
    shares = [bands.get(n, 0.0) for n in ALL_BANDS]          # results from before the 0-40 band have none: 0
    if not all(finite(v) and v >= 0 for v in shares) or sum(shares) <= 0:
        return None
    return shares


def track_audio(path, first):
    """(samples, None) of the first `first` seconds of a track, or (None, why) when there is nothing to measure."""
    if not os.path.isfile(path):
        C.die("no such file: %s" % path)
    if not C.probe(path)["has_audio"]:
        return None, "no audio stream"
    return load_audio(path, MUSIC_SR, 0, first), None


def _add_music_rank(p):
    p.add_argument("--target", required=True, metavar="M.json", help="`music` result to get close to")
    p.add_argument("tracks", nargs="+", metavar="TRACK", help="candidate audio files")
    p.add_argument("--first", type=float, default=25.0, help="seconds of each track to measure (default 25)")
    C.add_output_args(p)


@command("music-rank", "order candidate tracks by band-profile distance from a target", _add_music_rank)
def cmd_music_rank(args):
    need_numpy("music-rank")
    if not math.isfinite(args.first) or args.first <= 0:
        C.die("--first must be more than 0 (got %s)" % args.first)
    refuse_overwrite(args, [args.target] + args.tracks)
    target = read_json_file(args.target)
    if not isinstance(target, dict) or "bands" not in target:
        C.die("not a `music` result: %s" % args.target)
    want = band_shares(target["bands"])
    if want is None and not (target["bands"] is None and target.get("unmeasured")):
        C.die("not a `music` result: %s" % args.target)
    ranking = []
    for path in args.tracks:
        entry = {"file": path, "distance": None, "bands": None, "centroid_hz": None, "measured_s": None,
                 "partial": False}
        if want is None:
            entry["unmeasured"] = "the target has no band profile to compare with"
        else:
            x, why = track_audio(path, args.first)
            if x is None:
                entry["unmeasured"] = why
            elif peak_of(x) < SILENT_PEAK:
                entry["measured_s"] = round(len(x) / float(MUSIC_SR), 2)
                entry["unmeasured"] = "silent (peak below %d dBFS)" % round(20.0 * math.log10(SILENT_PEAK))
            elif spectrum_profile(x, MUSIC_SR) is None:
                entry["measured_s"] = round(len(x) / float(MUSIC_SR), 2)
                entry["unmeasured"] = "shorter than %.2f s: too short to measure" % (MIN_MUSIC_SAMPLES / float(MUSIC_SR))
            else:
                prof = spectrum_profile(x, MUSIC_SR)
                got = band_shares(prof["bands"])
                entry.update(distance=round(sum(abs(a - b) for a, b in zip(got, want)), 4), bands=prof["bands"],
                             centroid_hz=prof["centroid_hz"], measured_s=round(len(x) / float(MUSIC_SR), 2))
                entry["partial"] = entry["measured_s"] < MIN_RANK_SECONDS
        ranking.append(entry)
    ranking.sort(key=lambda r: (r["distance"] is None, r["partial"], r["distance"] or 0.0, r["file"]))
    ranked = 0
    for r in ranking:
        if r["distance"] is None or r["partial"]:
            r["rank"] = None
        else:
            ranked += 1
            r["rank"] = ranked
    warnings = []
    names = [os.path.basename(r["file"]) for r in ranking]
    if len(ranking) == 1:
        warnings.append("only one candidate: the distance is real but there is no order to speak of.")
    if len(set(names)) < len(names):
        warnings.append("two candidates have the same file name (%s): tell them apart by `file`."
                        % ", ".join(sorted({n for n in names if names.count(n) > 1})))
    if any(r["partial"] for r in ranking):
        warnings.append("a track with less than %.0f s of sound measured has a distance but is not ranked: its band "
                        "profile says too little." % MIN_RANK_SECONDS)
    if target.get("scope") == "whole":
        warnings.append("the target was measured over its whole file, narration included: it is not a clean music "
                        "profile.")
    out = {"measurer": C.measurer_stamp(),
           "target": {"file": args.target, "scope": target.get("scope"), "bands": target["bands"]},
           "first_s": args.first,
           "distance": "sum over the bands of |share - target share| (0 = same profile, 2 = nothing shared)",
           "ranking": ranking, "warnings": warnings}
    if want is None:
        out["unmeasured"] = "the target has no band profile to compare with: " + target["unmeasured"]
    elif ranked == 0:
        out["unmeasured"] = "no candidate could be ranked"
    lines = ["music-rank  target %s (%s)  first %.0fs of each track" % (args.target, target.get("scope"), args.first)]
    for r in ranking:
        name = os.path.basename(r["file"])
        if r["distance"] is None:
            lines.append(" -  %-28s not ranked: %s" % (name, r["unmeasured"]))
        elif r["partial"]:
            lines.append(" -  %-28s partial: only %.1f s measured, not ranked   distance %.3f" % (name, r["measured_s"], r["distance"]))
        else:
            lines.append("%2d  %-28s distance %.3f  centroid %.0f Hz" % (r["rank"], name, r["distance"], r["centroid_hz"]))
    if "unmeasured" in out:
        lines.append("unmeasured: " + out["unmeasured"])
    lines += ["warning: " + w for w in warnings]
    emit_replacing(out, args, lines)


# ==== entry point (keep this block last) ====

def main(argv=None):
    ap = argparse.ArgumentParser(prog="sound_kit.py", description=__doc__.split("\n\n")[0],
                                 epilog="Needs numpy: uv run -q --no-project --with numpy python -I sound_kit.py <command> ...")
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
