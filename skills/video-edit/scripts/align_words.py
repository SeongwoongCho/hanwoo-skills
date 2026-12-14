#!/usr/bin/env python3
"""align_words.py (shorts-edit) — 측정기는 video-measure 스킬로 옮겨졌다. 이 파일은 받은 인자를 그대로 넘기는 전달 스크립트다.

이웃 스킬 폴더(이 스킬 폴더 옆의 video-measure/scripts/align_words.py)를 찾아 같은 파이썬으로 실행한다.
명령과 옵션은 전과 같다. 찾지 못하면 설치하는 법을 말하고 종료 코드 2 로 끝난다.
"""
import os
import subprocess
import sys

NAME = "align_words.py"
HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS_DIR = os.path.dirname(os.path.dirname(HERE))          # 스킬들이 놓인 폴더(HERE 는 <그 폴더>/shorts-edit/scripts)
TARGET = os.path.join(SKILLS_DIR, "video-measure", "scripts", NAME)


def main():
    if not os.path.isfile(TARGET):
        print("오류: video-measure 스킬을 찾지 못했다(" + TARGET + " 이 없다).\n"
              "  측정 도구는 shorts-edit 옆에 놓인 video-measure 스킬에 있다. 이렇게 설치한다:\n"
              "    저장소에서  tools/install-skills.sh --target \"" + SKILLS_DIR + "\" video-measure\n"
              "    또는 video-measure 폴더를 " + SKILLS_DIR + " 아래에 복사한다.", file=sys.stderr)
        sys.exit(2)
    cmd = [sys.executable, "-I", TARGET] + sys.argv[1:]
    if os.name == "nt":
        sys.exit(subprocess.call(cmd))
    os.execv(sys.executable, cmd)


if __name__ == "__main__":
    main()
