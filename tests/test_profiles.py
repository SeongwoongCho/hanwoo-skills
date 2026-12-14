"""Profiles: vertical-short keeps the original standards; landscape and square only carry aspect-independent ones.
The length rule of a profile says which of its standards are short-form only; a long video is not judged by those."""
import json
import os
import subprocess
import unittest

from tests import helpers as H

PROFILES = os.path.join(H.SKILL, "profiles")
CARRIED = {"contrast_min", "sync_tolerance_frames", "true_peak_max"}
SIZES = {"vertical-short": (270, 480), "landscape": (480, 270), "square": (360, 360)}
NONE_ROWS = ["화면", "첫 프레임", "첫 소리까지", "짧은 간격으로 컷 두 번", "멈춘 구간(1.0초 이상)", "잔잔한 구간(1.0초 이상)",
             "끝 화면 유지", "최종 음량"]
SHORT_ONLY = {"first_frame", "first_sound_max", "frozen_max", "calm_max", "end_hold", "loudness", "reading_speed_max",
              "cut_pair_min_gap"}
ANY_LENGTH = {"spec", "true_peak_max", "contrast_min", "sync_tolerance_frames", "safe_zone"}
LONG_ROWS = ["첫 프레임", "첫 소리까지", "짧은 간격으로 컷 두 번", "멈춘 구간(1.0초 이상)", "잔잔한 구간(1.0초 이상)",
             "마지막 말 뒤 길이", "최종 음량", "읽기 속도 가늠"]       # the rows of the eight short-form-only standards
KEPT_ROWS = ["화면", "프레임레이트 일정", "측정 범위", "컷 사이 검정 끼임", "최대 피크", "끝이 뚝 끊김", "깜빡임"]
LONG_NOTE = "긴 영상이라 숏폼 기준을 걸지 않았다"
NO_STANDARD = "이 프로필에 기준이 없다"
LINE = "- 프로필: vertical-short (화면 크기로 골랐다) · 길이: "
NOT_COUNTED = "개는 '기준 없음'으로 나오고 미달·주의 수에 들지 않는다."


def profile(name):
    return H.read_json(os.path.join(PROFILES, name + ".json"))


class ProfileFiles(unittest.TestCase):
    def test_score_std_keys_are_the_keys_score_reads(self):
        # the --baseline check trusts SCORE_STD_KEYS; it must list exactly the standards universal_rows looks up
        import re
        with open(os.path.join(H.SCRIPTS, "shorts_kit.py"), encoding="utf-8") as f:
            src = f.read()
        listed = re.search(r"SCORE_STD_KEYS = \(([^)]*)\)", src).group(1)
        body = src.split("def universal_rows(", 1)[1].split("\ndef ", 1)[0]
        read = set(re.findall(r'(?:std|no_std|why|U\.get)\("([a-z_0-9]+)"', body))
        self.assertEqual(set(re.findall(r'"([a-z_0-9]+)"', listed)), read)
        self.assertLessEqual(read, set(profile("vertical-short")["universal"]))

    def test_vertical_short_universal_keeps_the_original_baseline(self):
        p = subprocess.run(["git", "-C", H.REPO, "show", "9058302:skills/shorts-edit/assets/baseline.json"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if p.returncode != 0:
            self.skipTest("commit 9058302 is not in this clone")
        original = json.loads(p.stdout.decode("utf-8"))["universal"]
        universal = profile("vertical-short")["universal"]
        self.assertEqual({k: v for k, v in universal.items() if k in original}, original)
        self.assertEqual(sorted(set(universal) - set(original)), ["first_frame"])     # the rule that used to be in the code
        self.assertEqual(universal["first_frame"]["standard"], "not_black")
        self.assertTrue(universal["first_frame"]["source"])

    def test_vertical_short_names_itself_and_its_safe_zone(self):
        v = profile("vertical-short")
        self.assertEqual((v["profile"], v["orientation"]), ("vertical-short", "vertical"))
        zone = v["safe_zone"]
        self.assertEqual([zone[k] for k in ("top", "bottom", "left", "right", "right_from")],
                         [0.08, 0.20, 0.04, 0.14, 0.40])
        self.assertTrue(zone["source"])
        self.assertEqual(v["universal"]["loudness"]["target"], -15.0)

    def test_landscape_and_square_carry_only_aspect_independent_items(self):
        vertical = profile("vertical-short")["universal"]
        for name in ("landscape", "square"):
            prof = profile(name)
            self.assertEqual((prof["profile"], prof["orientation"]), (name, name))
            self.assertEqual(set(prof["universal"]), set(vertical))
            for key, item in prof["universal"].items():
                if key in CARRIED:
                    self.assertEqual(item["value"], vertical[key]["value"], key)
                    self.assertEqual(item["basis"], "aspect-independent")
                    self.assertTrue(item["source"])
                else:
                    self.assertEqual(set(item), {"standard", "why"}, key)
                    self.assertIsNone(item["standard"])
                    self.assertGreater(len(item["why"]), 20)
            self.assertIsNone(prof["safe_zone"]["standard"])
            self.assertGreater(len(prof["safe_zone"]["why"]), 20)

    def test_length_rule_names_the_short_form_only_standards(self):
        v = profile("vertical-short")
        rule = v["length"]
        self.assertEqual(rule["long_over_s"], 180)
        self.assertEqual(set(rule["short_only"]), SHORT_ONLY)
        self.assertEqual(set(rule["any_length"]), ANY_LENGTH)
        self.assertEqual(SHORT_ONLY | (ANY_LENGTH - {"safe_zone"}), set(v["universal"]))      # every item is on one side
        for reason in list(rule["short_only"].values()) + list(rule["any_length"].values()) + [rule["why"]]:
            self.assertGreater(len(reason), 10)
        for name in ("landscape", "square"):
            rule = profile(name)["length"]
            self.assertEqual((rule["long_over_s"], rule["short_only"]), (180, {}), name)
            self.assertEqual(set(rule["any_length"]), CARRIED, name)
            self.assertGreater(len(rule["why"]), 20)


class Measured(unittest.TestCase):
    """One story clip per frame shape, measured once."""

    @classmethod
    def setUpClass(cls):
        cls.d = H.class_tmp(cls)
        cls.clip, cls.m, cls.truth = {}, {}, {}
        for name, size in SIZES.items():
            cls.clip[name] = os.path.join(cls.d, name + ".mp4")
            cls.truth[name] = H.story_clip(cls.clip[name], size=size)
            cls.m[name] = os.path.join(cls.d, "m-" + name)
            H.run_script("shorts_kit.py", "measure", cls.clip[name], "--out", cls.m[name], "--label", name,
                         "--caption-roi", cls.truth[name]["caption_roi"], "--ink-min", 200, "--no-sheet")

    def score(self, name, *args, ok=True):
        out = os.path.join(H.tmp(self), "score.md")
        p = H.run_script("shorts_kit.py", "score", self.m[name], "-o", out, *args, ok=ok)
        if p.returncode != 0:
            return p, None, None
        with open(out, encoding="utf-8") as f:
            return p, f.read(), H.read_json(out[:-3] + ".json")


class ScoreProfile(Measured):
    def test_auto_picks_the_profile_by_frame_shape(self):
        for name in SIZES:
            _, md, js = self.score(name)
            self.assertIn("- 프로필: %s (화면 크기로 골랐다)" % name, md)
            self.assertEqual(js["profile"], name)

    def test_vertical_short_has_no_row_without_a_standard(self):
        p, md, js = self.score("vertical-short")
        self.assertNotIn("기준 없음", md)
        self.assertIn("미달 2개, 주의 0개", p.stdout)      # 270 px wide (< 1080) and -16.1 LUFS (outside -15 +-1)

    def test_rows_without_a_standard_say_so_and_are_not_counted(self):
        for name in ("landscape", "square"):
            p, md, js = self.score(name)
            none = [r["name"] for r in js["universal"] if r["verdict"] == "none"]
            self.assertEqual(none, NONE_ROWS, name)
            for row in js["universal"]:
                if row["verdict"] == "none":
                    self.assertEqual((row["standard"], row["note"]), ("기준 없음", NO_STANDARD))
            self.assertIn("- 프로필: %s (화면 크기로 골랐다) · 길이: 짧은 것(180초 이하). 기준을 걸지 않은 항목 8%s" % (name, NOT_COUNTED), md)
            self.assertIn("| 소리 | 최종 음량 | -16.1 LUFS | 기준 없음 | 기준 없음 |", md)
            self.assertIn("| 소리 | 최대 피크 | -12.0 dBTP | -1.0 dBTP 이하 [영상] | 통과 |", md)
            self.assertIn("미달 0개, 주의 0개", p.stdout)

    def test_explicit_profile_overrides_auto(self):
        p, md, js = self.score("landscape", "--profile", "vertical-short")
        self.assertIn("- 프로필: vertical-short (--profile 로 골랐다)", md)
        self.assertIn("세로 9:16이 아니다", md)
        self.assertIn("미달 2개", p.stdout)

    def test_baseline_file_wins_over_profile(self):
        custom = profile("vertical-short")
        custom["profile"] = "my-channel"
        custom["universal"]["loudness"]["target"] = -16.0
        path = os.path.join(H.tmp(self), "mine.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(custom, f, ensure_ascii=False)
        p, md, js = self.score("landscape", "--profile", "landscape", "--baseline", path)
        self.assertIn("- 프로필: my-channel (--baseline 으로 준 파일)", md)
        self.assertIn("-16.0 LUFS [영상]", md)
        self.assertEqual(js["profile"], "my-channel")

    def test_profile_name_with_a_path_is_an_error(self):
        for bad in ("../profiles/vertical-short", "sub/x", ".."):
            p, _, _ = self.score("landscape", "--profile", bad, ok=False)
            self.assertEqual(p.returncode, 2, bad)
            self.assertIn("--profile", p.stderr, bad)
            self.assertNotIn("Traceback", p.stderr, bad)

    def test_broken_baseline_file_is_an_error(self):
        path = os.path.join(H.tmp(self), "broken.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write("{not json")
        for bad in (path, os.path.join(H.tmp(self), "missing.json")):
            p, _, _ = self.score("landscape", "--baseline", bad, ok=False)
            self.assertEqual(p.returncode, 2, bad)
            self.assertIn("--baseline", p.stderr)
            self.assertNotIn("Traceback", p.stderr)

    def test_baseline_file_with_nothing_score_reads_is_an_error(self):
        # "universal" is there but holds no standard score reads: passing it would print 0 fails, 0 warnings
        for i, junk in enumerate(({"universal": {"x": 1}}, {"universal": {}},
                                  {"universal": {"contrast_min": profile("vertical-short")["universal"]["contrast_min"]}})):
            path = os.path.join(H.tmp(self), "junk%d.json" % i)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(junk, f)
            p, _, _ = self.score("landscape", "--baseline", path, ok=False)
            self.assertEqual(p.returncode, 2, junk)
            self.assertIn("--baseline", p.stderr)
            self.assertIn("읽을 기준이 없다", p.stderr)
            self.assertNotIn("Traceback", p.stderr)

    def test_each_profile_file_as_baseline_scores_as_the_profile(self):
        # a usual baseline file passes the new check untouched: the card is the one --profile gives, apart from
        # the line that says how the profile was chosen
        for name in SIZES:
            p1, md1, js1 = self.score(name, "--profile", name)
            p2, md2, js2 = self.score(name, "--baseline", os.path.join(PROFILES, name + ".json"))
            self.assertEqual(p2.stdout.split("score.md", 1)[1], p1.stdout.split("score.md", 1)[1], name)
            self.assertEqual(md2.replace("(--baseline 으로 준 파일)", "(--profile 로 골랐다)"), md1, name)
            self.assertEqual(js2, js1, name)

    def test_null_value_in_a_baseline_means_no_standard(self):
        custom = profile("vertical-short")
        custom["universal"]["first_sound_max"]["value"] = None
        custom["universal"]["loudness"]["tolerance"] = None
        path = os.path.join(H.tmp(self), "nulls.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(custom, f, ensure_ascii=False)
        p, md, js = self.score("vertical-short", "--baseline", path)
        verdict = {r["name"]: r["verdict"] for r in js["universal"]}
        self.assertEqual((verdict["첫 소리까지"], verdict["최종 음량"]), ("none", "none"))

    def test_unknown_profile_is_an_error(self):
        p, _, _ = self.score("landscape", "--profile", "nope", ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("프로필 'nope'", p.stderr)
        self.assertIn("vertical-short", p.stderr)


class ScoreLength(unittest.TestCase):
    """A long video is not judged by the standards its profile lists as short-form only."""

    @classmethod
    def setUpClass(cls):
        cls.d = H.class_tmp(cls)
        cls.clip = os.path.join(cls.d, "story.mp4")
        truth = H.story_clip(cls.clip, size=SIZES["vertical-short"])
        words = os.path.join(cls.d, "words.json")
        with open(words, "w", encoding="utf-8") as f:        # 17 words of two letters; the last one ends 1.0 s before the end
            json.dump([{"word": "가나", "start": round(0.3 + 0.4 * i, 2), "end": round(0.6 + 0.4 * i, 2)}
                       for i in range(17)], f, ensure_ascii=False)
        cls.short = os.path.join(cls.d, "m")                 # 8 s, with word timings: all eight short-form rows show up
        H.run_script("shorts_kit.py", "measure", cls.clip, "--out", cls.short, "--label", "short", "--words", words,
                     "--caption-roi", truth["caption_roi"], "--ink-min", 200, "--no-sheet")

    def lasting(self, seconds):
        """A copy of the measured bundle that says the video is this long."""
        d = H.tmp(self)
        bundle = H.read_json(os.path.join(self.short, "measure.json"))
        bundle["probe"]["duration"] = seconds
        with open(os.path.join(d, "measure.json"), "w", encoding="utf-8") as f:
            json.dump(bundle, f, ensure_ascii=False)
        return d

    def baseline(self, change):
        """A copy of the vertical-short profile, changed by change(profile), as a file for --baseline."""
        custom = profile("vertical-short")
        change(custom)
        path = os.path.join(H.tmp(self), "mine.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(custom, f, ensure_ascii=False)
        return path

    def score(self, bundle, *args):
        out = os.path.join(H.tmp(self), "score.md")
        p = H.run_script("shorts_kit.py", "score", bundle, "-o", out, *args)
        with open(out, encoding="utf-8") as f:
            md = f.read()
        line = [x for x in md.splitlines() if x.startswith("- 프로필:")]
        self.assertEqual(len(line), 1)
        return {"out": p.stdout, "md": md, "js": H.read_json(out[:-3] + ".json"), "line": line[0]}

    @staticmethod
    def none_rows(card):
        return [r["name"] for r in card["js"]["universal"] if r["verdict"] == "none"]

    def test_long_video_is_not_judged_by_the_short_form_standards(self):
        short, long_ = self.score(self.short), self.score(self.lasting(200.0))
        self.assertEqual(long_["js"]["length"], "long")
        self.assertEqual(self.none_rows(long_), LONG_ROWS)
        rows, was = ({r["name"]: r for r in card["js"]["universal"]} for card in (long_, short))
        for name in LONG_ROWS:
            self.assertEqual((rows[name]["standard"], rows[name]["note"]), ("기준 없음", LONG_NOTE), name)
        for name in KEPT_ROWS:
            self.assertEqual(rows[name], was[name], name)
        self.assertEqual(len(rows), len(LONG_ROWS) + len(KEPT_ROWS))
        self.assertEqual(long_["line"], LINE + "긴 것(180초 초과). 기준을 걸지 않은 항목 8" + NOT_COUNTED)
        self.assertIn("| 소리 | 최종 음량 | -16.1 LUFS | 기준 없음 | 기준 없음 | %s |" % LONG_NOTE, long_["md"])
        self.assertIn("| 소리 | 최대 피크 | -12.0 dBTP | -1.0 dBTP 이하 [영상] | 통과 |", long_["md"])
        self.assertIn("미달 1개, 주의 0개", long_["out"])     # the frame is still too small; the loudness is not judged

    def test_length_short_brings_the_standards_back(self):
        short, forced = self.score(self.short), self.score(self.lasting(200.0), "--length", "short")
        self.assertEqual(forced["js"]["length"], "short")
        self.assertEqual(forced["js"]["universal"], short["js"]["universal"])
        self.assertEqual(forced["line"], LINE + "짧은 것(--length 로 정했다)")
        self.assertNotIn("기준 없음", forced["md"])
        self.assertIn("미달 2개, 주의 0개", forced["out"])

    def test_length_long_on_a_short_video(self):
        forced, long_ = self.score(self.short, "--length", "long"), self.score(self.lasting(200.0))
        self.assertEqual(forced["js"]["length"], "long")
        self.assertEqual(forced["js"]["universal"], long_["js"]["universal"])
        self.assertEqual(self.none_rows(forced), LONG_ROWS)
        self.assertEqual(forced["line"], LINE + "긴 것(--length 로 정했다). 기준을 걸지 않은 항목 8" + NOT_COUNTED)
        self.assertIn("미달 1개, 주의 0개", forced["out"])

    def test_auto_on_a_short_video_changes_only_the_profile_line(self):
        auto, forced = self.score(self.short), self.score(self.short, "--length", "short")
        self.assertEqual(auto["js"]["length"], "short")
        self.assertEqual(auto["line"], LINE + "짧은 것(180초 이하)")
        self.assertNotIn("기준 없음", auto["md"])
        self.assertEqual(auto["js"], forced["js"])
        self.assertEqual(auto["md"].replace(auto["line"], ""), forced["md"].replace(forced["line"], ""))
        self.assertIn("미달 2개, 주의 0개", auto["out"])

    def test_long_starts_above_the_threshold(self):
        self.assertEqual(self.score(self.lasting(180.0))["js"]["length"], "short")
        self.assertEqual(self.score(self.lasting(180.5))["js"]["length"], "long")

    def test_landscape_and_square_judge_a_long_video_as_a_short_one(self):
        for name in ("landscape", "square"):
            long_ = self.score(self.lasting(200.0), "--profile", name)
            short = self.score(self.short, "--profile", name)
            self.assertEqual((long_["js"]["length"], short["js"]["length"]), ("long", "short"), name)
            self.assertEqual(long_["js"]["universal"], short["js"]["universal"], name)
            self.assertEqual({r["note"] for r in long_["js"]["universal"] if r["verdict"] == "none"}, {NO_STANDARD}, name)
            self.assertIn("· 길이: 긴 것(180초 초과). 기준을 걸지 않은 항목 9" + NOT_COUNTED, long_["line"])

    def test_the_profile_file_decides_what_is_short_form_only(self):
        def only_loudness(custom):
            custom["length"] = {"long_over_s": 5, "short_only": {"loudness": "test"}}
        card = self.score(self.short, "--baseline", self.baseline(only_loudness))
        self.assertEqual(card["js"]["length"], "long")
        self.assertEqual(self.none_rows(card), ["최종 음량"])
        self.assertIn("· 길이: 긴 것(5초 초과). 기준을 걸지 않은 항목 1" + NOT_COUNTED, card["line"])

    def test_baseline_file_without_a_length_rule_is_applied_as_it_is(self):
        path = self.baseline(lambda custom: custom.pop("length"))
        auto = self.score(self.lasting(200.0), "--baseline", path)
        self.assertEqual(auto["js"]["length"], "short")
        self.assertTrue(auto["line"].endswith("· 길이: 짧은 것(이 기준 파일에 길이 규칙이 없어 가르지 않았다)"), auto["line"])
        forced = self.score(self.lasting(200.0), "--baseline", path, "--length", "long")
        self.assertEqual(forced["js"]["length"], "long")
        self.assertTrue(forced["line"].endswith("· 길이: 긴 것(--length 로 정했다. 이 기준 파일에 길이 규칙이 없어 기준을 그대로 걸었다)"),
                        forced["line"])
        self.assertEqual(forced["js"]["universal"], auto["js"]["universal"])
        self.assertNotIn("기준 없음", forced["md"])


class FirstFrame(unittest.TestCase):
    """'The first frame must not be black' is a short-form standard of the vertical-short profile (it used to be in the code)."""
    ROW = {"group": "시작", "name": "첫 프레임", "value": "검정"}

    @classmethod
    def setUpClass(cls):
        cls.d = H.class_tmp(cls)
        clip = os.path.join(cls.d, "black-first.mp4")        # 0.5 s of black, then two grey scenes
        H.solid_scenes(clip, [(0.5, "black"), (1.5, "0x808080"), (1.0, "0x4060a0")], size=SIZES["vertical-short"],
                       audio="sine=frequency=440:sample_rate=48000")
        cls.m = os.path.join(cls.d, "m")
        H.run_script("shorts_kit.py", "measure", clip, "--out", cls.m, "--label", "black-first", "--no-sheet")

    def card(self, *args):
        """(the row of the first frame, how many rows fail, what score printed)"""
        out = os.path.join(H.tmp(self), "score.md")
        p = H.run_script("shorts_kit.py", "score", self.m, "-o", out, *args)
        rows = H.read_json(out[:-3] + ".json")["universal"]
        return ([r for r in rows if r["name"] == "첫 프레임"][0], sum(1 for r in rows if r["verdict"] == "fail"), p.stdout)

    def test_short_vertical_video_fails_as_before(self):
        row, fails, out = self.card()
        self.assertEqual(row, dict(self.ROW, standard="첫 프레임부터 그림이 보인다", verdict="fail", note=""))
        self.assertIn("미달 %d개" % fails, out)

    def test_long_video_is_not_judged(self):
        _, fails, _ = self.card()
        row, long_fails, out = self.card("--length", "long")
        self.assertEqual(row, dict(self.ROW, standard="기준 없음", verdict="none", note=LONG_NOTE))
        self.assertLess(long_fails, fails)
        self.assertIn("미달 %d개" % long_fails, out)

    def test_landscape_and_square_profiles_have_no_standard(self):
        for name in ("landscape", "square"):
            row, fails, out = self.card("--profile", name)
            self.assertEqual(row, dict(self.ROW, standard="기준 없음", verdict="none", note=NO_STANDARD), name)
            self.assertIn("미달 %d개" % fails, out)

    def test_unknown_standard_is_an_error(self):
        custom = profile("vertical-short")
        custom["universal"]["first_frame"]["standard"] = "not-black"
        path = os.path.join(H.tmp(self), "mine.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(custom, f, ensure_ascii=False)
        p = H.run_script("shorts_kit.py", "score", self.m, "--baseline", path, ok=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("first_frame.standard", p.stderr)


class SafeZone(Measured):
    def bbox(self, name, *args):
        out = os.path.join(H.tmp(self), "bbox.json")
        p = H.run_script("shorts_kit.py", "bbox", self.clip[name], "--ink-min", 200, "-o", out, *args)
        return p.stdout, H.read_json(out)

    def test_vertical_uses_the_profile_bands(self):
        text, js = self.bbox("vertical-short")
        self.assertEqual(js["profile"], "vertical-short")
        self.assertEqual(js["safe_zone_verdict"], "judged")
        self.assertEqual(js["safe_zone_px"], {"top": 38.4, "bottom": 384.0, "left": 10.8, "right": 232.2, "right_from": 192.0})
        self.assertEqual(sorted(js["violations"]), ["아래 띠", "오른쪽 띠"])
        self.assertIn("넘음  아래 띠", text)
        self.assertIn("폭 1080 기준으로 고치면(×4.00)", text)
        self.assertEqual(js["scale_to_1080_wide"], 4.0)

    def test_landscape_and_square_give_the_range_only(self):
        for name in ("landscape", "square"):
            text, js = self.bbox(name)
            self.assertEqual(js["profile"], name)
            self.assertEqual(js["safe_zone_verdict"], "none")
            self.assertIsNone(js["safe_zone_px"])
            self.assertEqual(js["violations"], {})
            self.assertIn("안전 영역: 기준 없음(프로필 %s)" % name, text)
            self.assertNotIn("넘음", text)
            self.assertNotIn("폭 1080 기준", text)
            self.assertNotIn("at_1080_wide", js)
            self.assertNotIn("scale_to_1080_wide", js)
            self.assertGreater(js["union"]["x2"], js["union"]["x1"])

    def test_explicit_safe_zone_is_judged_on_any_profile(self):
        text, js = self.bbox("landscape", "--safe-zone", "0.05,0.30,0.05,0.05")
        self.assertEqual(js["safe_zone_verdict"], "judged")
        self.assertEqual(js["safe_zone_px"]["bottom"], 189.0)
        self.assertIn("아래 띠", js["violations"])
        self.assertNotIn("기준 없음", text)

    def test_explicit_profile_on_bbox(self):
        text, js = self.bbox("landscape", "--profile", "vertical-short")
        self.assertEqual((js["profile"], js["safe_zone_verdict"]), ("vertical-short", "judged"))

    def test_still_safe_draws_bands_only_when_the_profile_has_them(self):
        d = H.tmp(self)
        shots = {}
        for name in ("vertical-short", "landscape"):
            for flag in ("plain", "safe"):
                out = os.path.join(d, "%s-%s.png" % (name, flag))
                p = H.run_script("shorts_kit.py", "still", self.clip[name], "--at", 1.0, "-o", out,
                                 *(["--safe"] if flag == "safe" else []))
                with open(out, "rb") as f:
                    shots[name, flag] = (f.read(), p.stdout)
        self.assertNotEqual(shots["vertical-short", "safe"][0], shots["vertical-short", "plain"][0])
        self.assertNotIn("기준 없음", shots["vertical-short", "safe"][1])
        self.assertEqual(shots["landscape", "safe"][0], shots["landscape", "plain"][0])
        self.assertIn("안전 영역: 기준 없음(프로필 landscape). 띠를 그리지 않았다", shots["landscape", "safe"][1])


if __name__ == "__main__":
    unittest.main()
