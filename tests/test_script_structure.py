"""script_kit.py structure / slots: sentences, counting rules, slot table (plan Task 14)."""
import json
import os
import unittest

from tests import helpers as H

FIX = os.path.join(H.SKILL, "evals", "fixtures")
SHORT = os.path.join(FIX, "manhole_short.ko.txt")
LONG = os.path.join(FIX, "manhole_long.ko.json")


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


class StructureTest(unittest.TestCase):
    def test_short_script_follows_the_format_rules(self):
        d = H.run_json("script_kit.py", "structure", SHORT)
        s = d["summary"]
        self.assertEqual(d["measurer"]["name"], "video-measure")
        self.assertEqual(d["source"]["kind"], "text")
        self.assertEqual(d["lang"], "ko")
        self.assertEqual(s["sentences"], 10)
        self.assertTrue(8 <= s["sentences"] <= 11)
        self.assertEqual(s["chars_total"], 408)
        self.assertEqual(s["chars_mean"], 40.8)
        self.assertEqual(s["chars_median"], 42.5)
        self.assertEqual(s["tone_share"], {"hapsyo": 0.9, "haeyo": 0.1, "hae": 0.0, "other": 0.0})
        self.assertEqual(s["question_positions"], [2])
        self.assertEqual(s["number_sentences"], 0)
        self.assertEqual(s["number_positions"], [])
        self.assertIsNone(s["duration_s"])
        self.assertIsNone(s["chars_per_s"])
        self.assertEqual([x["i"] for x in d["sentences"]], list(range(10)))
        self.assertEqual(d["sentences"][2]["tone"], "haeyo")          # the "-까요?" question
        self.assertTrue(d["sentences"][2]["is_question"])
        self.assertTrue(all(x["start"] is None and x["end"] is None for x in d["sentences"]))
        caveats = [x["i"] for x in d["sentences"] if any(m["kind"] == "caveat" for m in x["markers"])]
        self.assertEqual(caveats, [8])                                # exactly one caveat sentence
        self.assertEqual(d["sentences"][8]["markers"], [{"kind": "caveat", "text": "다만"}])
        self.assertEqual(d["sentences"][9]["markers"], [{"kind": "conclusion", "text": "정리하면"}])
        self.assertEqual(d["warnings"], [])

    def test_long_script_keeps_its_sections(self):
        d = H.run_json("script_kit.py", "structure", LONG)
        self.assertEqual(d["source"]["kind"], "script-json")
        self.assertEqual(d["summary"]["sentences"], 42)
        self.assertEqual(d["summary"]["chars_total"], 1298)
        self.assertGreaterEqual(d["summary"]["chars_total"], 1150)     # more than three minutes when read aloud
        self.assertEqual([s["kind"] for s in d["sections"]], ["intro", "chapter", "chapter", "chapter", "outro"])
        self.assertEqual([s["sentences"] for s in d["sections"]], [[0, 6], [7, 16], [17, 25], [26, 35], [36, 41]])
        firsts = [s["sentences"][0] for s in d["sections"][1:]]
        for i in firsts:                                               # every section after the intro opens with a transition
            self.assertEqual([m["kind"] for m in d["sentences"][i]["markers"]], ["transition"], i)

    def test_transcript_gets_times_and_rate(self):
        t = H.tmp(self)
        words = [("둥근", 1.0, 1.4), ("뚜껑은", 1.4, 2.0), ("빠지지", 2.0, 2.6), ("않습니다.", 2.6, 3.4),
                 ("왜", 4.0, 4.2), ("그럴까요?", 4.2, 5.0)]
        seg = {"start": 1.0, "end": 5.0, "text": " ".join(w for w, _, _ in words),
               "words": [{"word": w, "start": a, "end": b} for w, a, b in words]}
        tr = os.path.join(t, "a.transcript.json")
        write(tr, json.dumps({"language": "ko", "duration": 8.5, "segments": [seg]}, ensure_ascii=False))
        d = H.run_json("script_kit.py", "structure", tr)
        self.assertEqual(d["source"]["kind"], "transcript")
        self.assertEqual([(x["start"], x["end"]) for x in d["sentences"]], [(1.0, 3.4), (4.0, 5.0)])
        self.assertEqual(d["summary"]["chars_total"], 17)
        self.assertEqual(d["summary"]["duration_s"], 8.5)
        self.assertEqual(d["summary"]["duration_basis"], "file")
        self.assertEqual(d["summary"]["chars_per_s"], 2.0)
        self.assertEqual(d["summary"]["question_positions"], [1])
        wl = os.path.join(t, "words.json")                             # a bare word list has no file duration
        write(wl, json.dumps(seg["words"], ensure_ascii=False))
        d2 = H.run_json("script_kit.py", "structure", wl)
        self.assertEqual(d2["summary"]["duration_basis"], "speech-span")
        self.assertEqual(d2["summary"]["duration_s"], 4.0)
        self.assertEqual(d2["summary"]["chars_per_s"], 4.25)

    def test_counting_rules(self):
        t = H.tmp(self)
        p = write(os.path.join(t, "s.txt"),
                  "값은 3.5배, 곧 350퍼센트입니다.\n정말 그래요.\n이것은 원이다.\n둥근 뚜껑의 비밀\nABC 123 가나다\n단단한 쇠입니다.\n")
        d = H.run_json("script_kit.py", "structure", p)
        x = d["sentences"]
        self.assertEqual(len(x), 6)                                    # "3.5" does not end a sentence
        self.assertEqual([s["has_number"] for s in x], [True, False, False, False, True, False])
        self.assertEqual([s["tone"] for s in x], ["hapsyo", "haeyo", "hae", "other", "hae", "hapsyo"])
        self.assertEqual(x[0]["chars"], 10)                            # Hangul only: 값은 배 곧 퍼센트입니다
        self.assertEqual(x[4]["chars"], 3)                             # 가나다
        self.assertEqual(x[5]["markers"], [])                          # "단단한" is not the caveat word "단"
        self.assertEqual(d["summary"]["number_sentences"], 2)
        self.assertEqual(d["summary"]["number_positions"], [0, 4])

    def test_empty_section_is_warned(self):
        t = H.tmp(self)
        p = write(os.path.join(t, "s.json"), json.dumps({"lang": "ko", "sections": [
            {"kind": "intro", "title": "a", "sentences": ["뚜껑은 왜 둥글까요?", "폭이 어디서나 같기 때문입니다."]},
            {"kind": "chapter", "title": "b", "sentences": []},
            {"kind": "outro", "title": "c", "sentences": ["그래서 둥급니다."]}]}, ensure_ascii=False))
        d = H.run_json("script_kit.py", "structure", p)
        self.assertEqual([x["sentences"] for x in d["sections"]], [[0, 1], None, [2, 2]])
        self.assertIn("section 1 has no sentence", d["warnings"])

    def test_unpunctuated_korean_splits_at_endings(self):
        t = H.tmp(self)
        p = write(os.path.join(t, "s.txt"), "뚜껑은 둥급니다 그 까닭은 무엇일까요 폭이 어디서나 같기 때문입니다")
        d = H.run_json("script_kit.py", "structure", p)
        self.assertEqual(d["summary"]["sentences"], 3)
        self.assertEqual(d["summary"]["question_positions"], [1])
        self.assertTrue(any("punctuation" in w for w in d["warnings"]))

    def _transcript(self, segs, name="t.transcript.json"):
        """segs: [[(word, start, end), ...], ...] -> a transcript file with one segment per inner list."""
        path = os.path.join(H.tmp(self), name)
        body = [{"start": ws[0][1], "end": ws[-1][2], "text": " ".join(w for w, _, _ in ws),
                 "words": [{"word": w, "start": a, "end": b} for w, a, b in ws]} for ws in segs]
        return write(path, json.dumps({"language": "ko", "duration": 12.0, "segments": body}, ensure_ascii=False))

    def test_unpunctuated_transcript_splits_at_segment_ends(self):
        # plain -다 endings are not in the ending list, and the words touch (no pause): only the segments tell
        tr = self._transcript([[("길이", 0.0, 0.5), ("막힌다", 0.5, 1.2)],
                               [("오후에", 1.2, 1.8), ("겨우", 1.8, 2.2), ("풀렸다", 2.2, 3.0)],
                               [("모두", 3.0, 3.4), ("다시", 3.4, 3.8), ("달렸다", 3.8, 4.6)]])
        d = H.run_json("script_kit.py", "structure", tr)
        self.assertEqual(d["summary"]["sentences"], 3)
        self.assertEqual([(x["start"], x["end"]) for x in d["sentences"]], [(0.0, 1.2), (1.2, 3.0), (3.0, 4.6)])
        self.assertEqual([x["chars"] for x in d["sentences"]], [5, 8, 7])
        self.assertTrue(any("punctuation" in w and "segment" in w for w in d["warnings"]), d["warnings"])

    def test_punctuated_transcript_ignores_segment_ends(self):
        tr = self._transcript([[("뚜껑은", 0.0, 0.5), ("둥글다.", 0.5, 1.0), ("그래서", 1.2, 1.6)],
                               [("빠지지", 1.6, 2.0), ("않는다.", 2.0, 2.6)]])
        d = H.run_json("script_kit.py", "structure", tr)
        self.assertEqual([x["text"] for x in d["sentences"]], ["뚜껑은 둥글다.", "그래서 빠지지 않는다."])
        self.assertFalse(any("segment" in w for w in d["warnings"]), d["warnings"])

    def test_unpunctuated_word_list_splits_at_long_pauses(self):
        t = H.tmp(self)
        words = [("길이", 0.0, 0.4), ("막힌다", 0.45, 1.0), ("오후에", 1.7, 2.1), ("겨우", 2.2, 2.5),
                 ("풀렸다", 2.6, 3.0), ("모두", 3.8, 4.1), ("달렸다", 4.2, 4.8)]
        wl = write(os.path.join(t, "words.json"),
                   json.dumps([{"word": w, "start": a, "end": b} for w, a, b in words], ensure_ascii=False))
        d = H.run_json("script_kit.py", "structure", wl)
        self.assertEqual([x["text"] for x in d["sentences"]], ["길이 막힌다", "오후에 겨우 풀렸다", "모두 달렸다"])
        self.assertTrue(any("punctuation" in w and "pause" in w for w in d["warnings"]), d["warnings"])

    def test_other_language_counts_letters_and_digits(self):
        t = H.tmp(self)
        p = write(os.path.join(t, "s.txt"), "Why are manhole covers round? A circle has 1 width.")
        d = H.run_json("script_kit.py", "structure", p, "--lang", "en")
        self.assertEqual([s["chars"] for s in d["sentences"]], [24, 16])
        self.assertEqual([s["is_question"] for s in d["sentences"]], [True, False])
        self.assertEqual([s["tone"] for s in d["sentences"]], ["other", "other"])
        self.assertEqual(d["summary"]["number_sentences"], 1)
        self.assertEqual(d["summary"]["number_positions"], [1])

    def test_out_file_and_errors(self):
        t = H.tmp(self)
        out = os.path.join(t, "st.json")
        self.assertIn("10 sentences", H.run_script("script_kit.py", "structure", SHORT).stdout)
        H.run_script("script_kit.py", "structure", SHORT, "-o", out)
        self.assertEqual(H.read_json(out)["summary"]["sentences"], 10)
        bad = H.run_script("script_kit.py", "structure", os.path.join(t, "nope.txt"), ok=False)
        self.assertEqual(bad.returncode, 2)
        self.assertTrue(bad.stderr.startswith("error: no such file"), bad.stderr)
        self.assertFalse(os.path.exists(os.path.join(H.SCRIPTS, "__pycache__")))


class SlotsTest(unittest.TestCase):
    def setUp(self):
        self.t = H.tmp(self)
        self.st = os.path.join(self.t, "structure.json")
        H.run_script("script_kit.py", "structure", SHORT, "-o", self.st)

    def test_json_rows_have_an_empty_role(self):
        d = H.run_json("script_kit.py", "slots", self.st)
        self.assertEqual(d["measurer"]["name"], "video-measure")
        self.assertTrue(d["text_included"])
        self.assertEqual(len(d["slots"]), 10)
        for k in ("i", "start", "end", "share", "chars", "tone", "is_question", "has_number", "markers", "role", "text"):
            self.assertIn(k, d["slots"][0])
        self.assertTrue(all(r["role"] == "" for r in d["slots"]))
        self.assertAlmostEqual(sum(r["share"] for r in d["slots"]), 1.0, delta=0.001)
        self.assertEqual(d["slots"][2]["share"], round(25 / 408, 4))
        self.assertEqual(d["summary"]["sentences"], 10)

    def test_no_text_leaves_every_sentence_out(self):
        d = H.run_json("script_kit.py", "slots", self.st, "--no-text")
        self.assertFalse(d["text_included"])
        self.assertTrue(all("text" not in r for r in d["slots"]))
        md = H.run_script("script_kit.py", "slots", self.st, "--no-text").stdout
        self.assertNotIn("맨홀", md)
        self.assertNotIn("| text |", md)
        self.assertIn("| role |", md)

    def test_markdown_table(self):
        out = os.path.join(self.t, "slots.md")
        p = H.run_script("script_kit.py", "slots", self.st, "-o", out)
        self.assertIn("10 slots", p.stdout)
        with open(out, encoding="utf-8") as f:
            lines = f.read().splitlines()
        rows = [ln for ln in lines if ln.startswith("| ") and not ln.startswith("| #")]
        self.assertEqual(len(rows), 10)
        self.assertTrue(rows[0].startswith("| 1 | - | - | 9.8% | 40 | hapsyo |"), rows[0])
        self.assertIn("| Q |", rows[2])
        self.assertIn("caveat: 다만", rows[8])
        self.assertIn("맨홀", rows[0])

    def test_rejects_a_file_that_is_not_a_structure(self):
        p = H.run_script("script_kit.py", "slots", LONG, ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("is not a structure file", p.stderr)


class UnmeasurableInputTest(unittest.TestCase):
    def test_empty_script_is_unmeasured_not_zero(self):
        t = H.tmp(self)
        p = write(os.path.join(t, "e.txt"), "\n  \n")
        d = H.run_json("script_kit.py", "structure", p)
        self.assertIn("empty", d["unmeasured"])
        self.assertEqual(d["sentences"], [])
        self.assertEqual(d["summary"]["sentences"], 0)
        self.assertIsNone(d["summary"]["chars_total"])
        self.assertIsNone(d["summary"]["chars_mean"])
        self.assertIn("not measured", H.run_script("script_kit.py", "structure", p).stdout)
        st = os.path.join(t, "st.json")
        H.run_script("script_kit.py", "structure", p, "-o", st)
        s = H.run_json("script_kit.py", "slots", st)
        self.assertEqual(s["slots"], [])
        self.assertIn("empty", s["unmeasured"])
        self.assertIn("not measured", H.run_script("script_kit.py", "slots", st).stdout)

    def test_non_korean_text_read_as_korean_is_unmeasured(self):
        t = H.tmp(self)
        p = write(os.path.join(t, "en.txt"), "Why are manhole covers round? A circle has one width.")
        d = H.run_json("script_kit.py", "structure", p)
        self.assertIn("Hangul", d["unmeasured"])
        self.assertIsNone(d["summary"]["chars_per_s"])

    def test_single_sentence_warns(self):
        t = H.tmp(self)
        p = write(os.path.join(t, "one.txt"), "둥근 뚜껑은 빠지지 않습니다.\n")
        d = H.run_json("script_kit.py", "structure", p)
        self.assertEqual(d["summary"]["sentences"], 1)
        self.assertTrue(any("only one sentence" in w for w in d["warnings"]), d["warnings"])
        self.assertNotIn("unmeasured", d)

    def test_broken_json_is_a_clean_error(self):
        t = H.tmp(self)
        p = write(os.path.join(t, "bad.json"), "{not json")
        r = H.run_script("script_kit.py", "structure", p, ok=False)
        self.assertEqual(r.returncode, 2)
        self.assertTrue(r.stderr.startswith("error: "), r.stderr)
        self.assertNotIn("Traceback", r.stderr)


def write_bytes(path, data):
    with open(path, "wb") as f:
        f.write(data)
    return path


class ReadingRobustnessTest(unittest.TestCase):
    def test_cp949_text_is_a_clean_error(self):
        t = H.tmp(self)
        p = write_bytes(os.path.join(t, "k.txt"), "둥근 뚜껑은 빠지지 않습니다.\n".encode("cp949"))
        r = H.run_script("script_kit.py", "structure", p, ok=False)
        self.assertEqual(r.returncode, 2)
        self.assertTrue(r.stderr.startswith("error: "), r.stderr)
        self.assertIn("UTF-8", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_directory_is_a_clean_error(self):
        t = H.tmp(self)
        r = H.run_script("script_kit.py", "structure", t, ok=False)
        self.assertEqual(r.returncode, 2)
        self.assertNotIn("Traceback", r.stderr)

    def test_bom_is_ignored_in_text_and_json(self):
        t = H.tmp(self)
        p = write_bytes(os.path.join(t, "b.txt"), b"\xef\xbb\xbf" + "다만 둥근 뚜껑은 빠지지 않습니다.\n".encode("utf-8"))
        d = H.run_json("script_kit.py", "structure", p)
        self.assertEqual(d["sentences"][0]["markers"], [{"kind": "caveat", "text": "다만"}])
        j = write_bytes(os.path.join(t, "b.json"), b"\xef\xbb\xbf" + json.dumps(
            {"lang": "ko", "sections": [{"kind": "intro", "title": "t", "sentences": ["먼저 살펴보겠습니다."]}]},
            ensure_ascii=False).encode("utf-8"))
        d = H.run_json("script_kit.py", "structure", j)
        self.assertEqual(d["summary"]["sentences"], 1)

    def test_decomposed_hangul_counts_like_composed(self):
        import unicodedata
        t = H.tmp(self)
        text = "둥근 뚜껑은 빠지지 않습니다.\n정말 그럴까요?\n"
        a = H.run_json("script_kit.py", "structure", write(os.path.join(t, "c.txt"), text))
        b = H.run_json("script_kit.py", "structure", write(os.path.join(t, "d.txt"), unicodedata.normalize("NFD", text)))
        self.assertEqual(a["summary"], b["summary"])
        self.assertEqual(b["summary"]["sentences"], 2)
        mixed = unicodedata.normalize("NFD", "둥근 뚜껑은 빠지지 않습니다.\n") + "정말 그럴까요?\n"
        m = H.run_json("script_kit.py", "structure", write(os.path.join(t, "m.txt"), mixed))
        self.assertEqual(m["summary"]["sentences"], 2)
        self.assertEqual(m["summary"]["chars_total"], a["summary"]["chars_total"])


class SentenceRulesTest(unittest.TestCase):
    def run_text(self, text, *extra):
        t = H.tmp(self)
        return H.run_json("script_kit.py", "structure", write(os.path.join(t, "s.txt"), text), *extra)

    def test_interrobang_is_a_question(self):
        d = self.run_text("정말 그럴까?!\n그래요!?\n맞습니다!\n")
        self.assertEqual(d["summary"]["question_positions"], [0, 1])

    def test_glued_sentences_split_after_a_mark_before_hangul(self):
        d = self.run_text("뚜껑은 둥급니다.그래서 안 빠집니다.왜일까요?폭이 같습니다!끝")
        self.assertEqual([s["text"] for s in d["sentences"]],
                         ["뚜껑은 둥급니다.", "그래서 안 빠집니다.", "왜일까요?", "폭이 같습니다!"])

    def test_digits_and_latin_after_a_dot_do_not_split(self):
        d = self.run_text("값은 3.5배입니다. 미국은 U.S.A 라고 쓰고 naver.com 에서 봅니다.\n")
        self.assertEqual(d["summary"]["sentences"], 2)

    def test_dropped_fragments_are_reported(self):
        d = self.run_text("둥근 뚜껑은 빠지지 않습니다.\n네.\n둥글어서 편합니다.\n")
        self.assertEqual(d["summary"]["sentences"], 2)
        self.assertTrue(any("dropped 1 fragment" in w for w in d["warnings"]), d["warnings"])


class SlotsRobustnessTest(unittest.TestCase):
    def test_text_script_slots_warn_about_missing_times(self):
        t = H.tmp(self)
        st = os.path.join(t, "st.json")
        H.run_script("script_kit.py", "structure", SHORT, "-o", st)
        d = H.run_json("script_kit.py", "slots", st)
        self.assertTrue(any("no sentence times" in w for w in d["warnings"]), d["warnings"])

    def test_incomplete_structure_is_a_clean_error(self):
        t = H.tmp(self)
        st = write(os.path.join(t, "st.json"),
                   json.dumps({"sentences": [{"i": 0}], "summary": {"sentences": 1}}))
        r = H.run_script("script_kit.py", "slots", st, ok=False)
        self.assertEqual(r.returncode, 2)
        self.assertIn("is not a structure file", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_unwritable_out_path_is_a_clean_error(self):
        t = H.tmp(self)
        st = os.path.join(t, "st.json")
        H.run_script("script_kit.py", "structure", SHORT, "-o", st)
        for cmd, src in (("slots", st), ("structure", SHORT)):
            r = H.run_script("script_kit.py", cmd, src, "-o", t, ok=False)     # a directory
            self.assertEqual(r.returncode, 2, cmd)
            self.assertTrue(r.stderr.startswith("error: "), r.stderr)
            self.assertNotIn("Traceback", r.stderr)


class ClauseCaveatTest(unittest.TestCase):
    """A caveat word that opens the clause after a connective ending (-ㄴ데 such as -는데 -은데 -한데 -운데, but not
    the noun 가운데; -지만; -으나) is the sentence's caveat too, marked "where": "clause". Other kinds stay at the
    start of the sentence only."""

    def markers(self, *lines):
        p = write(os.path.join(H.tmp(self), "c.txt"), "\n".join(lines) + "\n")
        return [x["markers"] for x in H.run_json("script_kit.py", "structure", p)["sentences"]]

    def test_caveat_after_a_connective_ending_is_caught(self):
        got = self.markers("뚜껑은 많이 쓰이는데 문제는 비가 오면 미끄럽다는 점입니다.",
                           "길은 넓지만, 다만 밤에는 어둡습니다.",
                           "이 길은 지름길인데 물론 아는 사람만 씁니다.",
                           "구멍은 작으나 그렇다고 막히지는 않습니다.",
                           "바닥은 좋은데 문제는 벽입니다.")
        self.assertEqual(got, [[{"kind": "caveat", "text": "문제는", "where": "clause"}],
                               [{"kind": "caveat", "text": "다만", "where": "clause"}],
                               [{"kind": "caveat", "text": "물론", "where": "clause"}],
                               [{"kind": "caveat", "text": "그렇다고", "where": "clause"}],
                               [{"kind": "caveat", "text": "문제는", "where": "clause"}]])

    def test_start_marker_stays_first_and_unmarked(self):
        got = self.markers("먼저 뚜껑은 많이 쓰이는데 문제는 비가 오면 미끄럽다는 점입니다.",
                           "다만 길은 넓지만 다만 밤에는 어둡습니다.")
        self.assertEqual(got, [[{"kind": "transition", "text": "먼저"},
                                {"kind": "caveat", "text": "문제는", "where": "clause"}],
                               [{"kind": "caveat", "text": "다만"}, {"kind": "caveat", "text": "다만", "where": "clause"}]])

    def test_nothing_else_is_caught(self):
        got = self.markers("뚜껑은 많이 쓰이는데 사람들은 쉽게 엽니다.",             # no caveat word after the ending
                           "겉은 무른 편인데 단단한 심이 들어 있습니다.",           # "단" only as part of "단단한"
                           "뚜껑은 많이 쓰이는데 문제없이 열립니다.",               # "문제는" is not "문제없이"
                           "아주 작은 문제는 금방 풀립니다.",                  # "작은" is not a connective ending
                           "길은 넓은데 먼저 신호를 봐야 합니다.",             # a transition inside: start only
                           "값은 싸지만 결국 비싸게 먹힙니다.",                  # a conclusion inside: start only
                           "길은 넓은데 하지만 밤에는 어둡습니다.",            # a contrast inside: start only
                           "뚜껑은 많이 쓰이는데 뚜껑은 문제는 아닙니다.")          # not the word right after the ending
        self.assertEqual(got, [[]] * 8)

    def test_any_n_de_ending_is_a_connective_but_not_the_noun_gaunde(self):
        # -ㄴ데: a syllable with the final consonant ㄴ, then 데. -는데요 ends a sentence and stays out.
        got = self.markers("이 부품은 중요한데 문제는 값입니다.",
                           "상자는 무거운데 다만 손잡이가 있습니다.",
                           "크기는 큰데 물론 아주 가볍습니다.",
                           "방법은 간단한데, 그렇다고 빠르지는 않습니다.",
                           "방 가운데 물론 탁자가 있습니다.",                       # 가운데 is a noun here
                           "산은 높은데요 다만 오를 만합니다.")                      # -는데요 is no connective
        self.assertEqual(got, [[{"kind": "caveat", "text": "문제는", "where": "clause"}],
                               [{"kind": "caveat", "text": "다만", "where": "clause"}],
                               [{"kind": "caveat", "text": "물론", "where": "clause"}],
                               [{"kind": "caveat", "text": "그렇다고", "where": "clause"}],
                               [], []])

    def test_the_noun_gunde_is_no_connective(self):
        # 군데 ("place", as in 세 군데) is a noun like 가운데, not -ㄴ데.
        got = self.markers("세 군데 물론 막혀 있습니다.", "길이 여러 군데, 다만 좁습니다.")
        self.assertEqual(got, [[], []])

    def test_single_dan_inside_a_sentence_needs_its_comma(self):
        # "단," is the caveat word; "단 하나", "단 한 번", "단 3초" mean "only". At the start of a sentence nothing changes.
        got = self.markers("길이 넓으나 단, 밤에는 위험합니다.",
                           "방법은 많은데 단 하나만 통합니다.",
                           "기회는 있었지만 단 한 번도 쓰지 않았습니다.",
                           "준비는 긴데 단 3초면 끝납니다.",
                           "방법은 많은데 단 하나만 통하지만 다만 어렵습니다.",
                           "단 하나만 남았습니다.")
        self.assertEqual(got, [[{"kind": "caveat", "text": "단", "where": "clause"}], [], [], [],
                               [{"kind": "caveat", "text": "다만", "where": "clause"}],
                               [{"kind": "caveat", "text": "단"}]])

    def test_noun_with_man_is_not_read_as_jiman_unless_a_caveat_word_follows(self):
        # 의지만, 휴지만 (noun + 만) look like -지만; without morphology they cannot be told apart, so only the word
        # after them decides. A non-caveat word after them catches nothing.
        got = self.markers("그 일은 의지만 있으면 됩니다.", "책상에는 휴지만 물론 놓여 있습니다.",
                           "책상에는 휴지만 놓여 있습니다.")
        self.assertEqual(got[0], [])
        self.assertEqual(got[2], [])
        self.assertEqual(got[1], [{"kind": "caveat", "text": "물론", "where": "clause"}])   # the known limit

    def test_human_output_shows_where_a_marker_was_found(self):
        t = H.tmp(self)
        p = write(os.path.join(t, "c.txt"), "다만 길은 넓지만 다만 밤에는 어둡습니다.\n먼저 문을 엽니다.\n")
        text = H.run_script("script_kit.py", "structure", p).stdout
        self.assertIn("markers: caveat@0 caveat@0(clause) transition@1", text)
        st = os.path.join(t, "st.json")
        H.run_script("script_kit.py", "structure", p, "-o", st)
        md = H.run_script("script_kit.py", "slots", st).stdout
        row = [ln for ln in md.splitlines() if ln.startswith("| 1 |")][0]
        self.assertIn("caveat: 다만, caveat: 다만 (clause)", row)
        self.assertEqual(H.run_json("script_kit.py", "slots", st)["slots"][0]["markers"],
                         [{"kind": "caveat", "text": "다만"}, {"kind": "caveat", "text": "다만", "where": "clause"}])
