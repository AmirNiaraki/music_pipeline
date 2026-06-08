"""
align_lyrics.py — Align known lyrics to audio with accurate word-level timestamps.

Method:
  1. Transcribe audio with faster-whisper (GPU, word timestamps enabled).
  2. Flatten all word-level results into a flat list with times.
  3. For each lyric line, find the best-matching window in the transcript using
     a sequence-aware scorer (difflib SequenceMatcher) that respects word order
     and handles ASR errors, contractions, and vocal fillers.
  4. Enforce strict monotonic cursor so repeated chorus lines always bind to
     their correct occurrence.
  5. Interpolate timestamps for any unmatched lines from surrounding context.
  6. Post-process: close micro-gaps between consecutive lines in the same section.

Returns list[{text, start, end, section, confidence}] — same dict shape as
time_lyrics.py so the rest of the pipeline is unchanged.

Falls back to time_lyrics() if faster-whisper is unavailable or transcription fails.

Usage:
    from pipeline.align_lyrics import align_lyrics_to_audio
    timed_lines = align_lyrics_to_audio(
        sections   = sections,
        audio_path = "song.mp3",
        model_size = "medium",   # tiny/base/small/medium/large-v3
        language   = "en",
    )
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from pathlib import Path

# ── Contraction / variant normalisation table ──────────────────────────────────
# Maps ASR-produced words → normalised form so lyric text and transcript match.
# Covers both directions: lyrics may use either the formal or colloquial form.
_CONTRACTIONS: dict[str, str] = {
    # Common lyric contractions Whisper may expand or vice-versa
    "gonna":   "going to",
    "gotta":   "got to",
    "wanna":   "want to",
    "kinda":   "kind of",
    "lotta":   "lot of",
    "outta":   "out of",
    "sorta":   "sort of",
    "coulda":  "could have",
    "shoulda": "should have",
    "woulda":  "would have",
    "musta":   "must have",
    "wouldve": "would have",
    "couldve": "could have",
    "shouldve": "should have",
    "dunno":   "do not know",
    "y'all":   "you all",
    "yall":    "you all",
    "bout":    "about",
    "cause":   "because",
    "til":     "until",
    "em":      "them",
    # Common ASR artefacts in sung speech
    "alright": "all right",
    "gunna":   "going to",
    "tryna":   "trying to",
}

# Words commonly added by ASR to sung speech but absent from written lyrics.
# We remove them from the TRANSCRIPT before matching (not from lyric lines).
_ASR_FILLERS = frozenset({
    "oh", "yeah", "hey", "hmm", "mm", "uh", "ah", "ooh", "whoa",
    "hm", "mmm", "uhh", "ahh", "ohh", "yea", "na", "la", "da",
})


# ── Text normalisation ─────────────────────────────────────────────────────────

def _normalise(text: str) -> str:
    """
    Lowercase, strip accents, remove punctuation, expand common contractions,
    collapse whitespace.
    """
    # Unicode normalise + lowercase
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")  # strip accents

    # Strip apostrophes and hyphens that glue contracted forms
    text = re.sub(r"[''`\-]", "", text)

    # Strip remaining non-word characters
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    # Expand contractions word-by-word
    words: list[str] = []
    for w in text.split():
        expansion = _CONTRACTIONS.get(w)
        if expansion:
            words.extend(expansion.split())
        else:
            words.append(w)

    return " ".join(words)


def _words(text: str) -> list[str]:
    return _normalise(text).split()


# ── Scoring ────────────────────────────────────────────────────────────────────

def _score_window(
    lyric_words: list[str],
    window_words: list[str],
    filler_stripped: list[str],
) -> float:
    """
    Score how well `window_words` matches `lyric_words`.

    Combines:
    - SequenceMatcher ratio (order-sensitive, handles insertions/deletions)
    - Bonus if window length is close to lyric length
    - Filler-stripped version to avoid penalising ASR vocal additions
    """
    if not lyric_words or not window_words:
        return 0.0

    # Primary: order-sensitive difflib match against full window
    ratio_full = difflib.SequenceMatcher(
        None, lyric_words, window_words, autojunk=False
    ).ratio()

    # Secondary: match against filler-stripped window (words Whisper adds that
    # aren't in lyrics shouldn't tank the score)
    if filler_stripped != window_words:
        ratio_stripped = difflib.SequenceMatcher(
            None, lyric_words, filler_stripped, autojunk=False
        ).ratio()
        ratio_full = max(ratio_full, ratio_stripped * 0.95)  # slight preference for full

    # Length penalty: heavily discourage windows that are much longer than lyrics
    # (prevents one lyric line from consuming 20 transcribed words)
    len_ratio = len(lyric_words) / max(len(window_words), 1)
    if len_ratio < 0.4:
        ratio_full *= 0.6  # window is more than 2.5× the lyric line length

    return ratio_full


# ── Core alignment ─────────────────────────────────────────────────────────────

def _find_line_in_words(
    lyric_words:  list[str],
    transcribed:  list[dict],   # [{word, start, end}] — already normalised
    filler_flags: list[bool],   # True if word is a filler
    search_start: int = 0,
    min_score:    float = 0.42,
    lookahead:    int  = 0,     # extra words to search past the naive end
) -> tuple[float, float, float, int] | None:
    """
    Slide a window over `transcribed[search_start:]` to find the best match for
    `lyric_words`.

    Returns (line_start_sec, line_end_sec, score, window_end_index) or None.
    """
    n = len(lyric_words)
    if n == 0:
        return None

    total = len(transcribed)

    # Search window: up to max_search words past search_start
    # For a 5-min song with ~500 transcribed words and 60 lyric lines,
    # average gap between consecutive lines is ~8 words — cap at 60 for robustness
    max_search = search_start + max(60, n * 5) + lookahead
    max_search = min(max_search, total)

    # Window size: lyric length ±50% to handle ASR insertions/deletions
    min_w = max(1, int(n * 0.5))
    max_w = min(int(n * 1.8) + 3, total)

    best_score  = -1.0
    best_result: tuple[float, float, float, int] | None = None

    for start_i in range(search_start, max_search):
        for w_size in range(min_w, min(max_w + 1, total - start_i + 1)):
            window = transcribed[start_i : start_i + w_size]
            w_words    = [t["word"] for t in window]
            w_stripped = [t["word"] for t, f in zip(window, filler_flags[start_i:start_i+w_size]) if not f]

            score = _score_window(lyric_words, w_words, w_stripped)
            if score > best_score:
                best_score  = score
                best_result = (
                    window[0]["start"],
                    window[-1]["end"],
                    score,
                    start_i + w_size,
                )
                if score >= 0.95:
                    # Near-perfect match — no point searching further
                    break
        if best_score >= 0.95:
            break

    if best_score >= min_score and best_result is not None:
        return best_result
    return None


# ── Main entry point ───────────────────────────────────────────────────────────

def align_lyrics_to_audio(
    sections:     list[dict],
    audio_path:   str | Path,
    model_size:   str = "medium",
    language:     str = "en",
    device:       str | None = None,
    compute_type: str | None = None,
) -> list[dict]:
    """
    Transcribe audio with faster-whisper and align known lyrics with second-accurate
    (or better) timestamps.

    Returns list[{text, start, end, section, confidence}].
    Falls back to time_lyrics() on any unrecoverable error.
    """
    audio_path = Path(audio_path)

    # ── Auto-select device / compute type ─────────────────────────────────
    if device is None:
        try:
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"
        except ImportError:
            device = "cpu"

    if compute_type is None:
        compute_type = "float16" if device == "cuda" else "int8"

    print(f"  [align] faster-whisper  model={model_size}  device={device}/{compute_type}")

    try:
        from faster_whisper import WhisperModel
    except ImportError:
        print("  [align] faster-whisper not installed — falling back to auto-timing")
        return _fallback(sections, audio_path)

    # ── Load model + transcribe ────────────────────────────────────────────
    print(f"  [align] loading model …")
    model = WhisperModel(model_size, device=device, compute_type=compute_type)

    print(f"  [align] transcribing …")
    segments, info = model.transcribe(
        str(audio_path),
        language=language,
        word_timestamps=True,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 250},
    )

    # Flatten word-level results, normalise text
    raw_words: list[dict] = []
    for seg in segments:
        if seg.words:
            for w in seg.words:
                raw_words.append({
                    "word_orig": w.word,
                    "start":     w.start,
                    "end":       w.end,
                })

    print(f"  [align] transcribed {len(raw_words)} words  (audio: {info.duration:.1f}s)")

    if not raw_words:
        print("  [align] no words transcribed — falling back")
        return _fallback(sections, audio_path, total_duration=info.duration)

    # Normalise and flag fillers
    transcribed: list[dict] = []
    filler_flags: list[bool] = []
    for rw in raw_words:
        normalised = _normalise(rw["word_orig"])
        words = normalised.split()
        for w in (words or [normalised]):
            transcribed.append({"word": w, "start": rw["start"], "end": rw["end"]})
            filler_flags.append(w in _ASR_FILLERS)

    print(f"  [align] {len(transcribed)} normalised word tokens  "
          f"({sum(filler_flags)} fillers flagged)")

    # ── Align lyric lines ─────────────────────────────────────────────────
    timed_lines:  list[dict] = []
    search_cursor = 0
    unmatched     = 0
    confidences:  list[float] = []

    for sec in sections:
        for line in sec["lines"]:
            lyric_w = _words(line)
            result  = _find_line_in_words(
                lyric_w, transcribed, filler_flags, search_cursor
            )

            if result is not None:
                line_start, line_end, score, new_cursor = result
                # Strict monotonic cursor — never go backward
                search_cursor = new_cursor
                timed_lines.append({
                    "text":       line,
                    "start":      round(line_start, 3),
                    "end":        round(line_end, 3),
                    "section":    sec["section"],
                    "confidence": round(score, 3),
                })
                confidences.append(score)
            else:
                unmatched += 1
                timed_lines.append({
                    "text":       line,
                    "start":      -1.0,   # sentinel — fixed in pass 2
                    "end":        -1.0,
                    "section":    sec["section"],
                    "confidence": 0.0,
                })
                confidences.append(0.0)

    # ── Pass 2: interpolate unmatched lines ───────────────────────────────
    _interpolate_missing(timed_lines, info.duration)

    # ── Pass 3: close micro-gaps inside each section ──────────────────────
    _close_gaps(timed_lines, max_gap_sec=0.25)

    # ── Summary ───────────────────────────────────────────────────────────
    total = len(timed_lines)
    matched = total - unmatched
    avg_conf = sum(c for c in confidences if c > 0) / max(matched, 1)
    pct = 100 * matched / max(total, 1)

    print(f"  [align] {pct:.0f}% matched ({matched}/{total} lines)  "
          f"avg confidence={avg_conf:.2f}  {unmatched} interpolated")

    # Warn on low confidence
    low = [(i, timed_lines[i]) for i, c in enumerate(confidences) if 0 < c < 0.50]
    if low:
        print(f"  [align] ⚠️  {len(low)} low-confidence lines:")
        for i, tl in low[:5]:
            print(f"    line {i:3d}  conf={tl['confidence']:.2f}  "
                  f"{tl['start']:.1f}s  {tl['text'][:55]}")

    return timed_lines


# ── Interpolation ──────────────────────────────────────────────────────────────

def _interpolate_missing(lines: list[dict], total_duration: float) -> None:
    """
    Fill lines with start=-1 by linearly interpolating between the nearest
    matched neighbours (or song start / end).
    """
    n = len(lines)
    i = 0
    while i < n:
        if lines[i]["start"] >= 0:
            i += 1
            continue

        # Count run of unmatched
        run_start = i
        while i < n and lines[i]["start"] < 0:
            i += 1
        run_end = i  # exclusive

        # Find anchor times
        prev_t = lines[run_start - 1]["end"] if run_start > 0 and lines[run_start - 1]["start"] >= 0 else 0.0
        next_t = total_duration
        if run_end < n and lines[run_end]["start"] >= 0:
            next_t = lines[run_end]["start"]

        run_len = run_end - run_start
        step = (next_t - prev_t) / (run_len + 1)

        for k in range(run_len):
            idx = run_start + k
            t_s = prev_t + step * (k + 1) - step * 0.15   # slight overlap with previous
            t_e = t_s + step * 0.85
            lines[idx]["start"] = round(max(0.0, t_s), 3)
            lines[idx]["end"]   = round(max(lines[idx]["start"] + 0.1, t_e), 3)


def _close_gaps(lines: list[dict], max_gap_sec: float = 0.25) -> None:
    """
    If consecutive lines in the same section have a gap smaller than max_gap_sec,
    extend the earlier line's end time to the start of the next.
    This prevents subtitle blinking when Whisper timestamps are slightly off.
    """
    for i in range(len(lines) - 1):
        cur  = lines[i]
        nxt  = lines[i + 1]
        if cur["section"] != nxt["section"]:
            continue
        gap = nxt["start"] - cur["end"]
        if 0 < gap <= max_gap_sec:
            lines[i]["end"] = nxt["start"]


# ── Fallback ───────────────────────────────────────────────────────────────────

def _fallback(
    sections: list[dict],
    audio_path: Path,
    total_duration: float | None = None,
) -> list[dict]:
    from pipeline.time_lyrics import time_lyrics
    if total_duration is None:
        try:
            from pipeline.analyze_audio import analyze_audio
            total_duration = analyze_audio(audio_path)["duration"]
        except Exception:
            total_duration = 240.0
    return time_lyrics(sections, total_duration)
