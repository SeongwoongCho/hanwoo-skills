# 타임라인: 장면 경계와 자막 묶음을 낱말 시각 하나에서 뽑는다.
#   python3 -I build_timeline.py <script.json> <words.json> <out timeline.json> [--hold 0.25] [--lead-frames 1]
# Each scene in the script carries "caps": [[n_words, "display text"], ...]; the counts must add up to the
# number of space-separated words in its "n". Words are consumed in order from words.json (align_words output,
# made with --script, so its words are the script's words).
import argparse, json, re
ap = argparse.ArgumentParser()
ap.add_argument("script"); ap.add_argument("words"); ap.add_argument("out")
ap.add_argument("--hold", type=float, default=0.25); ap.add_argument("--lead-frames", type=int, default=1)
ap.add_argument("--end-lead", type=float, default=None, help="seconds before the last scene's first word at which the end picture arrives")
a = ap.parse_args()
FPS = 30
snap = lambda t: round(t * FPS) / FPS
sc = json.load(open(a.script, encoding="utf-8"))
wd = json.load(open(a.words, encoding="utf-8")); ws = wd["words"] if isinstance(wd, dict) else wd
nw = [len(s["n"].split()) for s in sc["scenes"]]
assert sum(nw) == len(ws), f"script has {sum(nw)} words, alignment has {len(ws)}"
first = [sum(nw[:i]) for i in range(len(nw))]
for i, s in enumerate(sc["scenes"]):
    tot = sum(c[0] for c in s["caps"])
    assert tot == nw[i], f"scene {i}: caps cover {tot} words, narration has {nw[i]}: {s['n']}"
LEAD = a.lead_frames / FPS
starts = [0.0] + [round(snap(ws[first[i]]["start"]) - LEAD, 4) for i in range(1, len(nw))]
last_end = ws[-1]["end"]
duration = round(snap(last_end + a.hold), 4)
scenes, caps = [], []
for i, s in enumerate(sc["scenes"]):
    st, en = starts[i], (starts[i + 1] if i + 1 < len(starts) else duration)
    w0, w1 = first[i], first[i] + nw[i] - 1
    keep = {k: v for k, v in s.items() if k not in ("n", "caps", "facts", "pause_before", "end")}
    scenes.append({**keep, "start": st, "end": en, "speech": [ws[w0]["start"], ws[w1]["end"]], "caption": s["caps"][0][1]})
    k = w0
    for j, (n, text) in enumerate(s["caps"]):
        caps.append({"t": st if j == 0 else round(snap(ws[k]["start"]), 4), "speech": ws[k]["start"], "text": text, "scene": i,
                     "words": " ".join(w["word"] for w in ws[k:k + n])})
        k += n
tl = {"id": sc["id"], "series": sc["series"], "title": sc["title"], "stamp": sc.get("stamp", ""), "accent": sc.get("accent", "#e9b949"),
      "fps": FPS, "duration": duration, "base": sc["base"], "scenes": scenes, "caps": caps,
      "lastWordEnd": round(last_end, 4)}
if a.end_lead is not None:
    tl["endSwitch"] = round(snap(ws[first[-1]]["start"]) - a.end_lead, 4)
json.dump(tl, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
holds = [b["t"] - c["t"] for c, b in zip(caps, caps[1:])] + [duration - caps[-1]["t"]]
bad = [(c["text"], round(h, 2)) for c, h in zip(caps, holds) if h < max(0.3, len(re.sub(r"[{} ]", "", c["text"])) / 12)]
hs = sorted(holds)
print(f"{len(caps)} chunks, median hold {hs[len(hs) // 2]:.2f}s, min {hs[0]:.2f}s, too short: {bad}")
for s in scenes:
    print(f'{s["start"]:6.2f}-{s["end"]:6.2f} ({s["end"] - s["start"]:4.2f}s) {s["ev"]:8s} {s["caption"]}')
print(f"duration {duration}s, last word ends {last_end:.2f}s, hold {duration - last_end:.2f}s")
