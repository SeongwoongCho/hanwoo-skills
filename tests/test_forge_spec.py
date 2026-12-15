"""video-forge format.json schema v0.1: the validator (scripts/spec.py), the schema files and the six sample specs."""
import copy
import json
import os
import subprocess
import sys
import unittest

from tests import helpers as H

FORGE = os.path.join(H.REPO, "skills", "video-forge")
SPEC_PY = os.path.join(FORGE, "scripts", "spec.py")
SAMPLES = os.path.join(FORGE, "engine", "samples", "specs")
NAMES = ["%s-%s" % (f, c) for f in ("flat2d", "three3d") for c in ("vertical", "landscape", "square")]
CANVAS = {"vertical": (1080, 1920), "landscape": (1920, 1080), "square": (1080, 1080)}


def run(*args):
    return subprocess.run([sys.executable, "-I", SPEC_PY] + [str(a) for a in args], stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)


def sample(name):
    return H.read_json(os.path.join(SAMPLES, name + ".json"))


def sources(name):
    return H.read_json(os.path.join(SAMPLES, name + ".sources.json"))


def dig(d, path):
    for k in path.strip("/").split("/"):
        d = d[int(k)] if isinstance(d, list) else d[k]
    return d


def put(d, path, value):
    keys = path.strip("/").split("/")
    for k in keys[:-1]:
        d = d[k]
    d[keys[-1]] = value


def drop(d, path):
    keys = path.strip("/").split("/")
    for k in keys[:-1]:
        d = d[k]
    del d[keys[-1]]


class Samples(unittest.TestCase):
    def test_six_samples_validate_with_their_sources(self):
        for name in NAMES:
            with self.subTest(name=name):
                p = run("validate", os.path.join(SAMPLES, name + ".json"),
                        "--sources", os.path.join(SAMPLES, name + ".sources.json"))
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                last = p.stdout.strip().splitlines()[-1]
                family = name.split("-")[0]
                w, h = CANVAS[name.split("-")[1]]
                self.assertRegex(last, r"^OK sample-%s \(%s, %dx%d@30, \d+ leaves\)$" % (name, family, w, h))
                self.assertIn("src=default", p.stdout)

    def test_vertical_sample_matches_the_hand_runtime(self):
        s = sample("flat2d-vertical")
        k = s["layout"]["knobs"]
        self.assertEqual(s["meta"]["canvas"], {"w": 1080, "h": 1920, "fps": 30})
        t = k["title"]
        self.assertEqual([t[x] for x in ("x_px", "y_px", "w_px", "h_px", "r_px", "size_px")], [179, 197, 723, 230, 38, 74])
        self.assertEqual([t["bg"], t["fg"], t["hi"]], ["#4A4949", "#FFFFFF", "#FFE14D"])
        a = k["art"]
        self.assertEqual([a[x] for x in ("top_px", "h_px", "cx_px", "cy_px", "fit_w_px", "fit_h_px")],
                         [430, 830, 540, 415, 1000, 820])
        self.assertEqual(k["background"]["colors"], ["#F4F5F5", "#F0F1F1", "#DADBDB"])
        self.assertEqual(k["background"]["stops_share"], [0, 0.45, 1])
        c = s["captions"]["knobs"]
        self.assertEqual([c["size_px"], c["color"], c["stroke_px"], c["stroke_color"]], [88, "#1B1B1B", 11, "#FFFFFF"])
        self.assertEqual([c["two_line_y_px"], c["one_line_y_px"], c["end_beat_lead_s"]], [[1369, 1456], 1437, 1.05])
        r = s["rhythm"]["knobs"]
        self.assertEqual([r["move_share"], r["beat"]["dur_s"], r["beat"]["amp_px"]], [0.78, 0.30, 11])
        self.assertEqual(r["idle"]["scope"], "moving")
        art = s["art"]["knobs"]
        self.assertEqual([art["ink"], art["line_px"]], ["#3C3C3C", 9])
        self.assertEqual(art["palette"]["navy"], "#2F4A63")
        au = s["audio"]["knobs"]
        self.assertEqual([au["music_gain"], au["highpass_hz"], au["fade_out_s"], au["target_lufs"], au["target_tp_dbtp"]],
                         [0.34, 110, 1.4, -16, -1.5])
        self.assertEqual(au["duck"], {"threshold": 0.04, "ratio": 4, "attack_s": 0.02, "release_s": 0.3})
        self.assertEqual(s["captions"]["targets"]["hold_s"], [1.43, 2.03])
        self.assertEqual(s["rhythm"]["targets"]["calm_share"], [0.558, 0.761])

    def test_other_samples_have_no_targets_and_three3d_ones_have_the_3d_knobs(self):
        for name in NAMES[1:]:
            s = sample(name)
            for dim in ("captions", "rhythm", "script", "voice", "audio"):
                self.assertEqual(s[dim].get("targets", {}), {}, (name, dim))
        for name in NAMES[3:]:
            s = sample(name)
            cam = s["art"]["knobs"]["camera"]
            self.assertEqual(cam["rigs"], ["static", "push_in", "pull_back", "truck", "crane", "orbit", "follow"])
            self.assertEqual((cam["default_rig"], cam["fov_deg"]), ("push_in", 35))
            self.assertEqual(s["rhythm"]["knobs"]["camera_move_share"], 0.6)
            w, h = CANVAS[name.split("-")[1]]
            self.assertEqual(s["layout"]["knobs"]["view"], {"x_px": 0, "y_px": 0, "w_px": w, "h_px": h})
            self.assertEqual(s["layout"]["knobs"]["floor"]["kind"], "plane")
            self.assertEqual(s["layout"]["knobs"]["backdrop"]["kind"], "gradient")

    def test_title_art_and_captions_do_not_overlap_in_any_sample(self):
        for name in NAMES:
            s = sample(name)
            k, c = s["layout"]["knobs"], s["captions"]["knobs"]
            title_bottom = k["title"]["y_px"] + k["title"]["h_px"]
            cap_top = min(c["two_line_y_px"][0], c["one_line_y_px"])
            if "art" in k:
                self.assertLessEqual(title_bottom, k["art"]["top_px"], name)
                self.assertLessEqual(k["art"]["top_px"] + k["art"]["h_px"], cap_top, name)
            self.assertLess(title_bottom, cap_top, name)


class ManholeThree3d(unittest.TestCase):
    """M2: the 3D test episode froze for 2.0 s (0:12.24) where the camera had stopped (camera_move_share 0.6)
    and idle motion had faded out (scope moving). Its spec keeps idle motion through the hold."""

    def test_idle_runs_through_the_hold_and_the_spec_validates(self):
        d = os.path.join(FORGE, "evals", "manhole", "three3d")
        with open(os.path.join(d, "format.json"), encoding="utf-8") as f:
            spec = json.load(f)
        self.assertLess(dig(spec, "/rhythm/knobs/camera_move_share"), 1)
        self.assertEqual(dig(spec, "/rhythm/knobs/idle")["scope"], "all")
        p = run("validate", os.path.join(d, "format.json"), "--sources", os.path.join(d, "format.sources.json"))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


class Broken(unittest.TestCase):
    def check(self, base, change, where, words=(), code=1):
        s = copy.deepcopy(sample(base))
        change(s)
        d = H.tmp(self, "vf-spec-")
        path = os.path.join(d, "format.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(s, f)
        p = run("validate", path)
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        lines = [ln for ln in p.stdout.splitlines() if ln.startswith(where + ":")]
        self.assertTrue(lines, "no problem line for %s in:\n%s" % (where, p.stdout))
        for w in words:
            self.assertTrue(any(w in ln for ln in lines), "%r not in %s" % (w, lines))
        self.assertRegex(p.stdout.strip().splitlines()[-1], r"^INVALID \d+ problems?$")
        return p

    def test_unknown_key(self):
        self.check("flat2d-vertical", lambda s: put(s, "/captions/knobs/sizee_px", 88), "/captions/knobs/sizee_px",
                   ["unknown key"])

    def test_voice_steps_integer_passes_string_refused(self):
        s = copy.deepcopy(sample("flat2d-vertical"))
        put(s, "/voice/knobs/steps", 24)
        d = H.tmp(self, "vf-spec-")
        path = os.path.join(d, "format.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(s, f)
        p = run("validate", path)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.check("flat2d-vertical", lambda s: put(s, "/voice/knobs/steps", "24"), "/voice/knobs/steps", ["whole number"])
        self.check("flat2d-vertical", lambda s: put(s, "/voice/knobs/steps", 2.5), "/voice/knobs/steps", ["whole number"])

    def test_unit_type_mismatch(self):
        self.check("flat2d-vertical", lambda s: put(s, "/captions/knobs/size_px", "88px"), "/captions/knobs/size_px",
                   ["expected number in px", '"88px"'])

    def test_share_out_of_range_and_negative_seconds(self):
        self.check("flat2d-vertical", lambda s: put(s, "/rhythm/knobs/move_share", 1.3), "/rhythm/knobs/move_share",
                   ["share"])
        self.check("flat2d-vertical", lambda s: put(s, "/captions/knobs/end_beat_lead_s", -1),
                   "/captions/knobs/end_beat_lead_s", ["0 or more"])

    def test_target_given_as_one_value(self):
        self.check("flat2d-vertical", lambda s: put(s, "/captions/targets/hold_s", 1.5), "/captions/targets/hold_s",
                   ["[min, max]"])

    def test_target_range_reversed(self):
        self.check("flat2d-vertical", lambda s: put(s, "/rhythm/targets/calm_share", [0.8, 0.5]),
                   "/rhythm/targets/calm_share", ["min > max"])

    def test_unknown_target_name(self):
        self.check("flat2d-vertical", lambda s: put(s, "/rhythm/targets/calmness", [0.1, 0.2]),
                   "/rhythm/targets/calmness", ["unknown key"])

    def test_flat2d_with_a_3d_key(self):
        self.check("flat2d-vertical", lambda s: put(s, "/layout/knobs/view", {"x_px": 0, "y_px": 0, "w_px": 10, "h_px": 10}),
                   "/layout/knobs/view", ["three3d"])
        self.check("flat2d-vertical", lambda s: put(s, "/rhythm/knobs/camera_move_share", 0.5),
                   "/rhythm/knobs/camera_move_share", ["three3d"])

    def test_three3d_without_a_3d_key(self):
        self.check("three3d-vertical", lambda s: drop(s, "/art/knobs/camera"), "/art/knobs/camera", ["missing"])
        self.check("three3d-vertical", lambda s: drop(s, "/layout/knobs/floor"), "/layout/knobs/floor", ["missing"])

    def test_flat2d_needs_the_art_band_three3d_does_not(self):
        self.check("flat2d-vertical", lambda s: drop(s, "/layout/knobs/art"), "/layout/knobs/art", ["missing"])
        self.assertNotIn("art", sample("three3d-vertical")["layout"]["knobs"])     # passes without it (Samples)
        s = copy.deepcopy(sample("three3d-vertical"))
        s["layout"]["knobs"]["art"] = copy.deepcopy(sample("flat2d-vertical")["layout"]["knobs"]["art"])
        d = H.tmp(self, "vf-spec-")
        path = os.path.join(d, "format.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(s, f)
        self.assertEqual(run("validate", path).returncode, 0)

    def test_long_without_sections(self):
        self.check("flat2d-landscape", lambda s: put(s, "/meta/length", "long"), "/script/rules/sections", ["missing"])

    def test_long_with_sections_passes_and_by_section_is_long_only(self):
        s = copy.deepcopy(sample("flat2d-landscape"))
        s["meta"]["length"] = "long"
        s["script"]["rules"]["sections"] = [{"kind": "intro", "title": "Hook", "sentences": [2, 4]},
                                            {"kind": "chapter", "title": "Why", "sentences": [8, 14]},
                                            {"kind": "outro", "title": "Wrap", "sentences": [1, 3]}]
        s["rhythm"]["targets"]["by_section"] = {"intro": {"calm_share": [0.4, 0.6]}}
        d = H.tmp(self, "vf-spec-")
        path = os.path.join(d, "format.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(s, f)
        p = run("validate", path)
        self.assertEqual(p.returncode, 0, p.stdout)
        self.check("flat2d-landscape", lambda s: put(s, "/rhythm/targets/by_section", {"intro": {"calm_share": [0.4, 0.6]}}),
                   "/rhythm/targets/by_section", ["long"])

    def test_art_band_below_the_canvas(self):
        self.check("flat2d-vertical", lambda s: put(s, "/layout/knobs/art/h_px", 1600), "/layout/knobs/art",
                   ["top_px + h_px", "1920"])

    def test_title_box_outside_the_canvas(self):
        self.check("flat2d-vertical", lambda s: put(s, "/layout/knobs/title/w_px", 1000), "/layout/knobs/title",
                   ["x_px + w_px"])

    def test_caption_line_outside_the_canvas(self):
        self.check("flat2d-vertical", lambda s: put(s, "/captions/knobs/one_line_y_px", 1900),
                   "/captions/knobs/one_line_y_px", ["canvas"])
        self.check("flat2d-vertical", lambda s: put(s, "/captions/knobs/two_line_y_px", [1456, 1369]),
                   "/captions/knobs/two_line_y_px", ["above"])

    def test_persistent_and_view_outside_the_canvas(self):
        badge = {"id": "logo", "kind": "badge", "text": "Q", "x_px": 1200, "y_px": 40, "size_px": 40,
                 "color": "#FFFFFF", "bg": "#222222", "r_px": 12}
        self.check("flat2d-vertical", lambda s: put(s, "/layout/knobs/persistent", [badge]),
                   "/layout/knobs/persistent/0", ["canvas"])
        self.check("three3d-square", lambda s: put(s, "/layout/knobs/view/w_px", 1300), "/layout/knobs/view",
                   ["x_px + w_px"])

    def test_absolute_and_parent_asset_paths(self):
        self.check("flat2d-vertical", lambda s: put(s, "/layout/assets/font", "/etc/fonts/x.ttf"), "/layout/assets/font",
                   ["relative"])
        self.check("flat2d-vertical", lambda s: put(s, "/audio/assets/music", "music/../../x.mp3"), "/audio/assets/music",
                   [".."])

    def raw(self, text, *extra):
        d = H.tmp(self, "vf-spec-")
        path = os.path.join(d, "format.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return run("validate", path, *extra)

    def test_nan_and_infinity_are_not_numbers(self):
        base = json.dumps(sample("flat2d-vertical"))
        for old, new, where in (('"move_share": 0.78', '"move_share": NaN', "/rhythm/knobs/move_share"),
                                ('"lufs": [-17.2, -15.1]', '"lufs": [NaN, -15.1]', "/audio/targets/lufs"),
                                ('"size_px": 88', '"size_px": Infinity', "/captions/knobs/size_px"),
                                ('"size_px": 88', '"size_px": 1e999', "/captions/knobs/size_px")):
            self.assertIn(old, base)
            p = self.raw(base.replace(old, new, 1))
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            self.assertTrue(any(ln.startswith(where + ":") for ln in p.stdout.splitlines()), (new, p.stdout))

    def test_duplicate_key(self):
        base = json.dumps(sample("flat2d-vertical"))
        p = self.raw(base.replace('"move_share": 0.78', '"move_share": "bad", "move_share": 0.78', 1))
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("/rhythm/knobs/move_share: key given more than once", p.stdout)

    def test_url_dot_and_null_font_paths(self):
        self.check("flat2d-vertical", lambda s: put(s, "/layout/assets/font", "http://evil/x.ttf"), "/layout/assets/font",
                   ["not a URL"])
        self.check("flat2d-vertical", lambda s: put(s, "/layout/assets/font", "."), "/layout/assets/font", ["file path"])
        self.check("flat2d-vertical", lambda s: put(s, "/audio/assets/music", "./"), "/audio/assets/music", ["file path"])
        self.check("flat2d-vertical", lambda s: put(s, "/layout/assets/font", None), "/layout/assets/font", ["null"])

    def test_hook_title_needs_time_and_fits_its_box(self):
        def hook0(s):
            put(s, "/layout/knobs/title/when", "hook")
            put(s, "/layout/knobs/title/hook_s", 0)
        self.check("flat2d-vertical", hook0, "/layout/knobs/title/hook_s", ["above 0"])
        self.check("flat2d-vertical", lambda s: put(s, "/layout/knobs/title/size_px", 900), "/layout/knobs/title/size_px",
                   ["taller than the title box"])

    def test_poses_and_expressions_do_not_repeat(self):
        self.check("flat2d-vertical", lambda s: put(s, "/character/knobs/poses", ["base", "base"]), "/character/knobs/poses",
                   ["repeat"])
        self.check("three3d-vertical", lambda s: put(s, "/character/knobs/expressions", ["joy", "joy"]),
                   "/character/knobs/expressions", ["repeat"])

    def test_l0_l1_have_no_faces(self):
        def lv(level, ex):
            def f(s):
                put(s, "/character/knobs/level", level)
                put(s, "/character/knobs/expressions", ex)
            return f
        self.check("flat2d-vertical", lv("L0", ["joy"]), "/character/knobs/expressions", ["no faces"])
        self.check("flat2d-vertical", lv("L1", ["base", "joy"]), "/character/knobs/expressions", ["no faces"])
        for ok in (lv("L1", ["base"]), lv("L0", [])):
            s = copy.deepcopy(sample("flat2d-vertical"))
            ok(s)
            p = self.raw(json.dumps(s))
            self.assertEqual(p.returncode, 0, p.stdout)

    def test_color_form(self):
        self.check("flat2d-vertical", lambda s: put(s, "/layout/knobs/title/fg", "#fff"), "/layout/knobs/title/fg",
                   ["#RRGGBB"])
        self.check("flat2d-vertical", lambda s: put(s, "/art/knobs/palette/navy", "navy"), "/art/knobs/palette/navy",
                   ["#RRGGBB"])

    def test_enum_outside(self):
        self.check("flat2d-vertical", lambda s: put(s, "/layout/knobs/title/kind", "pill"), "/layout/knobs/title/kind",
                   ["one of", "chip"])
        self.check("three3d-vertical", lambda s: put(s, "/art/knobs/camera/default_rig", "dolly_zoom"),
                   "/art/knobs/camera/default_rig", ["one of"])

    def test_missing_required_leaf(self):
        self.check("flat2d-vertical", lambda s: drop(s, "/captions/knobs/color"), "/captions/knobs/color", ["missing"])

    def test_default_rig_must_be_in_the_rig_list(self):
        self.check("three3d-vertical", lambda s: put(s, "/art/knobs/camera/rigs", ["static", "orbit"]),
                   "/art/knobs/camera/default_rig", ["rigs"])

    def test_gradient_stops_match_colors(self):
        self.check("flat2d-vertical", lambda s: put(s, "/layout/knobs/background/stops_share", [0, 1]),
                   "/layout/knobs/background/stops_share", ["colors"])

    def test_profile_must_fit_the_canvas(self):
        self.check("flat2d-vertical", lambda s: put(s, "/meta/profile", "landscape"), "/meta/profile", ["canvas"])

    def test_rules_are_strings(self):
        self.check("flat2d-vertical", lambda s: put(s, "/captions/rules", ["ok", 3]), "/captions/rules/1", ["string"])

    def test_unreadable_input_exits_2(self):
        d = H.tmp(self, "vf-spec-")
        self.assertEqual(run("validate", os.path.join(d, "nope.json")).returncode, 2)
        bad = os.path.join(d, "bad.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual(run("validate", bad).returncode, 2)

    def test_json_output(self):
        s = copy.deepcopy(sample("flat2d-square"))
        put(s, "/captions/knobs/size_px", "big")
        d = H.tmp(self, "vf-spec-")
        path = os.path.join(d, "format.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(s, f)
        p = run("validate", path, "--json")
        self.assertEqual(p.returncode, 1)
        out = json.loads(p.stdout)
        self.assertFalse(out["ok"])
        self.assertIn("/captions/knobs/size_px", [x["path"] for x in out["problems"]])
        good = json.loads(run("validate", os.path.join(SAMPLES, "flat2d-square.json"), "--json").stdout)
        self.assertTrue(good["ok"])
        self.assertEqual((good["id"], good["family"], good["canvas"]), ("sample-flat2d-square", "flat2d",
                                                                         {"w": 1080, "h": 1080, "fps": 30}))


class Sources(unittest.TestCase):
    def check(self, change, key, words):
        src = copy.deepcopy(sources("flat2d-vertical"))
        change(src)
        d = H.tmp(self, "vf-src-")
        path = os.path.join(d, "s.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(src, f)
        p = run("validate", os.path.join(SAMPLES, "flat2d-vertical.json"), "--sources", path)
        self.assertEqual(p.returncode, 1, p.stdout)
        lines = [ln for ln in p.stdout.splitlines() if ln.startswith("sources " + key + ":")]
        self.assertTrue(lines, p.stdout)
        for w in words:
            self.assertTrue(any(w in ln for ln in lines), "%r not in %s" % (w, lines))

    def test_measured_needs_the_measure_version(self):
        d = H.tmp(self, "vf-src-")
        s = copy.deepcopy(sample("flat2d-vertical"))
        put(s, "/meta/made_with/measure", None)
        path = os.path.join(d, "format.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(s, f)
        p = run("validate", path, "--sources", os.path.join(SAMPLES, "flat2d-vertical.sources.json"))
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("/meta/made_with/measure", p.stdout)
        # without measured entries a null measure version is fine
        p = run("validate", os.path.join(SAMPLES, "flat2d-square.json"), "--sources",
                os.path.join(SAMPLES, "flat2d-square.sources.json"))
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_duplicate_source_entry(self):
        d = H.tmp(self, "vf-src-")
        path = os.path.join(d, "s.json")
        text = json.dumps(sources("flat2d-vertical"))
        first = next(iter(sources("flat2d-vertical")))
        with open(path, "w", encoding="utf-8") as f:
            f.write(text[:-1] + ", %s: %s}" % (json.dumps(first), json.dumps(sources("flat2d-vertical")[first])))
        p = run("validate", os.path.join(SAMPLES, "flat2d-vertical.json"), "--sources", path)
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("more than once", p.stdout)

    def test_when_is_a_date(self):
        src = copy.deepcopy(sources("flat2d-vertical"))
        key = next(iter(src))
        src[key]["when"] = "2026-12-14"
        path = os.path.join(H.tmp(self, "vf-src-"), "s.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(src, f)
        p = run("validate", os.path.join(SAMPLES, "flat2d-vertical.json"), "--sources", path)
        self.assertEqual(p.returncode, 0, p.stdout)
        self.check(lambda s: s[key].__setitem__("when", "yesterday"), key, ["when"])

    def test_path_not_in_the_spec(self):
        self.check(lambda s: s.__setitem__("/captions/knobs/nope_px", {"kind": "knob", "src": "default", "owner": "human"}),
                   "/captions/knobs/nope_px", ["not a path"])

    def test_kind_must_match_the_path(self):
        self.check(lambda s: s.__setitem__("/captions/targets/hold_s", {"kind": "knob", "src": "measured", "owner": "human",
                                                                          "refs": ["ref1"]}),
                   "/captions/targets/hold_s", ["kind"])

    def test_src_owner_refs_round(self):
        self.check(lambda s: s.__setitem__("/captions/knobs/color", {"kind": "knob", "src": "guessed", "owner": "human"}),
                   "/captions/knobs/color", ["src"])
        self.check(lambda s: s.__setitem__("/captions/knobs/color", {"kind": "knob", "src": "default"}),
                   "/captions/knobs/color", ["owner"])
        self.check(lambda s: s.__setitem__("/captions/knobs/color", {"kind": "knob", "src": "measured", "owner": "human"}),
                   "/captions/knobs/color", ["refs"])
        self.check(lambda s: s.__setitem__("/captions/knobs/color", {"kind": "knob", "src": "chosen", "owner": "human"}),
                   "/captions/knobs/color", ["round"])
        self.check(lambda s: s.__setitem__("/captions/rules", {"kind": "rule", "src": "default", "owner": "human"}),
                   "/captions/rules", ["owner"])

    def test_group_paths_are_allowed_and_defaults_are_counted(self):
        p = run("validate", os.path.join(SAMPLES, "flat2d-landscape.json"),
                "--sources", os.path.join(SAMPLES, "flat2d-landscape.sources.json"), "--json")
        self.assertEqual(p.returncode, 0, p.stdout)
        out = json.loads(p.stdout)
        self.assertGreater(out["sources"]["default"], 0)
        self.assertIn("/layout/knobs/title", sources("flat2d-landscape"))


class Commands(unittest.TestCase):
    def test_paths_lists_every_leaf(self):
        f = os.path.join(SAMPLES, "flat2d-vertical.json")
        p = run("paths", f)
        self.assertEqual(p.returncode, 0, p.stderr)
        paths = p.stdout.split()
        self.assertIn("/captions/knobs/size_px", paths)
        self.assertIn("/art/knobs/palette/navy", paths)
        self.assertIn("/captions/knobs/two_line_y_px", paths)
        n = int(run("validate", f).stdout.strip().splitlines()[-1].split(", ")[-1].split()[0])
        self.assertEqual(len(paths), n)
        for path in paths[:40]:
            g = run("get", f, path)
            self.assertEqual(g.returncode, 0, path)
            self.assertEqual(json.loads(g.stdout), dig(sample("flat2d-vertical"), path))

    def test_get(self):
        f = os.path.join(SAMPLES, "flat2d-vertical.json")
        self.assertEqual(json.loads(run("get", f, "/layout/knobs/title/x_px").stdout), 179)
        self.assertEqual(json.loads(run("get", f, "/layout/knobs/art").stdout)["top_px"], 430)
        self.assertEqual(run("get", f, "/layout/knobs/nope").returncode, 1)

    def test_schema_checks_itself(self):
        p = run("schema")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertRegex(p.stdout.strip().splitlines()[-1], r"^OK schema 0\.1 \(\d+ leaves\)$")
        schema = H.read_json(os.path.join(FORGE, "schema", "format.schema.json"))
        self.assertEqual(schema["schema_version"], "0.1")
        del schema["tree"]["captions"]["keys"]["knobs"]["keys"]["size_px"]["doc"]
        schema["tree"]["rhythm"]["keys"]["knobs"]["keys"]["move_share"]["unit"] = "s"
        d = H.tmp(self, "vf-schema-")
        path = os.path.join(d, "s.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(schema, f)
        p = run("schema", "--schema", path)
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("/captions/knobs/size_px: ", p.stdout)
        self.assertIn("/rhythm/knobs/move_share: ", p.stdout)

    def test_sources_schema_is_readable(self):
        s = H.read_json(os.path.join(FORGE, "schema", "sources.schema.json"))
        self.assertEqual(s["schema_version"], "0.1")
        self.assertEqual(s["entry"]["keys"]["src"]["enum"], ["measured", "chosen", "given", "calibrated", "default"])


if __name__ == "__main__":
    unittest.main()
