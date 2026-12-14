#!/usr/bin/env python3
"""doctor - check what video-forge needs on this machine and say how to fix what is missing.

Standard library only. It only looks; it never downloads or installs anything.

  python3 -I doctor.py [--family flat2d|three3d] [--spec format.json] [--json]

Exit code 0 when every required item is present, 1 otherwise.
Required: ffmpeg, ffprobe, node 22+, a Chromium browser, WebGL (three3d only), the bundled font, the bundled three.
Environment: VIDEO_FORGE_RENDER_JS replaces the path of render.js (tests use a fake one).
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
ENGINE = os.path.join(SKILL, "engine")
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


def check_fonts():
    d = os.path.join(ENGINE, "fonts")
    names = sorted(os.listdir(d)) if os.path.isdir(d) else []
    fonts = [n for n in names if n.lower().endswith((".ttf", ".otf", ".woff", ".woff2"))]
    lic = [n for n in names if re.match(r"(ofl|license|copying)", n, re.I)]
    if not fonts:
        return item("fonts", "missing", "no font file in engine/fonts", FIX_FILES)
    if not lic:
        return item("fonts", "missing", "%s: license text missing" % ", ".join(fonts), FIX_FILES)
    return item("fonts", "ok", "%s + %s" % (", ".join(fonts), ", ".join(lic)))


def check_three():
    d = os.path.join(ENGINE, "vendor", "three")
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
    made = ((spec or {}).get("meta") or {}).get("made_with") or {}
    if made.get("measure"):
        have = read_line(os.path.join(os.path.dirname(SKILL), "video-measure", "VERSION"))
        if have is None:
            items.append(item("measurer", "warn", "measurer not found next to this skill",
                              "Install video-measure next to video-forge: tools/install-skills.sh video-measure",
                              required=False))
        elif have != made["measure"]:
            items.append(item("measurer", "warn", "spec made with %s, installed %s" % (made["measure"], have),
                              "Re-measure with the installed measurer, or update made_with.measure in the spec",
                              required=False))
        else:
            items.append(item("measurer", "ok", have, required=False))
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
             check_webgl(probe, need_webgl), check_uv(), check_fonts(), check_three()]
    m = machine()
    items.append(item("machine", "ok", "%s cores, %s GB memory: run %d render(s) at a time" % (
        m["cpu_count"], m["mem_gb"] if m["mem_gb"] is not None else "?", m["recommended_renders"]), required=False))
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
