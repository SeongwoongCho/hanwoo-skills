#!/usr/bin/env python3
"""doctor - check what video-forge needs on this machine and say how to fix what is missing.

Standard library only. It only looks; it never downloads or installs anything.

  python3 -I doctor.py [--family flat2d|three3d] [--spec format.json] [--json]

Exit code 0 when every required item is present, 1 otherwise.
Required: ffmpeg, ffprobe, node 22+, a Chromium browser, WebGL (three3d only), the bundled font (its sha256 must
match engine/fonts/SHA256SUMS), the bundled three; with --spec also a valid spec and its layout.assets.font file.
The measurer version is looked up in measure/VERSION next to the spec, measure/VERSION in this skill, then
video-measure/VERSION next to this skill.
Environment: VIDEO_FORGE_RENDER_JS replaces the path of render.js, VIDEO_FORGE_ENGINE_DIR the engine folder (tests).
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
ENGINE = os.environ.get("VIDEO_FORGE_ENGINE_DIR") or next(
    (d for d in (os.path.join(SKILL, "engine"), os.path.join(SKILL, "runtime")) if os.path.isdir(d)), os.path.join(SKILL, "engine"))
RENDER_JS = os.environ.get("VIDEO_FORGE_RENDER_JS") or os.path.join(HERE, "render.js")

FIX_FFMPEG = "Install ffmpeg (ffprobe comes with it) and put it on PATH: https://ffmpeg.org/download.html"
FIX_NODE = "Install Node.js 22 or newer (built-in WebSocket is needed): https://nodejs.org/"
FIX_BROWSER = ("Set VIDEO_FORGE_CHROMIUM=/path/to/chrome, install Google Chrome, "
               "or run: npx playwright install chromium-headless-shell")
FIX_WEBGL = "The browser has no WebGL: use a full Chrome, or a headless shell build with SwiftShader"
FIX_UV = "Install uv: https://docs.astral.sh/uv/getting-started/installation/ (the measurer and word timing need it)"
FIX_FILES = "Reinstall the skill from the repository: tools/install-skills.sh video-forge"


def run(cmd, timeout=30):
    """(exit code, stdout, stderr). 127 when the program is missing, 124 on timeout."""
    try:
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
    except OSError:
        return 127, "", ""
    except subprocess.TimeoutExpired:
        return 124, "", ""


def tidy(text):
    """Show the home folder as ~ and drop control characters."""
    home = os.path.expanduser("~")
    text = str(text)
    if len(home) > 1:
        text = text.replace(home, "~")
    return re.sub(r"[\x00-\x1f\x7f]+", " ", text).strip()


def item(name, status, value, fix=None, required=True):
    return {"name": name, "status": status, "value": tidy(value), "fix": fix if status != "ok" else None,
            "required": required}


def check_tool(name):
    path = shutil.which(name)
    if not path:
        return item(name, "missing", "not found on PATH", FIX_FFMPEG)
    code, out, err = run([path, "-version"])
    m = re.search(r"^\s*%s version\s+(\S+)" % re.escape(name), out + err, re.M)
    if code != 0 or not m:
        return item(name, "missing", "did not run as expected", FIX_FFMPEG)
    return item(name, "ok", m.group(1))


def check_node():
    path = shutil.which("node")
    if not path:
        return item("node", "missing", "not found on PATH", FIX_NODE)
    code, out, _ = run([path, "--version"])
    m = re.match(r"v?(\d+)\.(\d+)", out.strip())
    if code != 0 or not m:
        return item("node", "missing", "did not run as expected", FIX_NODE)
    ok = int(m.group(1)) >= 22
    return item("node", "ok" if ok else "missing", out.strip(), FIX_NODE)


def run_probe():
    """(probe dict or None, why). Calls `node render.js probe --json`."""
    node = shutil.which("node")
    if not node:
        return None, "node not found"
    if not os.path.isfile(RENDER_JS):
        return None, "render.js not found"
    code, out, err = run([node, RENDER_JS, "probe", "--json"], timeout=120)
    if code != 0:
        line = (err.strip().splitlines() or ["probe failed (exit %d)" % code])[-1]
        return None, line
    try:
        return json.loads(out), ""
    except ValueError:
        return None, "probe printed no JSON"


def check_browser(probe, why):
    if not probe:
        return item("browser", "missing", why or "no browser", FIX_BROWSER)
    b = probe.get("browser") or {}
    src = {"env": "VIDEO_FORGE_CHROMIUM", "system": "system", "playwright-shell": "Playwright cache",
           "playwright-full": "Playwright cache"}.get(b.get("source"), b.get("source") or "unknown")
    return item("browser", "ok", "%s (found via %s) %s" % (b.get("product", "?"), src, b.get("path", "")))


def check_webgl(probe, need):
    status_bad = "missing" if need else "warn"
    if not probe:
        return item("webgl", status_bad, "unknown: no browser", FIX_BROWSER, required=need)
    w = probe.get("webgl") or {}
    if not w.get("enabled"):
        return item("webgl", status_bad, "not available", FIX_WEBGL, required=need)
    return item("webgl", "ok", "%s | %s" % (w.get("version", "?"), w.get("renderer", "?")), required=need)


def check_uv():
    path = shutil.which("uv")
    if not path:
        return item("uv", "warn", "not found on PATH", FIX_UV, required=False)
    code, out, _ = run([path, "--version"])
    return item("uv", "ok" if code == 0 else "warn", out.strip() or "no answer", FIX_UV, required=False)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_sums(path):
    """{file name: sha256} from a SHA256SUMS file, or None when there is none."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    out = {}
    for line in lines:
        m = re.match(r"^([0-9a-f]{64})\s+\*?(.+)$", line.strip())
        if m:
            out[m.group(2)] = m.group(1)
    return out


def check_fonts():
    d = os.path.join(ENGINE, "fonts")
    names = sorted(os.listdir(d)) if os.path.isdir(d) else []
    fonts = [n for n in names if n.lower().endswith((".ttf", ".otf", ".woff", ".woff2"))]
    lic = [n for n in names if re.match(r"(ofl|license|copying)", n, re.I)]
    if not fonts:
        return item("fonts", "missing", "no font file in engine/fonts", FIX_FILES)
    if not lic:
        return item("fonts", "missing", "%s: license text missing" % ", ".join(fonts), FIX_FILES)
    sums = read_sums(os.path.join(d, "SHA256SUMS"))
    if sums is None:
        return item("fonts", "warn", "%s + %s (no SHA256SUMS record to check against)" % (", ".join(fonts), ", ".join(lic)),
                    FIX_FILES, required=False)
    bad = [n for n in fonts if sums.get(n) != sha256_of(os.path.join(d, n))]
    if bad:
        return item("fonts", "missing", "%s: sha256 differs from engine/fonts/SHA256SUMS (or is not recorded)" % ", ".join(bad),
                    FIX_FILES)
    return item("fonts", "ok", "%s + %s, sha256 matches engine/fonts/SHA256SUMS" % (", ".join(fonts), ", ".join(lic)))


def font_path(asset):
    """Disk path of layout.assets.font: relative to the engine folder, or to the skill folder when it starts with engine/."""
    rel = re.sub(r"^(\./)?", "", str(asset))
    if rel.startswith("engine/"):
        return os.path.join(ENGINE, rel[len("engine/"):])
    return os.path.join(ENGINE, rel)


def check_spec_font(spec):
    asset = (((spec or {}).get("layout") or {}).get("assets") or {}).get("font")
    if not asset:
        return item("spec_font", "ok", "no font file named (layout.assets.font)", required=False)
    p = font_path(asset)
    if os.path.isfile(p):
        return item("spec_font", "ok", "%s found" % asset)
    return item("spec_font", "missing", "%s: no such file (looked in the engine folder)" % asset,
                "Put the font file there or fix layout.assets.font in the spec")


def measurer_version(spec_path):
    """(version, where) of the measurer: the format skill's own copy (measure/VERSION next to the spec),
    this skill's measure/VERSION, then video-measure next to this skill. (None, None) when none is found."""
    places = [(os.path.join(os.path.dirname(os.path.abspath(spec_path)), "measure", "VERSION"), "measure/ next to the spec"),
              (os.path.join(SKILL, "measure", "VERSION"), "measure/ inside video-forge"),
              (os.path.join(os.path.dirname(SKILL), "video-measure", "VERSION"), "video-measure next to this skill")]
    for p, where in places:
        v = read_line(p)
        if v:
            return v, where
    return None, None


def check_three(family=None):
    """three.js copy: required unless the family is flat2d (a compiled flat2d skill carries no vendor/)."""
    d = os.path.join(ENGINE, "vendor", "three")
    if family == "flat2d" and not os.path.isdir(d):
        return item("three", "ok", "not needed for flat2d", required=False)
    need = ("three.module.min.js", "LICENSE", "VERSION")
    gone = [n for n in need if not os.path.isfile(os.path.join(d, n))]
    if gone:
        return item("three", "missing", "missing: " + ", ".join(gone), FIX_FILES)
    return item("three", "ok", read_line(os.path.join(d, "VERSION")) or "unknown version")


def memory_gb():
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) / 1048576.0
    except (OSError, ValueError):
        pass
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1073741824.0
    except (ValueError, OSError, AttributeError):
        return None


def machine():
    cores = os.cpu_count() or 1
    mem = memory_gb()
    jobs = 2 if (mem is not None and mem >= 16 and cores >= 8) else 1
    return {"cpu_count": cores, "mem_gb": round(mem, 1) if mem is not None else None, "recommended_renders": jobs}


def read_line(path):
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().strip().splitlines()
        return lines[0].strip() if lines else None
    except OSError:
        return None


def check_spec(path):
    """(items, spec dict or None)."""
    code, out, err = run([sys.executable, "-I", os.path.join(HERE, "spec.py"), "validate", path, "--json"])
    items = []
    spec = None
    try:
        with open(path, encoding="utf-8") as f:
            spec = json.load(f)
    except (OSError, ValueError):
        pass
    if code == 0:
        items.append(item("spec", "ok", "valid: " + os.path.basename(path)))
    else:
        text = (out.strip() or err.strip()).splitlines()
        items.append(item("spec", "missing", text[0][:200] if text else "validation failed (exit %d)" % code,
                          "Fix the spec: python3 -I scripts/spec.py validate %s" % path))
    if spec is not None:
        items.append(check_spec_font(spec))
    made = ((spec or {}).get("meta") or {}).get("made_with") or {}
    if made.get("measure"):
        have, where = measurer_version(path)
        if have is None:
            items.append(item("measurer", "warn", "measurer not found next to this skill or in the format skill's measure/",
                              "Install video-measure next to video-forge: tools/install-skills.sh video-measure",
                              required=False))
        elif have != made["measure"]:
            items.append(item("measurer", "warn", "spec made with %s, installed %s (%s)" % (made["measure"], have, where),
                              "Re-measure with the installed measurer, or update made_with.measure in the spec",
                              required=False))
        else:
            items.append(item("measurer", "ok", "%s (%s)" % (have, where), required=False))
    return items, spec


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check the video-forge environment (looks only, never installs).")
    ap.add_argument("--family", choices=("flat2d", "three3d"))
    ap.add_argument("--spec")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    spec_items, spec = ([], None)
    if a.spec:
        spec_items, spec = check_spec(a.spec)
    family = a.family or (((spec or {}).get("meta") or {}).get("engine") or {}).get("family")
    need_webgl = family == "three3d"

    probe, why = run_probe()
    items = [check_tool("ffmpeg"), check_tool("ffprobe"), check_node(), check_browser(probe, why),
             check_webgl(probe, need_webgl), check_uv(), check_fonts(), check_three(family)]
    m = machine()
    items.append(item("machine", "ok", "%s cores, %s GB memory: run %d render(s) at a time" % (
        m["cpu_count"], m["mem_gb"] if m["mem_gb"] is not None else "?", m["recommended_renders"]), required=False))
    items.append(item("driver", "ok", "the browser is driven over CDP directly (Node's built-in WebSocket); "
                      "playwright-core is not needed", required=False))
    items.append(item("downloads", "ok", "first-use downloads: none in this stage (the engine needs nothing more; "
                      "speech and voice models belong to later stages)", required=False))
    items += spec_items

    problems = [i for i in items if i["required"] and i["status"] != "ok"]
    report = {"ok": not problems, "family": family, "machine": m, "checks": items,
              "forge_version": read_line(os.path.join(SKILL, "VERSION"))}
    if a.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        for i in items:
            print("%-8s %-9s %s" % (i["status"], i["name"], i["value"]))
            if i["fix"]:
                print("         fix: " + i["fix"])
        print("doctor: OK" if not problems else "doctor: %d problem(s)" % len(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
