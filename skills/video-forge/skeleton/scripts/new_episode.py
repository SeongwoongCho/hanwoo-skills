#!/usr/bin/env python3
"""new_episode - start an episode folder: a script frame, a scene-code frame and empty notes.

  python3 -I scripts/new_episode.py <episode dir> --title "line1|line2" [--sentences N] [--spec format.json]

Writes <episode dir>/script.json (id, title, scenes[{ev, n, caps, facts}] with N placeholder sentences whose caption
word counts already match), scene.js (calls the stage of this format's family; the chip comes from the timeline's
title), and edit-notes.md. The folder must not exist (exit 1). Exit 2 on bad arguments. Standard library only.
"""
import sys
sys.dont_write_bytecode = True          # keep __pycache__ out of the skill folder
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)

PLACEHOLDER = {"ko": "여기에 이 장면에서 읽을 문장을 쓴다.", "en": "Write the sentence read in this scene here."}

SCENE = {
    "flat2d": """// Scene code of this episode. One drawing per scene kind (ev); see reference/scene-guide.md and examples/ep-000/.
// The chip (title) comes from the timeline's title; pass stage(tl, { chip: [...] }) only to override it.
import { stage } from '../runtime/stage.js';

export async function init(THREE, renderer, tl) {
  const st = stage(tl);
  const L = {};
  for (const s of tl.scenes) if (!L[s.ev]) st.layer(L, s.ev);
  // draw into L[ev] here, one block per scene kind
  return st.mount(L, (ev, local) => {});
}
""",
    "three3d": """// Scene code of this episode. One build per scene kind (ev); see reference/scene-guide.md and examples/ep-000/.
// The chip (title) comes from the timeline's title; pass stage3d(THREE, renderer, tl, { chip: [...] }) only to override it.
import { stage3d } from '../runtime/stage.js';

export async function init(THREE, renderer, tl) {
  const st = stage3d(THREE, renderer, tl);
  const anims = {};
  // anims[ev] = (local, t) => { ... } for each scene kind
  return st.mount(null, (ev, local, t) => { if (anims[ev]) anims[ev](local, t); });
}
""",
}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Start an episode folder (see the module text).")
    ap.add_argument("dir")
    ap.add_argument("--title", required=True, help='chip lines, "line1|line2"')
    ap.add_argument("--sentences", type=int, default=8)
    ap.add_argument("--spec", default=os.path.join(SKILL, "format.json"))
    a = ap.parse_args(argv)
    if a.sentences < 1:
        sys.stderr.write("error: --sentences must be 1 or more\n")
        return 2
    if os.path.exists(a.dir):
        sys.stderr.write("error: %s exists; pick a new episode folder\n" % a.dir)
        return 1
    try:
        with open(a.spec, encoding="utf-8") as f:
            meta = json.load(f)["meta"]
    except (OSError, ValueError, KeyError) as e:
        sys.stderr.write("error: cannot read the spec %s: %s\n" % (a.spec, e))
        return 2
    family = meta["engine"]["family"]
    lang = "ko" if meta.get("lang", "ko") == "ko" else "en"
    lines = (a.title.split("|") + [""])[:2]
    n = PLACEHOLDER[lang]
    script = {"id": os.path.basename(os.path.normpath(a.dir)), "title": [l.strip() for l in lines],
              "scenes": [{"ev": "s%d" % (i + 1), "n": n, "caps": [[len(n.split()), n]], "facts": []}
                         for i in range(a.sentences)]}
    os.makedirs(a.dir)
    with open(os.path.join(a.dir, "script.json"), "w", encoding="utf-8") as f:
        json.dump(script, f, ensure_ascii=False, indent=1)
        f.write("\n")
    with open(os.path.join(a.dir, "scene.js"), "w", encoding="utf-8") as f:
        f.write(SCENE[family])
    notes = os.path.join(SKILL, "assets", "templates", "edit-notes.md")
    text = open(notes, encoding="utf-8").read() if os.path.isfile(notes) else "# edit notes\n"
    with open(os.path.join(a.dir, "edit-notes.md"), "w", encoding="utf-8") as f:
        f.write(text.replace("<편 id>", script["id"]).replace("<episode id>", script["id"]))
    print("new episode %s: script.json (%d scenes), scene.js (%s), edit-notes.md" % (a.dir, a.sentences, family))
    return 0


if __name__ == "__main__":
    sys.exit(main())
