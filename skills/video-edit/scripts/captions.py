#!/usr/bin/env python3
"""captions — 낱말 시각으로 자막 묶음을 짜고, 읽기 규칙을 검사하고, ASS 자막으로 굽는 도구.

필요한 것: Python 3.8+ (표준 라이브러리만). 굽기에는 libass 가 든 ffmpeg.

  plan    낱말 시각 JSON → 자막 표(묶음, 줄, 프레임 단위 시각)
  check   자막 표(또는 [{text,start,end}] 목록, 타임라인)의 읽기 규칙 검사
  ass     자막 표 + 스타일 JSON → 낱말마다 등장 모션이 있는 .ass 자막

자막 표는 어떤 렌더 방식(HTML, Remotion, ffmpeg…)에서도 그대로 읽어 쓸 수 있다.
옵션은  captions.py <명령> -h  로 본다.
"""
import argparse
import difflib
import json
import math
import os
import re
import shlex
import sys

PUNCT_END = ".?!…。？！"
# 혼자 화면에 남으면 뜻이 안 통하는 조사·어미·보조 표현
ORPHANS = set("""은 는 이 가 을 를 에 에서 의 로 으로 와 과 도 만 까지 부터 보다 처럼 에게 한테 께 께서 라고 이라고 고
입니다 합니다 했습니다 됩니다 있습니다 없습니다 것입니다 겁니다 이다 였다 했다 한다 된다 있다 없다
예요 이에요 거예요 해요 했어요 돼요 죠 요 인데요 는데요 거든요 니다 습니다""".split())

DEFAULT_STYLE = {
    "play_res": [1080, 1920],
    "font": "Noto Sans CJK KR", "bold": True, "font_size": 84,
    "color": "#FFFFFF", "outline_color": "#000000", "outline": 7, "shadow": 0,
    "blur": 0, "outline_alpha": 1.0,        # blur: 외곽선을 번지게 하는 정도(0 = 또렷). outline_alpha: 외곽선 불투명도(0~1)
    "align": "center", "x": 540, "y": 1290, "anchor": "bottom",
    "emphasis": {"color": "#FFD23F", "scale": 1.0, "font": None, "box": None},
    "box": None,
    "mode": "stack",
    "enter": {"frames": 4, "ease": "power2.out", "scale_from": 0.85, "overshoot": 0.0,
              "dy": 0, "dx": 0, "fade_frames": 2, "blur_from": 0},
    "highlight": {"color": "#FFD23F"},
}

GROUP_DEFAULTS = {"max_chars_per_line": 12, "max_lines": 2, "max_words": 5, "gap_break": 0.35,
                  "lead_frames": 0, "min_hold": 0.3, "reading_cps": 12.0, "tail": 0.25}


def die(msg):
    print("오류: " + msg, file=sys.stderr)
    sys.exit(2)


def nchars(s):
    return len(re.sub(r"[\s{}<>/\\.,?!…·\"'“”‘’()\[\]~\-—:;]", "", re.sub(r"<[^>]+>", "", s)))


def clean(s):
    return re.sub(r"\s+", " ", re.sub(r"<br\s*/?>", " ", s).replace("{", "").replace("}", "")).strip()


# ───────────────────────── 입력 읽기 ─────────────────────────

def load_words(path):
    """[{word|text, start, end}] · {"words":[..]} · {"segments":[{"words":[..]}]} 를 받는다."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    raw = []
    if isinstance(data, dict) and isinstance(data.get("segments"), list):
        for seg in data["segments"]:
            raw += seg.get("words") or []
    elif isinstance(data, dict) and isinstance(data.get("words"), list):
        raw = data["words"]
    elif isinstance(data, list):
        raw = data
    words = []
    for it in raw:
        if not isinstance(it, dict):
            continue
        text = it.get("word", it.get("text"))
        st = it.get("start", it.get("t"))
        if text is None or st is None:
            continue
        en = it.get("end", None)
        words.append({"raw": str(text), "start": float(st), "end": float(en) if en is not None else None})
    if not words:
        die("낱말 시각을 읽지 못했다. [{\"word\":..,\"start\":..,\"end\":..}] 꼴이어야 한다.")
    # 앞에 빈칸이 붙는 토큰 방식(Whisper)이면, 빈칸 없이 이어지는 토큰은 앞 낱말에 붙인다.
    spaced = sum(1 for w in words[1:] if w["raw"].startswith(" ")) / max(1, len(words) - 1)
    out = []
    for i, w in enumerate(words):
        t = w["raw"].strip()
        if not t:
            continue
        if spaced >= 0.6 and i > 0 and out and not w["raw"].startswith(" "):
            out[-1]["w"] += t
            if w["end"] is not None:
                out[-1]["end"] = w["end"]
            continue
        out.append({"w": t, "start": w["start"], "end": w["end"]})
    for i, w in enumerate(out):
        if w["end"] is None:
            w["end"] = out[i + 1]["start"] if i + 1 < len(out) else w["start"] + 0.3
    return out


def load_table(path, fps_arg=None):
    """자막 표, 단순 목록, 장면 타임라인을 같은 꼴로 읽는다. fps_arg: 명령줄에서 준 fps(표에 fps 가 없을 때 쓴다)."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    fps = float(fps_arg) if fps_arg else 30.0
    if isinstance(data, dict):
        if data.get("fps"):
            if fps_arg and abs(float(data["fps"]) - float(fps_arg)) > 0.01 and isinstance(data.get("groups"), list):
                die(f"이 자막 표는 {data['fps']}fps 로 만들어졌다(프레임 번호가 그 기준이다). "
                    f"{fps_arg}fps 로 쓰려면 plan 을 --fps {fps_arg} 로 다시 돌린다.")
            fps = float(data["fps"]) if isinstance(data.get("groups"), list) or not fps_arg else fps
        if isinstance(data.get("groups"), list):
            return data, fps
        items = data.get("captions") or data.get("scenes") or data.get("events") or []
    else:
        items = data
    groups = []
    for it in items:
        if not isinstance(it, dict):
            continue
        text = it.get("text", it.get("caption"))
        st, en = it.get("start"), it.get("end")
        if text is None or st is None or en is None or not str(text).strip():
            continue
        raw = str(text)
        lines = [clean(x) for x in re.split(r"<br\s*/?>|\n", raw) if clean(x)]
        groups.append({"i": len(groups) + 1, "start": float(st), "end": float(en),
                       "start_frame": int(round(float(st) * fps)), "end_frame": int(round(float(en) * fps)),
                       "text": clean(raw), "lines": [ln.split(" ") for ln in lines], "chars": nchars(raw),
                       "emphasis": re.findall(r"\{([^}]+)\}", raw)})
    if not groups:
        die("자막을 읽지 못했다. groups / captions / scenes 가운데 하나에 text(또는 caption), start, end 가 있어야 한다.")
    return {"fps": fps, "groups": groups}, fps


# ───────────────────────── plan ─────────────────────────

def split_lines(words, max_line):
    total = sum(len(w) for w in words) + len(words) - 1
    if total <= max_line or len(words) == 1:
        return [list(words)]
    best, best_cost = 1, None
    for k in range(1, len(words)):
        a = sum(len(w) for w in words[:k]) + k - 1
        b = sum(len(w) for w in words[k:]) + len(words) - k - 1
        cost = abs(a - b) + (100 if a > max_line or b > max_line else 0)
        if best_cost is None or cost < best_cost:
            best, best_cost = k, cost
    return [list(words[:best]), list(words[best:])]


NUMERAL = re.compile(r"^(열|스물|스무|서른|마흔|쉰|예순|일흔|여든|아흔)?(한|두|세|네|다섯|여섯|일곱|여덟|아홉|하나|둘|셋|넷)?$")
DETERMINERS = set("이 그 저 전 딱 약 총 첫 매 각 더 단 몇 온 새 옛 현 한 두 세 네 백 천 만 억".split())
CONNECT = re.compile(r"(지만|는데|은데|니까|라서|아서|어서|으며|다가|려고|도록|면서|고|며|면|서)$")
PARTICLE = re.compile(r"(에서|에게|으로|까지|부터|은|는|이|가|을|를|에|로|도|만|와|과)$")


def break_score(word):
    """이 낱말 '뒤'에서 화면을 끊기 좋은 정도. 뜻 덩어리가 끝나는 자리가 높다."""
    bare = re.sub(r"[^\w]", "", word)
    if word[-1:] in ",，、:;":
        return 3.0
    if bare.isdigit() or bare in DETERMINERS or (bare and NUMERAL.match(bare)):
        return -3.0                      # 수·꾸미는 말 뒤에서 끊으면 뒷말과 갈라진다
    if bare.endswith("의"):
        return -2.0
    if CONNECT.search(bare):
        return 2.0
    if PARTICLE.search(bare):
        return 1.0
    return 0.0


def parse_groups_file(path):
    """한 줄 = 한 화면. 줄 안의 ' / ' 는 줄바꿈, {…} 는 강조, '@3.4-6.2 ' 로 시작하면 시각을 직접 준다."""
    screens = []
    with open(path, encoding="utf-8") as f:
        for lineno, raw in enumerate(f, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            span = None
            m = re.match(r"^@([\d.]+)\s*-\s*([\d.]+)\s+(.*)$", line)
            if m:
                span, line = (float(m.group(1)), float(m.group(2))), m.group(3)
            elif line.startswith("@"):
                die(f"화면 나눔 파일 {lineno}번째 줄: '@' 로 시작하는 줄은 '@시작초-끝초 글' 꼴이어야 한다. 예: @3.47-6.30 진 뒤로 {{55경기}} 내리 승리")
            line = re.sub(r"\s+#\s*[\d.]+\s*-\s*[\d.]+\s*초?\s*$", "", line)   # 초안이 줄 끝에 적어 둔 '# 시작-끝초'(참고용)는 버린다
            line = re.sub(r"\{\s+", "{", line)          # '{ 코트에서 }' 처럼 괄호 안쪽에 빈칸을 넣어도 같은 뜻으로 읽는다
            line = re.sub(r"\s+\}", "}", line)
            toks, li, depth = [], 0, False
            for piece in re.split(r"(\s+/\s+|\s+)", line):
                if not piece or piece.isspace() and "/" not in piece:
                    continue
                if piece.strip() == "/":
                    li += 1
                    continue
                # 낱말 안의 강조 범위를 글자 위치로 바꾼다.
                text, spans, start = "", [], None
                for ch in piece:
                    if ch == "{":
                        depth, start = True, len(text)
                    elif ch == "}":
                        if start is not None:
                            spans.append([start, len(text)])
                        depth, start = False, None
                    else:
                        text += ch
                if depth and start is not None:        # 여는 괄호만 있고 다음 낱말에서 닫힌다
                    spans.append([start, len(text)])
                elif depth and start is None and text:  # 앞 낱말에서 열린 강조가 이어진다
                    spans.append([0, len(text)])
                take = 1
                mm = re.search(r"<(\d+)>$", text)       # '55경기<2>' = 원래 낱말 2개를 이 한 토막으로 쓴다
                if mm:
                    take = max(1, int(mm.group(1)))
                    text = text[:mm.start()]
                    spans = [[a_, min(b_, len(text))] for a_, b_ in spans if a_ < len(text)]
                if text:
                    toks.append({"w": text, "line": li, "spans": spans, "take": take})
            # '{딱 한 명}' 처럼 여러 낱말에 걸친 강조: 여는 낱말부터 닫는 낱말까지 채운다
            opened = False
            for piece, tok in zip([x for x in re.split(r"\s+", line) if x and x != "/"], toks):
                if opened and "}" not in piece and "{" not in piece:
                    tok["spans"] = [[0, len(tok["w"])]]
                if opened and "}" in piece and "{" not in piece:
                    tok["spans"] = [[0, piece.index("}")]]
                if "{" in piece:
                    opened = "}" not in piece[piece.index("{"):]
                elif "}" in piece:
                    opened = False
            if toks:
                screens.append({"span": span, "toks": toks, "lineno": lineno})
    return screens


def do_plan(words, o, emphasis=None, screens=None):
    fps = o["fps"]
    cap = o["max_chars_per_line"] * o["max_lines"]

    def glen(ws):
        return sum(len(w["w"]) for w in ws) + max(0, len(ws) - 1)

    notes = []
    if screens:
        # 사람이(또는 모델이) 뜻 단위로 나눈 화면을 낱말 시각에 차례대로 맞춘다.
        # '@시작-끝' 줄(요약 자막)은 그 시간대의 낱말을 대신한다: 낱말의 가운데 시각이 그 구간 안이면 그 줄이 맡는다.
        fixed_sc = sorted([sc for sc in screens if sc["span"] is not None], key=lambda sc: sc["span"][0])
        for sc in fixed_sc:
            if sc["span"][1] <= sc["span"][0]:
                die(f"화면 나눔 파일 {sc['lineno']}번째 줄: '@시작-끝' 의 끝이 시작보다 뒤여야 한다.")
        for a_, b_ in zip(fixed_sc, fixed_sc[1:]):
            if b_["span"][0] < a_["span"][1] - 1e-6:
                die(f"화면 나눔 파일 {a_['lineno']}번째 줄과 {b_['lineno']}번째 줄의 '@시작-끝' 시간이 겹친다.")
        covered = [None] * len(words)
        for sc in fixed_sc:
            for wi, w_ in enumerate(words):
                mid = (w_["start"] + w_["end"]) / 2
                if sc["span"][0] - 1e-6 <= mid < sc["span"][1]:
                    covered[wi] = sc["lineno"]
        free = [wi for wi in range(len(words)) if covered[wi] is None]
        toks = [(sc, tok) for sc in screens if sc["span"] is None for tok in sc["toks"]]
        need = sum(tok.get("take", 1) for _, tok in toks)
        # 글자가 같은 낱말끼리 맞춰 보고, 낱말 수가 달라지는 곳을 찾는다. 전체 수가 같아도 한 줄에서 낱말이 빠지고
        # 다른 줄에서 늘면 그 사이 자막이 한 낱말씩 밀린다(차례대로 배정하기 때문이다). 그래서 수가 맞아도 대조한다.
        bare = lambda t: re.sub(r"\W", "", t)
        A = [bare(tok["w"]) for _, tok in toks]
        B = [bare(words[wi]["w"]) for wi in free]

        def say(i1, i2, j1, j2):
            cons = sum(toks[q][1].get("take", 1) for q in range(i1, i2))
            ln = toks[min(i1, len(toks) - 1)][0]["lineno"] if toks else 0
            left = " ".join(toks[q][1]["w"] + (f"<{toks[q][1]['take']}>" if toks[q][1].get("take", 1) > 1 else "")
                            for q in range(i1, min(i2, i1 + 6))) or "(없음)"
            right = " ".join(words[free[q]]["w"] for q in range(j1, min(j2, j1 + 6))) or "(없음)"
            at = words[free[j1]]["start"] if j1 < len(free) else words[-1]["end"]
            return (f"화면 나눔 파일 {ln}번째 줄 근처: 화면 쪽 「{left}」(낱말 {cons}개로 셈) ↔ "
                    f"낱말 시각 쪽 「{right}」({j2 - j1}개, {at:.2f}초)")

        wheres = []
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, A, B, autojunk=False).get_opcodes():
            if tag == "equal":                   # 글자가 같은 낱말끼리 맞은 구간: <개수>가 붙은 토막이 있으면 거기서 어긋난다
                for d_ in range(i2 - i1):
                    if toks[i1 + d_][1].get("take", 1) != 1:
                        wheres.append(say(i1 + d_, i1 + d_ + 1, j1 + d_, j1 + d_ + 1))
            elif sum(toks[q][1].get("take", 1) for q in range(i1, i2)) != j2 - j1:
                wheres.append(say(i1, i2, j1, j2))
        n_cov = len(words) - len(free)
        if need != len(free):
            where = wheres[0] if wheres else None
            die(f"화면 나눔 파일의 낱말 수({need})와 낱말 시각의 낱말 수({len(free)})가 다르다. "
                + (f"처음 어긋난 곳 — {where}. " if where else "")
                + (f"'@시작-끝' 줄이 맡은 시간대의 낱말 {n_cov}개는 셈에서 뺐다(그 낱말들은 화면 나눔 파일에 따로 쓰지 않는다). " if n_cov else "")
                + ("'@' 줄과 그 시간대의 말을 그대로 옮긴 줄이 함께 있는 것으로 보인다. 둘 가운데 하나만 남긴다. " if n_cov and need - len(free) == n_cov else "")
                + "말을 그대로 옮기는 화면은 낱말 수를 맞춘다. 낱말 여러 개를 한 토막으로 쓰려면 뒤에 <개수>를 붙인다"
                  "(예: 쉰다섯 경기를 → 55경기를<2>). 요약 자막은 줄 앞에 '@시작-끝 '을 붙이고, 그 시간대의 낱말은 지운다.")
        if wheres and not o.get("trust_order"):
            die(f"화면 나눔 파일의 낱말 수는 낱말 시각과 같지만({need}개) 중간에서 어긋난다. 한 곳에서 낱말이 빠지고 다른 곳에서 늘어난 것으로 보인다. "
                "이대로 만들면 그 사이의 자막이 한 낱말씩 밀려서 뜬다. 어긋난 곳 — " + " / ".join(wheres[:3])
                + (f" 외 {len(wheres) - 3}곳" if len(wheres) > 3 else "")
                + ". 그 줄들의 낱말 수를 낱말 시각과 맞춘다(여러 낱말을 한 토막으로 쓴 곳은 <개수>). "
                  "글자를 많이 고쳐 써서 대조가 틀린 것이면 --trust-order 로 차례대로 배정하게 한다.")
        for sc in fixed_sc:
            extra_n = [tok["w"] for tok in sc["toks"] if tok.get("take", 1) != 1]
            if extra_n:
                notes.append(f"{sc['span'][0]:.2f}~{sc['span'][1]:.2f}초: '@' 줄의 <개수>는 쓰이지 않는다(시각을 직접 준 줄이라 낱말 수를 세지 않는다): "
                             + " ".join(extra_n))
        groups, k = [], 0
        for sc in screens:
            g = []
            if sc["span"] is not None:
                for tok in sc["toks"]:
                    g.append({"w": tok["w"], "start": sc["span"][0], "end": sc["span"][1], "line": tok["line"],
                              "spans": tok["spans"], "fixed": True})
                took = [words[wi]["w"] for wi in range(len(words)) if covered[wi] == sc["lineno"]]
                if took:
                    notes.append(f"{sc['span'][0]:.2f}~{sc['span'][1]:.2f}초: 요약 자막이 낱말 {len(took)}개(「{' '.join(took)[:40]}」)를 대신한다")
            else:
                for tok in sc["toks"]:
                    take = tok.get("take", 1)
                    idxs = free[k:k + take]
                    src, src_last = words[idxs[0]], words[idxs[-1]]
                    src_text = " ".join(words[q]["w"] for q in idxs)
                    if re.sub(r"\W", "", tok["w"]) != re.sub(r"\W", "", src_text):
                        notes.append(f"{src['start']:.2f}초: 정렬 결과 「{src_text}」 → 화면 「{tok['w']}」")
                    g.append({"w": tok["w"], "start": src["start"], "end": src_last["end"], "line": tok["line"],
                              "spans": tok["spans"]})
                    k += take
            groups.append(g)
        groups.sort(key=lambda g: g[0]["start"])
    else:
        groups, cur = [], []
        for w in words:
            w = dict(w)
            if cur:
                prev = cur[-1]
                if w["start"] - prev["end"] >= o["gap_break"] or prev["w"][-1:] in PUNCT_END:
                    groups.append(cur)
                    cur = []
                elif glen(cur) + 1 + len(w["w"]) > cap or len(cur) >= o["max_words"]:
                    # 넘치면 뒤쪽 몇 자리 가운데 뜻이 끝나는 곳에서 끊고, 남은 말은 다음 화면으로 넘긴다.
                    best, best_sc = len(cur), None
                    for k in range(max(1, len(cur) - 3), len(cur) + 1):
                        sc_ = break_score(cur[k - 1]["w"]) + 0.1 * k
                        if best_sc is None or sc_ > best_sc:
                            best, best_sc = k, sc_
                    groups.append(cur[:best])
                    cur = cur[best:]
            cur.append(w)
        if cur:
            groups.append(cur)
        # 조사·어미만 남는 묶음, 한 낱말짜리 짧은 묶음은 앞 화면에 붙인다(어절 안은 자르지 않는다).
        merged = []
        for g in groups:
            bare = re.sub(r"\W", "", g[0]["w"])
            lone = len(g) == 1 and (len(bare) <= 2 or bare in ORPHANS)
            if lone and merged and g[0]["start"] - merged[-1][-1]["end"] < o["gap_break"] \
                    and glen(merged[-1]) + 1 + len(g[0]["w"]) <= cap + (3 if o["max_lines"] > 1 else 1) \
                    and merged[-1][-1]["w"][-1:] not in PUNCT_END:
                merged[-1] = merged[-1] + g
            else:
                merged.append(g)
        groups = merged

    emph = [e.strip() for e in (emphasis or []) if e.strip()]
    table = []
    sfs = [max(0, int(round(g[0]["start"] * fps)) - (0 if g[0].get("fixed") else o["lead_frames"])) for g in groups]
    for gi in range(1, len(groups)):                 # 시각을 직접 준 화면(@)이 끝나기 전에는 다음 화면이 뜨지 않는다
        if groups[gi - 1][0].get("fixed"):
            sfs[gi] = max(sfs[gi], int(round(groups[gi - 1][-1]["end"] * fps)))
    for gi, g in enumerate(groups):
        fixed = bool(g[0].get("fixed"))
        sf = sfs[gi]
        nxt = groups[gi + 1][0]["start"] if gi + 1 < len(groups) else None
        last_end = g[-1]["end"]
        if fixed:
            ef = int(round(last_end * fps))
        elif nxt is not None and nxt - last_end < 0.6:
            ef = max(0, int(round(nxt * fps)) - o["lead_frames"])
        else:
            ef = int(round((last_end + o["tail"]) * fps))
        if gi + 1 < len(groups) and not fixed:
            ef = min(ef, sfs[gi + 1])                # 다음 화면이 뜰 때는 비켜 준다
        ef = max(ef, sf + 1)
        if screens:
            n_lines = max(w["line"] for w in g) + 1
            lines = [[w["w"] for w in g if w["line"] == li] for li in range(n_lines)]
            lines = [ln for ln in lines if ln]
        else:
            lines = [[w["w"] for w in g]] if o["max_lines"] <= 1 else split_lines([w["w"] for w in g], o["max_chars_per_line"])
            # 줄바꿈도 뜻이 끝나는 자리를 고른다(길이 균형과 함께).
            if len(lines) == 2 and len(g) > 2:
                best, best_sc = len(lines[0]), None
                for k in range(1, len(g)):
                    a_len, b_len = glen(g[:k]), glen(g[k:])
                    if a_len > o["max_chars_per_line"] + 1 or b_len > o["max_chars_per_line"] + 1:
                        continue
                    sc_ = break_score(g[k - 1]["w"]) - abs(a_len - b_len) * 0.35
                    if best_sc is None or sc_ > best_sc:
                        best, best_sc = k, sc_
                lines = [[w["w"] for w in g[:best]], [w["w"] for w in g[best:]]]
        text = " ".join(w["w"] for w in g)
        wrows, line_no, used = [], 0, 0
        for w in g:
            if used >= len(lines[line_no]) and line_no + 1 < len(lines):
                line_no, used = line_no + 1, 0
            used += 1
            wf = sf if fixed else max(sf, int(round(w["start"] * fps)) - o["lead_frames"])
            spans = [list(x) for x in (w.get("spans") or [])]
            for e in emph:
                if " " not in e and e in w["w"]:
                    spans.append([w["w"].index(e), w["w"].index(e) + len(e)])
            wrows.append({"w": w["w"], "start": round(w["start"], 3), "end": round(w["end"], 3), "frame": wf,
                          "line": line_no, "spans": spans})
        for e in emph:                       # 여러 낱말로 된 강조 구절("딱 한 명")
            if " " in e and e in text:
                parts = e.split(" ")
                for k in range(len(wrows) - len(parts) + 1):
                    if all(parts[j] in wrows[k + j]["w"] for j in range(len(parts))):
                        for j in range(len(parts)):
                            i0 = wrows[k + j]["w"].index(parts[j])
                            wrows[k + j]["spans"].append([i0, i0 + len(parts[j])])
        for wr in wrows:
            wr["emph"] = bool(wr["spans"])
        table.append({"i": gi + 1, "start": round(sf / fps, 3), "end": round(ef / fps, 3), "start_frame": sf,
                      "end_frame": ef, "text": text, "lines": lines, "chars": nchars(text), "words": wrows})
        if fixed:
            table[-1]["summary"] = True          # '@시작-끝' 줄: 낱말 시각을 따르지 않고 한 번에 떠서 그대로 있다
    return {"fps": fps, "settings": {k: o[k] for k in GROUP_DEFAULTS}, "groups": table, "notes": notes}


def groups_text(table):
    out = ["# 한 줄 = 한 화면.  ' / ' = 줄바꿈,  {…} = 강조.  낱말 수는 바꾸지 않는다(틀린 글자는 고쳐도 된다).",
           "# 낱말 여러 개를 한 토막으로 쓰려면 뒤에 <개수>:  쉰다섯 경기를 → 55경기를<2>   (풀어 쓴 숫자를 아라비아 숫자로 바꿀 때)",
           "# 말을 그대로 옮기지 않는 요약 자막은 줄 앞에 '@시작초-끝초 ' 를 붙인다.  예: @3.47-6.30 진 뒤로 {55경기} 내리 승리",
           "#   그 시간대에 말한 낱말은 그 줄이 대신한다(이 파일에서 지운다). 시간대가 서로 겹치면 안 된다.",
           "# 줄 끝의 '# 시작-끝초' 는 그 화면의 말이 나오는 시간이다(참고용. 지워도 되고 남겨도 된다). '@' 줄의 시각을 정할 때 본다."]
    for g in table["groups"]:
        lines = []
        for li in range(len(g["lines"])):
            ws = []
            for w in [x for x in g["words"] if x["line"] == li]:
                t = w["w"]
                for a_, b_ in sorted(w.get("spans") or [], reverse=True):
                    t = t[:a_] + "{" + t[a_:b_] + "}" + t[b_:]
                ws.append(t)
            lines.append(" ".join(ws))
        ws_ = g.get("words") or []
        span = f"    # {ws_[0]['start']:.2f}-{ws_[-1]['end']:.2f}초" if ws_ and "start" in ws_[0] and not g.get("summary") else ""
        out.append((f"@{g['start']:.2f}-{g['end']:.2f} " if g.get("summary") else "") + " / ".join(lines) + span)
    return "\n".join(out) + "\n"


def cmd_plan(a):
    o = dict(GROUP_DEFAULTS)
    o["fps"] = a.fps
    for k in GROUP_DEFAULTS:
        v = getattr(a, k, None)
        if v is not None:
            o[k] = v
    emph = [x for x in (a.emphasis or "").split(",") if x.strip()]
    if a.emphasis_file:
        with open(a.emphasis_file, encoding="utf-8") as f:
            emph += [ln.strip() for ln in f if ln.strip()]
    words = load_words(a.words)
    screens = parse_groups_file(a.screens) if a.screens else None
    o["trust_order"] = bool(getattr(a, "trust_order", False))
    table = do_plan(words, o, emph, screens)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(table, f, ensure_ascii=False, indent=1)
    if not a.screens:
        draft = os.path.splitext(a.out)[0] + ".screens.txt"
        with open(draft, "w", encoding="utf-8") as f:
            f.write(groups_text(table))
        print(f"화면 나눔 초안: {draft}  (뜻 단위로 고친 뒤 --screens 로 다시 돌린다)")
    notes_ = table.get("notes", [])
    for n_ in notes_[:40]:
        print("  글자 고침  " + n_)
    if len(notes_) > 40:
        print(f"  … 글자 고침 {len(notes_)}곳 가운데 40곳만 보였다. 전부는 자막 표의 notes 에 있다.")
    dur = words[-1]["end"] - words[0]["start"]
    print(f"{a.out}  낱말 {len(words)}개 → 묶음 {len(table['groups'])}개 "
          f"(말 속도 {sum(nchars(w['w']) for w in words)/max(dur,0.1):.1f}자/초, {len(words)/max(dur,0.1):.2f}낱말/초)")
    report = do_check(table, a.fps, o["reading_cps"], o["min_hold"], o["max_chars_per_line"], o["max_lines"])
    print_check(report, brief=True)


# ───────────────────────── check ─────────────────────────

def _b_nikka(s):
    """'합니까·입니까'처럼 ㅂ 받침 뒤의 '니까'만 문장 끝으로 본다('그러니까'는 아니다)."""
    m = re.search(r"(.)니까$", s)
    return bool(m and "가" <= m.group(1) <= "힣" and (ord(m.group(1)) - 0xAC00) % 28 == 17)


STRONG_END = re.compile(r"(니다|어요|아요|에요|예요|해요|네요|군요|까요|세요|지요|이죠|하죠|겠죠|었죠|았죠|였죠|했죠|"
                        r"었다|았다|였다|했다|한다|된다|이다|있다|없다|겠다|는다)$")


def ending_class(sentence):
    s = re.sub(r"[\s\"'”’)\]]+$", "", sentence)
    s = re.sub(r"[.?!…]+$", "", s)
    if re.search(r"(니다|십시오|시오)$", s) or _b_nikka(s):
        return "합쇼체"
    if re.search(r"(요|죠)$", s):
        return "해요체"
    if re.search(r"(다|라|냐|자)$", s):
        return "해라체"
    if re.search(r"(음|함|임|됨|듯)$", s):
        return "음슴체"
    if re.search(r"(어|아|야|지|네|대|래|걸|까|군|데)$", s):
        return "반말"
    return "기타"


def do_check(table, fps, cps, min_hold, max_line, max_lines, mode="stack"):
    issues, rows = [], []
    groups = table["groups"]
    for g in groups:
        hold = (g["end_frame"] - g["start_frame"]) / fps if "end_frame" in g and "start_frame" in g else g["end"] - g["start"]
        chars = g.get("chars", nchars(g.get("text", "")))
        need = max(min_hold, chars / cps)
        text = g.get("text", "")
        bare = re.sub(r"\W", "", text)
        lines = [" ".join(ln) if isinstance(ln, list) else str(ln) for ln in g.get("lines", [text])]
        flags = []
        if bare in ORPHANS or (len(bare) <= 1 and bare):
            flags.append("조사·어미만 남음")
        if hold + 1e-6 < need:
            flags.append(f"유지 시간 부족({hold:.2f}초 < {need:.2f}초)")
        ws_ = g.get("words") or []
        tail = None
        if mode == "stack" and len(ws_) > 1 and "end_frame" in g and isinstance(ws_[-1].get("frame"), (int, float)):
            tail = (g["end_frame"] - ws_[-1]["frame"]) / fps        # 낱말이 쌓이는 자막: 다 뜬 뒤 남아 있는 시간
            if tail + 1e-6 < min_hold:
                flags.append(f"다 뜬 뒤 {tail:.2f}초만 남음(최소 {min_hold:g}초, 낱말이 쌓이는 방식일 때)")
        if len(lines) > max_lines:
            flags.append(f"줄 수 초과({len(lines)}줄)")
        if any(len(ln) > max_line + 2 for ln in lines):
            flags.append(f"한 줄이 길다({max(len(ln) for ln in lines)}자)")
        if len(lines) == 2:
            a, b = len(lines[0]), len(lines[1])
            if min(a, b) / max(a, b) < 0.35:
                flags.append(f"반쪽 줄({a}자/{b}자)")
        off = [name for name, v, fr in (("시작", g["start"], g["start_frame"]), ("끝", g["end"], g["end_frame"]))
               if abs(v * fps - round(v * fps)) > 0.05 or fr != round(v * fps)]
        if off:
            flags.append(f"프레임 경계에 안 맞음({'·'.join(off)})")
        rows.append({"i": g["i"], "start": g["start"], "end": g["end"], "hold": round(hold, 2), "chars": chars,
                     "tail_after_last_word": round(tail, 2) if tail is not None else None,
                     "cps": round(chars / hold, 1) if hold > 0 else None, "text": text, "flags": flags})
        for fl in flags:
            issues.append({"i": g["i"], "t": g["start"], "issue": fl, "text": text})
    # 묶음 사이가 겹치는지
    order = sorted(groups, key=lambda g: g["start_frame"])
    far_end, far_i = None, None
    for g in order:                                  # 바로 앞 묶음만이 아니라 그때까지 떠 있는 모든 묶음과 견준다
        if far_end is not None and g["start_frame"] < far_end:
            issues.append({"i": g["i"], "t": g["start"], "issue": f"앞 묶음(#{far_i})과 겹침", "text": g.get("text", "")})
        if far_end is None or g["end_frame"] > far_end:
            far_end, far_i = g["end_frame"], g["i"]
    # 문장 끝 말투
    full = " ".join(g.get("text", "") for g in groups)
    sentences = [s.strip() for s in re.split(r"(?<=[.?!…])\s+", full) if s.strip()]
    endings_note = None
    if len(sentences) <= 1:
        sentences = [g.get("text", "") for g in groups if g.get("text", "")[-1:] in PUNCT_END] or sentences
    if len(sentences) <= 1 and len(groups) > 3:
        # 문장 부호를 뺀 자막: 문장 끝처럼 생긴 화면(…니다, …요, …죠, …다)을 문장 끝으로 본다(어림이다)
        guess = [g.get("text", "") for g in groups
                 if STRONG_END.search(re.sub(r"\W+$", "", g.get("text", ""))) or _b_nikka(re.sub(r"\W+$", "", g.get("text", "")))]
        if guess:
            sentences = guess
            endings_note = ("문장 부호가 없어, 끝이 뚜렷한 종결 어미(…니다, …어요, …었다 따위)인 화면만 문장 끝으로 어림했다. "
                            "아래 말투 셈은 참고용이다.")
        else:
            endings_note = "문장 부호가 없어 말투를 가리지 못했다."
    endings = {}
    for s in sentences:
        endings.setdefault(ending_class(s), []).append(s[-14:])
    holds = sorted(r_["hold"] for r_ in rows)
    med = holds[len(holds) // 2] if holds else None
    return {"groups": len(rows), "issues": issues, "rows": rows, "endings": {k: len(v) for k, v in endings.items()},
            "ending_samples": {k: v[:3] for k, v in endings.items()},
            "hold_median": med, "hold_min": holds[0] if holds else None,
            "chars_median": sorted(r_["chars"] for r_ in rows)[len(rows) // 2] if rows else None,
            "endings_note": endings_note,
            "fps": fps, "settings": {"reading_cps": cps, "min_hold": min_hold}}


def print_check(rep, brief=False):
    print(f"자막 묶음 {rep['groups']}개, 유지 시간 중앙값 {rep['hold_median']}초(가장 짧은 것 {rep['hold_min']}초), "
          f"한 화면 글자 수 중앙값 {rep['chars_median']}자")
    kinds = {}
    for it in rep["issues"]:
        key = it["issue"].split("(")[0]
        kinds[key] = kinds.get(key, 0) + 1
    if kinds:
        print("걸린 것: " + ", ".join(f"{k} {v}곳" for k, v in kinds.items()))
        fb = "프레임 경계에 안 맞음"
        many = kinds.get(fb, 0) > max(3, rep["groups"] // 2)        # 거의 다 걸리면 한 줄로 줄인다
        if many:
            n_s = sum(1 for it in rep["issues"] if it["issue"].startswith(fb) and "시작" in it["issue"])
            n_e = sum(1 for it in rep["issues"] if it["issue"].startswith(fb) and "끝" in it["issue"])
            print(f"  프레임 경계: 시작 {n_s}곳, 끝 {n_e}곳이 1/{rep.get('fps', 30):g}초 단위가 아니다. "
                  "렌더할 때 프레임으로 반올림되는 시각이면 화면에는 문제가 없다. 시각을 프레임 번호로 저장하면 사라진다.")
        shown = [it for it in rep["issues"] if not (many and it["issue"].startswith(fb))]
        for it in shown[: (6 if brief else 200)]:
            print(f"  #{it['i']:<3} {it['t']:6.2f}초  {it['issue']}  「{it['text'][:28]}」")
    else:
        print("걸린 것 없음(조사·어미만 남은 화면, 유지 시간, 다 뜬 뒤 남는 시간, 줄 길이, 반쪽 줄, 프레임 경계, 겹침).")
    if rep.get("endings_note"):
        print("말투 검사: " + rep["endings_note"])
    if rep["endings"]:
        print("문장 끝 말투: " + ", ".join(f"{k} {v}문장" for k, v in sorted(rep["endings"].items(), key=lambda x: -x[1])))
        if len([k for k in rep["endings"] if k != "기타"]) > 1:
            print(("  참고(어림): 말투가 둘 이상 섞여 보인다. 문장 부호가 없어 틀릴 수 있으니 직접 읽어 확인한다: "
                   if rep.get("endings_note") else "  말투가 둘 이상 섞였다. 일부러 섞은 것인지 확인한다: ") +
                  "; ".join(f"{k}: …{'/…'.join(v)}" for k, v in rep["ending_samples"].items()))
    print("이 검사가 못 보는 것: 한 화면만 보고 뜻이 통하는지, 강조어가 맞는지는 사람이 읽고 판단한다.")


def cmd_check(a):
    table, fps = load_table(a.table, a.fps)
    max_line = a.max_chars_per_line or (table.get("settings") or {}).get("max_chars_per_line") or GROUP_DEFAULTS["max_chars_per_line"]
    rep = do_check(table, fps, a.reading_cps, a.min_hold, max_line, a.max_lines, a.mode)
    print_check(rep)
    if a.mode != "stack":
        print(f"참고: '{a.mode}' 방식으로 봤다(묶음이 한 번에 뜨므로 '다 뜬 뒤 남는 시간'은 검사하지 않았다).")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=1)
    if a.md:
        with open(a.md, "w", encoding="utf-8") as f:
            f.write("| # | 시작 | 유지(초) | 글자 | 자/초 | 자막 | 걸린 것 |\n| --- | --- | --- | --- | --- | --- | --- |\n")
            for r_ in rep["rows"]:
                f.write(f"| {r_['i']} | {r_['start']:.2f} | {r_['hold']} | {r_['chars']} | {r_['cps']} | {r_['text']} | {', '.join(r_['flags'])} |\n")
        print(f"자막 표: {a.md}")


# ───────────────────────── ass ─────────────────────────

def ease_fn(name):
    name = (name or "linear").strip().lower()
    m = re.match(r"back\.out(?:\(([\d.]+)\))?", name)
    if m:
        s = float(m.group(1)) if m.group(1) else 1.70158
        return lambda t: 1 + (s + 1) * (t - 1) ** 3 + s * (t - 1) ** 2
    table = {
        "linear": lambda t: t, "none": lambda t: t,
        "power1.out": lambda t: 1 - (1 - t) ** 2, "quad.out": lambda t: 1 - (1 - t) ** 2,
        "power2.out": lambda t: 1 - (1 - t) ** 3, "cubic.out": lambda t: 1 - (1 - t) ** 3,
        "power3.out": lambda t: 1 - (1 - t) ** 4, "quart.out": lambda t: 1 - (1 - t) ** 4,
        "power4.out": lambda t: 1 - (1 - t) ** 5, "quint.out": lambda t: 1 - (1 - t) ** 5,
        "expo.out": lambda t: 1 if t >= 1 else 1 - 2 ** (-10 * t),
        "sine.out": lambda t: math.sin(t * math.pi / 2),
        "power2.in": lambda t: t ** 3, "power2.inout": lambda t: 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2,
    }
    if name not in table:
        die(f"모르는 이징 이름: {name}. 쓸 수 있는 것: {', '.join(sorted(table))}, back.out(1.7)")
    return table[name]


def ass_color(hex_):
    h = hex_.lstrip("#")
    if len(h) != 6:
        die(f"색은 #RRGGBB 로 적는다: {hex_}")
    return f"&H{h[4:6]}{h[2:4]}{h[0:2]}&".upper()


def ass_time(frame, fps):
    """프레임 경계 사이 한가운데로 시각을 잡아, 1/100초 반올림에도 프레임이 밀리지 않게 한다."""
    cs = max(0, int(round((frame - 0.5) / fps * 100)))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def deep_merge(base, over):
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = deep_merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out


def ass_text(s):
    """자막 글에서 ASS 가 명령으로 읽는 글자를 무해한 글자로 바꾼다."""
    return str(s).replace("{", "(").replace("}", ")").replace("\\", "＼").replace("\n", " ").replace("\r", " ")


def do_ass(table, st, fps):
    W, H = st["play_res"]
    an = {"bottom": {"left": 1, "center": 2, "right": 3}, "middle": {"left": 4, "center": 5, "right": 6},
          "top": {"left": 7, "center": 8, "right": 9}}[st["anchor"]][st["align"]]
    em = st["emphasis"] or {}
    en = st["enter"] or {}
    ease = ease_fn(en.get("ease"))
    n_enter = max(0, int(en.get("frames", 0)))
    fade = max(1, int(en.get("fade_frames", 1)))
    base_tag = "\\rCap"
    if st.get("blur"):
        base_tag += f"\\blur{float(st['blur']):g}"            # 낱말마다 스타일을 되돌리므로 되돌린 바로 뒤에 다시 붙인다
    if st.get("outline_alpha") is not None and float(st["outline_alpha"]) < 1.0:
        base_tag += f"\\3a&H{int(round(255 * (1 - max(0.0, float(st['outline_alpha']))))):02X}&"
    st_blur = float(st.get("blur") or 0.0)
    oa = float(st["outline_alpha"]) if st.get("outline_alpha") is not None else 1.0
    box = st.get("box")
    head = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 2",
            "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "", "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
            "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
            "MarginR, MarginV, Encoding",
            f"Style: Cap,{st['font']},{st['font_size']},{ass_color(st['color'])[:-1]},&H000000FF,"
            f"{ass_color(st['outline_color'])[:-1]},&H00000000,{-1 if st.get('bold') else 0},0,0,0,100,100,"
            f"{st.get('spacing', 0)},0,1,{st['outline']},{st.get('shadow', 0)},{an},0,0,0,1"]
    if box:
        head.append(f"Style: Box,{st['font']},{st['font_size']},&H00FFFFFF,&H000000FF,{ass_color(box['color'])[:-1]},"
                    f"&H00000000,{-1 if st.get('bold') else 0},0,0,0,100,100,{st.get('spacing', 0)},0,3,"
                    f"{box.get('pad', 18)},0,{an},0,0,0,1")
    if em.get("box"):
        head.append(f"Style: EmBox,{em.get('font') or st['font']},{st['font_size']},&H00FFFFFF,&H000000FF,"
                    f"{ass_color(em['box']['color'])[:-1]},&H00000000,{-1 if st.get('bold') else 0},0,0,0,100,100,"
                    f"{st.get('spacing', 0)},0,3,{em['box'].get('pad', 10)},0,{an},0,0,0,1")
    head += ["", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    ev = []
    shown = []          # 화면에 글자가 실제로 뜨는(또는 색이 바뀌는) 시각. sync 가 읽는다

    def emit(layer, f0, f1, style, text):
        if f1 > f0:
            ev.append(f"Dialogue: {layer},{ass_time(f0, fps)},{ass_time(f1, fps)},{style},,0,0,0,,{text}")

    def emph_tags(text_layer=True):
        t = ""
        if em.get("color"):
            t += "\\c" + ass_color(em["color"])
        if em.get("scale") and em["scale"] != 1.0:
            t += f"\\fscx{em['scale']*100:.0f}\\fscy{em['scale']*100:.0f}"
        if em.get("font"):
            t += "\\fn" + em["font"]
        if em.get("box") and text_layer:
            t += "\\bord0\\shad0"          # 색 박스 안의 글자에는 외곽선을 두지 않는다(겹치면 글자가 뭉개진다)
        return t

    def word_runs(w):
        """낱말을 (글자, 강조 여부) 조각으로 나눈다."""
        text = ass_text(w["w"])
        spans = sorted(w.get("spans") or ([[0, len(text)]] if w.get("emph") else []))
        if not spans:
            return [(text, False)]
        out, cur = [], 0
        for a_, b_ in spans:
            a_, b_ = max(cur, a_), min(len(text), b_)
            if a_ > cur:
                out.append((text[cur:a_], False))
            if b_ > a_:
                out.append((text[a_:b_], True))
            cur = max(cur, b_)
        if cur < len(text):
            out.append((text[cur:], False))
        return out

    def line_text(g, visible, extra=None, reset=base_tag, scale_mul=None, only_emph=False):
        """visible: 보일 낱말 번호 모음. extra: {번호: 덧붙일 태그}. scale_mul: {번호: 등장 중 배율}"""
        out = []
        for li in range(len(g["lines"])):
            parts = []
            for idx, w in enumerate(g["words"]):
                if w["line"] != li:
                    continue
                seg = ""
                for text, is_em in word_runs(w):
                    tags = reset + (emph_tags(text_layer=(reset != "\\rEmBox")) if is_em else "")
                    if idx in visible and (is_em or not only_emph):
                        mul = (scale_mul or {}).get(idx)
                        if mul is not None:
                            base = (em.get("scale") or 1.0) if is_em else 1.0
                            tags += f"\\fscx{mul*base*100:.1f}\\fscy{mul*base*100:.1f}"
                        tags += (extra or {}).get(idx, "")
                    else:
                        tags += "\\alpha&HFF&"
                    seg += "{" + tags + "}" + text
                parts.append((idx, seg, w))
            line = ""
            for k, (idx, seg, w) in enumerate(parts):
                line += seg
                if k + 1 < len(parts):
                    nxt_idx, _, nxt_w = parts[k + 1]
                    joined = (only_emph and idx in visible and nxt_idx in visible
                              and word_runs(w)[-1][1] and word_runs(nxt_w)[0][1])
                    line += "{" + reset + ((extra or {}).get(idx, "") + "\\1a&HFF&" if joined else "\\alpha&HFF&") + "} "
            out.append(line)
        return "\\N".join(out)

    def pos(dx=0.0, dy=0.0):
        return f"{{\\an{an}\\pos({st['x'] + dx:.1f},{st['y'] + dy:.1f})\\q2}}"

    for g in table["groups"]:
        if "words" not in g:
            em_words = " ".join(g.get("emphasis", [])).split()
            g["words"] = [{"w": w, "frame": g["start_frame"], "line": li,
                           "emph": any(e and e in w for e in em_words)}
                          for li, ln in enumerate(g["lines"]) for w in ln]
        gs, ge = g["start_frame"], g["end_frame"]
        n = len(g["words"])
        if box:
            a_box = f"&H{int(round(255 * (1 - box.get('alpha', 0.7)))):02X}&"
            emit(0, gs, ge, "Box", pos() + "{\\1a&HFF&\\2a&HFF&\\4a&HFF&\\3a" + a_box + "}" +
                 "\\N".join(" ".join(ass_text(w["w"]) for w in g["words"] if w["line"] == li) for li in range(len(g["lines"]))))
        mode = st["mode"]
        if mode == "highlight":
            hl = "\\c" + ass_color((st.get("highlight") or {}).get("color", "#FFD23F"))
            if em.get("box") and any(w.get("emph") for w in g["words"]):
                # 강조 박스는 묶음이 떠 있는 동안 내내 깔아 둔다(글자 층은 박스 위에서 외곽선 없이 그려진다)
                emit(0, gs, ge, "EmBox", pos() + line_text(g, set(range(n)), {i: "\\1a&HFF&" for i in range(n)},
                                                           "\\rEmBox", None, True))
            if g.get("summary"):
                # 요약 자막(@)은 낱말 시각이 없다. 짚는 색 없이 그대로 둔다
                emit(1, gs, ge, "Cap", pos() + line_text(g, set(range(n))))
                shown.append({"frame": gs, "t": round(gs / fps, 4), "text": g.get("text") or "", "kind": "summary"})
                continue
            for i, w in enumerate(g["words"]):
                f0 = gs if i == 0 else w["frame"]
                f1 = g["words"][i + 1]["frame"] if i + 1 < n else ge
                # 강조 박스 안의 낱말에는 짚는 색을 입히지 않는다(박스 색과 같으면 글자가 사라진다). 박스가 이미 그 낱말을 짚고 있다
                in_box = bool(em.get("box")) and bool(w.get("emph"))
                emit(1, f0, f1, "Cap", pos() + line_text(g, set(range(n)), {} if in_box else {i: hl}))
                shown.append({"frame": f0, "t": round(f0 / fps, 4), "text": w["w"], "kind": "highlight"})
            continue
        # stack: 낱말마다 제 시각에 등장해 묶음이 끝날 때까지 남는다. group: 묶음이 한 번에 등장한다.
        if mode == "group":
            units = [(gs, list(range(n)))]
        else:
            units = []
            for i, w in enumerate(g["words"]):                 # 같은 프레임에 뜨는 낱말(요약 자막 등)은 한 단위로 묶는다
                f_ = max(gs, w["frame"])
                if units and units[-1][0] == f_:
                    units[-1][1].append(i)
                else:
                    units.append((f_, [i]))
        for f0, idxs in units:
            vis = set(idxs)
            shown.append({"frame": f0, "t": round(f0 / fps, 4), "kind": "summary" if g.get("summary") else mode,
                          "text": " ".join(g["words"][i]["w"] for i in idxs)})
            boxed = bool(em.get("box")) and any(g["words"][i].get("emph") for i in idxs)
            # 불투명도가 등장 움직임보다 오래 걸리면 그만큼 단계를 더 둔다(중간에 불투명도가 튀지 않게)
            steps = min(max(n_enter, fade - 1), max(0, ge - f0 - 1))
            for j in range(steps):
                q = min(1.0, j / n_enter) if n_enter else 1.0
                p = ease(q)
                sc_from = en.get("scale_from", 1.0)
                over = en.get("overshoot", 0.0)
                sc = sc_from + (1.0 - sc_from) * p
                if over and n_enter > 2:
                    # 끝값을 넘겼다가 돌아온다: 진행 70% 지점에서 가장 크다
                    sc += over * math.sin(min(1.0, q / 0.7) * math.pi / 2) * (1 - max(0.0, (q - 0.7) / 0.3))
                mul = {i: sc for i in idxs} if abs(sc - 1.0) > 1e-3 else None
                extra, extra_box = "", ""
                alpha = min(1.0, (j + 1) / fade)
                if alpha < 1.0:
                    # 글자·외곽선·그림자를 따로 준다. \\alpha 하나로 주면 스타일의 외곽선 불투명도(outline_alpha)를 덮어써서
                    # 등장 중에는 외곽선이 글자만큼 진했다가 마지막 프레임에 스타일 값으로 확 바뀐다
                    hx = lambda v: f"&H{int(round(255 * (1 - max(0.0, min(1.0, v))))):02X}&"
                    extra += f"\\1a{hx(alpha)}\\3a{hx(alpha * oa)}\\4a{hx(alpha)}"
                    extra_box += f"\\3a{hx(alpha)}\\4a{hx(alpha)}"
                if en.get("blur_from"):
                    b_ = st_blur + (float(en["blur_from"]) - st_blur) * (1 - p)     # 스타일의 번짐 값으로 가라앉는다
                    extra += f"\\blur{b_:.1f}"
                    extra_box += f"\\blur{b_:.1f}"
                at = pos(en.get("dx", 0) * (1 - p), en.get("dy", 0) * (1 - p))
                if boxed:
                    emit(0, f0 + j, f0 + j + 1, "EmBox", at + line_text(
                        g, vis, {i: extra_box + "\\1a&HFF&" for i in idxs}, "\\rEmBox", mul, True))
                emit(1, f0 + j, f0 + j + 1, "Cap", at + line_text(g, vis, {i: extra for i in idxs}, scale_mul=mul))
            if boxed:
                emit(0, f0 + steps, ge, "EmBox", pos() + line_text(g, vis, {i: "\\1a&HFF&" for i in idxs},
                                                                    "\\rEmBox", None, True))
            emit(1, f0 + steps, ge, "Cap", pos() + line_text(g, vis))
    return "\n".join(head + ev) + "\n", len(ev), shown


def ff_filter_path(path):
    """ffmpeg 필터 인자에 넣을 경로. 두 단계(옵션 값, 필터 그래프)의 특수 글자를 모두 막는다."""
    lvl = path.replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:")
    return "".join("\\" + c if c in "\\'[],;" else c for c in lvl)


def cmd_ass(a):
    table, fps = load_table(a.table, a.fps)
    st = dict(DEFAULT_STYLE)
    if a.style:
        with open(a.style, encoding="utf-8") as f:
            st = deep_merge(DEFAULT_STYLE, json.load(f))
    if a.mode:
        st["mode"] = a.mode
    if st["mode"] not in ("stack", "group", "highlight"):
        die("mode 는 stack(낱말이 쌓임) · group(묶음 통째) · highlight(말하는 낱말만 색) 가운데 하나다.")
    if st.get("fps") and abs(float(st["fps"]) - fps) > 0.01:
        die(f"스타일의 fps({st['fps']})가 자막 표의 fps({fps:g})와 다르다. 시각은 자막 표의 fps 로 만든다. 스타일에서 fps 를 뺀다.")
    text, n, shown = do_ass(table, st, fps)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(text)
    times = os.path.splitext(a.out)[0] + ".times.json"
    with open(times, "w", encoding="utf-8") as f:
        json.dump({"fps": fps, "mode": st["mode"], "events": sorted(shown, key=lambda x: x["frame"])},
                  f, ensure_ascii=False, indent=1)
    print(f"{a.out}  묶음 {len(table['groups'])}개 → 자막 이벤트 {n}개 (방식 {st['mode']}, {fps:g}fps, {st['font']} {st['font_size']}px)")
    print(f"{times}  글자가 화면에 뜨는 시각 {len(shown)}개 (싱크 검사: shorts_kit.py sync --captions 이 파일 --speech 낱말시각.json)")
    flt = "ass=filename=" + ff_filter_path(os.path.abspath(a.out))
    print("굽기:  ffmpeg -i 입력.mp4 -vf " + shlex.quote(flt) + " -c:a copy 출력.mp4")
    print("  작은 미리보기로 구울 때는 크기를 먼저 줄인다(자막은 줄인 화면에 맞춰 같이 줄어든다):  -vf "
          + shlex.quote("scale=540:960," + flt))
    print("글꼴이 컴퓨터에 없으면 다른 글꼴로 바뀐다. 한 장 뽑아 눈으로 확인한다(still).")
    if a.print_style:
        print(json.dumps(DEFAULT_STYLE, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser(prog="captions.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("plan", help="낱말 시각 → 자막 표")
    p.add_argument("words"); p.add_argument("-o", "--out", required=True); p.add_argument("--fps", type=float, default=30.0)
    p.add_argument("--emphasis", help="강조할 말(쉼표로 나눔)"); p.add_argument("--emphasis-file")
    p.add_argument("--screens", help="뜻 단위로 직접 나눈 화면 파일(한 줄 = 한 화면). plan 이 만든 초안을 고쳐서 넘긴다")
    p.add_argument("--trust-order", action="store_true",
                   help="화면 나눔 파일의 글자가 낱말 시각과 많이 달라 대조가 틀릴 때: 낱말 수만 맞으면 차례대로 배정한다")
    for k, v in GROUP_DEFAULTS.items():
        p.add_argument("--" + k.replace("_", "-"), dest=k, type=type(v), default=None, help=f"기본 {v}")
    p.set_defaults(fn=cmd_plan)

    p = sub.add_parser("check", help="읽기 규칙 검사")
    p.add_argument("table"); p.add_argument("--fps", type=float); p.add_argument("-o", "--out"); p.add_argument("--md")
    p.add_argument("--reading-cps", type=float, default=12.0); p.add_argument("--min-hold", type=float, default=0.3)
    p.add_argument("--max-chars-per-line", type=int, default=None,
                   help="한 줄 글자 수 기준(이보다 2자 넘게 길면 걸린다). 기본: 자막 표를 만들 때 쓴 값, 없으면 12")
    p.add_argument("--max-lines", type=int, default=2)
    p.add_argument("--mode", choices=["stack", "group", "highlight"], default="stack",
                   help="자막이 뜨는 방식. stack(기본)일 때만 '다 뜬 뒤 남는 시간'을 검사한다")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("ass", help="자막 표 → ASS 자막")
    p.add_argument("table"); p.add_argument("-o", "--out", required=True); p.add_argument("--style", help="스타일 JSON")
    p.add_argument("--mode", choices=["stack", "group", "highlight"])
    p.add_argument("--fps", type=float, help="자막 표에 fps 가 없을 때(단순 목록·타임라인) 쓸 값. 기본 30")
    p.add_argument("--print-style", action="store_true", help="기본 스타일 JSON을 출력(복사해서 고쳐 쓴다)")
    p.set_defaults(fn=cmd_ass)

    a = ap.parse_args()
    if not a.cmd:
        ap.print_help()
        sys.exit(0)
    try:
        a.fn(a)
    except FileNotFoundError as e:
        die(f"파일이 없다: {e.filename}")
    except IsADirectoryError as e:
        die(f"파일이 아니라 폴더다: {e.filename}")
    except PermissionError as e:
        die(f"읽거나 쓸 수 없는 경로다: {e.filename}")
    except json.JSONDecodeError as e:
        die(f"JSON 을 읽지 못했다({e}). 파일이 비었거나 형식이 깨졌다.")


if __name__ == "__main__":
    main()
