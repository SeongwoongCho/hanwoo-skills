#!/usr/bin/env bash
# Run the test suites from the repo root.
#   tools/test.sh core  [unittest args]   standard library only
#   tools/test.sh full  [unittest args]   adds numpy and praat-parselmouth through uv
#   tools/test.sh heavy [unittest args]   adds faster-whisper and sets VM_HEAVY=1 (speech recognition tests)
# Extra arguments go to unittest discover, e.g.  tools/test.sh core -p 'test_profiles.py' -k test_auto
set -euo pipefail
cd "$(dirname "$0")/.."
mode="${1:-core}"
[ $# -gt 0 ] && shift
case "$mode" in
  core)
    exec python3 -I -B -m unittest discover -s tests -t . -v "$@" ;;
  full)
    uv run -q --no-project --with numpy --with praat-parselmouth python -I -B -m unittest discover -s tests -t . -v "$@"
    # then the whole synthetic-video selftest; left out when unittest arguments narrow the run
    [ $# -gt 0 ] || exec uv run -q --no-project --with numpy python -I -B skills/video-measure/scripts/selftest.py --require-all ;;
  heavy)
    VM_HEAVY=1 exec uv run -q --no-project --with numpy --with praat-parselmouth --with faster-whisper \
      python -I -B -m unittest discover -s tests -t . -v "$@" ;;
  *)
    echo "usage: tools/test.sh [core|full|heavy] [unittest discover args]" >&2
    exit 2 ;;
esac
