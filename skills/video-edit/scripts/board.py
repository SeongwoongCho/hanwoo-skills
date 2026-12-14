#!/usr/bin/env python3
"""board — 스타일 부품 라이브러리(library.json)를 검사하고, 사람이 부품을 고르는 보드(HTML)로 만든다.

필요한 것: Python 3.8+ (표준 라이브러리만). 썸네일을 줄이려면 ffmpeg(없으면 원본 그림을 그대로 넣는다).

  check         라이브러리 검수(빠진 기준, 근거 없는 값, 코드 조각 없는 카드…)
  board         부품 보드 HTML 한 파일(그림 포함). 카드를 체크하고 메모를 적어 선택을 복사한다
  requirements  고른 부품으로 요구사항 문서의 뼈대를 만든다

라이브러리의 모양은 assets/library.template.json 과 references/library.md 에 있다.
"""
import argparse
import base64
import csv
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

CATS = [("ST", "시작"), ("TY", "타이포"), ("TM", "글자 움직임"), ("TR", "전환"), ("CM", "카메라"),
        ("CL", "색·디자인"), ("FR", "프레이밍·구성"), ("RH", "리듬"), ("SC", "소재"), ("GR", "그래픽·3D"),
        ("SD", "소리"), ("EN", "끝"), ("BD", "같이 쓰는 세트")]
# 선택 분류: 레퍼런스에 그 요소가 있으면 받아서 보드에 싣고, 없어도 주의를 내거나 '채울 분류'로 세지 않는다.
OPT_CATS = [("VO", "목소리"), ("SR", "대본"), ("CH", "캐릭터")]
ALL_CATS = CATS + OPT_CATS
CAT_NAME = dict(ALL_CATS)
# 썸네일: 세로로 긴(또는 정사각) 화면은 너비로 줄이고(지금처럼), 가로로 긴 화면은 높이로 줄인다.
# 높이는 보드에 보이는 높이(대표 화면 320px, 근거 화면 240px)의 두 배라, 가로 화면도 보일 때 늘어나지 않는다.
THUMB = {"frame": (360, 640), "evidence": (270, 480)}
VERDICT = {"rule": ("규칙", "#1a7f37"), "choice": ("선택", "#0969da"), "exception": ("예외", "#bc4c00")}
ORDER = {"rule": 0, "choice": 1, "exception": 2}
CRITERIA = ["틀 나누기", "구성", "리듬·밀도", "디자인", "글자", "움직임", "전환·카메라", "소재", "연속 요소",
            "소리", "시작과 끝", "특히 볼 장면"]
ID_RE = re.compile(r"^(" + "|".join(c for c, _ in ALL_CATS) + r")-\d{2,3}$")


def die(msg):
    print("오류: " + msg, file=sys.stderr)
    sys.exit(2)


def load(path):
    if os.path.isdir(path):
        path = os.path.join(path, "library.json")
    if not os.path.exists(path):
        die(f"라이브러리가 없다: {path}")
    with open(path, encoding="utf-8") as f:
        return json.load(f), os.path.dirname(os.path.abspath(path))


def inside(root, rel):
    """라이브러리 폴더 안의 파일이면 실제 경로를, 아니면 None 을 돌려준다(절대 경로, .. 으로 빠져나가는 경로, 밖을 가리키는 링크는 받지 않는다)."""
    if not rel or not isinstance(rel, str) or os.path.isabs(rel):
        return None
    base = os.path.realpath(root)
    full = os.path.realpath(os.path.join(base, rel))
    try:
        if os.path.commonpath([base, full]) != base:
            return None
    except ValueError:
        return None
    return full


def is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


# ───────────────────────── check ─────────────────────────

def do_check(lib, root):
    err, warn = [], []
    refs = lib.get("references") or []
    rid = [r.get("id") for r in refs]
    if not 3 <= len(refs) <= 5:
        warn.append(f"레퍼런스가 {len(refs)}편이다(권장 3~5편). 적으면 '규칙'을 가릴 근거가 약하고, 많으면 분석이 얕아진다.")
    dup = sorted({x for x in rid if rid.count(x) > 1 and x})
    if dup:
        err.append(f"레퍼런스 id 가 겹친다 → {', '.join(map(str, dup))}")
    for r in refs:
        for k in ("id", "file", "width", "height", "fps", "duration"):
            if r.get(k) in (None, ""):
                err.append(f"{r.get('id', '?')}: 레퍼런스 정보에 {k} 가 없다.")
            elif k not in ("id", "file") and not is_number(r.get(k)):
                err.append(f"{r.get('id', '?')}: {k} 는 숫자로 적는다(지금: {str(r.get(k))[:30]!r}).")
        for f in r.get("representative_frames") or []:
            full = inside(root, f)
            if full is None:
                err.append(f"{r.get('id', '?')}: 대표 화면 경로가 라이브러리 폴더 밖이다 → {str(f)[:60]}")
            elif not os.path.exists(full):
                warn.append(f"{r.get('id', '?')}: 대표 화면 파일이 없다 → {f}")
        crit = r.get("criteria") or {}
        missing = [f"{i+1} {name}" for i, name in enumerate(CRITERIA) if not str(crit.get(str(i + 1), "")).strip()]
        if missing:
            err.append(f"{r.get('id', '?')}: 12개 기준 가운데 빈 칸 → {', '.join(missing)} (해당 요소가 없으면 '없음'이라고 적는다).")
        cov = r.get("coverage")
        if cov is None:
            warn.append(f"{r.get('id', '?')}: 측정 범위(coverage)가 적혀 있지 않다.")
        elif cov < 0.99:
            warn.append(f"{r.get('id', '?')}: 측정 범위가 {round(cov*100)}%다(목표 100%).")
        if len(r.get("why_it_works") or []) < 3:
            warn.append(f"{r.get('id', '?')}: '이 영상이 잘 되는 이유' 세 줄이 없다.")
    feel = lib.get("feel_rules") or []
    if not 3 <= len(feel) <= 5:
        warn.append(f"'전체 느낌' 수치 규칙이 {len(feel)}줄이다(3~5줄로 적는다).")
    seen = set()
    parts = lib.get("parts") or []
    if not parts:
        err.append("부품이 하나도 없다.")
    for p in parts:
        pid = p.get("id", "?")
        if not ID_RE.match(str(pid)):
            err.append(f"{pid}: 부품 id 는 분류 머리글-번호 꼴이다(예: TM-01). 머리글: {' '.join(c for c, _ in ALL_CATS)}")
        if pid in seen:
            err.append(f"{pid}: id 가 겹친다.")
        seen.add(pid)
        for k in ("name", "one_line", "why"):
            if not str(p.get(k, "")).strip():
                err.append(f"{pid}: {k} 가 비어 있다.")
        v = p.get("verdict")
        si_raw = p.get("seen_in") or []
        si = list(dict.fromkeys(si_raw))
        if len(si) != len(si_raw):
            err.append(f"{pid}: seen_in 에 같은 레퍼런스가 두 번 적혔다 → {si_raw}")
        if v not in VERDICT:
            err.append(f"{pid}: verdict 는 rule / choice / exception 가운데 하나다.")
        if any(x not in rid for x in si):
            err.append(f"{pid}: seen_in 에 없는 레퍼런스 id 가 있다 → {si}")
        if v == "rule" and len(si) < 2:
            err.append(f"{pid}: '규칙'은 레퍼런스 2편 이상에서 나와야 한다(지금 {len(si)}편). 1편이면 '예외'다.")
        if v == "exception" and len(si) > 1:
            warn.append(f"{pid}: {len(si)}편에서 나왔는데 '예외'로 적혀 있다.")
        if v == "choice" and not str(p.get("choice_rule", "")).strip():
            err.append(f"{pid}: '선택' 부품에는 고르는 기준(choice_rule)을 적는다.")
        if v == "choice" and len(set(x for x in rid if x)) < 2:
            err.append(f"{pid}: 레퍼런스가 1편뿐인 라이브러리에서는 '선택'을 쓸 수 없다('선택'은 영상끼리 반대로 하는 요소다). "
                       "1편에서 나온 것은 '예외'로 적는다.")
        if not p.get("when"):
            warn.append(f"{pid}: 언제 쓰는지(when)가 없다.")
        vals = p.get("values") or []
        if not vals and not str(pid).startswith(("BD", "SC")):
            err.append(f"{pid}: 값(values)이 없다. 숫자가 없으면 코드로 옮길 수 없다.")
        for x in vals:
            b = x.get("basis")
            if b not in ("measured", "estimated"):
                err.append(f"{pid}: 값 '{x.get('name')}' 에 근거 표시(basis: measured / estimated)가 없다.")
            if b == "estimated" and (x.get("key") or p.get("key")):
                err.append(f"{pid}: 핵심 값 '{x.get('name')}' 이 [추정]이다. 다시 재서 [측정]으로 바꾼다.")
            if x.get("value") in (None, ""):
                err.append(f"{pid}: 값 '{x.get('name')}' 이 비어 있다.")
            if "unit" not in x:
                warn.append(f"{pid}: 값 '{x.get('name')}' 에 단위가 없다.")
        impl = p.get("implementation") or {}
        snippet = impl.get("snippet")
        snip_path = inside(root, snippet) if snippet else None
        has_code = bool(impl.get("code")) or bool(snip_path and os.path.exists(snip_path))
        if snippet and snip_path is None:
            err.append(f"{pid}: 코드 조각 경로가 라이브러리 폴더 밖이다 → {str(snippet)[:60]}")
        elif snippet and not os.path.exists(snip_path):
            err.append(f"{pid}: 코드 조각 파일이 없다 → {snippet}")
        if not has_code and not p.get("prescription"):
            err.append(f"{pid}: 코드 조각도 소재 처방도 없다. 카드마다 하나는 있어야 구현할 수 있다.")
        if has_code and not str(impl.get("check", "")).strip():
            warn.append(f"{pid}: 레퍼런스와 맞추는 확인법(implementation.check)이 없다.")
        evs = p.get("evidence") or []
        if not evs:
            err.append(f"{pid}: 근거 화면이 없다.")
        elif len(evs) < 3:
            warn.append(f"{pid}: 근거 화면이 {len(evs)}장이다(권장 3~5장).")
        for e in evs:
            img = e.get("image")
            full = inside(root, img)
            if img and full is None:
                err.append(f"{pid}: 근거 화면 경로가 라이브러리 폴더 밖이다 → {str(img)[:60]}")
            elif not img or not os.path.exists(full):
                err.append(f"{pid}: 근거 화면 파일이 없다 → {img}")
            if e.get("ref") not in rid:
                err.append(f"{pid}: 근거 화면의 레퍼런스 id 가 레퍼런스 목록에 없다 → {e.get('ref')}")
            elif e.get("ref") not in si:
                warn.append(f"{pid}: 근거 화면이 seen_in 에 없는 레퍼런스({e.get('ref')})에서 왔다.")
        if str(pid).startswith("BD"):
            for k, label in (("caption_part", "자막 부품 id"), ("accent", "강조색 HEX"),
                             ("incompatible", "같이 쓰면 안 되는 부품"), ("first_glance", "첫눈에 다른 점")):
                if p.get(k) in (None, "", []):
                    err.append(f"{pid}: 세트 카드에 {label}({k})가 없다.")
    cats = {str(p.get("id", ""))[:2] for p in parts}
    for c, name in CATS:
        if c not in cats and c != "BD":
            warn.append(f"{c}({name}) 분류에 부품이 없다. 레퍼런스에 정말 없으면 README 에 '없음'이라고 적는다.")
    return err, warn


def cmd_check(a):
    lib, root = load(a.library)
    err, warn = do_check(lib, root)
    parts = lib.get("parts") or []
    print(f"레퍼런스 {len(lib.get('references') or [])}편, 부품 {len(parts)}개 "
          f"(규칙 {sum(1 for p in parts if p.get('verdict')=='rule')} · 선택 {sum(1 for p in parts if p.get('verdict')=='choice')} "
          f"· 예외 {sum(1 for p in parts if p.get('verdict')=='exception')})")
    for e in err:
        print("  미달  " + e)
    for w in warn:
        print("  주의  " + w)
    print(f"미달 {len(err)}개, 주의 {len(warn)}개" + (" → 미달을 고친 뒤에 보드를 만든다." if err else ""))
    sys.exit(1 if err else 0)


# ───────────────────────── board ─────────────────────────

IMG_MAGIC = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"RIFF", "image/webp"))


def is_wide(ref):
    """레퍼런스 화면이 가로로 긴가(width > height). 크기를 모르면 False(지금처럼 너비로 줄인다)."""
    w, h = (ref or {}).get("width"), (ref or {}).get("height")
    return is_number(w) and is_number(h) and w > h


def thumb_size(kind, ref):
    """썸네일을 줄이는 기준: 세로로 긴 화면은 (너비, None), 가로로 긴 화면은 (None, 높이)."""
    w, h = THUMB[kind]
    return (None, h) if is_wide(ref) else (w, None)


def thumb(root, rel, width, height=None):
    """라이브러리 폴더 안의 그림을 줄여 data URI 로 돌려준다. 폴더 밖 경로와 그림이 아닌 파일은 넣지 않는다.
    width 가 있으면 그 너비로, 없으면 height 의 높이로 줄인다(원본보다 크게 늘리지는 않는다)."""
    path = inside(root, rel)
    if path is None or not os.path.isfile(path):
        return ""
    with open(path, "rb") as f:
        head = f.read(12)
    kind = next((m for sig, m in IMG_MAGIC if head.startswith(sig)), None)
    if kind is None or (kind == "image/webp" and head[8:12] != b"WEBP"):
        return ""
    data, mime = None, "image/jpeg"
    if shutil.which("ffmpeg"):
        fd, tmp = tempfile.mkstemp(suffix=".jpg")
        os.close(fd)
        try:
            p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", path, "-vf",
                                f"scale='min({width},iw)':-2:flags=area" if width else f"scale=-2:'min({height},ih)':flags=area",
                                "-frames:v", "1", "-q:v", "4", tmp],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if p.returncode == 0:
                with open(tmp, "rb") as f:
                    data = f.read()
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
    if data is None:
        with open(path, "rb") as f:
            data = f.read()
        mime = kind
    return f"data:{mime};base64," + base64.b64encode(data).decode()


def fmt_value(x):
    v = x.get("value")
    rng = x.get("range")
    s = f"{x.get('name')}: {v}"
    if rng and len(rng) == 2:
        s += f" ({rng[0]}~{rng[1]})"
    s += f" {x.get('unit', '')}".rstrip()
    s += " [측정]" if x.get("basis") == "measured" else " [추정]"
    if x.get("visible") is False:
        s += " · 거의 안 보임"
    return s


def cmd_board(a):
    lib, root = load(a.library)
    err, _ = do_check(lib, root)
    if err and not getattr(a, "force", False):
        die(f"라이브러리 검사에서 미달이 {len(err)}개다. 보드를 만들지 않았다. 먼저 고친다(check 로 전부 본다): "
            + " / ".join(err[:3]) + (" …" if len(err) > 3 else "")
            + "  — 미달인 채로 보드만 미리 보려면 --force 를 준다.")
    if err:
        print(f"주의: 라이브러리 검사 미달 {len(err)}개를 둔 채 보드를 만든다(--force). 이 보드로 부품을 고르게 하지 않는다.")
    refs = lib.get("references") or []
    parts = lib.get("parts") or []
    total = len(refs)
    ref_of = {r.get("id"): r for r in refs}
    def E(v):
        return html.escape("" if v is None else str(v))
    out = ["<!doctype html><html lang='ko'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>",
           f"<title>{E(lib.get('name', '스타일 부품 라이브러리'))}</title>", """<style>
:root{color-scheme:light dark;--bg:#f6f7f9;--card:#fff;--ink:#16181d;--sub:#5b6270;--line:#d9dde3}
@media(prefers-color-scheme:dark){:root{--bg:#111318;--card:#1b1e25;--ink:#eceef2;--sub:#9aa3b2;--line:#2c313b}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,'Noto Sans KR',sans-serif}
main{max-width:1180px;margin:0 auto;padding:20px 16px 120px}h1{font-size:24px;margin:0 0 4px}h2{font-size:18px;margin:34px 0 10px;border-bottom:1px solid var(--line);padding-bottom:6px}
.sub{color:var(--sub)}.legend span{display:inline-block;margin-right:14px;font-weight:600}
.ref{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px;margin:10px 0}
.frames{display:flex;gap:6px;overflow-x:auto;padding-top:8px}.frames img{height:320px;width:auto;max-width:900px;object-fit:contain;border-radius:6px;flex:none}
.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}@media(max-width:900px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
.card{background:var(--card);border:2px solid var(--line);border-radius:10px;padding:10px;display:flex;flex-direction:column;gap:6px;min-width:0}
.card.on{border-color:#d4a72c;box-shadow:0 0 0 2px #d4a72c55}.card h3{font-size:15px;margin:0}.id{font:600 12px ui-monospace,monospace;color:var(--sub)}
.imgs{display:flex;gap:4px;overflow-x:auto}.imgs img{height:240px;width:auto;max-width:640px;object-fit:contain;border-radius:4px;flex:none;background:#0003}
.vals{margin:0;padding-left:16px;font-size:13px}.one{font-size:13px}.src{font-size:12px;color:var(--sub)}
details{font-size:13px}details img{max-width:100%;border-radius:4px;margin-top:4px}summary{cursor:pointer;color:var(--sub)}
textarea{width:100%;min-height:34px;font:13px system-ui;border:1px solid var(--line);border-radius:6px;background:transparent;color:inherit;padding:4px 6px}
label.pick{display:flex;gap:6px;align-items:center;font-weight:600;cursor:pointer}
#bar{position:fixed;left:0;right:0;bottom:0;background:var(--card);border-top:1px solid var(--line);padding:10px 16px;display:flex;gap:12px;align-items:center;flex-wrap:wrap}
button{font:600 14px system-ui;padding:8px 14px;border-radius:8px;border:1px solid var(--line);background:#d4a72c;color:#16181d;cursor:pointer}
#out{width:100%;min-height:120px;display:none}
</style><main>"""]
    out.append(f"<h1>{E(lib.get('name', '스타일 부품 라이브러리'))}</h1>")
    out.append(f"<div class='sub'>{E(lib.get('summary', ''))}</div>")
    out.append("<p class='legend'>" + "".join(f"<span style='color:{c}'>■ {n}</span>" for n, c in VERDICT.values()) +
               f"<span class='sub'>레퍼런스 {total}편 · 부품 {len(parts)}개 · 쓰고 싶은 카드를 체크하고 메모를 적은 뒤 아래 '선택 복사'를 누른다</span></p>")
    if lib.get("feel_rules"):
        out.append("<h2>전체 느낌(수치 규칙)</h2><ul>" + "".join(f"<li>{E(x)}</li>" for x in lib["feel_rules"]) + "</ul>")
    out.append("<h2>레퍼런스</h2>")
    for r in refs:
        out.append(f"<div class='ref'><b>{E(str(r.get('id')))} · {E(str(r.get('title', '')))}</b> "
                   f"<span class='sub'>{E(str(r.get('width')))}×{E(str(r.get('height')))} · {E(str(r.get('fps')))}fps · {E(str(r.get('duration')))}초 · 틀: {E(str(r.get('format', '-')))}</span>")
        if r.get("key_numbers"):
            out.append("<div class='one'>" + " · ".join(E(str(x)) for x in r["key_numbers"]) + "</div>")
        if r.get("why_it_works"):
            out.append("<div class='one sub'>잘 되는 이유: " + " / ".join(E(x) for x in r["why_it_works"]) + "</div>")
        frames = [thumb(root, f, *thumb_size("frame", r)) for f in (r.get("representative_frames") or [])[:8]]
        if frames:
            out.append("<div class='frames'>" + "".join(f"<img src='{u}' alt=''>" for u in frames if u) + "</div>")
        out.append("</div>")
    index_rows = []
    for c, cname in ALL_CATS:
        group = sorted([p for p in parts if str(p.get("id", "")).startswith(c + "-")],
                       key=lambda p: (ORDER.get(p.get("verdict"), 9), p.get("id")))
        if not group:
            continue
        out.append(f"<h2>{c} · {cname} <span class='sub'>{len(group)}개</span></h2><div class='grid'>")
        for p in group:
            vn, vc = VERDICT.get(p.get("verdict"), ("?", "#888"))
            si = p.get("seen_in") or []
            imgs = [e for e in (p.get("evidence") or []) if e.get("kind") != "strip"][:3]
            strips = [e for e in (p.get("evidence") or []) if e.get("kind") == "strip"][:2]
            out.append(f"<div class='card' data-id='{E(p['id'])}' data-name='{E(p.get('name', ''))}'>")
            out.append(f"<label class='pick'><input type='checkbox'> <span class='id'>{E(p['id'])}</span></label>")
            out.append(f"<h3 style='color:{vc}'>{E(p.get('name', ''))}</h3>")
            out.append(f"<div class='src' style='color:{vc}'>{vn} {len(si)}/{total} · {E(', '.join(map(str, si)))}"
                       + (f" · {E(str(p.get('frequency')))}" if p.get("frequency") else "") + "</div>")
            if imgs:
                out.append("<div class='imgs'>" + "".join(
                    f"<img src='{thumb(root, e.get('image'), *thumb_size('evidence', ref_of.get(e.get('ref'))))}' title='{E(str(e.get('ref')))} f{E(str(e.get('frame', '')))}'>"
                    for e in imgs) + "</div>")
                for e in imgs:
                    index_rows.append([p["id"], e.get("ref"), e.get("frame", ""), e.get("image")])
            out.append(f"<div class='one'>{E(p.get('one_line', ''))}</div>")
            if p.get("values"):
                out.append("<ul class='vals'>" + "".join(f"<li>{E(fmt_value(x))}</li>" for x in p["values"][:4]) + "</ul>")
            more = []
            if p.get("why"):
                more.append("<b>왜</b> " + E(p["why"]))
            if p.get("when"):
                more.append("<b>언제</b> " + E(" / ".join(p["when"])))
            if p.get("avoid"):
                more.append("<b>피할 것</b> " + E(" / ".join(p["avoid"])))
            if p.get("choice_rule"):
                more.append("<b>고르는 기준</b> " + E(p["choice_rule"]))
            impl = p.get("implementation") or {}
            if impl:
                more.append("<b>구현</b> " + E(f"{impl.get('tool', '')} · {impl.get('layer', '')} · 난이도 {impl.get('difficulty', '-')}"))
            if len(p.get("values") or []) > 4:
                more.append("<b>나머지 값</b> " + E("; ".join(fmt_value(x) for x in p["values"][4:])))
            if more or strips:
                out.append("<details><summary>자세히</summary>" + "<br>".join(more) + "".join(
                    f"<img src='{thumb(root, e.get('image'), 1400)}' alt=''>" for e in strips) + "</details>")
            out.append("<textarea placeholder='메모(예: 인트로에만, 색은 우리 강조색으로)'></textarea></div>")
        out.append("</div>")
    out.append("""</main><div id='bar'><b id='count'>고른 부품 0개</b><button onclick='copySel()'>선택 복사</button>
<span class='sub'>복사한 글을 대화에 붙여 넣으면 그 부품으로 요구사항을 만든다</span><textarea id='out' readonly></textarea></div>
<script>
const cards=[...document.querySelectorAll('.card')];
function sel(){return cards.filter(c=>c.querySelector('input').checked)}
function upd(){cards.forEach(c=>c.classList.toggle('on',c.querySelector('input').checked));document.getElementById('count').textContent='고른 부품 '+sel().length+'개'}
cards.forEach(c=>c.querySelector('input').addEventListener('change',upd));
function copySel(){const t='고른 부품\\n'+sel().map(c=>'- '+c.dataset.id+' '+c.dataset.name+(c.querySelector('textarea').value.trim()?' — 메모: '+c.querySelector('textarea').value.trim():'')).join('\\n');
const o=document.getElementById('out');o.style.display='block';o.value=t;o.select();if(navigator.clipboard)navigator.clipboard.writeText(t).catch(()=>{});}
</script></html>""")
    with open(a.out, "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    idx = os.path.splitext(a.out)[0] + "_index.csv"
    with open(idx, "w", encoding="utf-8", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["part", "ref", "frame", "image"])
        wr.writerows(index_rows)
    # 다시 읽어 요소 수 확인
    with open(a.out, encoding="utf-8") as f:
        text = f.read()
    n_cards = text.count("class='card'")
    print(f"{a.out}  카드 {n_cards}/{len(parts)}개, 레퍼런스 {text.count(chr(60)+'div class=' + chr(39) + 'ref' + chr(39))}/{total}편, "
          f"그림 {text.count('data:image')}장, {os.path.getsize(a.out)/1e6:.1f}MB  (대응 목록 {idx})")
    if n_cards != len(parts):
        print("주의: 카드 수가 부품 수와 다르다. id 머리글이 분류표에 없는 부품이 있는지 확인한다.")


# ───────────────────────── requirements ─────────────────────────

def cmd_requirements(a):
    lib, root = load(a.library)
    err, _ = do_check(lib, root)
    if err:
        print(f"주의: 라이브러리 검사에 미달이 {len(err)}개 있다(check 로 본다). 고른 부품이 미달에 걸려 있으면 근거가 약한 요구사항이 된다.")
    parts = {p["id"]: p for p in lib.get("parts") or []}
    picks, memos = [], {}
    src = a.select
    if os.path.exists(src):
        with open(src, encoding="utf-8") as f:
            src = f.read()
    id_re = re.compile(r"(?<![A-Za-z0-9])((?:" + "|".join(c for c, _ in ALL_CATS) + r")-\d{2,3})(?!\d)")
    for line in src.splitlines():
        ids = id_re.findall(line)
        for pid in ids:
            if pid not in picks:
                picks.append(pid)
        mm = re.search(r"메모:\s*(.+)$", line)
        if mm and len(ids) == 1:          # 메모는 한 줄에 부품이 하나일 때만 그 부품에 붙인다
            memos[ids[0]] = mm.group(1).strip()
    unknown = [p for p in picks if p not in parts]
    if unknown:
        die("라이브러리에 없는 부품 id: " + ", ".join(unknown))
    if not picks:
        die("고른 부품이 없다. --select 에 'TM-01, TR-02' 같은 id 목록이나 보드에서 복사한 글(파일도 됨)을 준다.")
    L = [f"# 요구사항: {a.title or '(영상 이름)'}", "",
         f"- 라이브러리: {lib.get('name', '')} (레퍼런스 {len(lib.get('references') or [])}편)",
         "- 값은 라이브러리에만 있다. 이 문서는 부품 id 로 가리킨다. 값을 바꾸려면 라이브러리를 고친다.",
         "- 규칙이 부딪히면: 사람의 지시 > 가독성과 대비 > 자막 배치·글자 등장·강조색 > 그 밖의 연출(라이브러리) > 도구의 일반 권고.", "",
         "## 사람이 고른 부품", "", "| 부품 | 이름 | 판정 | 메모 | 핵심 값 | 구현 |", "| --- | --- | --- | --- | --- | --- |"]
    for pid in picks:
        p = parts[pid]
        impl = p.get("implementation") or {}
        vals = "; ".join(fmt_value(x) for x in (p.get("values") or [])[:3])
        L.append(f"| {pid} | {p.get('name', '')} | {VERDICT.get(p.get('verdict'), ('?',))[0]} | {memos.get(pid, '')} | {vals} | "
                 f"{impl.get('snippet') or impl.get('tool') or ('소재 처방' if p.get('prescription') else '')} |")
    have = {pid[:2] for pid in picks}
    # 선택 분류는 라이브러리에 부품이 있을 때만 고를 분류로 본다(없으면 적지도 세지도 않는다)
    cats = CATS + [(c, n) for c, n in OPT_CATS if any(pid.startswith(c + "-") for pid in parts)]
    L += ["", "## 사람이 고르지 않은 분류", "",
          "고르지 않은 분류는 라이브러리에서 고른 부품과 어울리는 것을 골라 채우고, 고른 이유를 한 줄씩 적는다. 세트(BD) 카드의 '같이 쓰면 안 되는 부품'을 먼저 확인한다.", ""]
    for c, name in cats:
        if c in have or c == "BD":
            continue
        cand = sorted([p for p in parts.values() if p["id"].startswith(c + "-")],
                      key=lambda p: (ORDER.get(p.get("verdict"), 9), p["id"]))
        if cand:
            L.append(f"- {c} {name}: 후보 " + ", ".join(f"{p['id']} {p.get('name', '')}({VERDICT.get(p.get('verdict'), ('?',))[0]})" for p in cand[:6]) + " → 고른 것: ____ / 이유: ____")
        else:
            L.append(f"- {c} {name}: 라이브러리에 없음 → 레퍼런스에 없는 요소는 만들지 않는다.")
    bd = [p for p in parts.values() if p["id"].startswith("BD-")]
    clash = []
    for p in bd:
        bad = set(p.get("incompatible") or [])
        if p["id"] in picks and bad & set(picks):
            clash.append(f"{p['id']} 과(와) {', '.join(sorted(bad & set(picks)))}")
    L += ["", "## 채워야 할 것", "",
          "- 이 영상의 원본: 해상도·fps·길이·언어·말 속도(낱말/초). 레퍼런스와 말 속도가 다르면 리듬 목표를 '말 1낱말당' 값으로 환산한다.",
          "- 채널 아이덴티티(색 토큰, 서체, 강조색): 따로 적지 않으면 통째로 빠진다. 강조색은 강조 키워드에만 쓴다.",
          "- 장면표: 장면마다 쓰는 부품 id, 자막 묶음, 전환, 그림(이 그림이 이 문장을 무엇으로 보여 주는지 한 줄), 효과음.",
          "- 생성 예산: 이미지 몇 장, 영상 몇 개, 음악 후보 몇 곡(0이면 필요한 소재 목록만 적는다).",
          "- 레퍼런스와 다르게 하는 점과 이유.",
          "", "## 같이 쓰면 안 되는 조합", "", ("- " + "\n- ".join(clash)) if clash else "- 고른 부품 안에서는 없음."]
    with open(a.out, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    print(f"{a.out}  고른 부품 {len(picks)}개, 채울 분류 {sum(1 for c, _ in cats if c not in have and c != 'BD')}개")


def main():
    ap = argparse.ArgumentParser(prog="board.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("check", help="라이브러리 검수"); p.add_argument("library"); p.set_defaults(fn=cmd_check)
    p = sub.add_parser("board", help="부품 보드 HTML"); p.add_argument("library"); p.add_argument("-o", "--out", required=True)
    p.add_argument("--force", action="store_true", help="라이브러리 검사에 미달이 있어도 만든다(미리 보기용)")
    p.set_defaults(fn=cmd_board)
    p = sub.add_parser("requirements", help="요구사항 문서 뼈대"); p.add_argument("library")
    p.add_argument("--select", required=True, help="부품 id 목록 또는 보드에서 복사한 글(파일 경로도 됨)")
    p.add_argument("--title"); p.add_argument("-o", "--out", required=True); p.set_defaults(fn=cmd_requirements)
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
