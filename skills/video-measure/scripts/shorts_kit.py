#!/usr/bin/env python3
"""shorts_kit — 세로 숏폼(쇼츠·릴스·틱톡) 영상을 '재는' 도구 모음.

필요한 것: ffmpeg, ffprobe, Python 3.8+ (표준 라이브러리만 사용).
어느 편집 도구로 만든 영상이든 완성 파일(mp4 등)만 있으면 잴 수 있다.

  probe     규격 확인(해상도, fps, 길이, 코덱, md5)
  scan      프레임 전수 측정(컷, 변화 간격, 정지 구간, 깜빡임, 검정 끼임)
  audio     음량(LUFS), 최대 피크, 쉼, 앞뒤 무음
  roi       화면 한 영역(자막 등)의 교체 시각과 유지 시간
  ambient   초당 변화 에너지(조용한 초·보통 초·바쁜 초의 비율)와 느린 확대
  measure   probe + scan + audio (+ roi) + 개요 시트를 한 폴더에 저장
  score     측정 결과를 기준값·레퍼런스와 나란히 놓은 검수표
  shots     샷별 표와 한 장 요약, 화면 종류별 시간 비율
  layout    영상 전체를 겹쳐 글·그림이 놓이는 자리 보기
  still     프레임 한 장(측정선·안전 영역 표시, 확대 가능)
  sheet     개요 시트(여러 시각의 프레임을 한 장에)
  strip     연속 프레임 띠(움직임·싱크를 프레임 단위로 확인)
  compare   두 영상의 연속 프레임 띠를 위아래로 나란히
  contrast  글자와 바로 뒤 배경의 대비비(WCAG)
  colors    대표 색(HEX)과 면적 비율, 두 색의 차이(ΔE)
  track     글자·요소의 등장 움직임(위치·크기·불투명도를 프레임별로, 길이와 이징)
  onsets    말소리 시작 시각을 에너지로 재서 낱말 정렬 결과와 비교
  sync      자막이 뜨는 시각과 말소리 시작의 차이(프레임)

각 명령의 옵션은  shorts_kit.py <명령> -h  로 본다.
"""
import argparse
import array
import hashlib
import json
import math
import os
import re
import shutil
import statistics
import shlex
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE_DIR = os.path.join(os.path.dirname(HERE), "profiles")


def _read_version():
    """스킬 폴더의 VERSION 을 읽는다. 이 파일만 따로 복사해 쓰면(포맷 스킬이 품는 고정판 사본) 없을 수 있다."""
    try:
        with open(os.path.join(os.path.dirname(HERE), "VERSION"), encoding="utf-8") as f:
            return f.read().strip() or "unknown"
    except OSError:
        return "unknown"


VERSION = _read_version()
MEASURER = {"name": "video-measure", "version": VERSION}


# ───────────────────────── 공통 ─────────────────────────

def die(msg, code=2):
    print("오류: " + msg, file=sys.stderr)
    sys.exit(code)


def need_tools():
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            die(f"{tool} 이(가) 없다. ffmpeg를 설치한 뒤 다시 실행한다.")


def run(cmd, binary=False, timeout=900):
    """명령을 돌리고 (stdout, stderr)를 돌려준다. 실패하면 마지막 오류 줄과 함께 끝낸다."""
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    except subprocess.TimeoutExpired:
        die(f"명령이 {timeout}초 안에 끝나지 않아 멈췄다: " + " ".join(cmd[:6]) + " …", 3)
    if p.returncode != 0:
        tail = p.stderr.decode("utf-8", "replace").strip().splitlines()[-6:]
        die("명령 실패: " + " ".join(cmd[:6]) + " …\n  " + "\n  ".join(tail), 3)
    if binary:
        return p.stdout, p.stderr.decode("utf-8", "replace")
    return p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def need_time(info, at):
    dur = info.get("duration")
    if dur and at > dur:
        die(f"{at}초는 영상 길이({dur}초)를 넘는다.")
    if at < 0:
        die("시각은 0 이상이어야 한다.")


def need_file(path):
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        die(f"{path} 이(가) 만들어지지 않았다. 시각이 영상 길이 안인지, 영역이 화면 안인지 확인한다.", 3)


def frac(s):
    try:
        if "/" in s:
            a, b = s.split("/")
            return float(a) / float(b) if float(b) else 0.0
        return float(s)
    except Exception:
        return 0.0


def fps_value(s, opt="--fps"):
    """--fps 로 받은 값('30', '29.97', '30000/1001')을 수로 바꾼다. 정수면 int 로 돌려준다."""
    v = frac(str(s))
    if not math.isfinite(v) or v <= 0:
        die(f"{opt} 는 0보다 큰 수다. 예: 30, 29.97, 30000/1001")
    return int(v) if v == int(v) else round(v, 3)


def fps_grid(fps_filter, info):
    """--fps 를 잴 격자의 fps 로 바꾼다(안 줬으면 None). 원본보다 촘촘한 격자는 같은 프레임이 겹쳐 들어가
    정지·잔잔함 값이 부풀므로 거절한다(29.97fps 원본에 --fps 30 같은 반올림 차이는 1% 여유로 살린다)."""
    if not fps_filter:
        return None
    grid = fps_value(fps_filter)
    src = info.get("fps")
    if src and grid > src * 1.01:
        die(f"--fps {fps_filter} 는 원본 {src}fps 보다 높다. 프레임을 골라 내는 방식이라 없는 프레임을 만들 수 없고 "
            "같은 프레임이 겹쳐 들어가 정지·잔잔함 값이 부풀기 때문이다. --fps 를 빼거나 원본 이하로 준다.")
    return grid


def pct(values, p):
    """백분위수(0~100). 값이 없으면 None."""
    v = sorted(values)
    if not v:
        return None
    if len(v) == 1:
        return v[0]
    k = (len(v) - 1) * p / 100.0
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def r(x, n=2):
    return None if x is None else round(x, n)


def ts(t):
    """초 → m:ss.cc"""
    if t is None:
        return "-"
    sign = "-" if t < 0 else ""
    t = abs(t)
    m = int(t // 60)
    return f"{sign}{m}:{t - 60 * m:05.2f}"


def parse_roi(s, w=None, h=None):
    """'x:y:w:h' (px) 또는 '10%:60%:80%:20%' → (x, y, w, h) px. 짝수로 맞춘다."""
    parts = s.replace(",", ":").split(":")
    if len(parts) != 4:
        die("영역은 x:y:w:h 로 적는다. 예: 90:1180:900:360 또는 8%:60%:84%:20%")
    out = []
    for i, part in enumerate(parts):
        base = (w, h, w, h)[i]
        if part.endswith("%"):
            if base is None:
                die("% 영역을 쓰려면 영상 크기를 알아야 한다.")
            out.append(float(part[:-1]) / 100.0 * base)
        else:
            out.append(float(part))
    x, y, cw, ch = [int(round(v)) for v in out]
    cw -= cw % 2
    ch -= ch % 2
    if cw <= 0 or ch <= 0:
        die("영역의 폭과 높이는 0보다 커야 한다.")
    if w is not None and h is not None and (x < 0 or y < 0 or x + cw > w or y + ch > h):
        die(f"영역 {x}:{y}:{cw}:{ch} 이 화면({w}×{h}) 밖으로 나간다. still --grid 로 좌표를 다시 읽는다.")
    return x, y, cw, ch


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def font_opt(cjk=False):
    """drawtext 에 쓸 글꼴 지정. 찾지 못하면 ffmpeg 기본값에 맡긴다. cjk=True 면 한글이 들어 있는 글꼴을 찾는다."""
    if shutil.which("fc-match"):
        try:
            p = subprocess.run(["fc-match", "-f", "%{file}", ":lang=ko:bold" if cjk else "DejaVu Sans:bold"],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            path = p.stdout.decode().strip()
            if path and os.path.exists(path):
                return "fontfile='" + path.replace("\\", "/").replace(":", "\\:").replace("'", "") + "':"
        except Exception:
            pass
    return ""


def label_filter(text_expr, size=22, x="6", y="6", cjk=False):
    return (f"drawtext={font_opt(cjk)}text='{text_expr}':fontsize={size}:fontcolor=white:"
            f"box=1:boxcolor=black@0.65:boxborderw=4:x={x}:y={y}")


# ───────────────────────── probe ─────────────────────────

def do_probe(path, md5=True):
    if not os.path.exists(path):
        die(f"파일이 없다: {path}")
    out, _ = run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path])
    info = json.loads(out)
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
    fmt = info.get("format", {})
    res = {"file": os.path.abspath(path), "size_mb": r(os.path.getsize(path) / 1e6, 2),
           "duration": r(float(fmt.get("duration", 0) or 0), 3)}
    if v:
        fps = frac(v.get("avg_frame_rate", "0")) or frac(v.get("r_frame_rate", "0"))
        rfps = frac(v.get("r_frame_rate", "0"))
        w, h = int(v.get("width", 0)), int(v.get("height", 0))
        rot = 0
        for sd in v.get("side_data_list", []) or []:
            if "rotation" in sd:
                rot = int(sd["rotation"])
        if abs(rot) in (90, 270):
            w, h = h, w
        res.update({"width": w, "height": h, "fps": r(fps, 3), "vcodec": v.get("codec_name"),
                    "pix_fmt": v.get("pix_fmt"),
                    "frames": int(v["nb_frames"]) if str(v.get("nb_frames", "")).isdigit()
                    else int(round(res["duration"] * fps)) if fps else None,
                    "variable_fps": bool(rfps and fps and abs(rfps - fps) / max(rfps, fps) > 0.01)})
    if a:
        res.update({"acodec": a.get("codec_name"), "sample_rate": int(a.get("sample_rate", 0) or 0),
                    "channels": a.get("channels")})
    res["has_video"], res["has_audio"] = bool(v), bool(a)
    if md5:
        hsh = hashlib.md5()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                hsh.update(chunk)
        res["md5"] = hsh.hexdigest()
    return res


def cmd_probe(a):
    res = do_probe(a.video, md5=not a.no_md5)
    print(json.dumps(res, ensure_ascii=False, indent=1))


# ───────────────────────── 프레임 통계 읽기 ─────────────────────────

def frame_stats(path, vf_prefix, keys, raw_tail=None):
    """vf_prefix 뒤에 signalstats(+metadata 출력)를 붙여 프레임마다 값을 읽는다.
    늘 (값 목록, 바이트)를 돌려준다. raw_tail(필터 사슬)을 주면 그 필터까지 거친 프레임을 16비트 회색 바이트로 같이 받고, 안 주면 바이트는 None 이다.
    영상을 한 번만 풀어서 값과 작은 프레임을 함께 얻으려는 것이다(ambient 의 느린 확대)."""
    fd, tmp = tempfile.mkstemp(suffix=".txt", prefix="skit_")
    os.close(fd)
    try:
        vf = vf_prefix + ",metadata=print:file='" + tmp.replace("\\", "/").replace(":", "\\:") + "'"
        raw = None
        if raw_tail:
            raw, _ = run(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-an", "-vf", vf + "," + raw_tail,
                          "-f", "rawvideo", "-pix_fmt", "gray16le", "-"], binary=True)
        else:
            run(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-an", "-vf", vf, "-f", "null", "-"])
        rows, cur = [], None
        with open(tmp, encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("frame:"):
                    m = re.search(r"pts_time:(-?[\d.]+)", line)
                    mn = re.match(r"frame:\s*(\d+)", line)
                    # 메타데이터가 하나도 없는 프레임은 줄이 나오지 않는다(bbox 가 글자를 못 찾은 프레임). 그래서 번호를 따로 읽는다
                    cur = {"t": float(m.group(1)) if m else 0.0, "n": int(mn.group(1)) if mn else len(rows)}
                    rows.append(cur)
                elif cur is not None and "=" in line:
                    k, v = line.strip().split("=", 1)
                    short = k.split(".")[-1] if not k.startswith("lavfi.scd") else "scd_" + k.split(".")[-1]
                    if short in keys:
                        try:
                            cur[short] = float(v)
                        except ValueError:
                            pass
        return rows, raw
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def rolling_median(vals, half):
    out = []
    n = len(vals)
    for i in range(n):
        lo, hi = max(0, i - half), min(n, i + half + 1)
        out.append(statistics.median(vals[lo:hi]))
    return out


# ───────────────────────── scan ─────────────────────────

SCAN_DEFAULTS = {"analysis_height": 480, "cut_score": 6.0, "cut_ydif": 12.0, "event_delta": 1.2,
                 "frozen_eps": 0.10, "calm_eps": 0.25, "min_still": 1.0, "flash_delta": 35.0,
                 "black_ymax": 40.0}


def do_scan(path, info, opts=None, frames_csv=None, fps_filter=None):
    o = dict(SCAN_DEFAULTS)
    o.update({k: v for k, v in (opts or {}).items() if v is not None})
    # fps_filter: 공통 fps 로 재기. ffmpeg 의 fps 필터는 프레임을 섞지 않고 골라 낸다(그 시각에 가장 가까운 프레임).
    # 이때 프레임 번호, 시각, '몇 프레임' 기준은 모두 골라 낸 격자의 것이다. probe 의 fps 는 원본 그대로 둔다.
    o["fps_filter"] = fps_grid(fps_filter, info)
    fps = o["fps_filter"] or info.get("fps") or 30.0
    pick = f"fps={o['fps_filter']}," if fps_filter else ""
    ah = int(o["analysis_height"])
    rows, _ = frame_stats(path, f"{pick}scale=-2:{ah}:flags=area,scdet=threshold=10:sc_pass=0,signalstats",
                       {"YAVG", "YDIF", "YMAX", "YHIGH", "scd_score"})
    n = len(rows)
    if n < 3:
        die("프레임을 읽지 못했다(영상 스트림을 확인한다).")
    t = [x["t"] for x in rows]
    yd = [x.get("YDIF", 0.0) for x in rows]
    ya = [x.get("YAVG", 0.0) for x in rows]
    ymax = [x.get("YMAX", 255.0) for x in rows]
    sc = [x.get("scd_score", 0.0) for x in rows]
    dur = info.get("duration") or (t[-1] + 1.0 / fps)
    half = max(2, int(round(fps * 0.5)))
    base = rolling_median(yd, half)

    # 컷: 한두 프레임에만 솟는 큰 변화. 장면 검출 점수와 프레임 차이를 함께 본다.
    cuts = []
    for i in range(1, n):
        spike = yd[i] >= o["cut_ydif"] and yd[i] >= 4.0 * max(base[i], 0.05)
        iso = (yd[i - 1] < 0.5 * yd[i]) and (i + 1 >= n or yd[i + 1] < 0.5 * yd[i])
        if (sc[i] >= o["cut_score"] and iso) or (spike and iso):
            if cuts and i - cuts[-1]["frame"] <= 2:
                if yd[i] > cuts[-1]["ydif"]:
                    cuts[-1] = {"frame": i, "t": r(t[i], 3), "ydif": r(yd[i], 2), "score": r(sc[i], 2)}
            else:
                cuts.append({"frame": i, "t": r(t[i], 3), "ydif": r(yd[i], 2), "score": r(sc[i], 2)})
    cut_frames = {c["frame"] for c in cuts}
    # 판정이 애매한 후보(눈으로 맞춰 볼 곳)
    borderline = []
    for i in range(1, n):
        if i in cut_frames:
            continue
        lone = yd[i] >= 0.6 * o["cut_ydif"] and yd[i] >= 2.5 * max(base[i], 0.05)
        if sc[i] >= 0.6 * o["cut_score"] or lone:
            if not borderline or i - borderline[-1]["frame"] > 3:
                borderline.append({"frame": i, "t": r(t[i], 3), "ydif": r(yd[i], 2), "score": r(sc[i], 2)})

    # 변화 사건: 새 시각 자극이 시작되는 프레임.
    #  start  = 잔잔하던 화면이 움직이기 시작(그래픽·자막 애니메이션의 시작)
    #  cut    = 컷
    #  change = 움직이는 중에 변화량이 한 단계 더 뛰는 곳
    events, in_seg, quiet_run, last_jump = [], False, 99, -99
    for i in range(n):
        is_cut = i in cut_frames
        moving = yd[i] > o["calm_eps"] or is_cut
        jump = i > 0 and (yd[i] - base[i] >= o["event_delta"]) and yd[i] >= 2.0 * max(base[i], 0.05)
        kind = None
        if is_cut:
            kind = "cut"
        elif moving and not in_seg and quiet_run >= 3 and i > 0:
            kind = "start"
        elif jump and i - last_jump > max(3, int(fps * 0.2)):
            kind = "change"
        if kind:
            if events and i - events[-1]["frame"] <= 2 and kind != "cut":
                pass
            elif events and i - events[-1]["frame"] <= 2 and kind == "cut":
                events[-1] = {"frame": i, "t": r(t[i], 3), "kind": "cut", "peak": r(yd[i], 2)}
            else:
                events.append({"frame": i, "t": r(t[i], 3), "kind": kind, "peak": r(yd[i], 2)})
            last_jump = i
        if moving:
            in_seg, quiet_run = True, 0
        else:
            quiet_run += 1
            if quiet_run >= 3:
                in_seg = False
    opens_moving = yd[1] > o["calm_eps"] or (n > 2 and yd[2] > o["calm_eps"])
    if opens_moving and events and events[0]["frame"] <= 3 and events[0]["kind"] != "cut":
        events[0] = {"frame": 0, "t": 0.0, "kind": "start", "peak": events[0]["peak"]}
    elif opens_moving and not (events and events[0]["frame"] <= 3):
        events.insert(0, {"frame": 0, "t": 0.0, "kind": "start", "peak": r(max(yd[1:4]), 2)})
    ev_t = [0.0] + [e["t"] for e in events] + [dur]
    gaps = [(ev_t[i + 1] - ev_t[i], ev_t[i]) for i in range(len(ev_t) - 1)]
    inner_gaps = [g for g, _ in gaps[:-1]] if len(gaps) > 1 else [g for g, _ in gaps]
    longest = sorted(gaps, reverse=True)[:5]

    def runs(eps, min_s, bridge_eps=None):
        # bridge_eps: 조용한 프레임 사이에 낀 한 프레임짜리 작은 흔들림(인코더의 키프레임 등)은 같은 구간으로 잇는다
        res, s = [], None
        for i in range(n):
            quiet = yd[i] <= eps
            if not quiet and bridge_eps is not None and yd[i] <= bridge_eps and 0 < i < n - 1 \
                    and yd[i - 1] <= eps and yd[i + 1] <= eps:
                quiet = True
            if quiet:
                if s is None:
                    s = i
            else:
                # yd[s..i-1] 이 조용하다 = 프레임 s-1 부터 i-1 까지 같은 화면이다
                if s is not None:
                    first = max(0, s - 1)
                    if (i - first) / fps >= min_s:
                        res.append({"start": r(t[first], 2), "end": r(t[i - 1] + 1 / fps, 2),
                                    "dur": r((i - first) / fps, 2)})
                s = None
        if s is not None:
            first = max(0, s - 1)
            if (n - first) / fps >= min_s:
                res.append({"start": r(t[first], 2), "end": r(dur, 2), "dur": r((n - first) / fps, 2), "at_end": True})
        return res

    frozen = runs(o["frozen_eps"], o["min_still"], bridge_eps=o["calm_eps"])
    calm = runs(o["calm_eps"], o["min_still"])
    end_hold = 0.0
    for i in range(n - 1, 0, -1):
        if yd[i] <= o["calm_eps"]:
            end_hold = (n - i + 1) / fps           # 프레임 i-1 부터 끝까지 같은 화면
        else:
            break

    # 깜빡임: 1~3프레임만 밝기가 솟았다 돌아오는 곳
    flashes = []
    for i in range(3, n - 1):
        prev = statistics.median(ya[i - 3:i])
        if ya[i] - prev >= o["flash_delta"]:
            back = any(ya[j] - prev < o["flash_delta"] * 0.35 for j in range(i + 1, min(n, i + 4)))
            if back and (not flashes or i - flashes[-1]["frame"] > 3):
                flashes.append({"frame": i, "t": r(t[i], 3), "jump": r(ya[i] - prev, 1)})

    # 검정 프레임: 밝은 화소가 하나도 없는 프레임
    black, s = [], None
    for i in range(n + 1):
        is_black = i < n and ymax[i] < o["black_ymax"]
        if is_black and s is None:
            s = i
        elif not is_black and s is not None:
            black.append({"start_frame": s, "frames": i - s, "t": r(t[s], 3),
                          "where": "start" if s == 0 else "end" if i >= n else "middle"})
            s = None
    black_inserts = [b for b in black if b["where"] == "middle" and b["frames"] <= 3]

    shot_edges = [0.0] + [c["t"] for c in cuts] + [dur]
    shots = [shot_edges[i + 1] - shot_edges[i] for i in range(len(shot_edges) - 1)]
    first3 = [e for e in events if e["t"] <= 3.0]
    n3 = max(1, sum(1 for x in t if x <= 3.0))
    active3 = sum(1 for i in range(n3) if yd[i] > o["calm_eps"]) / n3
    two_cut = []
    for i in range(1, len(cuts)):
        if cuts[i]["t"] - cuts[i - 1]["t"] < 0.6:
            two_cut.append([cuts[i - 1]["t"], cuts[i]["t"]])

    if frames_csv:
        with open(frames_csv, "w", encoding="utf-8") as f:
            f.write("frame,t,ydif,yavg,ymax,scd,base\n")
            for i in range(n):
                f.write(f"{i},{t[i]:.4f},{yd[i]:.3f},{ya[i]:.2f},{ymax[i]:.0f},{sc[i]:.2f},{base[i]:.3f}\n")

    if o["fps_filter"] and info.get("frames") and info.get("fps"):
        # 원본 프레임 수가 아니라, 같은 길이를 골라 낸 격자로 셌을 때의 프레임 수와 견준다(반올림 때문에 1을 넘지 않게 자른다)
        coverage = min(1.0, n / max(1, int(round(info["frames"] / info["fps"] * fps))))
    else:
        coverage = n / max(1, info.get("frames") or n)
    return {
        "settings": o, "frames_read": n, "coverage": r(coverage, 3),
        "cuts": cuts, "cut_count": len(cuts), "cuts_per_min": r(len(cuts) / dur * 60, 1),
        "cuts_within_0.6s": two_cut, "borderline": borderline[:40],
        "shot_len": {"median": r(pct(shots, 50)), "p10": r(pct(shots, 10)), "max": r(max(shots))},
        "events": events, "event_count": len(events), "events_per_10s": r(len(events) / dur * 10, 1),
        "event_gap": {"median": r(pct(inner_gaps, 50)), "p90": r(pct(inner_gaps, 90)),
                      "max": r(max(g for g, _ in gaps))},
        "longest_quiet": [{"start": r(s0, 2), "dur": r(g, 2)} for g, s0 in longest],
        "frozen": frozen, "calm": calm,
        "frozen_total": r(sum(x["dur"] for x in frozen)), "calm_total": r(sum(x["dur"] for x in calm)),
        "calm_share": r(sum(1 for v in yd if v <= o["calm_eps"]) / n, 3),
        "first3s": {"events": len(first3), "first_event_t": events[0]["t"] if events else None,
                    "active_share": r(active3, 2), "mean_ydif": r(sum(yd[:n3]) / n3, 2),
                    "first_frame_yavg": r(ya[0], 1), "first_frame_ymax": r(ymax[0], 0),
                    "first_frame_black": ymax[0] < o["black_ymax"]},
        "end": {"hold": r(end_hold, 2), "last_event_t": events[-1]["t"] if events else None,
                "last_frame_black": ymax[-1] < o["black_ymax"]},
        "flashes": flashes, "black_runs": black, "black_inserts": black_inserts,
        "mean_ydif": r(sum(yd) / n, 3), "ydif_p5": r(pct(yd, 5), 3),
        "event_kinds": {k: sum(1 for e in events if e["kind"] == k) for k in ("start", "cut", "change")},
    }


def cmd_scan(a):
    info = do_probe(a.video, md5=False)
    opts = {k: getattr(a, k) for k in SCAN_DEFAULTS}
    res = do_scan(a.video, info, opts, a.frames_csv, a.fps)
    if a.out:
        write_json(a.out, res)
    print(scan_summary(res))


def scan_summary(s):
    L = []
    L.append(f"컷 {s['cut_count']}회 (분당 {s['cuts_per_min']}), 샷 길이 중앙값 {s['shot_len']['median']}초 · 하위 10% {s['shot_len']['p10']}초")
    k = s.get("event_kinds", {})
    L.append(f"변화 사건 {s['event_count']}회 (10초당 {s['events_per_10s']}; 움직임 시작 {k.get('start', 0)} · 컷 {k.get('cut', 0)} · 큰 도약 {k.get('change', 0)}), 간격 중앙값 {s['event_gap']['median']}초 · 최대 {s['event_gap']['max']}초")
    L.append("새 자극 없이 가장 길게 이어진 구간: " + ", ".join(f"{ts(x['start'])}부터 {x['dur']}초" for x in s["longest_quiet"][:3]))
    L.append(f"멈춘 구간(1초 이상) {len(s['frozen'])}곳 합 {s['frozen_total']}초, 잔잔한 구간 {len(s['calm'])}곳 합 {s['calm_total']}초 (전체의 {round(s['calm_share']*100)}% 프레임이 잔잔함)")
    L.append(f"첫 3초: 변화 {s['first3s']['events']}회, 움직이는 프레임 {round(s['first3s']['active_share']*100)}%, 평균 변화량 {s['first3s']['mean_ydif']} (전체 평균 {s['mean_ydif']}), 첫 프레임 검정 {'예' if s['first3s']['first_frame_black'] else '아니오'}")
    L.append(f"끝 화면 유지 {s['end']['hold']}초, 깜빡임 {len(s['flashes'])}회, 중간 검정 끼임 {len(s['black_inserts'])}곳, 0.6초 안 컷 두 번 {len(s['cuts_within_0.6s'])}곳")
    if s.get("ydif_p5", 0) > s["settings"]["calm_eps"]:
        L.append(f"주의: 가장 조용한 프레임의 변화량({s['ydif_p5']})이 잔잔함 기준({s['settings']['calm_eps']})보다 크다. 실사거나 필름 그레인이 깔린 영상이면 정지·잔잔 구간이 잡히지 않는다(정상). 견줄 영상끼리는 같은 기준으로 잰다.")
    if s["borderline"]:
        L.append(f"판정이 애매한 후보 {len(s['borderline'])}곳(연속 프레임 띠로 확인): " + ", ".join(ts(b["t"]) for b in s["borderline"][:8]))
    return "\n".join(L)


# ───────────────────────── audio ─────────────────────────

def do_audio(path, info=None, speech_only=False, silence_db=-35.0, min_gap=None):
    info = info or do_probe(path, md5=False)
    if not info.get("has_audio"):
        return {"has_audio": False}
    fd, tmp = tempfile.mkstemp(suffix=".txt", prefix="skit_")
    os.close(fd)
    try:
        af = ("ebur128=metadata=1:peak=true,ametadata=print:file='" +
              tmp.replace("\\", "/").replace(":", "\\:") + "'")
        _, err = run(["ffmpeg", "-nostdin", "-v", "info", "-i", path, "-vn", "-af", af, "-f", "null", "-"])
        M, T = [], []
        cur_t = None
        with open(tmp, encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("frame:"):
                    m = re.search(r"pts_time:(-?[\d.]+)", line)
                    cur_t = float(m.group(1)) if m else None
                elif line.startswith("lavfi.r128.M=") and cur_t is not None:
                    try:
                        M.append(float(line.split("=", 1)[1]))
                        T.append(cur_t)
                    except ValueError:
                        pass
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    tail = err[err.rfind("Summary:"):] if "Summary:" in err else err

    def grab(pat):
        m = re.search(pat, tail)
        return float(m.group(1)) if m else None

    I = grab(r"I:\s+(-?[\d.]+) LUFS")
    LRA = grab(r"LRA:\s+(-?[\d.]+) LU")
    TP = grab(r"Peak:\s+(-?[\d.]+) dBFS")           # 무음이면 -inf 라서 None 이 된다(아래 silent 로 따로 표시)
    dur = info.get("duration") or (T[-1] if T else 0)
    live = [(tt, m) for tt, m in zip(T, M) if m > -55]
    vals = [m for _, m in live]
    # 첫 소리·끝 무음·끝맺음은 10ms 창의 크기로 잰다(0.4초 창인 모멘터리 값은 가장자리가 번진다).
    rms = rms_track(path)
    loud = [v for v in rms if v > -70.0]
    first_sound = tail_silence = None
    body = pct(loud, 50) if loud else None
    if loud:
        thr = max(-55.0, pct(loud, 90) - 40.0)
        hot = [i for i in range(len(rms)) if rms[i] >= thr]
        first_i = next((i for i in hot if i + 2 < len(rms) and rms[i + 1] >= thr and rms[i + 2] >= thr), hot[0] if hot else None)
        if first_i is not None:
            first_sound = first_i / 100.0
            tail_silence = max(0.0, len(rms) / 100.0 - (hot[-1] + 1) / 100.0)
    res = {"has_audio": True, "lufs": I, "lra": LRA, "true_peak": TP, "duration": r(dur, 2),
           "silent": not loud,
           "first_sound": r(first_sound, 2) if first_sound is not None else None,
           "tail_silence": r(tail_silence, 2) if tail_silence is not None else None,
           "momentary": {"p10": r(pct(vals, 10), 1), "p50": r(pct(vals, 50), 1), "p90": r(pct(vals, 90), 1)}}
    if vals:
        res["level_spread"] = r(pct(vals, 90) - pct(vals, 10), 1)
    if loud:
        last = rms[-10:]                                  # 파일의 마지막 0.1초
        res["end_level"] = r(max(last), 1) if last else None
        # 끝이 뚝 끊기는지: 끝 무음이 거의 없고 마지막 0.1초가 본문 크기(중앙값)에서 6dB 안이면 줄이지 않고 끝난 것
        res["abrupt_end"] = bool(last and tail_silence is not None and tail_silence < 0.2 and max(last) > body - 6.0)
    # 쉼(무음 구간)
    def find_gaps(d):
        _, err2 = run(["ffmpeg", "-nostdin", "-v", "info", "-i", path, "-vn", "-af",
                       f"silencedetect=n={silence_db}dB:d={d}", "-f", "null", "-"])
        starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", err2)]
        ends = [(float(x), float(y)) for x, y in re.findall(r"silence_end: (-?[\d.]+) \| silence_duration: ([\d.]+)", err2)]
        out = []
        for i, s0 in enumerate(starts):
            if i < len(ends):
                out.append({"start": r(max(0.0, s0), 2), "end": r(ends[i][0], 2), "dur": r(ends[i][1], 2)})
            else:
                out.append({"start": r(max(0.0, s0), 2), "end": r(dur, 2), "dur": r(dur - s0, 2)})
        return out, [g for g in out if g["start"] > 0.05 and g["end"] < dur - 0.05]

    used_gap = 0.25 if min_gap is None else min_gap
    gaps, inner = find_gaps(used_gap)
    if speech_only and not inner and min_gap is None:
        # 빠르게 읽은 녹음(TTS 등)은 쉼이 0.1~0.2초다. 기본 0.25초로 하나도 안 잡히면 0.1초로 다시 잰다.
        used_gap = 0.1
        gaps, inner = find_gaps(used_gap)
        res["note"] = "쉼이 0.25초 기준으로는 하나도 없어 0.1초 기준으로 다시 쟀다(빠르게 읽은 녹음)."
    res["min_gap"] = used_gap
    res["silence_db"] = silence_db
    res["pauses"] = inner
    res["pause_stats"] = {"count": len(inner), "longest": r(max([g["dur"] for g in inner], default=0)),
                          "over_0.5s": sum(1 for g in inner if g["dur"] >= 0.5),
                          "total": r(sum(g["dur"] for g in inner))}
    ons = [g["end"] for g in gaps if g["end"] < dur - 0.05]
    if res.get("first_sound") is not None and not any(abs(o - res["first_sound"]) < 0.08 for o in ons):
        ons = [res["first_sound"]] + ons               # 맨 앞 말소리도 시작점이다
    res["speech_onsets_from_pauses"] = sorted(ons)
    res["speech_onset_method"] = "silencedetect"
    if speech_only:
        # 말소리 트랙이면 onsets 와 같은 방법(말소리 크기에 맞춘 기준으로 쉼을 찾는다)으로 '쉼 뒤 시작'을 낸다.
        # 고정 기준(silence_db)은 숨소리·울림이 깔린 짧은 쉼을 놓친다. 쉼 통계(pauses)는 위의 값 그대로 둔다.
        try:
            po, thr_ = pause_onsets(rms_track(path), max(0.05, min_gap) if min_gap is not None else 0.10)   # 0.10 = onsets 의 기본값
            if po:
                res["speech_onsets_from_pauses"] = sorted(r(o["t"], 2) for o in po)
                res["speech_onset_method"] = "rms"
                res["speech_onset_threshold_db"] = r(thr_, 1)
        except Exception:
            pass
    res["speech_only"] = bool(speech_only)
    if not speech_only and not inner and not res["silent"]:     # 소리가 아예 없는 트랙에서는 뜻이 없다
        res["note"] = ("무음 구간이 잡히지 않았다. 음악이 깔린 믹스라면 정상이다. "
                       "쉼과 말 속도는 말소리만 있는 트랙으로 다시 잰다(--speech-only).")
    return res


def audio_summary(a):
    if not a.get("has_audio"):
        return "소리 없음"
    L = [f"음량 {a['lufs']} LUFS, 최대 피크 {a['true_peak']} dBTP, 음량 범위 {a['lra']} LU",
         ("소리 트랙은 있으나 처음부터 끝까지 무음이다" if a.get("silent") else
          f"첫 소리 {a['first_sound']}초, 끝 무음 {a['tail_silence']}초, 끝이 뚝 끊김 {'예' if a.get('abrupt_end') else '아니오'}"),
         f"쉼 {a['pause_stats']['count']}곳 (가장 긴 쉼 {a['pause_stats']['longest']}초, 0.5초 이상 {a['pause_stats']['over_0.5s']}곳, "
         f"{a.get('min_gap', 0.25)}초 이상을 쉼으로 봄)"]
    if a.get("speech_onset_method") == "rms":
        L.append(f"말소리가 다시 시작하는 곳 {len(a.get('speech_onsets_from_pauses') or [])}곳(sync 가 쓰는 값). 이 값은 onsets 와 같은 방법"
                 f"(말소리 크기에 맞춘 기준 {a.get('speech_onset_threshold_db')}dB)으로 쟀다. 위의 쉼 수는 고정 기준({a.get('silence_db', -35.0):g}dB)이라 "
                 "숨소리가 깔린 짧은 쉼을 놓쳐 더 적게 나올 수 있다.")
    if a.get("note"):
        L.append("참고: " + a["note"])
    return "\n".join(L)


def cmd_audio(a):
    res = do_audio(a.media, None, a.speech_only, a.silence_db, a.min_gap)
    if a.out:
        write_json(a.out, res)
    print(audio_summary(res))


# ───────────────────────── roi ─────────────────────────

def do_roi(path, info, roi, ink_min=None, ink_max=None, thr=None, min_quiet=2, fps_filter=None):
    grid = fps_grid(fps_filter, info)      # 공통 fps 로 재기(do_scan 과 같은 뜻)
    fps = grid or info.get("fps") or 30.0
    x, y, w, h = roi
    vf = (f"fps={grid}," if grid else "") + f"crop={w}:{h}:{x}:{y}"
    mode = "raw"
    if ink_min is not None:
        vf += f",format=gray,lut=y='if(gte(val,{int(ink_min)}),255,0)'"
        mode = f"ink>={int(ink_min)}"
    elif ink_max is not None:
        vf += f",format=gray,lut=y='if(lte(val,{int(ink_max)}),255,0)'"
        mode = f"ink<={int(ink_max)}"
    rows, _ = frame_stats(path, vf + ",signalstats", {"YDIF", "YAVG"})
    n = len(rows)
    if n < 3:
        die("영역을 읽지 못했다(좌표가 화면 안인지 확인한다).")
    yd = [x_.get("YDIF", 0.0) for x_ in rows]
    ya = [x_.get("YAVG", 0.0) for x_ in rows]
    t = [x_["t"] for x_ in rows]
    med = statistics.median(yd)
    # 밝기로 가린 화면은 잡음이 거의 없어 기준을 낮게 둘 수 있다(작은 화면에서 한 글자만 뜨는 변화도 잡아야 한다)
    auto = max(0.4 if mode != "raw" else 1.0, 8.0 * med)
    th = auto if thr is None else thr
    events, i = [], 1
    while i < n:
        if yd[i] >= th:
            j, last_hot, peak = i, i, yd[i]
            while j + 1 < n and (yd[j + 1] >= th or j + 1 - last_hot <= min_quiet):
                j += 1
                if yd[j] >= th:
                    last_hot = j
                    peak = max(peak, yd[j])
            before, after = ya[max(0, i - 1)], ya[min(n - 1, last_hot + 1)]
            ev = {"frame": i, "t": r(t[i], 3), "settle_frame": last_hot,
                  "anim_frames": last_hot - i + 1, "peak": r(peak, 2),
                  "ink_before": r(before, 1), "ink_after": r(after, 1)}
            if mode != "raw":
                # 글자 양(가린 화소의 평균)을 앞뒤로 견준다. 화면 크기에 따라 값이 달라지므로 고정값이 아니라 비율로 본다
                # '사라짐'은 글자 양이 크게 줄고 새로 생긴 화소가 없을 때만이다. 긴 자막이 한 글자짜리 자막으로 바뀌어도
                # 글자 양은 크게 줄지만, 그때는 바뀐 화소(정점)가 줄어든 양보다 많다(지워진 화소 + 새 글자의 화소).
                new_ink = peak - (before - after)
                shrink = before > 0.02 and after <= 0.15 * before
                ev["kind"] = ("vanish" if shrink and not (after > 0.02 and new_ink >= 0.5 * after) else
                              "appear" if after > 0.02 and before <= 0.15 * after else "change")
            prev = events[-1] if events else None
            if (prev and i - prev["settle_frame"] <= 8 and peak <= 0.5 * prev["peak"]
                    and (after - before) < 0.5 * peak        # 글자 양이 바뀐 화소의 절반 넘게 늘었으면 짧은 낱말이 덧붙은 것이다
                    and abs(after - prev["ink_after"]) <= 0.08 * max(prev["ink_after"], 2.0)
                    and abs(before - prev["ink_after"]) <= 0.25 * max(prev["ink_after"], 2.0)):
                # 방금 뜬 글자가 튀었다가 가라앉는 움직임이다(바뀐 화소가 처음 뜰 때의 절반 이하). 새 교체로 세지 않고 앞 사건에 잇는다.
                # 같은 길이의 다른 글자로 바뀐 것이면 바뀐 화소가 많아 여기 오지 않는다.
                prev["settle_frame"] = last_hot
                prev["anim_frames"] = last_hot - prev["frame"] + 1
                prev["ink_after"] = r(after, 1)
            else:
                events.append(ev)
            i = last_hot + 1 + min_quiet
        else:
            i += 1
    holds = []
    for k in range(len(events) - 1):
        if events[k].get("kind") == "vanish":           # 글자가 사라진 뒤의 빈 시간은 유지 시간이 아니다
            continue
        holds.append((events[k + 1]["frame"] - events[k]["settle_frame"]) / fps)   # 자리 잡은 프레임부터 다음 교체 직전까지
    dur = info.get("duration") or t[-1]
    anim = [e["anim_frames"] for e in events]
    return {"roi": {"x": x, "y": y, "w": w, "h": h}, "fps_filter": grid, "mode": mode, "threshold": r(th, 2),
            "threshold_auto": thr is None, "median_ydif": r(med, 3),
            "events": events, "change_count": len(events),
            "changes_per_sec": r(len(events) / dur, 2) if dur else None,
            "hold": {"median": r(pct(holds, 50)), "p10": r(pct(holds, 10)),
                     "share_le_0.3s": r(sum(1 for v in holds if v <= 0.3) / len(holds), 2) if holds else None,
                     "share_ge_1s": r(sum(1 for v in holds if v >= 1.0) / len(holds), 2) if holds else None,
                     "max": r(max(holds), 2) if holds else None},
            "anim_frames": {"median": pct(anim, 50), "p90": pct(anim, 90)}}


def roi_summary(x):
    h = x["hold"]
    return (f"영역 교체 {x['change_count']}회 (초당 {x['changes_per_sec']}), 유지 시간 중앙값 {h['median']}초 · 하위 10% {h['p10']}초 · "
            f"0.3초 이하 {h['share_le_0.3s']} · 1초 이상 {h['share_ge_1s']}, 교체에 걸린 프레임 중앙값 {x['anim_frames']['median']}"
            f" (판정 기준 {x['threshold']}{' 자동' if x['threshold_auto'] else ''}, 방식 {x['mode']})")


def auto_profile(w, h):
    """화면 크기로 프로필을 고른다: 세로면 vertical-short, 가로면 landscape, 같으면 square. 크기를 모르면 vertical-short."""
    if not w or not h or w < h:
        return "vertical-short"
    return "landscape" if w > h else "square"


def load_profile(name, w=None, h=None):
    """프로필 파일(profiles/<이름>.json)을 읽어 (이름, 내용)을 돌려준다. 이름이 auto 면 화면 크기로 고른다."""
    if name in (None, "auto"):
        name = auto_profile(w, h)
    if "/" in name or "\\" in name or ".." in name:
        die(f"--profile 은 profiles 폴더 안의 프로필 이름이다(경로가 아니다): {name!r}. 따로 만든 기준 파일은 score --baseline 으로 준다.")
    path = os.path.join(PROFILE_DIR, name + ".json")
    if not os.path.isfile(path):
        have = sorted(f[:-5] for f in os.listdir(PROFILE_DIR) if f.endswith(".json")) if os.path.isdir(PROFILE_DIR) else []
        die(f"프로필 '{name}' 이(가) 없다({path}). 고를 수 있는 것: auto" + "".join(", " + x for x in have)
            + ". 따로 만든 기준 파일은 score --baseline 으로, 안전 영역은 --safe-zone 으로 준다.")
    try:
        with open(path, encoding="utf-8") as f:
            return name, json.load(f)
    except (OSError, ValueError) as e:
        die(f"프로필 파일 {path} 을(를) 읽지 못했다({e}).")


STD_KEYS = ("standard", "value", "min", "max", "target", "tolerance", "width", "top", "bottom", "left", "right")


def has_std(x):
    """프로필 항목에 기준값이 있는가. {"standard": null, "why": …} 은 '기준 없음'이다.
    판정에 쓰는 값(STD_KEYS) 가운데 하나라도 null 이면 그 항목도 '기준 없음'으로 본다(null 과 수를 견주다 죽지 않게)."""
    return isinstance(x, dict) and not any(k in x and x[k] is None for k in STD_KEYS)


def resolve_safe_zone(a, W, H):
    """안전 영역 띠를 정한다: --safe-zone 이 있으면 그 값, 없으면 프로필의 safe_zone.
    (다섯 비율 또는 None, 프로필 이름)을 돌려준다. None 은 그 프로필에 안전 영역 기준이 없다는 뜻이다."""
    name = a.profile if a.profile not in (None, "auto") else auto_profile(W, H)
    if a.safe_zone:
        return parse_safe_zone(a.safe_zone), name
    name, prof = load_profile(name)
    z = prof.get("safe_zone")
    if not has_std(z):
        return None, name
    return (z["top"], z["bottom"], z["left"], z["right"], z.get("right_from", 0.0)), name


def parse_safe_zone(s):
    """'위,아래,왼쪽,오른쪽[,오른쪽 띠가 시작하는 높이]' 비율 → 다섯 값."""
    try:
        z = [float(v) for v in s.split(",")]
    except ValueError:
        z = []
    if len(z) not in (4, 5):
        die("--safe-zone 은 위,아래,왼쪽,오른쪽[,오른쪽 띠가 시작하는 높이] 비율이다. 예: 0.08,0.20,0.04,0.14,0.40")
    if any(v < 0 or v >= 1 for v in z) or z[0] + z[1] >= 1 or z[2] + z[3] >= 1:
        die("--safe-zone 값은 0 이상 1 미만의 비율이고, 위+아래와 왼쪽+오른쪽은 1보다 작아야 한다(화소 값이 아니다). 예: 0.08,0.20,0.04,0.14,0.40")
    return z[0], z[1], z[2], z[3], (z[4] if len(z) == 5 else 0.0)


def cmd_bbox(a):
    """영역 안의 글자(밝기로 가린 화소)가 영상 내내 차지한 범위. 안전 영역과 화면 가장자리를 넘는지 본다."""
    info = do_probe(a.video, md5=False)
    W, H = info["width"], info["height"]
    x0, y0, cw, ch = parse_roi(a.crop, W, H) if a.crop else (0, 0, W - W % 2, H - H % 2)
    if a.ink_min is None and a.ink_max is None:
        die("--ink-min(밝은 글자) 이나 --ink-max(어두운 글자) 가운데 하나를 준다.")
    lut = (f"if(gte(val,{int(a.ink_min)}),255,0)" if a.ink_min is not None else f"if(lte(val,{int(a.ink_max)}),255,0)")
    vf = f"crop={cw}:{ch}:{x0}:{y0},format=gray,lut=y='{lut}',erosion,bbox=min_val=128"   # erosion: 한두 화소짜리 티를 지운다
    rows, _ = frame_stats(a.video, vf, {"x1", "x2", "y1", "y2"})
    boxes = []
    for i, row in enumerate(rows):
        if all(k in row for k in ("x1", "x2", "y1", "y2")):
            # erosion 으로 줄어든 1px 를 되돌리고, 잰 영역 밖으로 나가지 않게 한다. x2·y2 는 글자의 마지막 화소(포함)다
            bx1, bx2 = max(x0, x0 + row["x1"] - 1), min(x0 + cw - 1, x0 + row["x2"] + 1)
            by1, by2 = max(y0, y0 + row["y1"] - 1), min(y0 + ch - 1, y0 + row["y2"] + 1)
            if (bx2 - bx1 + 1) * (by2 - by1 + 1) >= a.min_area:
                boxes.append({"frame": int(row.get("n", i)), "t": row["t"], "x1": int(bx1), "x2": int(bx2), "y1": int(by1), "y2": int(by2)})
    if not boxes:
        die("글자가 한 프레임도 잡히지 않았다. 밝기 기준과 영역을 확인한다(still --crop 으로 영역 안을 본다).")
    zone, prof_name = resolve_safe_zone(a, W, H)          # 프로필에 안전 영역 기준이 없으면 zone 은 None 이다
    lim = None
    if zone:
        top, bottom, left, right, right_from = zone
        lim = {"top": H * top, "bottom": H * (1 - bottom), "left": W * left, "right": W * (1 - right), "right_from": H * right_from}
    U = {"x1": min(b["x1"] for b in boxes), "x2": max(b["x2"] for b in boxes),
         "y1": min(b["y1"] for b in boxes), "y2": max(b["y2"] for b in boxes)}
    viol = {"위 띠": [], "아래 띠": [], "왼쪽 띠": [], "오른쪽 띠": [], "영역 가장자리": []}
    for b in boxes:
        if lim and b["y1"] < lim["top"]:
            viol["위 띠"].append((b, lim["top"] - b["y1"]))
        if lim and b["y2"] >= lim["bottom"]:              # y2·x2 는 글자의 마지막 화소(포함)다. 띠의 첫 줄에 걸려도 넘은 것이다
            viol["아래 띠"].append((b, b["y2"] - lim["bottom"] + 1))
        if lim and b["x1"] < lim["left"]:
            viol["왼쪽 띠"].append((b, lim["left"] - b["x1"]))
        if lim and b["x2"] >= lim["right"] and b["y2"] >= lim["right_from"]:
            viol["오른쪽 띠"].append((b, b["x2"] - lim["right"] + 1))
        if a.crop and (b["x1"] <= x0 or b["x2"] >= x0 + cw - 1 or b["y1"] <= y0 or b["y2"] >= y0 + ch - 1):
            viol["영역 가장자리"].append((b, 0))
    bw = lambda b: b["x2"] - b["x1"] + 1
    bh = lambda b: b["y2"] - b["y1"] + 1
    widest = max(boxes, key=bw)
    tallest = max(boxes, key=bh)
    # 글자가 없는 프레임은 줄이 나오지 않으므로 전체 프레임 수는 영상 정보에서 얻는다
    n_total = max(len(rows), int(info.get("frames") or 0) or int(round((info.get("duration") or 0) * (info.get("fps") or 30.0))))
    margin = {"left": U["x1"], "right": W - 1 - U["x2"], "top": U["y1"], "bottom": H - 1 - U["y2"]}
    k1080 = 1080.0 / W
    vertical_short = prof_name == "vertical-short"        # 폭 1080 기준 환산은 세로 숏폼 규칙(1080×1920)과 견줄 때만 뜻이 있다
    res = {"video": a.video, "size": [W, H], "roi": {"x": x0, "y": y0, "w": cw, "h": ch}, "frames": n_total, "frames_with_ink": len(boxes),
           "union": U, "margin_px": margin,
           "widest": {**widest, "w": bw(widest)}, "tallest": {**tallest, "h": bh(tallest)}}
    if vertical_short:
        res["scale_to_1080_wide"] = r(k1080, 3)
        res["at_1080_wide"] = {"widest_w": int(round(bw(widest) * k1080)), "tallest_h": int(round(bh(tallest) * k1080)),
                               "margin_left": int(round(margin["left"] * k1080)), "margin_right": int(round(margin["right"] * k1080))}
    res["safe_zone_px"] = {k: r(v, 1) for k, v in lim.items()} if lim else None
    res["violations"] = {k: {"frames": len(v), "first_t": r(v[0][0]["t"], 3), "worst_px": r(max(d for _, d in v), 1),
                             "worst_t": r(max(v, key=lambda q: q[1])[0]["t"], 3)} for k, v in viol.items() if v}
    res["profile"] = prof_name
    res["safe_zone_verdict"] = "judged" if lim else "none"
    if a.out:
        write_json(a.out, res)
    print(f"글자가 잡힌 프레임 {len(boxes)}/{n_total}. 영상 내내 차지한 범위 x {U['x1']}~{U['x2']} · y {U['y1']}~{U['y2']} "
          f"(화면 {W}×{H}). 가장자리까지 왼쪽 {margin['left']}px · 오른쪽 {margin['right']}px.")
    print(f"가장 넓은 프레임 {ts(widest['t'])} 폭 {bw(widest)}px(화면의 {bw(widest) / W * 100:.0f}%), "
          f"가장 높은 프레임 {ts(tallest['t'])} 높이 {bh(tallest)}px.")
    if vertical_short and abs(k1080 - 1) > 0.01:
        q = res["at_1080_wide"]
        print(f"이 영상은 폭이 {W}px 이다. 화소 값은 이 크기 기준이다. 폭 1080 기준으로 고치면(×{k1080:.2f}) "
              f"가장 넓은 폭 {q['widest_w']}px · 가장 높은 높이 {q['tallest_h']}px · 가장자리까지 왼쪽 {q['margin_left']}px · 오른쪽 {q['margin_right']}px. "
              "규칙의 화소 값(1080×1920 기준)과 견줄 때는 이 값을 쓴다. 비율(%)은 그대로 견줘도 된다.")
    if res["violations"]:
        for k, v in res["violations"].items():
            if k == "영역 가장자리":
                print(f"  주의  글자가 잰 영역의 가장자리에 닿은 프레임 {v['frames']}개(처음 {ts(v['first_t'])}). "
                      "영역을 넓혀 다시 잰다. 글자가 영역 밖으로 이어지거나 배경이 글자로 잡혔다.")
            else:
                print(f"  넘음  {k}: {v['frames']}프레임, 가장 크게 {v['worst_px']:.0f}px ({ts(v['worst_t'])}). still --at {v['worst_t']} --safe 로 본다.")
    else:
        print("안전 영역 띠와 잰 영역의 가장자리를 넘은 프레임 없음." if lim else "잰 영역의 가장자리에 닿은 프레임 없음.")
    if not lim:
        print(f"안전 영역: 기준 없음(프로필 {prof_name}). 범위만 냈고 띠를 넘었는지는 판정하지 않았다. "
              "띠가 정해져 있으면 --safe-zone 위,아래,왼쪽,오른쪽 으로 준다.")
    print("참고: 밝기로만 글자를 가린다. 배경에 글자만큼 밝은(어두운) 것이 있으면 그것도 범위에 든다. "
          "단색 배경에 자막만 얹은 시험 렌더에서 재는 것이 가장 정확하다.")


def cmd_roi(a):
    info = do_probe(a.video, md5=False)
    roi = parse_roi(a.crop, info["width"], info["height"])
    res = do_roi(a.video, info, roi, a.ink_min, a.ink_max, a.thr, fps_filter=a.fps)
    if a.out:
        write_json(a.out, res)
    print(roi_summary(res))
    if a.list:
        for e in res["events"]:
            print(f"  {ts(e['t'])}  프레임 {e['frame']}  교체 {e['anim_frames']}프레임  정점 {e['peak']}")


# ───────────────────────── 이미지: still / sheet / strip / compare ─────────────────────────

def cmd_still(a):
    info = do_probe(a.video, md5=False)
    W, H = info["width"], info["height"]
    fps = info.get("fps") or 30.0
    filters = []
    zone_note = None
    if a.safe:
        zone, prof_name = resolve_safe_zone(a, W, H)
        if zone:
            top, bottom, left, right, right_from = zone
            ry = int(H * right_from)
            filters += [f"drawbox=x=0:y=0:w={W}:h={int(H*top)}:color=red@0.28:t=fill",
                        f"drawbox=x=0:y={int(H*(1-bottom))}:w={W}:h={int(H*bottom)}:color=red@0.28:t=fill",
                        f"drawbox=x=0:y=0:w={int(W*left)}:h={H}:color=red@0.28:t=fill",
                        f"drawbox=x={int(W*(1-right))}:y={ry}:w={int(W*right)}:h={H-ry}:color=red@0.28:t=fill"]
        else:
            zone_note = (f"안전 영역: 기준 없음(프로필 {prof_name}). 띠를 그리지 않았다. "
                         "띠가 정해져 있으면 --safe-zone 위,아래,왼쪽,오른쪽 으로 준다.")
    if a.grid:
        step = a.grid_step
        for gx in range(step, W, step):
            major = gx % (step * 2) == 0
            filters.append(f"drawbox=x={gx}:y=0:w=1:h={H}:color=yellow@{0.75 if major else 0.35}:t=fill")
            if major:
                filters.append(label_filter(str(gx), 18, str(gx + 3), "4"))
        for gy in range(step, H, step):
            major = gy % (step * 2) == 0
            filters.append(f"drawbox=x=0:y={gy}:w={W}:h=1:color=yellow@{0.75 if major else 0.35}:t=fill")
            if major:
                filters.append(label_filter(str(gy), 18, "4", str(gy + 3)))
    if a.crop:
        x, y, w, h = parse_roi(a.crop, W, H)
        filters.append(f"crop={w}:{h}:{x}:{y}")
    if a.scale and a.scale != 1.0:
        filters.append(f"scale=iw*{a.scale}:-2:flags=lanczos")
    t0 = max(0.0, a.at - 0.5 / fps)
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{t0:.4f}", "-i", a.video, "-frames:v", "1"]
    if filters:
        cmd += ["-vf", ",".join(filters)]
    cmd += [a.out]
    need_time(info, a.at)
    run(cmd)
    need_file(a.out)
    print(f"{a.out}  ({ts(a.at)}, 프레임 {int(round(a.at*fps))})")
    if zone_note:
        print(zone_note)


def sheet_times(a, dur):
    if a.times:
        return [float(x) for x in a.times.split(",") if x.strip()]
    start = a.start or 0.0
    end = a.end if a.end else dur
    if a.every:
        out, cur = [], start
        while cur < end - 1e-6:
            out.append(cur)
            cur += a.every
        return out
    k = a.n or 24
    return [start + (end - start) * (i + 0.5) / k for i in range(k)]


def make_sheet(video, info, times, out, cols=6, cell_h=320, crop=None, label_prefix=""):
    fps = info.get("fps") or 30.0
    W, H = info["width"], info["height"]
    dur = info.get("duration") or 0
    snap = sorted({min(max(0, int(round(t * fps))), max(0, int(dur * fps) - 1)) for t in times})
    if not snap:
        die("뽑을 시각이 없다.")
    if len(snap) > 120:
        die("한 장에 120칸까지만 넣는다. 구간을 나눠 여러 장으로 뽑는다.")
    half = 0.5 / fps
    sel = "+".join(f"between(t,{f/fps-half+1e-4:.4f},{f/fps+half-1e-4:.4f})" for f in snap)
    chain = [f"select='{sel}'"]
    if crop:
        x, y, w, h = parse_roi(crop, W, H)
        chain.append(f"crop={w}:{h}:{x}:{y}")
    chain.append(f"scale=-2:{cell_h}:flags=area")
    chain.append(label_filter(label_prefix + "%{pts\\:hms}", 16, "4", "4"))
    rows_n = int(math.ceil(len(snap) / cols))
    chain.append(f"tile={cols}x{rows_n}:padding=4:margin=4:color=0x202020")
    run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", video, "-an", "-vf", ",".join(chain),
         "-frames:v", "1", out])
    need_file(out)
    return [f / fps for f in snap]


def cmd_sheet(a):
    info = do_probe(a.video, md5=False)
    times = sheet_times(a, info.get("duration") or 0)
    used = make_sheet(a.video, info, times, a.out, a.cols, a.cell_height, a.crop)
    print(f"{a.out}  {len(used)}칸: " + ", ".join(ts(t) for t in used[:12]) + (" …" if len(used) > 12 else ""))


def make_strip(video, info, at, before, after, out, crop=None, step=1, cell_w=None, cell_h=None,
               tag="", vertical=None):
    """연속 프레임 띠. 가로로 긴 영역(자막 줄 등)은 세로로 쌓아야 칸이 크게 보인다."""
    fps = info.get("fps") or 30.0
    W, H = info["width"], info["height"]
    f0 = max(0, int(round(at * fps)) - before * step)
    count = before + after + 1
    t0 = max(0.0, (f0 - 0.5) / fps)
    chain = []
    if step > 1:
        chain.append(f"select='not(mod(n,{step}))'")
    cw, ch = W, H
    if crop:
        x, y, cw, ch = parse_roi(crop, W, H)
        chain.append(f"crop={cw}:{ch}:{x}:{y}")
    if vertical is None:
        vertical = cw / ch >= 1.6
    if cell_w is None and cell_h is None:
        if vertical:
            cell_w = min(cw, 960)
        else:
            cell_w = min(cw, max(120, 3200 // count))     # 띠 전체 폭을 3200px 안쪽으로
    if cell_w is None:
        cell_w = int(round(cell_h * cw / ch))
    if cell_h is None:
        cell_h = int(round(cell_w * ch / cw))
    cell_w -= cell_w % 2
    cell_h -= cell_h % 2
    chain.append(f"scale={cell_w}:{cell_h}:flags=lanczos")
    mark = "%{eif\\:" + str(f0) + "+n*" + str(step) + "\\:d}"
    chain.append(label_filter((tag + " " if tag else "") + "f" + mark, 15, "3", "3"))
    chain.append((f"tile=1x{count}" if vertical else f"tile={count}x1") + ":padding=3:margin=3:color=0x202020")
    need_time(info, at)
    run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{t0:.4f}", "-i", video, "-an",
         "-vf", ",".join(chain), "-frames:v", "1", out])
    need_file(out)
    return f0, count, vertical, cell_w, cell_h


def cmd_strip(a):
    info = do_probe(a.video, md5=False)
    f0, count, vertical, _, _ = make_strip(a.video, info, a.at, a.before, a.after, a.out, a.crop, a.step,
                                           None, a.cell_height)
    fps = info.get("fps") or 30.0
    print(f"{a.out}  프레임 {f0}~{f0 + (count-1)*a.step} ({ts(f0/fps)}~), {count}칸, 간격 {a.step}프레임, "
          + ("위에서 아래로" if vertical else "왼쪽에서 오른쪽으로"))


def cmd_compare(a):
    ia, ib = do_probe(a.ours, md5=False), do_probe(a.ref, md5=False)
    d = tempfile.mkdtemp(prefix="skit_cmp_")
    try:
        pa, pb = os.path.join(d, "a.png"), os.path.join(d, "b.png")
        count = a.before + a.after + 1

        def size(info, crop):
            W, H = info["width"], info["height"]
            if crop:
                _, _, W, H = parse_roi(crop, W, H)
            return W, H

        (wa, ha), (wb, hb) = size(ia, a.ours_crop), size(ib, a.ref_crop)
        vertical = wa / ha >= 1.6
        if vertical:
            # 세로로 쌓은 두 띠를 좌우로 붙인다 → 칸 높이를 같게
            cell_h = int(min(ha, hb, 960 * ha / wa))
            make_strip(a.ours, ia, a.ours_at, a.before, a.after, pa, a.ours_crop, a.step, None, cell_h, "OURS", True)
            make_strip(a.ref, ib, a.ref_at, a.before, a.after, pb, a.ref_crop, a.step, None, cell_h, "REF", True)
            stack = "[0:v][1:v]hstack=inputs=2"
        else:
            # 가로로 늘어놓은 두 띠를 위아래로 붙인다 → 칸 폭을 같게
            cell_w = max(120, 3200 // count)
            make_strip(a.ours, ia, a.ours_at, a.before, a.after, pa, a.ours_crop, a.step, cell_w, None, "OURS", False)
            make_strip(a.ref, ib, a.ref_at, a.before, a.after, pb, a.ref_crop, a.step, cell_w, None, "REF", False)
            stack = "[0:v][1:v]vstack=inputs=2"
        run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", pa, "-i", pb, "-filter_complex", stack,
             "-frames:v", "1", a.out])
    finally:
        shutil.rmtree(d, ignore_errors=True)
    where = "왼쪽: 우리 / 오른쪽: 레퍼런스" if vertical else "위: 우리 / 아래: 레퍼런스"
    print(f"{a.out}  {where} — 우리 {ts(a.ours_at)}, 레퍼런스 {ts(a.ref_at)} 를 같은 상대 프레임으로 {count}칸")


# ───────────────────────── colors: 색과 면적 비율 ─────────────────────────

def _lab(rgb):
    def f(c):
        c /= 255.0
        return ((c + 0.055) / 1.055) ** 2.4 if c > 0.04045 else c / 12.92
    r_, g_, b_ = (f(float(c)) for c in rgb)
    x = (0.4124 * r_ + 0.3576 * g_ + 0.1805 * b_) / 0.95047
    y = 0.2126 * r_ + 0.7152 * g_ + 0.0722 * b_
    z = (0.0193 * r_ + 0.1192 * g_ + 0.9505 * b_) / 1.08883

    def g(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    return 116 * g(y) - 16, 500 * (g(x) - g(y)), 200 * (g(y) - g(z))


def hex_rgb(h_):
    h_ = h_.strip().lstrip("#")
    if len(h_) != 6:
        die(f"색은 #RRGGBB 로 적는다: {h_}")
    return tuple(int(h_[i:i + 2], 16) for i in (0, 2, 4))


def delta_e(a, b):
    la, lb = _lab(a), _lab(b)
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(la, lb)))


def do_colors(video, info, times, roi=None, k=6):
    """여러 프레임의 화소를 모아 대표 색 k개와 면적 비율을 낸다(5비트 히스토그램 + 가중 k-평균)."""
    fps = info.get("fps") or 30.0
    W, H = info["width"], info["height"]
    vf = ""
    if roi:
        x, y, w, h = roi
        vf = f"crop={w}:{h}:{x}:{y},"
        W, H = w, h
    sw = 54
    sh = max(2, int(round(sw * H / W)))
    vf += f"scale={sw}:{sh}:flags=area"
    hist = {}
    for t in times:
        raw, _ = run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(0.0, t - 0.5 / fps):.4f}", "-i", video,
                      "-frames:v", "1", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], binary=True)
        for i in range(0, len(raw) - 2, 3):
            key = (raw[i] >> 3, raw[i + 1] >> 3, raw[i + 2] >> 3)
            hist[key] = hist.get(key, 0) + 1
    if not hist:
        die("화소를 읽지 못했다.")
    pts = [((r_ * 8 + 4, g_ * 8 + 4, b_ * 8 + 4), n_) for (r_, g_, b_), n_ in hist.items()]
    total = sum(n_ for _, n_ in pts)
    k = max(1, min(k, len(pts)))
    cents = [max(pts, key=lambda x: x[1])[0]]              # 가장 많은 색에서 시작해, 먼 색을 차례로 고른다
    while len(cents) < k:
        cents.append(max(pts, key=lambda x: x[1] ** 0.5 * min(sum((a - b) ** 2 for a, b in zip(x[0], c)) for c in cents))[0])
    for _ in range(12):
        acc = [[0.0, 0.0, 0.0, 0] for _ in cents]
        for c, n_ in pts:
            j = min(range(len(cents)), key=lambda q: sum((a - b) ** 2 for a, b in zip(c, cents[q])))
            acc[j][0] += c[0] * n_; acc[j][1] += c[1] * n_; acc[j][2] += c[2] * n_; acc[j][3] += n_
        cents = [(a[0] / a[3], a[1] / a[3], a[2] / a[3]) if a[3] else c for a, c in zip(acc, cents)]
    out = []
    for a, c in zip(acc, cents):
        if a[3]:
            rgb = tuple(int(round(min(255, max(0, v)))) for v in c)
            lum = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
            out.append({"hex": "#%02X%02X%02X" % rgb, "share": round(a[3] / total, 3), "luma": round(lum, 1)})
    out.sort(key=lambda x: -x["share"])
    dark = sum(n_ for c, n_ in pts if 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2] < 32) / total
    bright = sum(n_ for c, n_ in pts if 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2] > 220) / total
    return {"frames": len(times), "times": [r(t, 2) for t in times], "colors": out,
            "near_black_share": round(dark, 3), "near_white_share": round(bright, 3)}


def cmd_layout(a):
    """화면의 어디에 글·그림(윤곽이 있는 것)이 놓이는지 영상 전체를 겹쳐서 본다."""
    info = do_probe(a.video, md5=False)
    dur = info.get("duration") or 0
    if dur <= 0:
        die("영상 길이를 알 수 없다.")
    gw, gh = 108, 192
    every = a.every or max(0.25, dur / 120.0)
    raw, _ = run(["ffmpeg", "-nostdin", "-v", "error", "-i", a.video, "-an", "-vf",
                  f"fps={1.0 / every:.4f},scale={gw}:{gh}:flags=area,format=gray", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                 binary=True)
    n = gw * gh
    frames = [raw[i * n:(i + 1) * n] for i in range(len(raw) // n)]
    if len(frames) < 4:
        die("프레임을 충분히 읽지 못했다.")
    thr = a.thr
    heat = [0] * n
    for fr in frames:
        for y in range(gh - 1):
            o = y * gw
            row, nxt = fr[o:o + gw], fr[o + gw:o + 2 * gw]
            for x in range(gw - 1):
                v = row[x]
                if abs(v - row[x + 1]) + abs(v - nxt[x]) >= thr:
                    heat[o + x] += 1
    total = float(sum(heat)) or 1.0
    k = float(len(frames))
    bands = []
    for b in range(5):
        y0, y1 = gh * b // 5, gh * (b + 1) // 5
        bands.append(r(sum(heat[y * gw + x] for y in range(y0, y1) for x in range(gw)) / total, 3))
    cols = []
    for c in range(3):
        x0, x1 = gw * c // 3, gw * (c + 1) // 3
        cols.append(r(sum(heat[y * gw + x] for y in range(gh) for x in range(x0, x1)) / total, 3))
    fixed = sum(h for h in heat if h / k >= 0.5) / total            # 표본의 절반 이상에서 같은 자리에 있던 윤곽
    occupied = sum(1 for h in heat if h / k >= 0.1) / float(n)
    cy = sum((i // gw) * h for i, h in enumerate(heat)) / total / gh
    cx = sum((i % gw) * h for i, h in enumerate(heat)) / total / gw
    res = {"file": a.video, "samples": len(frames), "every": r(every, 3), "threshold": thr,
           "vertical_fifths": bands, "horizontal_thirds": cols, "center": [r(cx, 3), r(cy, 3)],
           "fixed_share": r(fixed, 3), "occupied_share": r(occupied, 3)}
    names = ["맨 위 20%", "20~40%", "40~60%", "60~80%", "맨 아래 20%"]
    print(f"{len(frames)}장을 겹쳤다({every:.2f}초 간격). 윤곽(글자·도형·그림의 가장자리)이 놓인 곳:")
    print("  세로: " + ", ".join(f"{nm} {round(v * 100)}%" for nm, v in zip(names, bands)))
    print(f"  가로: 왼쪽 {round(cols[0] * 100)}%, 가운데 {round(cols[1] * 100)}%, 오른쪽 {round(cols[2] * 100)}%"
          f"   무게 중심 ({round(cx * 100)}%, {round(cy * 100)}%)")
    print(f"  늘 같은 자리에 있는 윤곽 {round(fixed * 100)}% (표본의 절반 이상에서 같은 화소. 높을수록 장면마다 배치가 같다)")
    print(f"  한 번이라도 쓰인 화면 면적 {round(occupied * 100)}%")
    print("  실사 영상은 화면 전체에 윤곽이 있어 이 값의 뜻이 약하다. 그래픽·자막 배치를 볼 때 쓴다.")
    if a.out:
        peak = max(heat) or 1
        img = bytes(min(255, int(255 * (h / peak) ** 0.6)) for h in heat)
        vf = (f"scale={gw * 5}:{gh * 5}:flags=neighbor,pseudocolor=preset=inferno,"
              f"drawgrid=w=iw:h=ih/5:t=1:c=white@0.35")
        proc = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray",
                               "-s", f"{gw}x{gh}", "-i", "-", "-vf", vf, "-frames:v", "1", a.out],
                              input=img, capture_output=True, timeout=120)
        if proc.returncode != 0:
            die("그림을 만들지 못했다: " + proc.stderr.decode("utf-8", "replace")[-300:])
        need_file(a.out)
        print(f"{a.out}  (밝을수록 자주 쓰인 자리, 가로선은 세로 20% 눈금)")
    if a.json:
        write_json(a.json, res)


def cmd_colors(a):
    if a.delta:
        c1, c2 = hex_rgb(a.delta[0]), hex_rgb(a.delta[1])
        d = delta_e(c1, c2)
        print(f"ΔE(CIE76) {d:.1f}  " + ("허용 오차 5 이하" if d <= 5 else "허용 오차 5 초과"))
        return
    if not a.video:
        die("영상 경로를 준다(또는 --delta 색1 색2).")
    info = do_probe(a.video, md5=False)
    dur = info.get("duration") or 0
    if a.at:
        times = [float(x) for x in a.at.split(",")]
    else:
        times = [dur * (i + 0.5) / a.n for i in range(a.n)]
    roi = parse_roi(a.crop, info["width"], info["height"]) if a.crop else None
    res = do_colors(a.video, info, times, roi, a.k)
    print(f"프레임 {res['frames']}장" + (f", 영역 {a.crop}" if a.crop else ", 화면 전체")
          + f" · 거의 검정 {round(res['near_black_share']*100, 1)}% · 거의 흰색 {round(res['near_white_share']*100, 1)}%")
    for c in res["colors"]:
        print(f"  {c['hex']}  {c['share']*100:5.1f}%  밝기 {c['luma']}")
    if a.swatch:
        cols = res["colors"]
        ins, lab = [], []
        for i, c in enumerate(cols):
            wpx = max(24, int(round(960 * c["share"])))
            wpx += wpx % 2
            ins += ["-f", "lavfi", "-i", f"color=c=0x{c['hex'][1:]}:s={wpx}x120"]
            lab.append(f"[{i}:v]")
        fc = "".join(lab) + f"hstack=inputs={len(cols)}" if len(cols) > 1 else "[0:v]null"
        run(["ffmpeg", "-nostdin", "-v", "error", "-y"] + ins + ["-filter_complex", fc, "-frames:v", "1", a.swatch])
        print(f"색 띠: {a.swatch} (폭 = 면적 비율)")
    if a.out:
        write_json(a.out, res)


# ───────────────────────── track: 움직임 재기 ─────────────────────────

EASINGS = {
    "linear": lambda t: t,
    "power1.out": lambda t: 1 - (1 - t) ** 2,
    "power2.out": lambda t: 1 - (1 - t) ** 3,
    "power3.out": lambda t: 1 - (1 - t) ** 4,
    "power4.out": lambda t: 1 - (1 - t) ** 5,
    "expo.out": lambda t: 1.0 if t >= 1 else 1 - 2 ** (-10 * t),
    "sine.out": lambda t: math.sin(t * math.pi / 2),
    "back.out(1.2)": lambda t: 1 + 2.2 * (t - 1) ** 3 + 1.2 * (t - 1) ** 2,
    "back.out(1.7)": lambda t: 1 + 2.70158 * (t - 1) ** 3 + 1.70158 * (t - 1) ** 2,
    "back.out(2.5)": lambda t: 1 + 3.5 * (t - 1) ** 3 + 2.5 * (t - 1) ** 2,
    "back.out(3.5)": lambda t: 1 + 4.5 * (t - 1) ** 3 + 3.5 * (t - 1) ** 2,
    "power2.in": lambda t: t ** 3,
    "power2.inOut": lambda t: 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2,
}


def fit_easing(vals, n_settle):
    """vals: 등장 프레임부터의 값. n_settle: 눈에 보이는 변화가 끝난 프레임 수.
    감속이 강한 이징은 꼬리가 1px 아래라 길이가 짧게 잡히므로, 길이를 몇 프레임 늘려 가며 같이 맞춘다."""
    end = vals[-1] if len(vals) <= n_settle + 1 else statistics.median(vals[n_settle:])
    span = end - vals[0]
    if n_settle < 2 or abs(span) < 1e-9:
        return []
    best = {}
    for n in range(n_settle, min(n_settle + 4, len(vals) - 1) + 1):
        if n < 3:
            continue
        prog = [(v - vals[0]) / span for v in vals[:n + 1]]
        for name, fn in EASINGS.items():
            err = math.sqrt(sum((prog[j] - fn(j / n)) ** 2 for j in range(n + 1)) / (n + 1))
            if name not in best or err < best[name][0]:
                best[name] = (round(err, 3), n)
    out = sorted((err, name, n) for name, (err, n) in best.items())
    return out[:3]


def do_track(video, info, at, roi, before=3, after=14, ink_min=None, ink_max=None, diff=False, diff_thr=28,
             keep_bg=False):
    """--at 프레임에 등장하는 요소 하나의 상자(위치·크기)와 불투명도를 프레임별로 잰다."""
    fps = info.get("fps") or 30.0
    x0, y0, w, h = roi
    at_frame = int(round(at * fps))
    f0 = max(0, at_frame - before)
    before = at_frame - f0
    count = before + after + 1
    scale = 1.0
    vf = f"crop={w}:{h}:{x0}:{y0},format=gray"
    if w * h > 420000:                                   # 순수 파이썬이라 화소 수를 제한한다
        scale = math.sqrt(420000.0 / (w * h))
        w2, h2 = max(2, int(w * scale)), max(2, int(h * scale))
        vf += f",scale={w2}:{h2}:flags=area"
    else:
        w2, h2 = w, h
    raw, _ = run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(0.0, (f0 - 0.5) / fps):.4f}", "-i", video,
                  "-an", "-frames:v", str(count), "-vf", vf, "-f", "rawvideo", "-pix_fmt", "gray", "-"], binary=True)
    n = w2 * h2
    got = len(raw) // n
    if got < before + 3:
        die("프레임을 읽지 못했다(시각과 영역을 확인한다).")
    frames = [raw[i * n:(i + 1) * n] for i in range(got)]
    last = frames[-1]
    light, bg_lum, txt_lum = True, None, None
    if diff:
        base = frames[0]
        masks = [bytes(1 if abs(fr[i] - base[i]) >= diff_thr else 0 for i in range(n)) for fr in frames]
        mode = "첫 프레임과의 차이"
    else:
        c1, c2 = float(min(last)), float(max(last))
        if c2 - c1 < 8:
            die("영역이 거의 한 색이다. 자리 잡은 프레임이 범위 끝에 오도록 --after 를 늘리거나 영역을 고친다.")
        for _ in range(12):                              # 마지막(자리 잡은) 프레임을 밝은 쪽·어두운 쪽으로 가른다
            mid = (c1 + c2) / 2
            a_ = [v for v in last if v <= mid]
            b_ = [v for v in last if v > mid]
            if not a_ or not b_:
                break
            c1, c2 = sum(a_) / len(a_), sum(b_) / len(b_)
        mid = (c1 + c2) / 2
        if ink_min is None and ink_max is None:
            # 반투명으로 들어오는 첫 프레임도 잡히게, 배경 쪽에서 30% 지점을 문턱으로 쓴다.
            if sum(1 for v in last if v > mid) <= n / 2:
                ink_min = int(c1 + 0.3 * (c2 - c1))
            else:
                ink_max = int(c2 - 0.3 * (c2 - c1))
        if ink_min is not None:
            table = bytes(1 if v >= ink_min else 0 for v in range(256))
            mode, bg_lum, txt_lum = f"밝기 {ink_min} 이상", c1, c2
        else:
            table = bytes(1 if v <= ink_max else 0 for v in range(256))
            mode, light, bg_lum, txt_lum = f"밝기 {ink_max} 이하", False, c2, c1
        masks = [fr.translate(table) for fr in frames]
        if before >= 1 and not keep_bg:
            # 범위 내내 켜져 있는 화소(로고, 고정 문구 같은 배경)는 대상에서 뺀다.
            always = bytearray(masks[0])
            for m in masks[1:]:
                always = bytearray(a_ & b_ for a_, b_ in zip(always, m))
            if sum(always):
                keep = bytes(0 if v else 1 for v in always)
                masks = [bytes(a_ & b_ for a_, b_ in zip(m, keep)) for m in masks]
                mode += f", 내내 켜진 화소 {sum(always)}개 제외"
    final_ink = sum(masks[-1])
    if final_ink < 12:
        die("마지막 프레임에 대상이 잡히지 않았다. --ink-min / --ink-max / --diff 와 영역을 확인한다.")
    rows = []
    for k, (fr, m) in enumerate(zip(frames, masks)):
        ink = sum(m)
        row = {"frame": f0 + k, "ink": ink, "before": k < before}
        if ink >= max(6, final_ink * 0.03):
            ys = [yy for yy in range(h2) if 1 in m[yy * w2:(yy + 1) * w2]]
            xs = [xx for xx in range(w2) if 1 in m[xx::w2]]
            bx0, bx1, by0, by1 = xs[0], xs[-1], ys[0], ys[-1]
            row.update({"x": round(x0 + bx0 / scale, 1), "y": round(y0 + by0 / scale, 1),
                        "w": round((bx1 - bx0 + 1) / scale, 1), "h": round((by1 - by0 + 1) / scale, 1),
                        "cx": round(x0 + (bx0 + bx1 + 1) / 2 / scale, 1), "cy": round(y0 + (by0 + by1 + 1) / 2 / scale, 1)})
            edge = [nm for nm, hit in (("왼쪽", bx0 == 0), ("오른쪽", bx1 == w2 - 1), ("위", by0 == 0),
                                       ("아래", by1 == h2 - 1)) if hit]
            if edge:
                row["edge"] = edge
            if txt_lum is not None and abs(txt_lum - bg_lum) > 1:
                px = sorted(fr[i] for i in range(n) if m[i])
                tip = px[int(len(px) * 0.9)] if light else px[int(len(px) * 0.1)]
                row["alpha"] = round(max(0.0, min(1.0, (tip - bg_lum) / (txt_lum - bg_lum))), 2)
        rows.append(row)

    res = {"video": os.path.abspath(video), "roi": {"x": x0, "y": y0, "w": w, "h": h}, "mode": mode,
           "scale": round(scale, 3), "fps": fps, "at_frame": at_frame, "frames": rows, "series": {}, "notes": []}
    seen = [r_ for r_ in rows if "w" in r_ and not r_["before"]]
    if len(seen) < 3:
        res["notes"].append("--at 뒤로 대상이 잡힌 프레임이 3개 미만이다. 시각, 범위(--after), 판정 방식을 고친다.")
        return res
    res["appear_frame"] = seen[0]["frame"]
    if any("w" in r_ for r_ in rows if r_["before"]):
        res["notes"].append("--at 앞 프레임에도 무언가 잡혔다(앞 자막이나 다른 요소). 분석은 --at 프레임부터 한다.")
    edges = sorted({e for r_ in seen for e in r_.get("edge", [])})
    if len(edges) >= 3:
        res["flooded"] = True
        res["notes"].append("영역의 가장자리 " + str(len(edges)) + "곳에 대상이 닿았다. 배경이 대상으로 같이 잡힌 것이다. "
                            "아래 값은 믿지 않는다. --ink-min / --ink-max 로 글자 밝기를 직접 주거나, 배경이 멈춰 있으면 "
                            "--diff 를 쓰고, 실사처럼 배경이 글자와 비슷하게 밝으면 연속 프레임 띠에서 눈으로 잰다.")
    elif edges:
        res["notes"].append("대상이 영역의 " + "·".join(edges) + " 가장자리에 닿았다. 움직이는 범위가 다 들어오게 영역을 "
                            "넓히지 않으면 값이 잘린다(옆 낱말이 닿은 것이면 그쪽은 좁힌다).")
    unsettled = []

    def settle(key, tol_abs):
        vals = [(r_["frame"], r_[key]) for r_ in seen]
        end = statistics.median(v for _, v in vals[-3:])
        st = vals[0][1]
        k_settle = vals[-1][0]
        if abs(vals[-1][1] - end) > tol_abs:
            unsettled.append(key)                       # 범위 끝까지 값이 흔들린다
        else:
            for fr_no, v in reversed(vals):
                if abs(v - end) > tol_abs:
                    break
                k_settle = fr_no
        seq = [v for fr_no, v in vals if fr_no <= k_settle]
        allv = [v for _, v in vals]
        over = 0.0
        if abs(end - st) >= 2 * tol_abs:
            sign = 1 if end >= st else -1
            peak = max((v for _, v in vals), key=lambda v: (v - st) * sign)
            over = max(0.0, (peak - end) * sign / abs(end - st))
        return {"start": st, "end": round(end, 1), "delta": round(end - st, 1), "settle_frame": k_settle,
                "frames": k_settle - vals[0][0], "overshoot": round(over, 3),
                "values": seq,
                "easing": [{"name": nm, "error": er, "frames": n_} for er, nm, n_ in fit_easing(allv, len(seq) - 1)]}

    res["series"]["cx"] = settle("cx", 1.5)
    res["series"]["cy"] = settle("cy", 1.5)
    for key in ("h", "w"):
        x = settle(key, 2.0)
        x["scale_from"] = round(x["start"] / x["end"], 3) if x["end"] else None
        res["series"][key] = x
    al = [(r_["frame"], r_["alpha"]) for r_ in seen if "alpha" in r_]
    if al:
        full = next((fr_no for fr_no, v in al if v >= 0.92), None)
        res["series"]["alpha"] = {"start": al[0][1], "full_frame": full,
                                  "frames": (full - res["appear_frame"] + 1) if full is not None else None,
                                  "values": [v for _, v in al[:8]]}
    if unsettled:
        res["notes"].append("범위 끝까지 값이 자리 잡지 않았다(" + ", ".join(unsettled) + "). --after 를 늘리거나, "
                            "다른 요소가 영역에 들어오지 않게 영역을 좁힌다.")
    moving = [res["series"][k_]["settle_frame"] for k_ in ("cx", "cy", "h", "w")
              if abs(res["series"][k_]["delta"]) >= 4]
    if moving and max(moving) - min(moving) >= 3:
        res["notes"].append("위치·크기 값이 서로 다른 프레임에 자리 잡는다. 폭이나 가로 위치만 뒤늦게 바뀌면 옆 낱말이 "
                            "영역에 들어온 것이다. 그 낱말만 들어가게 영역을 좁히거나 묶음의 마지막 낱말을 잰다.")
    return res


def track_summary(res):
    fps = res["fps"]
    L = [f"판정 방식: {res['mode']}" + (f", 축소 {res['scale']}배로 잼" if res["scale"] != 1 else "")]
    for nt in res["notes"]:
        L.append("주의: " + nt)
    if "appear_frame" not in res or res.get("flooded"):
        return "\n".join(L)
    S = res["series"]
    L.append(f"처음 잡힌 프레임 f{res['appear_frame']} ({ts(res['appear_frame'] / fps)})"
             + ("" if res["appear_frame"] == res["at_frame"] else f" — 준 시각(f{res['at_frame']})보다 {res['appear_frame'] - res['at_frame']}프레임 뒤")
             + ". 불투명도 30%쯤부터 잡힌다. 옅게 시작하는 등장은 띠(strip)에서 1~2프레임 먼저 보일 수 있다.")

    def fit_text(x):
        e = x["easing"]
        if not e:
            return ", 프레임이 적어 이징은 가릴 수 없음"
        t = f", 가까운 표현 {e[0]['frames']}프레임 {e[0]['name']}(오차 {e[0]['error']})"
        if len(e) > 1:
            t += f" · 다음 {e[1]['frames']}프레임 {e[1]['name']}({e[1]['error']})"
        if e[0]["error"] > 0.08:
            t += " → 오차가 커서 이름 대신 프레임별 값을 쓴다: " + " → ".join(str(v) for v in x["values"])
        return t

    moved = False
    for key, name in (("cy", "세로 위치"), ("cx", "가로 위치")):
        x = S[key]
        if abs(x["delta"]) >= 2:
            moved = True
            way = ("아래로" if x["delta"] > 0 else "위로") if key == "cy" else ("오른쪽으로" if x["delta"] > 0 else "왼쪽으로")
            L.append(f"{name}(상자 중심): {x['start']} → {x['end']}px ({abs(x['delta'])}px {way}), "
                     f"눈에 보이는 변화 {x['frames']}프레임({x['frames']/fps:.2f}초)"
                     + (f", 넘침 {round(x['overshoot']*100)}%" if x["overshoot"] >= 0.03 else "") + fit_text(x))
    x = S["h"]
    if x.get("scale_from") and abs(1 - x["scale_from"]) >= 0.04:
        moved = True
        L.append(f"크기(높이 기준): {round(x['scale_from']*100)}% → 100% ({x['start']} → {x['end']}px), "
                 f"눈에 보이는 변화 {x['frames']}프레임({x['frames']/fps:.2f}초)"
                 + (f", 넘침 {round(x['overshoot']*100)}%" if x["overshoot"] >= 0.03 else "") + fit_text(x))
        L.append("  크기가 변하면 상자 중심도 같이 움직인다. 위치 이동량은 크기 변화분을 빼고 읽는다.")
        if "alpha" in S and (S["alpha"]["frames"] is None or S["alpha"]["frames"] > 1):
            L.append("  페이드와 크기 변화가 함께 있다. 옅은 첫 프레임에서는 글자 가장자리가 밝기 기준을 못 넘어 상자가 실제보다 작게 잡히므로, "
                     "위의 시작 크기는 실제보다 작게 나온 값이다(하한으로 읽는다). 밝기 기준을 글자 밝기의 절반쯤으로 낮춰(--ink-min 120~130) "
                     "다시 재면 실제에 가까워진다. 스타일 값이나 레퍼런스와 견줄 때는 이 한 숫자가 아니라, 같은 명령·같은 기준으로 잰 프레임별 표끼리 견준다.")
    if "alpha" in S:
        al = S["alpha"]
        if al["frames"] is None:
            L.append(f"불투명도 가늠: 범위 안에서 다 차지 않음 ({' → '.join(str(v) for v in al['values'])})")
        elif al["frames"] <= 1:
            L.append("불투명도 가늠: 첫 프레임부터 다 참(페이드 없음)")
        else:
            L.append(f"불투명도 가늠: {al['frames']}프레임에 걸쳐 참 ({' → '.join(str(v) for v in al['values'][:al['frames']])}) — 30% 미만은 잡히지 않는다")
    if moved:
        big = max(abs(S["cy"]["delta"]), abs(S["cx"]["delta"]), abs(1 - (S["h"].get("scale_from") or 1)) * S["h"]["end"])
        L.append("눈에 보이는가: " + ("보인다" if big >= 6 else "거의 안 보인다(변화가 6px 미만)") + f" (가장 큰 변화 {round(big)}px)")
    elif "alpha" in S and (S["alpha"]["frames"] or 9) <= 1:
        L.append("위치·크기 변화가 2px/4% 미만이고 페이드도 없다 → 즉시 등장. 연속 프레임 띠로 한 번 더 확인한다.")
    if moved:
        L.append("(길이, 이징) 쌍은 프레임별 값을 재현하는 표현 가운데 하나다. 구현한 뒤 같은 명령으로 다시 재서 "
                 "프레임별 값이 ±4px, ±1프레임 안인지로 맞춘다.")
    return "\n".join(L)


def cmd_track(a):
    info = do_probe(a.video, md5=False)
    roi = parse_roi(a.crop, info["width"], info["height"])
    res = do_track(a.video, info, a.at, roi, a.before, a.after, a.ink_min, a.ink_max, a.diff, a.diff_thr, a.keep_bg)
    print("프레임    글자량   불투명  x       y       w      h      중심x   중심y")
    for r_ in res["frames"]:
        mark = " " if r_["before"] else "*" if r_["frame"] == res["at_frame"] else " "
        if "w" in r_:
            print(f"{mark}f{r_['frame']:<6} {r_['ink']:<8} {str(r_.get('alpha', '-')):<7} {r_['x']:<7} {r_['y']:<7} {r_['w']:<6} {r_['h']:<6} {r_['cx']:<7} {r_['cy']}")
        else:
            print(f"{mark}f{r_['frame']:<6} {r_['ink']:<8} (대상 없음)")
    print(track_summary(res))
    if a.out:
        write_json(a.out, res)
    if a.strip:
        make_strip(a.video, info, a.at, a.before, a.after, a.strip, a.crop)
        print(f"연속 프레임 띠: {a.strip}")


# ───────────────────────── contrast ─────────────────────────

def _lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


_LIN = [_lin(i) for i in range(256)]


def rel_lum(rgb):
    return 0.2126 * _LIN[rgb[0]] + 0.7152 * _LIN[rgb[1]] + 0.0722 * _LIN[rgb[2]]


def ratio(l1, l2):
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _dilate(mask, w, h, rad):
    """이진 마스크를 정사각 창(반지름 rad)으로 넓힌다. 누적합으로 O(n)."""
    tmp = bytearray(w * h)
    for yy in range(h):
        row = mask[yy * w:(yy + 1) * w]
        pre = [0] * (w + 1)
        for xx in range(w):
            pre[xx + 1] = pre[xx] + row[xx]
        base = yy * w
        for xx in range(w):
            lo, hi = max(0, xx - rad), min(w, xx + rad + 1)
            tmp[base + xx] = 1 if pre[hi] - pre[lo] else 0
    out = bytearray(w * h)
    for xx in range(w):
        pre = [0] * (h + 1)
        for yy in range(h):
            pre[yy + 1] = pre[yy] + tmp[yy * w + xx]
        for yy in range(h):
            lo, hi = max(0, yy - rad), min(h, yy + rad + 1)
            out[yy * w + xx] = 1 if pre[hi] - pre[lo] else 0
    return out


def do_contrast(video, at, roi, info, text=None):
    fps = info.get("fps") or 30.0
    x, y, w, h = roi
    scale = 1.0
    vf = f"crop={w}:{h}:{x}:{y}"
    if w * h > 200000:
        scale = math.sqrt(200000.0 / (w * h))
        w, h = max(2, int(w * scale)), max(2, int(h * scale))
        vf += f",scale={w}:{h}:flags=neighbor"
    raw, _ = run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(0.0, at - 0.5/fps):.4f}", "-i", video,
                  "-frames:v", "1", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], binary=True)
    n = w * h
    if len(raw) < n * 3:
        die("영역 화소를 읽지 못했다.")
    lum8 = [(raw[i * 3] * 54 + raw[i * 3 + 1] * 183 + raw[i * 3 + 2] * 19) >> 8 for i in range(n)]
    c1, c2 = float(min(lum8)), float(max(lum8))
    if c2 - c1 < 8:
        return {"at": at, "roi": {"x": roi[0], "y": roi[1], "w": roi[2], "h": roi[3]},
                "error": "영역이 거의 한 색이다(글자가 없는 프레임이거나 영역이 빗나갔다)."}
    for _ in range(12):
        mid = (c1 + c2) / 2.0
        a_ = [v for v in lum8 if v <= mid]
        b_ = [v for v in lum8 if v > mid]
        if not a_ or not b_:
            break
        c1, c2 = sum(a_) / len(a_), sum(b_) / len(b_)
    mid = (c1 + c2) / 2.0
    dark_n = sum(1 for v in lum8 if v <= mid)
    if text == "light":
        text_is_light = True
    elif text == "dark":
        text_is_light = False
    else:
        text_is_light = (n - dark_n) <= dark_n      # 적은 쪽을 글자로 본다
    mask = bytearray(1 if ((v > mid) == text_is_light) else 0 for v in lum8)
    ink = sum(mask)
    near, far = _dilate(mask, w, h, max(1, int(round(2 * scale)))), _dilate(mask, w, h, max(4, int(round(12 * scale))))
    ring = [i for i in range(n) if far[i] and not near[i]]
    if len(ring) < 30:
        ring = [i for i in range(n) if not mask[i]]
    # 글자 색: 경계의 섞인 화소를 빼려고 글자 무리 가운데 더 극단적인 절반만 쓴다.
    tpix = sorted((i for i in range(n) if mask[i]), key=lambda i: lum8[i], reverse=text_is_light)
    core = tpix[:max(1, len(tpix) // 2)]

    def med_rgb(idx):
        return tuple(int(statistics.median(raw[i * 3 + c] for i in idx)) for c in range(3))

    t_rgb, b_rgb = med_rgb(core), med_rgb(ring)
    t_l = rel_lum(t_rgb)
    ring_l = sorted(rel_lum((raw[i * 3], raw[i * 3 + 1], raw[i * 3 + 2])) for i in ring)
    # 글자에 가장 가까운 밝기의 배경 10%
    worst_l = pct(ring_l, 90) if text_is_light else pct(ring_l, 10)
    res = {"at": at, "roi": {"x": roi[0], "y": roi[1], "w": roi[2], "h": roi[3]},
           "text": "light" if text_is_light else "dark",
           "text_hex": "#%02X%02X%02X" % t_rgb, "background_hex": "#%02X%02X%02X" % b_rgb,
           "ink_share": r(ink / n, 3), "ratio_typical": r(ratio(t_l, rel_lum(b_rgb)), 2),
           "ratio_worst10": r(ratio(t_l, worst_l), 2)}
    res["verdict"] = ("pass" if res["ratio_worst10"] >= 4.5 else
                      "warn" if res["ratio_typical"] >= 4.5 else "fail")
    return res


def cmd_contrast(a):
    info = do_probe(a.video, md5=False)
    roi = parse_roi(a.crop, info["width"], info["height"])
    out = []
    for at in [float(x) for x in a.at.split(",")]:
        res = do_contrast(a.video, at, roi, info, a.text)
        out.append(res)
        if "error" in res:
            print(f"{ts(at)}  측정 안 됨: {res['error']}")
        else:
            mark = {"pass": "통과", "warn": "주의", "fail": "미달"}[res["verdict"]]
            print(f"{ts(at)}  대비 {res['ratio_typical']}:1 (가장 불리한 10% {res['ratio_worst10']}:1)  "
                  f"글자 {res['text_hex']} / 바로 뒤 배경 {res['background_hex']}  글자 면적 {round(res['ink_share']*100)}%  → {mark}")
            if res["ink_share"] < 0.02 or res["ink_share"] > 0.6:
                print("    주의: 글자로 잡힌 면적이 " + ("거의 없다" if res["ink_share"] < 0.02 else "절반을 넘는다")
                      + ". 영역이 글자 한 덩어리를 감싸는지 still --crop 으로 확인한다(글이 없는 곳을 재면 값이 뜻이 없다).")
    if a.out:
        write_json(a.out, out)


# ───────────────────────── onsets / sync ─────────────────────────

SKIPPED_SUMMARY = [0]      # load_times 가 뺀 요약 자막(@) 수. sync 가 읽어서 알린다


def load_times(path, prefer="start", caption_mode="stack"):
    """여러 모양의 JSON에서 (시각, 글자) 목록을 뽑는다.
    받는 모양: [0.1, 0.5], [{"t":..}|{"start":..}|{"time":..}], {"words":[..]}, {"events":[..]}, {"groups":[..]}(자막 표),
    {"segments":[{"words":[..]}]}(Whisper/WhisperX), {"speech_onsets_from_pauses":[..]}"""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    def from_list(lst):
        out = []
        for it in lst:
            if isinstance(it, (int, float)):
                out.append((float(it), ""))
            elif isinstance(it, dict):
                if it.get("kind") == "vanish":              # roi 가 본 '글자가 사라진 순간'은 자막 등장이 아니다
                    continue
                if it.get("kind") == "summary":             # 요약 자막(@시작-끝)은 시각을 사람이 정했다. 낱말 싱크와 견줄 대상이 아니다
                    SKIPPED_SUMMARY[0] += 1
                    continue
                tt = None
                if prefer == "speech" and isinstance(it.get("speech"), list) and it["speech"] \
                        and isinstance(it["speech"][0], (int, float)):
                    tt = float(it["speech"][0])             # 장면 타임라인: 장면 시작이 아니라 말소리 시작
                for k in (prefer, "t", "start", "time", "onset"):
                    if tt is None and k in it and isinstance(it[k], (int, float)):
                        tt = float(it[k])
                if tt is None and isinstance(it.get("speech"), list) and it["speech"]:
                    tt = float(it["speech"][0])
                if tt is not None:
                    out.append((tt, str(it.get("word") or it.get("w") or it.get("text") or it.get("caption") or "").strip()))
        return out

    if isinstance(data, list):
        return from_list(data)
    if isinstance(data, dict):
        if isinstance(data.get("segments"), list):
            words = []
            for seg in data["segments"]:
                words += seg.get("words") or []
            if words:
                return from_list(words)
            return from_list(data["segments"])
        if isinstance(data.get("groups"), list):          # captions.py 의 자막 표: 낱말이 뜨는 시각(없으면 묶음 시작)
            fps = float(data.get("fps") or 30.0)
            out = []
            for g in data["groups"]:
                ws = g.get("words") or []
                if g.get("summary"):
                    SKIPPED_SUMMARY[0] += 1
                    continue
                if caption_mode == "group" and isinstance(g.get("start_frame", g.get("start")), (int, float)):
                    tt = g["start_frame"] / fps if isinstance(g.get("start_frame"), (int, float)) else g["start"]
                    out.append((float(tt), str(g.get("text") or "").strip()))
                elif ws:
                    for w in ws:
                        tt = w["frame"] / fps if isinstance(w.get("frame"), (int, float)) else w.get("start")
                        if isinstance(tt, (int, float)):
                            out.append((float(tt), str(w.get("w") or w.get("word") or "").strip()))
                elif isinstance(g.get("start"), (int, float)):
                    out.append((float(g["start"]), str(g.get("text") or "").strip()))
            if out:
                return out
        if isinstance(data.get("caption"), dict) and isinstance(data["caption"].get("events"), list):
            return from_list(data["caption"]["events"])   # measure.json: 자막 영역의 교체 시각
        for k in ("words", "events", "captions", "scenes", "speech_onsets_from_pauses", "onsets"):
            if isinstance(data.get(k), list):
                return from_list(data[k])
    die(f"시각 목록을 읽지 못했다: {path}")


def last_word_end(path):
    """낱말 시각 JSON 에서 마지막 낱말이 끝나는 시각을 찾는다(없으면 None)."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return None
    best = [None]

    def walk(x):
        if isinstance(x, dict):
            e = x.get("end")
            if isinstance(e, (int, float)) and not isinstance(e, bool) and ("start" in x or "word" in x or "w" in x):
                best[0] = e if best[0] is None else max(best[0], e)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(data)
    return best[0]


def rms_track(path):
    """10ms 창의 RMS(dB) 목록을 돌려준다(16kHz 모노로 바꿔 잰다)."""
    fd, tmp = tempfile.mkstemp(suffix=".txt", prefix="skit_")
    os.close(fd)
    try:
        af = ("aresample=16000,pan=mono|c0=c0,asetnsamples=n=160:p=0,"
              "astats=metadata=1:reset=1:measure_overall=none:measure_perchannel=RMS_level,"
              "ametadata=print:key=lavfi.astats.1.RMS_level:file='" +
              tmp.replace("\\", "/").replace(":", "\\:") + "'")
        run(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-vn", "-af", af, "-f", "null", "-"])
        vals = []
        with open(tmp, encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("lavfi.astats"):
                    v = line.strip().split("=", 1)[1]
                    try:
                        x = float(v)
                        vals.append(x if x > -120 else -120.0)
                    except ValueError:
                        vals.append(-120.0)
        return vals
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def pause_onsets(rms, min_pause=0.10):
    """소리에서 직접 찾은 '쉼 뒤에 말이 다시 시작하는 시각' 목록.
    쉼 = 말소리 크기보다 충분히 작은 구간이 min_pause 이상 이어진 곳. 짧은 닫힘소리 틈이나 숨소리는 건너뛴다."""
    speech = pct(rms, 90)
    floor = max(-90.0, pct(rms, 5))
    thr = max(floor + 8.0, speech - 22.0)
    need = max(3, int(round(min_pause * 100)))
    out, i, n = [], 0, len(rms)
    quiet = need                                   # 파일 맨 앞은 쉼 뒤로 친다
    while i < n - 3:
        if rms[i] < thr:
            quiet += 1
        else:
            if quiet >= need and rms[i + 1] >= thr and rms[i + 2] >= thr:
                out.append({"t": i / 100.0, "pause": round(quiet / 100.0, 2)})
            quiet = 0
        i += 1
    return out, thr


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def load_word_items(path):
    """낱말 목록을 원래 꼴 그대로 읽는다. (전체 자료, 시각이 있는 낱말 dict 목록, 정보)를 돌려준다.
    낱말 dict 를 고치면 전체 자료도 바뀐다. 낱말 단위 목록이 아니면(문장·장면 단위, 다른 꼴) 목록 자리에 None 을 준다.
    정보: total(전체 항목 수), no_start(시작 시각이 없는 항목), no_end, index(목록의 각 낱말이 원래 몇 번째였나)."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    raw = None
    if isinstance(data, list):
        raw = data
    elif isinstance(data, dict):
        if isinstance(data.get("words"), list):
            raw = data["words"]
        elif isinstance(data.get("segments"), list):
            raw = [w for seg in data["segments"] if isinstance(seg, dict) for w in (seg.get("words") or [])]
    info = {"total": 0, "no_start": 0, "no_end": 0, "index": [], "why": ""}
    if not raw or not all(isinstance(w, dict) for w in raw):
        info["why"] = "낱말 목록(words 나 segments[].words)을 찾지 못했다"
        return data, None, info
    timed = [(i, w) for i, w in enumerate(raw) if _num(w.get("start"))]
    info["total"], info["no_start"] = len(raw), len(raw) - len(timed)
    if not timed or len(timed) < 0.7 * len(raw):
        info["why"] = f"시작 시각(start)이 없는 항목이 {info['no_start']}/{len(raw)}개다"
        return data, None, info
    if len(timed) > 3:
        gaps = sorted(timed[j + 1][1]["start"] - timed[j][1]["start"] for j in range(len(timed) - 1))
        if gaps[len(gaps) // 2] > 0.8:
            info["why"] = "항목 사이가 길어(중앙값 0.8초 초과) 낱말이 아니라 문장·장면 단위 목록으로 봤다"
            return data, None, info
    info["index"] = [i for i, _ in timed]
    info["no_end"] = sum(1 for _, w in timed if not _num(w.get("end")))
    return data, [w for _, w in timed], info


def word_text(w):
    return str(w.get("word") or w.get("w") or w.get("text") or "").strip()


def _nchars(w):
    return max(1, len(re.sub(r"[\W_]", "", word_text(w))))


def _nearest_gap(sorted_vals, x):
    """정렬된 목록에서 x 와 가장 가까운 값까지의 거리."""
    lo, hi = 0, len(sorted_vals)
    while lo < hi:
        mid = (lo + hi) // 2
        if sorted_vals[mid] < x:
            lo = mid + 1
        else:
            hi = mid
    best = float("inf")
    if lo < len(sorted_vals):
        best = abs(sorted_vals[lo] - x)
    if lo > 0:
        best = min(best, abs(sorted_vals[lo - 1] - x))
    return best


def estimate_shift(items, ons, span=1.0, hint=None):
    """낱말 시각 전체가 소리보다 얼마나 밀렸는지(양수 = 늦다) 어림한다.
    쉼마다 낱말 시작이 '쉼이 끝나는 시각(p1)'에 놓이거나(바른 정렬), '쉼이 시작하는 시각(p0)' 근처에 놓인다
    (음성 인식이 쉼을 다음 낱말 앞에 붙였을 때). 밀림 L 을 바꿔 가며 그렇게 설명되는 쉼이 가장 많은 L 을 고른다.
    가장 가까운 낱말끼리 짝짓는 방법과 달리, 밀림이 낱말 길이보다 커도 찾는다.
    쉼 길이가 모두 같은 녹음에서는 '쉼을 삼킨 정렬'과 '쉼 길이만큼 밀린 바른 정렬'이 낱말 시작만으로는 구별되지 않는다.
    그래서 앞 낱말의 끝이 쉼을 비워 두는지도 보고, 그래도 비기면 hint(마지막 낱말의 끝에서 어림한 밀림)나 0 에 가까운 쪽을 고른다."""
    srt = sorted(items, key=lambda w: w["start"])
    starts = [w["start"] for w in srt]
    has_end = all(_num(w.get("end")) for w in srt)
    n = len(ons)
    out = {"shift": 0.0, "significant": False, "pauses": n, "support": 0, "support_at_zero": 0, "best_L": 0.0, "best_support": 0}
    if n < 3 or len(starts) < 3:
        return out

    def near(x):
        lo, hi = 0, len(starts)
        while lo < hi:
            mid = (lo + hi) // 2
            if starts[mid] < x:
                lo = mid + 1
            else:
                hi = mid
        c = [q for q in (lo - 1, lo) if 0 <= q < len(starts)]
        return min(c, key=lambda q: abs(starts[q] - x))

    def score(L):
        tot, cnt = 0.0, 0
        for o in ons:
            p1 = o["t"]
            p0 = max(0.0, p1 - o["pause"])
            q = near(p1 + L)
            if abs(starts[q] - (p1 + L)) <= 0.035:
                clear = (not has_end) or q == 0 or srt[q - 1]["end"] <= p0 + L + 0.06
                tot += 1.0 if clear else 0.6       # 앞 낱말의 끝이 쉼 안까지 늘어나 있으면 덜 믿는다
                cnt += 1
                continue
            q = near(p0 + L)
            if abs(starts[q] - (p0 + L)) <= 0.07:
                tot += 0.6 if has_end else 1.0
                cnt += 1
        return tot, cnt

    grid = [step / 100.0 for step in range(-int(span * 100), int(span * 100) + 1)]
    scores = {L: score(L) for L in grid}
    zero = scores[0.0]
    top = max(v[0] for v in scores.values())
    ties = [L for L in grid if scores[L][0] >= top - 1e-9]
    near_hint = [L for L in ties if hint is not None and abs(L - hint) <= 0.10]
    best_L = min(near_hint, key=lambda L: abs(L - hint)) if near_hint else min(ties, key=abs)
    lo = hi = grid.index(best_L)                    # 점수가 같은 이웃 눈금들의 한가운데를 쓴다
    while lo > 0 and grid[lo - 1] in ties:
        lo -= 1
    while hi + 1 < len(grid) and grid[hi + 1] in ties:
        hi += 1
    if not (grid[lo] <= 0.0 <= grid[hi]):
        best_L = grid[(lo + hi) // 2]
    else:
        best_L = 0.0
    best = scores[best_L]
    out["support_at_zero"] = out["support"] = zero[1]
    out["best_L"], out["best_support"] = best_L, best[1]      # 뜻있는 밀림이 아니어도 남긴다(앞 절반·뒤 절반을 견줄 때 쓴다)
    strong = best[0] - zero[0] >= max(3.0, 0.2 * n)
    # 점수 차이가 작아도, 쉼과 상관없는 기준점(마지막 낱말의 끝)이 같은 밀림을 가리키면 받아들인다
    corro = (hint is not None and abs(best_L - hint) <= 0.10 and abs(hint) >= abs(best_L - hint) + 0.08
             and best[0] >= zero[0] - 1e-9 and best[1] >= zero[1])
    if abs(best_L) < 0.05 or best[1] < 0.5 * n or not (strong or corro):
        return out
    out["support"] = best[1]
    res = []
    for o in ons:                                   # 눈금(10ms)보다 잘게: 맞은 낱말들의 남은 차이 중앙값
        q = near(o["t"] + best_L)
        if abs(starts[q] - (o["t"] + best_L)) <= 0.035:
            res.append(starts[q] - o["t"])
    S = statistics.median(res) if len(res) >= 3 else best_L
    out["shift"] = round(S, 3)
    out["significant"] = abs(S) >= 0.05
    return out


def match_pauses(items, ons):
    """소리에서 찾은 쉼마다 '그 쉼 뒤에 시작해야 하는 낱말'을 고른다.
    음성 인식은 쉼을 다음 낱말 앞에 붙여 버리는 일이 흔하다(낱말 시작이 쉼의 처음에 찍힌다).
    그래서 가장 가까운 낱말이 아니라 '쉼이 끝난 뒤에도 말하고 있는 첫 낱말'을 고른다.
    전체가 밀린 목록은 먼저 그만큼 되돌린 뒤에 넣는다(analyze_words 가 한다)."""
    anchors, inside, unmatched = [], [], []
    n = len(items)
    has_end = all(_num(w.get("end")) for w in items)
    if not has_end and n > 3:
        gaps = sorted(items[j + 1]["start"] - items[j]["start"] for j in range(n - 1))
        if gaps[len(gaps) // 2] <= 0.8:
            # 낱말 단위 목록인데 끝 시각이 없다: 다음 낱말의 시작을 끝으로 보고 같은 방법으로 짝짓는다(원본은 안 바꾼다)
            view = [dict(w) for w in items]
            for j, w in enumerate(view):
                if not _num(w.get("end")):
                    w["end"] = view[j + 1]["start"] if j + 1 < n else w["start"] + 0.3
            return match_pauses(view, ons)
    per = sorted((w["end"] - w["start"]) / _nchars(w) for w in items if has_end and w["end"] > w["start"])
    med = per[len(per) // 2] if per else 0.14               # 이 녹음에서 글자 하나에 걸리는 시간의 중앙값

    def fits_after(w, pre, post):
        """쉼을 품은 낱말이 쉼의 어느 쪽에서 말해졌는가. 쉼 앞쪽·뒤쪽에 찍힌 길이를 글자 수로 나눠
        이 녹음의 보통 빠르기와 견주고, 뒤쪽이 뚜렷이 더 그럴듯할 때만 '쉼 뒤에서 말한 낱말'로 본다."""
        c = _nchars(w) * med
        a = abs(math.log(max(pre, 1e-3) / c))
        b = abs(math.log(max(post, 1e-3) / c))
        return a - b >= 0.2

    for o in ons:
        p1 = o["t"]
        p0 = max(0.0, p1 - o["pause"])
        k = None
        if has_end:
            k = next((j for j in range(n) if items[j]["end"] > p1 + 0.02), None)
            if k is None:
                unmatched.append(o)
                continue
            st = items[k]["start"]
            if st < p0 - 0.08:                              # 낱말이 쉼을 품고 있다
                if k + 1 < n and p0 - 0.08 <= items[k + 1]["start"] <= p1 + 0.06:
                    k = k + 1                               # 쉼이 앞 낱말 끝에 붙은 경우: 다음 낱말이 쉼 뒤에서 시작한다
                elif (o["pause"] >= 0.12 and st >= p0 - 0.30 and items[k]["end"] - p1 >= 0.10
                      and fits_after(items[k], p0 - st, items[k]["end"] - p1)):
                    pass                                    # 낱말 안에 있기에는 긴 쉼이고 뒤쪽 길이가 글자 수에 맞는다: 경계가 쉼보다 앞에 찍힌 것이다
                else:
                    inside.append({"word": word_text(items[k]), "start": r(st, 3), "pause_start": r(p0, 3),
                                   "pause_end": r(p1, 3), "pause": o["pause"]})
                    continue
            elif st > p1 + 0.30:
                unmatched.append(o)
                continue
        else:
            k = min(range(n), key=lambda j: abs(items[j]["start"] - p1))
            if abs(items[k]["start"] - p1) > 0.2:
                unmatched.append(o)
                continue
        last = k
        if has_end:
            # 쉼 안에 통째로 찍힌 짧은 낱말들이 있으면(쉼 뒤 구절 전체가 앞으로 밀린 꼴) 그 첫 낱말이 쉼 뒤에서 시작한다
            # 쉼 직전에 말한 짧은 낱말은 여기에 들지 않는다. '쉼 안에 찍힌 낱말'로 보는 조건:
            # 끝이 쉼을 넘지 않고, 길이의 절반 이상이 쉼과 겹치고,
            # (가) 시작이 소리가 끊긴 뒤에 찍혀 있거나,
            # (나) 시작이 쉼보다 조금 앞이어도 그 앞쪽 길이가 낱말을 말하기에 모자라고(글자당 시간 중앙값의 절반 × 글자 수 미만)
            #      쉼 뒤 낱말 자신도 쉼 안에서 시작하게 찍혀 있다(구절이 통째로 앞으로 밀렸다는 증거).
            # 끝만 쉼을 넘어 늘어난 낱말, 쉼 뒤 낱말이 제자리에 있는데 그 앞에 걸친 낱말은 쉼 앞에서 말한 것으로 둔다.
            early_k = items[last]["start"] < p1 - 0.034
            while k > 0:
                pw = items[k - 1]
                pre = max(0.0, p0 - pw["start"])
                if pre > 0.08 or pw["end"] > p1 + 0.02:
                    break
                if min(pw["end"], p1) - max(pw["start"], p0) < 0.5 * (pw["end"] - pw["start"]):
                    break
                if pre > 0.03 and not (early_k and pre < 0.5 * med * _nchars(pw)):
                    break
                k -= 1
        anchors.append({"k": k, "last": last, "p0": p0, "p1": p1, "pause": o["pause"]})
    best = {}
    for x in anchors:                                       # 낱말 하나에 기준점 하나(가장 가까운 것)
        d = abs(items[x["k"]]["start"] - x["p1"])
        if x["k"] not in best or d < abs(items[best[x["k"]]["k"]]["start"] - best[x["k"]]["p1"]):
            best[x["k"]] = x
    return [best[k] for k in sorted(best)], inside, unmatched


def _drift_of(anchors, view):
    """쉼 뒤 낱말들의 남은 차이(낱말 시작 - 소리가 다시 나는 시각)가 시간에 따라 한쪽으로 기우는지 본다.
    쌍마다 기울기의 중앙값으로 추세선을 긋고(튀는 값에 덜 흔들린다), 낱말의 60% 이상이 그 선의 ±40ms 안에 있으며
    처음부터 끝까지 60ms 넘게 벌어지고 쌍의 70% 이상이 같은 방향이면 '점점 벌어짐'이다. 아니면 None.
    쉼 뒤 낱말 일부만 일정하게 늦은 자료는 추세가 없어 걸리지 않는다."""
    pts = sorted((x["p1"], view[x["k"]]["start"] - x["p1"]) for x in anchors)
    pts = [(t, d) for t, d in pts if abs(d) <= 0.30]
    if len(pts) < 8:
        return None

    def pair_slopes(P):
        return [(P[j][1] - P[i][1]) / (P[j][0] - P[i][0])
                for i in range(len(P)) for j in range(i + 1, len(P)) if P[j][0] - P[i][0] >= 1.0]

    slopes = pair_slopes(pts)
    if len(slopes) < 10:
        return None
    b = statistics.median(slopes)
    a0 = statistics.median(d - b * t for t, d in pts)
    inl = [(t, d) for t, d in pts if abs(d - (a0 + b * t)) <= 0.04]
    if len(inl) < max(8, 0.6 * len(pts)):
        return None
    sl2 = pair_slopes(inl)
    if len(sl2) < 10:
        return None
    b2 = statistics.median(sl2)
    total = b2 * (pts[-1][0] - pts[0][0])
    agree = sum(1 for v in sl2 if v != 0 and (v > 0) == (b2 > 0)) / len(sl2)
    if abs(total) >= 0.06 and agree >= 0.7:
        return {"total_ms": int(round(total * 1000)), "from": r(pts[0][0], 2), "to": r(pts[-1][0], 2), "points": len(inl)}
    return None


# 마지막 낱말의 끝은 보통 마지막 소리보다 0.05~0.13초 앞이다(가운데 0.08). 그 흩어짐(±0.05)에 여유 0.01 을 더한 값.
# 이보다 크게 어긋나면 '전체 밀림'이라는 판정을 그 기준점이 뒷받침하지 않는 것이다.
HINT_TOL = 0.06


def analyze_words(items, ons, last_sound=None, shift="auto"):
    """낱말 시각을 소리의 쉼과 견준다. 전체 밀림을 먼저 어림해 되돌린 사본에서 쉼 뒤 낱말을 짝짓는다.
    shift: "auto", 또는 낱말 시각이 소리보다 늦은 양(초. 0 이면 통째로 옮기지 않는다)."""
    has_end = all(_num(w.get("end")) for w in items)
    e_last = (items[-1]["end"] - last_sound) if (has_end and last_sound is not None and items) else None
    # 마지막 낱말의 끝은 쉼과 상관없는 하나뿐인 기준점이다. 보통 마지막 소리보다 0.05~0.13초 앞에서 끝난다.
    est = estimate_shift(items, ons, hint=(e_last + 0.08) if e_last is not None else None)
    S, decision = 0.0, "none"
    if shift == "auto":
        if est["significant"]:
            if e_last is not None and abs(est["shift"] - (e_last + 0.08)) > HINT_TOL:
                # 쉼 뒤 낱말이 가리키는 밀림과 마지막 낱말의 끝이 가리키는 밀림이 다르다. 쉼 뒤 낱말만 어긋난 자료일 수 있고
                # (전체를 옮기면 맞던 낱말이 다 틀어진다), 끝에 말이 아닌 소리가 붙은 자료일 수도 있다. 소리만으로는 못 가른다.
                decision = "ambiguous"
            else:
                S, decision = est["shift"], "global"
    else:
        S = float(shift)
        decision = "given" if S else "none"
    def shifted(S_):
        v = [dict(w) for w in items]
        for w in v:
            w["start"] = w["start"] - S_
            if _num(w.get("end")):
                w["end"] = w["end"] - S_
        return v

    view = shifted(S)
    anchors, inside, unmatched = match_pauses(view, ons)
    drift = _drift_of(anchors, view)
    if drift and shift == "auto":
        # 낱말 시각이 시간에 따라 점점 벌어진다. 상수 하나를 빼서는 맞지 않고, 앞쪽의 맞던 낱말이 틀어진다
        S, decision = 0.0, "drift"
        view = shifted(S)
        anchors, inside, unmatched = match_pauses(view, ons)
    return {"estimate": est, "last_end_diff": e_last, "shift": S, "decision": decision, "drift": drift,
            "corroborated": (e_last is not None and abs(e_last + 0.08 - est["shift"]) <= HINT_TOL) if est["significant"] else None,
            "view": view, "anchors": anchors, "inside": inside, "unmatched": unmatched, "has_end": has_end}


def snap_words_to_pauses(items, anchors, fps=30.0):
    """기준점(쉼 뒤 낱말)의 시작을 소리가 다시 나는 시각으로 옮긴다. items 를 직접 고친다.
    (옮긴 낱말 [(번호, 옛 시각, 새 시각)], 건너뛴 기준점 수)를 돌려준다.
    옮긴 뒤 낱말 순서가 깨지거나(시작 > 끝, 앞뒤 뒤바뀜) 0.5초 넘게 옮겨야 하는 묶음은 손대지 않고 건너뛴다."""
    moved, skipped = [], 0
    n = len(items)
    ks = [x["k"] for x in anchors]
    # 이 녹음에서 글자 하나에 걸리는 시간의 중앙값. 옮긴 뒤 낱말이 이 절반도 안 되게 짧아지면 뒤 낱말과 함께 다시 나눈다
    per = sorted((w["end"] - w["start"]) / _nchars(w) for w in items if w["end"] > w["start"])
    tight = 0.5 * per[len(per) // 2] if per else 0.05
    for ai, x in enumerate(anchors):
        k = x["k"]
        w = items[k]
        d = w["start"] - x["p1"]
        if abs(d) * fps <= 0.5:
            continue
        if abs(d) > 0.5:
            skipped += 1
            continue
        next_k = ks[ai + 1] if ai + 1 < len(ks) else n      # 다음 기준점 낱말은 건드리지 않는다
        new = round(x["p1"], 3)
        last = min(x.get("last", k), next_k - 1)
        lo, hi = max(0, k - 1), min(n - 1, max(k + 7, last + 6))   # 다시 나눌 수 있는 낱말(last 는 아래에서 5개까지 늘어난다)을 다 넣는다
        bak = {j: dict(items[j]) for j in range(lo, hi + 1)}
        mark = len(moved)
        ok = True
        if last > k or (w["end"] - new) / _nchars(w) < tight:
            # 쉼 안에 찍혀 있던 낱말들, 또는 시작을 옮기면 말할 시간이 모자라는 낱말:
            # 쉼 뒤부터 마지막 낱말의 끝까지를 글자 수 비례로 나눈다(어림값이다)
            chars = sum(_nchars(items[j]) for j in range(k, last + 1))
            while (items[last]["end"] - new) / chars < tight and last + 1 < next_k and last - k < 5:
                last += 1                                # 자리가 모자라면 뒤 낱말까지 넣어 같이 나눈다
                chars += _nchars(items[last])
            span_end = items[last]["end"]
            if (span_end - new) / chars < 0.6 * tight:
                ok = False
            else:
                sizes = [_nchars(items[j]) for j in range(k, last + 1)]
                acc, tot = 0, float(sum(sizes))
                for j, sz in zip(range(k, last + 1), sizes):
                    st_new = round(new + (span_end - new) * acc / tot, 3)
                    acc += sz
                    en_new = round(new + (span_end - new) * acc / tot, 3)
                    if abs(st_new - items[j]["start"]) > 0.5:
                        ok = False
                    moved.append((j, items[j]["start"], st_new))
                    items[j]["start"], items[j]["end"] = st_new, en_new
                    items[j]["src"] = "snap" if (j == k and last == k) else "snap-interp" if last > k else "snap"
        else:
            moved.append((k, w["start"], new))
            w["start"] = new
            w["src"] = (str(w.get("src")) + "+snap") if w.get("src") else "snap"
        if ok and k > 0:
            if items[k - 1]["end"] > x["p0"] and x["p0"] > items[k - 1]["start"] + 0.03:
                items[k - 1]["end"] = round(x["p0"], 3)      # 앞 낱말은 쉼이 시작될 때 끝난다
            elif items[k - 1]["end"] > new:
                items[k - 1]["end"] = new
        if ok:                                               # 순서 검사: 새로 생긴 뒤바뀜이 있으면 되돌린다
            for j in range(lo, hi + 1):
                if items[j]["end"] < items[j]["start"] - 1e-9:
                    ok = False
                if j + 1 <= hi:
                    a_, b_ = items[j], items[j + 1]
                    was = max(0.0, bak[j]["end"] - bak[j + 1]["start"])      # 원래 겹쳐 있던 만큼은 봐준다
                    if b_["start"] < a_["start"] - 1e-9 or a_["end"] - b_["start"] > was + 1e-6:
                        ok = False
        if not ok:
            for j, old in bak.items():
                items[j].clear()
                items[j].update(old)
            del moved[mark:]
            skipped += 1
    return moved, skipped


def apply_word_fix(items, rep, fps=30.0):
    """analyze_words 의 결과대로 items 를 고친다: 전체 밀림을 되돌리고, 쉼 뒤 낱말을 소리에 맞춘다."""
    if rep.get("decision") in ("ambiguous", "drift"):
        # (drift: 낱말 시각이 점점 벌어지는 자료. 쉼 뒤 낱말만 옮겨도 나머지는 벌어진 채 남는다)
        # 전체가 밀린 것인지 쉼 뒤 낱말만 어긋난 것인지 모르는 채로 쉼 뒤 낱말만 옮기면, 전체가 밀린 자료에서는
        # 구절 첫 낱말만 제자리로 가고 나머지는 밀린 채 남는다. 아무것도 고치지 않는다(부르는 쪽이 사용자에게 알린다).
        return [], 0
    S = rep["shift"]
    if S:
        for w in items:
            w["start"] = round(max(0.0, w["start"] - S), 3)
            if _num(w.get("end")):
                w["end"] = round(max(w["start"], w["end"] - S), 3)
    return snap_words_to_pauses(items, rep["anchors"], fps)


def last_sound_time(rms, thr):
    """마지막 말소리가 끝나는 시각(10ms 창 3개가 이어서 기준을 넘는 마지막 자리)."""
    for i in range(len(rms) - 1, 1, -1):
        if rms[i] >= thr and rms[i - 1] >= thr and rms[i - 2] >= thr:
            return (i + 1) / 100.0
    return None


def cmd_onsets(a):
    data, items, winfo = load_word_items(a.words)
    word_level = items is not None
    if not word_level:
        items = [{"start": t, "word": w} for t, w in sorted(load_times(a.words, prefer="speech"))]
    if not items:
        die("낱말 시각이 비어 있다.")
    if a.fix and os.path.abspath(a.fix) == os.path.abspath(a.words):
        die("--fix 에 원본과 같은 파일을 주면 원본이 덮어써진다. 다른 파일 이름을 준다.")
    idx = winfo["index"] if word_level else list(range(len(items)))
    rms = rms_track(a.audio)
    fps = a.fps
    ons, thr = pause_onsets(rms, a.min_pause)
    # 말소리 크기와 쉼의 바닥 사이가 좁으면(30dB 미만) 음악이나 잡음이 깔린 트랙이다. 거기서 찾은 '쉼'은 음악의 셈여림일 수 있다
    spread = pct(rms, 90) - max(-90.0, pct(rms, 5))
    mixed = spread < 30.0
    if mixed:
        print(f"주의: 말소리와 쉼의 바닥 사이가 {spread:.0f}dB 뿐이다(말소리만 있는 녹음은 보통 35dB 이상). 음악이나 잡음이 깔린 트랙으로 보인다. "
              "여기서 찾은 쉼은 음악의 셈여림일 수 있어 아래 판정은 [추정]이다. 말소리만 있는 트랙이 있으면 그것으로 다시 잰다.")
    shift_opt = "auto"
    if str(a.shift).strip().lower() not in ("auto", ""):
        try:
            shift_opt = -float(a.shift) / 1000.0            # --shift 는 '낱말 시각에 더할 값(ms)'
        except ValueError:
            die("--shift 는 auto 나 낱말 시각 전체에 더할 값(ms)이다. 예: --shift -200")
    rep = analyze_words(items, ons, last_sound_time(rms, thr), shift_opt)
    S, est = rep["shift"], rep["estimate"]
    anchors, inside, unmatched, view = rep["anchors"], rep["inside"], rep["unmatched"], rep["view"]
    rows = []
    for x in anchors:
        w, v = items[x["k"]], view[x["k"]]
        d = v["start"] - x["p1"]
        rows.append({"index": idx[x["k"]], "word": word_text(w), "aligned": r(w["start"], 3), "energy_onset": r(x["p1"], 3),
                     "pause_start": r(x["p0"], 3), "pause_before": x["pause"],
                     "raw_diff_ms": int(round((w["start"] - x["p1"]) * 1000)),
                     "diff_ms": int(round(d * 1000)), "diff_frames": r(d * fps, 1)})
    if a.spectro:
        os.makedirs(a.spectro, exist_ok=True)
        shown = rows if len(rows) <= 40 else sorted(rows, key=lambda x: -abs(x["raw_diff_ms"]))[:40]
        for row in shown:
            out = os.path.join(a.spectro, f"anchor_{row['index']:03d}_{row['aligned']:.2f}s.png")
            mid = (row["aligned"] + row["energy_onset"]) / 2
            ss = max(0.0, mid - 0.5)
            px = lambda t: max(0, min(798, int(round((t - ss) / 1.0 * 800))))
            label = f"{row['word']}  red=aligned {row['aligned']:.2f}s  green=sound {row['energy_onset']:.2f}s  ({ss:.2f}~{ss + 1:.2f}s)"
            label = label.replace("\\", "").replace(":", "\\:").replace("'", "").replace("%", "\\%").replace(",", "\\,")
            vf = (f"showspectrumpic=s=800x256:legend=0:scale=log,"
                  f"drawbox=x={px(row['aligned'])}:y=0:w=2:h=256:color=red:t=fill,"
                  f"drawbox=x={px(row['energy_onset'])}:y=0:w=2:h=256:color=lime:t=fill,"
                  + label_filter(label, 15, "4", "4", cjk=True))
            run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{ss:.3f}", "-t", "1.0", "-i", a.audio, "-lavfi", vf,
                 "-frames:v", "1", out])
            row["spectrogram"] = out
    diffs = [x["diff_ms"] for x in rows]
    late = [x for x in rows if abs(x["diff_frames"]) > a.tol]
    med = pct(diffs, 50) if diffs else 0.0
    n_p = len(ons)
    poor = word_level and n_p >= 5 and (len(inside) + len(unmatched)) > 0.3 * n_p
    res = {"fps": fps, "quiet_threshold_db": r(thr, 1), "anchors": rows, "pauses_found": n_p,
           "pauses_without_word": len(unmatched), "pauses_inside_word": inside,
           "global_shift_ms": int(round(est["shift"] * 1000)) if est["significant"] else 0,
           "shift_decision": rep["decision"], "shift_removed_ms": int(round(S * 1000)),
           "shift_support": {"pauses_explained": est["support"], "at_zero": est["support_at_zero"], "pauses": n_p},
           "last_word_end_minus_last_sound_ms": int(round(rep["last_end_diff"] * 1000)) if rep["last_end_diff"] is not None else None,
           "median_diff_ms": med if diffs else None, "max_abs_diff_ms": max([abs(d) for d in diffs], default=None),
           "outside_tolerance": len(late), "poor_fit": poor,
           "suggest_shift_ms": -int(round(S * 1000)) if S else 0,
           "speech_to_floor_db": r(spread, 1), "looks_mixed": mixed}      # 파일을 처음 쓰기 전에 넣는다
    print(f"소리에서 찾은 쉼 {n_p}곳 → 쉼 뒤에서 시작하는 낱말 {len(rows)}개를 기준점으로 삼았다 "
          f"(정렬 시각 − 소리에서 잰 시작. 음수면 정렬이 실제보다 이르다)."
          + (f" 아래 차이는 전체 밀림 {S * 1000:+.0f}ms 를 뺀 값이다." if S else ""))
    for x in rows:
        print(f"  #{x['index']:<3} {ts(x['aligned'])}  {x['word'][:12]:<12}  {x['diff_ms']:+5d}ms  ({x['diff_frames']:+.1f}프레임)  앞 쉼 {x['pause_before']}초"
              + ("  ← 벗어남" if abs(x["diff_frames"]) > a.tol else ""))
    if word_level and winfo["no_start"]:
        print(f"참고: 시작 시각이 없는 낱말 {winfo['no_start']}개는 건너뛰었다(번호는 파일 속 순서 그대로다).")
    if inside:
        print(f"쉼이 낱말 안에 들어 있는 곳 {len(inside)}곳(닫힘소리가 길었거나, 정렬이 그 근처에서 밀렸다):")
        for x in inside[:12]:
            print(f"  {ts(x['start'])}  {x['word'][:12]:<12}  쉼 {x['pause_start']:.2f}~{x['pause_end']:.2f}초 ({x['pause']}초)")
        if any(x["pause"] >= 0.15 for x in inside):
            print("  0.15초가 넘는 쉼이 낱말 안에 있으면 정렬이 틀렸을 가능성이 크다. 스펙트로그램(--spectro)으로 확인한다.")
    if unmatched:
        print(f"짝이 될 낱말이 없는 쉼 {len(unmatched)}곳"
              + ("(낱말 목록이 문장 시작만 담고 있으면 정상이다)." if not word_level else
                 ": " + ", ".join(ts(o["t"]) for o in unmatched[:10])))
    if a.out:
        write_json(a.out, res)
    if not diffs and not est["significant"]:
        print("기준점이 없다. 음악이 섞인 트랙이거나 쉼이 없는 녹음이다. --min-pause 를 낮추거나 말소리만 있는 트랙을 준다.")
        return
    share = len(late) / float(len(rows)) if rows else 0.0
    if diffs:
        print(f"중앙값 {med:+.0f}ms, 가장 큰 차이 {res['max_abs_diff_ms']}ms, ±{a.tol:g}프레임 밖 {len(late)}곳({round(share * 100)}%).")
    # ── 판정 ──
    can_fix = word_level and not poor and rep["has_end"]
    if rep["decision"] == "global":
        tail = (f"마지막 낱말의 끝이 가리키는 밀림({(rep['last_end_diff'] + 0.08) * 1000:+.0f}ms 쯤)과도 맞는다." if rep["corroborated"] else
                "쉼 뒤 낱말만 어긋난 자료일 가능성은 소리만으로 가릴 수 없다(대개는 전체가 밀린 것이다).")
        print(f"→ 낱말 시각 전체가 소리보다 {abs(S) * 1000:.0f}ms {'늦다' if S > 0 else '이르다'} "
              f"(쉼 {n_p}곳 가운데 {est['support']}곳이 그만큼 옮기면 맞는다. 옮기지 않으면 {est['support_at_zero']}곳). {tail} "
              f"낱말 시각 전체에 {-S * 1000:+.0f}ms 를 더해야 한다" + ("(--fix 가 먼저 그렇게 한 뒤 쉼 뒤 낱말을 맞춘다)." if word_level else "."))
    elif rep["decision"] == "ambiguous":
        print(f"→ 쉼 뒤 낱말들은 {est['shift'] * 1000:+.0f}ms 어긋나 있는데, 마지막 낱말의 끝이 가리키는 밀림은 "
              f"{(rep['last_end_diff'] + 0.08) * 1000:+.0f}ms 쯤이라 서로 맞지 않는다. "
              "전체가 밀린 것인지 쉼 뒤 낱말만 어긋난 것인지 가릴 수 없어 통째로 옮기지 않았다(--fix 도 하지 않는다). "
              f"스펙트로그램(--spectro)으로 쉼 뒤가 아닌 낱말 몇 개를 확인하고, 전체가 밀린 것이면 --shift {-est['shift'] * 1000:+.0f} 을, "
              "쉼 뒤 낱말만 어긋난 것이면 --shift 0 을 준다. 아래 차이는 통째로 옮기지 않은 상태의 값이다.")
    elif rep["decision"] == "given" and S:
        print(f"→ 준 값대로 낱말 시각 전체에 {-S * 1000:+.0f}ms 를 더한 것으로 보고 쟀다.")
    if shift_opt != "auto" and est["significant"] and abs(est["shift"] - S) > 0.05:
        print(f"주의: 소리의 쉼으로 어림하면 낱말 시각 전체가 {est['shift'] * 1000:+.0f}ms 밀려 있는데(양수 = 늦다), --shift 로 "
              f"{-S * 1000:+.0f}ms 만 더하게 했다. 아래 차이와 --fix 결과는 그 값을 따른다. 이 상태로 --fix 를 쓰면 쉼 뒤 낱말만 옮겨져 "
              "나머지 낱말과 어긋난다.")
    if poor:
        print(f"→ 낱말 경계가 소리의 쉼과 맞지 않는다(쉼 {n_p}곳 가운데 낱말 한가운데 {len(inside)}곳, 짝 없음 {len(unmatched)}곳). "
              "앞 낱말의 끝이 쉼을 넘어 늘어나 있거나, 낱말이 빠졌거나, 다른 녹음의 시각이다. 자동 보정(--fix)을 하지 않는다. "
              "낱말 시각을 다시 뽑거나 스펙트로그램(--spectro)을 보고 손으로 고친다.")
    elif late and not word_level:
        print("→ 벗어난 곳이 있다. 이 목록은 낱말 단위가 아니라(문장·장면의 시작) --fix 를 쓸 수 없다. "
              "스펙트로그램(--spectro)으로 그 시각을 확인하고, 틀렸으면 그 문장의 시작 시각을 고친다.")
    elif late:
        early = sum(1 for x in late if x["diff_ms"] < 0)
        print(f"→ 쉼 뒤 낱말 {len(late)}개가 벗어나 있다({early}개가 이른 쪽). 음성 인식이 쉼을 다음 낱말 앞에 붙인 꼴이면"
              "(차이가 음수이고 앞 쉼 길이와 비슷하다) --fix 새파일.json 으로 그 낱말들을 소리에 맞춘다. "
              "그 밖의 곳은 스펙트로그램(--spectro)을 보고 고친다.")
    elif diffs and rep["decision"] in ("none",):
        print("→ 쉼 뒤 낱말은 모두 허용 범위 안이다. 쉼 없이 이어지는 낱말은 이 검사로 확인되지 않는다.")
    if rep["decision"] == "none" and rep["last_end_diff"] is not None and abs(rep["last_end_diff"] + 0.08) > 0.15:
        d_ = rep["last_end_diff"] * 1000
        print(f"참고: 마지막 낱말의 끝이 마지막 소리보다 {abs(d_):.0f}ms {'앞' if d_ < 0 else '뒤'}다(보통은 50~130ms 앞이다). "
              "끝에 말이 아닌 소리가 있거나 마지막 낱말이 빠졌을 수 있다. 끝부분 자막을 미리보기에서 확인한다.")
    if diffs and len(rows) < a.n:
        print(f"주의: 기준점이 {a.n}곳보다 적다. 쉼이 드문 녹음이면 --min-pause 를 0.06 까지 낮춰 보고, "
              "스펙트로그램(--spectro)을 열어 눈으로 더 확인한다. 음악이 섞인 트랙에서는 쉼이 잡히지 않는다.")
    drift = rep.get("drift")
    if drift:
        res["drift_suspected"] = drift
        print(f"주의: 제자리에 찍힌 쉼 뒤 낱말 {drift['points']}곳의 남은 차이가 {ts(drift['from'])}~{ts(drift['to'])} 사이에 "
              f"{drift['total_ms']:+d}ms 만큼 한쪽으로 벌어진다. 낱말 시각이 시간에 따라 점점 벌어지는 자료로 보인다"
              "(속도가 다른 소리에서 뽑았거나 프레임레이트가 다르다). 통째로 옮겨서는 맞지 않는다. 같은 소리 파일에서 낱말 시각을 다시 뽑는다.")
        if a.out:
            write_json(a.out, res)
    # ── 보정 ──
    if a.fix:
        if not word_level:
            die("--fix 는 낱말 단위 목록에서만 쓴다(" + (winfo["why"] or "문장·장면 단위 목록이다") + ").")
        if not rep["has_end"]:
            die(f"--fix 는 낱말마다 end 가 있어야 한다(end 가 없는 낱말 {winfo['no_end']}개). "
                "다음 낱말의 start 를 end 로 채운 뒤 다시 돌린다.")
        if poor:
            die("--fix 를 하지 않았다: 낱말 경계가 소리의 쉼과 맞지 않아 자동으로 옮기면 맞던 낱말까지 틀어질 수 있다.")
        if rep["decision"] == "ambiguous":
            die("--fix 를 하지 않았다: 전체가 밀린 것인지 쉼 뒤 낱말만 어긋난 것인지 가릴 수 없다. 틀린 쪽으로 고치면 맞던 낱말이 틀어진다. "
                f"스펙트로그램으로 확인한 뒤 --shift {-est['shift'] * 1000:+.0f}(전체가 밀렸다) 나 --shift 0(쉼 뒤 낱말만 어긋났다)을 같이 준다.")
        if rep["decision"] == "drift":
            die("--fix 를 하지 않았다: 낱말 시각이 점점 벌어지는 자료로 보인다. 같은 소리 파일에서 낱말 시각을 다시 뽑는다. "
                "벌어진 것이 아니라고 확인했으면 --shift 0 을 같이 준다.")
        if mixed and not a.allow_mix:
            die("--fix 를 하지 않았다: 음악이나 잡음이 깔린 트랙으로 보여 쉼이 믿을 만하지 않다. 말소리만 있는 트랙으로 다시 돌린다. "
                "그래도 이 트랙으로 고치려면 --allow-mix 를 주고 결과를 [추정]으로 다룬다.")
        moved, skipped = apply_word_fix(items, rep, fps)
        if isinstance(data, dict) and isinstance(data.get("segments"), list):
            for seg in data["segments"]:                      # 낱말을 옮겼으니 구간의 시작·끝도 그 낱말에 맞춘다
                ws = [w for w in (seg.get("words") or []) if isinstance(w, dict) and _num(w.get("start"))]
                if ws and _num(seg.get("start")):
                    seg["start"] = min(w["start"] for w in ws)
                if ws and _num(seg.get("end")):
                    seg["end"] = max(w.get("end", w["start"]) for w in ws)
        if isinstance(data, dict):
            data["time_fix"] = {"shift_added_ms": -int(round(S * 1000)), "snapped": len(moved), "skipped": skipped}
        write_json(a.fix, data)
        res["fixed"] = [{"index": idx[k], "word": word_text(items[k]), "from": r(o, 3), "to": n_} for k, o, n_ in moved]
        res["fix_skipped"] = skipped
        if a.out:
            write_json(a.out, res)
        print(f"--fix → {a.fix}")
        if S:
            print(f"  낱말 {len(items)}개 전체에 {-S * 1000:+.0f}ms 를 더했다.")
        print(f"  쉼 뒤 낱말 {len(moved)}개의 시작을 소리가 다시 나는 시각으로 옮겼다"
              f"(가장 크게 옮긴 것 {max([abs(o - n_) for _, o, n_ in moved], default=0) * 1000:.0f}ms"
              + (", 전체 밀림을 뺀 뒤 기준" if S else "") + ").")
        n_interp = sum(1 for w in items if w.get("src") == "snap-interp")
        if n_interp:
            print(f"  그 가운데 {n_interp}개는 쉼 안에 찍혀 있던 짧은 낱말과 그 뒤 낱말로, 글자 수 비례로 놓은 어림값이다(src: snap-interp).")
        n_out = sum(1 for x in rows if abs(x["diff_ms"]) * fps / 1000.0 > a.tol)
        if len(moved) > n_out:
            print(f"  옮긴 수({len(moved)})가 위의 '±{a.tol:g}프레임 밖'({n_out}곳)보다 많은 까닭: 허용 범위 안이어도 반 프레임 넘게 어긋난 쉼 뒤 낱말은 "
                  "소리에 맞추고, 쉼 안에 찍혀 있던 낱말은 뒤따르는 낱말과 함께 다시 나누기 때문이다.")
        print("  낱말마다 src 로 출처가 남는다: match(인식 그대로) · interp(대본과 글자가 달라 앞뒤에서 채운 값) · "
              "+snap(쉼 뒤 낱말이라 소리에 맞춰 옮김) · snap-interp(쉼 뒤 구간을 글자 수 비례로 다시 나눔, 어림값).")
        if skipped:
            print(f"  기준점 {skipped}곳은 건너뛰었다(0.5초 넘게 옮겨야 하거나, 옮기면 낱말 순서가 깨진다). 스펙트로그램으로 직접 본다.")
        print("  이 파일로 onsets 를 다시 돌리면 쉼 뒤 낱말은 당연히 맞게 나온다(같은 쉼에 맞췄기 때문이다). 그것은 검증이 아니다. "
              "쉼 없이 이어지는 낱말은 원래 값(전체 밀림만 뺀 값)이고 소리로 확인되지 않았다 — 미리보기에서 빠른 구절 2~3곳을 귀로 확인할 목록에 넣는다.")


def cmd_sync(a):
    SKIPPED_SUMMARY[0] = 0
    caps = load_times(a.captions, caption_mode=a.caption_mode)
    n_summary = SKIPPED_SUMMARY[0]
    speech = load_times(a.speech, prefer="speech")
    if not caps or not speech:
        die("자막 시각 또는 말소리 시각이 비어 있다.")
    fps, tol = a.fps, a.tol
    sp = sorted(tt for tt, _ in speech)
    from_pauses = False                                   # 말소리 쪽이 audio 결과(쉼 뒤 시작만)인가
    try:
        with open(a.speech, encoding="utf-8") as f:
            sp_data = json.load(f)
        from_pauses = isinstance(sp_data, dict) and "speech_onsets_from_pauses" in sp_data
    except Exception:
        from_pauses = False
    rows = []
    target = -a.lead
    unpaired_sp, unpaired_cap = [], []
    if from_pauses:
        # 말소리 쪽이 소리에서 잰 '쉼 뒤 시작'뿐이다(audio 결과). 자막 쪽에는 쉼 뒤가 아닌 등장도 있고(낱말마다 뜨는 자막),
        # 쉼 뒤인데 자막이 안 뜨는 곳도 있다(묶음으로 뜨는 자막). 그래서 서로가 서로에게 가장 가까운 짝만 견준다.
        win = a.pair_window
        cs = sorted(caps)
        ct = [c[0] for c in cs]
        mg = sp_data.get("min_gap")
        if _num(mg) and mg > 0.12 and len(sp) < 8:
            print(f"참고: 말소리 쪽은 쉼을 {mg:g}초 기준으로 잰 결과라 기준점이 {len(sp)}곳뿐이다(자막 등장 {len(ct)}개). "
                  "빠르게 읽은 녹음은 쉼이 0.1~0.2초다. audio 를 --speech-only --min-gap 0.1 로 다시 재면 더 많은 곳을 견줄 수 있다.")
        # 자막 전체가 통째로 밀렸는지 먼저 본다(가까운 것끼리 짝지으면 옆 낱말의 자막과 짝지어져 방향까지 틀리게 보인다)
        lag_n = lambda L: sum(1 for v in sp if _nearest_gap(ct, v - a.lead / fps + L) <= 1.0 / fps + 1e-9)
        steps = int(round(1.0 * fps * 2))
        counts = {q: lag_n(q / (2.0 * fps)) for q in range(-steps, steps + 1)}
        top_n = max(counts.values())
        n0 = counts[0]
        # 같은 점수가 이어지는 구간(±1프레임 폭)의 한가운데가 밀림이다. 0 에 가까운 끝을 고르면 반 프레임쯤 작게 나온다
        q0 = min((q for q in counts if counts[q] == top_n), key=abs)
        lo_q = hi_q = q0
        while lo_q - 1 in counts and counts[lo_q - 1] == top_n:
            lo_q -= 1
        while hi_q + 1 in counts and counts[hi_q + 1] == top_n:
            hi_q += 1
        lag = 0.0 if lo_q <= 0 <= hi_q else (lo_q + hi_q) / 2.0 / (2.0 * fps)
        if not (abs(lag) * fps > tol and top_n >= 0.6 * len(sp) and top_n - n0 >= max(3, 0.3 * len(sp))):
            lag = 0.0
        used = set()
        for s_t in sp:
            ci = min(range(len(cs)), key=lambda q: abs((cs[q][0] + a.lead / fps - lag) - s_t))
            c_t = cs[ci][0] + a.lead / fps - lag
            back = min(sp, key=lambda v: abs(v - c_t))
            if abs(c_t - s_t) <= win and back == s_t:
                used.add(ci)
                rows.append({"caption_t": r(cs[ci][0], 3), "speech_t": r(s_t, 3), "text": cs[ci][1][:24],
                             "diff_frames": r((cs[ci][0] - s_t) * fps, 1)})
            else:
                unpaired_sp.append(r(s_t, 3))
        unpaired_cap = [r(cs[q][0], 3) for q in range(len(cs)) if q not in used]
    else:
        for tt, text in caps:
            near = min(sp, key=lambda s: abs(s - (tt + a.lead / fps)))     # 자막이 lead 프레임 먼저 뜨면 말소리는 그만큼 뒤에 있다
            d = (tt - near) * fps
            rows.append({"caption_t": r(tt, 3), "speech_t": r(near, 3), "text": text[:24], "diff_frames": r(d, 1)})
    ok = [x for x in rows if abs(x["diff_frames"] - target) <= tol]
    diffs = [x["diff_frames"] for x in rows]
    res = {"fps": fps, "tolerance_frames": tol, "target_lead_frames": a.lead, "count": len(rows),
           "within": len(ok), "share_within": r(len(ok) / len(rows), 3) if rows else None,
           "median_diff_frames": r(pct(diffs, 50), 1) if rows else None,
           "worst": sorted(rows, key=lambda x: -abs(x["diff_frames"] - target))[:8], "rows": rows}
    res["direction"] = "mutual_nearest" if from_pauses else "captions_to_speech"
    if from_pauses:
        res.update({"speech_onsets": len(sp), "captions": len(caps), "pair_window_s": a.pair_window,
                    "global_lag_frames": r(lag * fps, 1),
                    "speech_onsets_without_caption": unpaired_sp, "captions_without_speech_onset": len(unpaired_cap)})
    if a.out:
        write_json(a.out, res)
    if from_pauses:
        dense = len(caps) >= 1.5 * len(sp)
        if not rows:
            print(f"소리에서 잰 '쉼 뒤 시작' {len(sp)}곳 가운데 ±{a.pair_window:g}초 안에 자막 등장이 있는 곳이 없다. "
                  "자막 시각과 소리가 같은 영상의 것인지 확인한다.")
            return
        if lag:
            print(f"자막 전체가 말소리보다 약 {abs(lag) * fps:.1f}프레임 {'늦다' if lag > 0 else '이르다'}: '쉼 뒤 시작' {len(sp)}곳 가운데 "
                  f"{top_n}곳이 자막을 그만큼 옮기면 ±1프레임 안에 든다(지금은 {n0}곳). 자막 시각 전체를 옮기거나, "
                  "자막을 만든 낱말 시각을 onsets 로 다시 확인한다. 아래 짝은 그 밀림을 빼고 지었고, 차이는 실제 값이다.")
        print(f"소리에서 잰 '쉼 뒤 시작' {len(sp)}곳 가운데 {len(rows)}곳이 자막 등장과 짝지어졌고(±{a.pair_window:g}초 안에서 서로 가장 가까운 것), "
              f"그 가운데 {len(ok)}곳이 목표(말소리보다 {a.lead}프레임 먼저) ±{tol}프레임 안이다({round(res['share_within'] * 100)}%). "
              f"차이 중앙값 {res['median_diff_frames']:+.1f}프레임(양수 = 자막이 늦다).")
        if unpaired_sp:
            print(f"  짝이 없는 '쉼 뒤 시작' {len(unpaired_sp)}곳: " + ", ".join(ts(v) for v in unpaired_sp[:10]) + (" …" if len(unpaired_sp) > 10 else "")
                  + (". 낱말마다 뜨는 자막인데 그 근처에 등장이 없다 — 그곳의 자막이 크게 어긋났거나 빠졌다. strip 으로 본다." if dense else
                     ". 자막이 묶음으로 뜨면 묶음 한가운데의 쉼에는 등장이 없는 것이 정상이다. 자막이 낱말마다 뜨는 방식이면 그곳이 어긋난 것이다."))
        print(f"  쉼 뒤가 아닌 자막 등장 {len(unpaired_cap)}개는 이 검사에 들어 있지 않다(소리만으로는 그 낱말의 시작을 잴 수 없다).")
    else:
        print(f"자막 {len(rows)}개 가운데 {len(ok)}개가 목표(말소리보다 {a.lead}프레임 먼저) ±{tol}프레임 안 "
              f"({round(res['share_within']*100)}%). 차이 중앙값 {res['median_diff_frames']:+.1f}프레임(양수 = 자막이 늦다).")
    shown_other = False
    for x in res["worst"][:8]:
        if abs(x["diff_frames"] - target) > tol:
            line = f"  벗어남  자막 {ts(x['caption_t'])} / 말 {ts(x['speech_t'])}  {x['diff_frames']:+.1f}프레임  {x['text']}"
            if from_pauses:
                # 가까운 것끼리 짝지은 값이라 옆 낱말의 자막과 짝지어졌을 수 있다. 반대쪽에서 가장 가까운 자막도 같이 보인다
                side = [c for c in cs if (c[0] < x["speech_t"]) == (x["caption_t"] >= x["speech_t"]) and abs(c[0] - x["caption_t"]) > 1e-6]
                if side:
                    o_t, o_txt = min(side, key=lambda c: abs(c[0] - x["speech_t"]))[:2]
                    if abs(o_t - x["speech_t"]) <= 0.6:
                        line += f"   (반대쪽 가장 가까운 자막 {ts(o_t)} {(o_t - x['speech_t']) * fps:+.1f}프레임 {str(o_txt)[:16]})"
                        shown_other = True
            print(line)
    if shown_other:
        print("  벗어난 곳은 '가장 가까운 자막'과 짝지은 값이다. 그 쉼 뒤 낱말의 자막이 반대쪽 것일 수도 있어(그러면 부호와 낱말이 달라진다) "
              "어느 쪽인지는 strip 으로 본다. 묶음으로 뜨는 자막이면 묶음 한가운데의 쉼이 옆 묶음의 시작과 짝지어진 것일 수 있다(그때는 결함이 아니다).")
    if n_summary:
        print(f"참고: 요약 자막(@시작-끝으로 시각을 직접 준 화면) {n_summary}개는 이 검사에서 뺐다. 낱말을 따라 뜨는 자막이 아니라서다. "
              "뜨는 때가 알맞은지는 미리보기에서 본다.")
    if not from_pauses:
        print("참고: 자막마다 가장 가까운 말소리 시작과 짝지은 값이다. 말소리 시각이 틀리면 이 값도 틀린다"
              "(낱말 시각은 onsets 로 먼저 확인한다). 벗어난 곳은 strip 으로 프레임을 직접 본다.")
    if str(a.captions).endswith(".json") and not str(a.captions).endswith(".times.json"):
        try:
            with open(a.captions, encoding="utf-8") as f:
                is_table = isinstance(json.load(f).get("groups"), list)
        except Exception:
            is_table = False
        if is_table:
            print(f"참고: 자막 표를 '{a.caption_mode}' 방식(" + ("낱말마다 뜬다" if a.caption_mode == "stack" else "묶음이 한 번에 뜬다")
                  + ")으로 읽었다. 실제로 구운 방식과 다르면 --caption-mode 를 바꾸거나 ass 가 낸 *.times.json 을 넣는다.")


# ───────────────────────── ambient: 초당 변화 에너지 ─────────────────────────

AMBIENT_DEFAULTS = {"rate": 10, "analysis_height": 480, "quiet_max": 1.0, "busy_min": 10.0, "zoom_min_rate": 0.3}


# 느린 확대를 재는 방법(radial-fit)의 고정값. 합성 영상으로 맞춘 값이다
ZOOM = {"height": 96,            # 작은 프레임의 높이(px). 폭은 화면비에 맞춘다
        "blur": 1.5,             # 작은 프레임에 거는 흐림(sigma, px). 날카로운 가장자리에서는 기울기 식이 속도를 크게 잰다
        "span": 0.5,             # 견주는 두 프레임 사이 간격(초)
        "change_min": 1.0,       # 이만큼(8비트 밝기 단위) 넘게 바뀐 화소만 쓴다. 가만히 있는 것(제목, 자막, 배경)이 빠진다
        "min_pixels": 12,        # 바뀐 화소가 이보다 적으면 그 짝은 쓰지 않는다
        "explained_min": 0.6,    # 바뀐 양 가운데 '확대 + 밀림'으로 설명되는 비율이 이보다 낮으면 쓰지 않는다(자막 교체, 컷, 페이드)
        "partial_min": 0.4,      # 밀림만으로 설명 못 한 양 가운데 확대가 설명하는 비율이 이보다 낮으면 쓰지 않는다(옆으로 미는 화면)
        "gap_max": 0.6,          # 쓸 수 없는 짝이 이 시간(초)까지 이어지면 메워서 한 구간으로 본다(자막이 바뀌는 순간)
        "cut_ydif": 12.0,        # 고른 프레임 사이 변화량이 이 이상이면 컷으로 보고 구간을 끊는다
        "min_len": 1.0,          # 구간의 최소 길이(초)
        "r2_min": 0.8}           # 쌓은 크기 변화가 직선에 맞는 정도(R²)의 최소값


def zoom_pair(A, B, w, h, tau):
    """두 프레임 사이의 크기 변화를 잰다. 화면 전체가 '가운데에서 s 배만큼 퍼지고 (tx, ty) 만큼 밀렸다'고 보고,
    바뀐 화소에서 밝기 변화 = -(기울기 · 움직임) 이 가장 잘 맞는 s, tx, ty 를 최소제곱으로 구한다.
    s(로그 크기 변화, +면 커짐)를 돌려준다. 믿을 수 없으면 None."""
    cx, cy = (w - 1) / 2.0, (h - 1) / 2.0
    w2 = 2 * w
    m11 = m12 = m13 = m22 = m23 = m33 = c1 = c2 = c3 = total = 0.0
    n = 0
    for y in range(2, h - 2):
        o = y * w
        for x in range(2, w - 2):
            i = o + x
            it = B[i] - A[i]
            if -tau <= it <= tau:
                continue
            # 기울기는 두 프레임의 평균에서 다섯 점 식으로 구한다(세 점 식은 기울기를 작게 잡아 속도가 5~10% 크게 나온다)
            ix = (8 * (A[i + 1] - A[i - 1] + B[i + 1] - B[i - 1]) - (A[i + 2] - A[i - 2] + B[i + 2] - B[i - 2])) / 24.0
            iy = (8 * (A[i + w] - A[i - w] + B[i + w] - B[i - w]) - (A[i + w2] - A[i - w2] + B[i + w2] - B[i - w2])) / 24.0
            f = ix * (x - cx) + iy * (y - cy)
            m11 += f * f; m12 += f * ix; m13 += f * iy; m22 += ix * ix; m23 += ix * iy; m33 += iy * iy
            c1 += f * it; c2 += ix * it; c3 += iy * it; total += it * it
            n += 1
    if n < ZOOM["min_pixels"] or total <= 0:
        return None
    d2 = m22 * m33 - m23 * m23
    det = m11 * d2 - m12 * (m12 * m33 - m23 * m13) + m13 * (m12 * m23 - m22 * m13)
    if d2 <= 0 or det <= 1e-9 * m11 * d2:
        return None                                      # 가장자리가 한 방향뿐이라 확대와 밀림을 가를 수 없다
    s = -(c1 * d2 - m12 * (c2 * m33 - m23 * c3) + m13 * (c2 * m23 - m22 * c3)) / det
    tx = -(m11 * (c2 * m33 - m23 * c3) - c1 * (m12 * m33 - m23 * m13) + m13 * (m12 * c3 - c2 * m13)) / det
    ty = -(m11 * (m22 * c3 - c2 * m23) - m12 * (m12 * c3 - c2 * m13) + c1 * (m12 * m23 - m22 * m13)) / det
    rss = max(0.0, total + s * c1 + tx * c2 + ty * c3)                      # 확대 + 밀림으로 설명하고 남은 양
    rss_shift = max(rss, total - (c2 * (c2 * m33 - m23 * c3) + c3 * (m22 * c3 - c2 * m23)) / d2)   # 밀림만으로 설명하고 남은 양
    if 1 - rss / total < ZOOM["explained_min"] or rss_shift <= 0 or (rss_shift - rss) / rss_shift < ZOOM["partial_min"]:
        return None
    return s


def zoom_segments(frames, w, h, rate, ydif, min_rate):
    """작은 프레임 줄에서 느린 확대 구간을 찾는다. frames 는 rate fps 로 고른 16비트 회색 프레임, ydif 는 같은 프레임의 변화량이다.
    ZOOM['span'] 초 떨어진 프레임 짝마다 초당 로그 크기 변화를 재고, 부호가 같은 값이 이어지는 곳을 구간으로 묶는다."""
    k = max(1, int(round(rate * ZOOM["span"])))
    n = len(frames) - k
    tau = ZOOM["change_min"] * 257
    # 컷을 사이에 둔 짝은 쓰지 않고, 구간도 컷을 넘지 못한다
    broken = set(i for j in range(1, len(frames)) if ydif[j] >= ZOOM["cut_ydif"] for i in range(max(0, j - k), j))
    v = [None] * max(0, n)
    for i in range(n):
        if i not in broken:
            s = zoom_pair(frames[i], frames[i + k], w, h, tau)
            if s:                                        # 0 은 커짐도 작아짐도 아니다. 못 쓰는 짝처럼 앞뒤 값으로 메운다
                v[i] = s * rate / k                      # 초당 로그 크기 변화. 이 값은 짝의 한가운데 시각의 것이다
    gap = int(round(ZOOM["gap_max"] * rate))
    segs, i = [], 0
    while i < n:
        if v[i] is None or v[i] == 0:
            i += 1
            continue
        grows = v[i] > 0
        run_, j = [(i, v[i])], i + 1
        while j < n and j not in broken:
            if v[j] is None:
                m = j                                    # 잠깐 못 쓰는 짝(자막이 바뀌는 순간)은 앞뒤 값을 이어서 메운다
                while m < n and m not in broken and v[m] is None and m - j < gap:
                    m += 1
                if m >= n or m in broken or v[m] is None or (v[m] > 0) != grows:
                    break
                a, b = run_[-1][1], v[m]
                for q in range(j, m):
                    run_.append((q, a + (b - a) * (q - j + 1) / (m - j + 1.0)))
                j = m
                continue
            if (v[j] > 0) != grows:
                break
            run_.append((j, v[j]))
            j += 1
        nxt = j
        # 짝 하나가 span 초에 걸쳐 있어서 구간의 앞뒤에는 반쯤만 걸친 짝이 붙는다. 속도가 가운데 값의 절반이 안 되는 끝은 잘라 낸다
        med = sorted(abs(x) for _, x in run_)[len(run_) // 2]
        while run_ and abs(run_[0][1]) < 0.5 * med:
            run_.pop(0)
        while run_ and abs(run_[-1][1]) < 0.5 * med:
            run_.pop()
        if len(run_) >= 3:
            a, b = run_[0][0], run_[-1][0]
            # 구간이 영상의 처음·끝이나 컷에 닿아 있으면 거기까지 늘인다. 아니면 짝의 한가운데 시각으로 적는다
            start = a / float(rate) if (a == 0 or (a - 1) in broken) else (a + k / 2.0 - 0.5) / rate
            end = (b + k) / float(rate) if (b == n - 1 or (b + 1) in broken) else (b + k / 2.0 + 0.5) / rate
            if end - start >= ZOOM["min_len"] - 1e-9:
                tt = [(q + k / 2.0) / rate for q, _ in run_]
                yy, acc = [], 0.0
                for _, x in run_:
                    acc += x / rate                      # 쌓으면 그 시각까지의 로그 크기 변화다
                    yy.append(acc)
                mt, my = sum(tt) / len(tt), sum(yy) / len(yy)
                sxx = sum((t - mt) ** 2 for t in tt)
                sxy = sum((t - mt) * (y - my) for t, y in zip(tt, yy))
                syy = sum((y - my) ** 2 for y in yy)
                slope = sxy / sxx
                r2 = sxy * sxy / (sxx * syy) if syy > 0 else 0.0
                pct_per_s = 100 * (math.exp(abs(slope)) - 1)
                if r2 >= ZOOM["r2_min"] and pct_per_s >= min_rate:
                    segs.append({"start": r(start, 2), "end": r(end, 2), "rate_pct_per_s": r(pct_per_s, 2),
                                 "direction": "in" if slope > 0 else "out", "r2": r(r2, 3)})
        i = max(nxt, i + 1)
    return segs


def do_ambient(path, info, opts=None, zoom=True):
    """초당 변화 에너지. 영상을 rate fps 로 골라 낸 프레임 사이의 평균 밝기 차(YDIF)를 1초마다 더한다.
    보는 fps 가 고정이라 원본 fps 와 무관하다. 프레임 수를 세는 scan 의 값(멈춘 구간, 변화 사건)과 달리 원본이 30fps 든 60fps 든 같다."""
    o = dict(AMBIENT_DEFAULTS)
    o.update({k: v for k, v in (opts or {}).items() if v is not None})
    rate = o["rate"]
    if rate <= 0:
        die("--rate 는 0보다 커야 한다.")
    if rate == int(rate):
        rate = o["rate"] = int(rate)
    chain = f"fps={rate:g},scale=-2:{int(o['analysis_height'])}:flags=area,signalstats"
    frames, zw, zh = [], 0, ZOOM["height"]
    if zoom and info.get("width") and info.get("height"):
        zw = max(8, int(round(info["width"] * zh / float(info["height"]))))
        rows, raw = frame_stats(path, chain, {"YDIF"},
                                raw_tail=f"format=gray16le,scale={zw}:{zh}:flags=area,gblur=sigma={ZOOM['blur']}:steps=2")
        px = array.array("H")
        px.frombytes(raw[:len(raw) // (2 * zw * zh) * (2 * zw * zh)])
        if sys.byteorder == "big":
            px.byteswap()
        frames = [px[q:q + zw * zh] for q in range(0, len(px), zw * zh)]
        del raw, px                                      # 잘라 낸 프레임만 남긴다(긴 영상에서 같은 바이트를 두 벌 들고 있지 않게)
    else:
        rows, _ = frame_stats(path, chain, {"YDIF"})
    if len(rows) < 2:
        die("프레임을 읽지 못했다(영상 스트림을 확인한다).")
    step = 1.0 / rate
    acc = {}
    for x in rows[1:]:
        # 이 값은 앞 프레임과 이 프레임 사이에 생긴 변화다. 그 사이의 가운데 시각이 든 초에 넣는다
        sec = int(max(0.0, x["t"] - 0.5 * step))
        tot, cnt = acc.get(sec, (0.0, 0))
        acc[sec] = (tot + x.get("YDIF", 0.0), cnt + 1)
    need = max(1, int(math.ceil(rate / 2.0)))
    seconds = []
    for sec in sorted(acc):
        tot, cnt = acc[sec]
        if cnt < need:                                   # 반 초가 안 되는 자투리(영상의 끝)는 버린다
            continue
        e = tot * rate / cnt                             # 초당 값으로 맞춘다. 온전한 초에서는 그냥 합이다
        seconds.append({"t": sec, "energy": r(e, 2),
                        "class": "quiet" if e < o["quiet_max"] else "busy" if e >= o["busy_min"] else "normal"})
    vals = [x["energy"] for x in seconds]
    n = len(seconds)
    res = {"measurer": dict(MEASURER),
           "canvas": {"width": info.get("width"), "height": info.get("height"), "fps": rate, "source_fps": info.get("fps")},
           "settings": o, "seconds": seconds,
           "energy": {"mean": r(sum(vals) / n, 2) if n else None, "p10": r(pct(vals, 10), 2), "p50": r(pct(vals, 50), 2),
                      "p90": r(pct(vals, 90), 2), "max": r(max(vals), 2) if n else None},
           "share": {k: r(sum(1 for x in seconds if x["class"] == k) / n, 3) if n else None
                     for k in ("quiet", "normal", "busy")},
           "zoom": {"method": "none", "segments": [], "total_s": 0.0, "share": 0.0}}
    if frames:
        m = min(len(frames), len(rows))
        segs = zoom_segments(frames[:m], zw, zh, rate, [x.get("YDIF", 0.0) for x in rows[:m]], o["zoom_min_rate"])
        total = sum((s["end"] - s["start"] for s in segs), 0.0)
        dur = info.get("duration") or len(rows) / float(rate)
        res["zoom"] = {"method": "radial-fit", "segments": segs, "total_s": r(total, 2),
                       "share": r(min(1.0, total / dur), 3) if dur else 0.0}
    return res


def ambient_summary(x):
    e, sh, o, z = x["energy"], x["share"], x["settings"], x["zoom"]
    zoom = ("느린 확대는 재지 않음" if z["method"] == "none" else
            f"느린 확대 {len(z['segments'])}구간 합 {z['total_s']}초({round(z['share'] * 100)}%)")
    if not x["seconds"]:
        return f"초당 변화 에너지: 측정할 초 없음(반 초가 넘는 초가 없다) · {zoom}"
    return (f"초당 변화 에너지 중앙값 {e['p50']} (하위 10% {e['p10']} · 상위 10% {e['p90']} · 최대 {e['max']}), "
            f"조용한 초 {round(sh['quiet'] * 100)}% · 보통 {round(sh['normal'] * 100)}% · 바쁜 초 {round(sh['busy'] * 100)}% "
            f"({len(x['seconds'])}초를 {o['rate']}fps 로 봄. 조용함 < {o['quiet_max']}, 바쁨 ≥ {o['busy_min']}) · {zoom}")


def cmd_ambient(a):
    info = do_probe(a.video, md5=False)
    opts = {k: getattr(a, k) for k in AMBIENT_DEFAULTS if hasattr(a, k)}
    quiet = opts.get("quiet_max") if opts.get("quiet_max") is not None else AMBIENT_DEFAULTS["quiet_max"]
    busy = opts.get("busy_min") if opts.get("busy_min") is not None else AMBIENT_DEFAULTS["busy_min"]
    if not quiet < busy:
        die(f"--quiet-max({quiet:g})는 --busy-min({busy:g})보다 작아야 한다.")
    if opts.get("rate") is not None:
        # 원본보다 높은 rate 도 막지 않는다: 겹친 프레임은 차이가 0이라 초마다 더한 에너지는 그대로다
        opts["rate"] = fps_value(a.rate, "--rate")
    res = do_ambient(a.video, info, opts, zoom=not a.no_zoom)
    if a.out:
        write_json(a.out, res)
    print(ambient_summary(res))
    for s in res["zoom"]["segments"]:
        print(f"  느린 확대 {ts(s['start'])}~{ts(s['end'])}  {'안으로(커짐)' if s['direction'] == 'in' else '밖으로(작아짐)'} "
              f"초당 {s['rate_pct_per_s']}%  (직선에 맞는 정도 R² {s['r2']})")
    if res["zoom"]["method"] != "none":
        print("참고: 느린 확대는 화면 전체가 한 점에서 퍼지는 움직임만 잡는다. 확대하는 동안 다른 것이 따로 움직이면 놓친다. "
              "샷마다의 카메라 움직임은 art_kit.py camera 로 잰다.")


# ───────────────────────── measure / score ─────────────────────────

def cmd_measure(a):
    out = a.out
    os.makedirs(out, exist_ok=True)
    info = do_probe(a.video)
    scan = do_scan(a.video, info, {k: getattr(a, k) for k in SCAN_DEFAULTS}, os.path.join(out, "frames.csv"), a.fps)
    audio = do_audio(a.video, info, a.speech_only)
    bundle = {"measurer": dict(MEASURER),
              "canvas": {"width": info.get("width"), "height": info.get("height"),
                         "fps": scan["settings"]["fps_filter"] or info.get("fps"), "source_fps": info.get("fps")},
              "label": a.label or os.path.splitext(os.path.basename(a.video))[0], "probe": info,
              "scan": scan, "audio": audio}
    if not a.no_ambient:
        bundle["ambient"] = do_ambient(a.video, info)       # 원본 fps 와 무관한 값이라 --fps 를 줘도 그대로 잰다
    if a.caption_roi:
        roi = parse_roi(a.caption_roi, info["width"], info["height"])
        bundle["caption"] = do_roi(a.video, info, roi, a.ink_min, a.ink_max, a.roi_thr, fps_filter=a.fps)
        cut_frames = set()
        for c in scan.get("cuts") or []:
            f_ = c.get("frame") if isinstance(c, dict) else None
            if isinstance(f_, (int, float)):
                cut_frames.update((int(f_) - 1, int(f_), int(f_) + 1))
        at_cut = sum(1 for e in bundle["caption"]["events"] if e["frame"] in cut_frames)
        bundle["caption"]["changes_at_cut"] = at_cut
    if a.words:
        words = load_times(a.words)
        if not words:
            die("낱말 시각이 비어 있다: " + a.words)
        dur = info.get("duration") or 1.0
        n_chars = sum(len(re.sub(r"[\W_]", "", w)) for _, w in words)      # 문장 부호는 세지 않는다
        bundle["speech"] = {"words": len(words), "words_per_sec": r(len(words) / dur, 2),
                            "chars": n_chars, "chars_per_sec": r(n_chars / dur, 2)}
        lw = last_word_end(a.words)
        if lw is not None and lw <= dur + 0.5:
            bundle["speech"]["last_word_end"] = r(lw, 3)
            bundle["speech"]["after_speech"] = r(max(0.0, dur - lw), 2)      # 마지막 말이 끝난 뒤 영상이 이어지는 길이
        if "caption" in bundle and len(words):
            bundle["caption"]["changes_per_word"] = r(bundle["caption"]["change_count"] / len(words), 2)
        bundle["scan"]["events_per_word"] = r(scan["event_count"] / len(words), 2)
        bundle["scan"]["cuts_per_word"] = r(scan["cut_count"] / len(words), 3)
    write_json(os.path.join(out, "measure.json"), bundle)
    if not a.no_sheet:
        dur = info.get("duration") or 0
        k = min(40, max(12, int(dur // 1.5)))
        make_sheet(a.video, info, [dur * (i + 0.5) / k for i in range(k)], os.path.join(out, "sheet.png"), 8, 300)
        make_sheet(a.video, info, [i * 0.25 for i in range(13) if i * 0.25 < dur],
                   os.path.join(out, "first3s.png"), 7, 420)
        make_sheet(a.video, info, [max(0, dur - 2.0 + i * 0.25) for i in range(8)],
                   os.path.join(out, "last2s.png"), 8, 420)
    print(f"[{bundle['label']}] {info.get('width')}×{info.get('height')} {info.get('fps')}fps {info.get('duration')}초")
    if scan["settings"]["fps_filter"]:
        print(f"공통 fps {scan['settings']['fps_filter']} 로 프레임을 골라 쟀다(원본 {info.get('fps')}fps). "
              "프레임 번호·시각·유지 시간은 이 격자 기준이다. 견줄 영상도 같은 --fps 로 잰다.")
    print(scan_summary(scan))
    print(audio_summary(audio))
    if "ambient" in bundle:
        print(ambient_summary(bundle["ambient"]))
    if "caption" in bundle:
        print(roi_summary(bundle["caption"]))
        cc, n_ev = bundle["caption"].get("changes_at_cut", 0), bundle["caption"]["change_count"]
        if n_ev and cc >= max(3, 0.2 * n_ev):
            print(f"  주의: 자막 영역 교체 {n_ev}회 가운데 {cc}회가 컷과 같은 프레임(±1)에 났다. 컷마다 자막도 같이 바뀌는 편집일 수 있지만, "
                  "밝은(어두운) 배경이 글자로 잡혀 컷이 자막 교체로 세어졌을 수도 있다. roi --list 와 strip 으로 몇 곳을 직접 보고, "
                  "틀렸으면 고친 값을 같은 폴더의 corrections.json 에 적는다(tools.md 의 '고친 값').")
    print(f"저장: {os.path.join(out, 'measure.json')}" + ("" if a.no_sheet else " , sheet.png, first3s.png, last2s.png"))


def get(d, path):
    cur = d
    for k in path.split("."):
        if not isinstance(cur, dict) or k not in cur:
            return None
        cur = cur[k]
    return cur


def cmd_shots(a):
    """샷마다 길이·움직임·밝기를 표로 내고, 샷 가운데 프레임을 한 장에 모은다. 화면 종류는 사람이 보고 적는다."""
    b = load_bundle(a.measure)
    folder = a.measure if os.path.isdir(a.measure) else os.path.dirname(a.measure)
    sc, pr = b.get("scan") or {}, b.get("probe") or {}
    fps, dur = pr.get("fps") or 30.0, pr.get("duration") or 0.0
    eps = (sc.get("settings") or {}).get("calm_eps", 0.25)
    rows_csv = []
    csv_path = os.path.join(folder, "frames.csv")
    if os.path.exists(csv_path):
        with open(csv_path, encoding="utf-8") as f:
            head = f.readline().strip().split(",")
            ix = {k: i for i, k in enumerate(head)}
            for line in f:
                c = line.strip().split(",")
                try:
                    rows_csv.append((float(c[ix["t"]]), float(c[ix["ydif"]]), float(c[ix["yavg"]])))
                except (ValueError, KeyError, IndexError):
                    pass
    cuts = [c["t"] for c in sc.get("cuts") or []]
    edges = [0.0] + cuts + [dur]
    events = [e.get("t") for e in sc.get("events") or [] if isinstance(e.get("t"), (int, float))]
    kinds = {}
    if a.kinds:
        with open(a.kinds, encoding="utf-8") as f:
            for line in f:
                m = re.match(r"\s*#?(\d+)[\s:.,)\]-]+(.+?)\s*$", line)
                if m:
                    kinds[int(m.group(1))] = m.group(2).strip()
    shots = []
    for i in range(len(edges) - 1):
        t0, t1 = edges[i], edges[i + 1]
        if t1 - t0 <= 0:
            continue
        fr = [x for x in rows_csv if t0 <= x[0] < t1]
        body = fr[1:] if len(fr) > 1 else fr              # 첫 프레임의 변화량은 컷 자체라서 뺀다
        shots.append({"n": len(shots) + 1, "start": r(t0, 2), "end": r(t1, 2), "dur": r(t1 - t0, 2),
                      "mid": r((t0 + t1) / 2, 2),
                      "mean_ydif": r(sum(x[1] for x in body) / len(body), 2) if body else None,
                      "calm_share": r(sum(1 for x in body if x[1] <= eps) / len(body), 2) if body else None,
                      "luma": r(sum(x[2] for x in fr) / len(fr), 1) if fr else None,
                      "events": sum(1 for e in events if t0 < e < t1),
                      "kind": kinds.get(len(shots) + 1, "")})
    if not shots:
        die("샷을 만들 수 없다(영상 길이나 컷 정보가 없다).")
    dropped = ((b.get("_corrections") or {}).get("values") or {}).get("_drop_cuts")
    L = [f"# 샷 목록: {b.get('label')}", "",
         f"- 샷 {len(shots)}개, 길이 중앙값 {pct([x['dur'] for x in shots], 50)}초. 컷 판정은 measure 의 것이다(디졸브 같은 긴 전환은 컷으로 안 잡힐 수 있다)."
         + (f" corrections.json 의 _drop_cuts 로 가짜 컷 {dropped['from'] - dropped['to']}곳을 뺐다." if dropped else ""),
         "- '화면 종류'는 도구가 못 가린다. 한 장 요약(--sheet)을 보고 직접 적는다(예: 인물, 도표, 글자 카드, 그림, 자료 화면). "
         "적은 목록을 `번호 종류` 꼴의 파일로 저장해 --kinds 로 주면 종류별 시간 비율이 나온다.",
         "", "| # | 시작 | 끝 | 길이(초) | 가운데 | 평균 변화량 | 잔잔한 프레임 | 평균 밝기 | 안에서 생긴 변화 | 화면 종류 |",
         "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for x in shots:
        L.append(f"| {x['n']} | {ts(x['start'])} | {ts(x['end'])} | {x['dur']} | {ts(x['mid'])} | {x['mean_ydif']} | "
                 f"{'' if x['calm_share'] is None else str(round(x['calm_share']*100)) + '%'} | {x['luma']} | {x['events']} | {x['kind']} |")
    summary = {}
    if kinds:
        tot = sum(x["dur"] for x in shots) or 1.0
        agg = {}
        for x in shots:
            k = x["kind"] or "(안 적음)"
            g = agg.setdefault(k, {"dur": 0.0, "count": 0})
            g["dur"] += x["dur"]; g["count"] += 1
        run_k, run_d, best = None, 0.0, (None, 0.0, 0)
        run_n = 0
        for x in shots:
            if x["kind"] == run_k:
                run_d += x["dur"]; run_n += 1
            else:
                run_k, run_d, run_n = x["kind"], x["dur"], 1
            if run_d > best[1]:
                best = (run_k, run_d, run_n)
        L += ["", "## 화면 종류별", "", "| 화면 종류 | 시간(초) | 비율 | 횟수 | 평균 길이(초) |", "| --- | --- | --- | --- | --- |"]
        for k, g in sorted(agg.items(), key=lambda kv: -kv[1]["dur"]):
            L.append(f"| {k} | {r(g['dur'], 1)} | {round(g['dur'] / tot * 100)}% | {g['count']} | {r(g['dur'] / g['count'], 2)} |")
            summary[k] = {"dur": r(g["dur"], 2), "share": r(g["dur"] / tot, 3), "count": g["count"]}
        L.append("")
        L.append(f"같은 종류가 이어진 가장 긴 구간: {best[0] or '(안 적음)'} {r(best[1], 1)}초(샷 {best[2]}개 연속).")
    out = a.out or os.path.join(folder, "shots.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    write_json(os.path.splitext(out)[0] + ".json", {"shots": shots, "kinds": summary})
    print(f"{out}  샷 {len(shots)}개" + (f", 화면 종류 {len(summary)}가지" if summary else ""))
    if a.sheet:
        video = a.video or pr.get("file")
        if not video or not os.path.exists(video):
            die("한 장 요약을 만들려면 영상이 있어야 한다(--video).")
        info = do_probe(video, md5=False)
        if len(shots) > 120:
            die("샷이 120개를 넘는다. sheet 명령으로 구간을 나눠 뽑는다.")
        used = make_sheet(video, info, [x["mid"] for x in shots], a.sheet, a.cols, a.cell_height)
        print(f"{a.sheet}  샷 가운데 프레임 {len(used)}칸(왼쪽 위부터 샷 1, 2, 3 … 순서. 칸의 시각은 표의 '가운데' 칸과 같다)")
    if kinds:
        for k, v in sorted(summary.items(), key=lambda kv: -kv[1]["dur"]):
            print(f"  {k}: {v['dur']}초 ({round(v['share']*100)}%), {v['count']}번")


def bundle_grid(b):
    """측정을 잰 격자의 fps(모르면 None). canvas.fps 가 그 값이다. canvas 를 적기 전의 측정은 scan 의 fps_filter(--fps 로
    잰 것), 그것도 없으면 원본 격자로 쟀으므로 probe.fps 다."""
    for v in ((b.get("canvas") or {}).get("fps"), ((b.get("scan") or {}).get("settings") or {}).get("fps_filter"),
              (b.get("probe") or {}).get("fps")):
        if _num(v) and v > 0:
            return v
    return None


def load_bundle(p):
    if os.path.isdir(p):
        p = os.path.join(p, "measure.json")
    if not os.path.exists(p):
        die(f"측정 결과가 없다: {p}  (먼저 measure 를 돌린다)")
    with open(p, encoding="utf-8") as f:
        b = json.load(f)
    # 눈으로 확인해 고친 값: 같은 폴더의 corrections.json  {"scan.cuts_per_min": 57.7, "caption.hold.median": 0.83, "_why": "…"}
    # 측정 원본(measure.json)은 그대로 두고, 읽을 때만 덮어쓴다. 무엇을 덮었는지는 _corrections 에 남는다.
    cp = os.path.join(os.path.dirname(p), "corrections.json")
    if os.path.exists(cp):
        try:
            with open(cp, encoding="utf-8") as f:
                corr = json.load(f)
        except Exception as e:
            die(f"corrections.json 을 읽지 못했다: {cp} ({e})")
        if not isinstance(corr, dict):
            die(f"corrections.json 은 {{\"값 경로\": 고친 값}} 꼴이어야 한다: {cp}")
        applied = {}
        drop = corr.get("_drop_cuts")
        if drop is not None:
            # 가짜 컷(빠른 움직임·플래시가 컷으로 잡힌 것)의 시각 목록. 컷 목록에서 빼고 컷 수·샷 길이를 다시 낸다
            if not isinstance(drop, list) or not all(_num(v) for v in drop):
                die(f"corrections.json 의 _drop_cuts 는 가짜 컷의 시각(초) 목록이어야 한다. 예: [12.37, 15.63]  ({cp})")
            sc_ = b.get("scan") if isinstance(b.get("scan"), dict) else None
            if not sc_ or not isinstance(sc_.get("cuts"), list):
                die(f"corrections.json 에 _drop_cuts 가 있는데 측정 결과에 컷 목록(scan.cuts)이 없다: {p}")
            fps_ = (b.get("canvas") or {}).get("fps") or (b.get("probe") or {}).get("fps") or 30.0
            dur_ = (b.get("probe") or {}).get("duration") or 0.0
            cuts_ = list(sc_["cuts"])
            for v in drop:
                near = [c for c in cuts_ if abs(c["t"] - v) <= 1.5 / fps_]
                if not near:
                    die(f"corrections.json 의 _drop_cuts 에 적은 {v}초 근처(±1.5프레임)에 컷이 없다. "
                        f"measure.json 의 scan.cuts 에서 시각을 다시 읽는다({cp}).")
                cuts_.remove(min(near, key=lambda c: abs(c["t"] - v)))
            applied["_drop_cuts"] = {"from": len(sc_["cuts"]), "to": len(cuts_)}
            edges_ = [0.0] + [c["t"] for c in cuts_] + [dur_]
            shots_ = [edges_[q + 1] - edges_[q] for q in range(len(edges_) - 1)]
            sc_["cuts"] = cuts_
            sc_["cut_count"] = len(cuts_)
            if dur_:
                sc_["cuts_per_min"] = r(len(cuts_) / dur_ * 60, 1)
                sc_["shot_len"] = {"median": r(pct(shots_, 50)), "p10": r(pct(shots_, 10)), "max": r(max(shots_))}
            sc_["cuts_within_0.6s"] = [[cuts_[q - 1]["t"], cuts_[q]["t"]] for q in range(1, len(cuts_))
                                       if cuts_[q]["t"] - cuts_[q - 1]["t"] < 0.6]
        for path, val in corr.items():
            if path.startswith("_"):
                continue
            if val is not None and (isinstance(val, bool) or not isinstance(val, (int, float))):
                die(f"corrections.json 의 값은 숫자나 null 이어야 한다: {path}")
            cur, keys = b, path.split(".")
            for k in keys[:-1]:
                cur = cur.get(k) if isinstance(cur, dict) else None
            old = cur.get(keys[-1]) if isinstance(cur, dict) and keys[-1] in cur else "\0"
            if old == "\0" or not (old is None or _num(old)):
                # 없는 경로를 받아 주면 오타가 '고쳤다'로 적히고 값은 그대로다. 숫자가 아닌 자리(목록 등)를 덮으면 다른 판정이 깨진다
                die(f"corrections.json 의 경로 {path} 는 측정 결과(measure.json)에 있는 숫자 값이 아니다. 오타인지 확인한다. "
                    "예: scan.cuts_per_min, scan.shot_len.median, caption.changes_per_sec, caption.hold.median. "
                    "가짜 컷은 _drop_cuts 에 시각을 적는다.")
            applied[path] = {"from": old, "to": val}
            cur[keys[-1]] = val
        if applied:
            b["_corrections"] = {"file": cp, "why": corr.get("_why"), "values": applied}
    return b


def corrections_note(b):
    c = b.get("_corrections") if isinstance(b, dict) else None
    if not c:
        return None
    vals = ", ".join((f"컷 {v['from']}→{v['to']}개(가짜 컷 {v['from'] - v['to']}곳 뺌)" if k == "_drop_cuts" else f"{k} {v['from']}→{v['to']}")
                     for k, v in c["values"].items())
    return f"{b.get('label', '?')}: {vals}" + (f" ({c['why']})" if c.get("why") else "")


MARK = {"pass": "통과", "warn": "주의", "fail": "미달", "info": "참고", "na": "해당 없음", "none": "기준 없음"}

# (묶음, 이름, 값 경로, 단위, 레퍼런스와 견줄지)
METRICS = [
    ("리듬", "변화 사건 (10초당)", "scan.events_per_10s", "회", True),
    ("리듬", "변화 간격 중앙값", "scan.event_gap.median", "초", True),
    ("리듬", "변화 간격 최대", "scan.event_gap.max", "초", True),
    ("리듬", "잔잔한 프레임 비율", "scan.calm_share", "", True),
    ("리듬", "분당 컷", "scan.cuts_per_min", "회", True),
    ("리듬", "샷 길이 중앙값", "scan.shot_len.median", "초", True),
    ("리듬", "샷 길이 하위 10%", "scan.shot_len.p10", "초", True),
    ("리듬", "말 1낱말당 변화 사건", "scan.events_per_word", "회", True),
    ("시작", "첫 3초 변화 사건", "scan.first3s.events", "회", True),
    ("시작", "첫 3초 움직이는 프레임 비율", "scan.first3s.active_share", "", True),
    ("시작", "첫 3초 평균 변화량", "scan.first3s.mean_ydif", "", True),
    ("리듬", "전체 평균 변화량", "scan.mean_ydif", "", True),
    ("리듬", "초당 변화 에너지 중앙값", "ambient.energy.p50", "", True),
    ("리듬", "조용한 초 비율", "ambient.share.quiet", "", True),
    ("리듬", "바쁜 초 비율", "ambient.share.busy", "", True),
    ("리듬", "느린 확대 비율", "ambient.zoom.share", "", True),
    ("끝", "끝 화면 유지", "scan.end.hold", "초", True),
    ("끝", "마지막 말 뒤 길이", "speech.after_speech", "초", True),
    ("자막", "글자 교체 (초당)", "caption.changes_per_sec", "회", True),
    ("자막", "말 1낱말당 글자 교체", "caption.changes_per_word", "회", True),
    ("자막", "한 화면 유지 중앙값", "caption.hold.median", "초", True),
    ("자막", "한 화면 유지 하위 10%", "caption.hold.p10", "초", True),
    ("자막", "0.3초 이하 비율", "caption.hold.share_le_0.3s", "", True),
    ("자막", "1초 이상 비율", "caption.hold.share_ge_1s", "", True),
    ("자막", "교체에 걸린 프레임", "caption.anim_frames.median", "프레임", True),
    ("소리", "음량", "audio.lufs", "LUFS", True),
    ("소리", "음량 범위", "audio.lra", "LU", True),
    ("소리", "말 속도", "speech.chars_per_sec", "자/초", True),
]


# universal_rows 가 읽는 기준 항목. --baseline 파일의 universal 에 이 가운데 하나도 없으면 채점할 것이 없다
SCORE_STD_KEYS = ("spec", "first_frame", "first_sound_max", "cut_pair_min_gap", "frozen_max", "calm_max",
                  "end_hold", "loudness", "true_peak_max", "reading_speed_max")


def universal_rows(ours, U, off=None):
    """취향과 상관없는 기준(규격, 결함, 음량 등)으로 한 편을 판정한다.
    프로필에 기준이 없는 항목({"standard": null})은 값만 적고 판정을 none('기준 없음')으로 둔다.
    off 는 프로필에 기준이 있어도 이번에는 걸지 않을 항목이다({항목 이름: 까닭}). 긴 영상에서 숏폼 기준을 뺄 때 쓴다.
    그 항목도 '기준 없음'으로 나온다. '기준 없음' 줄의 까닭 칸(어디)에는 왜 판정하지 않았는지가 적힌다."""
    rows, eyes = [], []
    NO = "기준 없음"
    off = off or {}

    def add(group, name, value, standard, verdict, note=""):
        rows.append({"group": group, "name": name, "value": value, "standard": standard,
                     "verdict": verdict, "note": note})

    def std(key):
        x = U.get(key)
        return x if has_std(x) and key not in off else None

    def no_std(key):
        """프로필이 이 항목에 기준이 없다고 적었는가({"standard": null})."""
        return key in U and not has_std(U[key])

    def why(key):
        """'기준 없음' 줄의 까닭 칸: 이번에 걸지 않은 항목이면 그 까닭, 아니면 프로필에 기준이 없다는 말."""
        return off[key] if key in off and not no_std(key) else "이 프로필에 기준이 없다"

    p, s, au = ours.get("probe", {}), ours.get("scan", {}), ours.get("audio", {})
    W, H, fps = p.get("width"), p.get("height"), p.get("fps")
    # ── 보편 기준 ──
    spec = std("spec")
    if spec:
        vert = W and H and abs(W / H - 9 / 16) < 0.01
        add("규격", "화면", f"{W}×{H} {fps}fps",
            f"{spec['width']}×{spec['height']} [영상](더 큰 9:16도 통과), 짝수 크기",
            "pass" if vert and W >= spec["width"] and H % 2 == 0 and W % 2 == 0 else "fail",
            "" if vert else "세로 9:16이 아니다")
    else:
        add("규격", "화면", f"{W}×{H} {fps}fps", NO, "none", why("spec"))
    add("규격", "프레임레이트 일정", "가변" if p.get("variable_fps") else "일정", "일정",
        "warn" if p.get("variable_fps") else "pass",
        "가변 프레임레이트 원본은 프레임 번호 계산이 어긋난다. 일정하게 바꿔서 쓴다." if p.get("variable_fps") else "")
    add("규격", "측정 범위", f"{round((s.get('coverage') or 0)*100)}%", "100%",
        "pass" if (s.get("coverage") or 0) >= 0.99 else "warn")
    f3 = s.get("first3s", {})
    first = "검정" if f3.get("first_frame_black") else "그림 있음"
    ffs = U.get("first_frame")
    if has_std(ffs) and ffs.get("standard") != "not_black":
        die(f"프로필의 first_frame.standard 는 \"not_black\"(첫 프레임이 검정이면 미달)이나 null(기준 없음)이어야 한다: {ffs.get('standard')!r}")
    if "first_frame" in off or no_std("first_frame"):
        add("시작", "첫 프레임", first, NO, "none", why("first_frame"))
    else:                    # first_frame 항목이 없는 기준 파일(이 규칙이 코드에 있던 때 만든 것)은 옛 판처럼 판정한다
        add("시작", "첫 프레임", first, "첫 프레임부터 그림이 보인다", "fail" if f3.get("first_frame_black") else "pass")
    if au.get("has_audio"):
        fs = au.get("first_sound")
        fsm = std("first_sound_max")
        if fsm:
            add("시작", "첫 소리까지", f"{fs}초", f"{fsm['value']}초 안 [{fsm['source']}]",
                "pass" if fs is not None and fs <= fsm["value"] else "warn")
        else:
            add("시작", "첫 소리까지", f"{fs}초", NO, "none", why("first_sound_max"))
    bi = s.get("black_inserts", [])
    add("결함", "컷 사이 검정 끼임", f"{len(bi)}곳", "0곳", "pass" if not bi else "fail",
        ", ".join(ts(b["t"]) for b in bi[:6]))
    for b in bi[:6]:
        eyes.append((b["t"], "검정 프레임 끼임"))
    if "cut_pair_min_gap" in off or no_std("cut_pair_min_gap"):
        add("결함", "짧은 간격으로 컷 두 번", "-", NO, "none", why("cut_pair_min_gap"))
    else:
        gap = U.get("cut_pair_min_gap", {}).get("value", 0.6)
        cl_ = s.get("cuts") or []
        tw = [[cl_[i - 1]["t"], cl_[i]["t"]] for i in range(1, len(cl_)) if cl_[i]["t"] - cl_[i - 1]["t"] < gap] \
            if cl_ else s.get("cuts_within_0.6s", [])
        add("결함", f"{gap}초 안에 컷 두 번", f"{len(tw)}곳", "실사: 얼굴 위에서는 0곳 [영상]",
            "pass" if not tw else "warn", ", ".join(ts(x[0]) for x in tw[:6]) + (" — 얼굴 위 컷인지 눈으로 확인(그래픽 영상이면 참고)" if tw else ""))
        for x in tw[:6]:
            eyes.append((x[0], f"{gap}초 안 컷 두 번"))
    min_still = (s.get("settings") or {}).get("min_still", 1.0)      # 기준이 없을 때는 scan 이 잡은 구간 수만 적는다
    fr = [x for x in s.get("frozen", []) if not x.get("at_end")]
    fm = std("frozen_max")
    if fm:
        lim = fm["value"]
        long_fr = [x for x in fr if x["dur"] >= lim]
        add("리듬", f"멈춘 구간({lim}초 이상)", f"{len(long_fr)}곳",
            f"0곳 [{fm['source']}]", "pass" if not long_fr else "warn",
            ", ".join(f"{ts(x['start'])}부터 {x['dur']}초" for x in long_fr[:6]))
        for x in long_fr[:6]:
            eyes.append((x["start"], f"멈춘 구간 {x['dur']}초"))
    else:
        add("리듬", f"멈춘 구간({min_still}초 이상)", f"{len(fr)}곳", NO, "none", why("frozen_max"))
    cm = std("calm_max")
    if cm:
        cl = [x for x in s.get("calm", []) if not x.get("at_end") and x["dur"] >= cm["value"]]
        add("리듬", f"잔잔한 구간({cm['value']}초 이상)", f"{len(cl)}곳",
            f"레퍼런스 범위 또는 0곳 [{cm['source']}]", "pass" if not cl else "warn",
            ", ".join(f"{ts(x['start'])}부터 {x['dur']}초" for x in cl[:6]))
        for x in cl[:6]:
            eyes.append((x["start"], f"잔잔한 구간 {x['dur']}초"))
    else:
        add("리듬", f"잔잔한 구간({min_still}초 이상)",
            f"{len([x for x in s.get('calm', []) if not x.get('at_end')])}곳", NO, "none", why("calm_max"))
    eh = get(s, "end.hold")
    tail = get(ours, "speech.after_speech")
    ehs = std("end_hold")
    if ehs:
        lo, hi = ehs["min"], ehs["max"]
        if tail is not None:
            add("끝", "마지막 말 뒤 길이", f"{tail}초 (멈춘 화면 {eh}초)", f"{lo}~{hi}초 [영상] (마지막 말에서 바로 끝나는 원본일 때)",
                "pass" if lo - 0.04 <= tail <= hi + 0.04 else "info",
                "핵심 화면이 남는지, 마지막 말이 잘리지 않았는지 last2s.png 로 확인")
        else:
            add("끝", "끝 화면 유지", f"{eh}초", f"{lo}~{hi}초 [영상] (마지막 말에서 바로 끝나는 원본일 때)",
                "pass" if eh is not None and lo - 0.04 <= eh <= hi + 0.04 else "info",
                "화면이 멈춘 길이로 잰 값이다. 끝 화면이 움직이면 0초로 나온다. measure 에 --words 를 주면 '마지막 말 뒤 길이'로 잰다. last2s.png 확인")
    elif tail is not None:
        add("끝", "마지막 말 뒤 길이", f"{tail}초 (멈춘 화면 {eh}초)", NO, "none", why("end_hold"))
    else:
        add("끝", "끝 화면 유지", f"{eh}초", NO, "none", why("end_hold"))
    if au.get("has_audio"):
        lu = au.get("lufs")
        if au.get("silent"):
            add("소리", "소리", "트랙은 있으나 무음", "소리를 비워 두지 않는다 [영상]", "fail")
        ld = std("loudness")
        if ld:
            tgt, tol = ld["target"], ld["tolerance"]
            add("소리", "최종 음량", f"{lu} LUFS", f"{tgt} LUFS [영상] ±{tol} [{ld.get('tolerance_source', '기본값')}]",
                "pass" if lu is not None and abs(lu - tgt) <= tol else ("info" if au.get("silent") else "fail"))
        else:
            add("소리", "최종 음량", f"{lu} LUFS", NO, "none", why("loudness"))
        tp = au.get("true_peak")
        tpm = std("true_peak_max")
        if tpm:
            add("소리", "최대 피크", f"{tp} dBTP", f"{tpm['value']} dBTP 이하 [영상]",
                "pass" if tp is not None and tp <= tpm["value"] else ("info" if au.get("silent") else "fail"))
        else:
            add("소리", "최대 피크", f"{tp} dBTP", NO, "none", why("true_peak_max"))
        add("소리", "끝이 뚝 끊김", "예" if au.get("abrupt_end") else "아니오", "음악이 부드럽게 끝난다 [영상]",
            "info" if au.get("abrupt_end") else "pass",
            "끝 무음 없이 본문 크기로 끝난다. 바로 끊는 끝맺음을 일부러 고른 것인지, 잘린 것인지 확인한다" if au.get("abrupt_end") else "")
    else:
        add("소리", "소리", "없음", "소리를 비워 두지 않는다 [영상]", "fail")
    fl = s.get("flashes", [])
    add("결함", "깜빡임", f"{len(fl)}회", "레퍼런스에서 센 횟수 안 [영상]", "info" if fl else "pass",
        ", ".join(ts(x["t"]) for x in fl[:8]))
    for x in fl[:4]:
        eyes.append((x["t"], "깜빡임"))
    cap = ours.get("caption")
    if cap and get(ours, "speech.chars") and cap.get("change_count"):
        per_screen = f"화면당 평균 {r(get(ours,'speech.chars')/cap['change_count'],1)}자"
        rs = std("reading_speed_max")
        if rs:
            add("자막", "읽기 속도 가늠", per_screen,
                f"한 화면 유지 시간 ≥ 글자 수 ÷ {rs['value']} [{rs['source']}]", "info",
                "화면별 글자 수와 유지 시간은 자막 표에서 따로 확인")
        else:
            add("자막", "읽기 속도 가늠", per_screen, NO, "none", why("reading_speed_max"))

    return rows, eyes


def cmd_score(a):
    ours = load_bundle(a.ours)
    refs = [load_bundle(p) for p in (a.refs or [])]
    prev = load_bundle(a.prev) if a.prev else None
    p = ours.get("probe", {})
    if a.baseline:
        try:
            with open(a.baseline, encoding="utf-8") as f:
                base = json.load(f)
        except OSError as e:
            die(f"--baseline 파일을 읽지 못했다: {a.baseline} ({e.strerror})")
        except ValueError as e:
            die(f"--baseline 파일이 올바른 JSON 이 아니다: {a.baseline} ({e})")
        if not isinstance(base, dict) or not isinstance(base.get("universal"), dict):
            die(f"--baseline 파일에 \"universal\" 기준 묶음이 없다: {a.baseline}")
        if not any(k in base["universal"] for k in SCORE_STD_KEYS):
            die(f"--baseline 파일의 \"universal\"에 score 가 읽을 기준이 없다: {a.baseline} "
                f"(읽는 항목: {', '.join(SCORE_STD_KEYS)})")
        prof_name = str(base.get("profile") or os.path.splitext(os.path.basename(a.baseline))[0])
        prof_how = "--baseline 으로 준 파일"
    else:
        prof_name, base = load_profile(a.profile, p.get("width"), p.get("height"))
        prof_how = "화면 크기로 골랐다" if a.profile in (None, "auto") else "--profile 로 골랐다"
    U = base["universal"]
    # 길이 갈래. 어느 항목이 숏폼에서 온 기준인지와 긴 것의 문턱은 코드가 아니라 프로필의 length 에 적혀 있다
    rule = base.get("length") if isinstance(base.get("length"), dict) else {}
    limit = rule.get("long_over_s") if _num(rule.get("long_over_s")) and rule.get("long_over_s") > 0 else None
    if a.length == "auto":
        length = "long" if limit and (p.get("duration") or 0) > limit else "short"
        length_how = (f"{limit:g}초 초과" if length == "long" else f"{limit:g}초 이하") if limit \
            else "이 기준 파일에 길이 규칙이 없어 가르지 않았다"
    else:
        length, length_how = a.length, "--length 로 정했다"
    off = {k: "긴 영상이라 숏폼 기준을 걸지 않았다" for k in (rule.get("short_only") or {})} if length == "long" else {}
    if length == "long" and not rule:
        length_how += ". 이 기준 파일에 길이 규칙이 없어 기준을 그대로 걸었다"
    rows, eyes = universal_rows(ours, U, off)
    # 이전 판도 우리 영상의 길이 갈래(off)로 채점한다. 이전 판의 길이로 따로 가르지 않는다(같은 기준으로 견주려는 것)
    prev_rows = {(x["group"], x["name"]): x for x in universal_rows(prev, U, off)[0]} if prev else {}
    n_none = sum(1 for x in rows if x["verdict"] == "none")

    # ── 레퍼런스와 나란히 ──
    cmp_rows = []
    for group, name, path, unit, _ in METRICS:
        ov = get(ours, path)
        rv = [get(x, path) for x in refs]
        rv_ok = [v for v in rv if isinstance(v, (int, float))]
        if ov is None and not rv_ok:
            continue
        verdict, band = "info", ""
        if rv_ok and isinstance(ov, (int, float)):
            lo_, hi_ = min(rv_ok), max(rv_ok)
            span = max(abs(hi_), abs(lo_), 1e-9)
            slack = max(0.1 * span, 1e-9)
            band = f"{lo_}~{hi_}" if lo_ != hi_ else f"{lo_}"
            if lo_ - slack <= ov <= hi_ + slack:
                verdict = "pass"
            else:
                verdict = "warn"
                band += " (우리가 " + ("낮다" if ov < lo_ else "높다") + ")"
        cmp_rows.append({"group": group, "name": name, "unit": unit, "ours": ov, "refs": rv, "band": band,
                         "verdict": verdict, "prev": get(prev, path) if prev else None})

    # ── 출력 ──
    L = [f"# 검수표: {ours.get('label')}", ""]
    L.append(f"- 영상: `{p.get('file')}` ({p.get('duration')}초)")
    L.append(f"- 프로필: {prof_name} ({prof_how}) · 길이: {'긴 것' if length == 'long' else '짧은 것'}({length_how})"
             + (f". 기준을 걸지 않은 항목 {n_none}개는 '기준 없음'으로 나오고 미달·주의 수에 들지 않는다." if n_none else ""))
    L.append(f"- 레퍼런스: " + (", ".join(x.get("label", "?") for x in refs) if refs else "없음(보편 기준만 적용, 스타일 값은 견줄 대상이 없다)"))
    L.append("- 표의 값은 모두 [측정]이다. 기준의 [영상]은 노하우 원문에 나온 값, [기본값]은 이 도구가 정한 출발점이다(레퍼런스를 재면 그 값으로 바꾼다).")
    seen_ = set()
    for b_ in [ours] + refs + ([prev] if prev else []):
        note_ = corrections_note(b_)
        if note_ and note_ not in seen_:
            seen_.add(note_)
            L.append(f"- **고친 값을 썼다**(corrections.json, 눈으로 확인해 고친 값이 측정값을 덮는다) — {note_}")

    # 편집 틀이 다른 영상끼리 리듬을 견주면 틀린 처방이 나온다. 화면이 늘 조금씩 움직이는지(실사·그레인)로 가늠한다.
    def looks_live(b):
        sc = b.get("scan") or {}
        v, eps = sc.get("ydif_p5"), (sc.get("settings") or {}).get("calm_eps")
        return None if v is None or eps is None else v > eps
    mine = looks_live(ours)
    other = [x.get("label", "?") for x in refs if looks_live(x) is not None and looks_live(x) != mine] if mine is not None else []
    if other:
        L.append(f"- **편집 틀이 다르다**: 우리 영상은 {'실사·그레인' if mine else '그래픽(멈춘 화면이 있는 영상)'}으로 보이는데 "
                 f"{', '.join(other)}은(는) {'그래픽' if mine else '실사·그레인'}으로 보인다. "
                 "아래 표의 리듬·변화량 줄(잔잔한 프레임 비율, 평균 변화량, 움직이는 프레임 비율)은 이 레퍼런스와 견주지 않는다. "
                 "같은 틀의 레퍼런스를 구하거나, 그 줄의 판정을 처방에 쓰지 않는다.")
    # 격자가 다른 측정끼리는 같은 영상도 리듬 값이 10~20% 다르다. 1% 안은 같은 격자로 본다(59.94 와 60. fps_grid 의 여유와 같다)
    grid_note = None
    if refs or prev:
        g0 = bundle_grid(ours)
        others = [(x.get("label", "?"), x) for x in refs] + ([(f"{prev.get('label', '?')}(이전 판)", prev)] if prev else [])
        unknown = [n for n, x in [("우리 영상", ours)] + others if bundle_grid(x) is None]
        differ = [{"label": n, "fps": bundle_grid(x)} for n, x in others
                  if g0 and bundle_grid(x) and abs(bundle_grid(x) - g0) > 0.01 * g0]
        if differ:
            L.append(f"- **격자가 다르다**: 우리 영상은 {g0:g}fps 격자로 쟀는데 "
                     + ", ".join(f"{d['label']} {d['fps']:g}fps" for d in differ)
                     + " 격자로 잰 측정과 견준다. 같은 영상도 격자가 다르면 리듬 값(잔잔한 프레임 비율, 멈춘 구간, 변화 사건)이 "
                     "10~20% 달라진다. 견주는 측정을 모두 measure --fps 로 같은 격자에 맞춰 다시 잰다.")
        if unknown:
            L.append(f"- **격자를 알 수 없다**: {', '.join(unknown)}의 측정에 fps 기록이 없어 격자가 같은지 보지 못했다. "
                     "measure 로 다시 재면 기록된다.")
        if differ or unknown:
            grid_note = {"ours": g0, "differ": differ, "unknown": unknown}
    if prev:
        L.append(f"- 이전 판: {prev.get('label')} — '이전' 칸은 같은 측정기로 잰 고치기 전 값이다.")
        L += ["", "## 보편 기준", "", "| 묶음 | 항목 | 이전 | 우리 값 | 기준 | 판정 | 어디 |", "| --- | --- | --- | --- | --- | --- | --- |"]
        for x in rows:
            pv = prev_rows.get((x["group"], x["name"]))
            was = f"{pv['value']} ({MARK[pv['verdict']]})" if pv else "-"
            L.append(f"| {x['group']} | {x['name']} | {was} | {x['value']} | {x['standard']} | {MARK[x['verdict']]} | {x['note']} |")
    else:
        L += ["", "## 보편 기준", "", "| 묶음 | 항목 | 우리 값 | 기준 | 판정 | 어디 |", "| --- | --- | --- | --- | --- | --- |"]
        for x in rows:
            L.append(f"| {x['group']} | {x['name']} | {x['value']} | {x['standard']} | {MARK[x['verdict']]} | {x['note']} |")
    L += ["", "## 레퍼런스와 나란히" if refs else "## 스타일 값(견줄 레퍼런스 없음)", ""]
    head = "| 묶음 | 항목 | " + ("이전 | " if prev else "") + "우리 | " + " | ".join(x.get("label", f"R{i+1}") for i, x in enumerate(refs)) + (" | 레퍼런스 범위 | 판정 |" if refs else "|")
    L.append(head)
    L.append("| " + " | ".join(["---"] * (head.count("|") - 1)) + " |")
    for x in cmp_rows:
        u = (" " + x["unit"]) if x["unit"] else ""
        cells = [x["group"], x["name"]]
        if prev:
            cells.append(f"{x['prev']}" if x["prev"] is not None else "-")
        cells.append(f"{x['ours']}{u}" if x["ours"] is not None else "-")
        cells += [f"{v}" if v is not None else "-" for v in x["refs"]]
        if refs:
            cells += [x["band"] or "-", MARK[x["verdict"]] if x["band"] else "-"]
        L.append("| " + " | ".join(cells) + " |")
    L += ["", "## 눈으로 볼 곳", ""]
    if eyes:
        kit = os.path.abspath(__file__)
        for tt, why in sorted(set(eyes))[:16]:
            L.append(f"- {ts(tt)} {why}: `python3 -I {shlex.quote(kit)} strip {shlex.quote(str(p.get('file')))} --at {tt} -o strip_{tt:.2f}.png`")
    else:
        L.append("- 자동으로 잡힌 곳 없음. first3s.png, last2s.png, sheet.png 는 그래도 직접 본다.")
    L += ["", "## 이 표가 말해 주지 않는 것", "",
          "- 읽기(조사만 남은 화면, 뜻이 안 통하는 화면), 그림과 문장이 맞는지, 글자 대비, 자막 싱크, 효과음은 여기서 재지 않았다. references/qa.md 의 항목으로 따로 확인한다.",
          "- 소리 값은 잰 것이지 들은 것이 아니다. 귀로 확인할 시각 목록을 사람에게 준다."]
    text = "\n".join(L) + "\n"
    fails = sum(1 for x in rows if x["verdict"] == "fail")
    warns = sum(1 for x in rows if x["verdict"] == "warn") + sum(1 for x in cmp_rows if x["verdict"] == "warn")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
        card = {"universal": rows, "compare": cmp_rows, "eyes": [{"t": t_, "why": w_} for t_, w_ in sorted(set(eyes))],
                "profile": prof_name, "length": length}
        if grid_note:
            card["grid"] = grid_note
        write_json(os.path.splitext(a.out)[0] + ".json", card)
        print(f"{a.out}  미달 {fails}개, 주의 {warns}개")
    else:
        print(text)


# ───────────────────────── 명령줄 ─────────────────────────

def main():
    ap = argparse.ArgumentParser(prog="shorts_kit.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="cmd")

    def scan_opts(p):
        for k, v in SCAN_DEFAULTS.items():
            p.add_argument("--" + k.replace("_", "-"), dest=k, type=type(v), default=None,
                           help=f"기본 {v}")

    p = sub.add_parser("probe", help="규격 확인")
    p.add_argument("video"); p.add_argument("--no-md5", action="store_true"); p.set_defaults(fn=cmd_probe)

    def fps_opt(p):
        p.add_argument("--fps", help="공통 fps 로 재기: 이 fps 로 프레임을 골라(섞지 않는다) 그 격자에서 잰다. "
                                     "원본 fps 가 다른 영상끼리 견줄 때 같은 값을 준다. 예: 30")

    p = sub.add_parser("scan", help="프레임 전수 측정")
    p.add_argument("video"); p.add_argument("-o", "--out"); p.add_argument("--frames-csv")
    scan_opts(p); fps_opt(p); p.set_defaults(fn=cmd_scan)

    p = sub.add_parser("audio", help="음량·피크·쉼")
    p.add_argument("media"); p.add_argument("-o", "--out")
    p.add_argument("--speech-only", action="store_true", help="말소리만 있는 트랙(쉼과 말 속도를 믿을 수 있다)")
    p.add_argument("--silence-db", type=float, default=-35.0)
    p.add_argument("--min-gap", "--min-pause", dest="min_gap", type=float, default=None,
                   help="쉼으로 볼 최소 길이(초). 기본 0.25, 말소리만 있는 트랙에서 하나도 안 잡히면 0.1 로 다시 잰다")
    p.set_defaults(fn=cmd_audio)

    p = sub.add_parser("roi", help="한 영역의 교체 시각과 유지 시간")
    p.add_argument("video"); p.add_argument("--crop", required=True, help="x:y:w:h (px 또는 %%)")
    p.add_argument("--ink-min", type=int, help="이 밝기 이상인 화소만 글자로 본다(밝은 글자, 예 200)")
    p.add_argument("--ink-max", type=int, help="이 밝기 이하인 화소만 글자로 본다(어두운 글자, 예 60)")
    p.add_argument("--thr", type=float, help="교체로 볼 변화량(안 주면 자동)")
    p.add_argument("--list", action="store_true", help="교체 시각을 모두 출력")
    fps_opt(p)
    p.add_argument("-o", "--out"); p.set_defaults(fn=cmd_roi)

    p = sub.add_parser("bbox", help="글자가 영상 내내 차지한 범위와 안전 영역 침범")
    p.add_argument("video"); p.add_argument("--crop", help="x:y:w:h (안 주면 화면 전체)")
    p.add_argument("--ink-min", type=int, help="이 밝기 이상인 화소만 글자로 본다(밝은 글자, 예 200)")
    p.add_argument("--ink-max", type=int, help="이 밝기 이하인 화소만 글자로 본다(어두운 글자, 예 60)")
    p.add_argument("--safe-zone", default=None,
                   help="위,아래,왼쪽,오른쪽[,오른쪽 띠가 시작하는 높이] 비율. 안 주면 프로필의 값을 쓴다")
    p.add_argument("--profile", default="auto",
                   help="안전 영역을 읽을 프로필: auto(화면 크기로 고른다. 기본), vertical-short, landscape, square")
    p.add_argument("--min-area", type=float, default=64, help="이보다 작은 범위(px²)는 티로 보고 버린다")
    p.add_argument("-o", "--out"); p.set_defaults(fn=cmd_bbox)

    p = sub.add_parser("measure", help="한 편을 통째로 재서 폴더에 저장")
    p.add_argument("video"); p.add_argument("--out", required=True, help="결과 폴더")
    p.add_argument("--label", help="표에 쓸 이름(예: R1, v2)")
    p.add_argument("--caption-roi", help="자막 영역 x:y:w:h")
    p.add_argument("--ink-min", type=int); p.add_argument("--ink-max", type=int)
    p.add_argument("--roi-thr", type=float)
    p.add_argument("--words", help="낱말 시각 JSON(있으면 '말 1낱말당' 값도 낸다)")
    p.add_argument("--speech-only", action="store_true")
    p.add_argument("--no-sheet", action="store_true")
    p.add_argument("--no-ambient", action="store_true", help="초당 변화 에너지(ambient)를 같이 재지 않는다")
    scan_opts(p); fps_opt(p); p.set_defaults(fn=cmd_measure)

    p = sub.add_parser("ambient", help="초당 변화 에너지(조용한 초·보통 초·바쁜 초)와 느린 확대")
    p.add_argument("video"); p.add_argument("-o", "--out")
    p.add_argument("--rate", type=float, default=None, help="1초에 몇 장을 볼지. 기본 10")
    p.add_argument("--quiet-max", dest="quiet_max", type=float, default=None, help="이 에너지 미만이면 조용한 초. 기본 1.0")
    p.add_argument("--busy-min", dest="busy_min", type=float, default=None, help="이 에너지 이상이면 바쁜 초. 기본 10.0")
    p.add_argument("--zoom-min-rate", dest="zoom_min_rate", type=float, default=None,
                   help="느린 확대로 볼 최소 속도(%%/초). 기본 0.3")
    p.add_argument("--no-zoom", action="store_true", help="느린 확대를 재지 않는다")
    p.set_defaults(fn=cmd_ambient)

    p = sub.add_parser("score", help="검수표 만들기")
    p.add_argument("ours", help="우리 영상의 측정 폴더(또는 measure.json)")
    p.add_argument("--refs", nargs="*", help="레퍼런스 측정 폴더들")
    p.add_argument("--prev", help="고치기 전 판의 측정 폴더(전후 비교 칸이 생긴다)")
    p.add_argument("--profile", default="auto",
                   help="기준값을 읽을 프로필: auto(우리 영상의 화면 크기로 고른다. 기본), vertical-short, landscape, square")
    p.add_argument("--length", choices=["auto", "short", "long"], default="auto",
                   help="길이 갈래: auto(영상 길이가 프로필의 length.long_over_s 초를 넘으면 long. 기본), short, long. "
                        "long 이면 숏폼에서 온 기준(프로필의 length.short_only)을 걸지 않는다. 긴 영상의 발췌를 채점할 때는 long 을 준다")
    p.add_argument("--baseline", help="따로 만든 기준값 파일. 주면 --profile 보다 먼저다")
    p.add_argument("-o", "--out", help="검수표 .md 경로"); p.set_defaults(fn=cmd_score)

    p = sub.add_parser("still", help="프레임 한 장")
    p.add_argument("video"); p.add_argument("--at", type=float, required=True); p.add_argument("-o", "--out", required=True)
    p.add_argument("--grid", action="store_true", help="측정선과 좌표 표시")
    p.add_argument("--grid-step", type=int, default=108, help="측정선 간격 px (기본 108)")
    p.add_argument("--safe", action="store_true", help="플랫폼 화면 요소가 덮는 영역 표시")
    p.add_argument("--safe-zone", default=None,
                   help="위,아래,왼쪽,오른쪽 비율과 오른쪽(버튼) 띠가 시작하는 높이 비율. 안 주면 프로필의 값(어림값)을 쓴다. "
                        "프로젝트에 정한 값이 있으면 그것을 준다")
    p.add_argument("--profile", default="auto",
                   help="안전 영역을 읽을 프로필: auto(화면 크기로 고른다. 기본), vertical-short, landscape, square")
    p.add_argument("--crop"); p.add_argument("--scale", type=float, default=1.0)
    p.set_defaults(fn=cmd_still)

    p = sub.add_parser("sheet", help="개요 시트")
    p.add_argument("video"); p.add_argument("-o", "--out", required=True)
    p.add_argument("--every", type=float, help="이 간격(초)마다"); p.add_argument("--n", type=int, help="고르게 n장")
    p.add_argument("--times", help="쉼표로 나눈 시각들"); p.add_argument("--start", type=float); p.add_argument("--end", type=float)
    p.add_argument("--cols", type=int, default=6); p.add_argument("--cell-height", type=int, default=320)
    p.add_argument("--crop"); p.set_defaults(fn=cmd_sheet)

    p = sub.add_parser("shots", help="샷(컷과 컷 사이)별 표와 한 장 요약, 화면 종류별 시간 비율")
    p.add_argument("measure", help="measure 가 만든 폴더(또는 measure.json)")
    p.add_argument("-o", "--out", help="표(.md) 경로. 기본: 측정 폴더의 shots.md")
    p.add_argument("--sheet", help="샷마다 가운데 프레임 한 장씩 모은 그림(.png)")
    p.add_argument("--video", help="영상 경로(기본: 측정할 때의 경로)")
    p.add_argument("--kinds", help="화면 종류를 적은 파일. 한 줄에 '샷번호 종류' (예: 3 인물)")
    p.add_argument("--cols", type=int, default=8); p.add_argument("--cell-height", type=int, default=300)
    p.set_defaults(fn=cmd_shots)

    p = sub.add_parser("strip", help="연속 프레임 띠")
    p.add_argument("video"); p.add_argument("--at", type=float, required=True); p.add_argument("-o", "--out", required=True)
    p.add_argument("--before", type=int, default=3); p.add_argument("--after", type=int, default=8)
    p.add_argument("--step", type=int, default=1, help="프레임 간격"); p.add_argument("--crop")
    p.add_argument("--cell-height", type=int); p.set_defaults(fn=cmd_strip)

    p = sub.add_parser("compare", help="우리 영상과 레퍼런스의 연속 프레임 띠를 나란히")
    p.add_argument("ours"); p.add_argument("ref"); p.add_argument("-o", "--out", required=True)
    p.add_argument("--ours-at", type=float, required=True); p.add_argument("--ref-at", type=float, required=True)
    p.add_argument("--before", type=int, default=2); p.add_argument("--after", type=int, default=9)
    p.add_argument("--step", type=int, default=1); p.add_argument("--ours-crop"); p.add_argument("--ref-crop")
    p.set_defaults(fn=cmd_compare)

    p = sub.add_parser("contrast", help="글자 대비비")
    p.add_argument("video"); p.add_argument("--at", required=True, help="시각(쉼표로 여러 개)")
    p.add_argument("--crop", required=True, help="글자 한 덩어리를 감싸는 영역 x:y:w:h")
    p.add_argument("--text", choices=["light", "dark"], help="글자가 밝은지 어두운지(안 주면 적은 쪽을 글자로 본다)")
    p.add_argument("-o", "--out"); p.set_defaults(fn=cmd_contrast)

    p = sub.add_parser("colors", help="대표 색(HEX)과 면적 비율, 두 색의 차이(ΔE)")
    p.add_argument("video", nargs="?"); p.add_argument("--at", help="시각(쉼표로 여러 개). 안 주면 고르게 --n 장")
    p.add_argument("--n", type=int, default=12); p.add_argument("--crop"); p.add_argument("-k", type=int, default=6)
    p.add_argument("--swatch", help="색 띠 이미지 저장"); p.add_argument("--delta", nargs=2, metavar="HEX")
    p.add_argument("-o", "--out"); p.set_defaults(fn=cmd_colors)

    p = sub.add_parser("layout", help="영상 전체를 겹쳐 글·그림이 놓이는 자리 보기(배치가 되풀이되나)")
    p.add_argument("video"); p.add_argument("-o", "--out", help="겹침 그림(.png)")
    p.add_argument("--json", help="수치(.json)"); p.add_argument("--every", type=float, help="표본 간격(초). 기본: 길이÷120, 최소 0.25")
    p.add_argument("--thr", type=int, default=20, help="윤곽으로 볼 밝기 차이(0~255)")
    p.set_defaults(fn=cmd_layout)

    p = sub.add_parser("track", help="글자·요소의 등장 움직임 재기")
    p.add_argument("video"); p.add_argument("--at", type=float, required=True, help="요소가 등장하는 시각(초)")
    p.add_argument("--crop", required=True, help="요소 하나만 들어가는 영역 x:y:w:h (움직이는 범위까지 포함)")
    p.add_argument("--before", type=int, default=3); p.add_argument("--after", type=int, default=14)
    p.add_argument("--ink-min", type=int, help="이 밝기 이상을 대상으로 본다(밝은 글자)")
    p.add_argument("--ink-max", type=int, help="이 밝기 이하를 대상으로 본다(어두운 글자)")
    p.add_argument("--diff", action="store_true", help="범위 첫 프레임과 달라진 화소를 대상으로 본다(배경이 멈춰 있을 때)")
    p.add_argument("--diff-thr", type=int, default=28)
    p.add_argument("--keep-bg", action="store_true", help="등장 전 프레임에 있던 화소를 빼지 않는다")
    p.add_argument("--strip", help="같은 범위의 연속 프레임 띠도 저장"); p.add_argument("-o", "--out")
    p.set_defaults(fn=cmd_track)

    p = sub.add_parser("onsets", help="낱말 정렬 결과를 소리 에너지로 검증")
    p.add_argument("audio", help="말소리 트랙(가능하면 음악 없는 것)"); p.add_argument("--words", required=True)
    p.add_argument("--n", type=int, default=8, help="있어야 하는 기준점 수(모자라면 경고)")
    p.add_argument("--fps", type=float, default=30.0)
    p.add_argument("--min-pause", type=float, default=0.10, help="쉼으로 볼 최소 길이(초)")
    p.add_argument("--tol", type=float, default=2.0, help="허용 오차(프레임)")
    p.add_argument("--spectro", help="기준점 스펙트로그램을 저장할 폴더(빨간 선 = 정렬 시각, 초록 선 = 소리에서 잰 시작)")
    p.add_argument("--fix", metavar="OUT", help="쉼 뒤 낱말의 시작을 소리가 다시 나는 시각으로 옮긴 낱말 파일을 저장한다")
    p.add_argument("--allow-mix", action="store_true", help="음악·잡음이 깔린 트랙으로 보여도 --fix 를 한다(결과는 추정이다)")
    p.add_argument("--shift", default="auto",
                   help="낱말 시각 전체에 더할 값(ms). 기본 auto: 전체가 밀렸으면 그만큼 되돌린다. 0 이면 통째로 옮기지 않는다")
    p.add_argument("-o", "--out")
    p.set_defaults(fn=cmd_onsets)

    p = sub.add_parser("sync", help="자막 시각과 말소리 시작의 차이")
    p.add_argument("--captions", required=True, help="자막이 뜨는 시각 JSON(roi 결과, 타임라인 등)")
    p.add_argument("--pair-window", type=float, default=0.25,
                   help="말소리 쪽이 audio 결과(쉼 뒤 시작)일 때 자막 등장과 짝으로 볼 최대 거리(초)")
    p.add_argument("--speech", required=True, help="말소리 시작 시각 JSON(낱말 정렬, audio 결과 등)")
    p.add_argument("--fps", type=float, default=30.0); p.add_argument("--tol", type=float, default=2.0)
    p.add_argument("--lead", type=float, default=0.0, help="자막이 말보다 먼저 떠야 하는 프레임 수(레퍼런스에서 잰 값)")
    p.add_argument("--caption-mode", choices=["stack", "group"], default="stack",
                   help="--captions 가 captions.py 의 자막 표일 때: stack=낱말마다 뜨는 시각(기본), group=묶음이 한 번에 뜨는 시각. "
                        "ass 로 구웠으면 같이 나온 *.times.json 을 넣는 것이 가장 정확하다")
    p.add_argument("-o", "--out"); p.set_defaults(fn=cmd_sync)

    a = ap.parse_args()
    if not a.cmd:
        ap.print_help()
        sys.exit(0)
    need_tools()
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
