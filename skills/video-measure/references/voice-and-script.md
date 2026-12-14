# Measuring voice and script, and where it breaks

`sound_kit.py` and `script_kit.py` turn a narration into numbers: how high, how wide, how fast, how often it pauses, how bright; how many sentences, how long, in what tone, in what order. This document says how to measure them and what the numbers cannot tell you.

The output is numbers only. Nothing here produces a speaker embedding or a voice model, and the numbers are not to be used as input for cloning a voice.

## What you need

- The audio (a video file works too). A speech-only track is best.
- Word timings for that audio, if there is any music or noise under the voice. See "Getting word timings" in `references/commands.md`, or run `script_kit.py transcribe`.

```bash
S=<skill dir>/scripts
snd() { timeout 300 uv run -q --no-project --with numpy --with praat-parselmouth python -I $S/sound_kit.py "$@"; }
uv run -q --no-project --with faster-whisper python -I $S/script_kit.py transcribe ref/audio.16k.wav -o m/R1/transcript.json --lang ko
snd voice ref/audio.16k.wav --words m/R1/transcript.json --label R1 -o m/R1/voice.json
python3 -I $S/script_kit.py structure m/R1/transcript.json -o m/R1/structure.json
python3 -I $S/script_kit.py slots m/R1/structure.json --no-text -o m/R1/slots.md
```

Run speech recognition alone. It uses a lot of memory.

## Audio with music under the voice

Most finished videos have music under the narration from start to end. Four things follow.

1. **Measure pitch only inside word spans.** Without word timings the pitch tracker also follows the music. With `--words`, `voice` keeps only the voiced frames inside word spans (`f0.scope` is `words`; without word timings it is `all`) and reports the frames far from any word separately as `f0_gap` (more than 150 ms away from every word). If `f0_gap.median_hz` is clearly different from `f0.median_hz`, the first is the music and the second is the voice. On one reference short with music under the whole narration, measured by hand this way, the word spans had a median of 190 Hz and the music-only gaps 99 to 108 Hz `[measured]`.
2. **Take pauses and speaking rate from the word timings.** The sound never drops to silence, so pauses cannot be found from the signal. With `--words`, a pause is a gap between two words of at least `--min-pause` (0.18 s by default), and the rate is characters per second: over the length of the file (`chars_per_s_total`) and over the time actually spent speaking, which is the span from the first word to the last minus the pauses (`chars_per_s_speaking`). Without word timings there is no rate (the characters are unknown) and the pauses are found from the signal energy, which only works on a speech-only track. `rate.method` and `pauses.method` say which way was used.
3. **Do not trust formants, jitter and shimmer.** They are inflated by the music. Brightness (`brightness.centroid_hz`) is a value of the mixed sound as well: music under the voice inflates it. `formants` and `quality` are reported only with the praat engine, and on mixed audio they are reference values at most. In the same mix, jitter came out as 0.031 and shimmer as 0.146 `[measured]`, and neither could be taken as a property of the voice.
4. **Read `f0` next to `f0_gap`.** When the music is loud, even the pitch inside word spans is pulled toward the music: a period common to the music (66 Hz, for example) can come out as the pitch. And when the word timings are off, speech leaks into the gaps. Look at the two values side by side and judge.

`warnings` in the result lists what applied to this file. The ones that change how a number is read: pitched sound between the words (the gap frames are voiced at least 30% of the time: probably music, so brightness is inflated); fewer than 20 frames between the words (it cannot be told whether music is playing); no `--words` (pitch, brightness and pauses use the whole file, and there is no rate); formants, jitter and shimmer measured on the mix (praat engine); audio sampled below 16 kHz (brightness reads low); praat-parselmouth not installed under `--engine auto` (the autocorrelation was used, and there are no formants); words left out because they end before they start (`words_dropped`). Read it before using a number.

## Reading the `voice` result

Every key and its path: `references/commands.md`, section "`voice` result". The ones read most are `f0.median_hz` (pitch), `f0.iqr_semitones` (intonation range: the distance between the 25th and 75th percentiles, in semitones), `f0_gap.median_hz` (pitch far from any word), `f0_gap.share` (frames more than 150 ms away from every word over all pitch frames: the "gap share" of the hand measurement, not a pause share), `rate.chars_per_s_speaking`, `pauses.share` (pause time over the span from the first word to the last word) and `brightness.centroid_hz` (median spectral centroid of the frames that carry sound, inside word spans when word timings are given).

- Fewer than 20 voiced 10 ms frames (0.2 s of voicing): no pitch. The `f0` values are `null` and `unmeasured` says why.
- Voiced stretches shorter than 50 ms are not used, so very short syllables add nothing to the pitch.
- With `--engine praat` a pitch frame's time is the middle of the frame (Praat's `xs()`). A hand script that counts frame times from 0 in 0.01 s steps is about 0.02 s off from that, so its gap share can differ from `f0_gap.share` by up to about 0.006 on one video.
- Audio that Praat cannot analyse (too short for its pitch analysis, under about 0.05 s, or any other Praat error) gives `unmeasured` reading "Praat cannot analyse this … s audio:" with Praat's reason, every number `null`, and exit code 0. The `warnings` found before (words left out, a low sample rate) are kept.
- A file with no audio stream, or a silent one, gives a result whose numbers are all `null`, with `unmeasured`, and exit code 0. Then tell the user to check that the right file or track was exported, and that it is not silent or muted; a speaking rate needs word timings (`voice --words`).
- Word times that run more than 0.5 s past the end of the audio stop the command with exit code 2: they belong to another recording.
- `rate.chars` counts the letters and digits of the words.

`--engine auto` uses praat-parselmouth when it is installed and a numpy autocorrelation otherwise. Both search for pitch between 60 and 500 Hz (`settings.f0_range_hz`), and a voice outside that range is not tracked. The two engines do not give identical values: compare pitch only between results that carry the same `pitch_engine`, and measure a target and its candidates with the same engine.

## Choosing among candidate voices

`voice-rank` orders candidate `voice` results by their weighted distance from a target (`--weights f0=1,range=0.5,rate=1,pause=0.5,bright=0.5`). For every item the difference from the target is counted in steps (1 semitone for the median pitch and for the range, 10% for the rate, 0.05 for the pause share, a quarter of an octave for brightness), and the weighted mean of the steps is the distance. An item that is missing on either side is left out and listed in `missing`, and `compared` says how many items were compared. A candidate is `partial` when it has two or more items fewer than the best-covered candidate, when it lacks `f0` although the target has it, or when the best-covered candidate has two items or fewer and it has fewer than that: it is listed after the ranked ones and is not ranked. `warnings` says when candidates were compared on different items, measured with different pitch engines, or with and without `--words`. Measure every candidate on the same sentence and with the same engine. The order is a shortlist, not a decision: a person listens and chooses. `ab` joins the given clips (at least two, each with its own label) into one mono file, matched in loudness (measured on the mono mix; the gain stops before the true peak passes −1.0 dBTP), with a time table, so that the listening can be done blind. It only joins the files it is given.

## What cannot be told

- **Human or synthetic.** No number here decides it. Every `voice` result says so in `cannot_tell`.
- **Whose voice it is.** The tool does not identify speakers and keeps nothing that could.
- **How it sounds.** Warmth, friendliness, trustworthiness and the like are for a person to hear.
- **Formants, jitter, shimmer on mixed audio.** See above.
- **Languages.** The tools have been run on Korean only. Character-based rates, tone detection and sentence splitting in other languages are unverified.

## Transcripts can be wrong

`transcribe` gives text and word times from speech recognition. Names, numbers and loanwords are often written differently from the script, and a pause in the middle of a sentence tends to be attached to the front of the next word. So:

- Check a sample of the transcript against the audio before trusting sentence counts and lengths.
- When the real script exists, measure the script itself (`structure script.txt`) and use the transcript only for timings.
- For timings that drive captions or cuts, check and fix them with `shorts_kit.py onsets` (`references/commands.md`).
- Read the `warnings` of the transcript: an uncertain language (probability under 0.5: pass `--lang`), segments that look like non-speech (`no_speech_prob` over 0.6), segments that repeat themselves (a recogniser loop), word pieces without a time that were left out.
- Silence is not sent to the recogniser. When the peak is under −60 dBFS, or less than 0.3 s of the file is sound (louder than -50 dBFS, or, in a quiet recording, than both 30 dB under the peak and 10 dB over the noise floor, so steady hiss is still silence), the transcript has no segments and `unmeasured` says why; `structure` and `segments` stop on such a transcript with exit code 2 ("has no word with a start time"), and so does `slots`, which takes only a structure file. Limit: quiet speech (all under -50 dBFS) that runs without pauses through most of the file sits at its own floor, so it is also reported as silence; the reason names the levels. Raise the gain and measure again.

## Script structure

`structure` splits the text into sentences and reports, for each, its length in characters, its tone, whether it is a question, whether it carries a number, and its start and end time when timings are available. The summary gives the sentence count, total, mean and median length, the share of each tone, how many sentences carry a number and which ones, the positions of the questions, the length in seconds and the characters per second.

Read those numbers with the counting rules in mind (`references/commands.md`, `script_kit.py`):

- For Korean, a "character" is a Hangul syllable. Spaces, punctuation, digits and Latin letters are not counted, so a rate in characters per second is lower than a count of everything typed would give. `sound_kit.py voice` counts the letters and digits of the words instead, so its rates differ from `chars_per_s` here on a text with digits or Latin letters. Compare a rate only with a rate from the same command.
- Tone is one of `hapsyo`, `haeyo`, `hae`, `other`, read from the last Hangul of each sentence. It is defined for Korean only.
- `has_number` finds digit characters only, so a script that spells its numbers out reports `number_sentences` 0. When the count is 0, look at the text: if it writes its numbers as words, say that this script spells its numbers out and that this is why the count is 0, and mark those sentences by hand.
- A script without timings has no speed: `duration_s` and `chars_per_s` are `null`. Word timings of a recording of it make the speed measurable.
- Markers (`transition`, `caveat`, `conclusion`, `contrast`) are found at the very start of a sentence, and for Korean only. A caveat word is also found where it opens the clause right after -ㄴ데 (-는데, -은데, -인데, 중요한데, 무거운데; not the nouns 가운데 and 군데), -지만 or -으나 (`"where": "clause"`); there a single 단 counts only as "단,", and the other kinds are not looked for inside a sentence. Without a morphological analysis a noun + 만 (의지만, 휴지만) looks like -지만, so a caveat word right after it is caught too.
- Sentence numbers in JSON count from 0.

`slots` turns that into a table with one row per sentence. The tool does not know what job a sentence does. A person writes it (hook, question, turn, answer, closing and so on); the order of those jobs is the frame of the script. Use `--no-text` when the table goes into a document: a reference's sentences are not copied, only their counts, lengths, positions and jobs.

## Segments of long formats

`segments` proposes where a long video changes segment (intro, chapters, closing). Every gap between two sentences is a candidate, and each comes with a score and the signals behind it: the length of the pause (`pause_s`, and `pause_z` against the other gaps of the same video), a drop in word overlap between the sentences before and after (`cohesion_drop`), a transition word at the start of the next sentence (`marker`), and a cut within 1.0 s when a measure folder was given (`cut_near`). The score is a weighted sum (pause 0.45, marker 0.35, drop in overlap 0.20), plus 0.15 when a cut lies within 1.0 s. Boundaries are picked from the highest score down, as long as the score is at least 0.35 and at least half of the best one (`settings.pick_min`, `settings.pick_rel`), at least `--min-seg` seconds apart. `kind_hint` on a segment only says where it sits (`intro`, `chapter`, `outro`). It is not a judgement of what the segment is.

What this cannot see: a change of topic with no pause, no transition word and no cut; a long pause that is only a breath or an edit; languages other than Korean (the markers and the word overlap are built for Korean). When the pauses hardly vary (standard deviation under 0.05 s) the pause signal is not used at all, and a warning says so; the video is then split on the markers and the overlap alone. Fewer than two sentences give `unmeasured` and no boundaries. `start` and `end` of a segment are those of its first and last sentence, so the gap before the next sentence is not in it, and a segment can come out shorter than `--min-seg`.

Finding the boundaries again leans on the length of the pauses and on the cuts. In a test on the long test script (`evals/fixtures/manhole_long.ko.json`, five sections), with word timings made from the text at 6 syllables per second, 0.25 s between sentences and 0.9 s between sections, the four true boundaries scored 0.800 to 0.846 and the next candidate 0.351, so exactly those four were picked `[measured]`. With every pause made 0.25 s the pause signal was switched off (with the warning), the four true boundaries ranked 1st, 2nd, 4th and 6th with scores of 0.350 to 0.396 against 0.351 for the best other candidate, and five boundaries were picked: the four true ones and one wrong one `[measured]`. On a narration with even pauses and no cuts, the true boundaries are somewhere near the top of the list and are not singled out: go through the candidates one by one.

**The boundaries are candidates.** The result always carries `needs_human_confirmation: true`. A person confirms, moves or removes each one before it goes into a table, going through `candidates` and their signals one by one, and only then are rhythm values read per kind of segment. When you give the boundaries, say that they are candidates and give that as the next step. Write on the sheet who confirmed them and how.

## Numbers only

What may be taken from someone else's voice is the measured numbers: pitch, range, rate, pauses, brightness. They can be used to describe the voice, to pick the nearest voice among candidates you are allowed to use, or to tune a voice of your own towards them. The voice itself is not copied, and this skill has no command that could do it.
