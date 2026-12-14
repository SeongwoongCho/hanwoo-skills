"""script_kit.py segments: boundary candidates on a script whose section boundaries are known (plan Task 15)."""
import importlib.util
import json
import os
import re
import sys
import unittest

from tests import helpers as H

LONG = os.path.join(H.SKILL, "evals", "fixtures", "manhole_long.ko.json")
TRUTH = [6, 16, 25, 35]      # last sentence (0-based) of the intro and of chapters 1, 2, 3


def synth_transcript(script, sentence_pause, section_pause, rate=6.0):
    """Word timings made from the script: `rate` Hangul chars per second, a fixed pause between
    sentences and another between sections. One transcript segment per sentence."""
    t, segs = 0.5, []
    for sec in script["sections"]:
        for k, sentence in enumerate(sec["sentences"]):
            if segs:
                t += section_pause if k == 0 else sentence_pause
            words = []
            for w in sentence.split():
                d = max(0.08, len(re.findall("[가-힣]", w)) / rate)
                words.append({"word": w, "start": round(t, 3), "end": round(t + d, 3)})
                t += d
            segs.append({"start": words[0]["start"], "end": words[-1]["end"], "text": sentence, "words": words})
    return {"language": "ko", "duration": round(t + 0.5, 3), "segments": segs}


def load_kit():
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("script_kit", os.path.join(H.SCRIPTS, "script_kit.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class SegmentsTest(unittest.TestCase):
    def transcript(self, sentence_pause, section_pause):
        path = os.path.join(H.tmp(self), "long.transcript.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(synth_transcript(H.read_json(LONG), sentence_pause, section_pause), f, ensure_ascii=False)
        return path

    def assert_near_truth(self, found):
        for b in TRUTH:
            self.assertTrue(any(abs(b - a) <= 1 for a in found), "boundary after sentence %d not in %s" % (b, found))

    def test_truth_matches_the_fixture(self):
        n, ends = 0, []
        for sec in H.read_json(LONG)["sections"]:
            n += len(sec["sentences"])
            ends.append(n - 1)
        self.assertEqual(ends[:-1], TRUTH)
        self.assertEqual(n, 42)

    def test_all_signals_recover_the_four_boundaries(self):
        d = H.run_json("script_kit.py", "segments", self.transcript(0.25, 0.9))
        self.assertEqual(d["measurer"]["name"], "video-measure")
        self.assertIs(d["needs_human_confirmation"], True)
        self.assertEqual(len(d["boundaries"]), 4)
        self.assertEqual(d["boundaries"], sorted(d["boundaries"]))
        self.assert_near_truth([s["sentences"][1] for s in d["segments"][:-1]])
        self.assertEqual([s["kind_hint"] for s in d["segments"]], ["intro", "chapter", "chapter", "chapter", "outro"])
        self.assertEqual([s["start"] for s in d["segments"][1:]], d["boundaries"])
        self.assertEqual(d["segments"][0]["sentences"][0], 0)
        self.assertEqual(d["segments"][-1]["sentences"][1], 41)
        best = d["candidates"][0]
        self.assertEqual(sorted(best), ["after_sentence", "score", "signals", "t"])
        self.assertEqual(sorted(best["signals"]), ["cohesion_drop", "cut_near", "marker", "pause_s", "pause_z"])
        self.assertEqual(best["signals"]["pause_s"], 0.9)
        self.assertGreater(best["signals"]["pause_z"], 2.5)
        self.assertIsNotNone(best["signals"]["marker"])
        self.assertIsNone(best["signals"]["cut_near"])
        scores = [c["score"] for c in d["candidates"]]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_without_a_pause_signal_the_truth_stays_among_the_top_candidates(self):
        d = H.run_json("script_kit.py", "segments", self.transcript(0.25, 0.25))
        self.assertTrue(all(c["signals"]["pause_z"] == 0.0 for c in d["candidates"]))
        self.assert_near_truth([c["after_sentence"] for c in d["candidates"][:8]])

    def test_a_cut_near_a_boundary_raises_its_score(self):
        path = self.transcript(0.25, 0.25)
        plain = H.run_json("script_kit.py", "segments", path)
        c16 = next(c for c in plain["candidates"] if c["after_sentence"] == 16)
        mdir = os.path.join(os.path.dirname(path), "m")
        os.makedirs(mdir)
        with open(os.path.join(mdir, "measure.json"), "w", encoding="utf-8") as f:
            json.dump({"scan": {"cuts": [{"frame": 0, "t": round(c16["t"] + 0.3, 3)}]}}, f)
        d = H.run_json("script_kit.py", "segments", path, "--measure", mdir)
        got = next(c for c in d["candidates"] if c["after_sentence"] == 16)
        self.assertAlmostEqual(got["signals"]["cut_near"], 0.3, delta=0.001)
        self.assertAlmostEqual(got["score"] - c16["score"], 0.15, delta=0.001)
        self.assertEqual(d["candidates"][0]["after_sentence"], 16)
        self.assertTrue(all(c["signals"]["cut_near"] is None for c in d["candidates"] if c["after_sentence"] != 16))
        self.assertEqual(d["settings"]["cuts"], 1)

    def test_min_seg_and_max_limit_the_picks(self):
        path = self.transcript(0.25, 0.9)
        d = H.run_json("script_kit.py", "segments", path, "--max", "2")
        self.assertEqual(len(d["boundaries"]), 2)
        self.assertEqual([s["kind_hint"] for s in d["segments"]], ["intro", "chapter", "outro"])
        d = H.run_json("script_kit.py", "segments", path, "--min-seg", "60")
        edges = [d["segments"][0]["start"]] + d["boundaries"] + [d["segments"][-1]["end"]]
        self.assertTrue(all(b - a >= 60 for a, b in zip(edges, edges[1:])), edges)
        self.assertLess(len(d["boundaries"]), 4)
        d = H.run_json("script_kit.py", "segments", path, "--max", "0")
        self.assertEqual(d["boundaries"], [])
        self.assertEqual([(s["sentences"], s["kind_hint"]) for s in d["segments"]], [([0, 41], "chapter")])

    def test_a_script_without_timings_is_refused(self):
        p = H.run_script("script_kit.py", "segments", LONG, ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("needs word timings", p.stderr)

    def write_words(self, words):
        path = os.path.join(H.tmp(self), "w.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"language": "ko", "words": words}, f, ensure_ascii=False)
        return path

    def test_nothing_to_segment_is_reported_not_invented(self):
        one = self.write_words([{"word": "안녕하세요", "start": 0.0, "end": 1.0}, {"word": "여러분.", "start": 1.1, "end": 2.0}])
        d = H.run_json("script_kit.py", "segments", one)
        self.assertIn("only one sentence", d["unmeasured"])
        self.assertIsNone(d["boundaries"])
        self.assertIsNone(d["segments"])
        latin = self.write_words([{"word": "Hello", "start": 0.0, "end": 1.0}, {"word": "there.", "start": 1.1, "end": 2.0}])
        d = H.run_json("script_kit.py", "segments", latin)
        self.assertIn("no sentence with countable characters", d["unmeasured"])
        self.assertIsNone(d["boundaries"])

    def test_overlapping_word_times_are_warned(self):
        words = [{"word": "가나다라.", "start": 0.0, "end": 3.0}, {"word": "마바사아.", "start": 1.0, "end": 2.0},
                 {"word": "자차카타.", "start": 4.0, "end": 5.0}]
        d = H.run_json("script_kit.py", "segments", self.write_words(words))
        self.assertTrue(any("overlap" in w for w in d["warnings"]), d["warnings"])

    def test_bad_arguments_and_files_are_refused(self):
        path = self.transcript(0.25, 0.9)
        for extra in (["--min-seg", "0"], ["--min-seg", "nan"], ["--max", "-1"]):
            p = H.run_script("script_kit.py", "segments", path, *extra, ok=False)
            self.assertEqual(p.returncode, 2, extra)
            self.assertNotIn("Traceback", p.stderr)
        bad = os.path.join(H.tmp(self), "measure.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{not json")
        p = H.run_script("script_kit.py", "segments", path, "--measure", bad, ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertNotIn("Traceback", p.stderr)

    def spaced(self, pauses):
        """Sentences of 4 words (1 s) separated by the given pauses."""
        words, t = [], 0.0
        for k in range(len(pauses) + 1):
            for j, w in enumerate(["가나다라%s" % ("." if j == 3 else "") for j in range(4)]):
                words.append({"word": w, "start": round(t, 3), "end": round(t + 0.25, 3)})
                t += 0.25
            if k < len(pauses):
                t += pauses[k]
        return self.write_words(words)

    def test_uniform_pauses_give_no_pause_signal_and_a_warning(self):
        for pauses in ([0.25] * 9 + [0.27], [0.0] * 10, [0.25] * 10):
            d = H.run_json("script_kit.py", "segments", self.spaced(pauses), "--min-seg", "1")
            self.assertTrue(any("pause signal unusable" in w for w in d["warnings"]), pauses)
            self.assertTrue(all(c["signals"]["pause_z"] == 0.0 for c in d["candidates"]), pauses)
            self.assertIs(d["needs_human_confirmation"], True)
        d = H.run_json("script_kit.py", "segments", self.spaced([0.25] * 4 + [1.5] + [0.25] * 4), "--min-seg", "1")
        self.assertFalse(any("pause signal unusable" in w for w in d["warnings"]))
        self.assertEqual(d["candidates"][0]["after_sentence"], 4)

    def test_a_dropped_fragment_is_not_a_pause(self):
        words = [{"word": "가나다라마.", "start": 0.0, "end": 1.0}, {"word": "네.", "start": 1.0, "end": 3.0},
                 {"word": "바사아자차.", "start": 3.0, "end": 4.0}, {"word": "카타파하거.", "start": 4.3, "end": 5.0}]
        d = H.run_json("script_kit.py", "segments", self.write_words(words), "--min-seg", "0.1")
        c = next(c for c in d["candidates"] if c["after_sentence"] == 0)
        self.assertEqual(c["signals"]["pause_s"], 0.0)

    def test_non_finite_numbers_are_refused(self):
        path = self.transcript(0.25, 0.9)
        p = H.run_script("script_kit.py", "segments", path, "--min-seg", "inf", ok=False)
        self.assertEqual(p.returncode, 2)
        bad = os.path.join(H.tmp(self), "bad.json")
        with open(bad, "w") as f:
            f.write('{"words": [{"word": "가", "start": 0, "end": 1}, {"word": "나", "start": NaN, "end": 2}]}')
        p = H.run_script("script_kit.py", "segments", bad, ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("word 2", p.stderr)
        self.assertNotIn("Traceback", p.stderr)

    def test_cohesion_drops_where_the_vocabulary_changes(self):
        kit = load_kit()
        toy = ["자전거는 바퀴 두 개로 달립니다.", "자전거 바퀴에는 바람을 넣은 타이어가 있습니다.",
               "페달을 밟으면 자전거 체인이 뒷바퀴를 돌립니다.", "자전거 핸들을 돌리면 앞바퀴의 방향이 바뀝니다.",
               "브레이크를 잡으면 자전거 바퀴가 멈춥니다.",
               "피아노는 건반을 눌러 소리를 냅니다.", "피아노 건반을 누르면 작은 망치가 줄을 칩니다.",
               "피아노의 줄이 떨리면서 소리가 납니다.", "굵은 줄은 낮은 소리를 내고 가는 줄은 높은 소리를 냅니다.",
               "피아노 건반은 흰 건반과 검은 건반으로 나뉩니다.",
               "연필은 나무 속에 흑연 심을 넣어 만듭니다.", "연필 심이 종이에 닿으면 흑연이 묻어납니다.",
               "연필 심이 무를수록 글씨가 진하게 써집니다.", "지우개는 종이에 묻은 흑연을 떼어 냅니다.",
               "연필 끝을 깎으면 새 심이 나옵니다."]
        self.assertEqual(kit.sentence_terms("둥근 뚜껑은 왜", "ko"), ["둥근", "뚜껑", "껑은", "왜"])
        self.assertEqual(kit.sentence_terms("Round covers, why?", "en"), ["round", "covers", "why"])
        depth = kit.depth_scores(kit.cohesion_series([kit.sentence_terms(s, "ko") for s in toy], kit.SEG_WINDOW))
        self.assertEqual(len(depth), 14)
        self.assertEqual(sorted(sorted(range(14), key=lambda k: -depth[k])[:2]), [4, 9])
        self.assertFalse(os.path.exists(os.path.join(H.SCRIPTS, "__pycache__")))


class ClauseCaveatSegmentsTest(unittest.TestCase):
    def test_a_caveat_inside_a_sentence_is_no_boundary_signal(self):
        kit = load_kit()
        sentences = ["먼저 뚜껑의 모양을 보겠습니다.", "뚜껑은 많이 쓰이는데 문제는 비가 오면 미끄럽다는 점입니다.",
                     "그래서 표면에 무늬를 새깁니다.", "다음으로 구멍의 크기를 보겠습니다.",
                     "구멍은 작지만 다만 사람은 들어갑니다.", "그래서 사다리를 답니다."]
        script = {"sections": [{"sentences": sentences[:3]}, {"sentences": sentences[3:]}]}
        path = os.path.join(H.tmp(self), "c.transcript.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(synth_transcript(script, 0.3, 0.8), f, ensure_ascii=False)
        st = kit.build_structure(path, None)
        self.assertEqual([[m.get("where") for m in s["markers"] if m["kind"] == "caveat"] for s in st["sentences"]],
                         [[], ["clause"], [], [], ["clause"], []])
        now = kit.build_segments(path, None, 0.5, None)
        record = kit.sentence_record

        def start_only(i, toks, lang):           # the sentence record as it was before clause caveats were found
            r = record(i, toks, lang)
            r["markers"] = [m for m in r["markers"] if "where" not in m]
            return r
        kit.sentence_record = start_only
        try:
            before = kit.build_segments(path, None, 0.5, None)
        finally:
            kit.sentence_record = record
        self.assertEqual(now, before)
        self.assertEqual([c["signals"]["marker"] for c in now["candidates"] if c["signals"]["marker"]], ["다음으로"])
