#!/usr/bin/env python3
"""align_words — 말소리 파일에서 낱말 시각을 뽑는다(대본이 있으면 대본 낱말에 시각을 붙인다).

필요한 것: faster-whisper. 기본 파이썬에 없으면 uv 로 한 번만 얹어 돌린다.

  uv run -q --no-project --with faster-whisper python -I align_words.py 말소리.wav -o words.json --lang ko --script 대본.txt

- 가능하면 음악이 섞이지 않은 말소리 트랙을 준다.
- 대본(--script)을 주면 인식 결과의 글자 대신 대본의 낱말이 그대로 나오고, 시각만 인식 결과에서 가져온다.
  숫자·외래어처럼 인식 글자와 대본 글자가 다른 곳은 앞뒤 낱말 사이를 글자 수 비례로 나눠 채운다(표시: "src": "interp").
- TTS 도구가 낱말·글자 시각을 직접 주면 그것이 더 정확하다. 그 값을 [{"word","start","end"}] 로 바꿔 쓰면 된다.
- 쉼 뒤 낱말의 시작은 소리에 맞춰 자동으로 고친다(전체가 밀렸으면 먼저 통째로 옮긴다). 고치기 전 상태는 출력과 JSON 의 time_fix 에 남는다.
- 쉼 없이 이어지는 낱말은 소리로 확인되지 않는다. 미리보기에서 빠른 구절을 귀로 확인한다.
"""
import argparse
import difflib
import json
import os
import re
import sys


def die(msg):
    print("오류: " + msg, file=sys.stderr)
    sys.exit(2)


def norm(s):
    """글자와 숫자만 남긴다(어느 문자 체계든). 문장 부호와 빈칸은 뺀다."""
    return re.sub(r"[\W_]", "", s).lower()


def transcribe(audio, lang, model_name, threads, hint=None):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        die("faster-whisper 가 없다. 이렇게 돌린다:\n  uv run -q --no-project --with faster-whisper python -I "
            + sys.argv[0] + " " + " ".join(sys.argv[1:]))
    # 소리는 ffmpeg 로 직접 풀어 넘긴다(인식 라이브러리의 디코더 버전 문제를 피한다).
    import subprocess
    import numpy as np
    p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", audio, "-vn", "-ac", "1", "-ar", "16000",
                        "-f", "f32le", "-"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0 or not p.stdout:
        die("소리를 읽지 못했다: " + p.stderr.decode("utf-8", "replace")[-300:])
    samples = np.frombuffer(p.stdout, dtype=np.float32)
    model = WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=threads)
    # 대본 앞부분을 귀띔으로 주면 숫자·고유명사를 대본 표기대로 받아 적는 경우가 늘어난다.
    segs, info = model.transcribe(samples, language=lang, word_timestamps=True, vad_filter=False,
                                  condition_on_previous_text=False, initial_prompt=hint or None)
    words = []
    for seg in segs:
        for w in seg.words or []:
            text = w.word
            if words and not text.startswith(" ") and lang not in ("ja", "zh"):
                words[-1]["word"] += text.strip()          # 빈칸 없이 이어진 토큰은 앞 낱말에 붙인다
                words[-1]["end"] = round(float(w.end), 3)
                continue
            if text.strip():
                words.append({"word": text.strip(), "start": round(float(w.start), 3), "end": round(float(w.end), 3)})
    return words, getattr(info, "duration", None)


def align_to_script(rec, script_text):
    """대본 낱말마다 시각을 붙인다. 글자 단위로 맞춰서 띄어쓰기 차이에 흔들리지 않게 한다."""
    s_words = script_text.split()
    rec_chars = []                       # (글자, 시작, 끝)
    for w in rec:
        chars = norm(w["word"])
        if not chars:
            continue
        step = (w["end"] - w["start"]) / len(chars)
        for i, ch in enumerate(chars):
            rec_chars.append((ch, w["start"] + i * step, w["start"] + (i + 1) * step))
    s_chars = []                         # (글자, 낱말 번호)
    for wi, w in enumerate(s_words):
        for ch in norm(w):
            s_chars.append((ch, wi))
    if not rec_chars or not s_chars:
        die("인식 결과나 대본이 비어 있다.")
    sm = difflib.SequenceMatcher(None, "".join(c for c, _ in s_chars), "".join(c for c, _, _ in rec_chars),
                                 autojunk=False)
    t0 = [None] * len(s_chars)
    t1 = [None] * len(s_chars)
    for a, b, n in sm.get_matching_blocks():
        for k in range(n):
            t0[a + k], t1[a + k] = rec_chars[b + k][1], rec_chars[b + k][2]
    matched = sum(1 for v in t0 if v is not None)
    # 안 맞은 글자는 앞뒤로 맞은 글자 사이를 고르게 나눈다.
    i = 0
    n = len(s_chars)
    while i < n:
        if t0[i] is not None:
            i += 1
            continue
        j = i
        while j < n and t0[j] is None:
            j += 1
        left = t1[i - 1] if i > 0 else rec_chars[0][1]
        right = t0[j] if j < n else rec_chars[-1][2]
        span = max(0.0, right - left) / (j - i)
        for k in range(i, j):
            t0[k] = left + (k - i) * span
            t1[k] = left + (k - i + 1) * span
        i = j
    out, pos = [], 0
    was_matched = [False] * n
    for a, b, m in sm.get_matching_blocks():
        for k in range(m):
            was_matched[a + k] = True
    prefix = ""
    for wi, w in enumerate(s_words):
        m = len(norm(w))
        if m == 0:                        # 문장 부호만 있는 토큰: 앞 낱말에 붙이고, 맨 앞이면 다음 낱말 앞에 붙인다
            if out:
                out[-1]["word"] += w
            else:
                prefix += w
            continue
        first, last = pos, pos + m - 1
        hit = sum(1 for k in range(first, last + 1) if was_matched[k])
        out.append({"word": prefix + w, "start": round(t0[first], 3), "end": round(max(t1[last], t0[first] + 0.02), 3),
                    "src": "match" if was_matched[first] and hit >= (m + 1) // 2 else "interp"})
        prefix = ""
        pos += m
    return out, matched / n


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("audio")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--lang", default="ko")
    ap.add_argument("--model", default="large-v3-turbo", help="small / medium / large-v3-turbo … (메모리가 모자라면 small)")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--script", help="대본 글 파일(낱말을 대본대로 내고 싶을 때)")
    ap.add_argument("--from-words", help="이미 뽑아 둔 낱말 시각 JSON 을 대본에만 맞춘다(인식을 다시 돌리지 않는다)")
    ap.add_argument("--no-snap", action="store_true",
                    help="쉼 뒤 낱말의 시작을 소리에 맞추는 보정을 끈다(음악이 섞인 트랙이면 끈다)")
    ap.add_argument("--min-pause", type=float, default=0.10, help="보정에 쓸 쉼의 최소 길이(초)")
    a = ap.parse_args()
    if a.from_words:
        with open(a.from_words, encoding="utf-8") as f:
            data = json.load(f)
        # 받는 꼴: [{word,start,end}], {"words":[..]}, {"segments":[{"words":[..]}]}(Whisper·WhisperX)
        if isinstance(data, dict) and isinstance(data.get("words"), list):
            raw = data["words"]
        elif isinstance(data, dict) and isinstance(data.get("segments"), list):
            raw = [w for seg in data["segments"] if isinstance(seg, dict) for w in (seg.get("words") or [])]
        elif isinstance(data, list):
            raw = data
        else:
            die("--from-words 파일에서 낱말 목록(words 나 segments[].words)을 찾지 못했다.")
        num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
        rec, dropped = [], 0
        for w in raw:
            if not isinstance(w, dict) or not num(w.get("start")):
                dropped += 1                                  # 시각이 없는 낱말(WhisperX 가 못 맞춘 숫자 따위)
                continue
            text = str(w.get("word", w.get("text", w.get("w", "")))).strip()
            rec.append({"word": text, "start": float(w["start"]),
                        "end": float(w["end"]) if num(w.get("end")) else None})
        for i, w in enumerate(rec):                           # 끝 시각이 없으면 다음 낱말의 시작으로 채운다
            if w["end"] is None:
                w["end"] = rec[i + 1]["start"] if i + 1 < len(rec) else w["start"] + 0.3
        if dropped:
            print(f"참고: 시작 시각이 없는 낱말 {dropped}개는 뺐다" + ("(대본을 주면 그 자리는 앞뒤 낱말 사이를 나눠 채운다)." if a.script else "."))
    else:
        hint = None
        if a.script:
            with open(a.script, encoding="utf-8") as f:
                hint = " ".join(f.read().split())[:200]
        rec, _ = transcribe(a.audio, a.lang, a.model, a.threads, hint)
    if not rec:
        die("낱말을 하나도 인식하지 못했다.")
    words, ratio = rec, None
    if a.script:
        with open(a.script, encoding="utf-8") as f:
            words, ratio = align_to_script(rec, f.read())
    snapped, fix_info = None, None
    if not a.no_snap:
        # 음성 인식은 쉼을 다음 낱말 앞에 붙여, 쉼 뒤 낱말의 시작을 0.1~0.3초 이르게 찍는 일이 흔하다.
        # 소리에서 쉼을 직접 찾아 그 낱말들의 시작을 소리가 다시 나는 시각으로 옮긴다(onsets --fix 와 같은 방법).
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            sys.dont_write_bytecode = True                      # 스킬 폴더에 __pycache__ 를 남기지 않는다
            import shorts_kit as K
            rms = K.rms_track(a.audio)
            ons, thr = K.pause_onsets(rms, a.min_pause)
            rep = K.analyze_words(words, ons, K.last_sound_time(rms, thr))
            n_p = len(ons)
            spread = K.pct(rms, 90) - max(-90.0, K.pct(rms, 5))  # 말소리와 쉼의 바닥 사이. 30dB 미만이면 음악·잡음이 깔린 트랙이다
            early = sum(1 for x in rep["anchors"] if (rep["view"][x["k"]]["start"] - x["p1"]) * 30 < -2)
            fix_info = {"pauses": n_p, "anchors": len(rep["anchors"]), "pauses_inside_word": len(rep["inside"]),
                        "pauses_without_word": len(rep["unmatched"]), "early_before_fix": early,
                        "global_shift_ms": int(round(rep["estimate"]["shift"] * 1000)) if rep["estimate"]["significant"] else 0,
                        "shift_decision": rep["decision"], "shift_added_ms": -int(round(rep["shift"] * 1000)),
                        "speech_to_floor_db": round(spread, 1)}
            if n_p >= 5 and (len(rep["inside"]) + len(rep["unmatched"])) > 0.3 * n_p:
                fix_info["applied"] = False
                print(f"참고: 쉼 보정을 하지 않았다. 낱말 경계가 소리의 쉼과 맞지 않는다(쉼 {n_p}곳 가운데 낱말 한가운데 "
                      f"{len(rep['inside'])}곳, 짝 없음 {len(rep['unmatched'])}곳). 음악이 섞인 트랙이면 --no-snap 으로 돌리고, "
                      "아니면 인식이 틀린 곳이 많다는 뜻이니 onsets --spectro 로 확인한다.")
            elif spread < 30.0:
                fix_info["applied"] = False
                print(f"참고: 쉼 보정을 하지 않았다. 말소리와 쉼의 바닥 사이가 {spread:.0f}dB 뿐이라 음악이나 잡음이 깔린 트랙으로 보인다"
                      "(거기서 찾은 쉼은 음악의 셈여림일 수 있다). 말소리만 있는 트랙이 있으면 그것으로 다시 돌린다.")
            elif rep["decision"] == "drift":
                fix_info["applied"] = False
                print("참고: 쉼 보정을 하지 않았다. 낱말 시각이 시간에 따라 점점 벌어지는 것으로 보인다"
                      f"({rep['drift']['total_ms']:+d}ms). 소리 파일과 낱말 시각이 같은 것에서 나왔는지 확인한다.")
            elif rep["decision"] == "ambiguous":
                fix_info["applied"] = False
                print(f"참고: 쉼 보정을 하지 않았다. 쉼 뒤 낱말들이 소리보다 {abs(rep['estimate']['shift']) * 1000:.0f}ms "
                      f"{'늦게' if rep['estimate']['shift'] > 0 else '이르게'} 찍혀 있는데, 전체가 밀린 것인지 쉼 뒤 낱말만 어긋난 것인지 "
                      "소리만으로 가릴 수 없다. shorts_kit.py onsets --spectro 로 확인한 뒤 onsets --fix 에 --shift 를 같이 준다.")
            else:
                snapped, skipped = K.apply_word_fix(words, rep)
                fix_info.update({"applied": True, "snapped": len(snapped), "skipped": skipped})
        except SystemExit:
            raise
        except Exception as e:                                   # 보정이 안 돼도 정렬 결과는 남긴다
            print(f"참고: 쉼 보정을 하지 못했다({e}). onsets --fix 로 따로 한다.")
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump({"audio": a.audio, "lang": a.lang, "words": words, "recognized": rec if a.script else None,
                   "snapped": len(snapped) if snapped is not None else None, "time_fix": fix_info},
                  f, ensure_ascii=False, indent=1)
    dur = words[-1]["end"] - words[0]["start"]
    chars = sum(len(norm(w["word"])) for w in words)
    print(f"{a.out}  낱말 {len(words)}개, {words[0]['start']:.2f}~{words[-1]['end']:.2f}초, "
          f"말 속도 {chars / max(dur, 0.1):.1f}자/초 · {len(words) / max(dur, 0.1):.2f}낱말/초")
    if ratio is not None:
        n_script = len(open(a.script, encoding="utf-8").read().split())
        if len(words) != n_script:
            print(f"참고: 대본은 빈칸으로 나눠 {n_script}토막인데 낱말은 {len(words)}개다(문장 부호만 있는 토막을 옆 낱말에 붙였다). "
                  "화면 나눔 파일을 고칠 때는 이 낱말 수를 기준으로 한다.")
        interp = [w for w in words if w.get("src") == "interp"]
        print(f"대본과 맞은 글자 {ratio * 100:.0f}%, 앞뒤에서 채운 낱말 {len(interp)}개"
              + (": " + ", ".join(f"{w['word']}({w['start']:.2f})" for w in interp[:10]) if interp else ""))
        if ratio < 0.85:
            print("주의: 맞은 비율이 낮다. 대본이 실제 말과 다르거나 인식이 틀렸다. 채운 낱말의 시각을 onsets 로 확인한다.")
    if snapped is not None:
        big = max([abs(o - n) for _, o, n in snapped], default=0.0)
        if fix_info["shift_added_ms"]:
            print(f"전체 보정: 낱말 시각 전체가 소리보다 {abs(fix_info['shift_added_ms'])}ms "
                  f"{'늦어' if fix_info['shift_added_ms'] < 0 else '일러'} 전체에 {fix_info['shift_added_ms']:+d}ms 를 더했다.")
        print(f"쉼 보정: 소리에서 찾은 쉼 {fix_info['pauses']}곳 가운데 보정 전에 2프레임 넘게 이르던 낱말이 {fix_info['early_before_fix']}개였다. "
              f"쉼 뒤 낱말 {len(snapped)}개의 시작을 소리가 다시 나는 시각으로 옮겼다(가장 크게 {big * 1000:.0f}ms)"
              + (f", {fix_info['skipped']}곳은 옮기면 순서가 깨져 그대로 뒀다" if fix_info.get("skipped") else "") + ".")
        print("  쉼 뒤 낱말은 같은 쉼에 맞춘 것이라 onsets 로 다시 재면 당연히 맞게 나온다(검증이 아니다). "
              "쉼 없이 이어지는 낱말은 인식 결과 그대로이고 소리로 확인되지 않았다 — 미리보기에서 빠른 구절 2~3곳을 귀로 확인한다.")
    print("다음: shorts_kit.py onsets <말소리> --words " + a.out + " --n 8  로 쉼이 낱말 한가운데 걸린 곳·짝 없는 쉼이 없는지 본다.")


if __name__ == "__main__":
    main()
