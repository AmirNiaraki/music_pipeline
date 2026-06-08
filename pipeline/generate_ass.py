"""
generate_ass.py — Write a styled .ass subtitle file from timed lyric lines.

SUBTITLE STYLES  (set SUBTITLE_STYLE in config.py or pass style= argument)
──────────────────────────────────────────────────────────────────────────
  "scale_pop"   Scale from 70% → 105% → 100% in first 250ms while fading in.
                Exit: fade out last 180ms. Punchy, energetic, great for uptempo.

  "slide_up"    Line slides up 35px + fades in over 220ms.
                Exit: fade + slide up another 15px. Clean, cinematic.

  "flash_in"    Text starts white/blown-out, settles to warm off-white in 180ms.
                Exit: rapid fade. Bright hit feel, good for chorus.

  "hard_cut"    Instant on, instant off. Zero animation.
                Maximum punch. Works best with Whisper-accurate timing.

  "glow"        Blur 8→0 while fading in over 280ms (emerge-from-air feel).
                Exit: blur back out + fade.

  "classic"     Original simple \fad() fade. Movie subtitle style.

TEXT PLACEMENT (VIDEO-02)
──────────────────────────────────────────────────────────────────────────
  Title-card mode: text in left or right third of frame, vertically centred.
  Side determined by scene composition (character left → text right, vice-versa).

ASS COLOR FORMAT: &HAABBGGRR  (alpha, blue, green, red)
  warm off-white #F5E6C8  →  &H00C8E6F5
  dark outline   #1A1008  →  &H0008101A
"""
from __future__ import annotations
from pathlib import Path

from pipeline.config import (
    VIDEO_WIDTH, VIDEO_HEIGHT,
    SUBTITLE_FONT, SUBTITLE_FONTSIZE,
    SUBTITLE_PRIMARY_COLOR, SUBTITLE_OUTLINE_COLOR, SUBTITLE_BACK_COLOR,
    SUBTITLE_BOLD, SUBTITLE_OUTLINE_W, SUBTITLE_SHADOW,
    SUBTITLE_MARGIN_V, SUBTITLE_FADE_MS,
    SUBTITLE_USE_TITLECARD,
    SUBTITLE_TITLECARD_Y_PCT,
    SUBTITLE_LEFT_X_PCT, SUBTITLE_RIGHT_X_PCT,
    SUBTITLE_LETTER_SPACING,
    LETTERBOX, LETTERBOX_BAR_H,
)

# ── ASS header ─────────────────────────────────────────────────────────────────
_ASS_HEADER = """\
[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
ScaledBorderAndShadow: yes
YCbCr Matrix: None

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{fontsize},{primary},{secondary},{outline},{back},{bold},0,0,0,100,100,{spacing},0,1,{outline_w},{shadow},2,60,60,{marginv},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"""


# ── Helpers ────────────────────────────────────────────────────────────────────

def _fmt(seconds: float) -> str:
    """Format seconds → ASS timestamp H:MM:SS.cc"""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _ms(seconds: float) -> int:
    """Seconds → milliseconds (for \t() tags)."""
    return max(0, int(seconds * 1000))


def _composition_from_section(section: dict) -> str:
    comp = section.get("composition", "")
    if comp:
        return comp.lower().strip()
    img = section.get("image") or section.get("image_filename", "")
    img_lower = str(img).lower()
    if "_left_" in img_lower:
        return "left"
    if "_right_" in img_lower:
        return "right"
    return "unknown"


def _text_side(char_side: str) -> str:
    """Character on left → text on right, and vice-versa."""
    if char_side == "left":
        return "right"
    if char_side == "right":
        return "left"
    return "right"   # default


def _pos_tag(text_side: str, width: int, height: int) -> tuple[int, int]:
    x = int((SUBTITLE_RIGHT_X_PCT if text_side == "right" else SUBTITLE_LEFT_X_PCT) * width)
    # When letterbox is on, the content area is [bar_h .. height-bar_h].
    # SUBTITLE_TITLECARD_Y_PCT is relative to the CONTENT area, not the full frame.
    if LETTERBOX:
        content_top    = LETTERBOX_BAR_H
        content_height = height - 2 * LETTERBOX_BAR_H
        y = content_top + int(SUBTITLE_TITLECARD_Y_PCT * content_height)
    else:
        y = int(SUBTITLE_TITLECARD_Y_PCT * height)
    return x, y


# ── Per-style override builders ────────────────────────────────────────────────

def _override_scale_pop(x: int, y: int, duration_ms: int) -> str:
    """
    Entrance: scale 70%→105%→100%, fade transparent→opaque (250ms)
    Exit:     fade opaque→transparent (last 180ms)
    """
    enter_ms  = min(250, duration_ms // 3)
    bounce_ms = min(350, duration_ms // 2)
    exit_start = max(bounce_ms, duration_ms - 180)

    return (
        f"{{\\an5\\pos({x},{y})\\fsp{SUBTITLE_LETTER_SPACING}"
        f"\\fscx70\\fscy70\\alpha&HCC&"
        f"\\t(0,{enter_ms},\\fscx105\\fscy105\\alpha&H00&)"
        f"\\t({enter_ms},{bounce_ms},\\fscx100\\fscy100)"
        f"\\t({exit_start},{duration_ms},\\alpha&HEE&)}}"
    )


def _override_slide_up(x: int, y: int, duration_ms: int) -> str:
    """
    Entrance: slide up 35px + fade in (220ms)
    Exit:     slide up 15px + fade out (last 200ms)
    """
    enter_ms   = min(220, duration_ms // 3)
    exit_start = max(enter_ms + 50, duration_ms - 200)
    y_start    = y + 35
    y_exit     = y - 15

    return (
        f"{{\\an5\\move({x},{y_start},{x},{y},0,{enter_ms})"
        f"\\fsp{SUBTITLE_LETTER_SPACING}"
        f"\\alpha&HDD&\\t(0,{enter_ms},\\alpha&H00&)"
        f"\\t({exit_start},{duration_ms},\\move({x},{y},{x},{y_exit},0,{duration_ms - exit_start})\\alpha&HEE&)}}"
    )


def _override_flash_in(x: int, y: int, duration_ms: int) -> str:
    """
    Entrance: white → warm off-white colour transition + rapid fade in (180ms)
    Exit:     fast fade (last 160ms)
    """
    enter_ms   = min(180, duration_ms // 3)
    exit_start = max(enter_ms + 50, duration_ms - 160)
    # White in ASS BGR = FFFFFF
    return (
        f"{{\\an5\\pos({x},{y})\\fsp{SUBTITLE_LETTER_SPACING}"
        f"\\1c&HFFFFFF&\\alpha&H88&"
        f"\\t(0,{enter_ms},\\1c{SUBTITLE_PRIMARY_COLOR[1:]}\\alpha&H00&)"
        f"\\t({exit_start},{duration_ms},\\alpha&HDD&)}}"
    )


def _override_hard_cut(x: int, y: int, duration_ms: int) -> str:
    """
    No animation. Instant on / instant off.
    Add a tiny 1-frame fade (30ms) just to avoid a jarring digital flash on some players.
    """
    return (
        f"{{\\an5\\pos({x},{y})\\fsp{SUBTITLE_LETTER_SPACING}"
        f"\\alpha&H00&}}"
    )


def _override_glow(x: int, y: int, duration_ms: int) -> str:
    """
    Entrance: blur 8→0 + fade in (280ms) — 'emerge from air'
    Exit:     blur 0→6 + fade out (last 220ms)
    """
    enter_ms   = min(280, duration_ms // 3)
    exit_start = max(enter_ms + 50, duration_ms - 220)

    return (
        f"{{\\an5\\pos({x},{y})\\fsp{SUBTITLE_LETTER_SPACING}"
        f"\\blur8\\alpha&HCC&"
        f"\\t(0,{enter_ms},\\blur0\\alpha&H00&)"
        f"\\t({exit_start},{duration_ms},\\blur5\\alpha&HEE&)}}"
    )


def _override_classic(x: int, y: int, duration_ms: int) -> str:
    """Original simple fade — kept for compatibility."""
    fade = SUBTITLE_FADE_MS
    return f"{{\\an5\\pos({x},{y})\\fsp{SUBTITLE_LETTER_SPACING}\\fad({fade},{fade})}}"


_STYLE_BUILDERS = {
    "scale_pop": _override_scale_pop,
    "slide_up":  _override_slide_up,
    "flash_in":  _override_flash_in,
    "hard_cut":  _override_hard_cut,
    "glow":      _override_glow,
    "classic":   _override_classic,
}


# ── Main entry point ───────────────────────────────────────────────────────────

def generate_ass(
    timed_lines: list[dict],
    output_path: str | Path,
    sections: list[dict] | None = None,
    width: int  = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
    style: str  = "scale_pop",      # subtitle animation style
) -> Path:
    """
    Write an ASS subtitle file with music-video-style kinetic effects.

    Args:
        timed_lines:  [{text, start, end, section}, ...]
        output_path:  destination .ass file
        sections:     parsed sections list (for composition lookup)
        width/height: frame dimensions
        style:        one of scale_pop / slide_up / flash_in / hard_cut / glow / classic

    Returns:
        Path to the written .ass file.
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if style not in _STYLE_BUILDERS:
        print(f"  WARNING: unknown subtitle style '{style}', falling back to scale_pop")
        style = "scale_pop"

    builder = _STYLE_BUILDERS[style]

    # Section name → composition lookup
    section_comp: dict[str, str] = {}
    if sections:
        for sec in sections:
            name = sec.get("section") or sec.get("name", "")
            comp = _composition_from_section(sec)
            if name and comp != "unknown":
                section_comp[name] = comp

    header = _ASS_HEADER.format(
        width     = width,
        height    = height,
        font      = SUBTITLE_FONT,
        fontsize  = SUBTITLE_FONTSIZE,
        primary   = SUBTITLE_PRIMARY_COLOR,
        secondary = "&H000000FF",
        outline   = SUBTITLE_OUTLINE_COLOR,
        back      = SUBTITLE_BACK_COLOR,
        bold      = SUBTITLE_BOLD,
        outline_w = SUBTITLE_OUTLINE_W,
        shadow    = SUBTITLE_SHADOW,
        marginv   = SUBTITLE_MARGIN_V,
        spacing   = SUBTITLE_LETTER_SPACING,
    )

    # Close micro-gaps: if two consecutive lines in the same section have a
    # gap ≤ 0.30s, extend the earlier line to the start of the next.
    # This prevents subtitle blinking when Whisper timestamps are slightly short.
    lines_copy = [dict(l) for l in timed_lines]  # shallow copy — don't mutate input
    for i in range(len(lines_copy) - 1):
        cur = lines_copy[i]
        nxt = lines_copy[i + 1]
        if cur.get("section") == nxt.get("section"):
            gap = nxt["start"] - cur["end"]
            if 0 < gap <= 0.30:
                cur["end"] = nxt["start"]

    dialogue_lines = []

    for item in lines_copy:
        t_start      = _fmt(item["start"])
        t_end        = _fmt(item["end"])
        duration_ms  = _ms(item["end"] - item["start"])
        text         = item["text"].replace("\\n", "\\N")

        if SUBTITLE_USE_TITLECARD:
            char_side = (
                item.get("composition")
                or section_comp.get(item.get("section", ""), "")
                or "unknown"
            )
            side = _text_side(char_side)
            x, y = _pos_tag(side, width, height)
        else:
            # Center bottom fallback (non-titlecard mode)
            x, y = width // 2, int(height * 0.85)

        override = builder(x, y, duration_ms)
        dialogue_lines.append(
            f"Dialogue: 0,{t_start},{t_end},Default,,0,0,0,,{override}{text}"
        )

    content = header + "\n" + "\n".join(dialogue_lines) + "\n"
    output_path.write_text(content, encoding="utf-8")
    print(f"  ASS subtitles → {output_path} ({len(dialogue_lines)} lines, style={style})")
    return output_path


def generate_all_styles(
    timed_lines: list[dict],
    output_dir: Path,
    base_name: str,
    sections: list[dict] | None = None,
    width: int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
) -> dict[str, Path]:
    """
    Generate one .ass file per style — useful for A/B comparison before committing to one.

    Returns: {"scale_pop": Path(...), "slide_up": Path(...), ...}
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, Path] = {}
    for s in _STYLE_BUILDERS:
        out = output_dir / f"{base_name}_{s}.ass"
        generate_ass(timed_lines, out, sections=sections, width=width, height=height, style=s)
        results[s] = out
    return results
