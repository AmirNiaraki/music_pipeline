"""
Pipeline configuration.
All paths are resolved relative to the music_pipeline root so the same
code works on the host and inside the Docker container (/app/music_pipeline).
"""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# ── Directories ────────────────────────────────────────────────────────────────
CHARACTERS_DIR = BASE_DIR / "characters"          # char_001_luke_bently.json, etc.
SONGS_DIR      = BASE_DIR / "songs"               # songs/<char_id>/song_001_...json
IMAGES_DIR     = BASE_DIR / "images" / "scenes"   # images/scenes/<char_id>/
ANCHORS_DIR    = BASE_DIR / "images" / "anchors"  # images/anchors/<char_id>/
OUTPUT_DIR     = BASE_DIR / "videos"              # videos/<char_id>/
TEMP_DIR       = BASE_DIR / ".tmp"

# Legacy roots (flat structure — kept for backwards compat)
SONGS_DIR_LEGACY = BASE_DIR   # old: song JSONs lived directly in root

# ── Video ──────────────────────────────────────────────────────────────────────
VIDEO_WIDTH   = 1920
VIDEO_HEIGHT  = 1080
VIDEO_FPS     = 24
VIDEO_CRF     = 18          # H.264 quality (18 = visually lossless, lower = better)
VIDEO_PRESET  = "slow"      # better compression at cost of encode time
AUDIO_BITRATE = "192k"

# ── Transitions ────────────────────────────────────────────────────────────────
TRANSITION_DURATION = 1.5   # seconds — xfade crossfade between scenes
TRANSITION_TYPE     = "fade"

# ── Ken Burns ──────────────────────────────────────────────────────────────────
ZOOM_SPEED = 0.0004         # zoom change per frame (gentle cinematic drift)
ZOOM_MAX   = 1.35           # how far in to zoom
ZOOM_MIN   = 1.0

# VIDEO-01: "pan_then_hold" motion style
#   Phase 1 (~PAN_PHASE_SECONDS): wide dramatic establishing pan / pull-back
#   Phase 2 (remainder):          hold at ZOOM_HOLD — still while lyrics show
MOTION_STYLE      = "pan_then_hold"  # "classic" keeps old continuous zoom
PAN_PHASE_SECONDS = 6.0              # duration of opening cinematic move (multi-scene mode)
ZOOM_HOLD         = 1.04             # hold zoom — slight breathing room, not tight
ZOOM_PAN_START    = 1.25             # pull-back start zoom (for pull-back variant)

# Single-image mode: slow pull-back for first N seconds, then rock-solid hold
SINGLE_IMAGE_PAN_SECONDS = 20.0     # how long the opening Ken Burns pan runs

# ── Lyric timing ──────────────────────────────────────────────────────────────
INTRO_PAD   = 12.0          # silence before first lyric (seconds)
OUTRO_PAD   =  6.0          # silence after last lyric
SECTION_GAP =  1.8          # gap between sections

# Per-section line duration weights (seconds per line, scaled to actual duration)
SECTION_WEIGHTS = {
    "Verse 1":      3.2,
    "Verse 2":      3.2,
    "Verse 3":      3.2,
    "Pre-Chorus":   3.6,
    "Chorus":       4.2,
    "Bridge":       4.0,
    "Final Chorus": 4.5,
    "Outro":        3.0,
    "_default":     3.5,
}

# ── Subtitles (ASS) ────────────────────────────────────────────────────────────
# Animation style — one of: scale_pop / slide_up / flash_in / hard_cut / glow / classic
SUBTITLE_STYLE         = "scale_pop"   # default; overridden by --subtitle-style flag

SUBTITLE_FONT          = "Georgia"
SUBTITLE_FONTSIZE      = 58        # px at 1080p — larger for title-card feel
SUBTITLE_PRIMARY_COLOR = "&H00C8E6F5"   # warm off-white (#F5E6C8 in RGB → BGR for ASS)
SUBTITLE_OUTLINE_COLOR = "&H0008101A"   # dark brown (#1A1008 RGB)
SUBTITLE_BACK_COLOR    = "&H80000000"   # 50% transparent black box
SUBTITLE_BOLD          = -1             # -1 = bold on
SUBTITLE_OUTLINE_W     = 3.5
SUBTITLE_SHADOW        = 1.5
SUBTITLE_MARGIN_V      = 60            # px from bottom (used only in fallback / global style)
SUBTITLE_FADE_MS       = 300           # fade in / fade out per line

# VIDEO-02: Title-card style text placement (NOT standard subtitle placement)
#   Lyrics appear in left or right third of the frame, at mid-height.
#   Composition is read from the scene filename or defaults to "right".
#   "char_left"  → character is on the left  → text goes RIGHT (x=75%)
#   "char_right" → character is on the right → text goes LEFT  (x=25%)
#   "center"     → text goes right by default
SUBTITLE_USE_TITLECARD   = True          # False = old bottom-center subtitle style
SUBTITLE_TITLECARD_Y_PCT = 0.50          # vertical center of the text block (0.0 = top, 1.0 = bottom)
SUBTITLE_LEFT_X_PCT      = 0.24          # x center when text is on the LEFT  third
SUBTITLE_RIGHT_X_PCT     = 0.76          # x center when text is on the RIGHT third
SUBTITLE_LETTER_SPACING  = 3             # letter spacing for title-card feel (ASS \fsp tag)

# ── Effects ────────────────────────────────────────────────────────────────────
FILM_GRAIN_STRENGTH = 14    # noise intensity (0–50); 14 = cinematic but subtle
VIGNETTE_ANGLE      = "PI/4"
VIGNETTE_STRENGTH   = 0.7   # 0.0–1.0 — how dark the corners get

# ── Letterbox (2.39:1 cinematic crop bars) ──────────────────────────────────────
# Adds black bars top & bottom to simulate a wide-screen film look.
# At 1920×1080, a 2.39:1 frame has content height ≈ 804px → bars of 138px each.
LETTERBOX           = True
LETTERBOX_BAR_H     = 138   # px — top AND bottom bar height (138+804+138 = 1080)

# ── Color grade presets ────────────────────────────────────────────────────────
# "golden_hour" — warm, slightly overexposed, amber highlights (default / verse)
# "noir"        — cool, dark, crushed blacks, desaturated (bridge / brooding sections)
# "blowout"     — extra bright, lifted midtones (final chorus / climax)
# Applied per section type via SECTION_GRADE_MAP below.
SECTION_GRADE_MAP = {
    "Verse 1":      "golden_hour",
    "Verse 2":      "golden_hour",
    "Verse 3":      "golden_hour",
    "Pre-Chorus":   "golden_hour",
    "Chorus":       "blowout",
    "Bridge":       "noir",
    "Final Chorus": "blowout",
    "Outro":        "noir",
    "_default":     "golden_hour",
}

# ── Transition style per section ────────────────────────────────────────────────
# Sections in this list use "dip to black" instead of xfade crossfade.
# ffmpeg xfade doesn't support per-clip transition types natively;
# dip-to-black is implemented as fade-out on the outgoing clip.
DIPTOBLACK_SECTIONS = {"Bridge", "Outro"}

# ── Waveform overlay ───────────────────────────────────────────────────────────
WAVEFORM_HEIGHT = 80        # px tall strip at bottom of frame
WAVEFORM_COLOR  = "0x8B4513@0.40"   # saddle-brown, 40% opacity

# ── Scene assignment (section → category hint) ─────────────────────────────────
SECTION_SCENE_CATEGORY = {
    "Verse 1":      "ranch_landscape",
    "Verse 2":      "ranch_landscape",
    "Verse 3":      "aftermath_scene",
    "Pre-Chorus":   "criminal_mythology",
    "Chorus":       "hero_portrait",
    "Bridge":       "family_tension",
    "Final Chorus": "hero_portrait",
    "Outro":        "ranch_landscape",
}

# Placeholder colors (used when no real scene images exist yet)
PLACEHOLDER_COLORS = [
    (10,  10,  14),   # near-black
    (22,  14,   8),   # very dark brown
    (14,  22,  36),   # storm blue-black
    (18,  10,  10),   # blood-dark
    (10,  14,  20),   # midnight blue
]
