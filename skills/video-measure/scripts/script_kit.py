#!/usr/bin/env python3
"""script_kit - measure a script: sentence structure, slot table, section boundaries, transcript.

Part of video-measure. Standard library only, unless the run line of a command says otherwise.

  python3 -I script_kit.py structure <transcript.json | script.txt | script.json> [--lang ko] [-o F] [--json]
  python3 -I script_kit.py slots     <structure.json> [--no-text] [-o F.md] [--json]

Counting rules (the hand measurements this tool replaces used the same ones):
- chars     Korean: Hangul syllables only (U+AC00-U+D7A3). Spaces, punctuation, digits and Latin
            letters are not counted. Other languages: letters and digits.
- sentence  ends at . ? ! ... (also the full-width forms). In a .txt script a line break ends a
            sentence too. When a Korean text has almost no punctuation (fewer than one mark per
            25 words) a sentence also ends after a word with a sentence-final ending
            (-니다, -까요, -죠, -는데요, ...). Fragments with fewer than 2 counted chars are dropped.
- tone      Korean only, from the last Hangul syllables: hapsyo (-니다/-니까), haeyo (-요/-죠),
            hae (plain -다 and informal endings), other (the rest). A "-까요?" question is haeyo.
- number    the sentence contains a digit. Numbers spelled out in words are not detected.
- markers   a transition / caveat / conclusion / contrast phrase at the start of the sentence
            (Korean only).
Sentence index `i` counts from 0 everywhere in the JSON.
"""
import argparse
import json
import os
import re
import statistics
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
sys.path.insert(0, HERE)
import vm_common as C

HANGUL = re.compile("[가-힣]")
NOT_HANGUL = re.compile("[^가-힣]")
TERMINAL = ".?!…。？！"
GLUED = re.compile("([.?!…。？！]+)(?=[가-힣])")
CLOSERS = "\"'”’)]」』》"
OPENERS = "\"'“‘([「『《 "
TONES = ("hapsyo", "haeyo", "hae", "other")
# Sentence-final endings used only when a Korean text has almost no punctuation.
KO_FINAL = ("니다", "습니까", "입니까", "합니까", "됩니까", "까요", "나요", "가요", "죠", "는데요",
            "어요", "아요", "에요", "예요", "해요", "세요", "네요", "군요", "지요")
KO_QUESTION = ("까요", "나요", "가요", "습니까", "입니까", "합니까", "됩니까")
# (kind, phrase, whole_word). whole_word: the next character must not be Hangul ("단" but not "단단한").
KO_MARKERS = (
    ("transition", "먼저", True), ("transition", "우선", True), ("transition", "첫째", False),
    ("transition", "둘째", False), ("transition", "셋째", False), ("transition", "넷째", False),
    ("transition", "첫 번째", False), ("transition", "두 번째", False), ("transition", "세 번째", False),
    ("transition", "네 번째", False), ("transition", "다음으로", False), ("transition", "다음은", True),
    ("transition", "이번에는", True), ("transition", "한편", True), ("transition", "마지막으로", False),
    ("transition", "끝으로", True), ("transition", "지금까지", True), ("transition", "여기까지", True),
    ("caveat", "단", True), ("caveat", "다만", True), ("caveat", "문제는", True),
    ("caveat", "그렇다고", True), ("caveat", "물론", True),
    ("conclusion", "즉", True), ("conclusion", "정리하면", True), ("conclusion", "정리해 보면", True),
    ("conclusion", "요약하면", True), ("conclusion", "결론적으로", True), ("conclusion", "결국", True),
    ("conclusion", "따라서", True),
    ("contrast", "하지만", True), ("contrast", "그러나", True), ("contrast", "그런데", True),
    ("contrast", "반면", False), ("contrast", "반대로", True),
)


def norm_lang(lang):
    return (lang or "ko").lower().split("-")[0].split("_")[0]


def count_chars(text, lang):
    """Counted characters of a text. Korean: Hangul syllables only. Others: letters and digits."""
    if lang == "ko":
        return len(HANGUL.findall(text))
    return sum(1 for ch in text if ch.isalnum())


def ends_sentence(word):
    w = word.rstrip(CLOSERS)
    return bool(w) and w[-1] in TERMINAL


def ko_final(word):
    return NOT_HANGUL.sub("", word).endswith(KO_FINAL)


def group_sentences(tokens, lang, hard_breaks=()):
    """tokens: [{"word", ...}]. hard_breaks: token indexes after which a sentence must end.
    Returns (list of token lists, used_ending_fallback, number of fragments dropped)."""
    hard = set(hard_breaks)
    marks = sum(1 for t in tokens if ends_sentence(t["word"]))
    sparse = lang == "ko" and marks < max(1, len(tokens) // 25)
    out, cur = [], []
    for k, t in enumerate(tokens):
        cur.append(t)
        if ends_sentence(t["word"]) or k in hard or (sparse and ko_final(t["word"])):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    floor = 2 if lang == "ko" else 1
    kept = [s for s in out if count_chars("".join(t["word"] for t in s), lang) >= floor]
    return kept, sparse, len(out) - len(kept)


def classify_tone(text, lang):
    if lang != "ko":
        return "other"
    w = NOT_HANGUL.sub("", text)
    if not w:
        return "other"
    if w.endswith(("니다", "니까")):
        return "hapsyo"
    if w.endswith(("요", "죠")):
        return "haeyo"
    if w.endswith(("다", "어", "야", "대", "했지", "거", "래", "해")):
        return "hae"
    return "other"


def is_question(text, lang):
    t = text.rstrip(CLOSERS + " ")
    tail = t[len(t.rstrip(TERMINAL)):]
    if "?" in tail or "？" in tail:
        return True
    if tail:
        return False
    return lang == "ko" and NOT_HANGUL.sub("", t).endswith(KO_QUESTION)


def find_markers(text, lang):
    """The marker phrase the sentence starts with, as a list of at most one {"kind", "text"}."""
    if lang != "ko":
        return []
    head = text.lstrip(OPENERS)
    for kind, phrase, whole in KO_MARKERS:
        if head.startswith(phrase):
            nxt = head[len(phrase):len(phrase) + 1]
            if not whole or not HANGUL.match(nxt or " "):
                return [{"kind": kind, "text": phrase}]
    return []


def sentence_record(i, toks, lang):
    text = " ".join(t["word"] for t in toks)
    timed = "start" in toks[0] and "end" in toks[-1]
    return {"i": i, "text": text, "chars": count_chars(text, lang), "tone": classify_tone(text, lang),
            "is_question": is_question(text, lang), "has_number": bool(re.search(r"\d", text)),
            "markers": find_markers(text, lang),
            "start": round(toks[0]["start"], 3) if timed else None,
            "end": round(toks[-1]["end"], 3) if timed else None}


def summarize(sents, duration, basis):
    n = len(sents)
    chars = [s["chars"] for s in sents]
    total = sum(chars)
    return {"sentences": n, "chars_total": total,
            "chars_mean": round(total / n, 1) if n else 0.0,
            "chars_median": round(float(statistics.median(chars)), 1) if n else 0.0,
            "tone_share": {k: round(sum(1 for s in sents if s["tone"] == k) / n, 3) if n else 0.0 for k in TONES},
            "number_sentences": sum(1 for s in sents if s["has_number"]),
            "number_positions": [s["i"] for s in sents if s["has_number"]],
            "question_positions": [s["i"] for s in sents if s["is_question"]],
            "duration_s": round(duration, 3) if duration else None,
            "duration_basis": basis if duration else None,
            "chars_per_s": round(total / duration, 2) if duration else None}


def read_text(path):
    """The file's text as NFC with any BOM removed. A file that is not UTF-8 is a clean error."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            return unicodedata.normalize("NFC", f.read())
    except UnicodeDecodeError:
        C.die("%s is not UTF-8 text (a cp949/EUC-KR file?). Save it as UTF-8 and run again" % path)
    except OSError as e:
        C.die("cannot read %s: %s" % (path, e.strerror or e))


def read_json(path):
    text = read_text(path)
    try:
        return json.loads(text)
    except ValueError as e:
        C.die("%s is not valid JSON: %s" % (path, e))


def split_glued(text):
    """Put a space after . ? ! when Hangul follows at once ("입니다.그래서"). 3.5, U.S. and naver.com stay whole."""
    return GLUED.sub(r"\1 ", text)


def load_source(path):
    """Returns {"kind", "lang", "tokens", "hard", "duration", "sections"} for a transcript or script."""
    if not os.path.isfile(path):
        C.die("no such file: " + path)
    src = {"kind": "text", "lang": None, "tokens": [], "hard": [], "duration": None, "sections": None}
    if not path.lower().endswith(".json"):
        for line in read_text(path).splitlines():
            words = split_glued(line).split()
            if words:
                src["tokens"] += [{"word": w} for w in words]
                src["hard"].append(len(src["tokens"]) - 1)
        return src
    data = read_json(path)
    if isinstance(data, dict) and isinstance(data.get("sections"), list):
        src["kind"], src["lang"], src["sections"] = "script-json", data.get("lang"), []
        for k, sec in enumerate(data["sections"]):
            if not isinstance(sec, dict) or not isinstance(sec.get("sentences"), list):
                C.die("%s: sections[%d] needs a \"sentences\" list" % (path, k))
            src["sections"].append({"i": k, "kind": sec.get("kind"), "title": sec.get("title")})
            for sentence in sec["sentences"]:
                words = split_glued(unicodedata.normalize("NFC", str(sentence))).split()
                if words:
                    src["tokens"] += [{"word": w, "sec": k} for w in words]
                    src["hard"].append(len(src["tokens"]) - 1)
        return src
    src["kind"] = "transcript"
    src["tokens"] = [dict(t, word=unicodedata.normalize("NFC", t["word"])) for t in C.load_words(path)]
    if not src["tokens"]:
        C.die("no word timings in %s (expected the output of `script_kit.py transcribe`)" % path)
    if isinstance(data, dict):
        src["lang"] = data.get("language") or data.get("lang")
        if isinstance(data.get("duration"), (int, float)) and data["duration"] > 0:
            src["duration"] = float(data["duration"])
    return src


def unmeasured_structure(path, src, lang):
    """No countable sentence: say why and give no numbers (a zero would pass for a measurement)."""
    if not src["tokens"]:
        why = "the script is empty (no words)"
    elif lang == "ko":
        why = "no Korean (Hangul) text found; pass --lang if the text is in another language"
    else:
        why = "no sentence with countable characters for lang %s" % lang
    keys = ("chars_total", "chars_mean", "chars_median", "tone_share", "duration_s", "duration_basis", "chars_per_s")
    summary = {"sentences": 0, "number_sentences": 0, "number_positions": [], "question_positions": []}
    summary.update({k: None for k in keys})
    return {"measurer": C.measurer_stamp(), "source": {"file": path, "kind": src["kind"]}, "lang": lang,
            "sentences": [], "summary": summary, "unmeasured": why, "warnings": []}


def build_structure(path, lang_arg):
    src = load_source(path)
    lang = norm_lang(lang_arg or src["lang"])
    groups, sparse, dropped = group_sentences(src["tokens"], lang, src["hard"])
    if not groups:
        return unmeasured_structure(path, src, lang)
    sents = [sentence_record(i, g, lang) for i, g in enumerate(groups)]
    duration, basis = src["duration"], "file"
    if src["kind"] == "transcript" and not duration:
        duration, basis = sents[-1]["end"] - sents[0]["start"], "speech-span"
    obj = {"measurer": C.measurer_stamp(), "source": {"file": path, "kind": src["kind"]}, "lang": lang,
           "sentences": sents, "summary": summarize(sents, duration, basis)}
    if src["sections"] is not None:
        for sec in src["sections"]:
            own = [i for i, g in enumerate(groups) if g[0].get("sec") == sec["i"]]
            sec["sentences"] = [own[0], own[-1]] if own else None
        obj["sections"] = src["sections"]
    obj["warnings"] = []
    if dropped:
        obj["warnings"].append("dropped %d fragment(s) with fewer than 2 counted chars" % dropped)
    if len(sents) == 1:
        obj["warnings"].append("only one sentence: the mean, median and tone share describe that one sentence")
    if sparse:
        obj["warnings"].append("almost no sentence punctuation: sentences were also split at Korean "
                               "sentence-final endings, so the sentence count is approximate")
    if lang != "ko":
        obj["warnings"].append("tone and markers are measured for Korean only")
    return obj


def structure_lines(obj):
    if obj.get("unmeasured"):
        return ["structure: not measured - " + obj["unmeasured"]]
    s = obj["summary"]
    lines = ["structure: %d sentences, %d chars (mean %.1f, median %.1f) [%s, %s]"
             % (s["sentences"], s["chars_total"], s["chars_mean"], s["chars_median"],
                obj["source"]["kind"], obj["lang"]),
             "tone: " + " / ".join("%s %.0f%%" % (k, s["tone_share"][k] * 100) for k in TONES),
             "questions at i=%s, sentences with numbers: %d"
             % (",".join(str(i) for i in s["question_positions"]) or "-", s["number_sentences"])]
    marks = ["%s@%d" % (m["kind"], x["i"]) for x in obj["sentences"] for m in x["markers"]]
    lines.append("markers: " + (" ".join(marks) or "-"))
    if s["duration_s"]:
        lines.append("duration %.1f s (%s), %.2f chars/s" % (s["duration_s"], s["duration_basis"], s["chars_per_s"]))
    for sec in obj.get("sections") or []:
        lines.append("section %d %s: sentences %s" % (sec["i"], sec["kind"], sec["sentences"]))
    lines += ["warning: " + w for w in obj["warnings"]]
    return lines


def cmd_structure(args):
    obj = build_structure(args.source, args.lang)
    try:
        C.emit(obj, args, structure_lines(obj))
    except OSError as e:
        C.die("cannot write %s: %s" % (args.out, e.strerror or e))


PARSERS = []


def add_structure_parser(sub):
    p = sub.add_parser("structure", help="sentences, length, tone, numbers and markers of a transcript or script")
    p.add_argument("source", help="transcript.json (from transcribe), a .txt script, or a script .json with sections")
    p.add_argument("--lang", help="language code. Default: the file's own language field, else ko")
    C.add_output_args(p)
    p.set_defaults(func=cmd_structure)


PARSERS.append(add_structure_parser)


def build_slots(st, source, with_text):
    total = st["summary"].get("chars_total") or 1
    rows = []
    for s in st["sentences"]:
        row = {"i": s["i"], "start": s.get("start"), "end": s.get("end"),
               "share": round(s["chars"] / total, 4), "chars": s["chars"], "tone": s["tone"],
               "is_question": s["is_question"], "has_number": s["has_number"],
               "markers": s.get("markers") or [], "role": ""}
        if with_text:
            row["text"] = s.get("text", "")
        rows.append(row)
    obj = {"measurer": C.measurer_stamp(), "source": source, "lang": st.get("lang"),
           "text_included": with_text, "slots": rows, "summary": st["summary"], "warnings": []}
    if rows and any(r["start"] is None or r["end"] is None for r in rows):
        obj["warnings"].append("no sentence times (a text script): start and end are null")
    if st.get("unmeasured"):
        obj["unmeasured"] = st["unmeasured"]
    return obj


def slots_markdown(obj):
    if obj.get("unmeasured"):
        return "# Sentence slots\n\nnot measured: %s\n" % obj["unmeasured"]
    s = obj["summary"]
    t = lambda v: "-" if v is None else "%.2f" % v
    head = ["#", "start", "end", "share", "chars", "tone", "q", "num", "markers", "role"]
    if obj["text_included"]:
        head.append("text")
    lines = ["# Sentence slots", "",
             "source: %s - %d sentences, %d chars (mean %.1f, median %.1f)"
             % (os.path.basename(obj["source"]), s["sentences"], s["chars_total"], s["chars_mean"], s["chars_median"]),
             "`#` counts from 1 (JSON `i` + 1). `share` is the sentence's share of all counted chars. "
             "`q` marks a question, `num` a sentence with digits. Fill in `role` by hand.", "",
             "| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for r in obj["slots"]:
        cells = [str(r["i"] + 1), t(r["start"]), t(r["end"]), "%.1f%%" % (r["share"] * 100), str(r["chars"]),
                 r["tone"], "Q" if r["is_question"] else "", "N" if r["has_number"] else "",
                 ", ".join("%s: %s" % (m["kind"], m["text"]) for m in r["markers"]), r["role"]]
        if obj["text_included"]:
            cells.append(r["text"].replace("|", "\\|"))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def cmd_slots(args):
    st = read_json(args.structure)
    row_keys = ("i", "chars", "tone", "is_question", "has_number")
    if not (isinstance(st, dict) and isinstance(st.get("sentences"), list) and isinstance(st.get("summary"), dict)
            and all(isinstance(x, dict) and all(k in x for k in row_keys) for x in st["sentences"])
            and (st.get("unmeasured") or all(k in st["summary"] for k in
                                             ("sentences", "chars_total", "chars_mean", "chars_median")))):
        C.die("%s is not a structure file. Make one first: script_kit.py structure <transcript-or-script> -o structure.json"
              % args.structure)
    obj = build_slots(st, args.structure, not args.no_text)
    md = slots_markdown(obj)
    if args.out:
        try:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(md)
        except OSError as e:
            C.die("cannot write %s: %s" % (args.out, e.strerror or e))
    if args.json:
        json.dump(obj, sys.stdout, ensure_ascii=False, indent=1)
        sys.stdout.write("\n")
    elif args.out:
        print("wrote %s (%d slots%s)" % (args.out, len(obj["slots"]), "" if obj["text_included"] else ", no text"))
    else:
        sys.stdout.write(md)


def add_slots_parser(sub):
    p = sub.add_parser("slots", help="per-sentence slot table (a template with an empty role column)")
    p.add_argument("structure", help="structure.json written by `structure -o`")
    p.add_argument("--no-text", action="store_true", help="leave the sentence text out (use this for reference transcripts)")
    p.add_argument("-o", "--out", help="write the Markdown table to this file")
    p.add_argument("--json", action="store_true", help="print the slots as JSON to stdout")
    p.set_defaults(func=cmd_slots)


PARSERS.append(add_slots_parser)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", metavar="command")
    sub.required = True
    for add in PARSERS:
        add(sub)
    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
