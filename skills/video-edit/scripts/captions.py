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
import copy
import difflib
import itertools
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

# 위 두 표(DEFAULT_STYLE, GROUP_DEFAULTS)는 세로 숏폼 프로필(1080x1920, 30fps)의 스타일 기본값이다. 그 프로필의 그 캔버스에서만
# 쓰고, 다른 캔버스나 프로필로 비례 환산하지 않는다. 가로·정사각에는 박힌 스타일 기본값이 없다(레퍼런스를 재서 준다).
# 표의 프레임 수(등장 4, 페이드 2, lead_frames)는 표의 fps 기준이라, 자막 표의 fps 가 다르면 같은 길이(초)가 되게 바꿔 쓴다.
# reading_cps 는 결함 기준이다: 쓰는 값은 이웃 video-measure 의 프로필 파일(universal.reading_speed_max)에서 읽고,
# 여기의 12.0 은 도움말에 보이는 그 프로필의 값이다.
# VERTICAL_RULES 도 세로 숏폼 1080x1920 에서만 쓰는 값이다(자막 표의 settings 에는 적지 않는다: 세로 자막 표가 그대로이게).
#   join_gap: 다음 화면이 이 초 안에 시작하면 지금 화면을 다음 화면이 뜰 때까지 남긴다(plan --join-gap)
#   merge_slack: 조사·어미만 남은 한 낱말 화면을 앞 화면에 붙일 때 한 화면 글자 수를 넘어 더 허용하는 글자 수
#                (여러 줄이면 multi_line, 한 줄이면 one_line. plan --merge-slack)
#   line_slack: 한 줄이 max_chars_per_line 보다 이만큼 넘게 길면 '한 줄이 길다'(check --line-slack)
#   half_line: 두 줄의 짧은 줄 ÷ 긴 줄이 이보다 작으면 '반쪽 줄'(check --half-line)
#   line_break_slack: plan 이 줄을 뜻 자리에서 다시 나눌 때 한 줄이 max_chars_per_line 을 넘어도 되는 글자 수(옵션 없음)
# 다른 프로필·캔버스에는 이 값이 없다: 주지 않으면 plan 은 쓰지 않고(잇지 않음, 더 허용 0), check 는 반쪽 줄을 기준 없음으로 빼고
# 한 줄 길이는 준 한 줄 글자 수로 본다(여유 0: 사람이 준 한계도 기준이다). 그 글자 수를 모를 때만 한 줄 길이도 기준 없음이다.
VERTICAL_RULES = {"join_gap": 0.6, "merge_slack": {"multi_line": 3, "one_line": 1}, "line_slack": 2, "half_line": 0.35,
                  "line_break_slack": 1}
PROFILE_TABLES = {"vertical-short": {"canvas": (1080, 1920), "fps": 30.0, "style": DEFAULT_STYLE, "group": GROUP_DEFAULTS,
                                     "rules": VERTICAL_RULES}}
NOT_MEASURED = "없음(레퍼런스를 재야 한다)"
PROFILES = ("vertical-short", "landscape", "square")
STYLE_FRAME_KEYS = (("enter", "frames"), ("enter", "fade_frames"))
GROUP_FRAME_KEYS = ("lead_frames",)
NO_STYLE = "스타일 기본값이 없다(레퍼런스를 재야 한다)"
MEASURE_DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "video-measure"))
STD_KEYS = ("standard", "value", "min", "max", "target", "tolerance")


def die(msg):
    print("오류: " + msg, file=sys.stderr)
    sys.exit(2)


# ───────────────────────── 캔버스와 프로필 ─────────────────────────

def parse_canvas(text):
    m = re.match(r"^\s*(\d+)\s*[xX×]\s*(\d+)\s*$", str(text))
    if not m or int(m.group(1)) <= 0 or int(m.group(2)) <= 0:
        die(f"캔버스는 가로x세로 화소 수로 적는다(예: 1080x1920, 1920x1080): {text!r}")
    return int(m.group(1)), int(m.group(2))


def auto_profile(w, h):
    """video-measure 의 score --profile auto 와 같은 규칙: 세로로 길면 vertical-short, 가로로 길면 landscape, 같으면 square."""
    if not w or not h or w < h:
        return "vertical-short"
    return "landscape" if w > h else "square"


def resolve_profile(a, canvas):
    """(프로필 이름, 캔버스, 스타일 기본값 표)를 돌려준다. 표는 그 프로필에 박힌 기본값이 있고 캔버스가 그 표의 캔버스일 때만 있다.
    프로필: --profile, 아니면 캔버스 모양, 캔버스도 없으면 vertical-short(1080x1920)."""
    name = a.profile if getattr(a, "profile", None) not in (None, "auto") else (auto_profile(*canvas) if canvas else "vertical-short")
    tab = PROFILE_TABLES.get(name)
    if canvas is None and tab:
        canvas = tab["canvas"]
    if tab and canvas is not None and tuple(canvas) != tuple(tab["canvas"]):
        tab = None
    return name, canvas, tab


def table_frame(path):
    """자막 표(plan 의 출력)에 적힌 캔버스와 프로필. 없으면 (None, None): 그런 표는 세로 숏폼 1080x1920 이다(예전 표)."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or not isinstance(data.get("groups"), list):
        return None, None, False
    canvas, prof = data.get("canvas"), data.get("profile")
    if canvas is not None:
        if not (isinstance(canvas, list) and len(canvas) == 2
                and all(isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in canvas)):
            die(f"자막 표 {path} 의 canvas 는 [가로, 세로] 화소 수다(지금: {canvas!r}).")
        canvas = (canvas[0], canvas[1])
    if prof is not None and prof not in PROFILES:
        die(f"자막 표 {path} 의 profile 은 {', '.join(PROFILES)} 가운데 하나다(지금: {prof!r}).")
    return canvas, prof, True


def frame_from_table(a, canvas, path, what="--canvas"):
    """자막 표에 적힌 캔버스·프로필을 옵션과 맞춘다. 옵션이 표와 어긋나면 멈춘다. 옵션이 없으면 표의 값을 쓴다."""
    t_canvas, t_prof, is_plan = table_frame(path)
    given = getattr(a, "profile", None) not in (None, "auto")
    if is_plan and t_canvas is None and t_prof is None:
        # 캔버스·프로필이 적히지 않은 자막 표는 vertical-short 1080x1920 으로 만든 표다(plan 은 그 밖일 때만 적는다).
        vc = PROFILE_TABLES["vertical-short"]["canvas"]
        bad = [f"{what} {canvas[0]}x{canvas[1]}"] if what == "--canvas" and canvas is not None and tuple(canvas) != tuple(vc) else []
        bad += [f"--profile {a.profile}"] if given and a.profile != "vertical-short" else []
        if bad:
            die(f"자막 표에 canvas·profile 이 적혀 있지 않다: vertical-short {vc[0]}x{vc[1]} 로 만든 표다(plan 은 다른 캔버스·프로필일 때만 "
                f"적는다). {', '.join(bad)} 는 그와 다르다. 옵션을 빼거나, 그 캔버스·프로필로 plan 을 다시 돌린다.")
        return canvas
    if t_canvas is not None and canvas is not None and tuple(canvas) != t_canvas:
        die(f"{what}({canvas[0]}x{canvas[1]})가 자막 표에 적힌 캔버스({t_canvas[0]}x{t_canvas[1]})와 다르다. "
            "자막 표는 그 캔버스로 만들어졌다. 옵션을 빼거나, 그 캔버스로 plan 을 다시 돌린다.")
    if t_prof is not None and given and a.profile != t_prof:
        die(f"--profile {a.profile} 가 자막 표에 적힌 프로필({t_prof})과 다르다. "
            "자막 표는 그 프로필로 만들어졌다. 옵션을 빼거나, 그 프로필로 plan 을 다시 돌린다.")
    if t_prof is not None and not given:
        a.profile = t_prof
    return canvas if canvas is not None else t_canvas


def frames_at(n, fps, table_fps):
    """표의 fps 로 센 프레임 수를 같은 길이(초)의 fps 프레임 수로 바꾼다. 같은 fps 면 그대로."""
    return n if abs(float(fps) - float(table_fps)) <= 0.01 else int(round(n * float(fps) / float(table_fps)))


def die_no_style(name, canvas, missing, how):
    where = f"{name} 프로필" + (f"(캔버스 {canvas[0]}x{canvas[1]})" if canvas else "")
    note = ""
    if name in PROFILE_TABLES:
        c = PROFILE_TABLES[name]["canvas"]
        note = f" {name} 의 스타일 기본값은 {c[0]}x{c[1]} 캔버스의 값이라 다른 캔버스에 비례해 쓰지 않는다."
    die(f"{where}에는 {NO_STYLE}.{note} 빠진 값: {', '.join(missing)}. {how}")


def reading_standard(a, name):
    """읽기 속도 상한(자/초). None 이면 그 프로필(또는 기준 파일)에 기준이 없다. 반환: (값, 어디의 기준인지)."""
    if getattr(a, "reading_cps", None) is not None:
        return float(a.reading_cps), "--reading-cps"
    if getattr(a, "baseline", None):
        path, label = a.baseline, f"기준 파일 {os.path.basename(a.baseline)}"
    else:
        prof_dir = os.path.join(MEASURE_DIR, "profiles")
        if not os.path.isdir(prof_dir):
            die(f"이웃 스킬 video-measure 가 없다({MEASURE_DIR}). 읽기 속도 기준(reading_speed_max)을 그 프로필 파일에서 읽는다. "
                "video-measure 를 이 스킬과 같은 폴더에 설치한다(예: ~/.claude/skills/video-edit 옆에 ~/.claude/skills/video-measure). "
                "따로 만든 기준 파일은 --baseline 으로, 기준 값 하나는 --reading-cps 로 줄 수 있다.")
        path, label = os.path.join(prof_dir, name + ".json"), f"{name} 프로필"
        if not os.path.isfile(path):
            die(f"프로필 파일이 없다: {path}. video-measure 를 다시 설치하거나, 기준 파일을 --baseline 으로 준다.")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    universal = data.get("universal") if isinstance(data, dict) else None
    if not isinstance(universal, dict) or "reading_speed_max" not in universal:
        die(f"{path} 에 universal.reading_speed_max 가 없다. 기준이 없다는 뜻이면 {{\"standard\": null, \"why\": \"…\"}} 로 적는다.")
    x = universal["reading_speed_max"]
    if not isinstance(x, dict) or any(k in x and x[k] is None for k in STD_KEYS):
        return None, label
    v = x.get("value")
    if not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0:
        die(f"{path} 의 universal.reading_speed_max.value 는 0보다 큰 수다(지금: {v!r}).")
    return float(v), label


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


def load_table(path, fps_arg=None, fallback=30.0, no_fps=None):
    """자막 표, 단순 목록, 장면 타임라인을 같은 꼴로 읽는다. fps_arg: 명령줄에서 준 fps(표에 fps 가 없을 때 쓴다).
    fallback: 둘 다 없을 때의 fps(프로필 표의 fps). None 이면 no_fps() 를 부른다(멈추고 빠진 것을 댄다)."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    fps = float(fps_arg) if fps_arg else fallback
    if isinstance(data, dict):
        if data.get("fps"):
            if fps_arg and abs(float(data["fps"]) - float(fps_arg)) > 0.01 and isinstance(data.get("groups"), list):
                die(f"이 자막 표는 {data['fps']}fps 로 만들어졌다(프레임 번호가 그 기준이다). "
                    f"{fps_arg}fps 로 쓰려면 plan 을 --fps {fps_arg} 로 다시 돌린다.")
            fps = float(data["fps"]) if isinstance(data.get("groups"), list) or not fps_arg else fps
        if fps is None:
            no_fps()
        if isinstance(data.get("groups"), list):
            return data, fps
        items = data.get("captions") or data.get("scenes") or data.get("events") or []
    else:
        items = data
    if fps is None:
        no_fps()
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


# 아래 두 함수는 세로 숏폼 1080x1920 이 아닐 때만 쓴다(그때 --max-chars-per-line 은 넘지 않는 한계다).
def fits_lines(words, max_line, max_lines):
    """낱말들을 max_lines 줄 이하, 줄마다 max_line 자 이하로 나눌 수 있는가. 낱말 하나뿐이면 길어도 된다(자르지 않는다)."""
    if len(words) <= 1:
        return True
    n, cur = 1, -1
    for w in words:
        if len(w) > max_line:
            return False
        if cur + 1 + len(w) <= max_line:
            cur += 1 + len(w)
        else:
            n, cur = n + 1, len(w)
    return n <= max_lines


def split_within(words, max_line, max_lines):
    """한계 안에서 가장 적은 줄로, 줄 길이가 고르고 뜻이 끝나는 자리에서 나눈다. 안 되면 None."""
    for n in range(1, min(max_lines, len(words)) + 1):
        best, best_key = None, None
        for cuts in itertools.combinations(range(1, len(words)), n - 1):
            parts = [list(words[a_:b_]) for a_, b_ in zip((0,) + cuts, cuts + (len(words),))]
            lens = [sum(len(w) for w in p) + len(p) - 1 for p in parts]
            if max(lens) > max_line:
                continue
            key = (max(lens) - min(lens), -sum(break_score(words[c - 1]) for c in cuts))
            if best_key is None or key < best_key:
                best, best_key = parts, key
        if best is not None:
            return best
    return None


NUMERAL =re.compile(r"^(열|스물|스무|서른|마흔|쉰|예순|일흔|여든|아흔)?(한|두|세|네|다섯|여섯|일곱|여덟|아홉|하나|둘|셋|넷)?$")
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
    # 세로 숏폼 1080x1920 이 아니면 한 줄 글자 수는 넘지 않는 한계다: 화면이 그 한계의 줄 max_lines 개로 나뉠 때만 낱말을 더한다.
    strict = bool(o.get("strict_lines"))
    line_cap = o["max_chars_per_line"] + o.get("break_slack", 0)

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
                elif glen(cur) + 1 + len(w["w"]) > cap or len(cur) >= o["max_words"] or \
                        (strict and not fits_lines([x["w"] for x in cur + [w]], line_cap, o["max_lines"])):
                    # 넘치면 뒤쪽 몇 자리 가운데 뜻이 끝나는 곳에서 끊고, 남은 말은 다음 화면으로 넘긴다.
                    best, best_sc = len(cur), None
                    for k in range(max(1, len(cur) - 3), len(cur) + 1):
                        if strict and not fits_lines([x["w"] for x in cur[k:] + [w]], line_cap, o["max_lines"]):
                            continue                 # 넘긴 말과 새 낱말도 한 화면의 줄 한계 안에 들어야 한다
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
                    and glen(merged[-1]) + 1 + len(g[0]["w"]) <= cap + o["merge_slack"] \
                    and merged[-1][-1]["w"][-1:] not in PUNCT_END \
                    and (not strict or fits_lines([x["w"] for x in merged[-1] + g], line_cap + o["merge_slack"],
                                                  o["max_lines"])):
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
        elif nxt is not None and o["join_gap"] is not None and nxt - last_end < o["join_gap"]:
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
            if strict and o["max_lines"] > 2 and any(len(" ".join(ln)) > line_cap for ln in lines):
                ws_ = [w["w"] for w in g]                    # 두 줄로 한계 안에 못 들면 세 줄 이상으로 나눈다
                lines = (split_within(ws_, line_cap, o["max_lines"])
                         or split_within(ws_, line_cap + o["merge_slack"], o["max_lines"]) or lines)
            # 줄바꿈도 뜻이 끝나는 자리를 고른다(길이 균형과 함께).
            if len(lines) == 2 and len(g) > 2:
                best, best_sc = len(lines[0]), None
                for k in range(1, len(g)):
                    a_len, b_len = glen(g[:k]), glen(g[k:])
                    if a_len > o["max_chars_per_line"] + o["break_slack"] or b_len > o["max_chars_per_line"] + o["break_slack"]:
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
    name, canvas, tab = resolve_profile(a, parse_canvas(a.canvas) if a.canvas else None)
    fps = a.fps if a.fps is not None else (tab["fps"] if tab else None)
    o, missing = {}, ([] if fps is not None else ["--fps"])
    for k in GROUP_DEFAULTS:
        v = getattr(a, k, None)
        if v is None and k != "reading_cps":
            if tab:
                v = frames_at(tab["group"][k], fps, tab["fps"]) if k in GROUP_FRAME_KEYS else tab["group"][k]
            else:
                missing.append("--" + k.replace("_", "-"))
        o[k] = v
    if missing:
        die_no_style(name, canvas, missing, "그 영상에 맞는 값(레퍼런스에서 잰 값)을 옵션으로 준다.")
    a.fps = o["fps"] = fps
    rules = tab["rules"] if tab else {}
    o["join_gap"] = a.join_gap if a.join_gap is not None else rules.get("join_gap")
    if a.merge_slack is not None:
        o["merge_slack"] = a.merge_slack
    elif rules:
        o["merge_slack"] = rules["merge_slack"]["multi_line" if o["max_lines"] > 1 else "one_line"]
    else:
        o["merge_slack"] = 0
    o["break_slack"] = rules.get("line_break_slack", 0)
    not_applied = [] if tab else [opt for opt, v in (("--join-gap(화면 잇기 간격: 잇지 않았다)", a.join_gap),
                                                    ("--merge-slack(조사만 남은 화면을 앞 화면에 붙일 때 더 허용하는 글자 수: 0 으로 셈)",
                                                     a.merge_slack)) if v is None]
    if not tab:
        not_applied.append("줄바꿈 여유(줄을 뜻 자리에서 다시 나눌 때 한 줄 글자 수를 넘겨 허용하는 글자 수: 0 으로 셈, 옵션 없음)")
    o["reading_cps"], no_std = reading_standard(a, name)
    emph = [x for x in (a.emphasis or "").split(",") if x.strip()]
    if a.emphasis_file:
        with open(a.emphasis_file, encoding="utf-8") as f:
            emph += [ln.strip() for ln in f if ln.strip()]
    words = load_words(a.words)
    screens = parse_groups_file(a.screens) if a.screens else None
    o["trust_order"] = bool(getattr(a, "trust_order", False))
    o["strict_lines"] = not tab
    table = do_plan(words, o, emph, screens)
    for k in ("join_gap", "merge_slack"):
        if getattr(a, k) is not None:
            table["settings"][k] = getattr(a, k)
    if not tab:
        # 세로 숏폼 1080x1920 이 아닌 자막 표는 캔버스와 프로필을 적어 둔다(check·ass 가 읽는다). 모르는 캔버스는 적지 않는다.
        head = {"fps": table["fps"]}
        if canvas is not None:
            head["canvas"] = [canvas[0], canvas[1]]
        head["profile"] = name
        table = dict(head, **{k: v for k, v in table.items() if k != "fps"})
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
    if not_applied:
        where = f"{name} 프로필" + (f"(캔버스 {canvas[0]}x{canvas[1]})" if canvas else "")
        tail = " 옵션이 있는 값은 레퍼런스에서 잰 값을 주면 쓴다." if any(x.startswith("--") for x in not_applied) else ""
        print(f"적용하지 않은 값: {', '.join(not_applied)} — {where}의 값: {NOT_MEASURED}.{tail}")
    if not tab and not a.screens:
        for w in words:
            if len(w["w"]) > o["max_chars_per_line"]:
                print(f"  긴 낱말  {w['start']:.2f}초 「{w['w']}」 {len(w['w'])}자: 한 줄 글자 수({o['max_chars_per_line']}자)보다 "
                      "길다. 낱말은 자르지 않고 혼자 한 줄에 두었다(아래 검사에서 '한 줄이 길다'로 걸린다).")
    # 세로 숏폼 1080x1920 이 아니면 준 한 줄 글자 수가 기준이다(여유 0). 여유를 두려면 check --line-slack
    line_slack = rules.get("line_slack", None if rules else 0)
    report = do_check(table, a.fps, o["reading_cps"], o["min_hold"], o["max_chars_per_line"], o["max_lines"], no_std=no_std,
                      line_slack=line_slack, half_line=rules.get("half_line"), where=name,
                      line_limit_only=not rules)
    print_check(report, brief=True, from_plan=True)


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


def do_check(table, fps, cps, min_hold, max_line, max_lines, mode="stack", no_std=None,
             line_slack=None, half_line=None, where=None, note_rules=False, line_limit_only=False):
    """cps 가 None 이면 읽기 속도 기준이 없다(no_std: 어디에 없는지). 그 검사는 판정에서 빠지고 유지 시간은 min_hold 만 본다."""
    issues, rows = [], []
    groups = table["groups"]
    for g in groups:
        hold = (g["end_frame"] - g["start_frame"]) / fps if "end_frame" in g and "start_frame" in g else g["end"] - g["start"]
        chars = g.get("chars", nchars(g.get("text", "")))
        need = max(min_hold, chars / cps) if cps is not None else min_hold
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
        if line_slack is not None and any(len(ln) > max_line + line_slack for ln in lines):
            flags.append(f"한 줄이 길다({max(len(ln) for ln in lines)}자)")
        if half_line is not None and len(lines) == 2:
            a, b = len(lines[0]), len(lines[1])
            if min(a, b) / max(a, b) < half_line:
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
    rep = {"groups": len(rows), "issues": issues, "rows": rows, "endings": {k: len(v) for k, v in endings.items()},
           "ending_samples": {k: v[:3] for k, v in endings.items()},
           "hold_median": med, "hold_min": holds[0] if holds else None,
           "chars_median": sorted(r_["chars"] for r_ in rows)[len(rows) // 2] if rows else None,
           "endings_note": endings_note,
           "fps": fps, "settings": {"reading_cps": cps, "min_hold": min_hold}}
    if note_rules:
        rep["settings"].update(line_slack=line_slack, half_line=half_line)
    if line_limit_only:                              # 여유 값이 없어 한 줄 글자 수를 그대로(여유 0) 기준으로 봤다
        rep["line_limit"] = {"max_chars_per_line": max_line, "line_slack": 0, "where": f"{where} 프로필" if where else "프로필"}
    lack = {}
    if cps is None:
        lack["reading_speed_max"] = no_std or "프로필"
    for k, v in (("line_slack", line_slack), ("half_line", half_line)):
        if v is None:
            lack[k] = f"{where} 프로필" if where else "프로필"
    if lack:
        rep["no_standard"] = lack
    return rep


def print_check(rep, brief=False, from_plan=False):
    print(f"자막 묶음 {rep['groups']}개, 유지 시간 중앙값 {rep['hold_median']}초(가장 짧은 것 {rep['hold_min']}초), "
          f"한 화면 글자 수 중앙값 {rep['chars_median']}자")
    if (rep.get("no_standard") or {}).get("reading_speed_max"):
        print(f"읽기 속도: 기준 없음({rep['no_standard']['reading_speed_max']}에 reading_speed_max 기준이 없다). "
              f"글자 수 ÷ 유지 시간 검사는 판정에서 뺐고, 유지 시간은 최소 {rep['settings']['min_hold']:g}초만 봤다.")
    lack = rep.get("no_standard") or {}
    for k, item, opt, flag in (("line_slack", "한 줄 길이", "--line-slack", "한 줄이 길다"),
                               ("half_line", "반쪽 줄", "--half-line", "반쪽 줄")):
        if k in lack:
            why = (f"{lack[k]}에 값이 없음(레퍼런스를 재야 한다)). '{flag}' 검사는 판정에서 뺐다. 기준을 주려면 check {opt} 로 다시 본다."
                   if from_plan else
                   f"{lack[k]}에 값이 없음(레퍼런스를 재야 한다), {opt} 도 자막 표의 settings.{k} 도 없다). '{flag}' 검사는 판정에서 뺐다.")
            print(f"{item}: 기준 없음({why}")
    lim = rep.get("line_limit")
    if lim:
        print(f"한 줄 길이: 한 줄 글자 수 {lim['max_chars_per_line']}자를 그대로 기준으로 봤다({lim['where']}에 여유 값이 없어 여유 0. "
              + ("여유를 두려면 check --line-slack 으로 다시 본다)." if from_plan else "여유를 두려면 --line-slack 을 준다)."))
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
        seen = [x for k, x in ((None, "조사·어미만 남은 화면"), (None, "유지 시간"), (None, "다 뜬 뒤 남는 시간"),
                               ("line_slack", "줄 길이"), ("half_line", "반쪽 줄"), (None, "프레임 경계"), (None, "겹침"))
                if k not in lack]
        print(f"걸린 것 없음({', '.join(seen)}).")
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
    canvas = frame_from_table(a, parse_canvas(a.canvas) if a.canvas else None, a.table)
    name, canvas, tab = resolve_profile(a, canvas)
    how = "옵션으로 주거나, 그 값으로 만든 자막 표(plan 의 출력)를 넘긴다."
    table, fps = load_table(a.table, a.fps, tab["fps"] if tab else None,
                            lambda: die_no_style(name, canvas, ["fps(--fps)"], "그 영상의 fps 를 --fps 로 준다."))
    sets = table.get("settings") or {}
    if tab:
        max_line = a.max_chars_per_line or sets.get("max_chars_per_line") or tab["group"]["max_chars_per_line"]
        min_hold = a.min_hold if a.min_hold is not None else tab["group"]["min_hold"]
        max_lines = a.max_lines if a.max_lines is not None else tab["group"]["max_lines"]
    else:
        # 박힌 기본값이 없다: 옵션, 아니면 자막 표를 만들 때 준 값(그 영상에 맞춰 사람이 준 값)
        max_line = a.max_chars_per_line or sets.get("max_chars_per_line")
        min_hold = a.min_hold if a.min_hold is not None else sets.get("min_hold")
        max_lines = a.max_lines if a.max_lines is not None else sets.get("max_lines")
        missing = [opt for opt, v in (("--min-hold", min_hold), ("--max-lines", max_lines),
                                      ("--max-chars-per-line", max_line)) if v is None]
        if missing:
            die_no_style(name, canvas, missing, how)
    cps, no_std = reading_standard(a, name)
    # 한 줄 길이·반쪽 줄 기준: 옵션, 아니면 자막 표의 settings, 아니면 세로 숏폼 1080x1920 의 값. 다른 프로필에서 다 없으면 기준 없음
    rules = tab["rules"] if tab else {}
    line_slack = a.line_slack if a.line_slack is not None else sets.get("line_slack", rules.get("line_slack"))
    # 여유 값이 어디에도 없어도 한 줄 글자 수를 알면(옵션이나 자막 표의 settings) 그 글자 수가 기준이다(여유 0)
    limit_only = line_slack is None and max_line is not None
    if limit_only:
        line_slack = 0
    half_line = a.half_line if a.half_line is not None else sets.get("half_line", rules.get("half_line"))
    note = not tab or a.line_slack is not None or a.half_line is not None or "line_slack" in sets or "half_line" in sets
    rep = do_check(table, fps, cps, min_hold, max_line, max_lines, a.mode, no_std=no_std,
                   line_slack=line_slack, half_line=half_line, where=name, note_rules=note, line_limit_only=limit_only)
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
    em = st.get("emphasis") or {}       # 강조가 없는 표에서는 스타일에 emphasis 가 없어도 된다
    en = st.get("enter") or {}          # highlight 방식은 등장 모션을 쓰지 않는다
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
            hl = "\\c" + ass_color((st.get("highlight") or {}).get("color", DEFAULT_STYLE["highlight"]["color"]))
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


def style_defaults(tab, fps):
    """프로필 표의 기본 스타일. 프레임 수는 자막 표의 fps 로 같은 길이(초)가 되게 바꾼다(표의 fps 와 같으면 그대로)."""
    st = copy.deepcopy(tab["style"])
    for k1, k2 in STYLE_FRAME_KEYS:
        st[k1][k2] = frames_at(st[k1][k2], fps, tab["fps"])
    return st


def missing_style(st, table):
    """박힌 기본값이 없는 프로필에서 스타일 파일(또는 --mode, --canvas)에 꼭 있어야 하는데 빠진 값들."""
    miss = [] if st.get("play_res") else ["play_res(--canvas)"]
    miss += [k for k in ("font", "font_size", "bold", "color", "outline_color", "outline", "align", "anchor", "x", "y")
             if st.get(k) is None]
    if not st.get("mode"):
        miss.append("mode(--mode)")
    if st.get("mode") != "highlight" and "enter" not in st:
        miss.append("enter")
    has_emph = any(g.get("emphasis") or any(w.get("spans") or w.get("emph") for w in g.get("words") or [])
                   for g in table["groups"])
    if has_emph and "emphasis" not in st:
        miss.append("emphasis")
    if st.get("mode") == "highlight" and not (st.get("highlight") or {}).get("color"):
        miss.append("highlight.color")
    if st.get("box"):
        miss += ["box." + k for k in ("color", "pad", "alpha") if st["box"].get(k) is None]
    if (st.get("emphasis") or {}).get("box"):
        miss += ["emphasis.box." + k for k in ("color", "pad") if st["emphasis"]["box"].get(k) is None]
    return miss


def cmd_ass(a):
    user = None
    if a.style:
        with open(a.style, encoding="utf-8") as f:
            user = json.load(f)
    canvas = parse_canvas(a.canvas) if a.canvas else None
    res = user.get("play_res") if isinstance(user, dict) else None
    if res is not None:
        if not (isinstance(res, list) and len(res) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                                                                and v > 0 for v in res)):
            die(f"스타일의 play_res 는 [가로, 세로] 화소 수다(지금: {res!r}).")
        if canvas and (canvas[0], canvas[1]) != (res[0], res[1]):
            die(f"스타일의 play_res({res[0]}x{res[1]})와 --canvas({canvas[0]}x{canvas[1]})가 다르다. 하나만 주거나 같게 맞춘다.")
        canvas = canvas or (res[0], res[1])
    canvas = frame_from_table(a, canvas, a.table, "--canvas" if a.canvas else "스타일의 play_res")
    name, canvas, tab = resolve_profile(a, canvas)
    table, fps = load_table(a.table, a.fps, tab["fps"] if tab else None,
                            lambda: die_no_style(name, canvas, ["fps(--fps)"], "그 영상의 fps 를 --fps 로 준다."))
    if tab:
        base = style_defaults(tab, fps)
        st = deep_merge(base, user) if a.style else dict(base)
    else:
        base = None
        st = deep_merge({}, user) if a.style else {}
        if canvas and not st.get("play_res"):
            st["play_res"] = [canvas[0], canvas[1]]
    if a.mode:
        st["mode"] = a.mode
    if not tab:
        miss = missing_style(st, table)
        if miss:
            die_no_style(name, canvas, miss, "레퍼런스에서 잰 값을 스타일 파일(--style)에 적는다. 모양은 assets/caption_style.example.json.")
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
    half = [int(2 * round(float(v) / 4)) for v in st["play_res"]]       # 캔버스의 절반(짝수로)
    print("  작은 미리보기로 구울 때는 크기를 먼저 줄인다(자막은 줄인 화면에 맞춰 같이 줄어든다):  -vf "
          + shlex.quote(f"scale={half[0]}:{half[1]}," + flt))
    print("글꼴이 컴퓨터에 없으면 다른 글꼴로 바뀐다. 한 장 뽑아 눈으로 확인한다(still).")
    if a.print_style:
        if base is not None:
            print(json.dumps(base, ensure_ascii=False, indent=1))
        else:
            print(f"기본 스타일: {name} 프로필에는 {NO_STYLE}. 스타일 파일에 쓸 값은 레퍼런스에서 잰다.")


def add_profile_args(p, canvas_help=None, baseline=True, from_table=True):
    p.add_argument("--canvas", metavar="WxH", help=canvas_help or
                   "화면 크기 가로x세로 화소(예: 1920x1080). --profile auto 면 이 모양으로 프로필을 고른다")
    p.add_argument("--profile", choices=("auto",) + PROFILES, default="auto",
                   help="auto(기본): 캔버스 모양으로 고른다(세로로 길면 vertical-short, 가로로 길면 landscape, 같으면 square, "
                        "캔버스가 없으면 vertical-short 1080x1920). 이 도구의 기본값(묶음 규칙, 스타일, fps 30)은 "
                        "vertical-short 1080x1920 에만 있다. 다른 프로필·캔버스에서는 빠진 값을 대고 멈춘다"
                        + (". 자막 표에 profile·canvas 가 적혀 있으면(plan 이 vertical-short 1080x1920 이 아닐 때 적는다) 그 값을 쓰고, "
                           "그와 어긋나는 --profile·--canvas 는 멈춘다" if from_table else ""))
    if baseline:
        p.add_argument("--baseline", metavar="FILE",
                       help="읽기 속도 기준(universal.reading_speed_max)을 읽을 기준 파일. "
                            "기본: 이웃 video-measure/profiles/<프로필>.json. --reading-cps 를 주면 그 값이 이긴다")


def main():
    ap = argparse.ArgumentParser(prog="captions.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("plan", help="낱말 시각 → 자막 표")
    p.add_argument("words"); p.add_argument("-o", "--out", required=True); p.add_argument("--fps", type=float, default=None)
    p.add_argument("--emphasis", help="강조할 말(쉼표로 나눔)"); p.add_argument("--emphasis-file")
    p.add_argument("--screens", help="뜻 단위로 직접 나눈 화면 파일(한 줄 = 한 화면). plan 이 만든 초안을 고쳐서 넘긴다")
    p.add_argument("--trust-order", action="store_true",
                   help="화면 나눔 파일의 글자가 낱말 시각과 많이 달라 대조가 틀릴 때: 낱말 수만 맞으면 차례대로 배정한다")
    for k, v in GROUP_DEFAULTS.items():
        p.add_argument("--" + k.replace("_", "-"), dest=k, type=type(v), default=None,
                       help=("읽기 속도 상한(자/초, 결함 기준). 기본: 프로필 파일의 universal.reading_speed_max(vertical-short 에서 12). "
                             "--reading-cps > --baseline > 이웃 video-measure 의 프로필 파일" if k == "reading_cps" else
                             f"기본: vertical-short 1080x1920 에서 {v}. 다른 프로필·캔버스에는 기본값이 없다(주지 않으면 멈춘다)"
                             + (". 다른 프로필·캔버스에서는 넘지 않는 한계다: 화면이 이 글자 수 이하의 줄 --max-lines 개로 나뉠 때만 "
                                "낱말을 더한다(--merge-slack 을 주면 붙일 때 그만큼 더). 이보다 긴 한 낱말은 자르지 않고 혼자 한 줄에 둔다(메모로 알린다)"
                                if k == "max_chars_per_line" else "")))
    p.add_argument("--join-gap", type=float, default=None, metavar="S",
                   help="다음 화면이 S초 안에 시작하면 지금 화면을 다음 화면이 뜰 때까지 남긴다. 기본: vertical-short 1080x1920 에서 "
                        f"{VERTICAL_RULES['join_gap']}. 다른 프로필·캔버스에는 없다(주지 않으면 잇지 않는다). 준 값은 자막 표의 settings 에 적는다")
    p.add_argument("--merge-slack", type=int, default=None, metavar="N",
                   help="조사·어미만 남은 한 낱말 화면을 앞 화면에 붙일 때 한 화면 글자 수(max_chars_per_line x max_lines)를 넘어 "
                        f"더 허용하는 글자 수. 기본: vertical-short 1080x1920 에서 여러 줄이면 {VERTICAL_RULES['merge_slack']['multi_line']}, "
                        f"한 줄이면 {VERTICAL_RULES['merge_slack']['one_line']}. 다른 프로필·캔버스에는 없다(주지 않으면 0). "
                        "준 값은 자막 표의 settings 에 적는다")
    add_profile_args(p, from_table=False)
    p.set_defaults(fn=cmd_plan)

    p = sub.add_parser("check", help="읽기 규칙 검사")
    p.add_argument("table"); p.add_argument("--fps", type=float); p.add_argument("-o", "--out"); p.add_argument("--md")
    p.add_argument("--reading-cps", type=float, default=None,
                   help="읽기 속도 상한(자/초, 결함 기준). 기본: 프로필 파일의 universal.reading_speed_max(vertical-short 에서 12). "
                        "--reading-cps > --baseline > 이웃 video-measure 의 프로필 파일"); p.add_argument("--min-hold", type=float, default=None)
    p.add_argument("--max-chars-per-line", type=int, default=None,
                   help="한 줄 글자 수 기준(이보다 --line-slack 자 넘게 길면 걸린다). 기본: 자막 표를 만들 때 쓴 값, 없으면 "
                        "vertical-short 1080x1920 에서 12(다른 프로필·캔버스에서는 멈추고 빠진 값을 댄다)")
    p.add_argument("--max-lines", type=int, default=None)
    p.add_argument("--line-slack", type=int, default=None, metavar="N",
                   help="한 줄이 --max-chars-per-line 보다 N자 넘게 길면 '한 줄이 길다'로 건다. 기본: 자막 표의 settings.line_slack, "
                        f"없으면 vertical-short 1080x1920 에서 {VERTICAL_RULES['line_slack']}. 다른 프로필·캔버스에서 둘 다 없으면 "
                        "0(준 한 줄 글자 수가 그대로 기준이다). 한 줄 글자 수를 모를 때만 기준 없음(판정에서 뺀다)")
    p.add_argument("--half-line", type=float, default=None, metavar="R",
                   help="두 줄 가운데 짧은 줄 ÷ 긴 줄이 R 보다 작으면 '반쪽 줄'로 건다. 기본: 자막 표의 settings.half_line, "
                        f"없으면 vertical-short 1080x1920 에서 {VERTICAL_RULES['half_line']}. 다른 프로필·캔버스에서 둘 다 없으면 "
                        "기준 없음(판정에서 뺀다)")
    p.add_argument("--mode", choices=["stack", "group", "highlight"], default="stack",
                   help="자막이 뜨는 방식. stack(기본)일 때만 '다 뜬 뒤 남는 시간'을 검사한다")
    add_profile_args(p)
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("ass", help="자막 표 → ASS 자막")
    p.add_argument("table"); p.add_argument("-o", "--out", required=True); p.add_argument("--style", help="스타일 JSON")
    p.add_argument("--mode", choices=["stack", "group", "highlight"])
    p.add_argument("--fps", type=float, help="자막 표에 fps 가 없을 때(단순 목록·타임라인) 쓸 값. 기본: vertical-short 1080x1920 에서 30(다른 프로필에서는 꼭 준다). plan 이 만든 자막 표는 그 표의 fps 를 쓴다")
    p.add_argument("--print-style", action="store_true", help="기본 스타일 JSON을 출력(복사해서 고쳐 쓴다)")
    add_profile_args(p, "화면 크기 가로x세로 화소(예: 1920x1080). 좌표와 글자 크기의 기준(PlayRes)이고, --profile auto 면 이 "
                        "모양으로 프로필을 고른다. 없으면 스타일의 play_res, 그다음 자막 표에 적힌 canvas, 그것도 없으면 1080x1920", baseline=False)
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
