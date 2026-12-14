#!/usr/bin/env python3
"""refs - bring a reference into a work folder (fetch) and list a channel or playlist (list).

Part of video-measure. Standard library only. A URL is handled by yt-dlp, started through uv
(`uv run -q --no-project --with yt-dlp yt-dlp ...`), so the newest yt-dlp runs without installing anything.

  python3 -I refs.py fetch <url|path> --out DIR [--id ref1] [--link] [--audio-lang ko] [--max-height 1080] [--dry-run] [--json]
  python3 -I refs.py list  <channel-or-playlist-url | saved.jsonl> [-o F] [--tsv F] [--limit N] [--dry-run] [--json]

fetch fills one folder per reference, DIR/<id>/, and refuses a folder that is not empty:
  source.<ext>    the video: copied, a symlink with --link, or downloaded for a URL
  audio.16k.wav   16 kHz mono track for transcribe and voice (absent when there is no audio)
  info.json       id, origin and the probed width, height, fps, duration, has_audio
  for a URL also what yt-dlp writes next to the video: source.info.json and subtitles (.vtt)
list reads metadata only (yt-dlp --flat-playlist --dump-json) and never downloads a video.
kind is "short" when the duration is 180 s or less or the address contains /shorts/, else "long".

Downloading is the user's responsibility. A local file goes the same way without any download.
"""
import argparse
import json
import math
import os
import re
import shlex
import shutil
import signal
import statistics
import subprocess
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
sys.path.insert(0, HERE)
import vm_common as C

YTDLP = ["uv", "run", "-q", "--no-project", "--with", "yt-dlp", "yt-dlp"]
PROBE_KEYS = ("width", "height", "fps", "duration", "has_audio")   # what info.json keeps of C.probe (no path)
VIDEO_EXTS = (".mp4", ".mkv", ".webm", ".mov", ".m4v")
PARSERS = []


def is_url(text):
    return bool(re.match(r"https?://", text or ""))


def safe_id(text):
    return re.sub(r"[^A-Za-z0-9_-]+", "-", text or "").strip("-")[:64]


def default_id(source):
    if is_url(source):
        u = urllib.parse.urlparse(source)
        base = (urllib.parse.parse_qs(u.query).get("v") or [u.path.rstrip("/").rsplit("/", 1)[-1]])[0]
    else:
        base = os.path.splitext(os.path.basename(source))[0]
    return safe_id(base) or "ref"


def print_json(obj):
    json.dump(obj, sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write("\n")


def write_atomic(path, text):
    """Write a text file through a temporary name, so a reader never sees half a file."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def run_ytdlp(cmd, timeout, capture=False):
    """Start yt-dlp in its own process group and wait for it. Returns (exit code, stdout bytes, stderr bytes);
    the code is 127 when the program is missing. Unlike C.run it does not stop on a non-zero exit (yt-dlp may
    fail on a subtitle and still leave the video). When the time is up the whole group is killed, so the
    yt-dlp that uv started dies with uv. Without capture its output goes to our stderr."""
    pipe = subprocess.PIPE if capture else None
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=pipe if capture else sys.stderr,
                                stderr=pipe, start_new_session=True)
    except FileNotFoundError:
        return 127, b"", b""

    def kill():
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill()
        proc.communicate()
        C.die("timed out after %d s: %s" % (timeout, shlex.join(cmd)))
    except BaseException:
        kill()
        raise
    return proc.returncode, out or b"", err or b""


# ---- fetch ----------------------------------------------------------------------------------------
def fetch_command(url, dest, audio_lang, max_height):
    """yt-dlp command: video up to max_height, the audio track in audio_lang when there is one,
    subtitles in that language, and the metadata file."""
    fmt = "bv*[height<={h}]+ba[language^={l}]/bv*[height<={h}]+ba/b[height<={h}]/b".format(h=max_height, l=audio_lang)
    template = os.path.join(dest.replace("%", "%%"), "source.%(ext)s")   # yt-dlp reads % in -o as a template
    return YTDLP + ["--no-playlist", "--ignore-errors", "-f", fmt, "--merge-output-format", "mp4",
                    "--write-subs", "--write-auto-subs", "--sub-langs", audio_lang, "--sub-format", "vtt",
                    "--write-info-json", "-o", template, "--", url]


def find_source(dest):
    for name in sorted(os.listdir(dest)):
        if name.startswith("source.") and name.lower().endswith(VIDEO_EXTS):
            return name
    return None


def finish_folder(dest, ref_id, origin, source_name, extra, probe=None):
    """Both paths end here: probe the source, write audio.16k.wav and info.json. Returns the info."""
    src = os.path.join(dest, source_name)
    probe = probe or C.probe(src)
    audio = None
    if probe.get("has_audio"):
        audio = "audio.16k.wav"
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", src, "-vn", "-ac", "1", "-ar", "16000",
               "-c:a", "pcm_s16le", os.path.join(dest, audio)]
        C.run(cmd, timeout=1800)
    info = {"measurer": C.measurer_stamp(), "id": ref_id, "origin": origin, "source": source_name,
            "audio": audio, "probe": {k: probe.get(k) for k in PROBE_KEYS}}
    info.update(extra)
    write_atomic(os.path.join(dest, "info.json"), json.dumps(info, ensure_ascii=False, indent=1) + "\n")
    return info


def fetch_lines(info, dest, how):
    p = info["probe"]
    size = "%sx%s, %s fps, " % (p.get("width"), p.get("height"), p.get("fps")) if p.get("width") else ""
    return ["fetched %s -> %s" % (info["id"], dest),
            "  %s (%s): %s%.1f s" % (info["source"], how, size, p.get("duration") or 0.0),
            "  " + (info["audio"] or "no audio stream, so no audio.16k.wav"),
            "  info.json"]


def stage_folder(out, ref_id):
    """A new empty folder next to the target. Work is done there and renamed at the end, so a failure
    leaves no half-filled reference folder."""
    stage = os.path.join(out, ".%s.partial" % ref_id)
    if os.path.lexists(stage):
        C.die("%s is left over from an earlier run. Move it away first" % stage)
    os.makedirs(stage)
    return stage


def cmd_fetch(args):
    ref_id = safe_id(args.id) if args.id is not None else default_id(args.source)
    if not ref_id:
        C.die("--id needs at least one of A-Z a-z 0-9 _ -")
    if os.path.exists(args.out) and not os.path.isdir(args.out):
        C.die("--out %s is a file, not a folder" % args.out)
    dest = os.path.join(args.out, ref_id)
    if os.path.exists(dest) and (not os.path.isdir(dest) or os.listdir(dest)):
        C.die("%s is not empty. Use another --id, or empty that folder first" % dest)
    if is_url(args.source):
        if not re.match(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]+)*$", args.audio_lang):
            C.die("--audio-lang must be a language code such as ko or en-US")
        if args.max_height < 144:
            C.die("--max-height must be 144 or more")
        cmd = fetch_command(args.source, dest, args.audio_lang, args.max_height)
        if args.dry_run:
            plan = {"measurer": C.measurer_stamp(), "dry_run": True, "id": ref_id, "dest": dest, "command": cmd}
            return print_json(plan) if args.json else print(shlex.join(cmd))
        stage = stage_folder(args.out, ref_id)
        try:
            code = run_ytdlp(fetch_command(args.source, stage, args.audio_lang, args.max_height), 3600)[0]
            if code == 127:
                C.die("uv not found on PATH. Install uv, or download the video yourself and pass the file to fetch")
            name = find_source(stage)
            if not name:
                C.die("yt-dlp (exit %d) left no video. Run it yourself to see why: %s" % (code, shlex.join(cmd)))
            info, how = finish_folder(stage, ref_id, "url", name, {"url": args.source}), "downloaded"
            os.replace(stage, dest)
        except BaseException:
            shutil.rmtree(stage, ignore_errors=True)
            raise
    else:
        if not os.path.isfile(args.source):
            C.die("no such file: " + args.source)
        name = "source" + re.sub(r"[^a-z0-9.]", "", os.path.splitext(args.source)[1].lower())
        how = "linked" if args.link else "copied"
        if args.dry_run:
            plan = {"measurer": C.measurer_stamp(), "dry_run": True, "id": ref_id, "dest": dest,
                    "actions": ["%s %s -> %s" % ("link" if args.link else "copy", args.source, os.path.join(dest, name)),
                                "write audio.16k.wav (when the file has audio) and info.json"]}
            return print_json(plan) if args.json else print("\n".join(plan["actions"]))
        probe = C.probe(args.source)
        dur = probe.get("duration")
        if (probe.get("width") is None and not probe.get("has_audio")) or not isinstance(dur, (int, float)) \
                or not math.isfinite(dur) or dur <= 0:
            C.die("%s is not a video or sound that can be measured (no stream, or a length of 0, as a still picture has)"
                  % args.source)
        stage = stage_folder(args.out, ref_id)
        try:
            if args.link:
                os.symlink(os.path.abspath(args.source), os.path.join(stage, name))
            else:
                shutil.copy2(args.source, os.path.join(stage, name))
            info = finish_folder(stage, ref_id, "local", name,
                                 {"linked": bool(args.link), "original_name": os.path.basename(args.source)}, probe)
            os.replace(stage, dest)
        except BaseException:
            shutil.rmtree(stage, ignore_errors=True)
            raise
    if args.json:
        print_json(info)
    else:
        print("\n".join(fetch_lines(info, dest, how)))


def add_fetch_parser(sub):
    p = sub.add_parser("fetch", help="put one reference (a local file or a URL) into DIR/<id>/")
    p.add_argument("source", help="a video file, or a video URL")
    p.add_argument("--out", required=True, metavar="DIR", help="work folder that holds one sub-folder per reference")
    p.add_argument("--id", help="folder name of this reference (default: from the file name or the URL)")
    p.add_argument("--link", action="store_true", help="local file: make a symlink instead of a copy")
    p.add_argument("--audio-lang", default="ko", help="URL: language of the speech, for the audio track and subtitles (default ko)")
    p.add_argument("--max-height", type=int, default=1080, help="URL: tallest video to take (default 1080)")
    p.add_argument("--dry-run", action="store_true", help="show what would run and write nothing")
    p.add_argument("--json", action="store_true", help="print info.json (or the dry-run plan) as JSON")
    p.set_defaults(func=cmd_fetch)


PARSERS.append(add_fetch_parser)


# ---- list -----------------------------------------------------------------------------------------
SHORT_MAX_S = 180
FIELDS = ("id", "title", "duration", "view_count", "upload_date", "url", "kind")


def list_command(url, limit):
    cmd = YTDLP + ["--flat-playlist", "--dump-json", "--no-warnings"]
    if limit:
        cmd += ["--playlist-items", ":%d" % limit]
    return cmd + ["--", url]


def parse_lines(lines):
    """One JSON object per line. Anything after the object on the same line is ignored.
    Returns (objects that have an id, number of lines that could not be read)."""
    dec, out, bad = json.JSONDecoder(), [], 0
    for line in lines:
        if isinstance(line, bytes):
            try:
                line = line.decode("utf-8")
            except UnicodeDecodeError:
                bad += 1
                continue
        line = line.strip()
        if not line:
            continue
        try:
            obj, _ = dec.raw_decode(line)
        except ValueError:
            bad += 1
            continue
        if isinstance(obj, dict) and obj.get("id"):
            out.append(obj)
        else:
            bad += 1
    return out, bad


def normalize(e):
    dur = float(e["duration"]) if isinstance(e.get("duration"), (int, float)) and math.isfinite(e["duration"]) else None
    date = e.get("upload_date") if isinstance(e.get("upload_date"), str) else None
    if not date and isinstance(e.get("timestamp"), (int, float)):
        date = time.strftime("%Y%m%d", time.gmtime(e["timestamp"]))
    urls = [u for u in (e.get("url"), e.get("webpage_url"), e.get("original_url")) if is_url(u if isinstance(u, str) else "")]
    short = (dur is not None and dur <= SHORT_MAX_S) or any("/shorts/" in u for u in urls)
    return {"id": str(e["id"]), "title": e.get("title") if isinstance(e.get("title"), str) else None,
            "duration": dur, "view_count": e.get("view_count") if isinstance(e.get("view_count"), int) else None,
            "upload_date": date, "url": urls[0] if urls else None, "kind": "short" if short else "long"}


def list_lines(entries, source, bad):
    lines = ["list: %d entries from %s" % (len(entries), source)]
    for kind in ("short", "long"):
        rows = [e for e in entries if e["kind"] == kind]
        durs = [e["duration"] for e in rows if e["duration"] is not None]
        views = [e["view_count"] for e in rows if e["view_count"] is not None]
        line = "  %-5s %d" % (kind, len(rows))
        if durs:
            line += ", duration median %.0f s (%.0f-%.0f)" % (statistics.median(durs), min(durs), max(durs))
        if len(durs) < len(rows):
            line += ", %d without a duration" % (len(rows) - len(durs))
        if views:
            line += ", views median %d (max %d)" % (statistics.median(views), max(views))
        lines.append(line)
    top = sorted((e for e in entries if e["view_count"] is not None), key=lambda e: -e["view_count"])[:5]
    lines += ["  top by views: %s %d %s %s" % (e["id"], e["view_count"], e["kind"], (e["title"] or "")[:40]) for e in top]
    if bad:
        lines.append("  skipped %d lines that were not a JSON object with an id" % bad)
    lines.append("Metadata only. Picking the references stays with a person.")
    return lines


def cmd_list(args):
    if args.limit is not None and args.limit < 1:
        C.die("--limit must be 1 or more")
    for path in (args.out, args.tsv):
        if path and os.path.lexists(path):
            C.die("%s already exists. Choose another file name, or move it away first" % path)
    warnings = []
    if is_url(args.source):
        cmd = list_command(args.source, args.limit)
        if args.dry_run:
            plan = {"measurer": C.measurer_stamp(), "dry_run": True, "command": cmd}
            return print_json(plan) if args.json else print(shlex.join(cmd))
        code, out, err = run_ytdlp(cmd, 900, capture=True)
        if code == 127:
            C.die("uv not found on PATH. Install uv, or save the list yourself and pass the .jsonl file")
        raw, bad = parse_lines(out.splitlines())
        if not raw:
            C.die("yt-dlp (exit %d) returned no entries: %s" % (code, err.decode("utf-8", "replace").strip()[-300:]))
        if code != 0:
            warnings.append("yt-dlp exit %d: the list may be partial" % code)
            print("warning: " + warnings[-1], file=sys.stderr)
    else:
        if not os.path.isfile(args.source):
            C.die("no such file: " + args.source)
        with open(args.source, "rb") as f:
            raw, bad = parse_lines(f)
        if not raw:
            C.die("no entries in %s (expected one JSON object per line, as written by yt-dlp --dump-json)" % args.source)
    entries = [normalize(e) for e in raw][:args.limit]
    if args.tsv:
        rows = ["\t".join(FIELDS)] + ["\t".join("" if e[k] is None else re.sub(r"\s+", " ", str(e[k])) for k in FIELDS)
                                     for e in entries]
        write_atomic(args.tsv, "\n".join(rows) + "\n")
    obj = {"measurer": C.measurer_stamp(),
           "source": args.source if is_url(args.source) else os.path.basename(args.source),
           "count": len(entries), "items": entries,
           "summary": {k: sum(1 for e in entries if e["kind"] == k) for k in ("short", "long")}}
    if warnings:
        obj["warnings"] = warnings
    if args.out:                          # same file as C.emit would write, but through a temporary name
        write_atomic(args.out, json.dumps(obj, ensure_ascii=False, indent=1, allow_nan=False))
        args.out = None
    C.emit(obj, args, list_lines(entries, args.source, bad) + (["wrote " + args.tsv] if args.tsv else []))


def add_list_parser(sub):
    p = sub.add_parser("list", help="candidate table of a channel or playlist, metadata only")
    p.add_argument("source", help="channel or playlist URL, or a saved .jsonl (one yt-dlp JSON object per line)")
    p.add_argument("--tsv", help="write the table as tab-separated text to this file")
    p.add_argument("--limit", type=int, help="take only the first N entries")
    p.add_argument("--dry-run", action="store_true", help="URL: show the yt-dlp command and stop")
    C.add_output_args(p)
    p.set_defaults(func=cmd_list)


PARSERS.append(add_list_parser)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", metavar="command")
    sub.required = True
    for add in PARSERS:
        add(sub)
    args = ap.parse_args(argv)
    try:
        args.func(args)
    except OSError as e:
        C.die("%s: %s" % (e.filename or "file error", e.strerror or e))


if __name__ == "__main__":
    main()
