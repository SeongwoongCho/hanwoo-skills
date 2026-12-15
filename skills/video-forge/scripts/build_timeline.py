#!/usr/bin/env python3
"""Timeline builder: scene boundaries and caption chunks from one set of word times.

  python3 -I build_timeline.py <script.json> <words.json> <out timeline.json>
      [--hold 0.25] [--lead-frames 1] [--end-lead S] [--spec format.json] [--fps 30] [--from S] [--to S]

Each scene in the script carries "caps": [[n_words, "display text"], ...]; the counts must add up to the number of
space-separated words in its "n". Words are consumed in order from words.json (an alignment made with the script's
own words). At 30 fps with no --spec/--from/--to the output file is byte-identical to the hand-made script's.

--spec   read fps from meta.canvas.fps and write the canvas into the timeline ("canvas" key; absent without --spec)
--fps    frame rate for snapping (default: the spec's fps, else 30)
--from/--to  excerpt: only the words inside the span are used and their times move back by --from.
         The script must then hold only the scenes of that span (word counts have to match).
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import json
import re
import sys


class TimelineError(Exception):
    pass


def build(script, words, *, fps=30, hold=0.25, lead_frames=1, end_lead=None, canvas=None):
    """Return the timeline dict. Raises TimelineError on a script/alignment mismatch."""
    scenes_in = script.get("scenes")
    if not scenes_in:
        raise TimelineError("script has no scenes")
    if "id" not in script:
        raise TimelineError("script has no id")
    ws = words

    def snap(t):
        return round(t * fps) / fps

    nw = [len(s["n"].split()) for s in scenes_in]
    if sum(nw) != len(ws):
        raise TimelineError("script has %d words, alignment has %d" % (sum(nw), len(ws)))
    first = [sum(nw[:i]) for i in range(len(nw))]
    for i, s in enumerate(scenes_in):
        if "caps" not in s:
            raise TimelineError("scene %d has no caps" % i)
        tot = sum(c[0] for c in s["caps"])
        if tot != nw[i]:
            raise TimelineError("scene %d: caps cover %d words, narration has %d: %s" % (i, tot, nw[i], s["n"]))
    lead = lead_frames / fps
    starts = [0.0] + [round(snap(ws[first[i]]["start"]) - lead, 4) for i in range(1, len(nw))]
    last_end = ws[-1]["end"]
    duration = round(snap(last_end + hold), 4)
    scenes, caps = [], []
    for i, s in enumerate(scenes_in):
        st, en = starts[i], (starts[i + 1] if i + 1 < len(starts) else duration)
        w0, w1 = first[i], first[i] + nw[i] - 1
        keep = {k: v for k, v in s.items() if k not in ("n", "caps", "facts", "pause_before", "end")}
        scenes.append({**keep, "start": st, "end": en, "speech": [ws[w0]["start"], ws[w1]["end"]], "caption": s["caps"][0][1]})
        k = w0
        for j, (n, text) in enumerate(s["caps"]):
            caps.append({"t": st if j == 0 else round(snap(ws[k]["start"]), 4), "speech": ws[k]["start"], "text": text, "scene": i,
                         "words": " ".join(w["word"] for w in ws[k:k + n])})
            k += n
    tl = {"id": script["id"]}
    for key in ("series", "title"):
        if key in script:
            tl[key] = script[key]
    tl["stamp"] = script.get("stamp", "")
    tl["accent"] = script.get("accent", "#e9b949")
    tl["fps"] = fps
    if canvas is not None:
        tl["canvas"] = canvas
    tl["duration"] = duration
    if "base" in script:
        tl["base"] = script["base"]
    if "sections" in script:
        secs = []
        for j, sec in enumerate(script["sections"]):
            k = sec.get("first_scene")
            if not isinstance(k, int) or not 0 <= k < len(scenes):
                raise TimelineError("section %d: first_scene %r is not a scene index" % (j, k))
            secs.append({**sec, "start": scenes[k]["start"]})
        tl["sections"] = secs
    tl["scenes"] = scenes
    tl["caps"] = caps
    tl["lastWordEnd"] = round(last_end, 4)
    if end_lead is not None:
        tl["endSwitch"] = round(snap(ws[first[-1]]["start"]) - end_lead, 4)
    return tl


def excerpt(words, t0, t1):
    """Words that lie inside [t0, t1], with their times moved back by t0."""
    out = []
    for w in words:
        if w["start"] >= t0 and (t1 is None or w["end"] <= t1 + 1e-9):
            if t0:
                w = {**w, "start": round(w["start"] - t0, 6), "end": round(w["end"] - t0, 6)}
            out.append(w)
    return out


def _load(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise TimelineError("cannot read %s %s: %s" % (what, path, e))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build a timeline from a script and word times.")
    ap.add_argument("script")
    ap.add_argument("words")
    ap.add_argument("out")
    ap.add_argument("--hold", type=float, default=0.25)
    ap.add_argument("--lead-frames", type=int, default=1)
    ap.add_argument("--end-lead", type=float, default=None,
                    help="seconds before the last scene's first word at which the end picture arrives")
    ap.add_argument("--spec", help="format.json: fps from meta.canvas.fps, canvas written to the timeline")
    ap.add_argument("--fps", type=float, default=None, help="frame rate (default: spec fps, else 30)")
    ap.add_argument("--from", dest="t0", type=float, default=None, help="excerpt start, seconds")
    ap.add_argument("--to", dest="t1", type=float, default=None, help="excerpt end, seconds")
    a = ap.parse_args(argv)
    try:
        canvas, fps = None, None
        if a.spec:
            spec = _load(a.spec, "spec")
            canvas = (spec.get("meta") or {}).get("canvas")
            if not isinstance(canvas, dict) or "fps" not in canvas:
                raise TimelineError("spec has no meta.canvas.fps")
            fps = canvas["fps"]
        if a.fps is not None:
            fps = a.fps
        if fps is None:
            fps = 30
        if fps <= 0:
            raise TimelineError("fps must be positive")
        if float(fps) == int(fps):
            fps = int(fps)
        script = _load(a.script, "script")
        wd = _load(a.words, "words")
        ws = wd["words"] if isinstance(wd, dict) else wd
        if a.t0 is not None or a.t1 is not None:
            ws = excerpt(ws, a.t0 or 0.0, a.t1)
        tl = build(script, ws, fps=fps, hold=a.hold, lead_frames=a.lead_frames, end_lead=a.end_lead, canvas=canvas)
    except TimelineError as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    except (KeyError, TypeError, IndexError) as e:
        sys.stderr.write("error: malformed script or words (%s: %s)\n" % (type(e).__name__, e))
        return 2
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(tl, f, ensure_ascii=False, indent=1)
    caps, scenes, duration, last_end = tl["caps"], tl["scenes"], tl["duration"], tl["lastWordEnd"]
    holds = [b["t"] - c["t"] for c, b in zip(caps, caps[1:])] + [duration - caps[-1]["t"]]
    bad = [(c["text"], round(h, 2)) for c, h in zip(caps, holds) if h < max(0.3, len(re.sub(r"[{} ]", "", c["text"])) / 12)]
    hs = sorted(holds)
    print(f"{len(caps)} chunks, median hold {hs[len(hs) // 2]:.2f}s, min {hs[0]:.2f}s, too short: {bad}")
    for s in scenes:
        print(f'{s["start"]:6.2f}-{s["end"]:6.2f} ({s["end"] - s["start"]:4.2f}s) {s.get("ev", ""):8s} {s["caption"]}')
    print(f"duration {duration}s, last word ends {last_end:.2f}s, hold {duration - last_end:.2f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
