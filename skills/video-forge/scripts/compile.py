#!/usr/bin/env python3
"""compile - assemble a self-contained format skill from a spec, the pinned engine and the pinned measurer.

  python3 -I compile.py <format.json> --sources <sources.json> --out <skill dir>
        [--example PATH ...] [--asset NAME=FILE ...] [--asset-license NAME=LICENSE ...]
        [--measure-src VM_DIR] [--measured-with FILE|DIR] [--measurer-hash HEX] [--notes notes.json]
        [--known-gaps gaps.txt] [--force]

--example     the approved trial episode: folders (copied whole, minus spec files) or single files
              (script.json, scene code, timeline.json, words.json, scorecard, stills) -> examples/ep-000/
--asset       a file this format uses (character, sound effect ...) -> assets/<file name>; its licence comes from
              --asset-license NAME=... or the sources entry of an assets path ending in NAME (field "license")
--measure-src the measurer folder to pin (default: video-measure next to video-forge); its VERSION must equal
              meta.made_with.measure (null is accepted only when the spec has no measured target)
--music       a music track to ship under assets/music/ (repeatable); refused without music.rights in --notes.
              Never a reference's music (a path under refs/ is refused, and G1 compares file hashes)
--notes       provenance notes (refs, differs, music, deliberate) for PROVENANCE.md
--known-gaps  a text file, one gap per line (blank and # lines skipped), added to SKILL.md "Known gaps" after the
              generated lines (values at default, a stand-in's picks: sources by stand-in, long-format and profile notes)
--measured-with  a target file or a measurement (file, or folder with measure.json / targets.json) that records
              measurer.content_sha256, the content hash of the measurer that measured the targets (only that key is
              read, so a file under refs/ is allowed here); a record without that key: exit 2
--measurer-hash  the same hash given by hand (64 hex digits). Both given and different: exit 2

  python3 -I compile.py measurer-hash <measurer dir> --profile NAME     prints a measurer folder's content hash

Measurer content hash (gate.py g1 recomputes it): sha256 of the UTF-8 text made of one line
"<sha256 of the file>  <relative path>\\n" per file, sorted by relative path ('/' separators), over the measurer
files a skill gets: VERSION, profiles/<profile>.json, scripts/shorts_kit.py, scripts/vm_common.py,
scripts/align_words.py (in the skill: every file under measure/ except SOURCE and SHA256SUMS; the two are the same
set). measure/SOURCE gets "content_sha256 <hex>" (the copy) and "expected_sha256 <hex> from <where>" (the
--measured-with record or --measurer-hash) or "expected_sha256 none"; reference/targets.json gets
measurer.content_sha256.

Refused (exit 1, --out is not created): the spec does not validate; an input path has a "refs" segment (the compiler
never reads refs/); the measurer copy's version differs from the one the targets were measured with; the copy's
content hash differs from the expected hash; --out exists
without --force (with --force the old folder is moved to <out>.prev-<time>, never deleted).
Exit 2 on unreadable input. Standard library only.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import datetime
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
VF = os.path.dirname(HERE)
ENGINE = os.path.join(VF, "engine")
SKELETON = os.path.join(VF, "skeleton")
DEFAULT_MEASURE = os.path.join(os.path.dirname(VF), "video-measure")

# SKILL.md section headings, in the fixed order (design 5, rule 3). gate.py reads these.
SECTIONS = {
    "ko": ["이 포맷은", "못 하는 것·안 하는 것", "차례", "0 상황 파악", "1 대본", "2 사실 확인 자리", "3 내레이션",
           "4 타임라인", "5 장면", "6 스틸·견본·최종", "7 소리", "8 내보내기", "9 재고 검수", "알려진 격차", "파일"],
    "en": ["What this format is", "What it cannot or will not do", "Steps", "0 Situation", "1 Script", "2 Fact check",
           "3 Narration", "4 Timeline", "5 Scenes", "6 Stills, preview, final", "7 Sound", "8 Export",
           "9 Re-measure and score", "Known gaps", "Files"],
}
FORGE_SCRIPTS = ["doctor.py", "bench.py", "build_timeline.py", "render.js", "mix.py", "to_webm.py", "spec.py", "spec_draft.py"]
SKELETON_SCRIPTS = ["check.py", "new_episode.py", "narrate.py", "voice_engines.py"]
MEASURE_SCRIPTS = ["shorts_kit.py", "vm_common.py", "align_words.py"]
# files every compiled skill has (relative paths); gate.py checks the same list
REQUIRED = (["SKILL.md", "format.json", "sources.json", "PROVENANCE.md", "reference/targets.json",
             "reference/script-rules.md", "reference/scene-guide.md", "runtime/SHA256SUMS", "runtime/ENGINE",
             "runtime/fonts/OFL.txt", "measure/VERSION", "measure/SHA256SUMS", "measure/SOURCE", "assets/voice.json",
             "assets/music.json", "assets/assets.json", "assets/templates/upload.md",
             "assets/templates/edit-notes.md", "assets/templates/script.json", "evals/evals.json",
             "schema/format.schema.json", "schema/sources.schema.json", "scripts/scorecard.py"]
            + ["scripts/" + n for n in FORGE_SCRIPTS + SKELETON_SCRIPTS]
            + ["measure/scripts/" + n for n in MEASURE_SCRIPTS])
SKIP_NAMES = {"__pycache__", "node_modules", ".DS_Store"}


class Refuse(Exception):
    pass


class BadInput(Exception):
    pass


def load_json(p, what):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise BadInput("cannot read %s %s: %s" % (what, p, e))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def write_json(path, obj):
    write(path, json.dumps(obj, ensure_ascii=False, indent=1) + "\n")


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def files_under(root):
    out = []
    for d, dirs, fs in os.walk(root, followlinks=True):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_NAMES)
        for n in sorted(fs):
            if n not in SKIP_NAMES:
                out.append(os.path.relpath(os.path.join(d, n), root).replace(os.sep, "/"))
    return out


def sums_text(root, skip=("SHA256SUMS",)):
    lines = ["%s  %s" % (sha256(os.path.join(root, r)), r) for r in files_under(root) if r not in skip]
    return "\n".join(lines) + "\n"


def copytree(src, dst, ignore=None):
    def ign(d, names):
        out = {n for n in names if n in SKIP_NAMES}
        return out | (set(ignore(d, names)) if ignore else set())
    shutil.copytree(src, dst, ignore=ign, symlinks=False)


def leaves(d, path=""):
    """[(json pointer, value)] of the leaves of a dict (lists are leaves)."""
    out = []
    if isinstance(d, dict) and d:
        for k, v in d.items():
            out += leaves(v, path + "/" + k)
    else:
        out.append((path, d))
    return out


def get(d, path, default=None):
    for k in path.strip("/").split("/"):
        if not isinstance(d, dict) or k not in d:
            return default
        d = d[k]
    return d


def source_of(sources, path):
    """The sources entry covering a leaf path: the deepest group entry at or above it."""
    p = path
    while p:
        if p in sources:
            return sources[p]
        p = p.rsplit("/", 1)[0]
    return None


def has_refs_segment(p):
    return "refs" in os.path.abspath(p).split(os.sep)


# ---------- values derived from the spec ----------

def floor_to(x, n):
    return int(math.floor(x / n) * n)


def ceil_to(x, n):
    return int(math.ceil(x / n) * n)


def luma(hex_color):
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.299 * r + 0.587 * g + 0.114 * b


def measure_args(spec):
    """caption_roi x:y:w:h around the caption lines, ink threshold from the caption colour, fps of the canvas.
    y = floor10(top line y - size), h = ceil20(bottom line y + size - y), x = 0, w = canvas width (kept on the canvas)."""
    cv = spec["meta"]["canvas"]
    k = get(spec, "/captions/knobs") or {}
    size = k.get("size_px", 0)
    two = [y for y in (k.get("two_line_y_px") or []) if isinstance(y, (int, float))]
    one = k.get("one_line_y_px") if isinstance(k.get("one_line_y_px"), (int, float)) else (two[0] if two else None)
    ys = [y for y in [one] + two if y is not None]
    out = {"fps": cv["fps"], "canvas_w": cv["w"], "canvas_h": cv["h"]}   # canvas: to scale the roi to a smaller render
    if ys and size:
        y = max(0, floor_to(min(ys) - size, 10))
        h = min(cv["h"] - y, ceil_to(max(ys) + size - y, 20))
        out["caption_roi"] = "0:%d:%d:%d" % (y, cv["w"], h)
    color = k.get("color")
    if isinstance(color, str) and re.fullmatch(r"#[0-9A-Fa-f]{3}([0-9A-Fa-f]{3})?", color):
        if luma(color) < 128:
            out["ink_max"] = 90
        else:
            out["ink_min"] = 165
    return out


def scale_roi(roi, k):
    """caption_roi "x:y:w:h" of the canvas scaled by k (a render at k x the canvas): x, y down, w, h up (pure)."""
    x, y, w, h = (float(v) for v in str(roi).split(":"))
    return "%d:%d:%d:%d" % (math.floor(x * k), math.floor(y * k), math.ceil(w * k), math.ceil(h * k))


def measure_argv(ma, video_h=None):
    """shorts_kit.py measure options from measure_args; the roi is scaled when the video is not canvas height (pure).
    ValueError when the roi is in canvas pixels (canvas_h known) but the video height is not: a region left in canvas
    pixels on a smaller video would measure the wrong area."""
    out = []
    roi = ma.get("caption_roi")
    if roi:
        ch = ma.get("canvas_h")
        if ch and not video_h:
            raise ValueError("cannot read the video height (ffprobe): the caption region is in canvas pixels "
                             "(canvas_h %s) and cannot be fitted to the video" % ch)
        if video_h and ch and int(video_h) != int(ch):
            roi = scale_roi(roi, float(video_h) / float(ch))
        out += ["--caption-roi", roi]
    if ma.get("ink_max") is not None:
        out += ["--ink-max", str(ma["ink_max"])]
    elif ma.get("ink_min") is not None:
        out += ["--ink-min", str(ma["ink_min"])]
    if ma.get("fps"):
        out += ["--fps", str(ma["fps"])]
    return out


def load_scorecard_metrics():
    spec = importlib.util.spec_from_file_location("vf_check", os.path.join(HERE, "check.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.METRICS


def targets_doc(spec, sources, version):
    """reference/targets.json: the scorecard's fps shape plus every target path of the spec."""
    by_path = {}
    for dim, body in spec.items():
        if dim == "meta" or not isinstance(body, dict) or not isinstance(body.get("targets"), dict):
            continue
        for p, v in leaves(body["targets"], "/%s/targets" % dim):
            ent = source_of(sources, p) or {}
            rng = v if isinstance(v, list) else [v, v]
            row = {"range": v, "width": round(rng[1] - rng[0], 6) if all(isinstance(x, (int, float)) for x in rng) else None,
                   "src": ent.get("src")}
            if ent.get("range") is not None and ent.get("range") != v:
                row["ref_range"] = ent["range"]
            by_path[p] = row
    flat, samples = {}, {}
    for key, _, _, (dim, name) in load_scorecard_metrics():
        v = get(spec, "/%s/targets/%s" % (dim, name))
        if v is not None:
            flat[key] = v
            smp = get(spec, "/%s/samples/%s" % (dim, name))
            if isinstance(smp, dict) and smp:
                samples[key] = smp
    doc = {"doc": "Score targets of this format: 'targets' is read by scripts/check.py score; 'samples' (when the "
                  "references were measured) are the reference values per target, read in three levels (pass / "
                  "caution / fail); 'by_path' lists every target of format.json with its width (max - min) and "
                  "source; measure_args are what scripts/check.py measure passes to the measurer copy.",
            "measurer": {"name": "video-measure", "version": version},
            "profile": spec["meta"]["profile"],
            "measure_args": measure_args(spec),
            "targets": flat,
            "by_path": by_path}
    if samples:
        doc["samples"] = samples
    return doc


def bullets(spec, sources, dims, lang):
    out = []
    for dim in dims:
        body = spec.get(dim)
        if not isinstance(body, dict):
            continue
        for p, v in leaves(body, "/" + dim):
            if p.startswith("/%s/samples/" % dim):     # reference values, not settings
                continue
            if v in ({}, [], None):
                continue
            ent = source_of(sources, p) or {}
            src = ent.get("src", "?")
            out.append("- `%s` = %s (%s)" % (p, json.dumps(v, ensure_ascii=False), src))
    return "\n".join(out) or ("- (없음)" if lang == "ko" else "- (none)")


def fill(text, values, where):
    def rep(m):
        k = m.group(1)
        if k not in values:
            raise BadInput("template %s needs {{%s}}" % (where, k))
        return str(values[k])
    return re.sub(r"\{\{([a-z_0-9]+)\}\}", rep, text)


def fmt_range(v):
    if isinstance(v, list) and len(v) == 2:
        return "%s~%s" % (v[0], v[1])
    return "-" if v is None else str(v)


def mid(v, default="-"):
    if isinstance(v, list) and len(v) == 2 and all(isinstance(x, (int, float)) for x in v):
        return "%g" % round((v[0] + v[1]) / 2.0, 2)
    return default


def canvas_name(c):
    return "vertical" if c["w"] < c["h"] else "landscape" if c["w"] > c["h"] else "square"


# family-specific knob names the rhythm table of scene-guide.md points at
RHYTHM_KNOBS = {
    "flat2d": {"knob_amount": "`rhythm.knobs.beat.amp_px`", "knob_spread": "`rhythm.knobs.move_share`"},
    "three3d": {"knob_amount": "`rhythm.knobs.camera_travel`", "knob_spread": "`rhythm.knobs.camera_move_share`"},
}


def standin_gap(spec, sources, lang):
    """The known-gaps line for values a stand-in chose (sources by: stand-in): no person has heard or seen them yet.
    Voice entries are named with their value. None when there is no such entry."""
    paths = sorted(p for p, e in sources.items() if isinstance(e, dict) and e.get("by") == "stand-in")
    if not paths:
        return None
    voice = ["`%s` = %s" % (p, json.dumps(get(spec, p), ensure_ascii=False)) for p in paths if p.startswith("/voice/")]
    if lang == "ko":
        return ("- 대역(`by: stand-in`)이 고른 값 %d개는 사람이 듣거나 보고 확인하기 전이다%s. 목록은 `sources.json`에서 "
                "`\"by\": \"stand-in\"`인 항목." % (len(paths), (" — 목소리: " + ", ".join(voice)) if voice else ""))
    return ("- %d values were chosen by a stand-in (`by: stand-in`), before a person has heard or seen them%s. The list "
            "is the `\"by\": \"stand-in\"` entries of `sources.json`." % (len(paths), (" — voice: " + ", ".join(voice)) if voice else ""))


def read_known_gaps(p):
    """--known-gaps: one gap per line (blank lines and lines starting with # are skipped), as bullet lines."""
    try:
        with open(p, encoding="utf-8") as f:
            lines = [ln.strip() for ln in f]
    except OSError as e:
        raise BadInput("cannot read --known-gaps %s: %s" % (p, e))
    return [ln if ln.startswith("- ") else "- " + ln for ln in lines if ln and not ln.startswith("#")]


def sections_step(spec, lang):
    """Step 9 line for a format with section targets (rhythm.targets.by_section): cut and measure the sections into
    measure/sections, which scripts/check.py score then scores with the whole video. Empty otherwise."""
    if not get(spec, "/rhythm/targets/by_section"):
        return ""
    if lang == "ko":
        return ("\n- 구간 목표가 있는 긴 포맷: `python3 -I scripts/check.py measure-sections episodes/<편 id>/final.webm "
                "--timeline episodes/<편 id>/timeline.json --out episodes/<편 id>/measure/sections` — 그러면 아래 `score`가 "
                "구간 줄(`intro:…`, `chapter:…`)도 같이 채점한다. 구간 측정이 없으면 구간 줄은 \"잰 값 없음\"으로 미달이다.")
    return ("\n- A long format with section targets: `python3 -I scripts/check.py measure-sections episodes/<episode id>/final.webm "
            "--timeline episodes/<episode id>/timeline.json --out episodes/<episode id>/measure/sections` — the `score` "
            "below then scores the section rows (`intro:…`, `chapter:…`) too. Without section measurements those rows "
            "are unmeasured, which fails.")


def engine_bodies():
    """Body names of the pinned engine: the methods of `export const BODY = {...}` in engine/shared/character.js."""
    with open(os.path.join(ENGINE, "shared", "character.js"), encoding="utf-8") as f:
        text = f.read()
    m = re.search(r"^export const BODY = \{\n(.*?)^\};", text, re.S | re.M)
    return re.findall(r"^  ([A-Za-z_]\w*)\(", m.group(1), re.M) if m else []


def body_note(spec, lang, example_dir):
    """Scene-guide lines for a character body the engine lacks (a format body): which example scene registers it
    (BODY.<name> = ...) and that a new episode's scene must carry it; without it the render stops. Empty otherwise."""
    body = get(spec, "/character/knobs/body")
    have = engine_bodies()
    if not isinstance(body, str) or not body or body in have:
        return ""
    reg = re.compile(r"\bBODY\s*(?:\.\s*%s|\[\s*['\"]%s['\"]\s*\])\s*=" % (re.escape(body), re.escape(body)))
    where = None
    if example_dir and os.path.isdir(example_dir):
        for r in sorted(files_under(example_dir)):
            if r.endswith((".js", ".mjs")):
                with open(os.path.join(example_dir, r), encoding="utf-8") as f:
                    if reg.search(f.read()):
                        where = "examples/ep-000/" + r.replace(os.sep, "/")
                        break
    engine = "|".join(have)
    if where:
        if lang == "ko":
            return ("\n\n이 포맷의 몸통 `%s`은 장면 코드가 등록한다. `%s`의 `BODY.%s`을 새 편의 장면에 옮긴다(엔진 몸통은 %s뿐이다. "
                    "옮기지 않으면 렌더가 page error `unknown body \"%s\"`로 멈춘다)." % (body, where, body, engine, body))
        return ("\n\nThis format's body `%s` is registered by scene code. Copy `BODY.%s` from `%s` into the new episode's scene "
                "(the engine has only %s; without it the render stops with the page error `unknown body \"%s\"`)."
                % (body, body, where, engine, body))
    if lang == "ko":
        return ("\n\n이 포맷의 몸통 `%s`은 엔진(%s)에 없고 예시 장면도 등록하지 않는다. 새 편의 장면 코드에서 그린다: "
                "`import { BODY } from '../shared/character.js'` 뒤 `BODY.%s = (p) => { … }`. 없으면 렌더가 page error "
                "`unknown body \"%s\"`로 멈춘다." % (body, engine, body, body))
    return ("\n\nThis format's body `%s` is not in the engine (%s) and no example scene registers it. Draw it in the new "
            "episode's scene code: `import { BODY } from '../shared/character.js'`, then `BODY.%s = (p) => { … }`. Without it "
            "the render stops with the page error `unknown body \"%s\"`." % (body, engine, body, body))


ZOOM_NEAR_ZERO = 0.05   # a zoom_share target whose top is at most this counts as "about no slow zoom"


def zoom_and_camera(spec, lang):
    """Rhythm-table cells of the zoom_share row and the three3d camera notes (keepSafe, punch, truck)."""
    family = spec["meta"]["engine"]["family"]
    t = get(spec, "/rhythm/targets/zoom_share")
    near0 = isinstance(t, list) and len(t) == 2 and isinstance(t[1], (int, float)) and t[1] <= ZOOM_NEAR_ZERO
    ko = lang == "ko"
    if family != "three3d":
        if ko:
            return {"zoom_high": "그림 전체가 천천히 커지는 곳을 줄인다", "zoom_low": "몇 장면에서 그림 전체를 천천히 키운다", "camera_notes": ""}
        return {"zoom_high": "fewer slow scale-ups of the whole picture", "zoom_low": "a slow scale-up of the whole picture in a few scenes",
                "camera_notes": ""}
    rig = get(spec, "/art/knobs/camera/default_rig")
    if ko:
        high = "측정기는 `push_in`·`pull_back`을 느린 확대로 센다: 그 샷을 줄이거나 짧게, 대신 `orbit`이나 `static`(+`drift_deg`)"
        if near0:
            high += (". 이 포맷의 목표는 0에 가깝다: `push_in`·`pull_back`을 기본 리그로 쓰지 않는다(`art.knobs.camera.default_rig`%s). "
                     "`shot`마다 `orbit`이나 `static`을 적는다" % (", 이 명세는 `%s`" % rig if rig else ""))
        notes = ("\n- `keepSafe`는 대상을 제목과 자막 사이 띠에 맞추느라 그 장면의 카메라를 옮기므로 샷 거리가 바뀐다 — 가까운 샷이 넓은 샷과 "
                 "같은 크기로 나올 수 있다. 큰 화면 변화(`energy_max`·`energy_p90`)는 샷 거리로 내지 말고, 컷에서 배경과 대상이 통째로 "
                 "바뀌는 샷(다른 바탕색, 화면을 채우는 다른 물체)으로 컷하고 그 컷에 `punch`를 건다."
                 "\n- `truck`은 카메라를 옆으로 미는 리그라 세로 화면에서는 대상이 화면 밖으로 나갈 수 있다. 그런 샷은 처음·가운데·끝 스틸로 "
                 "보거나 `orbit`을 쓴다.")
        return {"zoom_high": high, "zoom_low": "몇 샷에 `push_in`·`pull_back`", "camera_notes": notes}
    high = "the measurer counts `push_in` and `pull_back` as slow zoom: fewer or shorter such shots, `orbit` or `static` (+ `drift_deg`) instead"
    if near0:
        high += (". This format's target is about 0: use `push_in` and `pull_back` not as the default rig (`art.knobs.camera.default_rig`%s); "
                 "name `orbit` or `static` in every `shot`" % (", `%s` in this spec" % rig if rig else ""))
    notes = ("\n- `keepSafe` moves a scene's camera until its subject fits the band between the title and the captions, so it "
             "changes the shot distance: a close shot can come out the same size as a wide one. For a big frame change "
             "(`energy_max`, `energy_p90`) do not rely on shot distance: cut to a shot whose background and subject change "
             "whole (another ground colour, another object filling the view), with `punch` at that cut."
             "\n- `truck` slides the camera sideways; on a vertical canvas the subject can leave the frame. Check stills at the "
             "start, middle and end of such a shot, or use `orbit`.")
    return {"zoom_high": high, "zoom_low": "`push_in` / `pull_back` on a few shots", "camera_notes": notes}


def template_values(spec, sources, version, lang, example_scene, known_gaps=(), example_dir=None):
    m = spec["meta"]
    k = get(spec, "/captions/knobs") or {}
    vk = get(spec, "/voice/knobs") or {}
    wpc = k.get("words_per_chunk")
    rules = get(spec, "/packaging/rules") or []
    defaults = [p for p, e in sources.items() if isinstance(e, dict) and e.get("src") == "default"]
    lufs = get(spec, "/audio/targets/lufs") or get(spec, "/audio/knobs/target_lufs")
    if lang == "ko":
        gaps = ["- 사람이 안 고른 값(`default`)이 %d개 남아 있다. 목록은 `PROVENANCE.md`." % len(defaults),
                "- 이 기기의 렌더 속도(`bench.json`)는 들어 있지 않다. 0단계에서 잰다."]
        if m.get("length") == "long":
            gaps.append("- 긴 포맷은 발췌(도입 + 한 장 + 맺음)로만 검증했다. 전체 길이 렌더 검증은 이 판에 없다.")
        if m.get("profile") != "vertical-short":
            gaps.append("- 이 프로필(`%s`)의 결함 기준은 근거가 모자란 항목이 있다(`measure/profiles/%s.json`)." % (m["profile"], m["profile"]))
    else:
        gaps = ["- %d values were left at `default` (no person chose them). The list is in `PROVENANCE.md`." % len(defaults),
                "- No render speed for this machine (`bench.json`) is included. Measure it in step 0."]
        if m.get("length") == "long":
            gaps.append("- A long format was verified only on an excerpt (intro + one chapter + outro); no full-length render.")
        if m.get("profile") != "vertical-short":
            gaps.append("- Some defect thresholds of this profile (`%s`) lack evidence (`measure/profiles/%s.json`)." % (m["profile"], m["profile"]))
    si = standin_gap(spec, sources, lang)
    if si:
        gaps.append(si)
    gaps += list(known_gaps)
    return {
        "id": m["id"], "name": m.get("name", m["id"]), "lang": m.get("lang", "ko"), "profile": m["profile"],
        "length": m.get("length", "short"), "family": m["engine"]["family"],
        "family_ko": "평면 2D" if m["engine"]["family"] == "flat2d" else "3D",
        "family_en": "flat 2D" if m["engine"]["family"] == "flat2d" else "3D",
        "canvas_w": m["canvas"]["w"], "canvas_h": m["canvas"]["h"], "fps": m["canvas"]["fps"],
        "caption_size": k.get("size_px", "-"), "caption_lines": k.get("lines_max", "-"),
        "words_per_chunk": fmt_range(wpc),
        "voice_engine": vk.get("engine", "-"), "voice_id": vk.get("voice_id", "-"), "voice_speed": vk.get("speed", "-"),
        "voice_steps": vk.get("steps", "-"), "chars_per_s": fmt_range(get(spec, "/voice/targets/chars_per_s")),
        "lufs": fmt_range(lufs), "packaging_rules": "\n".join("  - " + r for r in rules) or "  -",
        "cannot_extra": "", "gaps": "\n".join(gaps),
        "engine_version": m["engine"].get("version", "-"), "measure_version": version,
        "art": bullets(spec, sources, ["art", "layout"], lang), "character": bullets(spec, sources, ["character"], lang),
        "script": bullets(spec, sources, ["script"], lang), "episode": "<episode id>" if lang == "en" else "<편 id>",
        "example_scene": example_scene,
        "canvas_name": canvas_name(m["canvas"]),
        "end_hold": fmt_range(get(spec, "/rhythm/targets/end_hold_s")),
        "hold_s": mid(get(spec, "/rhythm/targets/end_hold_s"), "0.25"),
        "lufs_mid": mid(get(spec, "/audio/targets/lufs"), fmt_range(lufs)),
        "caption_changes": fmt_range(get(spec, "/captions/targets/changes_per_s")),
        "caption_hold": fmt_range(get(spec, "/captions/targets/hold_s")),
        "first3s_active": fmt_range(get(spec, "/rhythm/targets/first3s_active_share")),
        "intro_still": get(spec, "/rhythm/knobs/intro_still_s", 0),
        "sections_step": sections_step(spec, lang),
        "length_s": fmt_range(get(spec, "/rhythm/targets/length_s")),
        "chars_per_sentence": fmt_range(get(spec, "/script/targets/chars_per_sentence")),
        "zoom_share": fmt_range(get(spec, "/rhythm/targets/zoom_share")),
        "body_note": body_note(spec, lang, example_dir),
        **zoom_and_camera(spec, lang),
        **RHYTHM_KNOBS.get(m["engine"]["family"], RHYTHM_KNOBS["flat2d"]),
    }


def engine_stamp(version):
    commit, dirty = "unknown", None
    try:
        p = subprocess.run(["git", "-C", VF, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=20)
        if p.returncode == 0:
            commit = p.stdout.strip()
            q = subprocess.run(["git", "-C", VF, "status", "--porcelain", "--", "engine"], capture_output=True, text=True, timeout=20)
            dirty = bool(q.stdout.strip()) if q.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        pass
    return "version %s\ncommit %s\nuncommitted_changes %s\n" % (version, commit, {True: "yes", False: "no", None: "unknown"}[dirty])


def measure_stamp(src):
    """(commit, dirty) of the measurer folder src: git HEAD and whether scripts/, profiles/ or VERSION have changes
    not committed (None when src is not in a git work tree), as engine_stamp does for the engine."""
    commit, dirty = "unknown", None
    try:
        p = subprocess.run(["git", "-C", src, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=20)
        if p.returncode == 0:
            commit = p.stdout.strip()
            q = subprocess.run(["git", "-C", src, "status", "--porcelain", "--", "scripts", "profiles", "VERSION"],
                               capture_output=True, text=True, timeout=20)
            dirty = bool(q.stdout.strip()) if q.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        pass
    return commit, dirty


def measurer_files(profile):
    """The measurer files a skill gets (relative to the measurer folder): what the content hash covers."""
    return ["VERSION", "profiles/%s.json" % profile] + ["scripts/" + n for n in MEASURE_SCRIPTS]


def measurer_content_sha256(root, rels=None):
    """Content hash of a measurer: sha256 of the UTF-8 text made of one line "<sha256 of file>  <relative path>\\n"
    per file, sorted by relative path ('/' separators). rels None = every file under root except SOURCE and
    SHA256SUMS (a skill's measure/ copy); for a measurer folder pass measurer_files(profile)."""
    if rels is None:
        rels = [r for r in files_under(root) if r not in ("SOURCE", "SHA256SUMS")]
    text = "".join("%s  %s\n" % (sha256(os.path.join(root, r)), r) for r in sorted(rels))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


HEX64 = re.compile(r"^[0-9a-f]{64}$")


def recorded_measurer_hash(p):
    """measurer.content_sha256 of a target file or a measurement (a file, or a folder with measure.json or
    targets.json). A record without one is bad input: it cannot vouch for the measurer."""
    if os.path.isdir(p):
        cand = [os.path.join(p, n) for n in ("measure.json", "targets.json") if os.path.isfile(os.path.join(p, n))]
        if not cand:
            raise BadInput("--measured-with %s: no measure.json or targets.json in the folder" % p)
        p = cand[0]
    d = load_json(p, "--measured-with")
    h = (d.get("measurer") or {}).get("content_sha256") if isinstance(d, dict) and isinstance(d.get("measurer"), dict) else None
    if h is None:
        raise BadInput("--measured-with %s: records no measurer.content_sha256 (measure the targets again with a "
                       "measurer that stamps it, or give --measurer-hash)" % p)
    if not (isinstance(h, str) and HEX64.match(h)):
        raise BadInput("--measured-with %s: measurer.content_sha256 is not a sha256 hex: %r" % (p, h))
    return h, p


def expected_measurer_hash(a):
    """(hex, where) of the measurer the targets were measured with: --measured-with's record, then --measurer-hash.
    (None, None) when neither is given. Both given and different: bad input."""
    got = []
    if a.measured_with:
        h, p = recorded_measurer_hash(a.measured_with)
        if h:
            got.append((h, p))
    if a.measurer_hash:
        h = a.measurer_hash.strip().lower()
        if not HEX64.match(h):
            raise BadInput("--measurer-hash: expected 64 hex digits, got %r" % a.measurer_hash)
        got.append((h, "--measurer-hash"))
    if len({h for h, _ in got}) > 1:
        raise BadInput("the measurer hashes disagree: %s" % ", ".join("%s from %s" % g for g in got))
    return got[0] if got else (None, None)


def measure_source_text(version, commit, dirty, ms, expected=(None, None)):
    """measure/SOURCE: where the measurer copy came from, the sha256 of each copied file, the copy's content hash and
    the hash of the measurer that measured the targets (gate g1 compares all of them)."""
    lines = ["version %s" % version, "commit %s" % commit,
             "uncommitted_changes %s" % {True: "yes", False: "no", None: "unknown"}[dirty]]
    for r in files_under(ms):
        if r not in ("SOURCE", "SHA256SUMS"):
            lines.append("sha256 %s %s" % (sha256(os.path.join(ms, r)), r))
    lines.append("content_sha256 %s" % measurer_content_sha256(ms))
    lines.append("expected_sha256 %s from %s" % expected if expected[0] else "expected_sha256 none")
    return "\n".join(lines) + "\n"


def copy_runtime(dst, family):
    os.makedirs(dst)
    keep = ["harness", "shared", family, "fonts"] + (["vendor"] if family == "three3d" else [])
    for n in keep:
        copytree(os.path.join(ENGINE, n), os.path.join(dst, n))
    sm = os.path.join(ENGINE, "samples")
    if os.path.isdir(sm):
        if os.path.isdir(os.path.join(sm, "scenes", family)):
            copytree(os.path.join(sm, "scenes", family), os.path.join(dst, "samples", "scenes", family))
        if os.path.isdir(os.path.join(sm, "timelines")):
            copytree(os.path.join(sm, "timelines"), os.path.join(dst, "samples", "timelines"))
        os.makedirs(os.path.join(dst, "samples", "specs"), exist_ok=True)
        for n in sorted(os.listdir(os.path.join(sm, "specs"))):
            if n.startswith(family + "-"):
                shutil.copy(os.path.join(sm, "specs", n), os.path.join(dst, "samples", "specs", n))


ABS_VALUE = re.compile(r"^(/|~/|[A-Za-z]:[\\/])")


def scrub_paths(o):
    """JSON of an example: an absolute path value becomes its file name (paths in a skill are relative)."""
    if isinstance(o, dict):
        return {k: scrub_paths(v) for k, v in o.items()}
    if isinstance(o, list):
        return [scrub_paths(v) for v in o]
    if isinstance(o, str) and ABS_VALUE.match(o) and ("/" in o[1:] or "\\" in o):
        return re.split(r"[\\/]", o)[-1]
    return o


def copy_file(src, dst):
    if src.endswith(".json"):
        try:
            with open(src, encoding="utf-8") as f:
                data = json.load(f)
        except ValueError:
            data = None
        if data is not None:
            write_json(dst, scrub_paths(data))
            return
    shutil.copy(src, dst)


def copy_example(paths, dst):
    os.makedirs(dst, exist_ok=True)
    skip = {"format.json", "format.sources.json", "sources.json"}
    for p in paths:
        if os.path.isdir(p):
            for r in files_under(p):
                if os.path.basename(r) in skip:
                    continue
                os.makedirs(os.path.dirname(os.path.join(dst, r)), exist_ok=True)
                copy_file(os.path.join(p, r), os.path.join(dst, r))
        elif os.path.isfile(p):
            copy_file(p, os.path.join(dst, os.path.basename(p)))
        else:
            raise BadInput("--example: no such file or folder: %s" % p)


def example_scene_name(dst):
    names = sorted(n for n in os.listdir(dst) if n.endswith(".js")) if os.path.isdir(dst) else []
    return names[0] if names else "scene.js"


def script_frame(spec):
    return {"id": "ep-001", "title": ["", ""],
            "scenes": [{"ev": "intro", "n": "", "caps": [], "facts": []}]}


def write_provenance(skill, notes, lang):
    """PROVENANCE.md through provenance.py; the notes stay in the skill so provenance.py can be re-run."""
    if notes:
        write_json(os.path.join(skill, "reference", "provenance-notes.json"), notes)
    spec = importlib.util.spec_from_file_location("vf_provenance", os.path.join(HERE, "provenance.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    write(os.path.join(skill, "PROVENANCE.md"), mod.render(skill, notes or None, lang))


def compile_skill(a):
    for p in [a.spec, a.sources] + (a.example or []) + [f for _, f in a.asset] + list(a.music) + ([a.notes] if a.notes else []) + (
            [a.known_gaps] if a.known_gaps else []):
        if has_refs_segment(p):
            raise Refuse("the compiler does not read refs/ (input %s)" % p)
    spec = load_json(a.spec, "spec")
    sources = load_json(a.sources, "sources")
    notes = load_json(a.notes, "notes") if a.notes else {}
    known = read_known_gaps(a.known_gaps) if a.known_gaps else []
    p = subprocess.run([sys.executable, "-I", "-B", os.path.join(HERE, "spec.py"), "validate", a.spec, "--sources", a.sources],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if p.returncode != 0:
        raise Refuse("the spec does not validate:\n" + (p.stdout + p.stderr).strip())
    vfile = os.path.join(a.measure_src, "VERSION")
    try:
        with open(vfile, encoding="utf-8") as f:
            have = f.read().strip()
    except OSError:
        raise BadInput("no measurer VERSION at %s" % vfile)
    made = spec["meta"].setdefault("made_with", {})
    want = made.get("measure")
    if want is None:
        measured = [k for k, e in sources.items() if isinstance(e, dict) and e.get("kind") == "target" and e.get("src") == "measured"]
        if measured:
            raise Refuse("the spec has measured targets but no meta.made_with.measure; re-measure the targets with "
                         "measurer %s (the copy is %s)" % (have, have))
        made["measure"] = have
    elif want != have:
        raise Refuse("측정기 판 %s로 목표를 다시 재라(지금 사본 %s, 목표는 %s로 잼) — re-measure the targets with measurer %s "
                     "or give a --measure-src of version %s" % (have, have, want, have, want))
    expected = expected_measurer_hash(a)
    m_commit, m_dirty = measure_stamp(a.measure_src)
    if m_dirty:
        raise Refuse("the measurer %s has uncommitted changes in scripts/, profiles/ or VERSION; commit them (and bump "
                     "VERSION if the numbers change) before compiling" % a.measure_src)
    family = spec["meta"]["engine"]["family"]
    profile = spec["meta"]["profile"]
    prof = os.path.join(a.measure_src, "profiles", profile + ".json")
    if not os.path.isfile(prof):
        raise BadInput("the measurer has no profile %s (%s)" % (profile, prof))
    lic = dict(a.asset_license)
    out = os.path.abspath(a.out)
    if os.path.exists(out):
        if not a.force:
            raise Refuse("%s exists (use --force: the old folder is moved to %s.prev-<time>, not deleted)" % (a.out, a.out))
    parent = os.path.dirname(out)
    os.makedirs(parent, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix=".compile-", dir=parent)
    try:
        s = os.path.join(tmp, "skill")
        lang = "ko" if spec["meta"].get("lang", "ko") == "ko" else "en"
        write_json(os.path.join(s, "format.json"), spec)
        shutil.copy(a.sources, os.path.join(s, "sources.json"))
        # runtime (pinned engine)
        copy_runtime(os.path.join(s, "runtime"), family)
        write(os.path.join(s, "runtime", "ENGINE"), engine_stamp(spec["meta"]["engine"].get("version", "0.1.0")))
        write(os.path.join(s, "runtime", "SHA256SUMS"), sums_text(os.path.join(s, "runtime")))
        # measure (pinned measurer)
        ms = os.path.join(s, "measure")
        os.makedirs(os.path.join(ms, "scripts"))
        os.makedirs(os.path.join(ms, "profiles"))
        for n in MEASURE_SCRIPTS:
            shutil.copy(os.path.join(a.measure_src, "scripts", n), os.path.join(ms, "scripts", n))
        shutil.copy(prof, os.path.join(ms, "profiles", profile + ".json"))
        shutil.copy(vfile, os.path.join(ms, "VERSION"))
        content = measurer_content_sha256(ms)
        if expected[0] and expected[0] != content:
            raise Refuse("the measurer copy's content hash %s differs from the hash %s of the measurer the targets were "
                         "measured with (from %s): same VERSION, other files. Re-measure the targets with this measurer "
                         "or give the --measure-src that measured them" % (content, expected[0], expected[1]))
        write(os.path.join(ms, "SOURCE"), measure_source_text(have, m_commit, m_dirty, ms, expected))
        write(os.path.join(ms, "SHA256SUMS"), sums_text(ms))
        # scripts and schema
        sc = os.path.join(s, "scripts")
        os.makedirs(sc)
        for n in FORGE_SCRIPTS:
            shutil.copy(os.path.join(HERE, n), os.path.join(sc, n))
        shutil.copy(os.path.join(HERE, "check.py"), os.path.join(sc, "scorecard.py"))
        for n in SKELETON_SCRIPTS:
            src = os.path.join(SKELETON, "scripts", n)
            if os.path.isfile(src):
                shutil.copy(src, os.path.join(sc, n))
        copytree(os.path.join(VF, "schema"), os.path.join(s, "schema"))
        # example
        ex = os.path.join(s, "examples", "ep-000")
        if a.example:
            copy_example(a.example, ex)
        else:
            write(os.path.join(ex, ".keep"), "")
        vals = template_values(spec, sources, have, lang, example_scene_name(ex), known, ex)
        # reference
        tdoc = targets_doc(spec, sources, have)
        tdoc["measurer"]["content_sha256"] = content
        write_json(os.path.join(s, "reference", "targets.json"), tdoc)
        for n in ("script-rules", "scene-guide"):
            with open(os.path.join(SKELETON, "%s.%s.md.tmpl" % (n, lang)), encoding="utf-8") as f:
                write(os.path.join(s, "reference", n + ".md"), fill(f.read(), vals, n))
        # assets
        asd = os.path.join(s, "assets")
        vk = get(spec, "/voice/knobs") or {}
        rules = get(spec, "/packaging/rules") or []
        write_json(os.path.join(asd, "voice.json"), {
            "engine": vk.get("engine"), "voice_id": vk.get("voice_id"), "speed": vk.get("speed"), "steps": vk.get("steps"),
            "lang": spec["meta"].get("lang"), "disclosure": rules,
            "doc": "The synthetic voice of this format. scripts/narrate.py reads format.json (voice.knobs); this file says "
                   "what was chosen and which disclosure every upload must carry (packaging.rules)."})
        music_rights = (notes.get("music") or {}).get("rights")
        if a.music and not music_rights:
            raise Refuse("--music needs the rights of the tracks in the notes file (music.rights): who made or "
                         "licensed them and what the licence allows")
        entries, tracks = [], []
        for f in a.music:
            if not os.path.isfile(f):
                raise BadInput("--music: no such file: %s" % f)
            os.makedirs(os.path.join(asd, "music"), exist_ok=True)
            shutil.copy(f, os.path.join(asd, "music", os.path.basename(f)))
            tracks.append("assets/music/" + os.path.basename(f))
            entries.append({"name": "music:" + os.path.splitext(os.path.basename(f))[0], "file": tracks[-1],
                            "license": music_rights, "src": "given"})
        write_json(os.path.join(asd, "music.json"), {
            "dir": "assets/music/", "files": tracks, "knobs": get(spec, "/audio/knobs") or {},
            "rights": (notes.get("music") or {}),
            "doc": ("The tracks in files ship with this skill under the rights recorded here; pass one to mix.py --music. "
                    "Check those rights before you give the skill to someone else or put it in a public repository."
                    if tracks else
                    "No music file is shipped. Put a track you have the rights to under assets/music/ and record its "
                    "rights here.")})
        for name, f in a.asset:
            if not os.path.isfile(f):
                raise BadInput("--asset %s: no such file: %s" % (name, f))
            shutil.copy(f, os.path.join(asd, os.path.basename(f)))
            ent = next((e for k, e in sources.items() if k.endswith("/assets/" + name) and isinstance(e, dict)), {})
            entries.append({"name": name, "file": "assets/" + os.path.basename(f),
                            "license": lic.get(name) or ent.get("license"), "src": ent.get("src")})
        write_json(os.path.join(asd, "assets.json"), {
            "assets": entries,
            "bundled": [{"file": "runtime/fonts/", "license": "SIL Open Font License 1.1 (runtime/fonts/OFL.txt)"}]
            + ([{"file": "runtime/vendor/three/", "license": "MIT (runtime/vendor/three/LICENSE)"}] if family == "three3d" else [])})
        write(os.path.join(asd, "sfx", ".keep"), "")
        for n in ("upload", "edit-notes"):
            with open(os.path.join(SKELETON, "templates", "%s.%s.md.tmpl" % (n, lang)), encoding="utf-8") as f:
                write(os.path.join(asd, "templates", n + ".md"), fill(f.read(), vals, n))
        write_json(os.path.join(asd, "templates", "script.json"), script_frame(spec))
        # evals, SKILL.md, PROVENANCE.md
        with open(os.path.join(SKELETON, "evals.json.tmpl"), encoding="utf-8") as f:
            write(os.path.join(s, "evals", "evals.json"), fill(f.read(), vals, "evals"))
        with open(os.path.join(SKELETON, "SKILL.%s.md.tmpl" % lang), encoding="utf-8") as f:
            write(os.path.join(s, "SKILL.md"), fill(f.read(), vals, "SKILL.md"))
        write_provenance(s, notes, lang)
        if os.path.exists(out):
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            os.rename(out, "%s.prev-%s" % (out, stamp))
        os.rename(s, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def pair(s):
    if "=" not in s:
        raise argparse.ArgumentTypeError("expected NAME=VALUE, got %r" % s)
    k, v = s.split("=", 1)
    return k, v


def measurer_hash_main(argv):
    ap = argparse.ArgumentParser(prog="compile.py measurer-hash",
                                 description="Print the content hash of a measurer folder over the files a skill of "
                                             "this profile gets (see the module text).")
    ap.add_argument("measurer")
    ap.add_argument("--profile", required=True)
    a = ap.parse_args(argv)
    rels = measurer_files(a.profile)
    missing = [r for r in rels if not os.path.isfile(os.path.join(a.measurer, r))]
    if missing:
        sys.stderr.write("error: %s has no %s\n" % (a.measurer, ", ".join(missing)))
        return 2
    print(measurer_content_sha256(a.measurer, rels))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["measurer-hash"]:
        return measurer_hash_main(argv[1:])
    ap = argparse.ArgumentParser(description="Assemble a self-contained format skill (see the module text).")
    ap.add_argument("spec")
    ap.add_argument("--sources", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--example", nargs="+", default=None)
    ap.add_argument("--asset", type=pair, action="append", default=[])
    ap.add_argument("--asset-license", type=pair, action="append", default=[])
    ap.add_argument("--music", action="append", default=[],
                    help="a music track to ship under assets/music/ (repeatable); needs music.rights in --notes")
    ap.add_argument("--measure-src", default=DEFAULT_MEASURE)
    ap.add_argument("--measured-with", help="target file or measurement (file or folder) recording measurer.content_sha256")
    ap.add_argument("--measurer-hash", help="content hash of the measurer that measured the targets")
    ap.add_argument("--notes")
    ap.add_argument("--known-gaps", help="text file, one known gap per line, added to the Known gaps section")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    try:
        out = compile_skill(a)
    except Refuse as e:
        sys.stderr.write("refused: %s\n" % e)
        return 1
    except BadInput as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    print("compiled %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
