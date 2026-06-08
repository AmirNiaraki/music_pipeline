"""
time_lyrics.py
Assign start/end timestamps to every lyric line.

Strategy (auto mode — no forced-alignment):
  1. Reserve INTRO_PAD seconds of silence before the first line.
  2. Reserve OUTRO_PAD seconds after the last line.
  3. Reserve SECTION_GAP seconds between each section.
  4. Distribute remaining time proportionally:
       - by section weight (Chorus lines hold longer than Verse lines)
       - by line length (longer lines get slightly more time)
  5. Leave a 0.1s breath gap between consecutive lines.
"""
from pipeline.config import (
    SECTION_WEIGHTS,
    SECTION_GAP,
    INTRO_PAD,
    OUTRO_PAD,
)


def _section_weight(section_name: str) -> float:
    # Try exact match first, then prefix match
    if section_name in SECTION_WEIGHTS:
        return SECTION_WEIGHTS[section_name]
    for key in SECTION_WEIGHTS:
        if section_name.startswith(key):
            return SECTION_WEIGHTS[key]
    return SECTION_WEIGHTS["_default"]


def time_lyrics(sections: list[dict], duration: float) -> list[dict]:
    """
    Args:
        sections: output of parse_song.parse_lyrics()
        duration: total audio duration in seconds

    Returns:
        list of {text, start, end, section} dicts, sorted by start time.
    """
    n_sections = len(sections)
    n_gaps     = n_sections - 1

    # Time available for actual lyric lines
    available = duration - INTRO_PAD - OUTRO_PAD - n_gaps * SECTION_GAP
    if available <= 0:
        raise ValueError(
            f"Duration {duration:.1f}s too short for {n_sections} sections. "
            "Increase duration or reduce INTRO_PAD/OUTRO_PAD."
        )

    # ── Compute weighted total ──────────────────────────────────────────────
    # Each line has a base weight (by section) * length factor
    weighted_total = 0.0
    line_weights: list[list[float]] = []  # parallel to sections → lines

    for sec in sections:
        base_w = _section_weight(sec["section"])
        sec_weights = []
        for line in sec["lines"]:
            # Length factor: short lines → 0.85×, long lines → 1.20×
            length_factor = max(0.85, min(1.20, len(line) / 42.0))
            w = base_w * length_factor
            sec_weights.append(w)
            weighted_total += w
        line_weights.append(sec_weights)

    scale = available / weighted_total  # seconds per unit weight

    # ── Assign timestamps ──────────────────────────────────────────────────
    timed: list[dict] = []
    t = INTRO_PAD  # cursor

    for sec_idx, sec in enumerate(sections):
        for line_idx, line in enumerate(sec["lines"]):
            raw_duration = line_weights[sec_idx][line_idx] * scale
            breath = 0.10  # gap between lines

            timed.append({
                "text":    line,
                "start":   round(t, 3),
                "end":     round(t + raw_duration - breath, 3),
                "section": sec["section"],
            })
            t += raw_duration

        # Section gap (not added after the last section)
        if sec_idx < n_sections - 1:
            t += SECTION_GAP

    return timed
