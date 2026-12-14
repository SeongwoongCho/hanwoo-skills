#!/usr/bin/env python3
"""doctor - check what video-measure needs on this machine and say how to fix what is missing.

Standard library only. It does not import vm_common.py on purpose: it has to run when the
install itself is broken.

  python3 -I doctor.py [--deep] [--json]

Exit code 0 when every required item is present, 1 when a required item is missing.
Required: Python 3.9+, ffmpeg and ffprobe with the filters the tools use, the skill's own files.
Optional: uv (it starts the tools that need numpy, praat-parselmouth, faster-whisper or yt-dlp).
--deep also starts `uv run --with <package>` once per optional package to see that it imports.
That can download the packages into the uv cache, so it needs a network the first time.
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
FILTERS = ("signalstats", "ebur128", "silencedetect", "drawtext", "zoompan", "rotate")
SCRIPTS = ("shorts_kit.py", "align_words.py", "vm_common.py", "art_kit.py", "sound_kit.py", "script_kit.py",
           "refs.py", "selftest.py", "doctor.py")
PROFILES = ("vertical-short.json", "landscape.json", "square.json")
# (package for `uv run --with`, module to import, what needs it)
PACKAGES = (("numpy", "numpy", "art_kit.py, sound_kit.py"),
            ("praat-parselmouth", "parselmouth", "sound_kit.py voice --engine praat"),
            ("faster-whisper", "faster_whisper", "script_kit.py transcribe, align_words.py"),
            ("yt-dlp", "yt_dlp", "refs.py with a URL"))
FIX_FFMPEG = "Install ffmpeg (ffprobe comes with it) and put it on PATH: https://ffmpeg.org/download.html"
FIX_FILTERS = ("Use a full ffmpeg build: drawtext needs a build with libfreetype; "
               "the other filters are part of every standard build")
FIX_UV = ("Install uv: https://docs.astral.sh/uv/getting-started/installation/ "
          "(without it only the standard-library tools run)")
FIX_FILES = "Reinstall the skill from the repository: tools/install-skills.sh video-measure"


def run(cmd, timeout=30):
    """(exit code, stdout + stderr). 127 when the program is missing, 124 on timeout."""
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except OSError:
        return 127, ""
    except subprocess.TimeoutExpired:
        return 124, ""


def tidy(text):
    """Show the home folder as ~ so the report can be pasted into notes without a personal path."""
    home = os.path.expanduser("~")
    if isinstance(text, str) and len(home) > 1:
        text = text.replace(home, "~")
    return text


def item(name, ok, detail, fix, required=True):
    return {"name": name, "required": required, "ok": bool(ok), "detail": tidy(detail), "fix": None if ok else fix}


def guarded(fn, names, required=True):
    """Run one check. If it raises, only its own items fail (with the reason); the others still run."""
    try:
        got = fn()
        return got if isinstance(got, list) else [got]
    except Exception as e:  # a check must never take the whole report down
        why = "check failed: %s: %s" % (type(e).__name__, e)
        return [item(n, False, why, "Report this: " + why, required=required) for n in names]


def read_version():
    try:
        with open(os.path.join(SKILL, "VERSION"), encoding="utf-8") as f:
            return f.read().strip() or None
    except (OSError, ValueError):
        return None


def check_python():
    v = sys.version_info
    return item("python", v >= (3, 9), "%d.%d.%d" % (v[0], v[1], v[2]),
                "Use Python 3.9 or newer (uv can supply one: uv run -q python -I doctor.py)")


def check_tool(name):
    path = shutil.which(name)
    if not path:
        return item(name, False, "not found on PATH", FIX_FFMPEG)
    code, out = run([path, "-version"])
    m = re.search(r"version\s+(\S+)", out)
    return item(name, code == 0, m.group(1) if m else "version unknown" if code == 0 else "did not run (exit %d)" % code,
                FIX_FFMPEG)


def check_filters():
    path = shutil.which("ffmpeg")
    if not path:
        return item("ffmpeg-filters", False, "not checked: ffmpeg is missing", FIX_FFMPEG)
    code, out = run([path, "-hide_banner", "-filters"])
    have = set()
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and "->" in parts[2]:
            have.add(parts[1])
    missing = [f for f in FILTERS if f not in have]
    return item("ffmpeg-filters", code == 0 and not missing,
                "missing: " + ", ".join(missing) if missing else " ".join(FILTERS), FIX_FILTERS)


def check_uv():
    path = shutil.which("uv")
    if not path:
        return item("uv", False, "not found on PATH", FIX_UV, required=False)
    code, out = run([path, "--version"])
    first = out.strip().split("\n")[0] or "version unknown"
    return item("uv", code == 0, first if code == 0 else "did not run (exit %d)" % code, FIX_UV, required=False)


def check_files():
    version = read_version()
    out = [item("version", version is not None, version or "VERSION file missing or empty", FIX_FILES)]
    bad = []
    for name in PROFILES:
        try:
            with open(os.path.join(SKILL, "profiles", name), encoding="utf-8") as f:
                json.load(f)
        except (OSError, ValueError):
            bad.append(name)
    out.append(item("profiles", not bad, "missing or unreadable: " + ", ".join(bad) if bad else " ".join(PROFILES), FIX_FILES))
    gone = [name for name in SCRIPTS if not os.path.isfile(os.path.join(HERE, name))]
    out.append(item("scripts", not gone, "missing: " + ", ".join(gone) if gone else "%d files" % len(SCRIPTS), FIX_FILES))
    return out


def memory_gb():
    """(total, available) in GB, or None where the system does not tell."""
    total = avail = None
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            kb = dict((ln.split(":")[0], int(ln.split()[1])) for ln in f if ":" in ln and len(ln.split()) >= 2)
        total, avail = kb.get("MemTotal"), kb.get("MemAvailable")
        total = round(total / 1048576.0, 1) if total and total > 0 else None
        avail = round(avail / 1048576.0, 1) if avail and avail > 0 else None
    except (OSError, ValueError, IndexError, TypeError):
        total = avail = None
    if total is None:
        try:
            total = round(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1073741824.0, 1)
            total = total if total > 0 else None
        except (AttributeError, ValueError, OSError, TypeError):
            total = None
    return total, avail


def machine():
    cores = os.cpu_count()
    total, avail = memory_gb()
    jobs = max(1, min(cores // 4, int(total // 16))) if total and cores else 1
    return {"cores": cores, "memory_gb": total, "memory_available_gb": avail, "heavy_jobs": jobs,
            "heavy_jobs_rule": "min(cores // 4, memory_gb // 16), at least 1. Heavy = measuring a video, "
                               "speech recognition, a long ffmpeg run"}


def model_cached(key):
    hub = os.environ.get("HF_HUB_CACHE") or os.path.join(
        os.environ.get("HF_HOME") or os.path.join(os.path.expanduser("~"), ".cache", "huggingface"), "hub")
    try:
        return any(n.startswith("models--") and key in n for n in os.listdir(hub))
    except OSError:
        return False


def first_use_downloads():
    return [{"what": "Python packages: " + ", ".join(p for p, _, _ in PACKAGES),
             "when": "the first `uv run --with <package>`", "where": "uv cache", "size": "depends on the package",
             "cached": None},
            {"what": "speech model `small` (faster-whisper)", "when": "the first `script_kit.py transcribe`",
             "where": "Hugging Face cache", "size": "about 0.5 GB", "cached": model_cached("faster-whisper-small")},
            {"what": "speech model `large-v3-turbo` (faster-whisper)", "when": "the first `align_words.py` with its default model",
             "where": "Hugging Face cache", "size": "about 1.6 GB", "cached": model_cached("large-v3-turbo")}]


def check_packages():
    uv = shutil.which("uv")
    out = []
    for package, module, used_by in PACKAGES:
        name = "package:" + package
        fix = "Check the network, then try: uv run -q --with %s python -I -c 'import %s' (needed by %s)" % (package, module, used_by)
        if not uv:
            out.append(item(name, False, "not checked: uv is missing", FIX_UV, required=False))
            continue
        code, text = run([uv, "run", "-q", "--with", package, "python", "-I", "-c",
                          "import %s as m; print(getattr(m, '__version__', 'imported'))" % module], timeout=600)
        last = (text.strip().splitlines() or [""])[-1]
        out.append(item(name, code == 0, last if code == 0 else "import failed: " + last[-200:], fix, required=False))
    return out


def report_lines(rep):
    lines = ["video-measure doctor (version %s)" % rep["measurer"]["version"]]
    for c in rep["checks"]:
        state = "ok" if c["ok"] else ("MISSING" if c["required"] else "warn")
        lines.append("  %-7s %-26s %s" % (state, c["name"] + ("" if c["required"] else " (optional)"), c["detail"]))
        if not c["ok"]:
            lines.append("          fix: " + c["fix"])
    m = rep["machine"]
    mem = "memory unknown" if m["memory_gb"] is None else "%.1f GB memory" % m["memory_gb"]
    if m["memory_available_gb"] is not None:
        mem += " (%.1f GB available)" % m["memory_available_gb"]
    cores = "cores unknown" if m["cores"] is None else "%d cores" % m["cores"]
    lines.append("machine: %s, %s -> run %d heavy job(s) at a time" % (cores, mem, m["heavy_jobs"]))
    if rep["deep"]:
        lines.append("downloaded on first use:")
        for d in rep["first_use_downloads"]:
            cached = "" if d["cached"] is None else (", already cached" if d["cached"] else ", not cached yet")
            lines.append("  %s: %s, %s, %s%s" % (d["what"], d["when"], d["where"], d["size"], cached))
    missing = [c["name"] for c in rep["checks"] if c["required"] and not c["ok"]]
    lines.append("result: OK" if not missing else "result: %d required item(s) missing: %s" % (len(missing), ", ".join(missing)))
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--deep", action="store_true", help="also import each optional package through uv (may download)")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    args = ap.parse_args(argv)
    checks = (guarded(check_python, ["python"]) + guarded(lambda: check_tool("ffmpeg"), ["ffmpeg"])
              + guarded(lambda: check_tool("ffprobe"), ["ffprobe"]) + guarded(check_filters, ["ffmpeg-filters"])
              + guarded(check_uv, ["uv"], required=False) + guarded(check_files, ["version", "profiles", "scripts"]))
    if args.deep:
        checks += guarded(check_packages, ["package:" + p for p, _, _ in PACKAGES], required=False)
    try:
        mach = machine()
    except Exception:
        mach = {"cores": None, "memory_gb": None, "memory_available_gb": None, "heavy_jobs": 1,
                "heavy_jobs_rule": "machine could not be read; one heavy job at a time"}
    try:
        downloads = first_use_downloads()
    except Exception:
        downloads = []
    rep = {"measurer": {"name": "video-measure", "version": read_version() or "unknown"},
           "ok": all(c["ok"] for c in checks if c["required"]), "deep": args.deep, "checks": checks,
           "machine": mach, "first_use_downloads": downloads}
    if args.json:
        json.dump(rep, sys.stdout, ensure_ascii=False, indent=1, allow_nan=False)
        sys.stdout.write("\n")
    else:
        print("\n".join(report_lines(rep)))
    sys.exit(0 if rep["ok"] else 1)


if __name__ == "__main__":
    main()
