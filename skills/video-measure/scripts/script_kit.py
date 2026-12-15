#!/usr/bin/env python3
"""script_kit - measure a script: sentence structure, slot table, section boundaries, transcript.

Part of video-measure. Standard library only, unless the run line of a command says otherwise.

  python3 -I script_kit.py structure <transcript.json | script.txt | script.json> [--lang ko] [-o F] [--json]
  python3 -I script_kit.py slots     <structure.json> [--no-text] [-o F.md] [--json]
  python3 -I script_kit.py segments  <transcript.json | words.json> [--measure DIR_OR_JSON] [--min-seg 20] [--max K] [-o F] [--json]
  uv run -q --no-project --with faster-whisper python -I script_kit.py transcribe <audio|video> [...] -o OUT [--model small] [--lang auto]

Counting rules (the hand measurements this tool replaces used the same ones):
- chars     Korean: Hangul syllables only (U+AC00-U+D7A3). Spaces, punctuation, digits and Latin
            letters are not counted. Other languages: letters and digits.
- sentence  ends at . ? ! ... (also the full-width forms). In a .txt script a line break ends a
            sentence too. When a Korean text has almost no punctuation (fewer than one mark per
            25 words) a sentence also ends after a word with a sentence-final ending
            (-니다, -까요, -죠, -는데요, ...). A transcript with almost no punctuation (any language)
            also ends a sentence at every recogniser segment end, or, for a bare word list, at every
            pause of 0.5 s or more. Fragments with fewer than 2 counted chars are dropped.
- tone      Korean only, from the last Hangul syllables: hapsyo (-니다/-니까), haeyo (-요/-죠),
            hae (plain -다 and informal endings), other (the rest). A "-까요?" question is haeyo.
- number    the sentence contains a digit. Numbers spelled out in words are not detected.
- markers   a transition / caveat / conclusion / contrast phrase at the start of the sentence, and a
            caveat phrase opening the clause right after a word ending in -ㄴ데 (a syllable with the final
            consonant ㄴ, then 데: -는데 -은데 -인데 -한데 -운데 ...; not the nouns 가운데, 군데), -지만 or -으나
            (a comma may follow), marked "where": "clause" (Korean only). There the one-syllable 단 counts
            only as "단," (with its comma), since "단 하나" means "only". Limit: a noun + 만 (의지만) looks like
            -지만, so a caveat phrase after it is caught too; a comma standing apart ("싸지만 , 다만") is not.
Sentence index `i` counts from 0 everywhere in the JSON.
"""
import argparse
import collections
import json
import math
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
# Connective endings after which a caveat phrase opening the next clause also counts as the sentence's caveat:
# these, and -ㄴ데 (see is_connective).
KO_CONNECTIVE = ("지만", "으나")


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


def group_sentences(tokens, lang, hard_breaks=(), soft_breaks=(), soft_kind=None):
    """tokens: [{"word", ...}]. hard_breaks: token indexes after which a sentence must end. soft_breaks: token
    indexes after which a sentence ends only when the text has almost no punctuation (soft_kind names them:
    "segment" for recogniser segment ends, "pause" for long pauses between words).
    Returns (list of token lists, fallbacks used (empty when the punctuation was enough), fragments dropped)."""
    hard = set(hard_breaks)
    marks = sum(1 for t in tokens if ends_sentence(t["word"]))
    bare = marks < max(1, len(tokens) // 25)
    endings = bare and lang == "ko"
    soft = set(soft_breaks) if bare else set()
    fallbacks = (["endings"] if endings else []) + ([soft_kind or "soft"] if soft else [])
    out, cur = [], []
    for k, t in enumerate(tokens):
        cur.append(t)
        if ends_sentence(t["word"]) or k in hard or k in soft or (endings and ko_final(t["word"])):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    floor = 2 if lang == "ko" else 1
    kept = [s for s in out if count_chars("".join(t["word"] for t in s), lang) >= floor]
    return kept, fallbacks, len(out) - len(kept)


PAUSE_BREAK_S = 0.5     # a word list without segments: a pause this long ends a sentence when punctuation is missing


def soft_breaks(data, tokens):
    """Where a transcript without punctuation may end a sentence: after the last word of every recogniser segment
    but the last, or (a bare word list) before every pause of PAUSE_BREAK_S or more. Returns (indexes, kind)."""
    if isinstance(data, dict) and not isinstance(data.get("words"), list) and isinstance(data.get("segments"), list):
        seg_of = []                        # the segment of every word load_words keeps, in its order (a stable sort)
        for n, seg in enumerate(data["segments"]):
            for it in (seg.get("words") or []) if isinstance(seg, dict) else []:
                if isinstance(it, dict) and C._num(it["start"] if "start" in it else it.get("s")):
                    seg_of.append((float(it["start"] if "start" in it else it.get("s")), n))
        seg_of.sort(key=lambda x: x[0])
        if len(seg_of) == len(tokens):
            return [k for k in range(len(tokens) - 1) if seg_of[k][1] != seg_of[k + 1][1]], "segment"
        return [], None
    return [k for k in range(len(tokens) - 1) if tokens[k + 1]["start"] - tokens[k]["end"] >= PAUSE_BREAK_S], "pause"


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


def match_marker(text, kinds=None):
    """The marker phrase `text` starts with, as {"kind", "text"}, or None. kinds: only these kinds."""
    head = text.lstrip(OPENERS)
    for kind, phrase, whole in KO_MARKERS:
        if (kinds is None or kind in kinds) and head.startswith(phrase):
            nxt = head[len(phrase):len(phrase) + 1]
            if not whole or not HANGUL.match(nxt or " "):
                return {"kind": kind, "text": phrase}
    return None


def is_connective(word):
    """The word ends in -지만, -으나 or -ㄴ데 (a Hangul syllable whose final consonant is ㄴ, then 데), and is
    not the noun 가운데 or 군데. A trailing comma or closing quote is ignored. Limit: the adverb 한데 ("however")
    standing alone also reads as -ㄴ데."""
    w = word.rstrip(",，" + CLOSERS)
    if w.endswith(KO_CONNECTIVE):
        return True
    return (len(w) >= 2 and w[-1] == "데" and HANGUL.match(w[-2]) is not None
            and (ord(w[-2]) - 0xAC00) % 28 == 4 and not w.endswith(("가운데", "군데")))


def find_markers(text, lang):
    """The marker phrase the sentence starts with, then the first caveat phrase that opens the clause right
    after a word with a connective ending (is_connective), marked "where": "clause". At most one of each.
    There a one-syllable 단 counts only with its comma ("단,")."""
    if lang != "ko":
        return []
    first = match_marker(text)
    out = [first] if first else []
    words = text.split()
    for k in range(len(words) - 1):
        if is_connective(words[k]):
            rest = " ".join(words[k + 1:])
            m = match_marker(rest, ("caveat",))
            if m and m["text"] == "단" and not rest.lstrip(OPENERS).startswith(("단,", "단，")):
                m = None
            if m:
                out.append(dict(m, where="clause"))
                break
    return out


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
    src = {"kind": "text", "lang": None, "tokens": [], "hard": [], "soft": [], "soft_kind": None, "duration": None,
           "sections": None}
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
    src["soft"], src["soft_kind"] = soft_breaks(data, src["tokens"])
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
    groups, fallbacks, dropped = group_sentences(src["tokens"], lang, src["hard"], src["soft"], src["soft_kind"])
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
    if fallbacks:
        how = {"endings": "Korean sentence-final endings", "segment": "recogniser segment ends",
               "pause": "pauses of %.1f s or more" % PAUSE_BREAK_S}
        obj["warnings"].append("almost no sentence punctuation: sentences were also split at %s, so the sentence "
                               "count is approximate" % " and ".join(how.get(f, f) for f in fallbacks))
    if lang != "ko":
        obj["warnings"].append("tone and markers are measured for Korean only")
    for sec in obj.get("sections") or []:
        if sec["sentences"] is None:
            obj["warnings"].append("section %d has no sentence" % sec["i"])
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
    marks = ["%s@%d%s" % (m["kind"], x["i"], "(%s)" % m["where"] if m.get("where") else "")
             for x in obj["sentences"] for m in x["markers"]]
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
                 ", ".join("%s: %s%s" % (m["kind"], m["text"], " (%s)" % m["where"] if m.get("where") else "")
                           for m in r["markers"]), r["role"]]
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


# ---- segments: section boundary candidates for long formats -------------------------------------
SEG_WEIGHTS = {"pause": 0.45, "marker": 0.35, "cohesion": 0.20}   # sums to 1
SEG_CUT_BONUS = 0.15      # added when a cut lies near the boundary (only with --measure)
SEG_WINDOW = 4            # sentences on each side compared for the cohesion signal
SEG_PICK_MIN = 0.35       # a candidate scoring below this is listed but never picked
SEG_PICK_REL = 0.5        # ... and so is one scoring below this share of the best candidate
SEG_PAUSE_STD_MIN = 0.05  # seconds: pauses spread less than this carry no signal (a z score of noise)
SEG_TOP = 20              # how many candidates are listed
SEG_CUT_WINDOW = 1.0      # seconds: a cut this close to the boundary counts as "near"


def sentence_terms(text, lang):
    """Terms for the cohesion signal. Korean: character 2-grams inside each word (Hangul only),
    a one-syllable word is its own term. Other languages: lower-cased words."""
    terms = []
    for word in text.split():
        if lang == "ko":
            w = NOT_HANGUL.sub("", word)
            terms += [w[k:k + 2] for k in range(len(w) - 1)] or ([w] if w else [])
        else:
            w = re.sub(r"[\W_]", "", word).lower()
            if w:
                terms.append(w)
    return terms


def cohesion_series(term_lists, window):
    """Similarity (idf-weighted cosine) of the `window` sentences before and after every gap."""
    n = len(term_lists)
    df = collections.Counter(t for terms in term_lists for t in set(terms))
    idf = {t: math.log(n / d) for t, d in df.items()}

    def vec(a, b):
        v = collections.Counter()
        for terms in term_lists[max(a, 0):min(b, n)]:
            v.update(terms)
        return {t: c * idf[t] for t, c in v.items() if idf[t] > 0}

    sims = []
    for k in range(n - 1):
        left, right = vec(k + 1 - window, k + 1), vec(k + 1, k + 1 + window)
        dot = sum(w * right.get(t, 0.0) for t, w in left.items())
        na = math.sqrt(sum(w * w for w in left.values()))
        nb = math.sqrt(sum(w * w for w in right.values()))
        sims.append(dot / (na * nb) if na and nb else 0.0)
    return sims


def depth_scores(sims):
    """How far the similarity at each gap sits below the nearest peak on either side (TextTiling depth)."""
    out = []
    for k, s in enumerate(sims):
        lo = k
        while lo > 0 and sims[lo - 1] >= sims[lo]:
            lo -= 1
        hi = k
        while hi < len(sims) - 1 and sims[hi + 1] >= sims[hi]:
            hi += 1
        out.append((sims[lo] - s) + (sims[hi] - s))
    return out


def load_cut_times(path):
    """Cut times (seconds) from a `shorts_kit.py measure` folder or its measure.json."""
    if os.path.isdir(path):
        path = os.path.join(path, "measure.json")
    data = read_json(path)
    cuts = (data.get("scan") or {}).get("cuts") if isinstance(data, dict) else None
    if not isinstance(cuts, list):
        C.die("%s has no scan.cuts list (expected the measure.json written by `shorts_kit.py measure`)" % path)
    return sorted(float(c["t"]) for c in cuts if isinstance(c, dict) and isinstance(c.get("t"), (int, float)))


def boundary_candidates(sents, lang, cuts, prev_ends):
    """One candidate per gap between sentences, with its signals and a 0..1 score. prev_ends[k] is when the
    last word before sentence k+1 ends (a dropped fragment between the two sentences counts as speech).
    Returns (candidates, pause_std)."""
    n = len(sents)
    pauses = [max(0.0, sents[k + 1]["start"] - prev_ends[k]) for k in range(n - 1)]
    mean = sum(pauses) / len(pauses)
    std = math.sqrt(sum((p - mean) ** 2 for p in pauses) / len(pauses))
    depth = depth_scores(cohesion_series([sentence_terms(s["text"], lang) for s in sents], SEG_WINDOW))
    top = max(depth) if depth else 0.0
    out = []
    for k in range(n - 1):
        t = sents[k + 1]["start"]
        z = (pauses[k] - mean) / std if std >= SEG_PAUSE_STD_MIN else 0.0
        marker = next((m["text"] for m in sents[k + 1]["markers"] if m["kind"] == "transition"), None)
        near = None
        if cuts:
            d = min((c - t for c in cuts), key=abs)
            near = round(d, 3) if abs(d) <= SEG_CUT_WINDOW else None
        parts = {"pause": min(max(z, 0.0), 3.0) / 3.0, "marker": 1.0 if marker else 0.0,
                 "cohesion": depth[k] / top if top > 0 else 0.0}
        score = sum(SEG_WEIGHTS[s] * parts[s] for s in SEG_WEIGHTS) + (SEG_CUT_BONUS if near is not None else 0.0)
        out.append({"t": round(t, 3), "after_sentence": k, "score": round(min(score, 1.0), 3),
                    "signals": {"pause_s": round(pauses[k], 3), "pause_z": round(z, 2),
                                "cohesion_drop": round(depth[k], 3), "marker": marker, "cut_near": near}})
    return out, std


def pick_boundaries(cands, start, end, min_seg, max_k):
    """Best-first: take a candidate when it keeps every segment at least min_seg seconds long."""
    picked = []
    ranked = sorted(cands, key=lambda c: (-c["score"], c["t"]))
    floor = max(SEG_PICK_MIN, SEG_PICK_REL * ranked[0]["score"])
    for c in ranked:
        if c["score"] < floor or (max_k is not None and len(picked) >= max_k):
            break
        if all(abs(c["t"] - x) >= min_seg for x in [start, end] + [p["t"] for p in picked]):
            picked.append(c)
    return sorted(picked, key=lambda c: c["t"])


def segments_warnings(tokens, sents, lang, dropped):
    """Reasons the signals may be unreliable. Nothing here changes a number; it says what to doubt."""
    w = []
    back = sum(1 for a, b in zip(tokens, tokens[1:]) if b["start"] < a["end"] - 0.05 or a["end"] < a["start"])
    overlap = sum(1 for a, b in zip(sents, sents[1:]) if b["start"] < a["end"])
    if back or overlap:
        w.append("word times overlap or run backwards (%d word(s), %d sentence gap(s)): "
                 "those pauses count as 0, so the pause signal and the boundary times there are not trustworthy"
                 % (back, overlap))
    if dropped:
        w.append("dropped %d fragment(s) with fewer than 2 counted chars" % dropped)
    if lang == "ko":
        text = "".join(t["word"] for t in tokens)
        alnum = sum(1 for ch in text if ch.isalnum())
        if alnum and len(HANGUL.findall(text)) < 0.5 * alnum:
            w.append("lang is ko but under half of the characters are Hangul: the transcript may be in another language")
    else:
        w.append("transition markers are matched for Korean only (lang %s): the marker signal is always null" % lang)
    if len(sents) < 8:
        w.append("only %d sentences: the pause z score and the cohesion signal rest on very few gaps" % len(sents))
    return w


def build_segments(path, measure, min_seg, max_k):
    src = load_source(path)
    if src["kind"] != "transcript":
        C.die("segments needs word timings: give a transcript.json or words.json, not a script")
    lang = norm_lang(src["lang"])
    groups, _, dropped = group_sentences(src["tokens"], lang, src["hard"], src["soft"], src["soft_kind"])
    sents = [sentence_record(i, g, lang) for i, g in enumerate(groups)]
    cuts = load_cut_times(measure) if measure else None
    settings = {"min_seg": min_seg, "max": max_k, "window": SEG_WINDOW, "pick_min": SEG_PICK_MIN, "pick_rel": SEG_PICK_REL,
                "weights": SEG_WEIGHTS, "cut_bonus": SEG_CUT_BONUS, "cut_window": SEG_CUT_WINDOW,
                "cuts": len(cuts) if cuts is not None else None}
    warnings = segments_warnings(src["tokens"], sents, lang, dropped)
    if len(sents) < 2:
        why = ("no sentence with countable characters for lang %s (is the transcript in another language?)" % lang
               if not sents else "only one sentence: there is no gap between sentences to be a boundary")
        return {"measurer": C.measurer_stamp(), "source": {"file": path, "sentences": len(sents)}, "lang": lang,
                "settings": settings, "candidates": [], "boundaries": None, "segments": None,
                "unmeasured": why, "warnings": warnings, "needs_human_confirmation": True}
    index = {id(t): j for j, t in enumerate(src["tokens"])}
    prev_ends = [src["tokens"][index[id(g[0])] - 1]["end"] for g in groups[1:]]
    cands, pause_std = boundary_candidates(sents, lang, cuts, prev_ends)
    if pause_std < SEG_PAUSE_STD_MIN:
        warnings.append("pause signal unusable: pauses are uniform (std %.3f s); boundaries rest on markers, "
                        "word overlap and cuts only" % pause_std)
    picked = pick_boundaries(cands, sents[0]["start"], sents[-1]["end"], min_seg, max_k)
    edges = [-1] + [c["after_sentence"] for c in picked] + [len(sents) - 1]
    segs = []
    for i in range(len(edges) - 1):
        a, b = edges[i] + 1, edges[i + 1]
        hint = "chapter" if len(edges) == 2 else "intro" if i == 0 else "outro" if i == len(edges) - 2 else "chapter"
        segs.append({"i": i, "start": sents[a]["start"], "end": sents[b]["end"], "sentences": [a, b], "kind_hint": hint})
    return {"measurer": C.measurer_stamp(), "source": {"file": path, "sentences": len(sents)}, "lang": lang,
            "settings": settings,
            "candidates": sorted(cands, key=lambda c: (-c["score"], c["t"]))[:SEG_TOP],
            "boundaries": [c["t"] for c in picked], "segments": segs, "warnings": warnings,
            "needs_human_confirmation": True}


def segments_lines(obj):
    if obj.get("unmeasured"):
        return ["segments: not measured - " + obj["unmeasured"]] + ["warning: " + w for w in obj["warnings"]]
    picked = set(obj["boundaries"])
    lines = ["segments: %d boundaries picked from %d sentences (min segment %.0f s). Candidates, best first:"
             % (len(obj["boundaries"]), obj["source"]["sentences"], obj["settings"]["min_seg"]),
             "  pick      t  after  score  pause_s  pause_z  drop  marker  cut_near"]
    for c in obj["candidates"]:
        g = c["signals"]
        lines.append("  %4s %7.2f  %5d  %5.3f  %7.2f  %7.2f  %4.2f  %s  %s"
                     % ("*" if c["t"] in picked else "", c["t"], c["after_sentence"], c["score"], g["pause_s"],
                        g["pause_z"], g["cohesion_drop"], g["marker"] or "-",
                        "-" if g["cut_near"] is None else "%+.2f" % g["cut_near"]))
    for s in obj["segments"]:
        lines.append("segment %d %-7s %7.2f-%7.2f  sentences %d-%d"
                     % (s["i"], s["kind_hint"], s["start"], s["end"], s["sentences"][0], s["sentences"][1]))
    lines += ["warning: " + w for w in obj["warnings"]]
    lines.append("These are candidates. A person confirms the boundaries (needs_human_confirmation).")
    return lines


def cmd_segments(args):
    if not (math.isfinite(args.min_seg) and args.min_seg > 0):
        C.die("--min-seg must be positive")
    if args.max is not None and args.max < 0:
        C.die("--max must be 0 or more")
    obj = build_segments(args.source, args.measure, args.min_seg, args.max)
    C.emit(obj, args, segments_lines(obj))


def add_segments_parser(sub):
    p = sub.add_parser("segments", help="section boundary candidates (intro / chapters / outro) of a long format")
    p.add_argument("source", help="transcript.json (from transcribe) or a words.json with word timings")
    p.add_argument("--measure", help="`shorts_kit.py measure` folder or measure.json: cuts near a boundary add to its score")
    p.add_argument("--min-seg", type=float, default=20.0, help="shortest segment allowed, in seconds (default 20)")
    p.add_argument("--max", type=int, help="pick at most K boundaries (default: every candidate above the pick score)")
    C.add_output_args(p)
    p.set_defaults(func=cmd_segments)


PARSERS.append(add_segments_parser)


# ---- transcribe: faster-whisper with word timings (the only command that needs a package) -------
NO_SPACE_LANGS = ("zh", "ja", "th", "lo", "my", "yue")      # the same set faster-whisper does not space


def merge_word_tokens(tokens, lang, skipped=None):
    """tokens: [(text, start, end)] as the recogniser gives them (a leading space starts a new word).
    A piece without a leading space is glued to the word before it, except in languages written without spaces.
    A piece with a missing time is left out; each one adds an item to the `skipped` list when it is given."""
    words = []
    for text, start, end in tokens:
        if start is None or end is None:
            if skipped is not None:
                skipped.append(text)
            continue
        if words and not text.startswith(" ") and lang not in NO_SPACE_LANGS:
            words[-1]["word"] += text.strip()
            words[-1]["end"] = max(words[-1]["end"], round(float(end), 3))
        elif text.strip():
            words.append({"word": text.strip(), "start": round(float(start), 3), "end": round(float(end), 3)})
    return words


def build_transcript(file, language, lang_prob, duration, model, raw_segments, warnings=None, unmeasured=None):
    """raw_segments: [(start, end, text, [(word_text, start, end)])] -> one transcript object.
    `warnings` and `unmeasured` (a reason) are added only when there is something to say."""
    lang = norm_lang(language)
    skipped = []
    obj = {"measurer": C.measurer_stamp(), "file": file, "language": language,
           "lang_prob": None if lang_prob is None else round(float(lang_prob), 3),
           "duration": round(float(duration), 3), "model": model,
           "segments": [{"start": round(float(s), 3), "end": round(float(e), 3), "text": text.strip(),
                         "words": merge_word_tokens(toks, lang, skipped)} for s, e, text, toks in raw_segments]}
    warnings = list(warnings or [])
    if skipped:
        warnings.append("%d word piece(s) had no time from the recogniser and were left out of the word list"
                        % len(skipped))
    if unmeasured:
        obj["unmeasured"] = unmeasured
    if warnings:
        obj["warnings"] = warnings
    return obj


SILENCE_PEAK = 0.001            # about -60 dBFS: below this there is nothing to recognise
LOUD_FRAME = 10 ** (-50 / 20)   # a 20 ms frame with an RMS above -50 dBFS counts as sound,
LOUD_UNDER_PEAK = 10 ** (-30 / 20)  # or above 30 dB under the peak when that is lower (a quiet recording),
ABOVE_FLOOR = 10 ** (10 / 20)   # but then also 10 dB above the floor of the frame RMS: steady hiss or room noise
FLOOR_PCT = 20                  # stays within a dB or two of that floor (its 20th percentile), speech stands far above
MIN_SOUND_S = 0.3               # less sound than this in total is silence (a lone click is not speech)
NO_SPEECH_P, REPEAT_RATIO, LOW_LANG_P = 0.6, 2.4, 0.5


def silence_reason(samples):
    """Why these 16 kHz samples are silent, or None when there is sound worth recognising."""
    n = len(samples)
    peak = float(abs(samples).max()) if n else 0.0
    if peak < SILENCE_PEAK:
        return "the sound is silent (peak under -60 dBFS): there is nothing to recognise"
    frame = 320
    k = n // frame
    bar = min(LOUD_FRAME, peak * LOUD_UNDER_PEAK)
    if k:
        rms = (samples[:k * frame].reshape(k, frame) ** 2).mean(axis=1) ** 0.5
        floor = sorted(rms.tolist())[k * FLOOR_PCT // 100]
        bar = min(LOUD_FRAME, max(peak * LOUD_UNDER_PEAK, floor * ABOVE_FLOOR))
        loud = float((rms > bar).sum()) * frame / 16000.0
    else:
        loud = 0.0
    if loud < MIN_SOUND_S:
        return ("the sound is silent apart from %.2f s of sound above %.0f dBFS (under %.1f s): "
                "there is nothing to recognise" % (loud, 20 * math.log10(bar), MIN_SOUND_S))
    return None


def recognition_warnings(auto_lang, lang_prob, seg_stats):
    """Reasons to doubt the text. Recognisers invent words on music, noise and other languages.
    seg_stats: [(start, end, no_speech_prob, compression_ratio)] per segment (None = not given)."""
    w = []
    if auto_lang and lang_prob is not None and lang_prob < LOW_LANG_P:
        w.append("language detection is unsure (p=%.2f): the text may be invented or in another language; "
                 "pass --lang to force one" % lang_prob)
    bad = [st for st, _, n, _ in seg_stats if n is not None and n > NO_SPEECH_P]
    if bad:
        shown = ", ".join("%.1f s" % t for t in bad[:5]) + (", ..." if len(bad) > 5 else "")
        w.append("%d of %d segment(s) look like non-speech (no_speech_prob over %.1f; music or noise) but still have "
                 "words, at %s: do not trust that text" % (len(bad), len(seg_stats), NO_SPEECH_P, shown))
    loops = sum(1 for _, _, _, c in seg_stats if c is not None and c > REPEAT_RATIO)
    if loops:
        w.append("%d segment(s) are highly repetitive, a sign of a recogniser loop rather than speech" % loops)
    return w


def write_atomic(path, obj):
    """Write the JSON next to the target, then move it into place, so a stop never leaves half a file."""
    tmp = "%s.tmp-%d" % (path, os.getpid())
    try:
        C.write_json(tmp, obj)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def decode_16k(path):
    """16 kHz mono float32 samples (-1..1) of the first audio stream. Works for sound files and for videos."""
    np = C.need_package("numpy")             # installed together with faster-whisper
    return np.frombuffer(C.read_audio_bytes(path, sr=16000), dtype="<i2").astype(np.float32) / 32768.0


def transcript_path(out, src, folder):
    if not folder:
        return out
    return os.path.join(out, os.path.splitext(os.path.basename(src))[0] + ".transcript.json")


def cmd_transcribe(args):
    for src in args.inputs:
        if not os.path.isfile(src):
            C.die("no such file: " + src)
    many = len(args.inputs) > 1
    if many and os.path.isfile(args.out):
        C.die("-o must be a folder when there is more than one input (it gets <stem>.transcript.json files)")
    folder = many or os.path.isdir(args.out)
    targets = [transcript_path(args.out, src, folder) for src in args.inputs]
    real_in = {os.path.realpath(src) for src in args.inputs}
    if any(os.path.realpath(t) in real_in for t in targets):
        C.die("the output would overwrite an input file: " + next(t for t in targets if os.path.realpath(t) in real_in))
    if len(set(targets)) != len(targets):
        C.die("two inputs share a file name, so their transcripts would overwrite each other: run them one at a time")
    fw = C.need_package("faster_whisper", "faster-whisper")     # missing: says the uv command, exit 2
    if args.lang != "auto":
        codes = getattr(sys.modules.get("faster_whisper.tokenizer") or C.need_package("faster_whisper.tokenizer"),
                        "_LANGUAGE_CODES", None)
        if codes and args.lang not in codes:
            C.die("unknown --lang %r. Use a language code such as ko (Korean), en, ja, zh, or auto to detect "
                  "(%d codes are known, e.g. %s)" % (args.lang, len(codes), ", ".join(list(codes)[:8])))
    print("loading model %r (downloaded on first use)" % args.model, file=sys.stderr)
    try:
        model = fw.WhisperModel(args.model, device="cpu", compute_type="int8", cpu_threads=4)
    except Exception as e:
        C.die("could not load model %r (%s: %s). It is downloaded on first use, so run once with network access; "
              "offline runs need the model already in the Hugging Face cache" % (args.model, type(e).__name__, e))
    for src, dst in zip(args.inputs, targets):
        samples = decode_16k(src)
        why = silence_reason(samples)
        if why:
            obj = build_transcript(src, None, None, len(samples) / 16000.0, args.model, [], unmeasured=why)
            write_atomic(dst, obj)
            print("%s: unmeasured, %s -> %s" % (os.path.basename(src), obj["unmeasured"], dst))
            continue
        segs, info = model.transcribe(samples, language=None if args.lang == "auto" else args.lang,
                                      vad_filter=False, beam_size=5, word_timestamps=True)
        segs = list(segs)
        raw = [(s.start, s.end, s.text, [(w.word, w.start, w.end) for w in (s.words or [])]) for s in segs]
        stats = [(s.start, s.end, getattr(s, "no_speech_prob", None), getattr(s, "compression_ratio", None))
                 for s in segs]
        warns = recognition_warnings(args.lang == "auto", info.language_probability, stats)
        obj = build_transcript(src, info.language, info.language_probability, info.duration, args.model, raw, warns)
        write_atomic(dst, obj)
        print("%s: language %s (p=%.2f), %.1f s, %d segments, %d words -> %s"
              % (os.path.basename(src), obj["language"], obj["lang_prob"], obj["duration"], len(obj["segments"]),
                 sum(len(s["words"]) for s in obj["segments"]), dst))
        for w in warns:
            print("  warning: " + w, file=sys.stderr)


def add_transcribe_parser(sub):
    p = sub.add_parser("transcribe", help="speech to text with word timings (needs faster-whisper)")
    p.add_argument("inputs", nargs="+", metavar="audio-or-video", help="sound or video files")
    p.add_argument("-o", "--out", required=True,
                   help="transcript .json for one input; a folder for several (<stem>.transcript.json each)")
    p.add_argument("--model", default="small", help="faster-whisper model name (default small)")
    p.add_argument("--lang", default="auto", help="language code such as ko or en (default auto: detect)")
    p.set_defaults(func=cmd_transcribe)


PARSERS.append(add_transcribe_parser)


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
