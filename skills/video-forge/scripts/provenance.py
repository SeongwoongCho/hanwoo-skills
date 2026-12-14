#!/usr/bin/env python3
"""provenance - write the source document (PROVENANCE.md) of a compiled format skill.

  python3 -I provenance.py <skill dir> [--notes notes.json] [--out PROVENANCE.md] [--lang ko|en]

Sections: references (id, measured on, measurer version, fps) · chosen values (chosen / given / calibrated, round)
· deliberate differences · three first-glance differences from the references (notes "differs"; fewer than three
writes "none — needed before packaging" and still exits 0; gate g1 warns) · rights, consent, disclosure duties
(voice.json disclosure, consent of given assets, music rights) · values no person chose (every src "default": path,
value, note) · licences of bundled fonts, libraries and assets · the four version numbers (format, engine,
meta skill, measurer).
notes.json: {"refs": [{"id", "measured_on", "fps"}], "differs": ["..."], "music": {"file_role", "rights"},
"deliberate": ["..."]}. Without --notes, reference/provenance-notes.json inside the skill is used when present.
Default --out: <skill dir>/PROVENANCE.md; default --lang: meta.lang. Exit 2 when the skill cannot be read.
Standard library only.
"""
import argparse
import json
import os
import sys

WORDS = {
    "ko": {"title": "출처 문서", "refs": "레퍼런스", "chosen": "고른 값", "deliberate": "일부러 다르게 한 점",
           "differs": "레퍼런스와 첫눈에 다른 점 셋", "rights": "권리·허락·고지 의무", "defaults": "사람이 안 고른 값",
           "licences": "묶어 넣은 글꼴·라이브러리·자산의 라이선스", "versions": "판 번호",
           "none": "없음", "none_differs": "없음 — 포장 전에 필요", "measured_on": "잰 날짜", "measurer": "측정기 판",
           "disclosure": "고지", "consent": "허락", "music": "곡", "no_music": "곡 파일은 들어 있지 않다(쓰는 사람이 넣는다)",
           "defaults_note": "아래 값은 기본값이다. 포장 전에 사람이 확인한다.", "count": "개수",
           "format": "포맷", "engine": "엔진", "forge": "메타 스킬(video-forge)", "measure": "측정기(video-measure)",
           "not_given": "적히지 않음"},
    "en": {"title": "Source document", "refs": "References", "chosen": "Chosen values", "deliberate": "Deliberate differences",
           "differs": "Three first-glance differences from the references", "rights": "Rights, consent, disclosure duties",
           "defaults": "Values no person chose", "licences": "Licences of bundled fonts, libraries and assets",
           "versions": "Version numbers", "none": "none", "none_differs": "none — needed before packaging",
           "measured_on": "measured on", "measurer": "measurer", "disclosure": "disclosure", "consent": "consent",
           "music": "music", "no_music": "no music file is included (users add their own)",
           "defaults_note": "These values are defaults. A person checks them before packaging.", "count": "count",
           "format": "format", "engine": "engine", "forge": "meta skill (video-forge)", "measure": "measurer (video-measure)",
           "not_given": "not given"},
}


def load(p, default=None):
    if not os.path.isfile(p):
        return default
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def get(d, path):
    for k in path.strip("/").split("/"):
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def show(v):
    return json.dumps(v, ensure_ascii=False)


def render(skill, notes=None, lang=None):
    spec = load(os.path.join(skill, "format.json"))
    sources = load(os.path.join(skill, "sources.json"), {})
    if spec is None:
        raise ValueError("no format.json in %s" % skill)
    if notes is None:
        notes = load(os.path.join(skill, "reference", "provenance-notes.json"), {})
    meta = spec["meta"]
    lang = lang or ("ko" if meta.get("lang", "ko") == "ko" else "en")
    W = WORDS[lang]
    out = ["# %s — %s" % (W["title"], meta["id"]), ""]

    def sec(name):
        out.extend(["", "## " + W[name], ""])

    sec("refs")
    refs = notes.get("refs") or []
    ids = sorted({r for e in sources.values() if isinstance(e, dict) for r in (e.get("refs") or [])})
    seen = set()
    for r in refs:
        seen.add(r.get("id"))
        out.append("- %s: %s %s, %s %s, fps %s" % (r.get("id"), W["measured_on"], r.get("measured_on", W["not_given"]),
                                                  W["measurer"], r.get("measurer", meta["made_with"].get("measure")),
                                                  r.get("fps", W["not_given"])))
    for i in ids:
        if i not in seen:
            out.append("- %s: %s %s, %s %s" % (i, W["measured_on"], W["not_given"], W["measurer"], meta["made_with"].get("measure")))
    if not refs and not ids:
        out.append("- " + W["none"])

    sec("chosen")
    rows = [(p, e) for p, e in sorted(sources.items()) if isinstance(e, dict) and e.get("src") in ("chosen", "given", "calibrated")]
    for p, e in rows:
        extra = e.get("round") or e.get("to_hit") or ""
        out.append("- `%s` = %s (%s%s)" % (p, show(get(spec, p)), e["src"], (", " + extra) if extra else ""))
    if not rows:
        out.append("- " + W["none"])

    sec("deliberate")
    out.extend(["- " + d for d in notes.get("deliberate") or []] or ["- " + W["none"]])

    sec("differs")
    differs = [d for d in notes.get("differs") or [] if str(d).strip()]
    if len(differs) >= 3:
        out.extend("%d. %s" % (i + 1, d) for i, d in enumerate(differs))
    else:
        out.append(W["none_differs"])
        out.extend("- " + d for d in differs)

    sec("rights")
    voice = load(os.path.join(skill, "assets", "voice.json"), {})
    for r in voice.get("disclosure") or get(spec, "/packaging/rules") or []:
        out.append("- %s: %s" % (W["disclosure"], r))
    for p, e in sorted(sources.items()):
        if isinstance(e, dict) and e.get("consent"):
            out.append("- %s `%s`: %s" % (W["consent"], p, show(e["consent"])))
    music = notes.get("music") or {}
    out.append("- %s: %s" % (W["music"], show(music) if music else W["no_music"]))

    sec("defaults")
    defaults = [(p, e) for p, e in sorted(sources.items()) if isinstance(e, dict) and e.get("src") == "default"]
    out.append("%s %s: %d" % (W["defaults_note"], W["count"], len(defaults)))
    out.append("")
    for p, e in defaults:
        out.append("- `%s` = %s%s" % (p, show(get(spec, p)), (" — " + e["note"]) if e.get("note") else ""))

    sec("licences")
    if os.path.isfile(os.path.join(skill, "runtime", "fonts", "OFL.txt")):
        fonts = sorted(n for n in os.listdir(os.path.join(skill, "runtime", "fonts")) if n.lower().endswith((".ttf", ".otf", ".woff", ".woff2")))
        out.append("- runtime/fonts/ (%s): SIL Open Font License 1.1 (OFL) — runtime/fonts/OFL.txt" % ", ".join(fonts))
    if os.path.isfile(os.path.join(skill, "runtime", "vendor", "three", "LICENSE")):
        out.append("- runtime/vendor/three/: MIT — runtime/vendor/three/LICENSE")
    for a in (load(os.path.join(skill, "assets", "assets.json"), {}) or {}).get("assets", []):
        out.append("- %s: %s" % (a.get("file"), a.get("license") or W["not_given"]))

    sec("versions")
    out.append("- %s %s" % (W["format"], meta.get("version")))
    out.append("- %s %s" % (W["engine"], meta["engine"].get("version")))
    out.append("- %s %s" % (W["forge"], meta["made_with"].get("forge")))
    out.append("- %s %s" % (W["measure"], meta["made_with"].get("measure")))
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Write PROVENANCE.md of a compiled format skill (see the module text).")
    ap.add_argument("skill")
    ap.add_argument("--notes")
    ap.add_argument("--out")
    ap.add_argument("--lang", choices=("ko", "en"))
    a = ap.parse_args(argv)
    try:
        notes = load(a.notes) if a.notes else None
        if a.notes and notes is None:
            raise ValueError("no such notes file: %s" % a.notes)
        text = render(a.skill, notes, a.lang)
    except (OSError, ValueError, KeyError) as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    out = a.out or os.path.join(a.skill, "PROVENANCE.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)
    print("wrote %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
