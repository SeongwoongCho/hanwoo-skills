#!/usr/bin/env bash
# Run the test suites from the repo root.
#   tools/test.sh core  [unittest args]   standard library only, then the JS tests (tests/js/*.test.mjs)
#   tools/test.sh full  [unittest args]   adds numpy and praat-parselmouth through uv, then the JS tests; sets VF_RENDER=1 (browser tests)
#   tools/test.sh heavy [unittest args]   adds faster-whisper, sets VM_HEAVY=1 and VF_RENDER=1, then the JS tests
#   tools/test.sh js                      only the JS tests (node --test tests/js/*.test.mjs)
# Extra arguments go to unittest discover, e.g.  tools/test.sh core -p 'test_profiles.py' -k test_auto
# The JS tests and the selftest are left out when unittest arguments narrow the run.
set -euo pipefail
cd "$(dirname "$0")/.."
mode="${1:-core}"
[ $# -gt 0 ] && shift

run_js() {
  if ! command -v node >/dev/null 2>&1; then
    echo "node not found: skipping JS tests" >&2
    return 0
  fi
  node --test tests/js/*.test.mjs
}

rc=0
case "$mode" in
  js)
    run_js || rc=$? ;;
  core)
    python3 -I -B -m unittest discover -s tests -t . -v "$@" || rc=$?
    if [ $# -eq 0 ]; then run_js || rc=$?; fi ;;
  full)
    export VF_RENDER=1
    uv run -q --no-project --with numpy --with praat-parselmouth python -I -B -m unittest discover -s tests -t . -v "$@" || rc=$?
    # then the whole synthetic-video selftest and the JS tests; left out when unittest arguments narrow the run
    if [ $# -eq 0 ]; then
      uv run -q --no-project --with numpy python -I -B skills/video-measure/scripts/selftest.py --require-all || rc=$?
      run_js || rc=$?
    fi ;;
  heavy)
    export VF_RENDER=1
    VM_HEAVY=1 uv run -q --no-project --with numpy --with praat-parselmouth --with faster-whisper \
      python -I -B -m unittest discover -s tests -t . -v "$@" || rc=$?
    if [ $# -eq 0 ]; then run_js || rc=$?; fi ;;
  *)
    echo "usage: tools/test.sh [core|full|heavy|js] [unittest discover args]" >&2
    exit 2 ;;
esac
exit "$rc"
